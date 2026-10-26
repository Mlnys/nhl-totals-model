"""Dávky hracího dne — `game_input.filtr_davky()` je jediné místo, které o nich rozhoduje.

Časný zápas = začátek v našem čase před hranicí (``davka.hranice``)
v den hracího dne podle NHL. Hranice je tady v testu pevná, aby test nezávisel
na tom, na kolik je zrovna nastavená v `config.yaml`.
"""

import pandas as pd
import pytest

from scripts.pipeline import game_input as gi


@pytest.fixture(autouse=True)
def hranice_23(monkeypatch):
    monkeypatch.setattr(gi, "get_setting", lambda klic: "23:00")


def _rozpis(*zapasy):
    return pd.DataFrame(zapasy, columns=["home_team", "date_et", "start_utc"])


def test_hranice_23_00_v_letnim_case():
    # 20. 10. 2026 je Praha v letním čase (UTC+2)
    rozpis = _rozpis(
        ("A", "2026-10-20", "2026-10-20T20:59:00Z"),   # 22:59 → časný
        ("B", "2026-10-20", "2026-10-20T21:00:00Z"),   # 23:00 → noční
        ("C", "2026-10-20", "2026-10-20T23:00:00Z"),   # 01:00 dalšího dne → noční téhož hracího dne
    )
    assert list(gi.filtr_davky(rozpis, "casne")["home_team"]) == ["A"]
    assert list(gi.filtr_davky(rozpis, "nocni")["home_team"]) == ["B", "C"]


def test_hranice_se_neposune_v_den_zmeny_casu():
    # 25. 10. 2026 ve 3:00 končí letní čas; večer je UTC+1. Hranice počítaná
    # jako „půlnoc + 23 h" by vyšla na 22:00 místního času.
    rozpis = _rozpis(
        ("A", "2026-10-25", "2026-10-25T21:30:00Z"),   # 22:30 SEČ → časný
        ("B", "2026-10-25", "2026-10-25T22:30:00Z"),   # 23:30 SEČ → noční
    )
    assert list(gi.filtr_davky(rozpis, "casne")["home_team"]) == ["A"]
    assert list(gi.filtr_davky(rozpis, "nocni")["home_team"]) == ["B"]


def test_bez_davky_cely_den():
    rozpis = _rozpis(("A", "2026-10-20", "2026-10-20T17:00:00Z"))
    assert gi.filtr_davky(rozpis, None).equals(rozpis)


def test_neznama_davka_je_chyba():
    rozpis = _rozpis(("A", "2026-10-20", "2026-10-20T17:00:00Z"))
    with pytest.raises(ValueError):
        gi.filtr_davky(rozpis, "odpoledni")
