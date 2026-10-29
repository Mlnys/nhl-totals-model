"""Vyhodnocení modelu: jeden fixní split i walk-forward, parametrizované sezónami.

Vzniklo 7. 9. 2026 jako krok 3 plánu „model do ziskové podoby". Nahradilo ruční
úpravy tehdejšího tréninkového notebooku, ve kterém byl split natvrdo
(trénink 2021/22–2023/24, validace jen 2025/26 — řádek s 2024/2025 zakomentovaný),
takže se z něj referenční číslo přes obě sezóny bez zásahu do kódu nedalo dostat.

Dělá **přesně totéž** co tehdejší notebook — tytéž utils, tentýž join přes NHL
ID, tytéž filtry z `bt.select_value_bets()`. Ověřeno proti tehdy publikované
referenci na desetinu přesně.

Dvě věci, které notebook neuměl a kritérium go/no-go je potřebuje:

* **`walk_forward()`** — model se pro každou vyhodnocovanou sezónu trénuje jen
  na sezónách před ní. Notebook měl jeden fixní split, takže na 2025/26 pouštěl
  model starý dvě sezóny.
* **`tune()` + vnořené ladění** — filtry se vybírají na poslední sezóně
  tréninkového okna, ne na té, na které se pak měří. Původní prahy vznikly
  pohledem na ROI jedné sezóny, tedy na cíl.

⚠️ Ladění je mnohonásobné porovnání. `walk_forward(tuned=True)` proto vrací
i **počet zkoušených kombinací** a ten patří k výslednému číslu stejně jako CI.

🔴 **Změřeno, a je to hlavní poučení tohohle modulu: ladění filtrů podle ROI
jedné sezóny ROI na další sezóně ZHORŠILO.** Není to smůla, je to aritmetika —
ROI má na jedné sezóně tak velkou směrodatnou chybu, že maximum přes stovku
kombinací je systematicky nadhodnocené. Mřížka byla jemnější než měřítko.
Proto se od té doby vybírá podle log-lossu proti trhu, ne podle ROI.
"""

from __future__ import annotations

import itertools

import numpy as np
import pandas as pd
import statsmodels.api as sm

from scripts.utils import betexplorer as bx
from scripts.utils import betting as bt
from scripts.utils.config import get_engine

SEASONS = ["2021/2022", "2022/2023", "2023/2024", "2024/2025", "2025/2026"]

#: Featury modelu. Musí souhlasit s `model/poisson_model_baseline/feature_columns.json`.
FEATURES = [
    "team_goals_avg_5", "team_x_goals_avg_5",
    "opp_goals_against_avg_5", "opp_x_goals_against_avg_5",
    "opp_goalie_sv_pct", "opp_backup_goalie",
    "team_rest_days", "team_b2b", "team_travel_km",
    "is_home",
]

#: Featury na úrovni týmu, které `l1.games_features` drží pod prefixem
#: ``home_``/``away_``. Z každé vzniknou dvě použitelné: ``team_<x>`` (můj tým)
#: a ``opp_<x>`` (soupeř). Díky tomu jde do modelu poslat libovolnou sadu, což
#: je celý smysl scénářů pro hledání featur (privátní vrstva).
_TEAM_BASES = [
    "goals_avg_5", "goals_avg_10", "goals_against_avg_5", "goals_against_avg_10",
    "x_goals_avg_5", "x_goals_avg_10", "x_goals_against_avg_5", "x_goals_against_avg_10",
    "corsi_avg_5", "corsi_avg_10", "fenwick_avg_5", "fenwick_avg_10",
    "high_danger_shots_avg_5", "high_danger_shots_avg_10",
    "high_danger_shots_against_avg_5", "high_danger_shots_against_avg_10",
    "sv_pct_roll_5", "sa_roll_5", "ga_roll_5",
    "goalie_risk_5", "backup_risk_5", "is_backup_starter",
    "rest_days", "b2b", "3in4", "travel_km",
]

#: Historická jména dvou featur, která se od sloupce v L1 liší. Nechávají se,
#: aby `model/poisson_model_baseline/feature_columns.json` a produkce dál seděly.
_ALIASES = {
    "opp_goalie_sv_pct": ("theirs", "sv_pct_roll_5"),
    "opp_backup_goalie": ("theirs", "is_backup_starter"),
}

_TEAM_COLS: dict[str, tuple[str, str]] = dict(_ALIASES)
for _b in _TEAM_BASES:
    _TEAM_COLS.setdefault(f"team_{_b}", ("mine", _b))
    _TEAM_COLS.setdefault(f"opp_{_b}", ("theirs", _b))

#: Featury na úrovni **zápasu** (26 odvozených sloupců v `l1.games_features`).
#: Nemají prefix `home_`/`away_`, takže se na řádek tým–zápas musí přepočítat
#: — a u rozdílových to znamená otočit znaménko pro hosty.
#:
#: ⚠️ Znaménka jsou **ověřená proti datům 10. 9. 2026**, ne odhadnutá z názvu,
#: a jedno z nich název popírá:
#:
#: ===================== ===================================== ======
#: sloupec               skutečný obsah                        shoda
#: ===================== ===================================== ======
#: ``rest_diff``         ``home_rest_days − away_rest_days``   1,0000
#: ``goalie_quality_..`` ``home_sv_pct − away_sv_pct``         1,0000
#: ``travel_diff_km``    ``away_travel_km − home_travel_km``   1,0000
#: ===================== ===================================== ======
#:
#: 🔴 ``model_attack_def_mismatch_{side}_5`` je ``{side}_goals_avg_5 −
#: {opp}_goals_against_avg_5`` (shoda 1,0000), tedy **rozdíl, ne interakce**.
#: V GLM, které obě složky už má, je to jejich lineární kombinace a nemůže
#: přidat skoro nic — a přesně to se naměřilo, byl to nejslabší ze všech
#: zkoušených scénářů. Skutečná interakce se dělá součinovým členem ``A*B``
#: (viz `_resolve()`) a ta přidala násobně víc.
#:
#: ⚠️ Poučení: **název sloupce není specifikace.** Scénář postavený na
#: předpokladu, co ten sloupec obsahuje, by uzavřel „interakce nefungují" —
#: a fungují, jen ne ta, která v L1 leží.
_GAME_COLS: dict[str, tuple[str, str]] = {
    # symetrické — táž hodnota pro oba týmy zápasu
    **{f"game_{c}": ("sym", f"model_{c}") for c in [
        "expected_total_goals_5", "expected_total_goals_10",
        "expected_total_x_goals_5", "expected_total_x_goals_10",
        "total_corsi_5", "total_corsi_10", "total_fenwick_5", "total_fenwick_10",
        "total_hds_5", "total_hds_10",
    ]},
    **{f"game_{c}": ("sym", c) for c in [
        "goalie_risk_sum_5", "backup_risk_sum_5", "goalie_workload_sum_5",
    ]},
    # rozdílové — přepočítané z pohledu MÉHO týmu (můj − soupeřův)
    "team_rest_diff": ("home_minus_away", "rest_diff"),
    "team_goalie_quality_diff_5": ("home_minus_away", "goalie_quality_diff_5"),
    "team_travel_diff_km": ("away_minus_home", "travel_diff_km"),
    # stranové
    **{f"{pre}_attack_def_mismatch_{w}": (f"sided_{who}",
                                          f"model_attack_def_mismatch_{{side}}_{w}")
       for w in ("5", "10")
       for pre, who in (("team", "mine"), ("opp", "theirs"))},
}

#: Kurzy, které se do vyhodnocení NESMÍ dostat: `(sezóna, sázkovka)`.
#:
#: **Betano.cz v 2023/24 kotovalo O/U včetně prodloužení**, ne v základní hrací
#: době. Otisk je jednoznačný: na lichých liniích (3.5, 5.5, 7.5) sedí na ostatní
#: tři sázkovky na setiny, na sudých (4.5, 6.5, 8.5) je o 7–12 % jinde — a přesně
#: to je rozdíl mezi oběma trhy, protože zápas jdoucí do prodloužení je po
#: 60 minutách nerozhodný. `bt.best_odds()` bere maximum na každé straně zvlášť,
#: takže se míchal over z jednoho trhu a under z druhého: velká část dvojic
#: (zápas, linie) měla nejlepší kurz s **overroundem pod 1**, tedy bezrizikovou
#: arbitráž, jaká neexistuje. Odstup od čistých sezón byl řádový, ne těsný.
#:
#: 🔴 **Bez vyřazení by backtest vykázal edge, který neexistuje**, a kritérium
#: go/no-go by se prohlásilo za splněné na artefaktu. Overround nejlepšího
#: kurzu je přitom kontrola zadarmo — kdyby se sledoval od začátku, chytil by
#: to hned.
#:
#: 🔴 Trvalé řešení (smazat z DB? pojistka na overround < 1?) čeká na rozhodnutí.
#: Do té doby se to filtruje tady a `load()` na to při každém běhu upozorní.
CONTAMINATED = [("2023/2024", "Betano.cz")]

#: Pevné prahy z `betting.py` — výchozí varianta vyhodnocení.
FIXED_FILTERS = dict(
    lines=bt.SELECTED_LINES,
    min_edge=bt.MIN_EDGE,
    under_range=bt.UNDER_MODEL_VS_LINE,
    over_range=bt.OVER_MODEL_VS_LINE,
)

#: Prostor, ve kterém `tune()` hledá. Schválně malý — každá další kombinace
#: zvyšuje šanci, že vyhraje šum. Velikost mřížky se vrací s výsledkem.
GRID = {
    "lines": [(5.5, 6.5), (5.5,), (6.5,), (4.5, 5.5, 6.5)],
    "min_edge": [0.02, 0.03, 0.05],
    "under_range": [(-1.0, 0.0), (-2.0, 0.0), (-99.0, 99.0)],
    "over_range": [(0.0, 0.3), (0.0, 1.0), (-99.0, 99.0)],
}
#: Kolik sázek musí kombinace na ladicí sezóně vyrobit, aby se brala vážně.
MIN_TUNE_BETS = 80


def load(engine=None, drop_contaminated: bool = True, verbose: bool = True):
    """`l1.games_features`, kurzy po sázkovkách a mapování na NHL ID."""
    engine = engine or get_engine()
    df = pd.read_sql_table("games_features", con=engine, schema="l1")
    books = pd.read_sql(
        'select betexplorer_match_id, goal_line, bookmaker, "over", "under", season '
        "from l0.bet_course_bookmaker",
        engine,
    )
    if drop_contaminated:
        for season, book in CONTAMINATED:
            mask = (books["season"] == season) & (books["bookmaker"] == book)
            if verbose and mask.any():
                print(f"⚠️  vyřazeno {mask.sum()} řádků: {book} v {season} kotovalo "
                      f"trh včetně prodloužení (viz CONTAMINATED)")
            books = books[~mask]

    # Pojistka: co když je kontaminovaná i sezóna, o které se zatím neví?
    # Kontrola stojí pár sekund a chytá přesně to, co 7. 9. 2026 málem
    # prošlo jako splněné kritérium go/no-go.
    if verbose:
        warn_if_mixed(books)

    # Mapování jde přes všechny sezóny včetně běžící, a v té MoneyPuck vydává
    # se zpožděním. Přísné párování by pak shodilo každé vyhodnocení (i
    # `check_all.py`) kvůli zápasu, který se do žádného backtestu nedostane —
    # L1 ho bez MoneyPucku stejně nemá.
    return df, books, bx.nhl_id_mapping(engine, allow_unmatched=True)


def warn_if_mixed(books: pd.DataFrame) -> pd.DataFrame:
    """Zkontroluje kurzy na smíchané trhy a při poplachu vypíše i viníka.

    Vrací rámec z `bt.mixed_market_check()`, ať se dá zkontrolovat i ručně.
    Záměrně jen **varuje** a nic nezahazuje: co se s nálezem udělá, je
    rozhodnutí (do `CONTAMINATED`), ne něco, co si smí kód rozhodnout sám.
    """
    report = bt.mixed_market_check(books)
    if report.empty or not report["poplach"].any():
        return report

    print("\n🔴 POPLACH: nejlepší kurz má v těchhle sezónách overround pod 1 "
          "častěji, než je možné v jednom trhu:")
    print(report[report["poplach"]].to_string(index=False))

    bias = bt.bookmaker_line_bias(books)
    podezrele = bias[bias["rozdil"] < -5]
    if not podezrele.empty:
        print("\nsázkovky, které vybočují právě na liniích citlivých na prodloužení "
              "(4.5/6.5/8.5) — pravděpodobný viník:")
        print(podezrele.to_string(index=False))
    print("\n→ prověřit a doplnit do CONTAMINATED v scripts/utils/evaluation.py; "
          "do té doby jsou výsledky vyhodnocení nedůvěryhodné.\n")
    return report


def _resolve(name: str, d: pd.DataFrame, sides: dict[str, str], is_home: int):
    """Hodnota featury `name` na řádku tým–zápas.

    Zvládá tři tvary: featuru na úrovni týmu (`_TEAM_COLS`), na úrovni zápasu
    (`_GAME_COLS`) a **součin dvou featur** zapsaný jako ``A*B``. Součin je
    jediný způsob, jak do GLM dostat skutečnou interakci — sloupec
    `model_attack_def_mismatch_*` v L1 je rozdíl, tedy lineární kombinace,
    a v modelu, který obě složky má, nepřidá nic (viz `_GAME_COLS`).
    """
    if "*" in name:
        a, b = name.split("*", 1)
        return _resolve(a.strip(), d, sides, is_home) * _resolve(b.strip(), d, sides, is_home)
    if name in _TEAM_COLS:
        side, col = _TEAM_COLS[name]
        return d[f"{sides[side]}_{col}"]

    kind, col = _GAME_COLS[name]
    if kind == "sym":
        return d[col]
    if kind.startswith("sided_"):
        who = kind.split("_", 1)[1]
        return d[col.format(side=sides[who])]
    # rozdílový sloupec: otočit, když ho čtu z pohledu hostů, a znovu,
    # když je uložený jako away − home
    sign = 1.0 if is_home else -1.0
    if kind == "away_minus_home":
        sign = -sign
    return sign * d[col]


def _known(name: str) -> bool:
    """Umíme tuhle featuru spočítat? Součin `A*B` je známý, když jsou obě složky.

    Součin se zapisuje jako ``A*B`` a je to jediný způsob, jak do GLM dostat
    skutečnou interakci — sloupec `model_attack_def_mismatch_*` v L1 je
    navzdory názvu **rozdíl** a v modelu, který obě složky má, nepřidá nic.
    """
    if "*" in name:
        return all(_known(p.strip()) for p in name.split("*"))
    return name == "is_home" or name in _TEAM_COLS or name in _GAME_COLS


def to_team_rows(df: pd.DataFrame, features: list[str] | None = None,
                 *, require: list[str] | None = None) -> pd.DataFrame:
    """Wide → long, řádek na tým a zápas. Odpovídá buňce `1839ba66` v tréninku.

    ``features`` umožňuje pustit jinou sadu featur než `FEATURES` — to je celý
    smysl scénářů pro hledání featur. Jména musí být z `_TEAM_COLS` (featury
    závislé na straně) nebo `is_home`.

    ``require`` přidává featury, které musí být **nenulové pro zachování řádku**,
    ale do modelu nejdou. Tím se dá dvěma různým sadám featur vnutit **táž
    množina řádků** — bez toho se scénáře nedají porovnat, protože `dropna()`
    níž zahazuje různě velké kusy začátku sezóny (viz „⚠️ První výsledek S1"
    vyhození mrtvých featur zvedlo počet řádků o pětinu a měřítko pak měřilo
    dvě věci naráz — lepší model a víc zápasů).
    """
    features = list(features or FEATURES)
    needed = list(dict.fromkeys(features + list(require or [])))
    unknown = [f for f in needed if not _known(f)]
    if unknown:
        raise KeyError(f"neznámé featury: {unknown}. Dostupné: "
                       f"{sorted(_TEAM_COLS) + sorted(_GAME_COLS)} + is_home")
    out = []
    for is_home, sides in [(1, {"mine": "home", "theirs": "away"}),
                           (0, {"mine": "away", "theirs": "home"})]:
        d = df.copy()
        d["team"] = d[f"{sides['mine']}_team"]
        d["opponent"] = d[f"{sides['theirs']}_team"]
        d["goals"] = d[f"{sides['mine']}_goals"]
        d["is_home"] = is_home
        for name in needed:
            if name == "is_home":
                continue
            d[name] = _resolve(name, d, sides, is_home)
        out.append(d)

    keep = (["game_id", "date_sec", "date_et", "season", "team", "opponent",
             "is_home", "goals"] + [c for c in needed if c != "is_home"])
    # `dropna()` schválně: řádek s NaN featurou model nikdy neviděl. Týká se
    # prvních pěti zápasů týmu i brankáře a prvního zápasu týmu v sezóně,
    # kde se hlavní brankář ještě nedá určit (`scripts/utils/goalies.py`).
    return pd.concat(out, ignore_index=True)[keep].dropna()


def candidates(train_seasons, val_seasons, df, books, nhl_ids,
               features: list[str] | None = None,
               require: list[str] | None = None) -> pd.DataFrame:
    """Kandidátní řádky (zápas × linie) pro validaci, **před** filtry.

    Model se trénuje výhradně na `train_seasons`. Vrácený rámec už má edge,
    stranu sázky i `model_vs_line`, takže se na něj dají pouštět různé filtry
    bez opakovaného trénování — to je to, co dělá ladění filtrů levným.

    ``require`` viz `to_team_rows()` — vnutí pevnou množinu řádků.
    """
    val_seasons = [val_seasons] if isinstance(val_seasons, str) else list(val_seasons)
    features = list(features or FEATURES)

    best = bt.best_odds(books[books["season"].isin(val_seasons)])
    bet_course = best.merge(nhl_ids[["betexplorer_match_id", "nhl_game_id"]],
                            on="betexplorer_match_id", how="inner")

    team_df = to_team_rows(df, features, require=require)
    train = team_df[team_df["season"].isin(train_seasons)]
    val = team_df[team_df["season"].isin(val_seasons)].copy()

    res = sm.GLM(train["goals"], sm.add_constant(train[features]),
                 family=sm.families.Poisson()).fit()
    val["lambda_team"] = res.predict(
        sm.add_constant(val[features], has_constant="add"))

    home = (val[val["is_home"] == 1][["game_id", "lambda_team"]]
            .rename(columns={"lambda_team": "lambda_home"}))
    away = (val[val["is_home"] == 0][["game_id", "lambda_team"]]
            .rename(columns={"lambda_team": "lambda_away"}))
    pred = home.merge(away, on="game_id", how="inner")
    pred["lambda_total"] = pred["lambda_home"] + pred["lambda_away"]

    lines = bt.goal_lines_frame(pred["lambda_total"],
                               index=pred["game_id"].rename("game_id"))
    ev = lines.merge(
        df[["game_id", "date_et", "season", "home_team", "away_team", "total_goals"]],
        on="game_id", how="left",
    )
    ev = ev.merge(
        bet_course[["nhl_game_id", "goal_line", "over", "under",
                    "over_book", "under_book", "n_books"]],
        left_on=["game_id", "goal_line"], right_on=["nhl_game_id", "goal_line"],
        how="inner",
    )
    edges = bt.add_edges(
        ev.rename(columns={"over": "real_book_over", "under": "real_book_under"}),
        model_over="odds_over", model_under="odds_under",
        book_over="real_book_over", book_under="real_book_under",
    )
    merged = edges.merge(pred[["game_id", "lambda_total"]], on="game_id", how="left")
    merged["model_vs_line"] = merged["lambda_total"] - merged["goal_line"]
    return merged


def bets_from(cand: pd.DataFrame, params: dict | None = None) -> pd.DataFrame:
    """Aplikuje filtry a vyhodnotí sázky proti skutečnému 60minutovému výsledku."""
    bets = bt.settle(bt.select_value_bets(cand, game_key=["game_id"],
                                          **(params or FIXED_FILTERS)))
    bets["bookmaker"] = np.where(bets["bet_side"] == "over",
                                 bets["over_book"], bets["under_book"])
    return bets


def run(train_seasons, val_seasons, df=None, books=None, nhl_ids=None,
        params: dict | None = None) -> pd.DataFrame:
    """Jeden fixní split — regresní kontrola proti referenčním číslům."""
    if df is None:
        df, books, nhl_ids = load()
    return bets_from(candidates(train_seasons, val_seasons, df, books, nhl_ids), params)


def tune(cand: pd.DataFrame, grid=None, min_bets: int = MIN_TUNE_BETS):
    """Filtry s nejvyšším ROI na daném rámci. Vrací `(params, kombinací, ROI)`.

    Pouštět **jen na ladicí sezóně**, nikdy na té, na které se pak reportuje.
    """
    grid = grid or GRID
    keys = list(grid)
    best_params, best_roi, tried = None, -np.inf, 0
    for values in itertools.product(*(grid[k] for k in keys)):
        params = dict(zip(keys, values))
        tried += 1
        b = bets_from(cand, params)
        if len(b) < min_bets:
            continue
        roi = b["profit"].mean()
        if roi > best_roi:
            best_params, best_roi = params, roi
    return best_params, tried, best_roi


def walk_forward(seasons=None, *, min_train: int = 2, tuned: bool = False,
                 features: list[str] | None = None,
                 df=None, books=None, nhl_ids=None, verbose: bool = True):
    """Pro každou sezónu od `min_train`-té dál: trénink na předchozích, sázky na ní.

    `min_train=2` je výchozí schválně: sezóna trénovaná z jediné předchozí
    (druhá v pořadí) vyšla výrazně záporně a míchá do výsledku model
    postavený na výrazně menším vzorku. Reportovat se má obojí, ne jen to lepší.

    S `tuned=True` se filtry vybírají **vnořeně** — na poslední sezóně
    tréninkového okna, kde je model taky mimo vzorek.
    """
    seasons = list(seasons or SEASONS)
    if df is None:
        df, books, nhl_ids = load()

    frames, tried_total = [], 0
    for i in range(min_train, len(seasons)):
        val = seasons[i]
        cand = candidates(seasons[:i], val, df, books, nhl_ids, features)

        params, note = FIXED_FILTERS, "pevné filtry"
        if tuned:
            tune_season = seasons[i - 1]
            tune_cand = candidates(seasons[:i - 1], tune_season, df, books,
                                   nhl_ids, features)
            found, tried, tune_roi = tune(tune_cand)
            tried_total += tried
            if found is None:
                note = "ladění nic nenašlo → pevné filtry"
            else:
                params = found
                note = (f"laděno na {tune_season} ({tried} kombinací, "
                        f"ladicí ROI {tune_roi:+.2%})")

        b = bets_from(cand, params)
        b["eval_season"] = val
        frames.append(b)
        if verbose:
            s = summary(b)
            print(f"  {val}  trénink {len(seasons[:i])} sez.  n={s['n']:4d}  "
                  f"úspěšnost={s['winrate']:5.1%}  ROI={s['roi']:+7.2%}   {note}")

    return pd.concat(frames, ignore_index=True), tried_total


def summary(bets: pd.DataFrame, n_boot: int = 20_000, seed: int = 42) -> dict:
    """n, úspěšnost, ROI a bootstrap 95% CI. Parametry jako referenční čísla."""
    p = bets["profit"].to_numpy()
    rng = np.random.default_rng(seed)
    draws = rng.choice(p, size=(n_boot, len(p)), replace=True).mean(axis=1)
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return {
        "n": len(p),
        "winrate": float(bets["win"].mean()),
        "roi": float(p.mean()),
        "ci_low": float(lo),
        "ci_high": float(hi),
        "p_roi_neg": float((draws < 0).mean()),
        "sigma": float(p.std(ddof=1)),
    }


def show(label: str, bets: pd.DataFrame) -> dict:
    """Jeden řádek shrnutí do konzole."""
    s = summary(bets)
    print(f"{label:36s} n={s['n']:5d}  úspěšnost={s['winrate']:6.1%}  "
          f"ROI={s['roi']:+7.2%}  CI=[{s['ci_low']:+.2%}; {s['ci_high']:+.2%}]  "
          f"P(ROI<0)={s['p_roi_neg']:5.1%}  σ={s['sigma']:.3f}")
    return s


# ---------------------------------------------------------------------------
# Benchmark proti trhu — hlavní měřítko kvality modelu
#
# 🔴 **ROI je kritérium, ale nesmí být měřítko pokroku.** Na jedné sezóně má
# tak velkou směrodatnou chybu, že maximum přes stovku kombinací filtrů je
# systematicky nadhodnocené — naměřeno, ladicí a doručené ROI se lišily
# násobně. Mřížka byla jemnější než měřítko.
#
# Log-loss proti de-vigovanému trhu se počítá na **všech dvojicích
# (zápas, linie)**, ne jen na vybraných sázkách, takže má o řád víc pozorování
# a pozná zlepšení, které by ROI utopilo v šumu. A je to jediná veličina,
# která říká, jestli model ví něco, co trh neví.
# ---------------------------------------------------------------------------

_EPS = 1e-9


def logit(p) -> np.ndarray:
    """log(p / (1−p)), ořezané na (ε, 1−ε), aby jistota nedala nekonečno."""
    p = np.clip(np.asarray(p, dtype=float), _EPS, 1 - _EPS)
    return np.log(p / (1 - p))


def log_loss(y, p) -> np.ndarray:
    """Log-loss po řádcích (ne průměr) — ať jde udělat párový bootstrap."""
    p = np.clip(np.asarray(p, dtype=float), _EPS, 1 - _EPS)
    y = np.asarray(y, dtype=float)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def with_outcome(cand: pd.DataFrame) -> pd.DataFrame:
    """Doplní ``y`` = skutečnost, že padlo víc gólů než linie (60 minut)."""
    out = cand.copy()
    out["y"] = (out["total_goals"] > out["goal_line"]).astype(float)
    return out


def blend_fit(train: pd.DataFrame, use_model: bool = True):
    """Logistický blend `y ~ logit(P_trh) [+ logit(P_model)]`.

    Koeficient u ``lg_model`` je **přímá míra informace navíc oproti trhu**.
    Naměřeno 9. 9. 2026: 0,238 (p = 0,0006) proti 0,853 u trhu, tedy model
    je zhruba 4× přeceněný ve vlastní jistotě.
    """
    cols = {"lg_book": logit(train["book_prob_over"])}
    if use_model:
        cols["lg_model"] = logit(train["model_prob_over"])
    X = sm.add_constant(pd.DataFrame(cols, index=train.index), has_constant="add")
    return sm.GLM(train["y"], X, family=sm.families.Binomial()).fit()


def blend_predict(fit, part: pd.DataFrame, use_model: bool = True) -> np.ndarray:
    """Předpověď blendu trh + model na nových řádcích.

    Protějšek `blend_fit()`. ``use_model=False`` dá samotný překalibrovaný
    trh (varianta M1), takže jde změřit, kolik přidává **model** nad rámec
    toho, že se trh přeškáluje.
    """
    cols = {"lg_book": logit(part["book_prob_over"])}
    if use_model:
        cols["lg_model"] = logit(part["model_prob_over"])
    X = sm.add_constant(pd.DataFrame(cols, index=part.index), has_constant="add")
    return np.asarray(fit.predict(X))


def market_benchmark(seasons=None, *, min_train: int = 2,
                     features: list[str] | None = None,
                     require: list[str] | None = None,
                     df=None, books=None, nhl_ids=None,
                     n_boot: int = 20_000, seed: int = 42,
                     verbose: bool = True) -> dict:
    """Poráží model trh? Walk-forward log-loss proti de-vigovanému trhu.

    Vrací slovník s ``ll_model``, ``ll_market``, ``ll_blend``, rozdíly proti
    trhu s bootstrap CI, váhu modelu v blendu a rámec po sezónách.

    ``features`` umožňuje pustit scénáře featur beze změny kódu:
    ``market_benchmark(features=[f for f in ev.FEATURES if f != "team_goals_avg_5"])``

    ``require`` vnutí pevnou množinu řádků (viz `to_team_rows()`). Bez něj
    každá sada featur počítá na své vlastní množině a čísla **nejsou
    srovnatelná** — na porovnávání scénářů slouží `compare_to_baseline()`.
    """
    seasons = list(seasons or SEASONS)
    if df is None:
        df, books, nhl_ids = load(verbose=verbose)

    cand = {}
    for i in range(1, len(seasons)):
        cand[seasons[i]] = with_outcome(
            candidates(seasons[:i], seasons[i], df, books, nhl_ids,
                       features, require))

    rows, parts = [], []
    for i in range(min_train, len(seasons)):
        val = seasons[i]
        te = cand[val].copy()
        tr = pd.concat([cand[s] for s in seasons[1:i]], ignore_index=True)
        fit = blend_fit(tr)
        te["p_blend"] = blend_predict(fit, te)
        y = te["y"].to_numpy()
        rows.append({
            "sezóna": val, "n": len(te),
            # Od kdy se v sezóně vůbec dá sázet. `dropna()` v `to_team_rows()`
            # zahazuje začátek sezóny, dokud nemá rolling okno historii —
            # u delších oken (`_avg_10`) se ten start posune ještě dál a je to
            # skutečná cena scénáře, ne artefakt měření.
            "od": te["date_et"].min(),
            "model": log_loss(y, te["model_prob_over"]).mean(),
            "trh": log_loss(y, te["book_prob_over"]).mean(),
            "blend": log_loss(y, te["p_blend"]).mean(),
            "váha_modelu": float(fit.params.get("lg_model", np.nan)),
            "p_hodnota": float(fit.pvalues.get("lg_model", np.nan)),
        })
        parts.append(te)

    a = pd.concat(parts, ignore_index=True)
    y = a["y"].to_numpy()
    base = log_loss(y, a["book_prob_over"])
    rng = np.random.default_rng(seed)

    res = {"n": len(a), "po_sezonach": pd.DataFrame(rows),
           "ll_market": float(base.mean())}
    for key, col in [("model", "model_prob_over"), ("blend", "p_blend")]:
        v = log_loss(y, a[col])
        d = np.asarray(v - base)
        draws = rng.choice(d, size=(n_boot, len(d)), replace=True).mean(axis=1)
        res[f"ll_{key}"] = float(v.mean())
        res[f"delta_{key}"] = float(d.mean())
        res[f"delta_{key}_ci"] = (float(np.percentile(draws, 2.5)),
                                  float(np.percentile(draws, 97.5)))
    # δ ≈ √(0,5·Δ) — převod Δ log-lossu na zpřesnění pravděpodobnosti,
    # aproximace kolem p ≈ 0,5
    res["zpresneni_blend"] = float(np.sqrt(max(-res["delta_blend"], 0) * 0.5))
    res["kandidati"] = a

    if verbose:
        print(res["po_sezonach"].round(5).to_string(index=False))
        print(f"\ncelkem n={res['n']}   trh={res['ll_market']:.5f}")
        for key in ("model", "blend"):
            lo, hi = res[f"delta_{key}_ci"]
            znak = "✅ lepší než trh" if hi < 0 else "❌ neprokázáno"
            print(f"  {key:6s} log-loss={res[f'll_{key}']:.5f}  "
                  f"Δ={res[f'delta_{key}']:+.5f} [{lo:+.5f}; {hi:+.5f}]  {znak}")
        print(f"\nzpřesnění pravděpodobnosti proti trhu: "
              f"{100*res['zpresneni_blend']:.2f} p.b.")
        print("  (branka se nastavuje PŘEDEM a je v privátní vrstvě — "
              "jinak se dá posouvat podle toho, co vyšlo)")
    return res


#: Memo pro `compare_to_baseline()` — drží hotové běhy `market_benchmark()`
#: v rámci jednoho procesu. Sweep jich jinak přepočítá desítky nastejno.
_BENCH_MEMO: dict = {}


def compare_to_baseline(features: list[str], *, baseline: list[str] | None = None,
                        seasons=None, min_train: int = 2,
                        df=None, books=None, nhl_ids=None,
                        n_boot: int = 20_000, seed: int = 42,
                        verbose: bool = True) -> dict:
    """Scénář featur proti dnešnímu modelu — na PEVNÉ i na vlastní množině řádků.

    Vrací dvě čísla, protože měří dvě různé věci, které se snadno smíchají
    v jednu:

    * **pevná množina** — řádky, kde umí počítat `baseline` i `features`
      (`require` = sjednocení obou sad). Obě sady se na ní fitují i vyhodnocují,
      takže rozdíl je **čistá kvalita modelu**. Tohle je číslo, proti
      kterému platí předem nastavená branka.
    * **vlastní množina** — každá sada na tom, co sama zvládne. Zahrnuje
      i to, kolik zápasů scénář získá nebo obětuje (kratší/delší rolling okno
      posune první sázku v sezóně), tedy **praktický dopad**.

    Když scénář vyhraje jen na vlastní množině, je to pořád nález — ale
    jiného druhu a nesmí se vydávat za lepší model.
    """
    baseline = list(baseline or FEATURES)
    features = list(features)
    union = list(dict.fromkeys(baseline + features))
    if df is None:
        df, books, nhl_ids = load(verbose=verbose)

    kw = dict(seasons=seasons, min_train=min_train, df=df, books=books,
              nhl_ids=nhl_ids, n_boot=n_boot, seed=seed, verbose=False)

    # Memo přes celý sweep: baseline na vlastní množině je pořád tentýž běh
    # a scénáře se často liší jen přidanou featurou. Klíčem je i `seasons`
    # a `min_train`, ať se nemůžou smíchat výsledky z různých nastavení.
    memo: dict = _BENCH_MEMO
    def bench(feats, req=None):
        key = (tuple(feats), tuple(req or ()), min_train,
               tuple(seasons) if seasons else None, n_boot, seed, id(df))
        if key not in memo:
            memo[key] = market_benchmark(features=list(feats), require=req, **kw)
        return memo[key]

    out = {
        "features": features,
        "baseline": baseline,
        "fix_base": bench(baseline, union),
        "fix_scen": bench(features, union),
        "own_base": bench(baseline),
        "own_scen": bench(features),
    }
    # Pojistka, ne kosmetika: kdyby se množiny přece jen rozešly, celé srovnání
    # by zase měřilo dvě věci naráz — a přesně to se 9. 9. 2026 stalo.
    if out["fix_base"]["n"] != out["fix_scen"]["n"]:
        raise AssertionError(
            f"pevná množina se rozešla: baseline n={out['fix_base']['n']}, "
            f"scénář n={out['fix_scen']['n']} — require nezabralo")

    if verbose:
        show_comparison(out)
    return out


def _zp(res: dict) -> float:
    """Zpřesnění pravděpodobnosti proti trhu v p.b."""
    return 100 * res["zpresneni_blend"]


def show_comparison(cmp: dict, label: str = "scénář") -> None:
    """Výpis `compare_to_baseline()` — pevná množina nahoře, vlastní pod ní."""
    fb, fs = cmp["fix_base"], cmp["fix_scen"]
    ob, os_ = cmp["own_base"], cmp["own_scen"]

    print(f"\n{'':22s}{'n':>8s}{'trh':>10s}{'blend':>10s}{'Δ blend':>11s}"
          f"{'CI':>22s}{'zpřesnění':>12s}")
    print("─" * 95)
    print("PEVNÁ MNOŽINA ŘÁDKŮ (sjednocení obou sad featur) — kvalita modelu")
    for name, r in [("  S0 dnešní model", fb), (f"  {label}", fs)]:
        lo, hi = r["delta_blend_ci"]
        print(f"{name:22s}{r['n']:8d}{r['ll_market']:10.5f}{r['ll_blend']:10.5f}"
              f"{r['delta_blend']:+11.5f}  [{lo:+.5f}; {hi:+.5f}]{_zp(r):11.2f} p.b.")
    print(f"{'  → rozdíl':22s}{'':8s}{'':10s}{'':10s}"
          f"{fs['delta_blend'] - fb['delta_blend']:+11.5f}{'':22s}"
          f"{_zp(fs) - _zp(fb):+11.2f} p.b.")

    print("\nVLASTNÍ MNOŽINA ŘÁDKŮ — praktický dopad včetně získaných/ztracených zápasů")
    for name, r in [("  S0 dnešní model", ob), (f"  {label}", os_)]:
        lo, hi = r["delta_blend_ci"]
        print(f"{name:22s}{r['n']:8d}{r['ll_market']:10.5f}{r['ll_blend']:10.5f}"
              f"{r['delta_blend']:+11.5f}  [{lo:+.5f}; {hi:+.5f}]{_zp(r):11.2f} p.b.")
    d_rows = os_["n"] - ob["n"]
    print(f"{'  → řádků':22s}{d_rows:+8d}   ({100 * d_rows / ob['n']:+.1f} %)")

    print("\nprvní použitelný zápas v sezóně (kdy se dá začít sázet):")
    a = ob["po_sezonach"][["sezóna", "od", "n"]].rename(
        columns={"od": "S0", "n": "n_S0"})
    b = os_["po_sezonach"][["sezóna", "od", "n"]].rename(
        columns={"od": label, "n": f"n_{label}"})
    print(a.merge(b, on="sezóna").to_string(index=False))

    print("\nváha modelu v blendu (přímá míra informace navíc oproti trhu):")
    w = fb["po_sezonach"][["sezóna", "váha_modelu", "p_hodnota"]].rename(
        columns={"váha_modelu": "S0", "p_hodnota": "p_S0"})
    v = fs["po_sezonach"][["sezóna", "váha_modelu", "p_hodnota"]].rename(
        columns={"váha_modelu": label, "p_hodnota": f"p_{label}"})
    print(w.merge(v, on="sezóna").round(4).to_string(index=False))


def sample_needed(roi: float, sigma: float) -> float:
    """Kolik sázek je potřeba, aby dolní mez 95% CI vyšla nad nulu."""
    return (1.96 * sigma / roi) ** 2 if roi > 0 else float("inf")
