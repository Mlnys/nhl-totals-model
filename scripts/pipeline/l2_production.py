"""Denní produkční běh L2 — predikce λ a výběr sázek podle varianty A.

**Jediný zdroj pravdy.** `scripts/prototypes/v1_L2_production_prediction.ipynb`
i `main.py` volají tenhle modul; ani jeden z nich si logiku nedrží. Notebook
je tím pádem krok za krokem tentýž běh jako produkce — každá buňka zavolá
jednu metodu a ukáže, co vrátila.

Proč to takhle
--------------
„Notebook a .py jsou 1:1" nemůže znamenat „obojí obsahuje týž kód" — to je
kopie, a kopie se rozejde, aniž by to cokoli ohlásilo. V tomhle projektu se
to stalo nejmíň třikrát: wide→long byl bajt v bajt zkopírovaný v L1 i
v produkci, výběrová pravidla byla ve dvou noteboocích, a useknuté
``poisson.pmf`` způsobilo, že backtest ukazoval sázky, které produkce nikdy
nenavrhne, a nic to neohlásí. 1:1 tedy znamená **táž volaná
funkce**, a to se dá ověřit — viz `scripts/check_production_v1.py`.

Co běh dělá
-----------
1. načte model v1 (sada K4, 11 featur) a vstupní seznam zápasů
2. **stáhne kurzy** — hned po vstupu, ne až po featurách (B2): snímek cen
   se zpětně stáhnout nedá, takže nesmí záviset na tom, jestli projde zbytek
3. z `l0` postaví historii tým–zápas (wide → long)
4. **ověří, že historie je úplná** (C2) — jinak se nesází
5. dopočítá featury K4 pro každý tým nadcházejícího zápasu
6. spočítá λ a z nich fair kurzy na liniích
7. **krok 1 varianty A:** práh λ z odehraných zápasů běžící sezóny
8. **krok 2 varianty A:** linie, strana a mez edge ze `strategy.yaml`, λ ≤ práh
9. vypíše sázkový lístek (ploché sázení, `bt.STAKE_CZK`)

Pořadí určuje nevratnost: co se nedá dohnat (kurzy), jde první; co by
tiše zkreslilo výsledek (neúplná historie), zastaví běh dřív, než se počítá.

🔴 Práh λ je místo, kde se produkce a backtest můžou tiše rozejít, a stálo by
to celý edge. Proto ho počítá `bt.lambda_threshold_at()` — táž funkce, přes
kterou jde backtest — a λ odehraných zápasů se dopočítává z `l1.games_features`
**týmž modelem**, jakým se počítá λ nadcházejícího zápasu.
"""

from __future__ import annotations

import json
import pickle
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

from scripts.pipeline import game_input, history
from scripts.pipeline import season as season_mod
from scripts.utils import betting as bt
from scripts.utils import evaluation as ev
from scripts.utils import goalies as gl
from scripts.utils.config import get_conn_string, get_engine
from scripts.utils.db_upsert import upsert_dataframe_to_postgres

PROJECT_ROOT = Path(__file__).resolve().parents[2]

#: Platný model. `model/poisson_model_baseline/` zůstává jako regresní kontrola.
MODEL_DIR = PROJECT_ROOT / "model" / "poisson_model_v1"

#: Vstupní seznam zápasů na den. Generuje ho `scripts/pipeline/game_input.py`
#: z NHL API; ručně se doplňují **jen brankáři**.
INPUT_PATH = PROJECT_ROOT / "input" / "input.json"

#: Okna rolling průměrů — musí sedět na L1, jinak model dostane řádek,
#: jaký nikdy neviděl.
ROLL_5 = 5
ROLL_10 = 10

#: Linie, pro které se počítají fair kurzy. Sází se jen na 6.5
#: (`bt.VARIANT_A_LINE`), zbytek je kontrolní pohled.
FAIR_ODDS_LINES = [2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5]

#: Featury, jejichž jméno se v databázi liší. Součin má v kódu jméno
#: ``A*B``, protože tak se zapisuje interakce v `evaluation.py` — ale sloupec
#: s hvězdičkou by šel v SQL použít jen v uvozovkách a v každém dotazu, což je
#: past. V databázi se proto jmenuje ``xg_interaction``.
DB_COLUMN_NAME = {
    "team_x_goals_avg_5*opp_x_goals_against_avg_5": "xg_interaction",
}


class IncompleteHistory(RuntimeError):
    """V historii chybí zápas odehraný před dnem sázky — dnes se nesází (C2).

    Tvrdá chyba ze stejného důvodu jako `game_input.MissingGoalies`: tiché
    pokračování by spočítalo featury o zápas pozadu a práh λ z kratší
    historie, a nic by to neohlásilo.
    """


def _say(msg: str, quiet: bool = False) -> None:
    """Výpis průběhu, umlčitelný přes ``quiet``.

    Notebook si mezivýsledky zobrazuje sám (vrácený DataFrame), takže by
    dvojí výpis jen překážel; `main.py` naopak chce vidět, co se děje.
    """
    if not quiet:
        print(msg)


# ──────────────────────────────────────────────────────────────────────────
#  Featury nadcházejícího zápasu
# ──────────────────────────────────────────────────────────────────────────

class FeatureBuilder:
    """Featury sady K4 pro zápas, který se teprve odehraje.

    Všechno se počítá výhradně ze zápasů **striktně před** dnem zápasu
    (``date_mp < as_of``). Při dopředném běhu to vychází stejně jako prosté
    „posledních pět", protože v datech nic pozdějšího není — ale při zpětném
    přepočtu staršího dne by se bez toho braly nejnovější zápasy, tedy
    budoucnost.

    🔴 **Okno 10 znamená, že tým musí mít odehráno 10 zápasů, ne 5.** L1 to má
    jako ``shift(1).rolling(10, min_periods=10)``, takže na kratší historii je
    NaN a model takový řádek nikdy neviděl. Produkce to musí dělat stejně —
    proto :meth:`_last_n` vrací ``None`` a featura vyjde NaN. **Na takový zápas
    se nesmí vsadit**; nesmí tiše propadnout jako nula.

    🔴 **Součin se nikde neskládá ze sloupce** — dopočítává se tady. Je to
    skutečná interakce; sloupec ``model_attack_def_mismatch_*`` v L1 je
    navzdory názvu rozdíl a v modelu, který obě složky má, nepřidá nic
    (změřeno: rozdíl přidal zlomek toho, co součin).
    """

    def __init__(self, team_games: pd.DataFrame, goalies: pd.DataFrame,
                 distances: pd.DataFrame, features: list[str],
                 season: str, *, quiet: bool = False):
        """Data si builder drží v paměti — jeden načtený stav na hrací den.

        :param team_games: dlouhý tvar tým–zápas z `history.team_game_rows()`,
            tedy **tentýž**, ze kterého počítá L1
        :param goalies: starty brankářů (`is_starter_game`), pro
            `gl.main_goalie_at()`
        :param distances: `l0.distance`; převede se na slovník v OBOU směrech,
            protože tabulka drží každou dvojici jen jednou
        :param features: pořadí sloupců podle `feature_columns.json` modelu
        :param season: kvůli hláškám a pojistce `assert_day_in_season()`
        """
        self.team_games = team_games
        self.goalies = goalies
        self.features = features
        self.season = season
        self.quiet = quiet
        self.distance = {}
        for _, row in distances.iterrows():
            self.distance[(row["team1"], row["team2"])] = row["distance_km"]
            self.distance[(row["team2"], row["team1"])] = row["distance_km"]

    # ── pomocné ───────────────────────────────────────────────────────────

    def _team_history(self, team: str, as_of) -> pd.DataFrame:
        """Zápasy týmu striktně před dnem ``as_of``, chronologicky."""
        df = self.team_games[self.team_games["team"] == team].copy()
        df["date_mp"] = pd.to_datetime(df["date_mp"])
        df = df[df["date_mp"] < pd.Timestamp(as_of)]
        return df.sort_values(["date_mp", "game_id_mp"])

    def _last_n(self, df: pd.DataFrame, n: int, who: str, as_of):
        """Posledních ``n`` zápasů; méně než ``n`` = ``None``, jako `min_periods` v L1."""
        last = df.tail(n)
        if len(last) < n:
            _say(f"⚠️  {who} má před {pd.Timestamp(as_of).date()} jen {len(last)} "
                 f"zápasů (potřeba {n}) — featury z okna {n} budou NaN, jako v L1.",
                 self.quiet)
            return None
        return last

    # ── jednotlivé skupiny featur ─────────────────────────────────────────

    def team_attack(self, team: str, as_of) -> dict:
        """Útočné featury mého týmu: okno 5 i okno 10."""
        hist = self._team_history(team, as_of)
        last5 = self._last_n(hist, ROLL_5, team, as_of)
        last10 = self._last_n(hist, ROLL_10, team, as_of)
        return {
            "team_x_goals_avg_5":
                last5["x_goals"].mean() if last5 is not None else np.nan,
            "team_high_danger_shots_avg_5":
                last5["high_danger_shots"].mean() if last5 is not None else np.nan,
            "team_x_goals_avg_10":
                last10["x_goals"].mean() if last10 is not None else np.nan,
        }

    def opponent_defense(self, opponent: str, as_of) -> dict:
        """Obranné featury soupeře: okno 5 i okno 10."""
        hist = self._team_history(opponent, as_of)
        last5 = self._last_n(hist, ROLL_5, opponent, as_of)
        last10 = self._last_n(hist, ROLL_10, opponent, as_of)
        return {
            "opp_goals_against_avg_5":
                last5["goals_against"].mean() if last5 is not None else np.nan,
            "opp_x_goals_against_avg_5":
                last5["x_goals_against"].mean() if last5 is not None else np.nan,
            "opp_high_danger_shots_against_avg_5":
                last5["high_danger_shots_against"].mean() if last5 is not None else np.nan,
            "opp_x_goals_against_avg_10":
                last10["x_goals_against"].mean() if last10 is not None else np.nan,
        }

    def goalie_sv_pct(self, goalie_id, as_of):
        """sv_pct brankáře za 5 startů.

        ⚠️ **Model v1 tuhle featuru NEPOUŽÍVÁ** — ``opp_goalie_sv_pct`` vyšlo
        v kroku 4.5 jako šum (p = 0,71). Zůstává k porovnání; informaci
        o brankáři nese ``opp_backup_goalie``. Že se nevolá, je důvod, proč
        produkce začne v sezóně sázet o několik dní dřív.
        """
        df = self.goalies[
            (self.goalies["goalie_id"] == goalie_id)
            & (self.goalies["is_starter_game"] == True)  # noqa: E712
        ].copy()
        df["game_date"] = pd.to_datetime(df["game_date"])
        df = df[df["game_date"] < pd.Timestamp(as_of)].sort_values(["game_date", "game_id"])
        last5 = self._last_n(df, ROLL_5, f"brankář {goalie_id}", as_of)
        if last5 is None:
            return np.nan
        return 1 - (last5["goals_against"].sum() / last5["shots_against"].sum())

    def is_backup(self, goalie_id, team: str, as_of) -> int:
        """Chytá náhradník? Hlavní brankář se určuje **k datu zápasu**.

        Tentýž výpočet jako v L1 — obojí přes `gl.main_goalie_at()`, aby
        trénink a produkce nemohly dát jinou odpověď. Dřív se tu bralo argmax
        přes celou sezónu; při dopředném běhu to vyšlo stejně, ale zpětný běh
        by četl budoucnost.
        """
        if goalie_id is None or (isinstance(goalie_id, float) and pd.isna(goalie_id)):
            # Bez téhle pojistky by `None != main` vyšlo True a model by
            # u KAŽDÉHO zápasu dostal „chytá náhradník". Tiše a u všech stejně.
            raise ValueError(
                f"chybí ID brankáře pro {team!r} k {pd.Timestamp(as_of).date()} — "
                f"doplň ho do input.json (`python -m scripts.pipeline.game_input "
                f"--check` řekne, kde chybí)")
        main = gl.main_goalie_at(self.goalies, as_of=as_of)
        if team not in main.index:
            # Tým v sezóně ještě nechytal ani jednou → hlavní brankář
            # neexistuje. L1 má v tom případě `is_backup_starter = NA` a řádek
            # zahodí; tady vyjde NaN, λ vyjde NaN a na zápas se nesází.
            # Do 30. 9. 2026 tu byla výjimka, která shodila celý den.
            _say(f"⚠️  {team} nemá před {pd.Timestamp(as_of).date()} v sezóně "
                 f"{self.season} žádný start brankáře — `opp_backup_goalie` "
                 f"bude NaN, jako v L1.", self.quiet)
            return np.nan
        return 1 if goalie_id != main.loc[team] else 0

    def rest_days(self, team: str, game_date) -> float:
        """Dny odpočinku. Model v1 je jako featuru NEPOUŽÍVÁ (p = 0,66), ale
        ``team_b2b`` se z nich odvozuje — a to featura JE (p = 0,0074).
        Spojité míry únavy nefungují, prahové ano.

        Tým bez zápasu v sezóně = NaN, a tedy ``team_b2b = 0`` — přesně jako
        v L1, kde první zápas týmu má ``rest_days`` NaN a ``b2b`` 0."""
        df = self._team_history(team, game_date)
        if df.empty:
            return np.nan
        return (pd.Timestamp(game_date) - df.iloc[-1]["date_mp"]).days - 1

    def travel_km(self, team: str, opponent: str, is_home: int, game_date) -> float:
        """Nacestované km. ⚠️ Model v1 tuhle featuru NEPOUŽÍVÁ (p = 0,65).
        Zůstává pro případ, že se sada featur změní."""
        df = self._team_history(team, game_date)
        if df.empty:
            return np.nan   # jako L1: první zápas týmu nemá odkud cestovat
        last = df.iloc[-1]
        last_arena = last["opponent"] if last["is_home"] == 0 else team
        new_arena = team if is_home else opponent
        if last_arena == new_arena:
            return 0
        return self.distance.get((last_arena, new_arena), 0)

    # ── řádek a celý den ──────────────────────────────────────────────────

    def row(self, *, team: str, opponent: str, goalie_id, is_home: int, game_date) -> dict:
        """Řádek tým–zápas se VŠEMI featurami K4."""
        out: dict = {}
        out.update(self.team_attack(team, game_date))
        out.update(self.opponent_defense(opponent, game_date))
        out["opp_backup_goalie"] = self.is_backup(goalie_id, opponent, game_date)
        out["team_b2b"] = 1 if self.rest_days(team, game_date) == 0 else 0
        out["is_home"] = is_home
        # SOUČIN — skutečná interakce útoku a obrany. NaN v kterékoli složce
        # se přenese do součinu, což je správně: řádek pak model nedostane.
        out["team_x_goals_avg_5*opp_x_goals_against_avg_5"] = (
            out["team_x_goals_avg_5"] * out["opp_x_goals_against_avg_5"]
        )
        chybi = [f for f in self.features if f not in out]
        if chybi:
            raise KeyError(f"nespočítané featury: {chybi}")
        return out

    def game(self, game: dict) -> list[dict]:
        """Dva řádky (domácí, hosté) pro jeden zápas ze vstupního JSONu."""
        game_date = pd.Timestamp(game["date"])
        home, away = game["home_team"], game["away_team"]

        home_row = self.row(team=home, opponent=away,
                            goalie_id=game["away_goalie_id"],  # brankář soupeře
                            is_home=1, game_date=game_date)
        away_row = self.row(team=away, opponent=home,
                            goalie_id=game["home_goalie_id"],
                            is_home=0, game_date=game_date)
        home_row["team"], home_row["opponent"] = home, away
        away_row["team"], away_row["opponent"] = away, home
        return [home_row, away_row]

    def frame(self, games_json: dict) -> pd.DataFrame:
        """Z celého `input.json` udělá rámec featur — dva řádky na zápas.

        Tvar je **tým–zápas**, tedy týž, na jakém je model natrénovaný:
        `λ_total = λ_domácí + λ_hosté`.
        """
        rows = []
        for game in games_json["games"]:
            rows.extend(self.game(game))
        return pd.DataFrame(rows)


# ──────────────────────────────────────────────────────────────────────────
#  Denní běh
# ──────────────────────────────────────────────────────────────────────────

@dataclass
class DayRun:
    """Jeden hrací den, krok za krokem.

    Každá metoda vrací, co spočítala, takže notebook může po každém kroku
    ukázat mezivýsledek a `main.py` je jen zavolá za sebou. Pořadí metod je
    závazné — každá staví na předchozí.

    :param season: sezóna; ``None`` = odvodí se ze dne zápasu (doporučeno)
    :param game_day: den, na který se sází; ``None`` = nejbližší den ze vstupu
    :param book_odds: hotové kurzy místo scrapu — pro zpětný běh a pro testy
    :param schedule: hotový rozpis sezóny z NHL API (`na.fetch_season`) místo
        32 dotazů v :meth:`check_history` — pro zpětný běh a pro testy
    :param davka: ``casne`` | ``nocni`` | ``None``. Platí dávka zapsaná ve
        vstupu (`game_input.build`); tenhle parametr ji jen **ověří** — když
        nesedí, běh spadne dřív, než se něco stáhne
    """

    season: str | None = None
    game_day: pd.Timestamp | None = None
    davka: str | None = None
    model_dir: Path = MODEL_DIR
    input_path: Path = INPUT_PATH
    engine: object | None = None
    book_odds: pd.DataFrame | None = None
    schedule: pd.DataFrame | None = None
    quiet: bool = False

    # naplňuje se během běhu
    model: object = field(default=None, init=False)
    features: list[str] = field(default_factory=list, init=False)
    game_json: dict = field(default_factory=dict, init=False)
    team_games: pd.DataFrame | None = field(default=None, init=False)
    goalies: pd.DataFrame | None = field(default=None, init=False)
    builder: FeatureBuilder | None = field(default=None, init=False)
    features_df: pd.DataFrame | None = field(default=None, init=False)
    games_join: pd.DataFrame | None = field(default=None, init=False)
    history_check: list = field(default_factory=list, init=False)
    lam_thr: float = field(default=float("nan"), init=False)
    merged: pd.DataFrame | None = field(default=None, init=False)
    bets: pd.DataFrame | None = field(default=None, init=False)

    def say(self, msg: str) -> None:
        """Výpis kroku, umlčitelný přes ``quiet`` (notebook si tiskne sám)."""
        _say(msg, self.quiet)

    # ── 1. načtení ────────────────────────────────────────────────────────

    def load_model(self) -> list[str]:
        """Model v1 a jeho sada featur.

        ⚠️ **Pořadí featur z `feature_columns.json` je ZÁVAZNÉ** — podle něj se
        skládá matice. Přeházení sloupců znamená jiné koeficienty na jiných
        featurách a nic to neohlásí.
        """
        model_dir = Path(self.model_dir)
        self.features = json.loads((model_dir / "feature_columns.json").read_text())
        with open(model_dir / f"{model_dir.name}.pkl", "rb") as fh:
            self.model = pickle.load(fh)
        self.say(f"model {model_dir.name}, {len(self.features)} featur")
        return self.features

    def load_input(self) -> dict:
        """Seznam zápasů dne a z něj odvozený den, sezóna a dávka.

        Dávka (časné / noční zápasy) se bere ze vstupu, ne z parametru: vstup
        je to, k čemu se ručně doplnili brankáři, takže určuje, na co se sází.
        Práh λ je pro obě dávky tentýž — historie končí předchozím hracím dnem.
        """
        self.game_json = json.loads(Path(self.input_path).read_text())
        # Chybějící brankář se nesmí prohlédnout — viz `game_input.validate()`.
        game_input.validate(self.game_json)

        ve_vstupu = self.game_json.get("davka")
        if self.davka is not None and self.davka != ve_vstupu:
            raise ValueError(
                f"vstup je připravený pro dávku {ve_vstupu or 'celý den'}, běh se "
                f"pustil pro {self.davka} — vygeneruj vstup znovu "
                f"(`python main.py --only vstup --davka {self.davka}`)")
        self.davka = ve_vstupu

        if self.game_day is None:
            self.game_day = pd.Timestamp(min(g["date"] for g in self.game_json["games"]))
        self.season = season_mod.resolve(self.season, game_day=self.game_day)
        # 🔴 POJISTKA (A5): den mimo nastavenou sezónu = špatný práh λ, tiše.
        season_mod.assert_day_in_season(self.game_day, self.season)

        self.say(f"sází se na {self.game_day.date()} (sezóna {self.season}"
                 f"{', dávka ' + self.davka if self.davka else ''}), "
                 f"{len(self.game_json['games'])} zápasů na vstupu")
        return self.game_json

    def load_l0(self) -> pd.DataFrame:
        """Historie tým–zápas z `l0` pro nastavenou sezónu.

        Spojení zdrojů a wide→long dělá `scripts/pipeline/history.py`, tedy
        **týž kód jako L1**. Do 17. 9. 2026 měla každá strana vlastní kopii —
        a přesně z takové kopie vznikl kdysi prohozený dvojzápas.

        Oddělené od :meth:`load_input` schválně: regresní test
        (`scripts/check_production_v1.py`) potřebuje `FeatureBuilder` pro
        **historickou** sezónu, kde žádný `input.json` neexistuje.
        """
        if self.engine is None:
            self.engine = get_engine()

        l0 = history.load_l0(self.season, self.engine)
        if l0["base"].empty:
            # Sezóna bez dohraného zápasu: nic ke spojení. Stačí prázdná
            # historie se sloupci, podle kterých `FeatureBuilder` filtruje —
            # featury pak vyjdou NaN a nesází se (viz `l1_features.build`).
            self.team_games = pd.DataFrame(columns=["team", "date_mp", "game_id_mp"])
        else:
            self.team_games = history.team_game_rows(l0["base"], l0["stats"],
                                                     quiet=self.quiet)
        self.goalies = l0["goalies"][l0["goalies"]["is_starter_game"] == True].copy()  # noqa: E712
        self.builder = FeatureBuilder(self.team_games, self.goalies, l0["dist"],
                                      self.features, self.season, quiet=self.quiet)

        self.say(f"l0: {len(l0['base'])} odehraných zápasů sezóny "
                 f"→ {len(self.team_games)} řádků tým–zápas")
        return self.team_games

    def check_history(self) -> list:
        """Je v historii **každý** zápas sezóny odehraný před dnem sázky? (C2)

        Proti NHL API se kontrolují vrstvy, ze kterých běh čte — `l0.game_list`,
        `l0.game_advanced_stats`, `l0.goalie_tracker`, `l1.games_features`
        (`check_coverage.uplnost_pred_dnem`, tytéž funkce jako krok
        `kontrola`) — a navíc historie v paměti, tedy spárované zápasy, ze
        kterých `FeatureBuilder` featury skutečně počítá.

        🔴 **Proč bez tolerance:** v přípravě je chybějící včerejší zápas
        normální zpoždění zdroje. V den sázky by znamenal featury o zápas
        pozadu — u back-to-backu ``team_b2b = 0`` — a práh λ z kratší
        historie. Nic by nespadlo a vsadilo by se na jiná čísla.

        🔴 **Bez téhle kontroly nesmí být párování zdrojů tolerantní**
        (`history.merge_sources`, C1): tolerance udělala z hlasité chyby
        tichou a tady se zase ozve.

        :raises IncompleteHistory: když některá vrstva zápas před dnem sázky
            nemá; výpis řekne který a jak ho dohnat
        """
        from scripts import check_coverage as cc

        if self.engine is None:
            self.engine = get_engine()
        den = self.game_day.date()
        nalezy, pravda = cc.uplnost_pred_dnem(self.engine, self.season, den,
                                              sched=self.schedule)

        mame = set(pd.to_numeric(self.team_games["game_id_mp"]).dropna().astype("int64"))
        chybi = pravda[~pravda["nhl_game_id"].isin(mame)]
        nalezy.append(cc.Nalez(
            "historie v paměti", len(pravda), len(pravda) - len(chybi),
            cc._stare_a_cerstve(chybi, den),
            poznamka="zápasy, ze kterých FeatureBuilder počítá — jen ty, které "
                     "mají oba zdroje a spárovaly se (C1)",
            jak_dohnat="viz výpis párování výš; obvykle `python main.py priprava`"))
        self.history_check = nalezy

        if not self.quiet:
            self.say(f"úplnost historie před {den} (sezóna {self.season}):")
            cc.vypis(nalezy, 0, cerstve=f"„čerstvé“ = v den sázky ({den}) nebo "
                                        f"později; do historie ještě nepatří.")
        diry = sum(n.diry for n in nalezy if n.blokuje)
        if diry:
            raise IncompleteHistory(
                f"historie před {den} není úplná ({diry} chybějících míst, "
                f"viz výpis) — DNES SE NESÁZÍ. Doplnit data a pustit znovu.")
        self.say(f"✅ historie je úplná: {len(pravda)} dohraných zápasů před {den}")
        return nalezy

    # ── 2. featury a λ ────────────────────────────────────────────────────

    def build_features(self) -> pd.DataFrame:
        """Featury K4 pro oba týmy každého zápasu ze vstupu."""
        self.features_df = self.builder.frame(self.game_json)
        return self.features_df

    def predict(self) -> pd.DataFrame:
        """λ každého týmu a z nich λ_total zápasu.

        ⚠️ Řádek s NaN featurou model nikdy neviděl (L1 ho zahazuje
        ``dropna()``). Vyjde z něj NaN λ a do výběru sázek se nedostane —
        ale ať je to VIDĚT, ne aby to tiše propadlo.
        """
        chybi = self.features_df[self.features].isna().any(axis=1)
        if chybi.any():
            self.say(f"⚠️  {chybi.sum()} z {len(self.features_df)} řádků nemá "
                     f"kompletní featury — na tyhle zápasy se NESÁZÍ:")
            self.say(self.features_df.loc[chybi, ["team", "opponent"]]
                     .to_string(index=False))

        X = sm.add_constant(self.features_df[self.features], has_constant="add")
        self.features_df["lambda_pred"] = self.model.predict(X)

        home = self.features_df[self.features_df["is_home"] == 1]
        away = self.features_df[self.features_df["is_home"] == 0]
        self.games_join = home.merge(
            away, left_on=["team", "opponent"], right_on=["opponent", "team"],
            suffixes=("_home", "_away"))
        self.games_join["lambda_total"] = (
            self.games_join["lambda_pred_home"] + self.games_join["lambda_pred_away"])
        return self.games_join

    def fair_odds(self) -> pd.DataFrame:
        """Fair kurzy na liniích. Vzorec žije v `bt.goal_probs()`, aby produkce
        a backtest nemohly počítat každý jinak — dřív měl trénink
        ``poisson.pmf`` useknuté na 12 gólech a produkce plný ``poisson.cdf``."""
        rows = []
        for _, g in self.games_join.iterrows():
            probs = bt.goal_probs(g["lambda_total"], lines=FAIR_ODDS_LINES)
            for line in FAIR_ODDS_LINES:
                rows.append({
                    "home_team": g["team_home"],
                    "away_team": g["opponent_home"],
                    "goal_line": line,
                    "fair_over": 1 / probs[f"over_{line}"],
                    "fair_under": 1 / probs[f"under_{line}"],
                })
        return pd.DataFrame(rows)

    # ── 3. krok 1 varianty A: práh λ ──────────────────────────────────────

    def threshold(self) -> float:
        """Kvantil λ zápasů odehraných **do předchozího dne téže sezóny**.

        Postup:

        1. vezmi odehrané zápasy běžící sezóny z `l1.games_features`
        2. spočítej jim λ **týmž modelem** (v1), jakým se počítá λ
           nadcházejícího zápasu — kdyby se lišil, srovnávalo by se jablko
           s hruškou
        3. práh = kvantil z λ zápasů striktně PŘED dnem, na který se sází

        🔴 Tři věci, které se nesmí udělat jinak:

        * **jeden práh na celý herní den**, ne na zápas (opraveno 15. 9. 2026;
          po zápasech to produkce nespočítá — pořadí uvnitř dne je artefakt)
        * **historie končí předchozím dnem** — zápasy hrané dnes dřív večer se
          nezapočítávají, i když jsou dohrané; backtest je taky nezapočítal
        * **práh z minulé sezóny NEPOUŽÍVAT** — skórování se mezi sezónami
          posouvá, takže by propustil řádově jiný podíl zápasů, než s jakým
          pravidlo počítá

        ⚠️ Předpoklad: L1 běžící sezóny je aktuální. Když zaostane, spočítá se
        práh z kratší historie — tiše a špatným směrem. Proto se vypisuje,
        kolik zápasů v historii je a k jakému datu.
        """
        l1_all = pd.read_sql_table("games_features", con=self.engine, schema="l1")
        l1_season = l1_all[l1_all["season"] == self.season]
        self.say(f"l1.games_features: {len(l1_season)} odehraných zápasů sezóny "
                 f"{self.season}, poslední {l1_season['date_et'].max()}")

        if l1_season.empty:
            self.lam_thr = float("nan")
            self.say(f"⚠️  L1 nemá pro sezónu {self.season} žádný zápas — "
                     f"práh nejde spočítat, DNES SE NESÁZÍ.")
            return self.lam_thr

        rows = ev.to_team_rows(l1_season, self.features)
        rows["lambda_team"] = self.model.predict(
            sm.add_constant(rows[self.features], has_constant="add"))

        h = (rows[rows["is_home"] == 1][["game_id", "lambda_team", "date_et"]]
             .rename(columns={"lambda_team": "lambda_home"}))
        a = (rows[rows["is_home"] == 0][["game_id", "lambda_team"]]
             .rename(columns={"lambda_team": "lambda_away"}))
        played = h.merge(a, on="game_id", how="inner")
        played["lambda_total"] = played["lambda_home"] + played["lambda_away"]

        self.lam_thr = bt.lambda_threshold_at(played, as_of=self.game_day)

        hist_n = (pd.to_datetime(played["date_et"]) < self.game_day).sum()
        self.say(f"zápasů v historii (striktně před {self.game_day.date()}): {hist_n}")
        self.say(f"práh λ (q = {bt.LAMBDA_QUANTILE:.0%}): "
                 f"{self.lam_thr if pd.notna(self.lam_thr) else 'NEDOSTUPNÝ'}")
        if pd.isna(self.lam_thr):
            self.say(f"\n⚠️  Historie je kratší než {bt.LAMBDA_MIN_HISTORY} zápasů — "
                     f"DNES SE NESÁZÍ.\n    Není to chyba: prvních ~5 týdnů sezóny "
                     f"pravidlo nesází vůbec (naměřeno 2023/24–2025/26: první sázka "
                     f"8.–11. 11.). Pro sezónu se startem 29. 9. to vychází "
                     f"na 31. 10. – 4. 11.")
        return self.lam_thr

    # ── 4. kurzy a edge ───────────────────────────────────────────────────

    def odds(self) -> pd.DataFrame:
        """Kurzy sázkovek na nadcházející zápasy.

        Když se ``book_odds`` předaly do běhu, použijí se; jinak se stáhnou.
        To druhé je jediný článek řetězce, který se nedá ověřit jinak než
        naživo — proto se dá obejít.

        🔴 **V běhu jde hned po :meth:`load_input`** (B2, 1. 10. 2026), ne až
        za featurami: snímek cen se zpětně stáhnout nedá, takže nesmí
        záviset na tom, jestli projde historie nebo predikce. Potřebuje jen
        ``game_day`` ze vstupu.

        Proběhl-li krok `kurzy` nedávno (do ``oddsportal.snimek_platnost_min``
        minut) a pokrývá všechny zápasy vstupu, vezme se jeho snímek
        (`uo.cerstvy_snimek`) a OddsPortal se znovu nenačítá. Do 10. 10. 2026
        se stahovalo vždy — pět minut po kroku `kurzy` tedy 11 stránek
        znovu, s 264 z 264 kurzů beze změny.
        """
        if self.book_odds is None:
            from scripts.pipeline import upcoming_odds as uo
            ids = [g.get("nhl_game_id") for g in self.game_json["games"]]
            self.book_odds = uo.fetch(game_day=self.game_day, davka=self.davka,
                                      snimek_pro=ids if all(ids) else None,
                                      quiet=self.quiet)
        self.say(f"kurzy: {len(self.book_odds)} řádků (zápas × linie)")
        return self.book_odds

    def evaluate(self) -> pd.DataFrame:
        """De-vig, edge, strana sázky. Vzorce jsou v `scripts/utils/betting.py`,
        aby backtest neměřil jiné sázky, než produkce doporučuje.

        ``over_book`` / ``under_book`` se nesou dál záměrně — bez jména
        sázkovky se sázka nedá podat. Notebook je do 17. 9. 2026 vypisoval
        v lístku, ale nikdy je neměl: kurzy se stahovaly jako sbalený řádek
        bez jména. Neprojevilo se to, protože ta buňka nikdy neběžela s daty.
        """
        book = self.book_odds.rename(columns={"over": "book_over",
                                              "under": "book_under"})
        bets_df = self.fair_odds().merge(
            book[["home_team", "away_team", "goal_line", "book_over", "book_under",
                  "over_book", "under_book", "n_books"]],
            on=["home_team", "away_team", "goal_line"], how="inner",
        )

        edges = bt.add_edges(
            bets_df.rename(columns={"book_over": "real_book_over",
                                    "book_under": "real_book_under"}),
            model_over="fair_over", model_under="fair_under",
            book_over="real_book_over", book_under="real_book_under",
        )
        merged = edges.merge(
            self.games_join[["team_home", "team_away", "lambda_total"]],
            left_on=["home_team", "away_team"], right_on=["team_home", "team_away"],
            how="left",
        )
        merged["model_vs_line"] = merged["lambda_total"] - merged["goal_line"]
        # Práh je jedno číslo na celý herní den — tentýž pro všechny zápasy.
        merged["lam_thr"] = self.lam_thr
        self.merged = merged
        return merged

    # ── 5. krok 2 varianty A: výběr ───────────────────────────────────────

    def select(self) -> pd.DataFrame:
        """Krok 2 varianty A: linie, strana a mez edge ze `strategy.yaml`, λ_total ≤ práh.

        Klíčem je dvojice týmů, ne NHL ID — zápas se ještě neodehrál.

        ⚠️ Když je ``lam_thr`` NaN, neprojde nic (porovnání s NaN je False).
        To je záměr: „práh se nedá spočítat" znamená „dnes se nesází",
        ne „práh je nula".
        """
        m = self.merged
        na_lince = (m["goal_line"] == bt.VARIANT_A_LINE) & (m["bet_side"] == bt.VARIANT_A_SIDE)
        self.say(f"kandidátů na {bt.VARIANT_A_LINE} {str(bt.VARIANT_A_SIDE).upper()}: "
                 f"{na_lince.sum()}")
        self.say(f"z toho edge > {bt.MIN_EDGE}: "
                 f"{(na_lince & (m['best_edge'] > bt.MIN_EDGE)).sum()}")
        self.bets = bt.select_variant_a(m, game_key=["home_team", "away_team"])
        self.say(f"z toho i pod prahem λ → SÁZÍ SE: {len(self.bets)}")
        return self.bets

    def overview(self) -> pd.DataFrame:
        """Všechny dnešní zápasy na sázené lince — i ty, na které se nesází.

        Je z toho vidět, **proč** zápas neprošel: ``pod_prahem`` False znamená
        „není to nezvykle nízkoskórový zápas", malý ``best_edge`` znamená
        „cena není dost dobrá". Bez toho je prázdný výstup nerozlišitelný
        od rozbitého scrapu.
        """
        p = self.merged[self.merged["goal_line"] == bt.VARIANT_A_LINE].copy()
        p["pod_prahem"] = p["lambda_total"] <= p["lam_thr"]
        p["edge_ok"] = p["best_edge"] > bt.MIN_EDGE
        p["SÁZKA"] = p["pod_prahem"] & p["edge_ok"] & (p["bet_side"] == bt.VARIANT_A_SIDE)
        return p[["home_team", "away_team", "lambda_total", "lam_thr", "pod_prahem",
                  "bet_side", "best_edge", "edge_ok", f"real_book_{bt.VARIANT_A_SIDE}",
                  "SÁZKA"]] \
            .sort_values("lambda_total")

    def ticket(self) -> pd.DataFrame:
        """Sázkový lístek — co a za kolik podat.

        Ploché sázení, `bt.STAKE_CZK` na sázku (rozhodnuto 16. 9. 2026).

        ⚠️ **Sázka se během sezóny nemění** a nepřepočítává podle toho, jak se
        daří. V tom je celé ploché sázení: nezávisí ani na počtu sázek
        v sezóně (dopředu ho neznáme a kolísá násobně), ani na dosavadním
        výsledku.

        🔴 **Nedohánět ztráty.** I ve scénáři bez jakékoli výhody je medián
        konce sezóny nula, ale průběžný propad bývá hluboký. Propad NENÍ
        konečná ztráta — sezóna se z něj většinou vrátí. Zvyšovat sázku
        uprostřed propadu je jediný
        spolehlivý způsob, jak z dočasného propadu udělat trvalou ztrátu.
        """
        if self.bets is None or self.bets.empty:
            self.say(f"\nNa {self.game_day.date()} se nesází — žádný zápas "
                     f"neprošel pravidlem.")
            self.say("(Zkontrolujte přehled výš: je to prahem λ, nebo edgem?)")
            return pd.DataFrame()

        t = self.bets[["home_team", "away_team", "goal_line", "bet_side",
                       "lambda_total", "lam_thr", "best_edge",
                       "real_book_under", "under_book"]].copy()
        t["sázka_Kč"] = bt.STAKE_CZK
        t["možná_výhra_Kč"] = (t["real_book_under"] - 1) * bt.STAKE_CZK
        self.say(f"\n{'':─<74}")
        self.say(f"SÁZKOVÝ LÍSTEK na {self.game_day.date()} — "
                 f"{len(t)} sázek à {bt.STAKE_CZK:,.0f} Kč"
                 .replace(",", " "))
        self.say(f"celkem vsazeno: {len(t) * bt.STAKE_CZK:,.0f} Kč"
                 .replace(",", " "))
        return t

    # ── 6. zápis ──────────────────────────────────────────────────────────

    def to_db(self, conn_string: str | None = None) -> None:
        """Zápis do `l2` — doporučené sázky a featury, ze kterých vyšly.

        `l2.valuation_bets` drží **skutečně doporučené sázky** se vším, z čeho
        jejich vhodnost plyne: λ_total, práh toho dne, edge, kurz **i sázkovku**.
        Výsledek se doplní později (`scripts/pipeline/settlement.py`), jakmile
        je zápas dohraný.

        🔴 **Kurz a práh v okamžiku doporučení jsou NENÁVRATNÉ údaje.** Kurz se
        do zápasu pohne a práh λ se den ode dne mění. Co se nezapíše teď, se
        zpětně nezrekonstruuje — proto se zapisuje i sázka, která se
        nakonec třeba nepodá.

        ⚠️ ``stake_czk`` se ukládá **jako hodnota**, ne jako odkaz na konstantu.
        Kdyby se `bt.STAKE_CZK` někdy změnila, staré řádky musí zůstat
        vyhodnocené původní sázkou, jinak přestane sedět historické ROI.
        """
        conn_string = conn_string or get_conn_string()

        if self.bets is None or self.bets.empty:
            self.say("žádná doporučená sázka — do l2.valuation_bets se nezapisuje nic")
        else:
            b = self.bets
            strana = b["bet_side"]
            sazky = pd.DataFrame({
                "game_date": self.game_day.date(),
                "home_team": b["home_team"],
                "away_team": b["away_team"],
                "goal_line": b["goal_line"],
                "bet_side": strana,
                "source": "prod_v1",
                "season": self.season,
                "lambda_total": b["lambda_total"],
                "lam_thr": b["lam_thr"],
                "best_edge": b["best_edge"],
                "model_prob": np.where(strana == "under",
                                       b["model_prob_under"], b["model_prob_over"]),
                "book_prob": np.where(strana == "under",
                                      b["book_prob_under"], b["book_prob_over"]),
                "odds": np.where(strana == "under",
                                 b["real_book_under"], b["real_book_over"]),
                "bookmaker": np.where(strana == "under",
                                      b["under_book"], b["over_book"]),
                "n_books": b["n_books"],
                "stake_czk": bt.STAKE_CZK,
            })
            upsert_dataframe_to_postgres(
                df=sazky, table_name="valuation_bets",
                primary_key=["game_date", "home_team", "away_team",
                             "goal_line", "bet_side", "source"],
                schema="l2", conn_string=conn_string)

        # ── featury, ze kterých λ vyšlo ──────────────────────────────────
        feat = self.features_df.rename(columns=DB_COLUMN_NAME).copy()
        chtene = [DB_COLUMN_NAME.get(f, f) for f in self.features]
        feat = feat[chtene + ["team", "opponent", "lambda_pred"]]
        feat["date"] = str(self.game_day.date())
        feat["source"] = "prod_v1"   # odlišeno od baseline ('prod')
        upsert_dataframe_to_postgres(
            df=feat, table_name="team_lambda_predictions",
            primary_key=["team", "opponent", "date", "source"],
            schema="l2", conn_string=conn_string)

    # ── celý běh najednou ─────────────────────────────────────────────────

    def run(self, *, write_db: bool = False) -> pd.DataFrame:
        """Všechny kroky za sebou. `main.py` volá tohle, notebook po krocích.

        Pořadí podle nevratnosti: kurzy hned po vstupu (B2), kontrola
        úplnosti historie (C2) před prvním výpočtem.
        """
        self.load_model()
        self.load_input()
        self.odds()
        self.load_l0()
        self.check_history()
        self.build_features()
        self.predict()
        self.threshold()
        self.evaluate()
        self.select()
        ticket = self.ticket()
        if write_db:
            self.to_db()
        return ticket
