"""Převod zápasů z formátu wide (řádek = zápas) na long (řádek = tým a zápas).

Featury se počítají na úrovni **tým–zápas** — rolling průměry útoku a obrany
potřebují posloupnost zápasů jednoho týmu, ne posloupnost zápasů. Model je
proto taky na téhle úrovni a `λ_total = λ_home + λ_away`.

Blok býval doslova zkopírovaný v notebooku `L1_transformation_history`
i v tehdejším produkčním notebooku — v obou 1 246 znaků, bajt v bajt stejné.
To je přesně ta duplicita, kde se trénink a produkce můžou rozejít, aniž by to
cokoli ohlásilo.
"""

from __future__ import annotations

import pandas as pd

#: Konvence sufixů z mergu BetExplorer × MoneyPuck: `_x` = BetExplorer,
#: `_y` = MoneyPuck. Drží se jí L1 i produkce.
_HOME_SOURCE = [
    "game_id_x", "game_id_y", "date_x", "date_y", "season_x",
    "home_team_x", "away_team_x",
    "home_team_GF", "away_team_GF",
    "home_x_goals", "away_x_goals",
    "home_high_danger_shots", "away_high_danger_shots",
    "home_fenwick", "away_fenwick",
    "home_shot_attempts", "away_shot_attempts",
]

_AWAY_SOURCE = [
    "game_id_x", "game_id_y", "date_x", "date_y", "season_x",
    "away_team_x", "home_team_x",
    "away_team_GF", "home_team_GF",
    "away_x_goals", "home_x_goals",
    "away_high_danger_shots", "home_high_danger_shots",
    "away_fenwick", "home_fenwick",
    "away_shot_attempts", "home_shot_attempts",
]

_LONG_COLUMNS = [
    "game_id_betx", "game_id_mp", "date_betx", "date_mp", "season",
    "team", "opponent",
    "goals", "goals_against",
    "x_goals", "x_goals_against",
    "high_danger_shots", "high_danger_shots_against",
    "fenwick", "fenwick_against",
    "corsi", "corsi_against",
]


def wide_to_long(df_merge_all: pd.DataFrame) -> pd.DataFrame:
    """Ze zápasů udělá řádky tým–zápas, dva na zápas.

    Očekává výsledek mergu `l0.game_list` × `l0.game_advanced_stats` se sufixy
    `_x` / `_y` a s dopočítaným `home_fenwick` / `away_fenwick`.

    Vrací sloupce `_LONG_COLUMNS` plus `is_home`, seřazené podle
    `["team", "date_mp"]` — pořadí, na které spoléhají rolling okna.
    """
    missing = [c for c in set(_HOME_SOURCE) | set(_AWAY_SOURCE) if c not in df_merge_all.columns]
    if missing:
        raise KeyError(f"ve vstupu chybí sloupce: {sorted(missing)}")

    home_df = df_merge_all[_HOME_SOURCE].copy()
    home_df.columns = _LONG_COLUMNS

    away_df = df_merge_all[_AWAY_SOURCE].copy()
    away_df.columns = _LONG_COLUMNS

    home_df["is_home"] = 1
    away_df["is_home"] = 0

    team_game_df = pd.concat([home_df, away_df], ignore_index=True)
    return team_game_df.sort_values(["team", "date_mp"])
