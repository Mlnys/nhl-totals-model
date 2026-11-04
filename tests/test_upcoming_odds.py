"""Záloha kurzů z BetExploreru (4. 11. 2026): které zápasy dohledat a jak
nemíchat zdroje. Vstupy vymyšlené."""

import pandas as pd

from scripts.pipeline import upcoming_odds as uo

_TED = pd.Timestamp("2026-11-04 22:00", tz="UTC")


def _rozpis():
    return pd.DataFrame({
        "nhl_game_id": [1, 2, 3, 4],
        "home_team": ["A", "C", "E", "G"],
        "away_team": ["B", "D", "F", "H"],
        "start_utc": ["2026-11-05T00:30:00Z", "2026-11-04T18:00:00Z",
                      "2026-11-05T03:00:00Z", None],
    })


def _kurzy(ids):
    return pd.DataFrame({"nhl_game_id": ids, "goal_line": 5.5})


def test_zaloha_jen_pro_zapasy_bez_kurzu():
    chybi = uo.zapasy_pro_zalohu(_rozpis(), _kurzy([1, 3, 4]), now=_TED)
    assert chybi.empty or list(chybi["nhl_game_id"]) == []


def test_rozehrany_zapas_se_nedohledava():
    """Zápas 2 začal ve 18:00 UTC — OddsPortal ho nevypisuje schválně."""
    chybi = uo.zapasy_pro_zalohu(_rozpis(), _kurzy([1]), now=_TED)
    assert list(chybi["nhl_game_id"]) == [3, 4]


def test_bez_casu_zacatku_se_zapas_dohledava():
    """Radši dotaz navíc než tiše chybějící kurz."""
    chybi = uo.zapasy_pro_zalohu(_rozpis(), _kurzy([1, 3]), now=_TED)
    assert list(chybi["nhl_game_id"]) == [4]


def test_spadly_hlavni_zdroj_vse_nezacate_do_zalohy():
    chybi = uo.zapasy_pro_zalohu(_rozpis(), pd.DataFrame(), now=_TED)
    assert list(chybi["nhl_game_id"]) == [1, 3, 4]


def test_zapas_ze_dvou_zdroju_si_necha_novejsi():
    db = pd.DataFrame({
        "event_id": ["OP1", "OP1", "BX1", "OP2"],
        "home_team": ["A", "A", "A", "C"],
        "away_team": ["B", "B", "B", "D"],
        "source": ["oddsportal", "oddsportal", "betexplorer", "oddsportal"],
        "captured_at": pd.to_datetime(["2026-11-04 21:00", "2026-11-04 21:00",
                                       "2026-11-04 22:00", "2026-11-04 21:00"]),
    })
    assert list(uo.jeden_zdroj_na_zapas(db)["event_id"]) == ["BX1", "OP2"]


def test_jeden_zdroj_projde_beze_zmeny():
    db = pd.DataFrame({"event_id": ["OP1"], "home_team": ["A"], "away_team": ["B"],
                       "source": ["oddsportal"],
                       "captured_at": pd.to_datetime(["2026-11-04 21:00"])})
    assert uo.jeden_zdroj_na_zapas(db).equals(db)
