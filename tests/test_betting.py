"""Výpočty, které sdílí trénink, backtest i produkce (`scripts/utils/betting.py`).

🔴 Parametry pravidla (kvantil, minimální historie, linie, strana, mez edge)
se sem předávají **vymyšlené** — testuje se mechanika, ne hodnoty ze
`strategy.yaml`. Testy proto běží stejně s privátní vrstvou i bez ní.
"""

import math

import numpy as np
import pandas as pd
import pytest

from scripts.utils import betting as bt


def _p_nejvys(k: int, lam: float) -> float:
    """P(X <= k) pro Poissonovo rozdělení — nezávisle na scipy."""
    return sum(math.exp(-lam) * lam**i / math.factorial(i) for i in range(k + 1))


# --- pravděpodobnosti gólů ---------------------------------------------------

@pytest.mark.parametrize("lam", [2.5, 6.0, 9.0])
def test_goal_probs_sedi_s_nezavislym_vypoctem_vcetne_chvostu(lam):
    # Při λ = 9 je P(X >= 13) přes desetinu. Useknuté `poisson.pmf` ji
    # přičetlo celou k UNDER — tenhle test by to chytil.
    p = bt.goal_probs(lam)
    for line in bt.GOAL_LINES:
        under = _p_nejvys(math.floor(line), lam)
        assert p[f"under_{line}"] == pytest.approx(under, abs=1e-12)
        assert p[f"over_{line}"] == pytest.approx(1 - under, abs=1e-12)
        assert p[f"over_{line}"] + p[f"under_{line}"] == pytest.approx(1)


def test_devig_secte_na_jedna_a_zachova_pomer():
    over, under = bt.devig(pd.Series([2.0, 1.5]), pd.Series([2.0, 2.5]))
    assert list(over + under) == pytest.approx([1, 1])
    assert over.iloc[0] == pytest.approx(0.5)            # férový trh
    assert over.iloc[1] == pytest.approx(0.625)          # (1/1,5) / (1/1,5 + 1/2,5)


def test_overround_pod_jedna_je_arbitraz():
    assert bt.overround(pd.Series([1.9]), pd.Series([1.9])).iloc[0] > 1
    assert bt.overround(pd.Series([2.1]), pd.Series([2.1])).iloc[0] < 1


# --- nejlepší kurz -----------------------------------------------------------

@pytest.fixture
def kurzy():
    return pd.DataFrame({
        "betexplorer_match_id": ["Z1", "Z1", "Z1", "Z2", "Z2"],
        "goal_line": [5.5] * 5,
        "bookmaker": ["A", "B", "C", "A", "B"],
        "over":  [1.80, 1.95, 1.85, 2.00, 2.10],
        "under": [2.05, 1.90, 2.10, 1.85, 1.80],
    })


def test_best_odds_bere_maximum_na_kazde_strane_zvlast(kurzy):
    out = bt.best_odds(kurzy, bookmakers=None).set_index("betexplorer_match_id")
    assert (out.loc["Z1", "over"], out.loc["Z1", "over_book"]) == (1.95, "B")
    assert (out.loc["Z1", "under"], out.loc["Z1", "under_book"]) == (2.10, "C")
    assert (out.loc["Z2", "over"], out.loc["Z2", "under"]) == (2.10, 1.85)
    assert list(out["n_books"]) == [3, 2]


def test_best_odds_filtruje_sazkovky_a_pocet_sazkovek(kurzy):
    jen_ac = bt.best_odds(kurzy, bookmakers=("A", "C")).set_index("betexplorer_match_id")
    assert jen_ac.loc["Z1", "over"] == 1.85                # B se nepočítá
    aspon_tri = bt.best_odds(kurzy, bookmakers=None, min_books=3)
    assert list(aspon_tri["betexplorer_match_id"]) == ["Z1"]


# --- práh λ ------------------------------------------------------------------

@pytest.fixture
def odehrane():
    return pd.DataFrame({
        "date_et": ["2026-10-01", "2026-10-01", "2026-10-02",
                    "2026-10-03", "2026-10-03"],
        "lambda_total": [5.0, 6.0, 7.0, 9.0, 9.5],
    })


def test_prah_je_jeden_na_den_a_historie_konci_predchozim_dnem(odehrane):
    thr = bt.lambda_day_threshold(odehrane, q=0.5, min_history=3)
    assert thr.iloc[:3].isna().all()          # 0 a 2 zápasy historie < 3
    assert list(thr.iloc[3:]) == [6.0, 6.0]   # medián z 5, 6, 7 — dnešek ne


def test_prah_se_nezmeni_tim_co_se_hraje_tentyz_den(odehrane):
    pred = bt.lambda_day_threshold(odehrane, q=0.5, min_history=3).iloc[3]
    jine = odehrane.copy()
    jine.loc[jine["date_et"] == "2026-10-03", "lambda_total"] = [1.0, 2.0]
    jine.loc[len(jine)] = ["2026-10-03", 0.5]
    po = bt.lambda_day_threshold(jine, q=0.5, min_history=3)
    assert (po[jine["date_et"] == "2026-10-03"] == pred).all()


def test_produkcni_prah_je_tentyz_jako_backtestovy(odehrane):
    backtest = bt.lambda_day_threshold(odehrane, q=0.5, min_history=3)
    for den, ocekavany in zip(odehrane["date_et"], backtest):
        produkce = bt.lambda_threshold_at(odehrane, den, q=0.5, min_history=3)
        assert (math.isnan(produkce) and math.isnan(ocekavany)) or produkce == ocekavany
    # den po posledním zápase: historie je všechno odehrané
    assert bt.lambda_threshold_at(odehrane, "2026-10-04", q=0.5, min_history=3) == 7.0


# --- výběr sázky -------------------------------------------------------------

def test_select_variant_a_mechanika():
    k = pd.DataFrame({
        #               vybraný  méně edge  edge=mez  NaN práh  jiná strana  jiná linie  λ nad prahem  λ = práh
        "game_id":      [1,       1,         2,        3,        4,           5,          6,            7],
        "goal_line":    [5.5,     5.5,       5.5,      5.5,      5.5,         4.5,        5.5,          5.5],
        "bet_side":     ["over",  "over",    "over",   "over",   "under",     "over",     "over",       "over"],
        "best_edge":    [0.20,    0.15,      0.10,     0.30,     0.30,        0.30,       0.30,         0.30],
        "lambda_total": [5.0,     5.0,       5.0,      5.0,      5.0,         5.0,        7.0,          6.0],
        "lam_thr":      [6.0,     6.0,       6.0,      np.nan,   6.0,         6.0,        6.0,          6.0],
    })
    vyber = bt.select_variant_a(k, game_key=["game_id"], line=5.5, side="over",
                                min_edge=0.10)
    assert list(vyber["game_id"]) == [1, 7]
    assert vyber.set_index("game_id").loc[1, "best_edge"] == 0.20   # jedna sázka, ta lepší


def test_add_edges_edge_jedne_strany_je_minus_edge_druhe():
    df = pd.DataFrame({"m_over": [1 / 0.6, 1 / 0.4], "m_under": [1 / 0.4, 1 / 0.6],
                       "b_over": [1.9, 1.9], "b_under": [1.9, 1.9]})
    out = bt.add_edges(df, model_over="m_over", model_under="m_under",
                       book_over="b_over", book_under="b_under")
    assert list(out["edge_under"]) == pytest.approx(list(-out["edge_over"]))
    assert list(out["best_edge"]) == pytest.approx([0.1, 0.1])
    assert list(out["bet_side"]) == ["over", "under"]


def test_settle_vyhodnoti_proti_zadanemu_totalu():
    s = pd.DataFrame({
        "bet_side": ["under", "under", "over", "over"],
        "goal_line": [5.5] * 4,
        "total_60": [5, 6, 6, 5],
        "real_book_over": [2.0, 2.0, 1.8, 1.8],
        "real_book_under": [1.7, 1.7, 2.1, 2.1],
    })
    out = bt.settle(s, total_goals="total_60")
    assert list(out["win"]) == [True, False, True, False]
    assert list(out["profit"]) == pytest.approx([0.7, -1, 0.8, -1])
