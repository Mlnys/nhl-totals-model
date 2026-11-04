"""Kurzy na NADCHÁZEJÍCÍ zápasy — jediný zdroj ceny, za kterou se sází.

Hlavní zdroj: OddsPortal. Záloha: BetExplorer, jen pro zápasy, ke kterým
OddsPortal nic nestáhl.

===============  ==========================================================
OddsPortal       ✅ **hlavní** (17. 9. 2026): kurzy na otevírací zápas
                 sezóny vypsané **12 dní dopředu**, linie 3.5–8.5. Trh
                 60 minut se ověřuje při každém stažení textem podzáložky
                 (`op.ScopeError`). Zátěž ~114 dotazů na zápas, prohlížeč.
BetExplorer      🟡 **záloha** (4. 11. 2026, po výpadku OddsPortalu 3. 11.):
                 ``/match-odds-old/{id}/0/ou/`` — tentýž endpoint jako
                 archiv kurzů pro backtest. Kurzy ~16 h před zápasem ano,
                 ~40 h ještě ne. Trh 60 minut ověřen souběhem 4. 11.
                 (72/72 kombinací i na sudých liniích), stránka ho ale
                 nepojmenuje — při stažení ho hlídá jen `guard()`. Zátěž
                 1 + N dotazů, bez prohlížeče.
===============  ==========================================================

Závěr ze 17. 9. 2026 „BetExplorer pre-match kurzy nemá vůbec" byl omyl:
měřil se přípravný zápas tři dny dopředu, kdy kurzy ještě nebyly vypsané.

Zdroje se **nemíchají v rámci zápasu**: každý zápas má kurzy z jednoho zdroje
(sloupec ``source``), takže `bt.best_odds()` nepočítá maximum přes dva weby.

Proč se stahuje po sázkovkách
-----------------------------
1. **Bez jména sázkovky se sázka nedá podat.** Sbalený řádek je maximum přes
   sázkovky (ověřeno 4. 9. 2026, 66/66), ale neřekne, u koho to maximum je.
2. **Agregace patří do kódu.** Nejlepší kurz dopočítává `bt.best_odds()` —
   táž funkce jako v backtestu, takže produkce a backtest měří totéž.
3. **Pojistky pak fungují i na produkci.** `bt.mixed_market_check()` a
   `bt.bookmaker_line_bias()` potřebují kurzy po sázkovkách. Bez nich by se
   případ „Betano kotuje jiný trh" na ostrých datech nedal poznat — a právě
   ten kdysi vyrobil falešně splněné kritérium go/no-go.

Cena je přijatelná: dominantní náklad je načtení stránky (~114 dotazů),
klikání na jednotlivé linie běží nad **týmž** načtením. Rozbalení tedy stojí
čas, ne dotazy navíc.

⚠️ Co se změřilo a je potřeba hlídat
------------------------------------
* Kotují jen **tři** sázkovky (Betano.cz, Chance.cz, Tipsport.cz);
  iFortuna.cz, která je v historii čtvrtá, zatím chybí. Maximum ze tří je
  systematicky horší cena než maximum ze čtyř.
* Na tenkém předsezónním trhu vyšel na linii 5.5 overround nejlepšího kurzu
  **0,9929**, tedy pod jedničkou. Není to smíchaný trh — ověřeno srovnáním
  obou scope: všechny tři sázkovky se mezi ``;2`` a ``;1`` mění na sudých
  liniích a na liché 5.5 jsou shodné, což je přesně chování, které doména
  vyžaduje. Je to skutečná neshoda dvou sázkovek v tenkém trhu, ne jiný trh.
  **Poplach `mixed_market_check()` proto na začátku sezóny nemusí znamenat
  chybu** — musí se rozhodnout pohledem, ne automaticky.
"""

from __future__ import annotations

import json
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.pipeline import game_input
from scripts.utils import betexplorer as bx
from scripts.utils import betting as bt
from scripts.utils import nhl_api as na
from scripts.utils import oddsportal as op
from scripts.utils.config import (PROJECT_ROOT, get_conn_string, get_engine,
                                  get_setting)
from scripts.utils.db_upsert import upsert_dataframe_to_postgres

TABLE = "odds_upcoming"
SCHEMA = "l0"

#: Přesná kopie posledního stažení — viz :func:`uloz_snimek`.
SNIMEK_PATH = PROJECT_ROOT / "data" / "odds_upcoming_snimek.json"

#: Klíč zápasu v produkci. NHL ID neexistuje — zápas se ještě neodehrál.
GAME_KEY = ["home_team", "away_team"]

_BEST_COLUMNS = GAME_KEY + ["goal_line", "over", "under",
                            "over_book", "under_book", "n_books"]


def _say(msg: str, quiet: bool = False) -> None:
    """Výpis průběhu, umlčitelný přes ``quiet``.

    Notebook si mezivýsledky zobrazuje sám (vrácený DataFrame), takže by
    dvojí výpis jen překážel; `main.py` naopak chce vidět, co se děje.
    """
    if not quiet:
        print(msg)


_EMPTY = ["event_id", "nhl_game_id", "goal_line", "bookmaker", "over", "under",
          *GAME_KEY, "game_date", "source"]

#: Hodnoty sloupce ``source`` (v `l0.odds_upcoming` i ve snímku).
SOURCE_OP = "oddsportal"
SOURCE_BX = "betexplorer"


def schedule(game_day, davka: str | None = None) -> pd.DataFrame:
    """Zápasy hracího dne podle NHL API — **autorita na to, co do dne patří**.

    🔴 Datum z OddsPortalu se k tomu použít NESMÍ. Časy jsou v zóně
    prohlížeče, takže jeden hrací den NHL se tam rozpadne na dva: 29. 9. 2026
    má podle NHL API **pět** zápasů, ale OddsPortal z nich ukazuje jeden na
    29. 9. a čtyři na 30. 9. (01:00–04:30 SEČ). `op.next_game_day()` by tedy
    na zahajovací večer nabídl **jediný zápas z pěti** a zbylé čtyři by přiřadil
    dalšímu dni — tiše, bez jediného varování.

    ``davka`` (``casne`` | ``nocni``) nechá jen zápasy jedné dávky, týmž
    `game_input.filtr_davky` jako vstup; ``None`` = celý den.
    """
    sched = na.fetch_day(game_day)
    if sched.empty:
        return sched
    sched = sched[sched["game_type"] == na.GAME_TYPE_REGULAR].reset_index(drop=True)
    return game_input.filtr_davky(sched, davka)


def next_game_day(*, today: date | None = None, horizon: int = 10) -> date | None:
    """Nejbližší den se zápasem základní části, podle NHL API."""
    today = today or date.today()
    for i in range(horizon):
        day = today + timedelta(days=i)
        if not schedule(day).empty:
            return day
    return None


def scrape(*, game_day, goal_lines=None, davka: str | None = None,
           quiet: bool = False) -> pd.DataFrame:
    """Stáhne kurzy po sázkovkách pro jeden hrací den, případně jednu dávku.

    Postup je záměrně „NHL API první": seznam zápasů dne dodá NHL API,
    OddsPortal se na něj **napáruje** přes `op.pair_with_nhl_schedule()`
    (dvojice týmů, posun data 0 nebo +1). Tím se obejde rozpad hracího dne
    přes půlnoc a zároveň se ví, na které zápasy dne kurzy chybí.

    Zápasy, ke kterým OddsPortal nic nestáhl — i když spadl celý —, dohledá
    **záloha z BetExploreru** (:func:`zapasy_pro_zalohu`, :func:`scrape_betexplorer`;
    vypínač ``oddsportal.zaloha_betexplorer``). Pád OddsPortalu se proto
    nešíří dál, ale vypíše se i s typem chyby: kurzy z OddsPortalu z toho
    běhu se nepoužijí žádné, takže ani `op.ScopeError` nevede k sázce za
    neověřený trh.

    :returns: dlouhý tvar — řádek na (zápas, linii, sázkovku) se sloupcem
        ``source``. Prázdný rámec je **platná odpověď** (kurzy ještě nejsou
        vypsané), ne chyba.
    """
    if goal_lines is None:
        goal_lines = get_setting("scrape.goal_lines")

    sched = schedule(game_day, davka)
    v_davce = f" (dávka {davka})" if davka else ""
    if sched.empty:
        _say(f"⚠️  NHL API nemá na {pd.Timestamp(game_day).date()}{v_davce} "
             f"žádný zápas základní části.", quiet)
        return pd.DataFrame(columns=_EMPTY)
    _say(f"NHL API: {len(sched)} zápasů na {pd.Timestamp(game_day).date()}{v_davce}",
         quiet)

    try:
        books = scrape_oddsportal(sched, game_day=game_day, goal_lines=goal_lines,
                                  v_davce=v_davce, quiet=quiet)
    except Exception as exc:  # noqa: BLE001 — záloha níž; chyba se vypíše celá
        _say(f"🔴 OddsPortal selhal: {type(exc).__name__}: {exc}", quiet)
        books = pd.DataFrame(columns=_EMPTY)

    if get_setting("oddsportal.zaloha_betexplorer"):
        chybi = zapasy_pro_zalohu(sched, books, quiet=quiet)
        if not chybi.empty:
            try:
                zaloha = scrape_betexplorer(chybi, game_day=game_day,
                                            goal_lines=goal_lines, quiet=quiet)
            except Exception as exc:  # noqa: BLE001 — bez zálohy jako do 4. 11.
                _say(f"🔴 záloha BetExplorer selhala: {type(exc).__name__}: {exc}",
                     quiet)
                zaloha = pd.DataFrame(columns=_EMPTY)
            if not zaloha.empty:
                books = (zaloha if books.empty
                         else pd.concat([books, zaloha], ignore_index=True))

    if books.empty:
        _say("⚠️  Žádné kurzy — na tenhle den ještě nejsou vypsané.", quiet)
        return pd.DataFrame(columns=_EMPTY)
    _say(f"staženo {len(books)} řádků "
         f"({books['event_id'].nunique()} zápasů × linie × sázkovka"
         + (f"; z toho záloha BetExplorer {(books['source'] == SOURCE_BX).sum()} ř."
            if (books["source"] == SOURCE_BX).any() else "") + ")", quiet)
    return books[_EMPTY].reset_index(drop=True)


def zapasy_pro_zalohu(sched: pd.DataFrame, books: pd.DataFrame, *, now=None,
                      quiet: bool = True) -> pd.DataFrame:
    """Zápasy rozpisu, které nemají ani jeden kurz a ještě nezačaly.

    Rozehraný zápas se nedohledává: OddsPortal ho nevypisuje schválně a sázka
    na něj se podat nedá (31. 10. 2026 tak zůstaly bez kurzů časné zápasy,
    které začaly před během). Chybí-li ``start_utc``, zápas se bere jako
    nezačatý — radši dotaz navíc než tiše chybějící kurz.
    """
    mame = (set(books["nhl_game_id"].dropna().astype("int64"))
            if not books.empty else set())
    chybi = sched[~sched["nhl_game_id"].isin(mame)]
    if chybi.empty:
        return chybi
    now = pd.Timestamp(now) if now is not None else pd.Timestamp.now(tz="UTC")
    if now.tzinfo is None:
        now = now.tz_localize("UTC")
    start = pd.to_datetime(chybi.get("start_utc"), utc=True, errors="coerce")
    zacal = (start <= now).fillna(False).to_numpy() if start is not None else False
    if np.any(zacal):
        _say(f"   {int(np.sum(zacal))} zápasů bez kurzů už začalo — záloha je "
             f"nedohledává (rozehraný zápas se nesází)", quiet)
    return chybi[~zacal] if np.any(zacal) else chybi


def scrape_betexplorer(games: pd.DataFrame, *, game_day, goal_lines,
                       quiet: bool = False) -> pd.DataFrame:
    """Záloha: kurzy zadaných zápasů rozpisu z BetExploreru, tvar :func:`scrape`.

    Výpis ligy (1 dotaz) → párování na rozpis týmž pravidlem jako OddsPortal
    (dvojice týmů, posun data 0 / +1 v zóně stránky) → zápasy, které výpis
    nemá (poslední den v měsíci), ze stránek domácích týmů → kurzy 1 dotaz na
    zápas s pauzou ``scrape.delay_s``. Všechno čisté cesty (viz `bx`).
    """
    _say(f"🟡 ZÁLOHA BetExplorer: {len(games)} zápasů bez kurzů z OddsPortalu", quiet)
    fx = bx.fetch_fixtures().rename(columns={"betexplorer_match_id": "event_id"})
    _say(f"   BetExplorer vypisuje {len(fx)} nadcházejících zápasů", quiet)
    paired = op.pair_with_nhl_schedule(fx, games, zdroj="BetExplorer")
    zbyva = games[~games["nhl_game_id"].isin(paired["nhl_game_id"])]
    if not zbyva.empty:
        _say(f"   {len(zbyva)} zápasů ve výpisu ligy není (poslední den v měsíci?) "
             f"→ stránky domácích týmů", quiet)
        tf = (bx.fetch_team_fixtures(zbyva["home_team"])
              .rename(columns={"betexplorer_match_id": "event_id"}))
        paired = pd.concat([paired, op.pair_with_nhl_schedule(tf, zbyva, zdroj="BetExplorer")],
                           ignore_index=True)
        for _, g in games[~games["nhl_game_id"].isin(paired["nhl_game_id"])].iterrows():
            _say(f"   🔴 na BetExploreru nenalezen: {g['home_team']} – {g['away_team']}",
                 quiet)

    rows = []
    delay_s = get_setting("scrape.delay_s")
    for i, g in enumerate(paired.itertuples()):
        if i:
            time.sleep(delay_s)
        got = bx.fetch_bookmaker_odds(g.event_id, goal_lines=goal_lines, upcoming=True)
        if got is None:
            _say(f"   🔴 {g.home_team} – {g.away_team}: kurzy se nepodařilo stáhnout",
                 quiet)
            continue
        if not got:
            _say(f"   ⚠️ {g.home_team} – {g.away_team}: BetExplorer kurzy zatím "
                 f"nevypsal", quiet)
            continue
        _say(f"   {g.time_page}  {g.home_team} – {g.away_team}  [{g.event_id}]  "
             f"{len(got)} ř.", quiet)
        for r in got:
            rows.append({"event_id": g.event_id, "nhl_game_id": g.nhl_game_id,
                         "goal_line": r["goal_line"], "bookmaker": r["bookmaker"],
                         "over": r["over"], "under": r["under"],
                         "home_team": g.home_team, "away_team": g.away_team})
    out = pd.DataFrame(rows, columns=_EMPTY[:-2])
    out["game_date"] = pd.Timestamp(game_day).date()
    out["source"] = SOURCE_BX
    return out[_EMPTY]


def scrape_oddsportal(sched: pd.DataFrame, *, game_day, goal_lines,
                      v_davce: str = "", quiet: bool = False) -> pd.DataFrame:
    """Hlavní zdroj: kurzy zápasů rozpisu z OddsPortalu, tvar :func:`scrape`."""
    with op.driver() as d:
        upcoming = op.fetch_upcoming(d)
        _say(f"OddsPortal nabízí {len(upcoming)} nadcházejících zápasů", quiet)
        if upcoming.empty:
            # 10. 10. 2026 ve 19:21 výpis ligy hlásil jen „Next Matches will
            # appear here…", ač v 18:52 nabízel 21 zápasů. Bez výpisu to
            # vypadalo jako úspěch — ani seznam chybějících se nevypsal.
            _say(f"🔴 OddsPortal nevypisuje žádný zápas NHL, NHL API jich má "
                 f"{len(sched)}{v_davce} — kurzy se nestáhly:", quiet)
            for _, g in sched.iterrows():
                _say(f"   {g['home_team']} – {g['away_team']}", quiet)
            return pd.DataFrame(columns=_EMPTY)

        games = op.pair_with_nhl_schedule(upcoming, sched)
        chybi = set(sched["nhl_game_id"]) - set(games.get("nhl_game_id", []))
        if chybi:
            _say(f"⚠️  {len(chybi)} z {len(sched)} zápasů dne nemá na OddsPortalu "
                 f"protějšek:", quiet)
            for _, g in sched[sched["nhl_game_id"].isin(chybi)].iterrows():
                _say(f"   {g['home_team']} – {g['away_team']}", quiet)
        if games.empty:
            return pd.DataFrame(columns=_EMPTY)

        _say(f"ke stažení {len(games)} zápasů:", quiet)
        for g in games.itertuples():
            _say(f"   {g.time_page}  {g.home_team} – {g.away_team}", quiet)

        # scope se nezadává: výchozí je SCOPE_FULL_TIME, tedy 60 minut.
        # `fetch_bookmaker_odds` scope kontroluje a při neshodě vyhodí
        # `ScopeError` — ten se NEPOLYKÁ, po něm se nesmí sázet.
        raw = op.scrape_many(d, games, goal_lines=goal_lines, with_bookmakers=True)

    if raw.empty:
        _say("⚠️  OddsPortal: žádné kurzy", quiet)
        return pd.DataFrame(columns=_EMPTY)

    out = raw.rename(columns={"over_odds": "over", "under_odds": "under"})
    # `game_date` je den podle NHL API, ne podle OddsPortalu — viz `schedule()`.
    out = out.merge(games[["event_id", "nhl_game_id"]], on="event_id", how="left")
    out["game_date"] = pd.Timestamp(game_day).date()
    out["source"] = SOURCE_OP
    return out[_EMPTY]


def guard(books: pd.DataFrame, *, quiet: bool = False) -> pd.DataFrame:
    """Pojistka proti smíchaným trhům, spuštěná hned po stažení.

    **Jen varuje, nic nezahazuje** — co se s nálezem udělá, je rozhodnutí,
    ne něco, co si smí kód rozhodnout sám. Tady je to navíc dvojnásob na
    místě: na tenkém předsezónním trhu overround pod 1 vzniká i z poctivé
    neshody sázkovek (změřeno 17. 9. 2026).
    """
    if books.empty:
        return pd.DataFrame()
    check = bt.mixed_market_check(books, group="game_date",
                                  key=["event_id", "goal_line"])
    if not check.empty and check["poplach"].any():
        _say("🔴 POPLACH `mixed_market_check`: podíl nejlepších kurzů "
             "s overroundem < 1 je nad prahem.", quiet)
        _say(check.to_string(index=False), quiet)
        _say("   Zkontrolujte `bt.bookmaker_line_bias()` — trh vč. prodloužení "
             "se pozná tím, že vybočuje JEN na sudých liniích (4.5/6.5/8.5).", quiet)
        _say("   ⚠️ Na začátku sezóny to poplach být nemusí: tenký trh a tři "
             "sázkovky dají arbitráž i bez smíchaných trhů.", quiet)
    return check


def to_best(books: pd.DataFrame) -> pd.DataFrame:
    """Z kurzů po sázkovkách jeden nejlepší kurz na (zápas, linii).

    Maximum se bere **na každé straně zvlášť** — sází se vždy jen jedna
    strana a za ni nejlepší cena. `bt.best_odds()` je táž funkce, kterou
    používá backtest nad historií.
    """
    if books.empty:
        return pd.DataFrame(columns=_BEST_COLUMNS)
    best = bt.best_odds(books, key=GAME_KEY + ["goal_line"])
    return best[_BEST_COLUMNS]


def latest_snapshot(event_ids, *, engine=None) -> pd.DataFrame:
    """Poslední uložený kurz pro každou trojici (zápas, linie, sázkovka).

    ``DISTINCT ON`` je tu podstatné: tabulka je append-only, takže na tutéž
    trojici je řádků víc a „ten aktuální" se musí **vybrat**, ne předpokládat.
    """
    if not len(event_ids):
        return pd.DataFrame(columns=["event_id", "goal_line", "bookmaker",
                                     "over_odds", "under_odds", "captured_at"])
    engine = engine or get_engine()
    sql = """
        select distinct on (event_id, goal_line, bookmaker)
               event_id, goal_line, bookmaker, over_odds, under_odds, captured_at
        from l0.odds_upcoming
        where event_id = any(%(ids)s)
        order by event_id, goal_line, bookmaker, captured_at desc
    """
    return pd.read_sql(sql, engine, params={"ids": list(map(str, event_ids))})


def store(books: pd.DataFrame, *, captured=None, conn_string: str | None = None,
          engine=None, quiet: bool = False) -> int:
    """Uloží kurzy do `l0.odds_upcoming` — **jen to, co se změnilo**.

    Tabulka je append-only: nic se nepřepisuje, takže je vidět, jak se kurz
    mezi vypsáním a zápasem hýbal. Bez změnové detekce by ale každé stažení
    přidalo celou dávku znovu, i když se nic nezměnilo — proto se každý řádek
    porovná s posledním uloženým snímkem a shodné se přeskočí.

    ⚠️ ``captured_at`` se posílá jako **text**. `upsert_dataframe_to_postgres()`
    převádí datetime sloupce na ``date``, takže timestamp by se usekl na datum
    a všechna stažení téhož dne by zase spadla na týž klíč. Postgres si text
    na timestamp přetypuje sám.

    :returns: kolik řádků se skutečně zapsalo
    """
    if books.empty:
        _say("nic k uložení — žádné kurzy", quiet)
        return 0

    captured = pd.Timestamp(captured or pd.Timestamp.now()).floor("s")
    df = books.rename(columns={"over": "over_odds", "under": "under_odds"}).copy()

    stare = latest_snapshot(df["event_id"].unique(), engine=engine)
    if not stare.empty:
        srovnani = df.merge(
            stare.rename(columns={"over_odds": "_o", "under_odds": "_u"})
                 [["event_id", "goal_line", "bookmaker", "_o", "_u"]],
            on=["event_id", "goal_line", "bookmaker"], how="left")
        stejne = (np.isclose(srovnani["over_odds"], srovnani["_o"])
                  & np.isclose(srovnani["under_odds"], srovnani["_u"]))
        zmeneno = int((~stejne).sum())
        _say(f"kurzů beze změny proti poslednímu snímku: {int(stejne.sum())}; "
             f"nových nebo změněných: {zmeneno}", quiet)
        df = srovnani[~stejne].drop(columns=["_o", "_u"])

    if df.empty:
        _say("beze změny — do databáze se nezapisuje nic", quiet)
        return 0

    df["captured_at"] = captured.isoformat(sep=" ")
    df["captured_date"] = captured.date()
    if "source" not in df:
        df["source"] = SOURCE_OP
    df["source"] = df["source"].fillna(SOURCE_OP)
    # 60 minut u obou zdrojů: OddsPortal scope `;2` při každém stažení,
    # BetExplorer ověřený souběhem 4. 11. 2026 (viz docstring modulu).
    df["scope"] = "full_time"
    cols = ["event_id", "nhl_game_id", "goal_line", "bookmaker", "captured_at",
            "captured_date", "home_team", "away_team", "game_date",
            "over_odds", "under_odds", "source", "scope"]
    upsert_dataframe_to_postgres(
        df=df[cols], table_name=TABLE,
        primary_key=["event_id", "goal_line", "bookmaker", "captured_at"],
        schema=SCHEMA, conn_string=conn_string or get_conn_string())
    return len(df)


def load(game_day, *, before=None, engine=None) -> pd.DataFrame:
    """Nejnovější uložené kurzy pro hrací den — místo nového scrapu.

    K čemu to je: opakovaný běh téhož dne nemusí znovu zatěžovat cizí server,
    a zpětná kontrola („za jakou cenu jsme se rozhodovali?") se bez toho
    udělat nedá.

    🔴 Vybírá se **nejnovější snímek na trojici (zápas, linie, sázkovka)**,
    protože tabulka je append-only. ``before`` ten výběr omezí na okamžik
    v minulosti — tím se dá zrekonstruovat, co bylo vidět v době rozhodování.
    """
    engine = engine or get_engine()
    sql = """
        select distinct on (event_id, goal_line, bookmaker) *
        from l0.odds_upcoming
        where game_date = %(d)s
    """
    params = {"d": pd.Timestamp(game_day).date()}
    if before is not None:
        sql += " and captured_at <= %(b)s"
        params["b"] = pd.Timestamp(before)
    sql += " order by event_id, goal_line, bookmaker, captured_at desc"
    df = pd.read_sql(sql, engine, params=params)
    return jeden_zdroj_na_zapas(df).rename(columns={"over_odds": "over",
                                                    "under_odds": "under"})


def jeden_zdroj_na_zapas(df: pd.DataFrame) -> pd.DataFrame:
    """Nechá u každého zápasu jen kurzy zdroje, který ho stáhl naposledy.

    Kurzy jednoho zápasu ze dvou zdrojů (OddsPortal v jednom běhu, záloha
    v jiném) mají různé ``event_id``, takže je ``DISTINCT ON`` v :func:`load`
    nesloučí — a `bt.best_odds()` by pak bral maximum přes dva weby, tedy
    i přes dva různé okamžiky. Bere se zdroj s nejnovějším ``captured_at``.
    """
    if df.empty or "source" not in df or df["source"].nunique() <= 1:
        return df
    posledni = (df.sort_values("captured_at").groupby(GAME_KEY)["source"].last()
                .rename("_zdroj"))
    df = df.join(posledni, on=GAME_KEY)
    return df[df["source"] == df["_zdroj"]].drop(columns="_zdroj").reset_index(drop=True)


def uloz_snimek(books: pd.DataFrame, *, game_day, davka: str | None = None,
                stazeno=None, path: Path | None = None) -> None:
    """Uloží přesnou kopii právě stažených kurzů, aby je `sazky` nestahoval znovu.

    Proč soubor, a ne `l0.odds_upcoming`: tabulka zapisuje jen změnu, takže
    z ní nejde poznat, kdy byl kurz naposledy **ověřený** (kurz, který se
    nepohnul, nese čas svého prvního zápisu), a kurz, který ze stránky
    zmizel, v ní zůstává jako poslední známý. Snímek je přesně to, co viselo
    na stránce v okamžiku stažení. Databáze zůstává záznamem, snímek je jen
    krátkodobá mezipaměť — a ukládá se jen spolu se zápisem do databáze.

    Zápis jde přes dočasný soubor a přejmenování, aby přerušený běh nenechal
    poloviční JSON.
    """
    path = Path(path or SNIMEK_PATH)
    stazeno = pd.Timestamp(stazeno or pd.Timestamp.now()).floor("s")
    radky = books[_EMPTY].astype({"game_date": str})
    data = {"stazeno": stazeno.isoformat(),
            "game_day": str(pd.Timestamp(game_day).date()),
            "davka": davka,
            "radky": json.loads(radky.to_json(orient="records"))}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False))
    tmp.replace(path)


def cerstvy_snimek(game_day, nhl_game_ids, *, max_min: float | None = None,
                   now=None, path: Path | None = None,
                   quiet: bool = False) -> pd.DataFrame | None:
    """Kurzy z posledního stažení, jsou-li ještě použitelné; jinak ``None``.

    Použitelné znamená: týž hrací den, **všechny** požadované zápasy a stáří
    nejvýš ``oddsportal.snimek_platnost_min`` minut. Cokoli jiného vrátí
    ``None`` a volající stahuje znovu — tedy totéž chování jako do
    10. 10. 2026. Vypíše se vždy, odkud kurzy jsou, aby se dalo dohledat,
    za jakou cenu se rozhodovalo.

    :param nhl_game_ids: zápasy, na které se kurzy potřebují (zápasy vstupu)
    :returns: kurzy po sázkovkách ve tvaru :func:`scrape`
    """
    max_min = get_setting("oddsportal.snimek_platnost_min") if max_min is None else max_min
    path = Path(path or SNIMEK_PATH)
    if not max_min or not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
        stazeno = pd.Timestamp(data["stazeno"])
        books = pd.DataFrame(data["radky"], columns=_EMPTY)
    except Exception as exc:  # noqa: BLE001
        _say(f"⚠️  snímek kurzů nejde přečíst ({exc}) → stahuji znovu", quiet)
        return None

    stari = (pd.Timestamp(now or pd.Timestamp.now()) - stazeno).total_seconds() / 60
    potreba = {int(g) for g in nhl_game_ids}
    chybi = potreba - set(books["nhl_game_id"].dropna().astype("int64"))
    if data.get("game_day") != str(pd.Timestamp(game_day).date()):
        duvod = f"je z hracího dne {data.get('game_day')}"
    elif chybi:
        duvod = f"nemá {len(chybi)} z {len(potreba)} zápasů vstupu"
    elif not 0 <= stari <= max_min:
        duvod = f"je {stari:.0f} min starý (limit {max_min} min)"
    else:
        books["game_date"] = pd.to_datetime(books["game_date"]).dt.date
        # Snímky do 4. 11. 2026 sloupec `source` nemají — byly jen z OddsPortalu.
        books["source"] = books["source"].fillna(SOURCE_OP)
        zdroje = ", ".join(f"{k} {v} ř." for k, v in books["source"].value_counts().items())
        _say(f"kurzy ze snímku posledního stažení ({stazeno:%H:%M}, před "
             f"{stari:.0f} min, limit {max_min} min; {zdroje}) — nic se znovu "
             f"nestahuje", quiet)
        return books
    _say(f"snímek posledního stažení ({stazeno:%H:%M}) {duvod} → stahuji znovu",
         quiet)
    return None


def fetch(*, game_day, goal_lines=None, davka: str | None = None,
          use_db: bool = False, store_db: bool = True, snimek_pro=None,
          quiet: bool = False) -> pd.DataFrame:
    """Kurzy pro denní běh: stáhnout (nebo načíst), zkontrolovat, agregovat.

    Tohle volá `l2_production.DayRun.odds()`. Vrací **nejlepší kurz** na
    (zápas, linii) i se jménem sázkovky, tedy tvar, ve kterém se dá sázet.
    ``davka`` omezí stahování na zápasy jedné dávky; z databáze se čte celý
    den a na dávku ho zúží až spojení se vstupem v `DayRun.evaluate`.

    ``snimek_pro`` (NHL ID zápasů) dovolí místo stažení vzít snímek
    posledního stažení (:func:`cerstvy_snimek`), pokud ty zápasy pokrývá
    a není starší než limit z configu. Každé stažení uložené do databáze
    snímek přepíše (:func:`uloz_snimek`).
    """
    books = None
    if use_db:
        books = load(game_day)
        _say(f"kurzy z databáze (nejnovější snímek): {len(books)} řádků", quiet)
    elif snimek_pro is not None:
        books = cerstvy_snimek(game_day, snimek_pro, quiet=quiet)
    if books is None:
        books = scrape(game_day=game_day, goal_lines=goal_lines, davka=davka,
                       quiet=quiet)
        if store_db and not books.empty:
            store(books, quiet=quiet)
            uloz_snimek(books, game_day=game_day, davka=davka)

    guard(books, quiet=quiet)
    best = to_best(books)
    if not best.empty:
        _say(f"nejlepší kurzy: {len(best)} dvojic (zápas, linie); "
             f"sázkovek na linii průměrně {best['n_books'].mean():.1f}", quiet)
    return best
