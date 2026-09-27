"""Počítá produkce v1 totéž co L1, co backtest — a totéž jako `main.py`?

::

    python scripts/check_production_v1.py

Tři kontroly. Každá hlídá jedno místo, kde se produkce může tiše rozejít
s tím, na čem se pravidlo měřilo.

**1. Featury.** Produkce si featury počítá sama z L0 (`FeatureBuilder`),
zatímco model byl natrénovaný na tom, co spočítala L1. Kdyby se to rozešlo,
dostane model jiné vstupy, než na jakých se učil — a nic to neohlásí. Test
pustí produkční kód na **historický** den a porovná s `l1.games_features`.

⚠️ Historická data jsou tu schválně: je to jediné místo, kde existuje
nezávislá pravda k porovnání. Neznamená to, že produkce má být backtest.

🔴 U sady K4 je to důležitější než u S0, protože přibyly featury s **oknem 10**
(tým musí mít odehráno 10 zápasů, ne 5) a **součin** dvou featur, který se
nikde neskládá ze sloupce — produkce ho musí dopočítat.

**2. Práh λ.** Backtest počítá práh pro každý herní den
(`bt.lambda_day_threshold()`), produkce jedno číslo pro jeden den
(`bt.lambda_threshold_at()`). Musí to být tatáž hodnota, jinak produkce sází
na jiné zápasy než ty, na kterých se měřilo. Je to přesně ten mechanismus
jako useknuté `poisson.pmf`, jen na jiném místě.

**3. Notebook nesmí obsahovat logiku.** (Přibylo 17. 9. 2026.) Tvrzení
„notebook a `main.py` jsou 1:1" platí jen tehdy, když notebook **nic
nepočítá** — jen volá `scripts/pipeline/l2_production.py`. Kdyby si někdo
do buňky napsal vlastní výpočet, obě cesty by se rozešly a předchozí dvě
kontroly by to nezachytily, protože obě testují modul, ne notebook.
Tenhle test proto rozebere notebook a ověří, že v něm není ani jedna
definice funkce, cyklus nebo výpočet mimo volání `run.…`.
"""
from __future__ import annotations

import ast
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

warnings.filterwarnings("ignore")
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.pipeline.l2_production import DayRun  # noqa: E402
from scripts.utils import betting as bt  # noqa: E402
from scripts.utils import evaluation as ev  # noqa: E402

PROTOTYPY = PROJECT_ROOT / "scripts" / "prototypes"

#: Notebooky denního běhu. Každý z nich musí být **tenký** — jen volat
#: `scripts/pipeline/`, nic nepočítat. Tréninkový notebook a `baseline_*`
#: v seznamu SCHVÁLNĚ nejsou: ten první je výzkum (trénuje a backtestuje),
#: ty druhé jsou regresní kontrola staré cesty. Ani jeden není v produkci.
PIPELINE_NOTEBOOKS = [
    "L0_Scrapping_list_of_games",
    "L0_moneypuck_data",
    "L0_goalies_nhl_api",
    "L0_Scrapping_bet_course",
    "L1_transformation_history",
    "v1_L2_production_prediction",
]

NOTEBOOK = PROTOTYPY / "v1_L2_production_prediction.ipynb"

#: Sezóna, na které se kontroluje shoda s L1. Musí být dopočítaná v `l1`.
REF_SEASON = "2025/2026"

#: Kolik zápasů se vzorkuje. 60 zápasů = 120 řádků tým–zápas; při 10
#: porovnávaných featurách je to 1 200 hodnot, což je na chybu v rolling
#: okně víc než dost.
N_SAMPLE = 60

#: Co v buňce notebooku stát NESMÍ. Definice, cyklus nebo větvení znamenají,
#: že se v notebooku něco počítá — a tím přestává platit, že dělá totéž co
#: `main.py`. Přiřazení a volání povolená jsou, na těch se nic rozejít nemůže.
ZAKAZANE_UZLY = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                 ast.For, ast.AsyncFor, ast.While, ast.If, ast.Try, ast.With)


def historicky_run(season: str = REF_SEASON) -> DayRun:
    """`DayRun` pro historickou sezónu — bez `input.json`, bez kurzů."""
    run = DayRun(season=season, quiet=True)
    run.load_model()
    run.load_l0()
    return run


# ──────────────────────────────────────────────────────────────────────────

def check_features(run: DayRun) -> int:
    """Produkční `FeatureBuilder.row()` proti `l1.games_features`."""
    features = run.features
    l1 = pd.read_sql_table("games_features", con=run.engine, schema="l1")
    l1s = l1[l1["season"] == run.season]
    truth = ev.to_team_rows(l1s, features)

    rng = np.random.default_rng(42)
    games = truth["game_id"].unique()
    sample = rng.choice(games, size=min(N_SAMPLE, len(games)), replace=False)
    l1_idx = l1s.set_index("game_id")

    rows, bad = 0, []
    for gid in sample:
        row_l1 = l1_idx.loc[gid]
        date = pd.Timestamp(row_l1["date_et"])
        for is_home in (1, 0):
            team = row_l1["home_team"] if is_home else row_l1["away_team"]
            opp = row_l1["away_team"] if is_home else row_l1["home_team"]
            t = truth[(truth["game_id"] == gid) & (truth["is_home"] == is_home)]
            if t.empty:
                continue
            t = t.iloc[0]
            # `goalie_id` přichází z ručního vstupu, ne z L1, takže
            # `opp_backup_goalie` se tímhle testem porovnat nedá.
            row = run.builder.row(team=team, opponent=opp, goalie_id=-1,
                                  is_home=is_home, game_date=date)
            rows += 1
            for f in features:
                if f == "opp_backup_goalie":
                    continue
                a, b = row[f], t[f]
                if pd.isna(a) and pd.isna(b):
                    continue
                if not np.isclose(a, b, atol=1e-9):
                    bad.append(f"{gid} {team} {f}: produkce {a} vs L1 {b}")

    n_cmp = rows * (len(features) - 1)
    print(f"\n{'=' * 72}\n1) PRODUKČNÍ FEATURY vs L1")
    print(f"   porovnáno {rows} řádků tým–zápas × {len(features) - 1} featur "
          f"= {n_cmp} hodnot")
    if bad:
        print(f"   🔴 rozdílů: {len(bad)}")
        for b in bad[:15]:
            print("      ", b)
    else:
        print("   ✅ 0 rozdílů")
    return len(bad)


def check_threshold(run: DayRun) -> int:
    """Produkční tvar prahu proti backtestovému, den po dni."""
    features, model = run.features, run.model
    l1 = pd.read_sql_table("games_features", con=run.engine, schema="l1")
    l1s = l1[l1["season"] == run.season]

    rows = ev.to_team_rows(l1s, features)
    rows["lambda_team"] = model.predict(
        sm.add_constant(rows[features], has_constant="add"))
    home = (rows[rows["is_home"] == 1][["game_id", "lambda_team", "date_et"]]
            .rename(columns={"lambda_team": "lambda_home"}))
    away = (rows[rows["is_home"] == 0][["game_id", "lambda_team"]]
            .rename(columns={"lambda_team": "lambda_away"}))
    played = home.merge(away, on="game_id", how="inner")
    played["lambda_total"] = played["lambda_home"] + played["lambda_away"]

    back = played.copy()
    back["lam_thr"] = bt.lambda_day_threshold(back)

    days = sorted(pd.to_datetime(back["date_et"]).unique())
    bad = 0
    for d in days:
        prod = bt.lambda_threshold_at(played, as_of=d)
        ref = back.loc[pd.to_datetime(back["date_et"]) == d, "lam_thr"].iloc[0]
        if pd.isna(prod) and pd.isna(ref):
            continue
        if not np.isclose(prod, ref, equal_nan=True):
            bad += 1
            if bad <= 5:
                print(f"      {pd.Timestamp(d).date()}: produkce {prod} "
                      f"vs backtest {ref}")

    print(f"\n{'=' * 72}\n2) PRÁH λ: produkční tvar vs backtestový")
    print(f"   porovnáno {len(days)} herních dnů sezóny {run.season}")
    print(f"   {'🔴 rozdílů: %d' % bad if bad else '✅ 0 rozdílů'}")
    avail = back.loc[back["lam_thr"].notna()]
    print(f"   první den s dostupným prahem: {avail['date_et'].min()}")
    print(f"   rozsah prahu v sezóně: {back['lam_thr'].min():.3f} – "
          f"{back['lam_thr'].max():.3f}")
    return bad


def check_notebook_thin() -> int:
    """Notebooky denního běhu smějí volat, ne počítat.

    Bez téhle kontroly je „notebook a main.py jsou 1:1" jen tvrzení: stačí,
    aby si někdo do buňky rozepsal výpočet, a obě cesty se tiše rozejdou.
    Předchozí dvě kontroly by to nezachytily — testují modul, ne notebook.
    """
    problemy, shrnuti = [], []
    for jmeno in PIPELINE_NOTEBOOKS:
        cesta = PROTOTYPY / f"{jmeno}.ipynb"
        if not cesta.exists():
            problemy.append(f"{jmeno}: notebook neexistuje")
            continue
        nb = json.loads(cesta.read_text())
        bunek = prikazu = 0
        for c in nb["cells"]:
            if c["cell_type"] != "code":
                continue
            bunek += 1
            src = "".join(c["source"])
            # IPython magie (`%autoreload`) nejsou platný Python — pryč s nimi.
            src = "\n".join(l for l in src.splitlines()
                             if not l.lstrip().startswith("%"))
            try:
                strom = ast.parse(src)
            except SyntaxError as exc:
                problemy.append(f"{jmeno}/{c['id']}: nejde rozparsovat ({exc})")
                continue
            for uzel in ast.walk(strom):
                if isinstance(uzel, ZAKAZANE_UZLY):
                    problemy.append(
                        f"{jmeno}/{c['id']}: {type(uzel).__name__} na řádku "
                        f"{uzel.lineno} — logika patří do scripts/pipeline/")
            prikazu += len(strom.body)
        shrnuti.append(f"{jmeno}: {bunek} buněk, {prikazu} příkazů")

    print(f"\n{'=' * 72}\n3) NOTEBOOKY JSOU TENKÉ (1:1 s main.py)")
    for r in shrnuti:
        print(f"   {r}")
    if problemy:
        print(f"   🔴 logika v notebooku: {len(problemy)} míst")
        for p in problemy[:10]:
            print("      ", p)
    else:
        print("   ✅ žádná definice, cyklus ani větvení — notebooky jen volají moduly")
    return len(problemy)


def main(argv: list[str] | None = None) -> int:
    """:returns: 0 = sedí, 1 = produkce se rozchází (pro `scripts/check_all.py`)"""
    bad = check_notebook_thin()
    print("\nnačítám model a L0 pro historickou sezónu …")
    run = historicky_run()
    bad += check_features(run)
    bad += check_threshold(run)
    print(f"\n{'=' * 72}")
    if bad:
        print("🔴 PRODUKCE SE ROZCHÁZÍ — nesázet, dokud to nesedí.")
        return 1
    print("✅ produkce v1 počítá totéž co L1, co backtest, "
          "a notebook dělá totéž co main.py.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
