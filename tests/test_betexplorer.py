"""Skóre z BetExploreru → skóre po 60 minutách.

🔴 Na `score_60min()` stojí cílová proměnná modelu i vyhodnocení sázek
(trh je 60 minut, `docs/ARCHITECTURE.md`, invariant č. 1). Záměna za skóre
včetně prodloužení by nic neshodila — jen by tiše posunula všechny totaly.
"""

import pytest

from scripts.utils import betexplorer as bx


@pytest.mark.parametrize("skore, po_60", [
    ("4:3AET", "3:3"),   # prodloužení, vyhráli domácí
    ("3:4AET", "3:3"),   # prodloužení, vyhráli hosté
    ("3:2AfP", "2:2"),   # nájezdy, vyhráli domácí
    ("2:3AfP", "2:2"),   # nájezdy, vyhráli hosté
])
def test_po_prodlouzeni_i_najezdech_se_odecte_gol_viteznemu_tymu(skore, po_60):
    assert bx.score_60min(skore) == po_60


def test_skore_bez_znacky_zustava():
    assert bx.score_60min("5:2") == "5:2"


def test_necitelne_skore_vrati_none():
    assert bx.score_60min("zrušeno") is None


@pytest.mark.parametrize("ze_stranky, v_databazi", [
    ("3:2 AET", "3:2AET"),                                  # Selenium s mezerou
    ("4:3 AfP (0:1, 1:1, 2:1, 0:0, 2:0)", "4:3AfP"),        # stránka týmu
    ("8:1 (1:0, 4:1, 3:0)", "8:1"),
    ("5:2", "5:2"),
])
def test_normalize_score_sjednoti_zapis_na_tvar_databaze(ze_stranky, v_databazi):
    assert bx.normalize_score(ze_stranky) == v_databazi


def test_parse_score_vraci_surove_skore_vcetne_prodlouzeni():
    assert bx.parse_score("3:2AET") == (3, 2)
    assert bx.parse_score("bez skóre") is None
