"""Fair odds, de-vigging, edge a výběrová pravidla value bets.

Tenhle výpočet býval zkopírovaný v tréninkovém i produkčním notebooku.
Trénink i produkce ho musí počítat identicky — jinak backtest měří jiné
sázky, než produkce doporučuje — a přitom nic neupozorní, když se rozejdou.
Proto žije na jednom místě a obojí ho volá odsud.

**Trh je 60 minut.** Všechno tady se týká základní hrací doby bez prodloužení
a nájezdů — viz `docs/ARCHITECTURE.md`, invariant č. 1. Vypořádání včetně
prodloužení edge prakticky zlikviduje, a neohlásí to nic.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import poisson

from scripts.utils import config as cfg

#: Linie, na které se počítají fair odds.
GOAL_LINES: tuple[float, ...] = (3.5, 4.5, 5.5, 6.5, 7.5, 8.5)

#: Sázkovky, ze kterých se bere nejlepší kurz. BetExplorer u NHL O/U sleduje
#: tyhle čtyři a všechny jsou české. Je to **sázkařské rozhodnutí**, ne
#: vlastnost dat: až se narazí na limity nebo zanikne účet, škrtne se tady
#: a projeví se to v tréninku i produkci naráz.
BOOKMAKERS: tuple[str, ...] = ("Betano.cz", "Chance.cz", "iFortuna.cz", "Tipsport.cz")

# ---------------------------------------------------------------------------
# VÝBĚROVÉ PRAVIDLO A STAKING
#
# Hodnoty se načítají ze `strategy.yaml`, který **není ve verzování** — je to
# jediná část projektu, která je sama o sobě obchodním rozhodnutím. Šablona
# se zástupnými hodnotami je `strategy.example.yaml`.
#
# Proč jedním souborem a ne v kódu: pravidlo musí mít trénink i produkce
# prokazatelně **stejné**. Jediný soubor a jediná načítací funkce to zaručují
# stejně dobře jako konstanta v modulu, a navíc jde repozitář sdílet, aniž by
# se sdílelo i pravidlo. Zmrazená referenční implementace pravidla si tu shodu
# dál ověřuje řádek po řádku.
#
# 🔴 Bez `strategy.yaml` zůstanou konstanty `None` a modul jde dál importovat.
# Je to záměr: sběr dat (L0), featury (L1) i predikce λ na pravidle nezávisí
# a musí fungovat i v klonu bez privátní vrstvy. Spadne teprve funkce, která
# pravidlo doopravdy potřebuje — se srozumitelnou hláškou, ne na `None`.
# ---------------------------------------------------------------------------


def _strategy(path: str, default=None):
    """Hodnota ze `strategy.yaml`, nebo `default`, když privátní vrstva chybí.

    Import modulu nesmí na chybějícím pravidle spadnout — proto se tu chyba
    polyká a ohlásí se až při volání funkce, která pravidlo potřebuje
    (viz `_require()`).
    """
    try:
        return cfg.get_strategy_value(path)
    except (FileNotFoundError, KeyError):
        return default


def _require(value, co: str):
    """Vrátí hodnotu, nebo vysvětlí, že chybí privátní vrstva s pravidlem."""
    if value is None:
        raise RuntimeError(
            f"Chybí '{co}' — bez něj se výběrové pravidlo spočítat nedá.\n"
            f"{cfg.STRATEGY_PATH} buď neexistuje, nebo tu hodnotu nemá; "
            f"šablona je {cfg.STRATEGY_EXAMPLE_PATH.name}."
        )
    return value


def _tuple(value):
    """YAML seznam na tuple (nebo None) — ať se konstanty nedají omylem měnit."""
    return None if value is None else tuple(value)


# --- pravidlo, podle kterého se sází ---------------------------------------

#: Kvantil λ, pod kterým se zápas považuje za nízkoskórový.
#: ⚠️ Je to **regulátor objemu, ne naladěný parametr** — dolní mez CI zůstává
#: kladná na celém zkoušeném rozsahu, takže výsledek na téhle hodnotě nestojí.
LAMBDA_QUANTILE: float | None = _strategy("pravidlo.lambda_quantile")
#: Kolik zápasů sezóny musí být odehráno, než se kvantil vůbec počítá.
#: Z hrstky zápasů je odhad nestabilní. Stojí to pár sázek na začátku sezóny —
#: a tam stejně část featur chybí kvůli rolling oknům.
LAMBDA_MIN_HISTORY: int | None = _strategy("pravidlo.lambda_min_history")
#: Jediná linie a jediná strana pravidla.
VARIANT_A_LINE: float | None = _strategy("pravidlo.line")
VARIANT_A_SIDE: str | None = _strategy("pravidlo.side")
#: Minimální edge proti de-vigované pravděpodobnosti sázkovky.
MIN_EDGE: float | None = _strategy("pravidlo.min_edge")

# --- staré pravidlo, jen jako regresní kontrola -----------------------------
#
# 🔴 Podle tohohle se **nesází**. Zůstává, protože na něm stojí regresní čísla
# původní cesty výpočtu — kdyby se smazalo, ztratí se možnost ověřit, že se
# cestou nerozbilo něco jiného.
#
# ⚠️ Poučení, které z něj zbylo: okno na `model_vs_line` (= λ_total − goal_line)
# je podmínka na dvojici zápas–linie, kdežto patří na **zápas**. Dolní mez
# takového okna uměla tiše vyloučit právě tu podmnožinu, kvůli které se sází;
# vyloučená oblast vydělávala řádově víc než propuštěná a byly to **disjunktní
# množiny**. Proto je ve variantě A nahrazené percentilem λ.

SELECTED_LINES: tuple[float, ...] | None = _tuple(
    _strategy("stare_pravidlo.selected_lines"))
UNDER_MODEL_VS_LINE: tuple[float, float] | None = _tuple(
    _strategy("stare_pravidlo.under_model_vs_line"))
OVER_MODEL_VS_LINE: tuple[float, float] | None = _tuple(
    _strategy("stare_pravidlo.over_model_vs_line"))


# ---------------------------------------------------------------------------
# STAKING
#
# **Ploché sázení: na každou sázku táž částka.** Ne Kelly, ne úměrně bankrollu.
# Důvody jsou změřené, ne konvenční:
#
#   * **edge uvnitř pravidla sázky NEŘADÍ.** Korelace edge ~ zisk je na hranici
#     šumu a kvintily nejsou monotónní. Filtr `min_edge` svou práci udělal, ale
#     na VELIKOST sázky se edge použít nedá.
#   * **Kelly by sázel podle sebedůvěry modelu, ne podle edge** — a ta je podle
#     měření násobně přehnaná. I zlomkový Kelly dá ve scénáři „pravidlo
#     nefunguje" propady, které bankroll neunese.
#   * **úměrné sázení se od plochého v mediánu nerozlišuje**, takže se bere
#     to průhlednější z obou.
#
# ⚠️ **Jednotka se volí tak, aby byl přijatelný nejhorší scénář**, ne aby byl
# co nejvýnosnější ten optimistický.
#
# 🔴 **Propad ≠ konečná ztráta.** Propad je nejhlubší propadnutí od průběžného
# vrcholu a sezóna se z něj většinou vrátí; i ve scénáři „pravidlo nefunguje"
# je medián konce sezóny nula. Splést si ta dvě čísla vede k tomu, že se sázka
# zvedne uprostřed propadu — spolehlivý způsob, jak z dočasného propadu udělat
# trvalý.
# ---------------------------------------------------------------------------

#: Sázka v Kč. **Ploché sázení — na počtu sázek v sezóně NEZÁVISÍ.**
#: Bankroll není součet všech sázek: peníze se ze sázek vracejí. Proto se mezi
#: nejslabší a nejsilnější sezónou liší obrat násobně, ale propad jen málo.
STAKE_CZK: float | None = _strategy("staking.stake_czk")

#: Doporučený zůstatek na účtu. ~100 jednotek je konvenční „1 % na sázku"
#: a sedí i na změřené rozdělení propadů.
BANKROLL_CZK: float | None = _strategy("staking.bankroll_czk")


def _lambda_quantile(history, q: float, min_history: int) -> float:
    """Práh z historie λ, nebo NaN, když je historie krátká.

    Jediné místo, kde se práh doopravdy počítá — volá ho backtest
    (`lambda_day_threshold`) i produkce (`lambda_threshold_at`). Kdyby to
    každý počítal po svém, rozešly by se přesně jako useknuté `poisson.pmf`.
    """
    hist = np.asarray(history, dtype=float)
    if len(hist) < min_history:
        return float("nan")
    return float(np.quantile(hist, q))


def lambda_day_threshold(
    games: pd.DataFrame,
    *,
    q: float = LAMBDA_QUANTILE,
    min_history: int = LAMBDA_MIN_HISTORY,
    lam: str = "lambda_total",
    day: str = "date_et",
) -> pd.Series:
    """Práh λ pro každý řádek — **jeden práh na herní den**, leak-free.

    Vstup je řádek na **zápas** jedné sezóny se sloupci `lam` a `day`; rolling
    okna se přes hranici sezóny nepřenášejí, takže se volá po sezónách.
    Vrací `Series` zarovnanou na index vstupu.

    Historie se uzavírá **předchozím dnem**: zápas nevstupuje do svého vlastního
    prahu ani do prahu svých souputníků z téhož večera.

    ⚠️ **Proč po dnech a ne po zápasech** (rozhodnuto 15. 9. 2026): expandující
    okno posouvané zápas po zápase dává zápasům téhož večera **různý práh**, a to
    podle pořadí `game_id`, které je artefakt. „Pozdější" zápas dokonce dostal
    práh, do kterého vstoupilo λ zápasu, jenž v době výpočtu ještě neproběhl.
    Hlavní důvod je ale produkce: ta počítá jeden práh denně a po zápasech by ho
    replikovat nedokázala. Cena opravy byla v šumu.
    """
    q = _require(q, "pravidlo.lambda_quantile")
    min_history = _require(min_history, "pravidlo.lambda_min_history")
    per_day = games.groupby(day)[lam].apply(list).sort_index()
    hist: list[float] = []
    thr: dict = {}
    for d, lams in per_day.items():
        thr[d] = _lambda_quantile(hist, q, min_history)
        hist.extend(lams)          # až PO uložení prahu → dnešek se nezapočte
    return games[day].map(thr)


def lambda_threshold_at(
    played: pd.DataFrame,
    as_of,
    *,
    q: float = LAMBDA_QUANTILE,
    min_history: int = LAMBDA_MIN_HISTORY,
    lam: str = "lambda_total",
    day: str = "date_et",
) -> float:
    """Práh pro **jeden herní den** — tvar, který potřebuje produkce.

    `played` je řádek na odehraný zápas běžící sezóny s λ z **téhož modelu**,
    jakým se počítá λ nadcházejícího zápasu. Bere se historie striktně před
    `as_of`, takže výsledek je totožný s tím, co pro ten den dá
    `lambda_day_threshold()` v backtestu — obojí jde přes `_lambda_quantile()`.

    Vrací NaN, dokud není odehráno `min_history` zápasů. **NaN znamená
    „dnes se nesází", ne „práh je nula".**

    🔴 **Zkratku „vzít práh z minulé sezóny" NEPOUŽÍVAT.** Je lákavá (byl by
    známý dopředu a λ odehraných zápasů by nebylo potřeba) a je změřeně špatná:
    podíl propuštěných zápasů se mezi sezónami rozjede řádově, protože λ se
    posouvá s tím, na čem je model trénovaný.
    """
    q = _require(q, "pravidlo.lambda_quantile")
    min_history = _require(min_history, "pravidlo.lambda_min_history")
    d = pd.to_datetime(played[day])
    hist = played.loc[d < pd.Timestamp(as_of), lam]
    return _lambda_quantile(hist, q, min_history)


def select_variant_a(
    df: pd.DataFrame,
    *,
    game_key: list[str],
    line: float = VARIANT_A_LINE,
    side: str = VARIANT_A_SIDE,
    min_edge: float = MIN_EDGE,
    lam_thr: str = "lam_thr",
) -> pd.DataFrame:
    """Zafixované pravidlo: jedna strana jedné linie, pod prahem λ, nad edge.

    Očekává sloupce `goal_line`, `best_edge`, `bet_side`, `lambda_total`
    a `lam_thr` (z `lambda_day_threshold()` nebo `lambda_threshold_at()`).
    `game_key` je identifikátor zápasu: v tréninku ``["game_id"]``, v produkci
    ``["home_team", "away_team"]`` (zápas se ještě neodehrál, NHL ID neexistuje).

    ⚠️ **Žádné okno `model_vs_line`.** Dolní mez toho okna ve starém pravidle
    držela venku právě tu ziskovou oblast — propuštěná a vyloučená množina byly
    disjunktní a vydělávala ta vyloučená. Podmínka patří na **zápas** (λ), ne na
    dvojici zápas–linie.

    Řádek s `lam_thr` = NaN neprojde — porovnání s NaN je False. To je záměr:
    na začátku sezóny se nesází, dokud práh není spočítatelný.
    """
    line = _require(line, "pravidlo.line")
    side = _require(side, "pravidlo.side")
    min_edge = _require(min_edge, "pravidlo.min_edge")
    picked = df[
        (df["goal_line"] == line)
        & (df["bet_side"] == side)
        & (df["best_edge"] > min_edge)
        & (df["lambda_total"] <= df[lam_thr])
    ]
    # Jedna sázka na zápas. Při jediné lince a jediné straně je to už teď
    # nanejvýš jeden řádek; groupby je pojistka proti duplicitám z mergu.
    return (
        picked.sort_values("best_edge", ascending=False)
        .groupby(game_key)
        .first()
        .reset_index()
    )


def best_odds(
    df: pd.DataFrame,
    *,
    key: list[str] | None = None,
    bookmakers: tuple[str, ...] | None = BOOKMAKERS,
    min_books: int = 1,
) -> pd.DataFrame:
    """Z kurzů po sázkovkách udělá jeden nejlepší kurz na (zápas, linii).

    Vstup je dlouhý tvar — řádek na (zápas, linie, sázkovka) se sloupci
    ``over`` a ``under``. Výstup má na (zápas, linii) jediný řádek s nejlepším
    dostupným kurzem, jménem sázkovky, která ho nabízí, a počtem sázkovek,
    ze kterých se vybíralo.

    **Maximum se bere na každé straně zvlášť**, protože se sází vždy jen jedna
    strana a bere se za ni nejlepší cenu — over u jedné sázkovky a under
    u druhé je zcela legitimní. Neplyne z toho arbitráž: `over_book` a
    `under_book` můžou být různé firmy.

    ``min_books`` vyhodí řádky, kde kotovalo míň sázkovek než zadaný počet.
    Maximum ze dvou sázkovek je systematicky horší cena než maximum ze čtyř,
    takže při volném prahu se do backtestu míchají dvě různě drahé populace.
    Výchozí 1 zachovává dosavadní chování `l0.bet_course`.

    Poznámka k historii: `l0.bet_course` tuhle agregaci držela zapečenou
    v datech, a nekonzistentně — 2024/25 jako průměr, 2025/26 jako maximum.
    Tady je pravidlo vidět a je pro obě sezóny stejné.
    """
    key = list(key) if key is not None else ["betexplorer_match_id", "goal_line"]

    out = df
    if bookmakers is not None:
        out = out[out["bookmaker"].isin(bookmakers)]

    def _side(side: str) -> pd.DataFrame:
        idx = out.groupby(key, sort=False)[side].idxmax()
        return (
            out.loc[idx, key + [side, "bookmaker"]]
            .rename(columns={"bookmaker": f"{side}_book"})
            .reset_index(drop=True)
        )

    n_books = out.groupby(key, sort=False)["bookmaker"].nunique().rename("n_books").reset_index()

    result = _side("over").merge(_side("under"), on=key, how="inner").merge(n_books, on=key, how="left")
    return result[result["n_books"] >= min_books].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Pojistka proti smíchaným trhům
#
# 7. 9. 2026 se ukázalo, že Betano.cz v sezóně 2023/24 kotovalo O/U **včetně
# prodloužení**, zatímco ostatní tři sázkovky základní hrací dobu. `best_odds()`
# bere maximum na každé straně zvlášť, takže se míchal over z jednoho trhu
# a under z druhého — a backtest z toho udělal edge, který neexistuje. Bez
# vyřazení by backtest vykázal edge, který neexistuje, a kritérium go/no-go
# by se prohlásilo za splněné na artefaktu.
#
# Poznat se to dá zadarmo a dvěma nezávislými způsoby, které jsou tady oba:
#   * `mixed_market_check()` — overround nejlepšího kurzu pod 1 je bezriziková
#     arbitráž. Ta v jednom trhu neexistuje, takže je to poplach, ne příležitost.
#     Kontaminovaná sezóna se od čistých lišila o dva řády.
#   * `bookmaker_line_bias()` — řekne, KTERÁ sázkovka to je. Trh s prodloužením
#     se od základní hrací doby liší jen na liniích, kde je pod nimi sudé číslo
#     (4.5, 6.5, 8.5): zápas jdoucí do prodloužení je po 60 minutách nerozhodný,
#     takže jeho regulační total je sudý a lichou linii nepřekročí. Sázkovka
#     kotující jiný trh tedy na 3.5/5.5/7.5 sedí a na 4.5/6.5/8.5 vybočuje.
# ---------------------------------------------------------------------------

#: Podíl dvojic (zápas, linie) s overroundem < 1, nad kterým se hlásí poplach.
#: Čistá sezóna je hluboko pod 1 %, kontaminovaná byla o dva řády výš —
#: práh leží mezi nimi s velkou rezervou na obě strany.
MIXED_MARKET_ALARM: float = 0.05


def overround(over: pd.Series, under: pd.Series) -> pd.Series:
    """Součet implikovaných pravděpodobností. Pod 1 = arbitráž, tedy chyba."""
    return 1 / over + 1 / under


def _ot_sensitive(line: pd.Series) -> pd.Series:
    """Je linie citlivá na prodloužení? Ano právě tehdy, když je pod ní sudé číslo."""
    return (np.floor(line) % 2 == 0)


def mixed_market_check(df: pd.DataFrame, *, group: str = "season",
                       alarm: float = MIXED_MARKET_ALARM, **best_kwargs) -> pd.DataFrame:
    """Kolik nejlepších kurzů má overround pod 1 — po skupinách (výchozí sezóna).

    Vstup je dlouhý tvar jako pro `best_odds()`. Vrací řádek na skupinu se
    sloupci ``n``, ``pod_1``, ``podil`` a ``poplach``.

    Vysoký podíl znamená, že se míchají dva různé trhy (nebo že je rozbité
    párování zápasů) — v obou případech je výsledný „nejlepší kurz" cena,
    kterou nikdo nenabízí.
    """
    rows = []
    for key, part in df.groupby(group, sort=True):
        best = best_odds(part, **best_kwargs)
        if best.empty:
            continue
        pod1 = overround(best["over"], best["under"]) < 1
        rows.append({group: key, "n": len(best), "pod_1": int(pod1.sum()),
                     "podil": float(pod1.mean())})
    out = pd.DataFrame(rows)
    if not out.empty:
        out["poplach"] = out["podil"] > alarm
    return out


def bookmaker_line_bias(df: pd.DataFrame, *, group: str = "season") -> pd.DataFrame:
    """Odchylka kurzu OVER každé sázkovky od mediánu ostatních, podle typu linie.

    ``bias_liche`` je medián odchylky na liniích, kde se oba trhy shodují
    (3.5, 5.5, 7.5), ``bias_sude`` na těch, kde se liší (4.5, 6.5, 8.5).
    ``rozdil`` je ``bias_sude − bias_liche``: sázkovka kotující trh **včetně
    prodloužení** má over levnější právě na sudých liniích, takže vyjde
    výrazně záporný. U skutečného nálezu byl odstup od ostatních řádový, ne
    těsný — proto je ukazatel použitelný, i když není důkaz.

    Říká, kam se podívat, když `mixed_market_check()` spustí poplach.

    ⚠️ Počítá jen tam, kde kotují **aspoň tři** sázkovky: medián ze dvou leží
    mezi nimi a odchylka by se v něm rozpustila.
    """
    keys = [group, "betexplorer_match_id", "goal_line"]
    med = df.groupby(keys)["over"].transform("median")
    n_books = df.groupby(keys)["bookmaker"].transform("size")

    work = df.assign(
        odchylka=100 * (df["over"] / med - 1),
        sude=_ot_sensitive(df["goal_line"]),
    )
    # Medián ze dvou hodnot leží mezi nimi, takže by se odchylka rozpustila;
    # s méně než třemi sázkovkami se tenhle ukazatel nedá poctivě spočítat.
    work = work[n_books >= 3]
    if work.empty:
        return pd.DataFrame(columns=[group, "bookmaker", "bias_liche",
                                     "bias_sude", "rozdil"])

    piv = (work.groupby([group, "bookmaker", "sude"])["odchylka"]
               .median().unstack("sude"))
    out = pd.DataFrame({
        "bias_liche": piv.get(False),
        "bias_sude": piv.get(True),
    }).reset_index()
    out["rozdil"] = out["bias_sude"] - out["bias_liche"]
    return out.sort_values("rozdil").reset_index(drop=True)


def goal_probs(lambda_total: float, lines=GOAL_LINES) -> dict[str, float]:
    """P(over) a P(under) na liniích pro dané λ_total.

    Používá plný ``poisson.cdf``. Trénink dřív skládal pravděpodobnosti
    z ``poisson.pmf`` useknuté na ``max_goals=12``; uříznutá hmota
    ``P(X >= 13)`` se přes ``under = 1 − over`` celá přičetla k UNDER,
    o jednotky desetin p.b. a u nejvyšších λ o násobek toho. Při prahu edge
    to je až třetina prahu.
    """
    out: dict[str, float] = {}
    for line in lines:
        over = 1 - poisson.cdf(line, lambda_total)
        out[f"over_{line}"] = over
        out[f"under_{line}"] = 1 - over
    return out


def goal_lines_frame(lambda_total, index=None, lines=GOAL_LINES) -> pd.DataFrame:
    """Dlouhý tvar: řádek na (zápas, linie) s fair kurzy modelu.

    Vrací sloupce ``goal_line``, ``odds_over``, ``odds_under`` a — pokud je
    ``index`` zadaný — i identifikátor zápasu pod jménem toho indexu.
    """
    lam = pd.Series(lambda_total).reset_index(drop=True)
    frames = []
    for line in lines:
        over = 1 - poisson.cdf(line, lam)
        frame = pd.DataFrame({
            "goal_line": float(line),
            "odds_over": 1 / over,
            "odds_under": 1 / (1 - over),
        })
        if index is not None:
            frame.insert(0, getattr(index, "name", "game_id") or "game_id",
                         pd.Series(index).reset_index(drop=True))
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def devig(book_over: pd.Series, book_under: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Pravděpodobnosti sázkovky očištěné o marži, sečtou se na 1."""
    raw_over = 1 / book_over
    raw_under = 1 / book_under
    vig = raw_over + raw_under
    return raw_over / vig, raw_under / vig


def add_edges(
    df: pd.DataFrame,
    *,
    model_over: str,
    model_under: str,
    book_over: str,
    book_under: str,
) -> pd.DataFrame:
    """Doplní de-vigované pravděpodobnosti, edge, stranu sázky a fair kurzy.

    ``model_over`` / ``model_under`` jsou jména sloupců s **kurzy** modelu
    (tedy 1/pravděpodobnost), ``book_over`` / ``book_under`` s kurzy sázkovky.

    Vrací kopii; vstup zůstává nedotčený.

    Pozn.: protože pravděpodobnosti modelu se sečtou na 1 a de-vigované
    pravděpodobnosti sázkovky taky, platí přesně ``edge_under = −edge_over``.
    ``best_edge`` je tedy vždy ``|edge_over|`` a filtr „vsaď jen stranu
    s kladným edge" vyřadí jen přesnou rovnost. Původní kód to psal oklikou
    přes ``fair_book_over > real_model_over``, což je totéž.
    """
    out = df.copy()

    out["book_prob_over"], out["book_prob_under"] = devig(out[book_over], out[book_under])

    out["model_prob_over"] = 1 / out[model_over]
    out["model_prob_under"] = 1 / out[model_under]

    out["edge_over"] = out["model_prob_over"] - out["book_prob_over"]
    out["edge_under"] = out["model_prob_under"] - out["book_prob_under"]

    out["best_edge"] = out[["edge_over", "edge_under"]].max(axis=1)
    out["bet_side"] = np.where(out["edge_over"] >= out["edge_under"], "over", "under")

    out["real_model_over"] = 1 / out["model_prob_over"]
    out["real_model_under"] = 1 / out["model_prob_under"]
    out["fair_book_over"] = 1 / out["book_prob_over"]
    out["fair_book_under"] = 1 / out["book_prob_under"]

    positive = (
        ((out["bet_side"] == "over") & (out["fair_book_over"] > out["real_model_over"]))
        | ((out["bet_side"] == "under") & (out["fair_book_under"] > out["real_model_under"]))
    )
    return out[positive]


def select_value_bets(
    df: pd.DataFrame,
    *,
    game_key: list[str],
    lines=SELECTED_LINES,
    min_edge: float = MIN_EDGE,
    under_range: tuple[float, float] = UNDER_MODEL_VS_LINE,
    over_range: tuple[float, float] = OVER_MODEL_VS_LINE,
) -> pd.DataFrame:
    """Výběrová pravidla + jedna sázka na zápas, ta s nejvyšším edge.

    Očekává sloupce ``goal_line``, ``best_edge``, ``bet_side``
    a ``model_vs_line`` (= ``λ_total − goal_line``).
    ``game_key`` je identifikátor zápasu: v tréninku ``["game_id"]``,
    v produkci ``["home_team", "away_team"]`` (produkce NHL ID nemá,
    protože zápas se ještě neodehrál).

    🔴 **Podle tohohle pravidla se nesází** — drží jen regresní čísla původní
    cesty výpočtu.
    """
    lines = _require(lines, "stare_pravidlo.selected_lines")
    min_edge = _require(min_edge, "pravidlo.min_edge")
    under_range = _require(under_range, "stare_pravidlo.under_model_vs_line")
    over_range = _require(over_range, "stare_pravidlo.over_model_vs_line")
    base = df["goal_line"].isin(lines) & (df["best_edge"] > min_edge)

    under = df[
        base
        & (df["bet_side"] == "under")
        & (df["model_vs_line"] > under_range[0])
        & (df["model_vs_line"] < under_range[1])
    ]
    over = df[
        base
        & (df["bet_side"] == "over")
        & (df["model_vs_line"] > over_range[0])
        & (df["model_vs_line"] < over_range[1])
    ]

    return (
        pd.concat([under, over])
        .sort_values("best_edge", ascending=False)
        .groupby(game_key)
        .first()
        .reset_index()
    )


def settle(df: pd.DataFrame, total_goals: str = "total_goals") -> pd.DataFrame:
    """Vyhodnotí sázky proti skutečnému počtu gólů — **v základní hrací době**.

    Doplní ``win``, ``real_book_betting_course`` a ``profit`` při sázce 1 jednotky.
    Použitelné jen v backtestu; produkce výsledek zápasu z definice nezná.
    """
    out = df.copy()
    out["win"] = (
        ((out["bet_side"] == "over") & (out[total_goals] > out["goal_line"]))
        | ((out["bet_side"] == "under") & (out[total_goals] < out["goal_line"]))
    )
    out["real_book_betting_course"] = np.where(
        out["bet_side"] == "over", out["real_book_over"], out["real_book_under"]
    )
    out["profit"] = np.where(out["win"], out["real_book_betting_course"] - 1, -1)
    return out
