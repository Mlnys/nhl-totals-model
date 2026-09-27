"""Losování sezón z historických sázek — sdílená mechanika stakingu a monitoringu.

Odpovídá na otázku „jak by mohla dopadnout sezóna, kdyby platil scénář X?"
tím, že **přelosuje skutečně odehrané sázky**. Zachová se tím rozdělení kurzů
i úspěšnosti, což žádný parametrický model neudělá zadarmo.

🔴 **Losují se celé HRACÍ DNY, ne jednotlivé sázky.**
Sázky téhož dne jsou mírně kladně korelované — rozptyl denních součtů je
znatelně vyšší, než by dala nezávislost. Je to na hraně šumu, ale losování po
sázkách by propad **podhodnotilo**, a u propadu se nemá chybovat směrem dolů.

⚠️ **Proč je tenhle kód tady a ne v jednom ze dvou volajících.**
Volba velikosti sázky (`scripts/staking.py`) a průběžný monitoring
(`scripts.pipeline.monitoring`) musí losovat **prokazatelně stejně** — jinak
monitoring měří proti jinému rozdělení, než podle kterého se rozhodovalo
o jednotce, a nikdo se to nedozví. Kopie v obou souborech by se rozešla tiše.
Je to tentýž důvod, proč výběrové pravidlo žije v `scripts/utils/betting.py`
a wide→long v `scripts.pipeline.history`.

🔴 **Tenhle modul schválně nezná žádná konkrétní čísla** — ani scénáře pravdy,
ani velikost sázky, ani počet sázek za sezónu. Všechno to jsou parametry.
Hodnoty pro tenhle projekt jsou ve `strategy.yaml`.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def day_blocks(bets: pd.DataFrame, *, day: str = "date_et",
               profit: str = "profit", prob: str = "model_prob_under",
               odds: str = "real_book_under") -> list[tuple]:
    """Sázky seskupené po hracích dnech.

    :param bets: vyhodnocené sázky, řádek na sázku
    :param day: sloupec s hracím dnem — **jednotka losování**
    :param profit: zisk sázky v jednotkách (výhra ``kurz − 1``, prohra ``−1``)
    :param prob: modelová pravděpodobnost (potřebuje ji jen Kelly)
    :param odds: kurz, za který se sázelo (potřebuje ho jen Kelly)
    :returns: seznam trojic polí ``(zisk, pravděpodobnost, kurz)``, jedna
        trojice na hrací den

    Dny se nevrací seřazené podle data schválně — losuje se z nich s vracením,
    takže na pořadí nezáleží.
    """
    return [
        (g[profit].to_numpy(), g[prob].to_numpy(), g[odds].to_numpy())
        for _, g in bets.groupby(day)
    ]


def sample_season(blocks: list[tuple], n_bets: int, rng) -> tuple[
        np.ndarray, np.ndarray, np.ndarray]:
    """Vylosuje hrací dny s vracením, dokud nenasbírá `n_bets` sázek.

    Poslední den se **ořízne** na přesný počet sázek, aby všechny simulované
    sezóny měly stejnou délku a jejich propady se daly porovnávat.

    :returns: trojice polí délky `n_bets` — ``(zisk, pravděpodobnost, kurz)``
    """
    prof, prob, odds = [], [], []
    total = 0
    idx = rng.integers(0, len(blocks), size=n_bets)   # s rezervou
    i = 0
    while total < n_bets:
        if i >= len(idx):
            idx = np.concatenate([idx, rng.integers(0, len(blocks), size=n_bets)])
        p, q, o = blocks[idx[i]]
        prof.append(p), prob.append(q), odds.append(o)
        total += len(p)
        i += 1
    return (np.concatenate(prof)[:n_bets],
            np.concatenate(prob)[:n_bets],
            np.concatenate(odds)[:n_bets])


def stake_sizes(rule: str, f: float, bank: float,
                p_model: float, odds: float) -> float:
    """Vsazená částka podle pravidla stakingu.

    :param rule: ``"flat"`` (pevná částka), ``"propor"`` (podíl aktuálního
        bankrollu) nebo ``"kelly"``
    :param f: u ``flat``/``propor`` podíl bankrollu, u ``kelly`` **zlomek
        Kellyho** (0,25 = čtvrtinový)
    :param bank: aktuální bankroll v násobcích počátečního
    :param p_model: modelová pravděpodobnost výhry sázky
    :param odds: kurz

    ⚠️ Kelly sází podle **sebedůvěry modelu**, ne podle edge. Když je model
    ve vlastní jistotě přeceněný, přeceňuje Kelly sázku ve stejném poměru —
    proto se v tomhle projektu nepoužívá.
    """
    if rule == "flat":
        return f                       # pevná částka = f × počáteční bankroll
    if rule == "propor":
        return f * bank                # úměrně aktuálnímu bankrollu
    if rule == "kelly":
        # Kelly na kurzu d a modelové pravděpodobnosti p: (p·d − 1)/(d − 1).
        k = (p_model * odds - 1) / (odds - 1)
        return max(0.0, k) * f * bank
    raise ValueError(rule)


def simulate(blocks: list[tuple], rule: str, f: float, n_bets: int,
             shift: float, n_sims: int, rng, cap: float = 0.25) -> tuple[
                 np.ndarray, np.ndarray]:
    """Konečný bankroll a maximální propad pro každou simulovanou sezónu.

    :param shift: posun ROI podkladu na scénář pravdy — odečte se od zisku
        každé sázky, takže rozdělení kurzů i výher zůstane, ale střední
        hodnota se přesune tam, kam se chce
    :param cap: strop na jednu sázku jako podíl bankrollu; drží Kellyho
        v mezích, na ploché sázení nedosáhne
    :returns: ``(konce, propady)``, obojí jako podíl bankrollu

    Bankroll se modeluje **multiplikativně**, protože úměrné sázení i Kelly
    na něm závisí. Pro ploché sázení v jednotkách je aditivní varianta
    jednodušší a přesnější — viz `simulate_flat_units()`.
    """
    ends = np.empty(n_sims)
    dds = np.empty(n_sims)
    for s in range(n_sims):
        prof, prob, odds = sample_season(blocks, n_bets, rng)
        prof = prof - shift
        bank, peak, worst = 1.0, 1.0, 0.0
        for j in range(n_bets):
            stake = min(stake_sizes(rule, f, bank, prob[j], odds[j]), cap * bank)
            bank += stake * prof[j]
            if bank <= 0:
                bank = 0.0
                worst = 1.0
                break
            peak = max(peak, bank)
            worst = max(worst, (peak - bank) / peak)
        ends[s] = bank
        dds[s] = worst
    return ends, dds


def simulate_flat_units(blocks: list[tuple], n_bets: int, shift: float,
                        n_sims: int, rng) -> tuple[np.ndarray, np.ndarray]:
    """Totéž pro **ploché sázení v jednotkách** — konec a propad, ne podíl.

    Ploché sázení je v jednotkách **aditivní**, takže se bankroll modelovat
    nemusí a výsledek nezávisí na jeho velikosti. Losování hracích dnů je
    přitom **totéž** (`sample_season()`), takže obě funkce měří proti témuž
    rozdělení.

    :returns: ``(konce, propady)`` v jednotkách sázky
    """
    konce = np.empty(n_sims)
    propady = np.empty(n_sims)
    for i in range(n_sims):
        zisk, _, _ = sample_season(blocks, n_bets, rng)
        eq = np.concatenate([[0.0], np.cumsum(zisk - shift)])
        konce[i] = eq[-1]
        propady[i] = (np.maximum.accumulate(eq) - eq).max()
    return konce, propady
