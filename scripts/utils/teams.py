"""Názvy týmů NHL.

MoneyPuck i NHL API vracejí třípísmenné zkratky, BetExplorer plné názvy.
Konvence projektu je **plný název** (`"Utah Mammoth"`), takže se zkratky
překládají hned při sběru v L0.

Číselník byl doslova zkopírovaný ve dvou noteboocích (`L0_moneypuck_data`
a `L0_goalies_nhl_api`). Byly shodné, ale kdyby se liga rozšířila nebo tým
přejmenoval, opravil by se jen jeden z nich a zdroje by se přestaly párovat.
"""

from __future__ import annotations

import pandas as pd

#: Zkratka → plný název. Pozor na historické názvy: `ARI` (Arizona Coyotes)
#: se od sezóny 2024/25 v datech nevyskytuje, ale ve starších sezónách ano,
#: a `UTA` je od 2025/26 „Utah Mammoth" (dřív „Utah Hockey Club").
TEAM_MAP: dict[str, str] = {
    "ANA": "Anaheim Ducks",
    "ARI": "Arizona Coyotes",
    "BOS": "Boston Bruins",
    "BUF": "Buffalo Sabres",
    "CAR": "Carolina Hurricanes",
    "CBJ": "Columbus Blue Jackets",
    "CGY": "Calgary Flames",
    "CHI": "Chicago Blackhawks",
    "COL": "Colorado Avalanche",
    "DAL": "Dallas Stars",
    "DET": "Detroit Red Wings",
    "EDM": "Edmonton Oilers",
    "FLA": "Florida Panthers",
    "LAK": "Los Angeles Kings",
    "MIN": "Minnesota Wild",
    "MTL": "Montreal Canadiens",
    "NJD": "New Jersey Devils",
    "NSH": "Nashville Predators",
    "NYI": "New York Islanders",
    "NYR": "New York Rangers",
    "OTT": "Ottawa Senators",
    "PHI": "Philadelphia Flyers",
    "PIT": "Pittsburgh Penguins",
    "SEA": "Seattle Kraken",
    "SJS": "San Jose Sharks",
    "STL": "St. Louis Blues",
    "TBL": "Tampa Bay Lightning",
    "TOR": "Toronto Maple Leafs",
    "UTA": "Utah Mammoth",
    "VAN": "Vancouver Canucks",
    "VGK": "Vegas Golden Knights",
    "WPG": "Winnipeg Jets",
    "WSH": "Washington Capitals",
}

#: Zkratky v pořadí, ve kterém se obchází rozpis v NHL API.
TEAM_ABBRS: tuple[str, ...] = tuple(TEAM_MAP)


def normalize_team_names(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Přeloží zkratky na plné názvy ve vyjmenovaných sloupcích.

    Vrací **kopii** — vstupní DataFrame zůstane nedotčený.
    Hodnota, která už je plným názvem, projde beze změny (`Series.replace`
    nechává neznámé klíče být).
    """
    out = df.copy()
    for col in columns:
        out[col] = out[col].replace(TEAM_MAP)
    return out


def unknown_abbreviations(values) -> set[str]:
    """Zkratky, které v číselníku nejsou — kontrola po scrapu nové sezóny."""
    return {
        v for v in pd.Series(values).dropna().unique()
        if isinstance(v, str) and len(v) == 3 and v.isupper() and v not in TEAM_MAP
    }
