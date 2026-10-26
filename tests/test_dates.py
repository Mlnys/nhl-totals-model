"""Sezóna a datum ze zdrojů — jediný zdroj pravdy `scripts/utils/dates.py`.

Sezóna odvozená z celého DataFrame místo z data řádku jednou vyrobila jiný
primární klíč a 66 duplicitních řádků v `l0.game_list`.
"""

from datetime import date

import pandas as pd
import pytest

from scripts.utils import dates


@pytest.mark.parametrize("den, sezona", [
    (date(2026, 9, 29), "2026/2027"),   # od 2026/27 začíná sezóna v září
    (date(2026, 8, 31), "2025/2026"),
    (date(2027, 4, 15), "2026/2027"),   # jaro patří k sezóně, která začala na podzim
])
def test_season_label(den, sezona):
    assert dates.season_label(den) == sezona


def test_current_season_start_year_v_lednu_je_loni():
    assert dates.current_season_start_year(today=date(2027, 1, 5)) == 2026


def test_add_season_column_po_radcich_a_bez_data_zadna_sezona():
    vstup = pd.DataFrame({"d": ["2026-04-05", "2026-10-07", None]})
    vystup = dates.add_season_column(vstup, "d")
    assert list(vystup["season"][:2]) == ["2025/2026", "2026/2027"]
    assert pd.isna(vystup["season"].iloc[2])
    assert "season" not in vstup.columns          # vrací kopii


def test_normalize_date_bez_roku_dopocita_rok_ze_sezony():
    assert dates.normalize_date("18.06.", season_start_year=2025) == date(2026, 6, 18)
    assert dates.normalize_date("05.10.", season_start_year=2025) == date(2025, 10, 5)
    assert dates.normalize_date("Today", today=date(2026, 10, 26)) == date(2026, 10, 26)
