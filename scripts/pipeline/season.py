"""Sezóna, na kterou produkce běží.

🔴 **Proč tenhle modul existuje.** Produkční notebook měl do 17. 9. 2026
``season = '2025/2026'`` natvrdo a threshold cell z toho filtrovala
`l1.games_features`. Kdyby se to 29. 9. nepřepsalo, spočítá se práh λ
**z odehraných zápasů minulé sezóny** — tedy přesně ta zkratka, která je
změřeně špatná: podíl propuštěných zápasů by se mezi sezónami rozjel řádově
místo toho, aby držel cílový kvantil.

**Nespadlo by to.** Vyšlo by číslo, sázelo by se podle něj a nikdo by se to
nedozvěděl. Proto se sezóna neodvozuje ze zapsané konstanty, ale z data,
na které se sází — a ještě se to kontroluje proti sezóně, kterou běh dostal.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from scripts.utils.dates import current_season_start_year, season_label


class SeasonMismatch(RuntimeError):
    """Sází se na den, který do nastavené sezóny nepatří."""


def current_season(today: date | None = None) -> str:
    """Sezóna, která právě běží (resp. naposledy začala), jako ``"YYYY/YYYY"``.

    Hranice je září (`dates.SEASON_START_MONTH`), protože NHL od 2026/27
    začíná už v září.
    """
    start = current_season_start_year(today)
    return f"{start}/{start + 1}"


def season_of(day) -> str:
    """Sezóna, do které patří konkrétní den."""
    return season_label(pd.Timestamp(day).date())


def resolve(season: str | None = None, *, game_day=None, today: date | None = None) -> str:
    """Sezóna pro běh: zadaná, nebo odvozená ze dne zápasu, nebo z dneška.

    Pořadí je záměrné. ``game_day`` má přednost před ``today``, aby šel běh
    pustit zpětně pro kontrolu staršího dne a sezóna se odvodila podle něj,
    ne podle toho, kdy se kontrola spouští.
    """
    if season:
        return season
    if game_day is not None:
        return season_of(game_day)
    return current_season(today)


def assert_day_in_season(game_day, season: str) -> None:
    """Zařve, když den zápasu nepatří do sezóny, se kterou běh počítá.

    Tohle je ta pojistka. Bez ní je „zapomenutá sezóna" tichá chyba, která
    změní práh λ a tím i to, na co se sází.
    """
    got = season_of(game_day)
    if got != season:
        raise SeasonMismatch(
            f"sází se na {pd.Timestamp(game_day).date()}, což je sezóna {got}, "
            f"ale běh je nastavený na {season}. Práh λ by se spočítal z jiné "
            f"sezóny a byl by nesmyslný — propustil by řádově jiný podíl "
            f"zápasů, než má. Oprav sezónu, nebo pusť běh na správný den."
        )
