"""Stáhne O/U kurzy po sázkovkách z BetExploreru a uloží do `l0.bet_course_bookmaker`.

Vlastní práce se zdrojem je v `scripts.utils.betexplorer` — tenhle skript je jen
obal pro příkazovou řádku a cron. Notebook `L0_Scrapping_bet_course` volá tytéž
funkce, aby se ruční a automatický běh nemohly rozejít.

Režimy
------
``--incremental`` (výchozí)
    Stáhne jen zápasy, které v databázi ještě nejsou, plus zápasy odehrané
    během posledních ``scrape.days_back`` dnů. To je režim pro denní provoz —
    při ~7,3 zápasu denně jde o ~15 dotazů, tedy asi 10 sekund.

``--full``
    Celá sezóna, 1 312 dotazů, ~23 minut. Pro jednorázový backfill archivní
    sezóny. Nepouštět opakovaně: zápas, který už v databázi je a je starší než
    okno, se svoje kurzy už nezmění, takže je to čistá zátěž pro zdroj.

Parametry (``goal_lines``, ``days_back``, ``delay_s``, ``tries``) se berou
z `config.yaml`, sekce ``scrape``.

Příklady
--------
::

    python scripts/scrape_bookmaker_odds.py 2026/2027                  # denní běh
    python scripts/scrape_bookmaker_odds.py 2023/2024 --full           # backfill
    python scripts/scrape_bookmaker_odds.py 2026/2027 --dry-run        # jen výpis
    python scripts/scrape_bookmaker_odds.py 2023/2024 --full --csv out.csv
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.utils import betexplorer as bx  # noqa: E402
from scripts.utils import betting as bt  # noqa: E402
from scripts.utils.config import get_conn_string, get_engine, get_setting  # noqa: E402
from scripts.utils.db_upsert import upsert_dataframe_to_postgres  # noqa: E402

TABLE = "bet_course_bookmaker"
SCHEMA = "l0"
PRIMARY_KEY = ["betexplorer_match_id", "goal_line", "bookmaker"]


def report_changes(engine, fresh: pd.DataFrame) -> None:
    """Vypíše, kolik kurzů se oproti databázi **skutečně** změnilo.

    Tohle je měřicí bod, ne kosmetika. Okno ``days_back`` existuje na základě
    domněnky, že sázkovky kurzy po zápase ještě dokotovávají — a nikdo zatím
    neověřil, jestli je to pravda. Když se po měsíci provozu ukáže, že počet
    změn je trvale nula, dá se okno v `config.yaml` snížit na 1 nebo 0
    a bude to podložené měřením místo odhadu.
    """
    if fresh.empty or not bx._table_exists(engine, f"{SCHEMA}.{TABLE}"):
        return

    ids = tuple(fresh["betexplorer_match_id"].unique())
    old = pd.read_sql(
        f'select betexplorer_match_id, goal_line, bookmaker, "over", "under" '
        f"from {SCHEMA}.{TABLE} where betexplorer_match_id = any(%(ids)s)",
        engine, params={"ids": list(ids)},
    )
    if old.empty:
        print(f"  všech {len(fresh)} řádků je nových (tyhle zápasy v DB ještě nebyly)")
        return

    merged = fresh.merge(old, on=PRIMARY_KEY, how="left", suffixes=("_new", "_db"))
    new_rows = merged["over_db"].isna()
    changed = ~new_rows & (
        (merged["over_new"] != merged["over_db"]) | (merged["under_new"] != merged["under_db"])
    )
    print(f"  nových řádků: {new_rows.sum()}   změněných kurzů: {changed.sum()}   "
          f"beze změny: {(~new_rows & ~changed).sum()}")
    if changed.any():
        print(merged[changed].head(10).to_string(index=False))


def check_mixed_markets(fresh: pd.DataFrame) -> None:
    """Nekotuje některá sázkovka jiný trh než ostatní?

    Tohle je pojistka, která vznikla až po škodě. Betano.cz v sezóně 2023/24
    kotovalo O/U **včetně prodloužení**, zatímco ostatní tři základní hrací
    dobu — a protože `bt.best_odds()` bere maximum na každé straně zvlášť,
    míchal se over z jednoho trhu a under z druhého. Backtest z toho udělal
    edge, který neexistuje: bez vyřazení vycházelo kritérium go/no-go
    **falešně splněné**. Přitom to bylo poznat zadarmo — velká část nejlepších
    kurzů měla overround pod 1, tedy bezrizikovou arbitráž, jaká neexistuje.

    Kontroluje se hned po stažení, ne až při vyhodnocení, aby se na to přišlo
    ve chvíli, kdy je jasné, odkud data přišla.
    """
    report = bt.mixed_market_check(fresh)
    if report.empty:
        return
    print("\nKontrola smíchaných trhů (overround nejlepšího kurzu pod 1):")
    print(report.to_string(index=False))
    if not report["poplach"].any():
        return

    print("\n🔴 POPLACH — v jednom trhu tolik arbitráží existovat nemůže.")
    bias = bt.bookmaker_line_bias(fresh)
    podezrele = bias[bias["rozdil"] < -5]
    if not podezrele.empty:
        print("Vybočují právě na liniích citlivých na prodloužení (4.5/6.5/8.5), "
              "což je otisk trhu včetně prodloužení:")
        print(podezrele.to_string(index=False))
    print("→ prověřit, než se s těmihle kurzy začne počítat; postup je "
          "v `bt.bookmaker_line_bias()`, které řekne, která sázkovka to je.")


def main() -> None:
    """CLI — viz docstring modulu."""
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("season", help='sezóna ve tvaru "2026/2027"')
    parser.add_argument("--full", action="store_true",
                        help="celá sezóna místo inkrementálního doplnění")
    parser.add_argument("--dry-run", action="store_true",
                        help="jen vypíše, co by se stahovalo; nestahuje a nezapisuje")
    parser.add_argument("--csv", help="uložit stažené i do CSV (kvůli záloze)")
    args = parser.parse_args()

    engine = get_engine()
    goal_lines = get_setting("scrape.goal_lines")

    if args.full:
        todo = pd.read_sql(
            "select game_id as betexplorer_match_id, date from l0.game_list "
            "where season = %(s)s order by date",
            engine, params={"s": args.season},
        )
        todo["reason"] = "celá sezóna (--full)"
    else:
        todo = bx.matches_to_scrape(engine, args.season)

    print(f"sezóna {args.season}, linie {goal_lines}")
    print(f"ke stažení: {len(todo)} zápasů")
    if not todo.empty:
        print(todo["reason"].value_counts().to_string())

    if todo.empty:
        print("Není co stahovat — databáze je aktuální.")
        return

    if args.dry_run:
        print("\n--dry-run: nestahuje se a nezapisuje.")
        print(todo.head(20).to_string(index=False))
        return

    df, failed = bx.scrape_bookmaker_odds(
        todo["betexplorer_match_id"], goal_lines=goal_lines,
        progress_every=100 if len(todo) > 100 else 0,
    )
    print(f"\nstaženo: {len(df)} řádků / {df['betexplorer_match_id'].nunique()} zápasů, "
          f"nestaženo: {len(failed)}")
    if failed:
        print("nestažené zápasy:", failed[:20])

    if df.empty:
        print("Žádné kurzy — nic se nezapisuje.")
        return

    df["season"] = args.season
    if args.csv:
        df.to_csv(args.csv, index=False)
        print(f"záloha → {args.csv}")

    print("\nSrovnání s databází:")
    report_changes(engine, df)

    check_mixed_markets(df)

    upsert_dataframe_to_postgres(
        df=df, table_name=TABLE, primary_key=PRIMARY_KEY,
        schema=SCHEMA, conn_string=get_conn_string(),
    )


if __name__ == "__main__":
    main()
