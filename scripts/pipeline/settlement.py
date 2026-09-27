"""Vyhodnocení doporučených sázek — doplní výsledek a zisk.

Doporučené sázky zapisuje `l2_production.DayRun.to_db()` **bez výsledku**,
protože ten v době rozhodování neexistuje. Tenhle modul je při některém
z dalších běhů dopočítá: najde řádky bez `settled_at`, jejichž zápas už je
v `l1.games_features`, a doplní počet gólů, výhru a zisk.

🔴 **Vyhodnocuje se v ZÁKLADNÍ HRACÍ DOBĚ.** Bere se `l1.games_features
.total_goals`, což je 60minutový total (`bx.score_60min()` odečítá gól vítězi
u `AET` i `AfP`). Je to táž hodnota, na které stojí backtest. Kdyby se sem
dostal total včetně prodloužení, ROI spadne na zlomek — gól v prodloužení
otočí výsledek sázky u nezanedbatelné části vybraných zápasů.

⚠️ **Sázka se bere z řádku, ne z `bt.STAKE_CZK`.** Kdyby se konstanta někdy
změnila, staré řádky musí zůstat vyhodnocené původní částkou — jinak přestane
sedět historické ROI a monitoring by měřil něco jiného než realitu.

Spuštění
--------
``python -m scripts.pipeline.settlement``            — vyhodnotí, co jde
``python -m scripts.pipeline.settlement --prehled``  — jen ukáže stav
"""

from __future__ import annotations

import argparse
import sys

import pandas as pd

from scripts.utils.config import get_conn_string, get_engine
from scripts.utils.db_upsert import upsert_dataframe_to_postgres

KLIC = ["game_date", "home_team", "away_team", "goal_line", "bet_side", "source"]


def nevyhodnocene(engine=None) -> pd.DataFrame:
    """Doporučené sázky, které ještě nemají výsledek."""
    engine = engine or get_engine()
    return pd.read_sql(
        "select * from l2.valuation_bets where settled_at is null "
        "order by game_date", engine)


def vysledky(engine, season: str | None = None) -> pd.DataFrame:
    """Dohrané zápasy s 60minutovým totalem z `l1.games_features`."""
    sql = ("select game_id as nhl_game_id, date_et, home_team, away_team, "
           "total_goals from l1.games_features")
    params = {}
    if season:
        sql += " where season = %(s)s"
        params["s"] = season
    df = pd.read_sql(sql, engine, params=params or None)
    if not df.empty:
        df["date_et"] = pd.to_datetime(df["date_et"]).dt.date
    return df


def vyhodnot(engine=None, *, conn_string: str | None = None,
             quiet: bool = False) -> pd.DataFrame:
    """Doplní výsledek a zisk ke všem sázkám, jejichž zápas je už v L1.

    :returns: řádky, které se právě vyhodnotily (prázdný rámec = nebylo co)
    """
    engine = engine or get_engine()
    otevrene = nevyhodnocene(engine)
    if otevrene.empty:
        if not quiet:
            print("žádná nevyhodnocená sázka")
        return pd.DataFrame()

    hotove = vysledky(engine)
    if hotove.empty:
        if not quiet:
            print(f"{len(otevrene)} nevyhodnocených sázek, ale L1 je prázdná")
        return pd.DataFrame()

    otevrene["game_date"] = pd.to_datetime(otevrene["game_date"]).dt.date
    # ⚠️ Výsledkové sloupce se před spojením ZAHODÍ. V evidenci jsou u
    # nevyhodnocené sázky prázdné, ale `merge` by je nechal jako `nhl_game_id`
    # a ten z L1 přejmenoval na `nhl_game_id_l1` — zapsala by se tedy pořád
    # NULL. Tiše: řádek by vypadal vyhodnoceně a NHL ID by v něm chybělo.
    otevrene = otevrene.drop(columns=[c for c in ("nhl_game_id", "total_goals_60")
                                      if c in otevrene.columns])
    m = otevrene.merge(hotove, left_on=["game_date", "home_team", "away_team"],
                       right_on=["date_et", "home_team", "away_team"],
                       how="inner", suffixes=("", "_l1"),
                       validate="one_to_one")
    if m.empty:
        if not quiet:
            print(f"{len(otevrene)} nevyhodnocených sázek — žádný z jejich zápasů "
                  f"ještě není v l1.games_features (L1 běží po hracím dni)")
        return pd.DataFrame()

    # UNDER vyhrává, když je total POD linií; linie jsou půlené, takže remíza
    # nastat nemůže a nemusí se řešit push.
    pod = m["total_goals"] < m["goal_line"]
    m["win"] = pod.where(m["bet_side"] == "under", ~pod)
    m["total_goals_60"] = m["total_goals"].astype(int)
    m["profit_czk"] = (m["stake_czk"] * (m["odds"] - 1)).where(
        m["win"], -m["stake_czk"])
    m["settled_at"] = pd.Timestamp.now().floor("s").isoformat(sep=" ")

    zapis = m[KLIC + ["nhl_game_id", "total_goals_60", "win", "profit_czk",
                      "settled_at"]]
    upsert_dataframe_to_postgres(
        df=zapis, table_name="valuation_bets", primary_key=KLIC,
        schema="l2", conn_string=conn_string or get_conn_string())

    if not quiet:
        vyhry = int(m["win"].sum())
        # ⚠️ Číslo se formátuje ZVLÁŠŤ. `.replace(",", " ")` přes celý f-string
        # sežere i čárky ve větě — tahle chyba už jednou byla ve `staking.py`.
        zisk = f"{float(m['profit_czk'].sum()):+,.0f}".replace(",", " ")
        print(f"vyhodnoceno {len(m)} sázek: {vyhry} výher, "
              f"{len(m) - vyhry} proher, zisk {zisk} Kč")
        zbyva = len(otevrene) - len(m)
        if zbyva:
            print(f"   {zbyva} sázek čeká na L1 (zápas ještě není dopočítaný)")
    return m


def prehled(engine=None) -> pd.DataFrame:
    """Co je v evidenci — vyhodnocené i čekající."""
    engine = engine or get_engine()
    return pd.read_sql("select * from l2.valuation_bets order by game_date", engine)


def main(argv: list[str] | None = None) -> int:
    """CLI — vyhodnotí, co jde, nebo jen ukáže stav evidence.

    :returns: 0 (vyhodnocení, které nemá co dělat, není chyba — zápas
        prostě ještě není v L1)
    """
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prehled", action="store_true",
                    help="nic nemění, jen vypíše stav evidence")
    args = ap.parse_args(argv)

    engine = get_engine()
    if args.prehled:
        df = prehled(engine)
        if df.empty:
            print("l2.valuation_bets je prázdná — zatím nebyla doporučena sázka")
            return 0
        hotovo = df["settled_at"].notna()
        print(f"evidence: {len(df)} sázek, {int(hotovo.sum())} vyhodnocených")
        if hotovo.any():
            h = df[hotovo]
            vsazeno = h["stake_czk"].sum()
            zisk = h["profit_czk"].sum()
            v_txt = f"{vsazeno:,.0f}".replace(",", " ")
            z_txt = f"{zisk:+,.0f}".replace(",", " ")
            print(f"   vsazeno {v_txt} Kč, zisk {z_txt} Kč, "
                  f"ROI {100 * zisk / vsazeno:+.2f} %, "
                  f"úspěšnost {100 * h['win'].mean():.1f} %")
        print(df.to_string(index=False))
        return 0

    vyhodnot(engine)
    return 0


if __name__ == "__main__":
    sys.exit(main())
