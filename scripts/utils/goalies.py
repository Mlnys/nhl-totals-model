"""Hlavní brankář týmu — kdo jím byl **k datu zápasu**, ne kdo jím nakonec byl.

Proč to má vlastní modul: do 7. 9. 2026 se hlavní brankář počítal jako ten
s nejvíc starty **za celou sezónu**, a to na obou stranách:

* v L1 (buňka ``897ce7e0``) to byl **leakage** — u říjnového zápasu featura
  ``opp_backup_goalie`` věděla, kdo bude mít v dubnu nejvíc startů. Naměřeno
  na všech pěti sezónách: **měnilo to ~11 % řádků** (napříč sezónami 10–14 %,
  13,9 %), a nejen na začátku sezóny — po 41. zápase pořád 4,9 %, protože
  sezónní argmax „ví“ i o brankáři, který tým převezme až v únoru.
* v produkci (buňka ``795a0105``) to leakage **nebyl**, protože v době běhu
  jsou v datech jen odehrané zápasy. Byla to ale tichá past pro každý zpětný
  běh — přesně ta, kterou u ``.tail(5)`` bez filtru data řešila oprava
  ``_team_history(team, as_of)``.

Obojí teď vede přes tenhle modul, takže trénink a produkce **nemůžou dát
jinou odpověď** — stejný důvod, proč se ``bt.select_value_bets()`` a
``bt.goal_probs()`` nesmějí kopírovat do notebooků.

Vstupem je vždy rámec **startů**, tedy řádky z ``l0.goalie_tracker`` už
odfiltrované na ``is_starter_game``. Povinné sloupce: ``season``, ``team``,
``goalie_id``, ``game_date``.

Remízy v počtu startů se rozhodují **nejnižším ``goalie_id``** — stejně, jak
to vycházelo staré verzi (``groupby`` řadil podle ``goalie_id`` a následné
``drop_duplicates`` nechalo první řádek). Je to libovolné, ale musí to být
stejné na obou stranách a hlavně deterministické; na začátku sezóny je remíza
1:1 běžná.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

REQUIRED = ["season", "team", "goalie_id", "game_date"]


def _check(starts: pd.DataFrame) -> None:
    """Ověří, že rámec startů má povinné sloupce.

    Radši `KeyError` s jasnou hláškou než tichý prázdný výsledek — chybějící
    sloupec by se jinak projevil až jako „tým nemá hlavního brankáře".
    """
    chybi = [c for c in REQUIRED if c not in starts.columns]
    if chybi:
        raise KeyError(f"rámec startů nemá sloupce {chybi}; čekám {REQUIRED}")


def _argmax(counts: dict) -> object:
    """Brankář s nejvíc starty; při remíze ten s nejnižším ``goalie_id``."""
    return max(counts, key=lambda gid: (counts[gid], -gid))


def main_goalie_at(starts: pd.DataFrame, as_of, season: str | None = None) -> pd.Series:
    """Hlavní brankář každého týmu ke dni ``as_of``, počítaný **striktně před** ním.

    Vrací Series indexovanou názvem týmu. Tým, který v sezóně ještě neodehrál
    ani zápas, v ní **není** — volající se musí rozhodnout, co s tím; tichá
    nula by tvrdila „hlavní brankář“ tam, kde se to ještě nedá vědět.

    Používá produkce pro nadcházející zápas (``as_of`` = den zápasu).
    """
    _check(starts)
    df = starts
    if season is not None:
        df = df[df["season"] == season]
    before = df[pd.to_datetime(df["game_date"]) < pd.Timestamp(as_of)]
    if before.empty:
        return pd.Series(dtype="object", name="season_main_goalie")

    counts = before.groupby(["team", "goalie_id"]).size().reset_index(name="starts")
    best = (counts.sort_values(["team", "starts", "goalie_id"], ascending=[True, False, True])
                  .drop_duplicates("team"))
    return best.set_index("team")["goalie_id"].rename("season_main_goalie")


def is_backup_starter(starts: pd.DataFrame) -> pd.Series:
    """Pro každý start: byl to k **datu toho zápasu** záložní brankář?

    Vrací nullable ``Int64`` zarovnané na index vstupu. ``pd.NA`` znamená
    „nedá se určit“ — první zápas týmu v sezóně, kdy tým ještě žádné starty
    nemá. Takový řádek stejně vypadne v tréninku (``dropna``) i v L1, protože
    ``sv_pct_roll_5`` potřebuje pět předchozích startů. Vyplnit ho nulou by
    znamenalo tvrdit „hlavní brankář“ bez jediného dokladu — tentýž důvod,
    proč se u méně než pěti zápasů vrací NaN místo průměru ze tří.

    Používá L1 pro celou historii naráz.
    """
    _check(starts)
    out = pd.Series(pd.NA, index=starts.index, dtype="Int64")

    for _, part in starts.groupby(["season", "team"], sort=False):
        part = part.sort_values(["game_date", "game_id"] if "game_id" in part.columns
                                else ["game_date"])
        counts: dict = {}
        for idx, gid in zip(part.index, part["goalie_id"]):
            if counts:
                out.at[idx] = int(gid != _argmax(counts))
            counts[gid] = counts.get(gid, 0) + 1

    return out


def games_to_track(engine, schedule: pd.DataFrame, season: str, *,
                   days_back: int = 2, today=None) -> pd.DataFrame:
    """Které zápasy sezóny se mají doptat na brankáře.

    Přidáno 17. 9. 2026. Do té doby měl notebook `L0_goalies_nhl_api` filtr
    ``gameDate > '2026-03-28'``, tedy natvrdo zapsané datum konce minulé
    sezóny. 🔴 **V nové sezóně by ho propustil KAŽDÝ zápas**, takže by denní
    běh tahal boxscore všech dosud odehraných zápasů znovu — na konci sezóny
    přes tisíc dotazů denně místo desítky. Nespadlo by to; jen by to bylo
    pomalé a zbytečně hlučné vůči cizímu serveru.

    Kritérium je stejné jako u scrapu kurzů (`bx.matches_to_scrape`): bere se
    zápas, který

    * **není** v ``l0.goalie_tracker`` vůbec (díra po spadlém běhu), **nebo**
    * se odehrál v okně ``[dnes − days_back; dnes]``.

    ⚠️ Kritérium **není** „zápas nově přibyl". Rozdíl je podstatný: zápas,
    u kterého stahování selhalo, se zkusí znovu každý další běh, dokud
    neuspěje. Podle „nově přibylo" by jedno selhání znamenalo trvalou díru.

    :param schedule: rozpis z NHL API se sloupci ``id`` a ``gameDate``
        (tak, jak ho vrací ``client.schedule.team_season_schedule``)
    :returns: podmnožina ``schedule``
    """
    today = pd.to_datetime(today).date() if today is not None else date.today()
    hranice = today - timedelta(days=days_back)

    znam = pd.read_sql(
        "select distinct game_id from l0.goalie_tracker where season = %(s)s",
        engine, params={"s": season},
    )["game_id"].astype("int64")

    ids = schedule["id"].astype("int64")
    datum = pd.to_datetime(schedule["gameDate"]).dt.date

    chybi = ~ids.isin(set(znam))
    cerstve = datum >= hranice
    return schedule[chybi | cerstve]
