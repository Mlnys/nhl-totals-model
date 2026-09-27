"""Migrace 0003 — tabulka pro kurzy na NADCHÁZEJÍCÍ zápasy.

Proč nová tabulka
-----------------
`l0.bet_course_bookmaker` je klíčovaná ``betexplorer_match_id``, který
u zápasu, jenž se ještě neodehrál, **neexistuje** — BetExplorer ho sice má,
ale spárovat se dá až přes skóre, tedy po zápase. Produkční zdroj je navíc
OddsPortal (rozhodnuto měřením 17. 9. 2026, viz níž), který má vlastní
``event_id``.

Míchat obojí do jedné tabulky by znamenalo mít primární klíč, který je
u poloviny řádků cizí. Tahle tabulka je proto samostatná a drží, **co jsme
viděli v okamžiku rozhodování** — po zápase se kurzy dosypou do
`l0.bet_course_bookmaker` z BetExploreru jako dosud.

Proč po sázkovkách, ne rovnou nejlepší kurz
-------------------------------------------
Stejný důvod jako u `l0.bet_course_bookmaker`: „vezmi maximum" je sázkařské
rozhodnutí, ne vlastnost zdroje, a zapečené v datech se nedá přezkoumat.
Agregaci dělá `bt.best_odds()` v kódu — tedy **táž funkce jako backtest**.

Praktický důvod navíc: bez jména sázkovky se sázka nedá podat. Sbalený řádek
OddsPortalu jméno neuvádí, takže by lístek říkal „vsaď za 1,70" a neřekl kde.

Proč je klíčem ČAS stažení, ne den
----------------------------------
⚠️ **Opraveno 17. 9. 2026, před prvním ostrým použitím.**
První verze měla v klíči ``captured_date``, takže dvě stažení téhož dne se
navzájem přepsala. To je špatně: kurzy se mezi vypsáním a zápasem hýbou
a stažení „ráno" i „těsně před zápasem" padne na týž den — přišlo by se tak
o záznam ceny, za kterou se reálně sázelo.

Tabulka je proto **append-only**: klíčem je ``captured_at`` a nic se nikdy
nepřepisuje. Aby z toho nerostla hromada identických řádků, dělá
`upcoming_odds.store()` **změnovou detekci** — zapíše jen řádky, jejichž kurz
se od posledního uloženého snímku liší. Opakované stažení beze změny tedy
nezapíše nic a chová se jako no-op, ale každý pohyb kurzu zůstane.

🔴 **Nejnovější snímek se vybírá dotazem, ne tím, že by byl v tabulce jediný.**
Dělá to `upcoming_odds.load()` přes ``DISTINCT ON (event_id, goal_line,
bookmaker) … ORDER BY captured_at DESC``. Kdo by si sáhl do tabulky přímo
a zapomněl na to, dostal by promíchané kurzy z různých okamžiků.

⚠️ **`captured_at` se do databáze posílá jako TEXT, ne jako timestamp.**
`upsert_dataframe_to_postgres()` totiž každý datetime sloupec převádí na
``date`` (viz `scripts/utils/db_upsert.py`) — poslaný jako timestamp by se
usekl na datum a celá append-only konstrukce by se tiše zhroutila zpátky
na „jeden snímek na den". Postgres si text na timestamp přetypuje sám.

``captured_date`` zůstává jako běžný sloupec, protože „dej mi snímky ze dne
zápasu" je nejčastější dotaz a přes datum se ptá pohodlněji než přes čas.

Spuštění
--------
``python -m scripts.migrations.0003_odds_upcoming --dry-run`` vypíše, co by
se stalo. Bez ``--dry-run`` tabulku vytvoří. Idempotentní — ``IF NOT EXISTS``.
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import text

from scripts.utils.config import get_engine

TABLE = "l0.odds_upcoming"

DDL = """
CREATE TABLE IF NOT EXISTS l0.odds_upcoming (
    event_id       text              NOT NULL,
    nhl_game_id    bigint,
    goal_line      double precision  NOT NULL,
    bookmaker      text              NOT NULL,
    captured_at    timestamp         NOT NULL,
    captured_date  date              NOT NULL,
    home_team      text              NOT NULL,
    away_team      text              NOT NULL,
    game_date      date,
    over_odds      double precision,
    under_odds     double precision,
    source         text              NOT NULL DEFAULT 'oddsportal',
    scope          text              NOT NULL DEFAULT 'full_time',
    created_at     timestamp,
    updated_at     timestamp,
    PRIMARY KEY (event_id, goal_line, bookmaker, captured_at)
);
"""

INDEX = """
CREATE INDEX IF NOT EXISTS odds_upcoming_game_date_idx
    ON l0.odds_upcoming (game_date, captured_date);
CREATE INDEX IF NOT EXISTS odds_upcoming_latest_idx
    ON l0.odds_upcoming (event_id, goal_line, bookmaker, captured_at DESC);
"""


def exists(conn) -> bool:
    """Existuje už `l0.odds_upcoming`?"""
    return conn.execute(text(
        "select to_regclass('l0.odds_upcoming') is not null")).scalar()


def main(argv: list[str] | None = None) -> int:
    """CLI — viz docstring modulu. Idempotentní, má ``--dry-run``."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true",
                    help="jen vypíše, co by se stalo")
    args = ap.parse_args(argv)

    engine = get_engine()
    with engine.begin() as conn:
        if exists(conn):
            n = conn.execute(text("select count(*) from l0.odds_upcoming")).scalar()
            ma_cas = conn.execute(text(
                "select count(*) from information_schema.columns "
                "where table_schema='l0' and table_name='odds_upcoming' "
                "and column_name='captured_at'")).scalar() > 0
            if ma_cas:
                print(f"✅ {TABLE} už existuje ({n} řádků) — migrace nemá co dělat.")
                return 0
            # Tabulka je z první verze klíče (captured_date). Vznikla
            # 17. 9. 2026 a drží jen ověřovací data z téhož dne, takže se dá
            # přestavět. Kdyby v ní byla ostrá data, musel by tenhle krok
            # být převod, ne drop — proto se počet řádků vypisuje.
            if args.dry_run:
                print(f"[dry-run] {TABLE} má starý klíč (captured_date) "
                      f"a {n} řádků → přestavěla by se na captured_at")
                return 0
            print(f"⚠️  {TABLE} má starý klíč (captured_date) a {n} řádků "
                  f"z ověřování — přestavuji na append-only (captured_at)")
            conn.execute(text("DROP TABLE l0.odds_upcoming"))
        if args.dry_run:
            print(f"[dry-run] vytvořila by se tabulka {TABLE} "
                  f"s PK (event_id, goal_line, bookmaker, captured_date)")
            print(f"[dry-run] a index odds_upcoming_game_date_idx")
            return 0
        conn.execute(text(DDL))
        conn.execute(text(INDEX))
        print(f"✅ vytvořeno {TABLE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
