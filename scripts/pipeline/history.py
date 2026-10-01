"""Historie tým–zápas — společný základ pro L1 i pro produkci.

Obě strany potřebují totéž: spojit `l0.game_list` (BetExplorer) s
`l0.game_advanced_stats` (MoneyPuck) přes oficiální NHL ID a převést výsledek
z řádku na zápas na řádek na tým a zápas.

🔴 **Proto je to tady, a ne dvakrát.** Přesně tenhle blok byl do 24. 8. 2026
doslova zkopírovaný v L1 i v produkci — v obou 1 246 znaků, bajt v bajt
stejných. Kopie se rozejde a nic to neohlásí; v tomhle projektu to stálo
referenční ROI (useknuté ``poisson.pmf``).

⚠️ Vrací se vždy **jedna sezóna**. Rolling okna se přes hranici sezóny
nepřenášejí, takže míchat sezóny do jednoho běhu by featury tiše zkazilo.
"""

from __future__ import annotations

import pandas as pd

from scripts.utils import betexplorer as bx
from scripts.utils import transform as tf
from scripts.utils.config import get_engine


def load_l0(season: str, engine=None) -> dict[str, pd.DataFrame]:
    """Surová L0 data jedné sezóny.

    :returns: ``{"base", "stats", "dist", "goalies"}``. ``dist`` je statická
        (vzdálenosti mezi arénami), takže se podle sezóny nefiltruje.
    """
    engine = engine or get_engine()
    base = pd.read_sql_table("game_list", con=engine, schema="l0")
    stats = pd.read_sql_table("game_advanced_stats", con=engine, schema="l0")
    dist = pd.read_sql_table("distance", con=engine, schema="l0")
    goalies = pd.read_sql_table("goalie_tracker", con=engine, schema="l0")
    return {
        "base": base[base["season"] == season].copy(),
        "stats": stats[stats["season"] == season].copy(),
        "dist": dist,
        "goalies": goalies[goalies["season"] == season].copy(),
    }


def prepare_base(df_base: pd.DataFrame) -> pd.DataFrame:
    """Rozloží `teams` a `score` z BetExploreru na sloupce.

    🔴 ``score_60min()`` odečítá gól vítězi u značek ``AET`` i ``AfP``, protože
    po 60 minutách byl zápas nerozhodný. **Celý model i backtest stojí na téhle
    hodnotě** — vypořádání včetně prodloužení edge prakticky zlikviduje.
    """
    out = df_base.copy()
    out[["home_team", "away_team"]] = out["teams"].str.split(" - ", expand=True)
    out["score_60_min"] = out["score"].apply(bx.score_60min)
    out["goals_game_total"] = (
        out["score_60_min"].str.split(":").apply(lambda x: int(x[0]) + int(x[1])))
    out[["home_team_GF", "away_team_GF"]] = (
        out["score_60_min"].str.split(":", expand=True).astype(int))
    out["home_team_GA"] = out["away_team_GF"]
    out["away_team_GA"] = out["home_team_GF"]
    return out


def merge_sources(df_base: pd.DataFrame, df_stats: pd.DataFrame, *,
                  quiet: bool = False) -> pd.DataFrame:
    """Spojí BetExplorer s MoneyPuckem přes oficiální NHL ID — **průnik** zdrojů.

    Párování dělá `bx.map_to_nhl_ids()` podle **skóre**: MoneyPuck gól
    z prodloužení počítá, rozhodující nájezd nepočítá. Ověřeno na všech
    6 560 zápasech pěti sezón, nula výjimek. Nejednoznačné párování
    (víc protějšků, jedno NHL ID dvakrát) je pořád tvrdá chyba.

    Zápas, který má jen **jeden** ze zdrojů, se do historie nedostane a vypíše
    se (nález C1, 1. 10. 2026). V živé sezóně je to běžný stav: MoneyPuck
    vydává po dávkách, BetExplorer výsledky taky ne hned. Dřív tu byla
    bijekce povinná a L1 i `sazky` na takovém zápase **spadly**; opačný případ
    (MoneyPuck má, BetExplorer ne) inner join tiše zahodil.

    🔴 **Tolerance je bezpečná jen díky kontrole úplnosti** v
    `DayRun.check_history()` (C2): zápas, který v historii chybí, tam zastaví
    sázení. Bez ní by se z hlasité chyby stala tichá — featury o zápas pozadu.

    ⚠️ Dřív se páralo přes `prefix_key + datum ±1 den + pořadí v rámci dne`.
    Pořadí ze stránky neodpovídá chronologii, takže u dvojzápasu se prohodilo
    skóre: Pittsburgh–Florida 4. a 5. 4. 2026 dostal přilepené skóre 5:2
    k zápasu, který skončil 9:4.

    Konvence sufixů zůstává: ``_x`` = BetExplorer, ``_y`` = MoneyPuck.
    """
    df_base = prepare_base(df_base)
    df_stats = df_stats.copy()

    mapping = bx.map_to_nhl_ids(
        df_base.rename(columns={"game_id": "betexplorer_match_id"}),
        df_stats[["game_id", "date", "home_team", "away_team",
                  "home_goals", "away_goals"]],
        allow_unmatched=True,
    )
    _report_unmatched(df_base, df_stats, mapping, quiet=quiet)
    df_base = df_base.merge(
        mapping[["betexplorer_match_id", "nhl_game_id"]],
        left_on="game_id", right_on="betexplorer_match_id", how="inner",
    ).drop(columns="betexplorer_match_id")

    df_stats["home_fenwick"] = (
        df_stats["home_shot_attempts"] - df_stats["home_blocked_shot_attempts"])
    df_stats["away_fenwick"] = (
        df_stats["away_shot_attempts"] - df_stats["away_blocked_shot_attempts"])

    merged = pd.merge(df_base, df_stats, left_on="nhl_game_id", right_on="game_id",
                      how="inner", validate="one_to_one")
    assert len(merged) == len(mapping), "spárovaný zápas se ztratil při spojení"
    return merged


def _report_unmatched(df_base: pd.DataFrame, df_stats: pd.DataFrame,
                      mapping: pd.DataFrame, *, quiet: bool = False) -> None:
    """Vypíše zápasy, které má jen jeden ze zdrojů, a proto v historii nejsou."""
    if quiet:
        return
    jen_be = df_base[~df_base["game_id"].isin(mapping["betexplorer_match_id"])]
    jen_mp = df_stats[~df_stats["game_id"].isin(mapping["nhl_game_id"])]
    if len(jen_be):
        print(f"⚠️  {len(jen_be)} zápasů BetExploreru nemá protějšek v MoneyPucku "
              f"— do historie nejdou (MoneyPuck je ještě nevydal, nebo nesedí skóre):")
        print(jen_be[["date", "teams", "score"]].to_string(index=False))
    if len(jen_mp):
        print(f"⚠️  {len(jen_mp)} zápasů MoneyPucku nemá protějšek v BetExploreru "
              f"— do historie nejdou (`python main.py --only vysledky`):")
        print(jen_mp[["date", "home_team", "away_team", "home_goals", "away_goals"]]
              .to_string(index=False))


def team_game_rows(df_base: pd.DataFrame, df_stats: pd.DataFrame, *,
                   quiet: bool = False) -> pd.DataFrame:
    """Řádek na tým a zápas — to, čemu L1 říká ``team_game_df_pre``.

    Jen zápasy, které mají oba zdroje (viz `merge_sources`).
    """
    return tf.wide_to_long(merge_sources(df_base, df_stats, quiet=quiet))
