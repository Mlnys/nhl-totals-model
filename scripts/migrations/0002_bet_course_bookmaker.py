"""Migrace 0002 — kurzy po jednotlivých sázkovkách.

Co dělá
-------
Zakládá ``l0.bet_course_bookmaker`` a plní ji z CSV staženého skriptem
``scripts/scrape_bookmaker_odds.py``.

===============================  ===========================================
sloupec                          význam
===============================  ===========================================
``betexplorer_match_id``         trvalé osmiznakové ID zápasu (PK, část 1)
``goal_line``                    linie O/U (PK, část 2)
``bookmaker``                    název sázkovky (PK, část 3)
``over`` / ``under``             kurz té sázkovky na té linii
``season``                       ``"YYYY/YYYY"``, jen pro pohodlné filtrování
===============================  ===========================================

Proč vzniká
-----------
``l0.bet_course`` drží **jednu agregovanou** hodnotu na (zápas, linii) — a drží
ji nekonzistentně: 2024/25 jako průměr ze sázkovek, 2025/26 jako maximum.
Agregace je přitom sázkařské rozhodnutí, ne vlastnost zdroje; zapečená v datech
se nedá změnit, přezkoumat ani zjistit, u které sázkovky cenu vzít.

Tahle tabulka je proto **věrné zrcadlo zdroje** — endpointu
``/match-odds-old/{match_id}/1/ou/1/en/``, který kurzy po sázkovkách vypisuje.
Nejlepší kurz z ní dopočítá ``scripts.utils.betting.best_odds()``, kde je
pravidlo vidět a je pro obě sezóny stejné.

Ověřeno před zápisem: pro 2024/25 je tahle tabulka **striktní nadmnožinou**
``l0.bet_course`` — 0 dvojic (zápas, linie), které by v ní chyběly, a 535 navíc
(32 ze dvou zápasů z 27. 10. 2024, které kurzy nikdy neměly, a 503 na okrajových
liniích 9.0–12.5). ``best_odds()`` na ní reprodukuje dřív změřenou agregaci
maxim na 0,0.

Co nedělá
---------
**Nesahá na ``l0.bet_course``.** Ta se smí zrušit teprve tehdy, až
``best_odds()`` nad touhle tabulkou prokazatelně zreprodukuje sezónu 2025/26
(ověřené maximum, 160/160 proti archivu) — dokud ten důkaz není, je
``l0.bet_course`` jediným nositelem kurzů té sezóny.

Stejně jako 0001 nepřidává NHL ID — párování patří do L1.

Spuštění
--------
``python -m scripts.migrations.0002_bet_course_bookmaker --dry-run --csv A.csv --csv B.csv``
vypíše, co by se stalo, a nic nezapíše. Bez ``--dry-run`` migruje.
Skript je idempotentní — opakované spuštění nad týmiž CSV nic nezmění.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.utils.config import get_conn_string, get_engine, get_setting  # noqa: E402
from scripts.utils.db_upsert import upsert_dataframe_to_postgres  # noqa: E402

TABLE = "bet_course_bookmaker"
SCHEMA = "l0"
PRIMARY_KEY = ["betexplorer_match_id", "goal_line", "bookmaker"]
COLUMNS = ["betexplorer_match_id", "goal_line", "bookmaker", "over", "under", "season"]

# `over` a `under` jsou v SQL klíčová slova, proto v uvozovkách. Jména i typy
# se schválně shodují s `l0.bet_course`: `double precision`, ne `numeric`.
# Numeric vrací psycopg2 jako `Decimal`, pandas z toho udělá sloupec typu
# object — a tím tiše rozbije jak agregaci v `best_odds()`, tak join na
# `goal_line` proti zbytku pipeline, kde je float64.
# Linie jsou vždy celé nebo poloviční, takže je float reprezentuje přesně
# a rovnost v primárním klíči je bezpečná.
CREATE_SQL = f"""
CREATE TABLE IF NOT EXISTS {SCHEMA}.{TABLE} (
    betexplorer_match_id text             NOT NULL,
    goal_line            double precision NOT NULL,
    bookmaker            text             NOT NULL,
    "over"               double precision,
    "under"              double precision,
    season               text,
    created_at           timestamp,
    updated_at           timestamp,
    PRIMARY KEY (betexplorer_match_id, goal_line, bookmaker)
);
"""


def load_csvs(paths: list[str]) -> pd.DataFrame:
    """Načte a slepí CSV, omezí na sázené linie a zkontroluje jednoznačnost klíče."""
    goal_lines = {float(x) for x in get_setting("scrape.goal_lines")}
    print(f"  ukládané linie (config.yaml): {sorted(goal_lines)}")

    frames = []
    for path in paths:
        df = pd.read_csv(path)
        missing = [c for c in COLUMNS if c not in df.columns]
        if missing:
            raise KeyError(f"{path}: chybí sloupce {missing}")
        before = len(df)
        df = df[df["goal_line"].astype(float).isin(goal_lines)]
        print(f"  {path}: {before} řádků → {len(df)} po filtru linií, "
              f"{df['betexplorer_match_id'].nunique()} zápasů, "
              f"sezóny {sorted(df['season'].unique())}")
        frames.append(df[COLUMNS])

    out = pd.concat(frames, ignore_index=True)

    dupes = out.duplicated(subset=PRIMARY_KEY).sum()
    if dupes:
        raise ValueError(
            f"{dupes} duplicitních klíčů ve vstupu — dvě CSV pokrývají tentýž zápas. "
            "Radši chyba než tiše přepsaný kurz."
        )
    return out


def report_against_bet_course(engine, df: pd.DataFrame) -> None:
    """Kontrola, že nová tabulka nic ze staré nezahazuje.

    Pro sezóny, které vstup pokrývá, se porovnávají dvojice (zápas, linie).
    Chybí-li v novém vstupu dvojice, kterou stará tabulka má, je to důvod
    migraci nespouštět — přišlo by se o kurzy.
    """
    goal_lines = {float(x) for x in get_setting("scrape.goal_lines")}
    seasons = sorted(df["season"].unique())

    old = pd.read_sql(
        "select bet_course_id, goal_line from l0.bet_course where season = any(%(s)s)",
        engine, params={"s": seasons},
    )
    old["betexplorer_match_id"] = old["bet_course_id"].str.rsplit("_", n=1).str[0]
    old["goal_line"] = old["goal_line"].astype(float)

    # Linie mimo config se zahazují ZÁMĚRNĚ (rozhodnutí: na extrémy se nesází).
    # Vypisuje se to zvlášť, aby se ztráta z rozhodnutí nepletla se ztrátou
    # z chyby — pojistka níž hlídá jen to druhé.
    dropped = old[~old["goal_line"].isin(goal_lines)]

    a = set(zip(old.loc[old["goal_line"].isin(goal_lines), "betexplorer_match_id"],
                old.loc[old["goal_line"].isin(goal_lines), "goal_line"]))
    b = set(zip(df["betexplorer_match_id"], df["goal_line"].astype(float)))

    print(f"\nSrovnání s l0.bet_course pro sezóny {seasons}:")
    print(f"  záměrně vynechané řádky mimo {sorted(goal_lines)}: {len(dropped)}"
          f"  (linie {sorted(dropped['goal_line'].unique())})")
    print(f"  dvojic (zápas, linie) ve staré tabulce v rámci ukládaných linií: {len(a)}")
    print(f"  dvojic v novém vstupu:                                          {len(b)}")
    print(f"  ve staré a NE v nové:                                           {len(a - b)}")
    print(f"  v nové navíc:                                                   {len(b - a)}")
    if a - b:
        print("  ⚠️  ukázka chybějících:", sorted(a - b)[:10])
        raise SystemExit("Nový vstup nepokrývá vše, co má stará tabulka — migrace zastavena.")


def main() -> None:
    """CLI — viz docstring modulu. Idempotentní, má ``--dry-run``."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", action="append", required=True,
                        help="CSV s kurzy po sázkovkách; lze zadat vícekrát")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    engine = get_engine()

    print("Načítám vstupy:")
    df = load_csvs(args.csv)
    print(f"\nCelkem k zápisu: {len(df)} řádků, "
          f"{df['betexplorer_match_id'].nunique()} zápasů, "
          f"{df['bookmaker'].nunique()} sázkovek")

    report_against_bet_course(engine, df)

    with engine.connect() as conn:
        exists = conn.execute(text(
            "select to_regclass(:t) is not null"
        ), {"t": f"{SCHEMA}.{TABLE}"}).scalar()
        current = conn.execute(text(
            f"select count(*) from {SCHEMA}.{TABLE}"
        )).scalar() if exists else 0
    print(f"\nTabulka {SCHEMA}.{TABLE}: "
          f"{'existuje, ' + str(current) + ' řádků' if exists else 'zatím neexistuje'}")

    if args.dry_run:
        print("\n--dry-run: nic se nezapisuje.")
        print("Vzorek toho, co by se vložilo:")
        print(df.head(5).to_string(index=False))
        return

    with engine.begin() as conn:
        conn.execute(text(CREATE_SQL))
    print(f"\nTabulka {SCHEMA}.{TABLE} připravena.")

    upsert_dataframe_to_postgres(
        df=df,
        table_name=TABLE,
        primary_key=PRIMARY_KEY,
        schema=SCHEMA,
        conn_string=get_conn_string(),
    )

    with engine.connect() as conn:
        total = conn.execute(text(f"select count(*) from {SCHEMA}.{TABLE}")).scalar()
    print(f"Hotovo. {SCHEMA}.{TABLE} má {total} řádků.")


if __name__ == "__main__":
    main()
