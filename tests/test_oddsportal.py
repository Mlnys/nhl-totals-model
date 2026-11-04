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


# ── Sekce „Betting Exchanges" (nález 3. 11. 2026) ───────────────────────────
# OddsPortal přeřadil české sázkovky do sekce, která se objeví jen pod
# rozbalenou linií a sama linii nenese. Vstupy vymyšlené, tvar podle stránky.

class _Stranka:
    def __init__(self, html):
        self.page_source = html


_RADEK = ("<div><div>{kdo}</div><div>claim bonus</div><div>{strana}</div>"
          "<div>{o}</div><div>(0)</div><div>{u}</div><div>95.3%</div></div>")


def _burza(linie="+4.5", sekci=1, lay=False):
    radky = _RADEK.format(kdo="Chance.cz", strana="Back", o="1.33", u="3.36")
    if lay:
        radky += _RADEK.format(kdo="Burza", strana="Lay", o="1.40", u="3.20")
    sekce = f"<section><h2>Betting Exchanges</h2>{radky}</section>" * sekci
    return _Stranka(f"<table><tr><td><span>Over/Under {linie}</span></td></tr></table>{sekce}")


def test_burza_pod_ctenou_linii_da_kurz_back():
    assert op._read_exchange_books(_burza(), "+4.5") == [
        {"bookmaker": "Chance.cz", "over_odds": 1.33, "under_odds": 3.36}]


def test_burza_pod_jinou_linii_se_necte():
    assert op._read_exchange_books(_burza(linie="+5.5"), "+4.5") == []


def test_dve_sekce_burzy_se_nectou():
    """Linie v řádku není — u dvou sekcí by nešlo říct, ke které patří."""
    assert op._read_exchange_books(_burza(sekci=2), "+4.5") == []


def test_strana_lay_do_kurzu_nepatri():
    knihy = op._read_exchange_books(_burza(lay=True), "+4.5")
    assert [k["bookmaker"] for k in knihy] == ["Chance.cz"]
