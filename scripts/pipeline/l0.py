"""L0 — sběr surových dat. Čtyři zdroje, čtyři funkce.

Přepsáno z notebooků do modulu 17. 9. 2026, aby `main.py` a notebooky volaly
**týž kód**. Notebooky zůstávají prototypy: jedna buňka na krok.

🔴 **L0 je věrné zrcadlo svých zdrojů.** NHL ID se do tabulek z BetExploreru
neukládá — párování patří až do L1 (`scripts/pipeline/history.py`). Jinak by
se do surové vrstvy zapekl odhad, který se nedá přezkoumat.

Pořadí je věcné
---------------
``vysledky`` musí být první: `l0.game_list` je to, na co navazuje všechno
ostatní, a scrape kurzů z něj čte seznam zápasů.

Inkrementálnost
---------------
Všechny čtyři berou to, co v databázi **chybí**, ne „co nově přibylo".
Rozdíl je podstatný: podle „nově přibylo" by jedno selhání znamenalo trvalou
díru, kdežto takhle se výpadek dožene sám.

⚠️ **`vysledky` má jako jediný tvrdý dosah zpět.** Čistá cesta
`/hockey/usa/nhl/results/` v běžící sezóně ukazuje **jen aktuální kalendářní
měsíc** (v zóně stránky). Zápasy z konce předchozího měsíce, které denní běh
nestihl, si `vysledky` dohledá sám na stránkách jejich domácích týmů
(`_zachrana_cilena`). Na starší a větší díru je `zachrana_vysledky()`
(32 dotazů, dosah zhruba půl sezóny). Viz `docs/SCRAPING.md`.
"""

from __future__ import annotations

import pandas as pd

from scripts.utils import betexplorer as bx
from scripts.utils import betting as bt
from scripts.utils import goalies as gl
from scripts.utils import moneypuck as mp
from scripts.utils import nhl_api as na
from scripts.utils.config import get_conn_string, get_engine, get_setting
from scripts.utils.dates import current_season_start_year, normalize_date
from scripts.utils.db_upsert import upsert_dataframe_to_postgres
from scripts.utils.teams import TEAM_ABBRS, TEAM_MAP


def _say(msg: str, quiet: bool = False) -> None:
    """Výpis průběhu, umlčitelný přes ``quiet``.

    Notebook si mezivýsledky zobrazuje sám (vrácený DataFrame), takže by
    dvojí výpis jen překážel; `main.py` naopak chce vidět, co se děje.
    """
    if not quiet:
        print(msg)


# ──────────────────────────────────────────────────────────────────────────
#  1. Výsledky odehraných zápasů → l0.game_list
# ──────────────────────────────────────────────────────────────────────────

def vysledky(*, season_start_year: int | None = None, engine=None,
             write_db: bool = True, quiet: bool = False) -> pd.DataFrame:
    """Které zápasy se odehrály, kdy a jak dopadly.

    Práce je rozdělená mezi dva zdroje podle toho, kdo co ví nejlíp:

    * **NHL API** — které zápasy patří do základní části (``gameType == 2``),
      datum a skóre. Oficiální zdroj, žádné parsování HTML.
    * **BetExplorer**, čistá cesta ``/results/`` — pouze
      ``betexplorer_match_id``. Je to primární klíč `l0.game_list` i spojovací
      klíč na kurzy; NHL API ho nezná a odvodit se nedá.

    Denní běh = **1 dotaz na BetExplorer + 1–4 na NHL API**. Dřív se stahovala
    celá sezóna (~1 MB, 1 312 zápasů) při každém běhu.

    Dohraný zápas, který na stránce není, se řeší ve dvou krocích:

    1. **Je už v `l0.game_list`?** Pak to díra není (`_uz_v_databazi`). Dřív se
       takový zápas hlásil jako chybějící a radila se záchranná cesta.
    2. **Není ani tam** → cílená záchrana ze stránek domácích týmů
       (`_zachrana_cilena`). Typicky po přelomu měsíce: časné zápasy
       posledního dne měsíce se dohrají až po denním běhu a druhý den je
       stránka, která ukazuje jen nový měsíc, už nevypíše. Co nedohledá ani
       záchrana, se vypíše 🔴 a zachytí to kontrola úplnosti před sázkou.
    """
    engine = engine or get_engine()
    rok = season_start_year or current_season_start_year()
    season = na.season_label(rok)
    days_back = get_setting("results.days_back")
    delay_s = get_setting("results.nhl_api_delay_s")
    _say(f"sezóna {season} | okno zpět {days_back} dnů", quiet)

    days = na.days_to_check(engine, rok, days_back=days_back)
    _say(f"dnů ke kontrole: {len(days)}"
         + (f" ({days[0]} … {days[-1]})" if days else ""), quiet)
    if not days:
        _say("mimo sezónu nebo databáze aktuální — není co dělat", quiet)
        return pd.DataFrame()

    sched = na.fetch_days(days, delay_s=delay_s)
    played = na.finished_regular_season(sched)
    _say(f"NHL API vrátilo {len(sched)} zápasů, z toho dohraná základní část: "
         f"{len(played)}", quiet)
    if played.empty:
        return pd.DataFrame()

    web = bx.fetch_recent_results(rok)
    web["date"] = web["date_raw"].apply(normalize_date, season_start_year=rok)
    _say(f"stránka BetExploreru vrátila {len(web)} zápasů", quiet)
    assert web["date"].notna().all(), "u některého zápasu se nepodařilo přečíst datum"
    assert web["betexplorer_match_id"].notna().all(), "u některého zápasu chybí ID v URL"

    paired = bx.pair_with_nhl_schedule(web, played)
    _say(f"spárováno {len(paired)} z {len(web)} zápasů na stránce", quiet)
    if len(paired):
        # ⚠️ Datum z BetExploreru je v zóně prohlížeče, takže večerní americký
        # zápas přeteče na další den. Dlouhodobě je posun +1 u 87 % zápasů;
        # výrazný odklon znamená rozjeté zóny.
        _say(f"posun data o +1 den: {(paired['day_shift'] == 1).mean():.0%} "
             f"(dlouhodobě 87 %)", quiet)

    chybi = played[~played["nhl_game_id"].isin(paired["nhl_game_id"])]
    if len(chybi):
        chybi = chybi[~chybi["nhl_game_id"].isin(_uz_v_databazi(engine, season, played))]
    if len(chybi):
        _say(f"\n⚠️  {len(chybi)} dohraných zápasů není na stránce ani v databázi:", quiet)
        _say(chybi[["date_et", "home_team", "away_team", "score"]]
             .to_string(index=False), quiet)
        zachrana = _zachrana_cilena(chybi, rok, quiet)
        _say(f"   ze stránek týmů dohledáno {len(zachrana)} z {len(chybi)}", quiet)
        if len(zachrana):
            paired = pd.concat([paired, zachrana], ignore_index=True)
        chybi = chybi[~chybi["nhl_game_id"].isin(zachrana["nhl_game_id"])]
        if len(chybi):
            _say(f"🔴 {len(chybi)} zápasů se nedohledalo ani na stránkách týmů:", quiet)
            _say(chybi[["date_et", "home_team", "away_team", "score"]]
                 .to_string(index=False), quiet)
            _say("   → plná záchrana: `l0.zachrana_vysledky()`; do té doby se "
                 "kvůli neúplné historii nesází", quiet)

    df = paired.rename(columns={"betexplorer_match_id": "game_id"}).copy()
    df["season"] = season
    out = df[["game_id", "teams", "score", "date", "season"]].sort_values("date")
    assert out["game_id"].is_unique, "game_id není unikátní"
    assert out["season"].eq(season).all(), "zápas z jiné sezóny než scrapované"

    have = pd.read_sql("select game_id from l0.game_list where season = %(s)s",
                       engine, params={"s": season})["game_id"]
    _say(f"k zápisu {len(out)} řádků, z toho nových "
         f"{(~out['game_id'].isin(have)).sum()}", quiet)

    if write_db and not out.empty:
        upsert_dataframe_to_postgres(
            df=out, table_name="game_list", primary_key=["game_id"],
            schema="l0", conn_string=get_conn_string())
    return out


def _uz_v_databazi(engine, season: str, played: pd.DataFrame) -> pd.Series:
    """NHL ID dohraných zápasů, které už v `l0.game_list` jsou.

    `l0.game_list` NHL ID nenese (L0 je zrcadlo zdroje), takže se uložené
    řádky párují na rozpis týmž pravidlem jako stránka: domácí, hosté, datum
    s posunem 0 nebo +1 den a skóre.
    """
    db = pd.read_sql(
        "select game_id, teams, score, date from l0.game_list where season = %(s)s",
        engine, params={"s": season})
    if db.empty:
        return pd.Series(dtype="int64")
    db[["home_team", "away_team"]] = db["teams"].str.split(" - ", n=1, expand=True)
    db = db.rename(columns={"game_id": "betexplorer_match_id"})
    return bx.pair_with_nhl_schedule(db, played)["nhl_game_id"]


def _zachrana_cilena(chybi: pd.DataFrame, rok: int, quiet: bool = False) -> pd.DataFrame:
    """Dohledá chybějící zápasy na stránkách jejich **domácích** týmů.

    Na rozdíl od `zachrana_vysledky()` se neptá na všech 32 týmů, jen na ty,
    kterých se díra týká: sitemapa a jedna stránka na tým. Páruje se týmž
    pravidlem jako výpis sezóny, ale jen proti chybějícím zápasům, takže
    nic jiného nepřidá.
    """
    abbrs = sorted(set(chybi["home_abbr"]))
    _say(f"   → cílená záchrana ze stránek týmů: {', '.join(abbrs)}", quiet)
    web = bx.fetch_all_team_results(abbrs=abbrs)
    web = web[web["stage"].fillna("").str.endswith("Main")].copy()
    web["date"] = web["date_raw"].apply(normalize_date, season_start_year=rok)
    return bx.pair_with_nhl_schedule(web, chybi)


def zachrana_vysledky(*, season_start_year: int | None = None, engine=None,
                      quiet: bool = False) -> pd.DataFrame:
    """Záchranná cesta pro díru starší než dosah ``/results/``.

    Bere rozpisy jednotlivých týmů (``/hockey/team/{slug}/{id}/results/``),
    což je taky čistá cesta: **32 dotazů**, dosah ~50 zápasů na tým, tedy
    ~59 % sezóny. Na ještě starší díru zbývá `bx.fetch_results()` — zakázaná
    cesta, **vědomě a jednou**, ne z cronu.

    Nic nezapisuje; vrací, co v databázi chybí, aby se na to dalo podívat.
    """
    engine = engine or get_engine()
    rok = season_start_year or current_season_start_year()
    season = na.season_label(rok)
    delay_s = get_setting("results.nhl_api_delay_s")

    played_all = na.finished_regular_season(na.fetch_season(rok, delay_s=delay_s))
    # Tolerantně: záchrana se pouští, když něco chybí, a MoneyPuck zrovna
    # zaostávat smí. Zápas, který MoneyPuck ještě nemá, se tu ukáže jako
    # chybějící, i když v `l0.game_list` je — nic se nezapisuje, jen vrací.
    known = bx.nhl_id_mapping(engine, season=season, allow_unmatched=True)
    missing = played_all[~played_all["nhl_game_id"].isin(known["nhl_game_id"])]
    _say(f"sezóna {season}: NHL API hlásí {len(played_all)} dohraných zápasů "
         f"základní části, v databázi je {len(known)}, chybí {len(missing)}", quiet)
    if missing.empty:
        return pd.DataFrame()

    # `TEAM_MAP` obsahuje i zaniklou Arizonu, takže se berou jen týmy z rozpisu
    # dané sezóny — jinak by se ptalo i na stránku vracející zápasy 2023/24.
    web = bx.fetch_all_team_results(
        abbrs=set(played_all["home_abbr"]) | set(played_all["away_abbr"]))
    web = web[web["stage"].fillna("").str.endswith("Main")].copy()
    web["date"] = web["date_raw"].apply(normalize_date, season_start_year=rok)
    paired = bx.pair_with_nhl_schedule(web, played_all)
    nove = paired[~paired["betexplorer_match_id"].isin(known["betexplorer_match_id"])]
    _say(f"ze stránek týmů: {len(web)} zápasů, spárováno {len(paired)}, "
         f"v databázi chybí {len(nove)}", quiet)
    return nove


# ──────────────────────────────────────────────────────────────────────────
#  2. MoneyPuck → l0.game_advanced_stats
# ──────────────────────────────────────────────────────────────────────────

#: Přejmenování sloupců MoneyPucku na konvenci projektu. Zdroj má řádek na
#: tým a zápas se sufixy ``_for`` / ``_against``; filtr `load_team_games`
#: nechává řádek domácího týmu, takže ``_for`` = domácí, ``_against`` = hosté.
_MP_RENAME = {
    "x_goals_percentage": "home_x_goals_percentage",
    "corsi_percentage": "home_corsi_percentage",
    "fenwick_percentage": "home_fenwick_percentage",
    "x_on_goal_for": "home_x_on_goal", "x_on_goal_against": "away_x_on_goal",
    "x_goals_for": "home_x_goals", "x_goals_against": "away_x_goals",
    "flurry_adjustedx_goals_for": "home_flurry_adjustedx_goals",
    "flurry_adjustedx_goals_against": "away_flurry_adjustedx_goals",
    "shots_on_goal_for": "home_shots_on_goal",
    "shots_on_goal_against": "away_shots_on_goal",
    "missed_shots_for": "home_missed_shots",
    "missed_shots_against": "away_missed_shots",
    "blocked_shot_attempts_for": "home_blocked_shot_attempts",
    "blocked_shot_attempts_against": "away_blocked_shot_attempts",
    "shot_attempts_for": "home_shot_attempts",
    "shot_attempts_against": "away_shot_attempts",
    "goals_for": "home_goals", "goals_against": "away_goals",
    "rebounds_for": "home_rebounds", "rebounds_against": "away_rebounds",
    "rebound_goals_for": "home_rebound_goals",
    "rebound_goals_against": "away_rebound_goals",
    "penalties_for": "home_penalties", "penalties_against": "away_penalties",
    "penality_minutes_for": "home_penalty_minutes",
    "penality_minutes_against": "away_penalty_minutes",
    "face_offs_won_for": "home_face_offs_won",
    "face_offs_won_against": "away_face_offs_won",
    "takeaways_for": "home_takeaways", "takeaways_against": "away_takeaways",
    "giveaways_for": "home_giveaways", "giveaways_against": "away_giveaways",
    "low_danger_shots_for": "home_low_danger_shots",
    "low_danger_shots_against": "away_low_danger_shots",
    "medium_danger_shots_for": "home_medium_danger_shots",
    "medium_danger_shots_against": "away_medium_danger_shots",
    "high_danger_shots_for": "home_high_danger_shots",
    "high_danger_shots_against": "away_high_danger_shots",
    "low_dangerx_goals_for": "home_low_danger_x_goals",
    "low_dangerx_goals_against": "away_low_danger_x_goals",
    "medium_dangerx_goals_for": "home_medium_danger_x_goals",
    "medium_dangerx_goals_against": "away_medium_danger_x_goals",
    "high_dangerx_goals_for": "home_high_danger_x_goals",
    "high_dangerx_goals_against": "away_high_danger_x_goals",
    "low_danger_goals_for": "home_low_danger_goals",
    "low_danger_goals_against": "away_low_danger_goals",
    "medium_danger_goals_for": "home_medium_danger_goals",
    "medium_danger_goals_against": "away_medium_danger_goals",
    "high_danger_goals_for": "home_high_danger_goals",
    "high_danger_goals_against": "away_high_danger_goals",
}

_MP_ZAKLAD = ["game_id", "date", "season", "home_team", "away_team"]

_MP_VELICINY = [
    "goals", "x_goals", "x_goals_percentage", "corsi_percentage",
    "fenwick_percentage", "x_on_goal", "flurry_adjustedx_goals",
    "shots_on_goal", "missed_shots", "blocked_shot_attempts", "shot_attempts",
    "rebounds", "rebound_goals", "penalties", "penalty_minutes",
    "face_offs_won", "takeaways", "giveaways",
    "low_danger_shots", "medium_danger_shots", "high_danger_shots",
    "low_danger_x_goals", "medium_danger_x_goals", "high_danger_x_goals",
    "low_danger_goals", "medium_danger_goals", "high_danger_goals",
]


def moneypuck(*, season_start_year: int | None = None, write_db: bool = True,
              quiet: bool = False) -> pd.DataFrame:
    """Pokročilé statistiky zápasů z MoneyPucku.

    Stažení je **podmíněné** přes ``If-Modified-Since``: když se zdroj
    nezměnil, přijde 304 a nula bajtů (0,3 s). Volat se tedy smí při každém
    běhu.

    ⚠️ **Proč to není kosmetika:** 4. 9. 2026 ležel na disku výtisk
    z 18. 4. 2026, zatímco zdroj byl z 15. 6. 2026 — a kdo notebook pustil,
    netušil, jak stará data čte.
    """
    from scripts.utils.dates import add_season_column

    rok = season_start_year or current_season_start_year()
    path, refreshed = mp.download()
    _say(f"{path}", quiet)
    _say("staženo znovu" if refreshed
         else "beze změny (304) — na disku zůstal původní soubor", quiet)
    _say(f"soubor je {mp.local_age_days():.1f} dne starý", quiet)

    df = mp.load_team_games(season=rok)
    _say(f"{len(df)} zápasů základní části sezóny {rok}/{rok + 1}", quiet)
    if df.empty:
        return df

    df["date_for"] = df["gameDate"].astype(str).apply(normalize_date)
    df = add_season_column(df, "date_for")
    df["playerTeam"] = df["playerTeam"].replace(TEAM_MAP)
    df["opposingTeam"] = df["opposingTeam"].replace(TEAM_MAP)
    df = df.rename(columns={"playerTeam": "home_team", "opposingTeam": "away_team"})
    df["date"] = df["gameDate"].astype(str).apply(normalize_date)
    # camelCase → snake_case, jednotně pro celý zdroj.
    df.columns = (df.columns.str.replace(r"(?<!^)(?=[A-Z])", "_", regex=True)
                  .str.lower())

    # Procenta jsou v MoneyPucku vždy z pohledu `_for` týmu, takže protějšek
    # je doplněk do jedné — dopočítá se, ať je tabulka symetrická.
    for kind in ("x_goals", "corsi", "fenwick"):
        df[f"away_{kind}_percentage"] = 1 - df[f"{kind}_percentage"]

    df = df.rename(columns=_MP_RENAME)
    sloupce = _MP_ZAKLAD[:4] + [f"home_{v}" for v in _MP_VELICINY] \
        + ["away_team"] + [f"away_{v}" for v in _MP_VELICINY]
    out = df[sloupce].drop_duplicates()

    if write_db and not out.empty:
        upsert_dataframe_to_postgres(
            df=out, table_name="game_advanced_stats", primary_key=["game_id"],
            schema="l0", conn_string=get_conn_string())
    return out


# ──────────────────────────────────────────────────────────────────────────
#  3. Brankáři → l0.goalie_tracker
# ──────────────────────────────────────────────────────────────────────────

def _goalies_from_box(box: dict, team_side: str) -> list[dict]:
    """Řádky brankářů jedné strany z boxscore NHL API."""
    team = box[team_side]["abbrev"]
    opponent = (box["awayTeam"]["abbrev"] if team_side == "homeTeam"
                else box["homeTeam"]["abbrev"])
    home_away = "H" if team_side == "homeTeam" else "A"
    return [{
        "game_id": box["id"], "season": box["season"], "game_date": box["gameDate"],
        "team": team, "opponent": opponent, "home_away": home_away,
        "goalie_id": g["playerId"], "goalie_name": g["name"]["default"],
        "is_starter_game": g.get("starter", False),
        "shots_against": g.get("shotsAgainst"), "goals_against": g.get("goalsAgainst"),
        "saves": g.get("saves"), "save_pct": g.get("savePctg"),
        "toi": g.get("toi"), "decision": g.get("decision"),
    } for g in box["playerByGameStats"][team_side]["goalies"]]


def brankari(*, season_start_year: int | None = None, engine=None,
             write_db: bool = True, quiet: bool = False) -> pd.DataFrame:
    """Kdo který zápas chytal a jak mu to šlo.

    ⚠️ Tohle je **historie**, ne predikce na dnešek. Pravděpodobného brankáře
    na nadcházející zápas NHL API nezná — ten zůstává ruční vstup.

    Stahuje se **inkrementálně** (`gl.games_to_track`): zápas, který
    v `l0.goalie_tracker` chybí, nebo se odehrál v posledních `days_back`
    dnech. Do 17. 9. 2026 tu byl filtr ``gameDate > '2026-03-28'``, který by
    v nové sezóně propustil **každý** zápas.
    """
    from nhlpy import NHLClient
    from tqdm import tqdm

    engine = engine or get_engine()
    rok = season_start_year or current_season_start_year()
    season = na.season_label(rok)
    _say(f"brankáři: sezóna {season}", quiet)

    client = NHLClient()
    vsechny = []
    for team in TEAM_ABBRS:
        sched = client.schedule.team_season_schedule(
            team_abbr=team, season=str(na.season_id(rok)))
        vsechny.extend(sched.get("games", []))

    df_games = pd.DataFrame(vsechny).drop_duplicates(subset="id")
    if df_games.empty:
        _say("rozpis je prázdný — mimo sezónu je to správná odpověď", quiet)
        return pd.DataFrame()
    df_games = df_games[df_games["gameType"] == na.GAME_TYPE_REGULAR]

    # 🔴 Jen DOHRANÉ zápasy. `games_to_track()` bere to, co v databázi chybí —
    # a na začátku sezóny chybí i všechno, co se teprve odehraje. Bez téhle
    # podmínky by se hned první běh pokusil stáhnout boxscore 1 344 zápasů,
    # z nichž žádný neproběhl. Starý filtr `gameDate > '2026-03-28'` to
    # neřešil, jen to náhodou nebylo vidět v dojeté sezóně.
    hotove = df_games["gameState"].isin(na.FINISHED_STATES)
    _say(f"rozpis: {len(df_games)} zápasů základní části, "
         f"z toho dohraných {int(hotove.sum())}", quiet)
    df_games = df_games[hotove]
    if df_games.empty:
        _say("žádný dohraný zápas — sezóna ještě nezačala", quiet)
        return pd.DataFrame()

    df_games = gl.games_to_track(engine, df_games, season,
                                 days_back=get_setting("results.days_back"))
    _say(f"ke stažení: {len(df_games)} zápasů", quiet)
    if df_games.empty:
        return pd.DataFrame()

    rows = []
    for game_id in tqdm(df_games["id"], disable=quiet):
        try:
            box = client.game_center.boxscore(game_id)
            rows += _goalies_from_box(box, "homeTeam")
            rows += _goalies_from_box(box, "awayTeam")
        except Exception as exc:  # noqa: BLE001
            _say(f"❌ game_id {game_id}: {exc}", quiet)

    if not rows:
        return pd.DataFrame()
    out = pd.DataFrame(rows)
    out["team"] = out["team"].replace(TEAM_MAP)
    out["opponent"] = out["opponent"].replace(TEAM_MAP)
    out["season"] = out["season"].astype(str).str[:4] + "/" + out["season"].astype(str).str[4:]
    # Jména se sjednocují na ASCII — databáze je tak drží historicky
    # a opakovaný scrape musí být no-op.
    out["goalie_name"] = out["goalie_name"].str.replace("ä", "a", regex=False)

    if write_db:
        upsert_dataframe_to_postgres(
            df=out, table_name="goalie_tracker",
            primary_key=["game_id", "season", "goalie_id"],
            schema="l0", conn_string=get_conn_string())
    return out


# ──────────────────────────────────────────────────────────────────────────
#  4. Kurzy odehraných zápasů → l0.bet_course_bookmaker
# ──────────────────────────────────────────────────────────────────────────

def kurzy_historie(*, season: str | None = None, engine=None,
                   write_db: bool = True, quiet: bool = False) -> pd.DataFrame:
    """Kurzy **odehraných** zápasů, po jednotlivých sázkovkách.

    ⚠️ **Do denního běhu tohle nepatří.** Rozhodnuto 2. 9. 2026: kurzy
    odehraných zápasů jsou výhradně vstup pro budoucí backtesty, takže stačí
    **čtvrtletně**. Denní režim stahuje každý zápas 3,0× za sezónu místo
    jednou.

    Ukládá se po sázkovkách, ne jedna agregovaná hodnota — „vezmi maximum" je
    sázkařské rozhodnutí, ne vlastnost zdroje. Nejlepší kurz dopočítá
    `bt.best_odds()`.
    """
    from scripts.pipeline.season import current_season

    engine = engine or get_engine()
    season = season or current_season()
    goal_lines = get_setting("scrape.goal_lines")
    _say(f"sezóna {season} | linie {goal_lines}", quiet)

    todo = bx.matches_to_scrape(engine, season)
    _say(f"ke stažení: {len(todo)} zápasů", quiet)
    if todo.empty:
        return pd.DataFrame()
    if not quiet and "reason" in todo:
        _say(todo["reason"].value_counts().to_string(), quiet)

    df_odds, failed = bx.scrape_bookmaker_odds(todo["betexplorer_match_id"],
                                               goal_lines=goal_lines)
    _say(f"staženo: {len(df_odds)} řádků / "
         f"{df_odds['betexplorer_match_id'].nunique()} zápasů", quiet)
    if failed:
        _say(f"nestaženo: {len(failed)} {failed[:10]}", quiet)
    if df_odds.empty:
        return df_odds

    df_odds["season"] = season
    assert not df_odds.duplicated(
        ["betexplorer_match_id", "goal_line", "bookmaker"]).any(), \
        "duplicitní klíč — tentýž zápas se stáhl dvakrát"
    assert df_odds["goal_line"].isin(goal_lines).all(), "linie mimo config.yaml"

    neznamé = set(df_odds["bookmaker"]) - set(bt.BOOKMAKERS)
    if neznamé:
        _say(f"⚠️  sázkovky, které nezná bt.BOOKMAKERS: {neznamé}", quiet)
        _say("   → best_odds() je bez úpravy konstanty ignoruje", quiet)

    # Pojistka proti smíchaným trhům hned po stažení — tady je ještě jasné,
    # odkud data přišla. Jen varuje, nic nezahazuje.
    poplach = bt.mixed_market_check(df_odds)
    if not poplach.empty and poplach["poplach"].any():
        _say("🔴 POPLACH mixed_market_check — podíl overroundů < 1 je nad prahem:",
             quiet)
        _say(poplach.to_string(index=False), quiet)

    if write_db:
        upsert_dataframe_to_postgres(
            df=df_odds, table_name="bet_course_bookmaker",
            primary_key=["betexplorer_match_id", "goal_line", "bookmaker"],
            schema="l0", conn_string=get_conn_string())
    return df_odds
