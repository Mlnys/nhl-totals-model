"""Hlavičky dnů v přehledu OddsPortalu (oprava E, 29. 9. 2026).

V den zápasu stránka píše „Today, 29 Sep" bez roku. Do první herní sezóny se
to neznalo a dnešní zápasy se nespárovaly s NHL API — nestáhl se žádný kurz.
"""

from datetime import date

from scripts.utils import oddsportal as op


def test_hlavicka_s_rokem():
    assert op._date_header("01 Oct 2026") == (True, date(2026, 10, 1))


def test_today_dostane_dnesni_datum():
    assert op._date_header("Today, 29 Sep", today=date(2026, 9, 29)) == \
        (True, date(2026, 9, 29))


def test_tomorrow_na_silvestra_je_v_dalsim_roce():
    assert op._date_header("Tomorrow, 01 Jan", today=date(2026, 12, 31)) == \
        (True, date(2027, 1, 1))


def test_yesterday_na_novy_rok_je_v_minulem_roce():
    assert op._date_header("Yesterday, 31 Dec", today=date(2027, 1, 1)) == \
        (True, date(2026, 12, 31))


def test_necitelna_hlavicka_nezdedi_cizi_datum():
    # Hlavička to je, ale datum nejde přečíst: zápasy pod ní se mají viditelně
    # nespárovat, ne převzít datum předchozí skupiny.
    assert op._date_header("Today, 31 Feb", today=date(2026, 9, 29)) == (True, None)


def test_text_ktery_neni_hlavicka():
    assert op._date_header("Boston Bruins - Toronto Maple Leafs") == (False, None)
