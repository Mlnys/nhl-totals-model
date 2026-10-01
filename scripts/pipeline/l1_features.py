"""L1 — featury nad historií jedné sezóny → `l1.games_features`.

Přepsáno z `L1_transformation_history.ipynb` do modulu 17. 9. 2026, aby
`main.py` a notebook volaly **týž kód**. Notebook zůstává prototypem: má
jednu buňku na krok, každá zavolá jednu funkci a ukáže, co vrátila.

⚠️ **Počítá se vždy JEDNA sezóna.** Rolling okna se přes hranici sezóny
nepřenášejí, takže míchat sezóny do jednoho běhu by featury tiše zkazilo.
Sezóna se bere z `scripts/pipeline/season.py`, nikde se nezapisuje natvrdo.

Co se počítá
------------
``rolling_features``   klouzavé průměry 5 a 10 zápasů + odvozené na úrovni zápasu
``fatigue_features``   rest days, b2b, 3in4, nacestované km
``goalie_features``    hlavní/náhradní brankář, sv_pct za 5 startů, odvozená rizika
``combine``            spojení všech tří na úrovni zápasu

🔴 Všechna rolling okna mají ``shift(1)``, takže do featury nikdy nevstoupí
zápas, kterého se týká. Bez toho by byl model trénovaný na výsledku, který má
předpovídat.

🔴 ``min_periods=w`` znamená, že kratší historie dá **NaN, ne průměr z toho
mála**. Produkce to musí dělat stejně (`l2_production.FeatureBuilder._last_n`),
jinak model dostane řádek, jaký nikdy neviděl.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from scripts.pipeline import history
from scripts.utils import goalies as gl
from scripts.utils.config import get_conn_string, get_engine
from scripts.utils.db_upsert import upsert_dataframe_to_postgres

#: Okna klouzavých průměrů. Musí sedět na to, co počítá produkce.
WINDOWS = [5, 10]

#: Veličiny, ze kterých se klouzavé průměry počítají.
TARGET_COLS = [
    "goals", "goals_against",
    "x_goals", "x_goals_against",
    "high_danger_shots", "high_danger_shots_against",
    "fenwick", "fenwick_against",
    "corsi", "corsi_against",
]

#: Přejmenování společné všem třem blokům — sloupce domácího týmu nesou
#: hodnoty platné pro celý zápas.
_RENAME = {
    "home_game_id_betx": "game_id_betx", "home_game_id_mp": "game_id_mp",
    "home_date_betx": "date_betx", "home_date_mp": "date_mp",
    "home_season": "season",
}


def _say(msg: str, quiet: bool = False) -> None:
    """Výpis průběhu, umlčitelný přes ``quiet``.

    Notebook si mezivýsledky zobrazuje sám (vrácený DataFrame), takže by
    dvojí výpis jen překážel; `main.py` naopak chce vidět, co se děje.
    """
    if not quiet:
        print(msg)


def add_rolling(df: pd.DataFrame, *, group_col: str, date_col: str,
                target_col: str, windows=WINDOWS) -> pd.DataFrame:
    """Klouzavé průměry jedné veličiny přes zadaná okna.

    ``shift(1)`` je tu to podstatné — průměr se počítá **ze zápasů před**
    tím současným. ``min_periods=w`` pak zajistí, že kratší historie dá NaN.
    """
    df = df.sort_values([group_col, date_col])
    for w in windows:
        df[f"{target_col}_avg_{w}"] = (
            df.groupby(group_col)[target_col]
            .transform(lambda x: x.shift(1).rolling(w, min_periods=w).mean())
        )
    return df


def _join_sides(team_rows: pd.DataFrame) -> pd.DataFrame:
    """Z řádků tým–zápas udělá řádek na zápas (``home_*`` a ``away_*``)."""
    home = team_rows[team_rows["is_home"] == 1].copy().add_prefix("home_")
    away = team_rows[team_rows["is_home"] == 0].copy().add_prefix("away_")
    return home.merge(away, left_on="home_game_id_mp",
                      right_on="away_game_id_mp", how="inner")


def rolling_features(team_rows: pd.DataFrame) -> pd.DataFrame:
    """Klouzavé průměry a z nich odvozené featury na úrovni zápasu."""
    df = team_rows.copy()
    for col in TARGET_COLS:
        df = add_rolling(df, group_col="team", date_col="date_mp", target_col=col)

    g = _join_sides(df)
    g["total_goals"] = g["home_goals"] + g["away_goals"]

    # ── útok proti obraně: průměr toho, co tým dává, a toho, co soupeř dostává
    for kind in ("goals", "x_goals"):
        for w in WINDOWS:
            g[f"home_exp_{kind}_{w}"] = (
                g[f"home_{kind}_avg_{w}"] + g[f"away_{kind}_against_avg_{w}"]) / 2
            g[f"away_exp_{kind}_{w}"] = (
                g[f"away_{kind}_avg_{w}"] + g[f"home_{kind}_against_avg_{w}"]) / 2
            jmeno = ("model_expected_total_goals" if kind == "goals"
                     else "model_expected_total_x_goals")
            g[f"{jmeno}_{w}"] = g[f"home_exp_{kind}_{w}"] + g[f"away_exp_{kind}_{w}"]

    # ── tempo
    for w in WINDOWS:
        g[f"model_total_corsi_{w}"] = g[f"home_corsi_avg_{w}"] + g[f"away_corsi_avg_{w}"]
        g[f"model_total_fenwick_{w}"] = (
            g[f"home_fenwick_avg_{w}"] + g[f"away_fenwick_avg_{w}"])
        g[f"model_total_hds_{w}"] = (
            g[f"home_high_danger_shots_avg_{w}"] + g[f"away_high_danger_shots_avg_{w}"])

    # ── „mismatch"
    # ⚠️ Navzdory názvu je to ROZDÍL, ne interakce. V GLM, které obě složky má,
    # je to jejich lineární kombinace a nemůže přidat skoro nic — změřeno
    # změřeno — byl to nejslabší ze všech zkoušených scénářů. Skutečná
    # interakce je součin a ten přidal násobně víc. Sloupec zůstává, protože se nad ním nemá co
    # rozbít, ale **nepoužívat ho jako interakci**.
    for w in WINDOWS:
        g[f"model_attack_def_mismatch_home_{w}"] = (
            g[f"home_goals_avg_{w}"] - g[f"away_goals_against_avg_{w}"])
        g[f"model_attack_def_mismatch_away_{w}"] = (
            g[f"away_goals_avg_{w}"] - g[f"home_goals_against_avg_{w}"])

    keep = ["home_game_id_betx", "home_game_id_mp", "home_date_betx", "home_date_mp",
            "home_season", "home_team", "away_team",
            "total_goals", "home_goals", "away_goals"]
    for w in WINDOWS:
        keep += [f"home_goals_avg_{w}", f"home_goals_against_avg_{w}",
                 f"away_goals_avg_{w}", f"away_goals_against_avg_{w}",
                 f"model_expected_total_goals_{w}"]
    for w in WINDOWS:
        keep += [f"home_x_goals_avg_{w}", f"home_x_goals_against_avg_{w}",
                 f"away_x_goals_avg_{w}", f"away_x_goals_against_avg_{w}",
                 f"model_expected_total_x_goals_{w}"]
    for w in WINDOWS:
        keep += [f"home_corsi_avg_{w}", f"away_corsi_avg_{w}", f"model_total_corsi_{w}",
                 f"home_fenwick_avg_{w}", f"away_fenwick_avg_{w}",
                 f"model_total_fenwick_{w}",
                 f"home_high_danger_shots_avg_{w}",
                 f"home_high_danger_shots_against_avg_{w}",
                 f"away_high_danger_shots_avg_{w}",
                 f"away_high_danger_shots_against_avg_{w}",
                 f"model_total_hds_{w}"]
    keep += [f"model_attack_def_mismatch_{side}_{w}"
             for w in WINDOWS for side in ("home", "away")]

    return g[keep].rename(columns=_RENAME)


def fatigue_features(team_rows: pd.DataFrame, df_dist: pd.DataFrame) -> pd.DataFrame:
    """Odpočinek, back-to-back, tři zápasy ve čtyřech dnech a nacestované km.

    ⚠️ Spojité míry únavy (`rest_days`, `travel_km`) vyšly v kroku 4.5 jako
    **mrtvé** (p = 0,65 a 0,66); model v1 je nepoužívá. Prahové ano —
    ``b2b`` má p = 0,0074. Sloupce se počítají dál, protože se z nich ``b2b``
    odvozuje a protože je levné je mít.

    🔴 ``travel_diff_km`` je ``away − home``, ne ``home − away``. Název to
    neříká a kdo featuru vezme podle jména, dostane ji **obráceně** — ověřeno
    na celé tabulce (shoda 1,0000). `rest_diff` je přitom home − away.
    """
    df = team_rows.copy().sort_values(["team", "date_mp"])
    df["rest_days"] = df.groupby("team")["date_mp"].diff().dt.days.sub(1)
    df["b2b"] = (df["rest_days"] == 0).astype(int)
    df = df.reset_index(drop=True)

    # Tři zápasy ve čtyřech dnech: mezi i-tým a (i−2)-hým zápasem jsou ≤ 3 dny.
    df["3in4"] = 0
    for _, df_team in df.groupby("team"):
        idx = df_team.index
        dates = df_team["date_mp"]
        flag = np.zeros(len(df_team))
        for i in range(2, len(df_team)):
            if (dates.iloc[i] - dates.iloc[i - 2]).days <= 3:
                flag[i] = 1
        df.loc[idx, "3in4"] = flag

    # ── cestování: vzdálenost mezi arénou minulého a současného zápasu
    df["arena"] = np.where(df["is_home"] == 1, df["team"], df["opponent"])
    df = df.sort_values(["team", "date_mp"]).reset_index(drop=True)
    df["prev_arena"] = df.groupby("team")["arena"].shift(1)

    vzdalenost = {}
    for _, row in df_dist.iterrows():
        vzdalenost[(row["team1"], row["team2"])] = row["distance_km"]
        vzdalenost[(row["team2"], row["team1"])] = row["distance_km"]

    df["travel_pair"] = list(zip(df["prev_arena"], df["arena"]))
    df["travel_km"] = df["travel_pair"].map(vzdalenost)
    df.loc[df["prev_arena"] == df["arena"], "travel_km"] = 0

    g = _join_sides(df)
    g["rest_diff"] = g["home_rest_days"] - g["away_rest_days"]
    g["travel_diff_km"] = g["away_travel_km"] - g["home_travel_km"]

    keep = ["home_game_id_betx", "home_game_id_mp", "home_date_betx", "home_date_mp",
            "home_season", "home_team", "away_team",
            "home_rest_days", "away_rest_days", "rest_diff",
            "home_travel_km", "away_travel_km", "travel_diff_km",
            "home_b2b", "away_b2b", "home_3in4", "away_3in4"]
    return g[keep].rename(columns=_RENAME)


def goalie_features(df_g: pd.DataFrame, *, quiet: bool = False) -> pd.DataFrame:
    """Kvalita brankáře — kdo chytá a jak mu to šlo za posledních 5 startů.

    🔴 **Hlavní brankář se určuje K DATU ZÁPASU**, ne za celou sezónu.
    Do 7. 9. 2026 se počítal sezónním argmaxem, takže u říjnového zápasu
    featura `opp_backup_goalie` věděla, kdo bude mít v dubnu nejvíc startů.
    Naměřený dopad: **~11 % řádků mění hodnotu**, a nejen na začátku sezóny —
    po 41. zápase pořád 4,9 %. Výpočet je v `scripts/utils/goalies.py`, aby
    ho volala i produkce a nemohly dát jinou odpověď.

    ⚠️ ``Int64`` s ``pd.NA`` se převádí na ``float`` s ``NaN``: ``pd.NA`` se
    chová v aritmetice jinak a hlavně se s ním nedá násobit ``goalie_risk_5``.
    NaN je tu správná hodnota — u prvního zápasu týmu v sezóně hlavní brankář
    ještě neexistuje.
    """
    g = df_g[df_g["is_starter_game"] == True].copy()  # noqa: E712
    g["is_backup_starter"] = (
        gl.is_backup_starter(g).astype("Float64").astype(float))

    nedefinovanych = int(g["is_backup_starter"].isna().sum())
    _say(f"is_backup_starter: {len(g)} startů, z toho {nedefinovanych} "
         f"nedefinovaných (první zápas týmu v sezóně) → NaN, "
         f"řádek vypadne v tréninku", quiet)

    g = g.sort_values(["goalie_id", "game_date"]).reset_index(drop=True)
    for src, cil in (("shots_against", "sa_roll_5"), ("goals_against", "ga_roll_5")):
        g[cil] = (g.groupby("goalie_id")[src]
                  .transform(lambda x: x.shift(1).rolling(5, min_periods=5).sum()))
    g["sv_pct_roll_5"] = 1 - (g["ga_roll_5"] / g["sa_roll_5"])

    cols = ["game_id", "team", "home_away", "is_backup_starter",
            "sv_pct_roll_5", "sa_roll_5", "ga_roll_5"]
    dlouhy = g[cols].copy()
    home = dlouhy[dlouhy["home_away"] == "H"].drop(columns=["home_away"]).add_prefix("home_")
    away = dlouhy[dlouhy["home_away"] == "A"].drop(columns=["home_away"]).add_prefix("away_")

    out = (home.merge(away, left_on="home_game_id", right_on="away_game_id", how="inner")
           .drop(columns=["away_game_id"])
           .rename(columns={"home_game_id": "game_id"})
           .sort_values("game_id"))

    out["goalie_quality_diff_5"] = out["home_sv_pct_roll_5"] - out["away_sv_pct_roll_5"]
    for side in ("home", "away"):
        out[f"{side}_goalie_risk_5"] = 1 - out[f"{side}_sv_pct_roll_5"]
        out[f"{side}_backup_risk_5"] = (
            out[f"{side}_is_backup_starter"] * out[f"{side}_goalie_risk_5"])
    out["goalie_risk_sum_5"] = out["home_goalie_risk_5"] + out["away_goalie_risk_5"]
    out["backup_risk_sum_5"] = out["home_backup_risk_5"] + out["away_backup_risk_5"]
    out["goalie_workload_sum_5"] = out["home_sa_roll_5"] + out["away_sa_roll_5"]
    return out


def combine(rolling: pd.DataFrame, fatigue: pd.DataFrame,
            goalies: pd.DataFrame) -> pd.DataFrame:
    """Spojí tři bloky featur na úrovni zápasu do finálního tvaru."""
    out = (rolling
           .merge(fatigue, on="game_id_mp", how="inner")
           .merge(goalies, left_on="game_id_mp", right_on="game_id", how="inner"))
    out = out.drop(columns=["game_id_betx_x", "game_id_betx_y", "date_betx_y",
                            "date_mp_y", "season_y", "home_team_y", "away_team_y",
                            "game_id", "home_team", "away_team"])
    return out.rename(columns={
        "game_id_mp": "game_id", "date_betx_x": "date_sec", "date_mp_x": "date_et",
        "season_x": "season", "home_team_x": "home_team", "away_team_x": "away_team"})


def to_db(final_df: pd.DataFrame, conn_string: str | None = None) -> None:
    """Zápis do `l1.games_features`.

    ⚠️ ``*_is_backup_starter`` je v databázi ``integer`` a float NaN se do něj
    vložit nedá — zapíše se tedy NULL. ``dtype=object`` je nutné, ne kosmetika:
    ``.map(lambda v: None if …)`` nechá sloupec ``float64`` a pandas si
    ``None`` převede zpátky na NaN, takže by insert spadl na „integer out of
    range" úplně stejně jako bez převodu.
    """
    out = final_df.copy()
    for col in ("home_is_backup_starter", "away_is_backup_starter"):
        out[col] = pd.Series(
            [None if pd.isna(v) else int(v) for v in out[col]],
            index=out.index, dtype=object)
    upsert_dataframe_to_postgres(
        df=out, table_name="games_features", primary_key=["game_id"],
        schema="l1", conn_string=conn_string or get_conn_string())


def build(season: str, *, engine=None, quiet: bool = False) -> pd.DataFrame:
    """Celá L1 pro jednu sezónu. `main.py` volá tohle, notebook po krocích."""
    engine = engine or get_engine()
    _say(f"L1 počítá sezónu {season}", quiet)

    l0 = history.load_l0(season, engine)
    _say(f"l0: {len(l0['base'])} zápasů, {len(l0['goalies'])} řádků brankářů", quiet)
    if l0["base"].empty:
        # Sezóna, ve které se ještě nic nedohrálo (nebo `vysledky` ještě
        # neproběhly). Není co počítat — a prázdné rámce v pandas ztrácejí
        # typy sloupců, takže by výpočet spadl na nesmyslné chybě
        # („Columns must be same length as key"). Naměřeno 29. 9. 2026.
        _say(f"sezóna {season} nemá v l0.game_list žádný dohraný zápas "
             f"— v L1 není co počítat", quiet)
        return pd.DataFrame()

    team_rows = history.team_game_rows(l0["base"], l0["stats"], quiet=quiet)
    _say(f"řádků tým–zápas: {len(team_rows)}", quiet)
    if team_rows.empty:
        # Žádný zápas nemají oba zdroje (typicky první den sezóny, kdy
        # BetExplorer výsledky má a MoneyPuck ještě ne). Stejný případ jako
        # prázdná sezóna výš.
        _say("žádný zápas nemají zatím oba zdroje — v L1 není co počítat", quiet)
        return pd.DataFrame()

    final_df = combine(rolling_features(team_rows),
                       fatigue_features(team_rows, l0["dist"]),
                       goalie_features(l0["goalies"], quiet=quiet))
    _say(f"hotovo: {len(final_df)} zápasů × {len(final_df.columns)} sloupců", quiet)
    return final_df


def run(season: str, *, engine=None, write_db: bool = True,
        quiet: bool = False) -> pd.DataFrame:
    """Spočítá featury jedné sezóny a (volitelně) je zapíše do `l1.games_features`.

    Tohle je vstupní bod, který volá `main.py` i prototypový notebook —
    `build()` je čistý výpočet, `run()` k němu přidá zápis.

    ⚠️ **Jedna sezóna na běh.** Rolling okna se přes hranici sezóny
    nepřenášejí, takže dávkový přepočet historie je smyčka přes sezóny.

    :param write_db: False = jen spočítat a vrátit, nic nezapisovat
    """
    final_df = build(season, engine=engine, quiet=quiet)
    if write_db and not final_df.empty:
        to_db(final_df)
    return final_df
