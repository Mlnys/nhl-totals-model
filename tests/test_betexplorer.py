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


# ── Nadcházející zápasy: záloha kurzů OddsPortalu (4. 11. 2026) ──────────────
# Vstupy jsou vymyšlené; tvar řádků odpovídá stránce změřené 4. 11. 2026.

from datetime import date  # noqa: E402

_VYPIS = """
<table class="table-main">
<tr><th></th><th>B's</th></tr>
<tr><td class="table-main__datetime">Tomorrow 01:30</td>
  <td class="h-text-left"><a class="in-match" href="/hockey/usa/nhl/a-b/AAAAAAA1/">
  <span>Home One</span> - <span>Away One</span></a></td></tr>
<tr><td class="table-main__datetime"></td>
  <td class="h-text-left"><a class="in-match" href="/hockey/usa/nhl/c-d/AAAAAAA2/">
  <span>Home Two</span> - <span>Away Two</span></a></td></tr>
<tr><td class="table-main__datetime">Postp.</td>
  <td class="h-text-left"><a class="in-match" href="/hockey/usa/nhl/e-f/AAAAAAA3/">
  <span>Home Three</span> - <span>Away Three</span></a></td></tr>
<tr><td class="table-main__datetime"></td>
  <td class="h-text-left"><a class="in-match" href="/hockey/usa/nhl/g-h/AAAAAAA4/">
  <span>Home Four</span> - <span>Away Four</span></a></td></tr>
<tr><td class="table-main__datetime">02.01. 19:00</td>
  <td class="h-text-left"><a class="in-match" href="/hockey/usa/nhl/i-j/AAAAAAA5/">
  <span>Home Five</span> - <span>Away Five</span></a></td></tr>
</table>
"""

_SILVESTR = date(2026, 12, 31)


def test_vypis_zapas_bez_casu_dedi_cas_predchoziho_radku():
    f = bx.parse_fixtures(_VYPIS, today=_SILVESTR).set_index("betexplorer_match_id")
    assert f.loc["AAAAAAA1", "date_page"] == date(2027, 1, 1)
    assert f.loc["AAAAAAA2", "date_page"] == date(2027, 1, 1)
    assert f.loc["AAAAAAA2", "time_page"] == "01:30"


def test_vypis_necitelny_cas_se_nededi():
    """Řádky pod nečitelným časem se mají viditelně nespárovat, ne převzít
    datum předchozí skupiny."""
    f = bx.parse_fixtures(_VYPIS, today=_SILVESTR).set_index("betexplorer_match_id")
    assert f.loc["AAAAAAA3", "date_page"] is None
    assert f.loc["AAAAAAA4", "date_page"] is None


def test_vypis_datum_bez_roku_pres_silvestra_je_v_dalsim_roce():
    f = bx.parse_fixtures(_VYPIS, today=_SILVESTR).set_index("betexplorer_match_id")
    assert f.loc["AAAAAAA5", "date_page"] == date(2027, 1, 2)


def test_vypis_domaci_a_hoste_z_odkazu_zapasu():
    f = bx.parse_fixtures(_VYPIS, today=_SILVESTR)
    assert list(f.iloc[0][["home_team", "away_team"]]) == ["Home One", "Away One"]
    assert len(f) == 5


_STRANKA_TYMU = """
<table class="table-main">
<tr><th colspan="8"><a href="/hockey/usa/nhl/">USA: NHL - Main</a></th></tr>
<tr><td></td><td><strong>Home Team</strong></td>
  <td><a href="/hockey/team/away-team/TTTTTTT1/">Away Team</a></td>
  <td class="table-main__odds"></td><td class="table-main__odds"></td>
  <td class="table-main__odds"></td>
  <td><a href="/hockey/usa/nhl/home-team-away-team/BBBBBBB1/">details</a></td>
  <td class="h-text-right">01.12.2026 01:00</td></tr>
<tr><td></td><td><a href="/hockey/team/other/TTTTTTT2/">Other Team</a></td>
  <td><strong>Home Team</strong></td>
  <td class="table-main__odds"></td><td class="table-main__odds"></td>
  <td class="table-main__odds"></td>
  <td><a href="/hockey/usa/nhl/other-team-home-team/BBBBBBB2/">details</a></td>
  <td class="h-text-right">03.12.2026 02:00</td></tr>
</table>
"""


def test_stranka_tymu_sahá_pres_prelom_mesice_a_bere_odkaz_zapasu_ne_soupere():
    t = bx.parse_team_fixtures(_STRANKA_TYMU, today=date(2026, 11, 30))
    assert list(t["betexplorer_match_id"]) == ["BBBBBBB1", "BBBBBBB2"]
    assert t.iloc[0]["date_page"] == date(2026, 12, 1)
    assert list(t.iloc[0][["home_team", "away_team"]]) == ["Home Team", "Away Team"]
    assert list(t.iloc[1][["home_team", "away_team"]]) == ["Other Team", "Home Team"]


@pytest.mark.parametrize("text, cekam", [
    ("Today 23:00", (date(2026, 12, 31), "23:00")),
    ("Tomorrow 01:30", (date(2027, 1, 1), "01:30")),
    ("01.12.2026 01:00", (date(2026, 12, 1), "01:00")),
    ("31.02. 01:00", None),
    ("15:30", None),
])
def test_fixture_datetime(text, cekam):
    assert bx.fixture_datetime(text, _SILVESTR) == cekam


def test_kurzy_nadchazejiciho_zapasu_jdou_na_segment_0(monkeypatch):
    """Archiv je `/1/ou/`, nadcházející zápas `/0/ou/` (jako `match_init_old`)."""
    volano = []

    class Odpoved:
        def raise_for_status(self):
            pass

        def json(self):
            return {"odds": ""}

    def get(url, **kw):
        volano.append(url)
        return Odpoved()

    monkeypatch.setattr(bx.requests, "get", get)
    assert bx.fetch_bookmaker_odds("AAAAAAA1", tries=1, goal_lines=[5.5],
                                   upcoming=True) == []
    assert bx.fetch_bookmaker_odds("AAAAAAA1", tries=1, goal_lines=[5.5]) == []
    assert "/AAAAAAA1/0/ou/" in volano[0]
    assert "/AAAAAAA1/1/ou/" in volano[1]
