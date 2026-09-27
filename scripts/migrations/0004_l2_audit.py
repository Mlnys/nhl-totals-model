"""Migrace 0004 — `l2.valuation_bets` se mění na evidenci doporučených sázek.

Rozhodnuto 17. 9. 2026. Dvě věci.

1. `l2.valuation_bets` — přestavba
-----------------------------------
Tabulka vznikla v prototypu jako **kontrolní**: ukládali se do ní všichni
kandidáti na sázku a nikdo s ní dál nepracoval. Chyběl jí přitom `lam_thr`,
`game_date` i `season`, takže z databáze nešlo poznat ani **kdy** se
vyhodnocovalo, ani **proč** zápas neprošel krokem 1 varianty A.

Nově je to **evidence skutečně doporučených sázek** se vším, z čeho jejich
vhodnost plyne (λ_total, práh, edge, kurz, sázkovka), a s místem na výsledek.
Ten se doplní při některém z dalších běhů, jakmile je zápas dohraný, a řádek
se rovnou vyhodnotí při sázce `bt.STAKE_CZK`.

🔴 **Proč je to důležité dřív než cokoli jiného:** kurz v okamžiku doporučení
je **nenávratný údaj**, stejně jako kurzy na nadcházející zápasy. Co se
v listopadu nezapíše, se zpětně nezrekonstruuje.

⚠️ **Nevybraní kandidáti se už neukládají.** Není to ztráta: kurzy **všech**
zápasů hracího dne leží v `l0.odds_upcoming`, takže „co bylo v nabídce"
zůstává doložitelné, a proč zápas neprošel, ukáže `run.overview()` v běhu.

⚠️ **Stará data se zahazují (`DROP TABLE`).** Je to 154 řádků z dubnových běhů
baseline verze, tedy prototypová kontrolní data bez data zápasu. Záloha je
v ``temp_outputs/zaloha_l2_valuation_bets_2026-09-17.csv``.

2. `l2.team_lambda_predictions` — chybí všechny čtyři nové featury K4
--------------------------------------------------------------------
Tabulka má napevno sloupce sady S0, takže produkce v1 do ní ukládá jen průnik
a čtyři featury K4 zahazuje. Zpětná kontrola „počítala produkce totéž co L1?"
proto z databáze udělat nejde.

⚠️ Součin ``team_x_goals_avg_5*opp_x_goals_against_avg_5`` dostává v databázi
jméno ``xg_interaction``. Hvězdička je v názvu sloupce povolená, ale jen
v uvozovkách a v každém dotazu — název, který nutí každého k uvozovkám, je
past. Mapování drží `l2_production.DB_COLUMN_NAME`.

Spuštění
--------
``python -m scripts.migrations.0004_l2_audit --dry-run`` vypíše, co by se
stalo. Bez ``--dry-run`` migruje. Idempotentní.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import text

from scripts.utils.config import get_engine

ZALOHA = Path("temp_outputs/zaloha_l2_valuation_bets_2026-09-17.csv")

#: Featury sady K4, které v `l2.team_lambda_predictions` chybí.
LAMBDA_SLOUPCE = {
    "team_high_danger_shots_avg_5": "double precision",
    "opp_high_danger_shots_against_avg_5": "double precision",
    "team_x_goals_avg_10": "double precision",
    "opp_x_goals_against_avg_10": "double precision",
    "xg_interaction": "double precision",
}

#: Podle tohohle sloupce se pozná, že přestavba proběhla.
ZNAK_NOVE_TABULKY = "profit_czk"

# ⚠️ SQL se drží v ASCII — psycopg2 v tomhle spojení české komentáře
# v DDL neprotlačí (UnicodeEncodeError). Vysvětlení sloupců je v docstringu
# modulu a v `l2_production.py`, ne v SQL.
BETS_DDL = """
CREATE TABLE l2.valuation_bets (
    game_date       date              NOT NULL,
    home_team       text              NOT NULL,
    away_team       text              NOT NULL,
    goal_line       double precision  NOT NULL,
    bet_side        text              NOT NULL,
    source          text              NOT NULL DEFAULT 'prod_v1',
    season          text,

    lambda_total    double precision,
    lam_thr         double precision,
    best_edge       double precision,
    model_prob      double precision,
    book_prob       double precision,
    odds            double precision,
    bookmaker       text,
    n_books         integer,
    stake_czk       double precision,

    nhl_game_id     bigint,
    total_goals_60  integer,
    win             boolean,
    profit_czk      double precision,
    settled_at      timestamp,

    created_at      timestamp,
    updated_at      timestamp,
    PRIMARY KEY (game_date, home_team, away_team, goal_line, bet_side, source)
);
CREATE INDEX IF NOT EXISTS valuation_bets_nevyhodnocene_idx
    ON l2.valuation_bets (game_date) WHERE settled_at IS NULL;
"""


def sloupce(conn, schema: str, tabulka: str) -> set[str]:
    """Jména sloupců tabulky — pro idempotentní `ADD COLUMN IF NOT EXISTS`."""
    return set(conn.execute(text(
        "select column_name from information_schema.columns "
        "where table_schema = :s and table_name = :t"),
        {"s": schema, "t": tabulka}).scalars())


def main(argv: list[str] | None = None) -> int:
    """CLI — viz docstring modulu. Idempotentní, má ``--dry-run``."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    dry = args.dry_run
    znacka = "[dry-run] " if dry else ""

    engine = get_engine()
    with engine.begin() as conn:
        # ── 1. přestavba valuation_bets ──────────────────────────────────
        mame = sloupce(conn, "l2", "valuation_bets")
        if ZNAK_NOVE_TABULKY in mame:
            n = conn.execute(text("select count(*) from l2.valuation_bets")).scalar()
            print(f"{znacka}valuation_bets: už je v nové podobě ({n} řádků)")
        else:
            n = conn.execute(text("select count(*) from l2.valuation_bets")).scalar()
            if not ZALOHA.exists():
                raise RuntimeError(
                    f"záloha {ZALOHA} neexistuje — migrace by zahodila {n} řádků "
                    f"bez možnosti návratu. Nejdřív zálohovat.")
            if dry:
                print(f"{znacka}valuation_bets: {n} řádků by se zahodilo "
                      f"(záloha {ZALOHA} existuje) a tabulka by se přestavěla")
            else:
                conn.execute(text("DROP TABLE l2.valuation_bets"))
                conn.execute(text(BETS_DDL))
                print(f"valuation_bets: přestavěna (zahozeno {n} prototypových "
                      f"řádků, záloha v {ZALOHA})")

        # ── 2. featury K4 do team_lambda_predictions ─────────────────────
        mame = sloupce(conn, "l2", "team_lambda_predictions")
        chybi = [c for c in LAMBDA_SLOUPCE if c not in mame]
        if not chybi:
            print(f"{znacka}team_lambda_predictions: sloupce sedí")
        elif dry:
            print(f"{znacka}team_lambda_predictions: přidat {', '.join(chybi)}")
        else:
            for c in chybi:
                conn.execute(text(
                    f"ALTER TABLE l2.team_lambda_predictions "
                    f"ADD COLUMN {c} {LAMBDA_SLOUPCE[c]}"))
            print(f"team_lambda_predictions: přidáno {', '.join(chybi)}")

        if dry:
            conn.rollback()

    print("✅ dry-run — nic se nezměnilo" if dry else "✅ hotovo")
    return 0


if __name__ == "__main__":
    sys.exit(main())
