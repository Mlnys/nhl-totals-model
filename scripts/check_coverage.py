"""Má databáze pro běžící sezónu opravdu všechno? (17. 9. 2026)

::

    python scripts/check_coverage.py                    # běžící sezóna
    python scripts/check_coverage.py --season 2025/2026
    python scripts/check_coverage.py --strict           # exit 1 při díře

Proč to existuje
----------------
Dosavadní kontroly hlídaly, jestli se **výpočet** shoduje
(`check_production_v1.py`). Nehlídaly, jestli jsou v databázi **všechna data**.
To je jiná otázka a v tomhle projektu už jednou bolela: starý scraper bral
seznam zápasů z `l0.bet_course`, takže si vlastní díru zabetonoval a dva
zápasy z 27. 10. 2024 zůstaly bez kurzů, dokud si toho někdo nevšiml ručně.

🔴 **Autoritou na to, co MÁ existovat, je NHL API** — ne počet řádků, ne
„vypadá to plně". Bez nezávislé pravdy se „máme 0 zápasů" nedá odlišit od
„nic se ještě nehrálo" a od „scraper je rozbitý". Přesně tenhle rozdíl
u OddsPortalu čtyři měsíce nikdo neviděl: scraper vracel prázdno a tvářil se,
že je klid.

Co se kontroluje
----------------
====================== ============================= ==========================
vrstva                 co                            proti čemu
====================== ============================= ==========================
`l0.game_list`         odehrané zápasy zákl. části   NHL API
`l0.game_advanced_stats` tytéž zápasy                NHL API
`l0.goalie_tracker`    tytéž zápasy                  NHL API
`l1.games_features`    tytéž zápasy                  průnik obou zdrojů L0
`l0.bet_course_bookmaker` kurzy k odehraným zápasům  `l0.game_list`
`l0.odds_upcoming`     kurzy na nejbližší hrací den  NHL API (rozpis dne)
skóre                  shoda řetězce                 NHL API vs `l0.game_list`
====================== ============================= ==========================

⚠️ **Čerstvá díra není totéž co díra.** Zdroje mají různé zpoždění: MoneyPuck
sype CSV po dávkách, BetExplorer kurzy dokotovává. Chybějící včerejší zápas je
proto normální stav, chybějící zápas z minulého týdne je chyba. Skript to
proto rozlišuje a jako problém hlásí **jen díry starší než `--lag` dnů**.
Bez toho by kontrola svítila červeně pořád a přestalo by se na ni koukat.

⏳ **Ne každá vrstva blokuje sázení.** Kurzy odehraných zápasů
(`l0.bet_course_bookmaker`) jsou jen vstupem budoucích backtestů a stahují se
čtvrtletně, takže díra v nich je v denním provozu očekávaný stav. Hlásí se
(⏳), ale do exit kódu ``--strict`` se nepočítá — jinak by kontrola zastavila
každý denní běh zhruba dva dny po startu sezóny, a to kvůli vrstvě, na které
sázka vůbec nestojí. Tentýž princip jako ``blokuje`` v `check_all.py`.
"""

from __future__ import annotations

import argparse
import sys
import warnings
from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd

warnings.filterwarnings("ignore")
from pathlib import Path  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.pipeline import season as season_mod  # noqa: E402
from scripts.utils import betexplorer as bx  # noqa: E402
from scripts.utils import moneypuck as mp  # noqa: E402
from scripts.utils import nhl_api as na  # noqa: E402
from scripts.utils.config import get_engine  # noqa: E402

#: Kolik dnů zpět se chybějící zápas ještě považuje za normální zpoždění
#: zdroje, ne za díru. Dvojka odpovídá `scrape.days_back` v `config.yaml`.
DEFAULT_LAG = 2

#: Kolik chybějících zápasů se vypíše jmenovitě.
MAX_VYPIS = 10


@dataclass
class Nalez:
    """Výsledek kontroly jedné vrstvy.

    ``chybi`` je seznam trojic ``(nhl_game_id, datum, je_cerstve)``.

    ``blokuje`` říká, jestli díra v téhle vrstvě znamená **nesázet**. Většina
    vrstev ano — featury i práh λ se počítají z nich. Kurzy odehraných zápasů
    ne: jsou jen vstupem budoucích backtestů a stahují se čtvrtletně, takže
    díra v nich je v denním provozu očekávaný stav. Viz :func:`shrnuti`.
    """

    vrstva: str
    melo_byt: int
    mame: int
    chybi: list = field(default_factory=list)
    poznamka: str = ""
    jak_dohnat: str = ""
    blokuje: bool = True

    @property
    def stare(self) -> list:
        """Chybějící zápasy mimo okno zpoždění — tedy skutečné díry."""
        return [x for x in self.chybi if not x[2]]

    @property
    def cerstve(self) -> int:
        """Chybějící zápasy UVNITŘ okna zpoždění — normální stav, ne problém.

        Zdroje mají různé zpoždění, takže chybějící včerejší zápas je
        očekávaný. Bez tohohle rozlišení by kontrola svítila červeně pořád
        a přestalo by se na ni koukat.
        """
        return sum(1 for x in self.chybi if x[2])

    @property
    def diry(self) -> int:
        """Počet skutečných děr (mimo okno zpoždění)."""
        return len(self.stare)

    @property
    def ok(self) -> bool:
        """Je vrstva v pořádku? Čerstvé chybějící zápasy se nepočítají."""
        return self.diry == 0


def _stare_a_cerstve(chybejici: pd.DataFrame, lag_od: date) -> list:
    """Označí každý chybějící zápas příznakem „je to čerstvé"."""
    out = []
    for _, r in chybejici.iterrows():
        d = pd.Timestamp(r["date_et"]).date()
        out.append((int(r["nhl_game_id"]), d, d >= lag_od))
    return out


# ──────────────────────────────────────────────────────────────────────────
#  Zdroj pravdy
# ──────────────────────────────────────────────────────────────────────────

def nhl_pravda(season_start_year: int) -> pd.DataFrame:
    """Dohrané zápasy základní části podle NHL API — 32 dotazů.

    Tohle je jediná nezávislá pravda, kterou máme. Počet zápasů se jako
    kontrola použít **nedá**: od 2026/27 jich je 1 344 místo 1 312, a stejně
    by to neřeklo, KTERÝ chybí.
    """
    sched = na.fetch_season(season_start_year)
    return na.finished_regular_season(sched)


# ──────────────────────────────────────────────────────────────────────────
#  Jednotlivé vrstvy
# ──────────────────────────────────────────────────────────────────────────

def zkontroluj_game_list(engine, pravda: pd.DataFrame, season: str,
                         lag_od: date) -> tuple[Nalez, pd.DataFrame]:
    """`l0.game_list` proti NHL API. Vrací i spárování pro další kontroly."""
    gl = pd.read_sql(
        "select game_id, teams, score, date from l0.game_list where season = %(s)s",
        engine, params={"s": season})

    if gl.empty or pravda.empty:
        nalez = Nalez("l0.game_list", len(pravda), 0,
                      _stare_a_cerstve(pravda, lag_od) if not pravda.empty else [],
                      poznamka="tabulka pro tuhle sezónu zatím nemá nic",
                      jak_dohnat="`python main.py --only vysledky`")
        return nalez, pd.DataFrame()

    be = gl.rename(columns={"game_id": "betexplorer_match_id"}).copy()
    be[["home_team", "away_team"]] = be["teams"].str.split(" - ", expand=True)
    be["date"] = pd.to_datetime(be["date"]).dt.date

    paired = bx.pair_with_nhl_schedule(be, pravda)
    mame = set(paired["nhl_game_id"])
    chybejici = pravda[~pravda["nhl_game_id"].isin(mame)]

    nesparovane = len(be) - len(paired)
    poznamka = ""
    if nesparovane:
        poznamka = (f"⚠️ {nesparovane} řádků `game_list` NEMÁ protějšek v NHL API "
                    f"— buď jiné skóre, nebo zápas mimo základní část")

    return (Nalez("l0.game_list", len(pravda), len(mame),
                  _stare_a_cerstve(chybejici, lag_od), poznamka=poznamka,
                  jak_dohnat="`python main.py --only vysledky`; díra starší než "
                             "~10 herních dnů je nad dosah čisté cesty "
                             "`/results/` a musí přes `bx.fetch_all_team_results()`"),
            paired)


def zkontroluj_podle_nhl_id(engine, pravda: pd.DataFrame, season: str,
                            lag_od: date, *, tabulka: str, sloupec: str,
                            jak_dohnat: str, poznamka: str = "") -> Nalez:
    """Tabulka klíčovaná NHL ID proti NHL API — prostý rozdíl množin."""
    schema, jmeno = tabulka.split(".")
    df = pd.read_sql(
        f"select distinct {sloupec} as gid from {schema}.{jmeno} "
        f"where season = %(s)s", engine, params={"s": season})
    mame = set(df["gid"].astype("int64")) if not df.empty else set()
    chybejici = pravda[~pravda["nhl_game_id"].isin(mame)]
    # Zápas, který v NHL API není (např. přípravný), tabulku nezajímá.
    navic = len(mame - set(pravda["nhl_game_id"]))
    if navic:
        poznamka = (poznamka + f" ⚠️ {navic} zápasů navíc, které NHL API mezi "
                                f"dohranými zápasy základní části nemá").strip()
    return Nalez(tabulka, len(pravda), len(mame & set(pravda["nhl_game_id"])),
                 _stare_a_cerstve(chybejici, lag_od),
                 poznamka=poznamka, jak_dohnat=jak_dohnat)


def zkontroluj_kurzy_historie(engine, paired: pd.DataFrame, season: str,
                              lag_od: date) -> Nalez:
    """Kolik odehraných zápasů má v `l0.bet_course_bookmaker` kurzy.

    ⏳ **Sázení neblokuje.** Kurzy odehraných zápasů jsou výhradně vstupem
    budoucích backtestů a stahují se čtvrtletně (`python main.py --only
    kurzy-historie`), ne denně. Do 29. 9. 2026 se jejich díra počítala do
    exit kódu ``--strict`` — a protože čtvrtletní dávka z definice zaostává,
    zastavila by kontrola každý denní běh zhruba dva dny po startu sezóny.
    """
    if paired.empty:
        return Nalez("l0.bet_course_bookmaker", 0, 0,
                     poznamka="není proti čemu měřit — `game_list` je prázdný",
                     blokuje=False)

    kurzy = pd.read_sql(
        "select betexplorer_match_id, count(distinct bookmaker) as n_books "
        "from l0.bet_course_bookmaker where season = %(s)s "
        "group by betexplorer_match_id", engine, params={"s": season})
    s_kurzy = set(kurzy["betexplorer_match_id"])

    chybejici = paired[~paired["betexplorer_match_id"].isin(s_kurzy)]
    poznamka = ""
    if not kurzy.empty:
        rozlozeni = kurzy["n_books"].value_counts().sort_index()
        poznamka = "sázkovek na zápas: " + ", ".join(
            f"{int(k)}× u {int(v)} zápasů" for k, v in rozlozeni.items())
        malo = int((kurzy["n_books"] < 3).sum())
        if malo:
            poznamka += (f" | ⚠️ {malo} zápasů má míň než 3 sázkovky, takže "
                         f"maximum z nich je systematicky horší cena")

    return Nalez("l0.bet_course_bookmaker", len(paired), len(s_kurzy & set(
        paired["betexplorer_match_id"])),
        _stare_a_cerstve(chybejici, lag_od), poznamka=poznamka,
        jak_dohnat="`python main.py --only kurzy-historie` (čtvrtletní dávka)",
        blokuje=False)


def zkontroluj_l1(engine, pravda: pd.DataFrame, season: str, lag_od: date,
                  l0_hotovo: set) -> Nalez:
    """`l1.games_features` proti tomu, co je v L0 k dispozici.

    ⚠️ Měří se proti **průniku obou zdrojů L0**, ne proti NHL API. L1 spojuje
    `game_list` s `game_advanced_stats`, takže na zápas, který má jen jeden
    z nich, featury nasčítat nemůže — a nebyla by to chyba L1.
    """
    df = pd.read_sql(
        "select distinct game_id as gid from l1.games_features where season = %(s)s",
        engine, params={"s": season})
    mame = set(df["gid"].astype("int64")) if not df.empty else set()
    chybejici = pravda[pravda["nhl_game_id"].isin(l0_hotovo)
                       & ~pravda["nhl_game_id"].isin(mame)]
    return Nalez("l1.games_features", len(l0_hotovo), len(mame & l0_hotovo),
                 _stare_a_cerstve(chybejici, lag_od),
                 poznamka="měřeno proti průniku L0, ne proti NHL API",
                 jak_dohnat="`python main.py --only l1`")


def vrstvy_historie(engine, pravda: pd.DataFrame, season: str,
                    lag_od: date) -> tuple[list[Nalez], pd.DataFrame]:
    """Čtyři vrstvy, ze kterých se počítají featury i práh λ.

    Sdílí ji `main` (krok `kontrola`, okno zpoždění 2 dny) i
    :func:`uplnost_pred_dnem` (krok `sazky`, bez tolerance), aby obě kontroly
    měřily totéž stejným kódem.

    :returns: ``(nálezy, paired)`` — ``paired`` je `l0.game_list` spárovaný
        s NHL API, pro kontroly kurzů a skóre
    """
    nalez_gl, paired = zkontroluj_game_list(engine, pravda, season, lag_od)
    nalezy = [nalez_gl]

    nalezy.append(zkontroluj_podle_nhl_id(
        engine, pravda, season, lag_od,
        tabulka="l0.game_advanced_stats", sloupec="game_id",
        jak_dohnat="`python main.py --only moneypuck`",
        poznamka="MoneyPuck sype CSV po dávkách, zpoždění je normální"))

    nalezy.append(zkontroluj_podle_nhl_id(
        engine, pravda, season, lag_od,
        tabulka="l0.goalie_tracker", sloupec="game_id",
        jak_dohnat="`python main.py --only brankari`"))

    l0_hotovo = set(pravda["nhl_game_id"])
    for n in nalezy[:3]:
        chybi_ids = {x[0] for x in n.chybi}
        l0_hotovo -= chybi_ids
    nalezy.append(zkontroluj_l1(engine, pravda, season, lag_od, l0_hotovo))
    return nalezy, paired


def uplnost_pred_dnem(engine, season: str, den, *,
                      sched: pd.DataFrame | None = None
                      ) -> tuple[list[Nalez], pd.DataFrame]:
    """Je v databázi **každý** zápas sezóny odehraný před dnem sázky? (C2)

    Tatáž kontrola jako krok `kontrola`, jen bez okna zpoždění: díra je
    každý dohraný zápas **striktně před** ``den``. V přípravě se čerstvá
    díra toleruje, protože se ještě dožene; v den sázky už ne — featury by
    vyšly o zápas pozadu (u back-to-backu ``team_b2b = 0``) a práh λ
    z kratší historie. Nic z toho nespadne, jen se tiše vsadí na jiná čísla.

    Navíc se hlídá, že zápas, který se podle rozpisu před ``den`` hrát měl,
    NHL API opravdu vede jako dohraný. Odložený nebo zrušený zápas
    (``schedule_state`` jiný než ``OK``) se jen vypíše — nehrál se, do
    historie nepatří.

    :param den: den, na který se sází (datum NHL API, tedy ET)
    :param sched: hotový rozpis sezóny místo 32 dotazů na NHL API (testy)
    :returns: ``(nálezy, pravda)`` — ``pravda`` = dohrané zápasy základní
        části striktně před ``den``, pro kontrolu historie v paměti
    """
    rok = int(season.split("/")[0])
    den = pd.Timestamp(den).date()
    if sched is None:
        sched = na.fetch_season(rok)
    pravda_vse = na.finished_regular_season(sched)

    zakl = sched[sched["game_type"] == na.GAME_TYPE_REGULAR]
    pred = zakl[pd.to_datetime(zakl["date_et"]).dt.date < den]
    nedohrane = pred[~pred["nhl_game_id"].isin(pravda_vse["nhl_game_id"])]
    mimo_rozpis = nedohrane[nedohrane["schedule_state"] != na.SCHEDULED_OK]
    nedohrane = nedohrane[nedohrane["schedule_state"] == na.SCHEDULED_OK]
    poznamka = ""
    if len(mimo_rozpis):
        poznamka = (f"{len(mimo_rozpis)} zápasů mimo rozpis (odložené / zrušené): "
                    + ", ".join(f"{r.date_et} {r.home_abbr}–{r.away_abbr} "
                                f"({r.schedule_state})"
                                for r in mimo_rozpis.itertuples()))
    hrat_se_mely = len(pred) - len(mimo_rozpis)
    nalezy = [Nalez("NHL API: dohrané před dnem", hrat_se_mely,
                    hrat_se_mely - len(nedohrane),
                    _stare_a_cerstve(nedohrane, den), poznamka=poznamka,
                    jak_dohnat="NHL API zápas ještě neuzavřelo — počkat a pustit "
                               "`python main.py priprava`")]

    # Okno zpoždění = den sázky: všechno dohrané před ním je díra, zápasy
    # v den sázky a později jsou „čerstvé" (u zpětného běhu nad dohranou
    # sezónou) a sázení neblokují.
    vrstvy, _ = vrstvy_historie(engine, pravda_vse, season, den)
    nalezy += vrstvy
    pravda = pravda_vse[pd.to_datetime(pravda_vse["date_et"]).dt.date < den]
    return nalezy, pravda


def zkontroluj_kurzy_budouci(engine, season: str) -> Nalez:
    """Které zápasy nejbližšího hracího dne nemají stažené kurzy?

    Rozpis dne z NHL API se s `l0.odds_upcoming` páruje přes
    ``nhl_game_id``, které tam zapisuje `uo.scrape()` z téhož párování.
    Je tedy vidět, **který** zápas kurzy nemá, i s dávkou a začátkem
    v našem čase. Zápas, který už začal, se dohnat nedá — kurzy na něj
    OddsPortal po výkopu nevypisuje.

    ⏳ ``blokuje=False``: kurzy se stahují zvlášť (`--only kurzy`, o víkendu
    po dávkách), takže po časné dávce noční zápasy kurzy mít ještě nemají.
    Je to informace, ne díra v datech, ze kterých se sází.

    ⚠️ Do 10. 10. 2026 vrstva svítila ✅ **vždy**: počítaly se jen zápasy
    s kurzy a seznam chybějících zůstával prázdný, takže by kontrola mlčela
    i při nule stažených kurzů z celého dne.
    """
    from scripts.pipeline import game_input
    from scripts.pipeline import upcoming_odds as uo

    den = uo.next_game_day()
    if den is None:
        return Nalez("l0.odds_upcoming", 0, 0,
                     poznamka="v nejbližších 10 dnech není zápas základní části",
                     blokuje=False)

    sched = uo.schedule(den)
    jak_dohnat = ("`python main.py --only kurzy` (o víkendu po dávkách: "
                  "`--davka casne` / `--davka nocni`)")
    try:
        ulozene = uo.load(den, engine=engine)
    except Exception as exc:  # noqa: BLE001
        return Nalez("l0.odds_upcoming", len(sched), 0,
                     poznamka=f"⚠️ tabulka nejde přečíst: {exc}",
                     jak_dohnat="`python -m scripts.migrations.0003_odds_upcoming`",
                     blokuje=False)

    mame = (set(ulozene["nhl_game_id"].dropna().astype("int64"))
            if not ulozene.empty else set())
    chybejici = sched[~sched["nhl_game_id"].isin(mame)]

    poznamka = f"nejbližší hrací den {den}"
    if not ulozene.empty:
        poznamka += (f", poslední snímek "
                     f"{pd.to_datetime(ulozene['captured_at']).max()}")
    if not chybejici.empty:
        casne = game_input.casne_zapasy(chybejici).to_numpy()
        start = pd.to_datetime(chybejici["start_utc"], utc=True)
        zacalo = (start <= pd.Timestamp.now(tz="UTC")).to_numpy()
        mistni = start.dt.tz_convert(game_input.ZONA).dt.strftime("%H:%M").to_numpy()
        poznamka += f"\n      bez kurzů {len(chybejici)} z {len(sched)}:"
        for i, r in enumerate(chybejici.itertuples()):
            davka = "časná" if casne[i] else "noční"
            konec = " — už začal, dohnat nejde" if zacalo[i] else ""
            poznamka += (f"\n        {mistni[i]}  {r.home_team} – {r.away_team}"
                         f"  ({davka}){konec}")

    return Nalez("l0.odds_upcoming", len(sched), len(mame & set(sched["nhl_game_id"])),
                 [(int(g), den, False) for g in chybejici["nhl_game_id"]],
                 poznamka=poznamka, jak_dohnat=jak_dohnat, blokuje=False)


def zkontroluj_skore(paired: pd.DataFrame) -> Nalez:
    """Shoda skóre mezi NHL API a `l0.game_list` — kontrola zadarmo.

    Párování ji vynucuje (skóre je v klíči), takže neshoda se projeví jako
    nespárovaný řádek. Vypisuje se zvlášť, protože „zápas chybí" a „zápas má
    jiné skóre" se řeší jinak.
    """
    if paired.empty:
        return Nalez("skóre NHL API vs l0.game_list", 0, 0)
    neshoda = (paired["score"] != paired.get("score_api", paired["score"])).sum()
    return Nalez("skóre NHL API vs l0.game_list", len(paired),
                 len(paired) - int(neshoda),
                 poznamka=("✅ všechna spárovaná skóre sedí" if not neshoda
                           else f"🔴 {neshoda} zápasů má jiné skóre"))


def zkontroluj_moneypuck_stari() -> str:
    """Je CSV na disku shodné se zdrojem?

    ⚠️ **Neměří se stáří proti hodinám, ale proti serveru.** Mimo sezónu
    MoneyPuck nic nevydává, takže tříměsíční soubor je naprosto v pořádku —
    hlásit ho jako problém by kontrolu znevěrohodnilo. Ptáme se proto na
    hlavičku `Last-Modified` (jeden dotaz, žádné stahování).

    Právě tohle 4. 9. 2026 selhalo opačně: na disku ležel výtisk o dva měsíce
    STARŠÍ než zdroj a nikdo o tom nevěděl.
    """
    try:
        lokalni = mp.local_age_days()
        vzdaleny = mp.remote_last_modified()
    except Exception as exc:  # noqa: BLE001
        return f"   ⚠️ stav MoneyPuck CSV nejde zjistit: {exc}"

    if lokalni is None:
        return "   🔴 MoneyPuck CSV na disku není vůbec"
    if vzdaleny is None:
        return (f"   ⚠️ MoneyPuck: server neuvádí `Last-Modified`; "
                f"soubor na disku je {lokalni:.1f} dne starý")

    vz = pd.Timestamp(vzdaleny)
    # `remote_last_modified()` vrací podle serveru někdy naivní, někdy tz-aware
    # čas — ošetřit se musí obojí, jinak kontrola spadne na typu.
    vz = vz.tz_localize("UTC") if vz.tzinfo is None else vz.tz_convert("UTC")
    zpozdeni = (pd.Timestamp.now(tz="UTC") - vz).days
    rozdil = lokalni - zpozdeni
    if rozdil <= 1:
        return (f"   ✅ MoneyPuck: soubor odpovídá zdroji "
                f"(server naposledy vydal před {zpozdeni} dny)")
    return (f"   🔴 MoneyPuck: soubor na disku je o {rozdil:.0f} dnů STARŠÍ "
            f"než zdroj → `python main.py --only moneypuck`")


# ──────────────────────────────────────────────────────────────────────────

def vypis(nalezy: list[Nalez], lag: int, *, cerstve: str | None = None) -> None:
    """Vytiskne tabulku nálezů: vrstva, kolik mělo být, kolik je, co chybí.

    Vrstva, která sázení neblokuje, se při díře značí ⏳ místo 🔴 a místo
    seznamu zápasů dostane jeden řádek — u čtvrtletní dávky kurzů by jinak
    výpis rostl s každým dnem sezóny a přehlušil skutečné díry.

    :param lag: okno zpoždění ve dnech, jen do hlavičky výpisu
    :param cerstve: vlastní vysvětlivka ke sloupci „čerstvé" (kontrola
        v den sázky ho chápe jinak než příprava)
    """
    print(f"\n{'=' * 78}")
    print(f"{'vrstva':30} {'mělo být':>9} {'máme':>7} {'chybí':>7} {'z toho čerstvé':>15}")
    print("-" * 78)
    for n in nalezy:
        znak = "✅" if n.ok else ("🔴" if n.blokuje else "⏳")
        print(f"{znak} {n.vrstva:27} {n.melo_byt:9} {n.mame:7} "
              f"{len(n.chybi):7} {n.cerstve:15}")
    print("-" * 78)
    print(cerstve or f"„čerstvé“ = z posledních {lag} dnů; zdroje mají zpoždění, "
                     f"to není díra.")
    if any(not n.ok and not n.blokuje for n in nalezy):
        print("⏳ = vrstva, na které sázení nestojí — díra se hlásí, "
              "ale exit kód neovlivní.")

    for n in nalezy:
        if n.poznamka:
            print(f"\n   {n.vrstva}: {n.poznamka}")
        stare = n.stare
        if not stare:
            continue
        nejstarsi = min(x[1] for x in stare)
        if not n.blokuje:
            print(f"   ⏳ {n.vrstva} — {len(stare)} zápasů zatím bez dat, "
                  f"nejstarší {nejstarsi}; sázení to nebrání")
            if n.jak_dohnat:
                print(f"      → dohnat: {n.jak_dohnat}")
            continue
        print(f"   🔴 {n.vrstva} — {len(stare)} chybějících mimo okno "
              f"zpoždění, nejstarší {nejstarsi}:")
        for gid, d, _ in sorted(stare, key=lambda x: x[1])[:MAX_VYPIS]:
            print(f"        {d}  {gid}")
        if len(stare) > MAX_VYPIS:
            print(f"        … a dalších {len(stare) - MAX_VYPIS}")
        if n.jak_dohnat:
            print(f"      → dohnat: {n.jak_dohnat}")


def shrnuti(nalezy: list[Nalez], *, strict: bool) -> int:
    """Závěrečný verdikt a exit kód.

    🔴 Do exit kódu se počítají **jen vrstvy, které blokují sázení**
    (`Nalez.blokuje`). Díra ve čtvrtletní dávce kurzů odehraných zápasů je
    v denním provozu očekávaná; kdyby se počítala, zastavila by ``--strict``
    — a s ním `main.py` i `check_all.py` — každý běh zhruba dva dny po startu
    sezóny.

    Odděleno od :func:`main`, aby šlo rozhodovací pravidlo ověřit bez sítě
    a bez databáze.

    :returns: 1, když je ``strict`` a některá blokující vrstva má díru mimo
        okno zpoždění; jinak 0
    """
    diry = sum(n.diry for n in nalezy if n.blokuje)
    cekajici = sum(n.diry for n in nalezy if not n.blokuje)

    print(f"\n{'=' * 78}")
    if cekajici:
        print(f"⏳ {cekajici} zápasů čeká ve vrstvách, na kterých sázení nestojí "
              f"— exit kód to neovlivní.")
    if diry:
        print(f"🔴 {diry} chybějících zápasů mimo okno zpoždění — data nejsou úplná.")
        return 1 if strict else 0
    co = "vrstev, ze kterých se sází, " if cekajici else ""
    print(f"✅ pokrytí {co}je úplné (mimo očekávané zpoždění zdrojů).")
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI — viz docstring modulu.

    :returns: 0 vždy, pokud není ``--strict``; s ním 1 při díře ve vrstvě,
        která blokuje sázení (viz :func:`shrnuti`). `main.py` ho volá se
        ``--strict`` a při nenulovém kódu běh zastaví.
    """
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--season", help="např. 2025/2026; výchozí běžící")
    ap.add_argument("--lag", type=int, default=DEFAULT_LAG,
                    help=f"kolik dnů zpět je zpoždění zdroje, ne díra "
                         f"(výchozí {DEFAULT_LAG})")
    ap.add_argument("--strict", action="store_true",
                    help="exit 1, když je jakákoli díra mimo okno zpoždění")
    ap.add_argument("--skip-upcoming", action="store_true",
                    help="nekontrolovat kurzy na nejbližší hrací den")
    args = ap.parse_args(argv)

    season = args.season or season_mod.current_season()
    rok = int(season.split("/")[0])
    lag_od = date.today() - timedelta(days=args.lag)
    engine = get_engine()

    print(f"kontrola pokrytí — sezóna {season}, okno zpoždění {args.lag} dnů")
    print("ptám se NHL API, co se mělo odehrát (32 dotazů) …")
    pravda = nhl_pravda(rok)
    print(f"NHL API: {len(pravda)} dohraných zápasů základní části")
    if len(pravda):
        print(f"   od {pravda['date_et'].min()} do {pravda['date_et'].max()}")
    else:
        print("   sezóna ještě nezačala — prázdná databáze je SPRÁVNÝ stav")

    nalezy, paired = vrstvy_historie(engine, pravda, season, lag_od)

    nalezy.append(zkontroluj_kurzy_historie(engine, paired, season, lag_od))
    nalezy.append(zkontroluj_skore(paired))
    if not args.skip_upcoming:
        nalezy.append(zkontroluj_kurzy_budouci(engine, season))

    vypis(nalezy, args.lag)
    print()
    print(zkontroluj_moneypuck_stari())
    return shrnuti(nalezy, strict=args.strict)


if __name__ == "__main__":
    sys.exit(main())
