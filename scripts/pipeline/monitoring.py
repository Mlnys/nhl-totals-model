"""Monitoring — sedí skutečnost na to, co krok 5 předpověděl? (bod T1)

Evidence sázek (`l2.valuation_bets`) i jejich vyhodnocení
(`scripts.pipeline.settlement`) existují, ale samy o sobě **neříkají, jestli
je výsledek v pořádku**. Bez očekávaného rozdělení je „prohráváme"
nerozlišitelné od „tohle je normální výkyv" — a u strategie, kde je nulový
bod hodně nad 50 % úspěšnosti, je „normální výkyv" ta pravděpodobnější
odpověď skoro pořád.

Co se srovnává
--------------
Skutečná posloupnost vyhodnocených sázek proti rozdělení, podle kterého se
volila velikost sázky, a to **stejným losováním** — po hracích dnech, ne po
sázkách. Kdyby se losovalo po sázkách, propad by vyšel menší, než jaký ve
skutečnosti hrozí (sázky téhož dne jsou mírně kladně korelované). Proto se
`day_blocks()` i losování **sdílejí** přes `scripts.utils.simulation` —
kopie by se rozešla a monitoring by pak měřil proti jinému rozdělení, než
podle kterého se rozhodovalo o jednotce.

Srovnává se se **třemi scénáři pravdy** naráz, protože právě jejich překryv
je celá informace:

===========================  ============================================
bodový odhad                 kdyby byl nález pravdivý
dolní mez CI                 kdyby byl slabší, ale skutečný
pravidlo nefunguje           kdyby edge neexistoval
===========================  ============================================

Konkrétní hodnoty jsou ve `strategy.yaml` (`monitoring.truths`).

Dvě čísla, a každé se čte jinak
-------------------------------
* **Propad** (max od průběžného vrcholu) se porovnává s rozdělením propadu
  při *témže počtu sázek*. Je to poctivé srovnání i při opakovaném koukání:
  „max propad po n sázkách" je veličina, která s n roste, a porovnává se
  vždy s rozdělením pro aktuální n. Překročení p95 tedy znamená, co říká.
* 🔴 **Průběžný zisk se takhle číst NESMÍ.** Pás 5.–95. percentilu platí pro
  *jeden* pohled na konci; kdo se dívá po každém běhu, protne dolní okraj
  mnohem častěji než v 5 % sezón. Skript proto tu skutečnou míru rovnou
  spočítá a vypíše, aby se z běžného výkyvu nedělal poplach.

Rozhodovací hranice je z kroku 5 a tenhle skript ji nemění
----------------------------------------------------------
Přehodnotit se má nad propadem, který odpovídá **vysokému percentilu scénáře
„pravidlo nefunguje"** — tedy za hranicí, kde je model nejspíš horší než nic.
Hodnota se **počítá živě** z týchž dat a týmž losováním, jakým se volila
jednotka, aby se obě čísla nemohla rozejít; zapsaná
`monitoring.prehodnotit_jednotek` ve `strategy.yaml` je jen pojistka pro
případ, že podklad chybí.

⚠️ **Monitoring nic nezastavuje ani nemění velikost sázky.** Jen měří a hlásí
— co s nálezem udělat, je rozhodnutí, ne něco, co si smí kód rozhodnout sám
(tentýž důvod jako u `bt.mixed_market_check()`). A hlavně: 🔴 propad **není**
konečná ztráta a na sérii proher se sázka **nezvyšuje ani nesnižuje**.

Spuštění
--------
``python -m scripts.pipeline.monitoring``              — zpráva
``python -m scripts.pipeline.monitoring --sims 5000``  — rychleji
``python -m scripts.pipeline.monitoring --strict``     — exit 1 při 🔴
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass

import numpy as np
import pandas as pd

# 🔴 Losování se SDÍLÍ s volbou jednotky (`scripts/staking.py`), nekopíruje se.
# Obojí bere `day_blocks()` a `sample_season()` z jednoho modulu — kopie by se
# rozešla a monitoring by pak měřil proti jinému rozdělení, než podle kterého
# se o jednotce rozhodovalo.
from scripts.utils import betting as bt
from scripts.utils import config as cfg
from scripts.utils.config import get_engine
from scripts.utils.simulation import day_blocks, sample_season, simulate_flat_units

#: Scénáře pravdy — tytéž, ze kterých se volila jednotka. Ze `strategy.yaml`,
#: aby je staking i monitoring četly z jednoho místa.
TRUTHS = [tuple(t) for t in cfg.get_strategy_value("monitoring.truths")]

#: Hranice „přehodnotit" v jednotkách sázky. Živě se přepočítá jako vysoký
#: percentil propadu ve scénáři „pravidlo nefunguje"; zapsaná hodnota je jen
#: záloha pro případ, že podklad pro simulaci chybí.
PREHODNOTIT_JEDNOTEK = cfg.get_strategy_value("monitoring.prehodnotit_jednotek")

#: Přes kolik sázek se ta hranice počítá.
HORIZONT_PREHODNOCENI = cfg.get_strategy_value("monitoring.horizont_prehodnoceni")

DEFAULT_SIMS = 20_000


# ══════════════════════════════════════════════════════════════════════════
# Skutečnost
# ══════════════════════════════════════════════════════════════════════════

@dataclass
class Stav:
    """Co se skutečně stalo — spočítané z `l2.valuation_bets`."""

    n: int
    vyhry: int
    vsazeno_czk: float
    zisk_czk: float
    zisk_jednotek: float
    propad_jednotek: float          # aktuální, od průběžného vrcholu
    max_propad_jednotek: float      # nejhlubší za celou dobu
    nejdelsi_serie_proher: int
    prumerny_kurz: float
    od: object
    do: object
    ceka: int                       # doporučené, ale zatím nevyhodnocené

    @property
    def roi(self) -> float:
        """Zisk ku vsazenému. ⚠️ Ne ku bankrollu — peníze se ze sázek vracejí."""
        return self.zisk_czk / self.vsazeno_czk if self.vsazeno_czk else 0.0

    @property
    def uspesnost(self) -> float:
        """Podíl vyhraných sázek.

        ⚠️ Nulový bod **není 50 %** — při kurzu pod 2,0 stojí prohra celou
        jednotku a výhra přinese jen `kurz − 1`. Čte se proti ROI, ne proti
        polovině.
        """
        return self.vyhry / self.n if self.n else 0.0


def nacti(engine=None, *, season: str | None = None) -> pd.DataFrame:
    """Vyhodnocené sázky z evidence, seřazené chronologicky.

    ⚠️ **Uvnitř hracího dne se řadí podle `nhl_game_id`** — ne proto, že by
    to bylo správné pořadí (sázky téhož večera se vypořádají prakticky naráz
    a mezistav bankrollu nikdo nevidí), ale proto, že **to pořadí musí být
    jednoznačné**. Táž past jako u prahu λ: expandující okno posouvané zápas
    po zápase dává zápasům téhož večera různý výsledek podle pořadí, které je
    artefakt.

    Kolik ta libovůle stojí, je **změřeno**, ne odhadnuto: mezi nejhorším
    a nejlepším pořadím uvnitř dne je rozdíl řádu jednotek procent, tedy
    hluboko pod rozlišením rozhodnutí. Řadit se stejně musí pevně — a shodně
    s tím, jak sázky exportuje volba jednotky (``["date_et", "game_id"]``),
    protože obě strany musí dostat tutéž posloupnost.
    """
    engine = engine or get_engine()
    sql = ("select * from l2.valuation_bets where settled_at is not null")
    params = {}
    if season:
        sql += " and season = %(s)s"
        params["s"] = season
    sql += " order by game_date, nhl_game_id nulls last, home_team"
    return pd.read_sql(sql, engine, params=params or None)


def _propady(zisky_jednotek: np.ndarray) -> tuple[float, float]:
    """(aktuální propad, maximální propad) z posloupnosti zisků v jednotkách."""
    eq = np.concatenate([[0.0], np.cumsum(zisky_jednotek)])
    vrchol = np.maximum.accumulate(eq)
    pod = vrchol - eq
    return float(pod[-1]), float(pod.max())


def stav(bets: pd.DataFrame, engine=None, *, season: str | None = None) -> Stav:
    """Shrne evidenci do jednoho `Stav`.

    ⚠️ Zisk se na jednotky převádí **řádek po řádku** přes `stake_czk` toho
    řádku, ne přes `bt.STAKE_CZK`. Kdyby se jednotka někdy změnila, stará
    sázka musí zůstat započítaná původní částkou — jinak by historický propad
    v jednotkách přestal odpovídat tomu, co se doopravdy stalo.
    """
    engine = engine or get_engine()
    jednotky = (bets["profit_czk"] / bets["stake_czk"]).to_numpy(dtype=float)
    aktualni, maximalni = _propady(jednotky)

    serie = nejdelsi = 0
    for vyhra in bets["win"].to_numpy():
        serie = 0 if vyhra else serie + 1
        nejdelsi = max(nejdelsi, serie)

    ceka = pd.read_sql(
        "select count(*) as n from l2.valuation_bets where settled_at is null",
        engine)["n"].iloc[0]

    return Stav(
        n=len(bets),
        vyhry=int(bets["win"].sum()),
        vsazeno_czk=float(bets["stake_czk"].sum()),
        zisk_czk=float(bets["profit_czk"].sum()),
        zisk_jednotek=float(jednotky.sum()),
        propad_jednotek=aktualni,
        max_propad_jednotek=maximalni,
        nejdelsi_serie_proher=nejdelsi,
        prumerny_kurz=float(bets["odds"].mean()),
        od=bets["game_date"].min(),
        do=bets["game_date"].max(),
        ceka=int(ceka),
    )


# ══════════════════════════════════════════════════════════════════════════
# Očekávání — rozdělení z kroku 5
# ══════════════════════════════════════════════════════════════════════════

def simuluj(blocks, n_bets: int, shift: float, n_sims: int,
            rng) -> tuple[np.ndarray, np.ndarray]:
    """(konečný zisk v jednotkách, max propad v jednotkách) pro každou cestu.

    Tenký obal nad `scripts.utils.simulation.simulate_flat_units()` — ta je
    sdílená s volbou jednotky, takže obě strany losují prokazatelně stejně.
    """
    return simulate_flat_units(blocks, n_bets, shift, n_sims, rng)


@dataclass
class Ocekavani:
    """Rozdělení pro daný počet sázek a daný scénář pravdy."""

    popis: str
    konce: np.ndarray
    propady: np.ndarray
    #: Skutečné ROI toho scénáře. ⚠️ Drží se jako **číslo**, ne jen v popisku:
    #: nulový scénář se hledá podle něj, takže přejmenování popisku ve
    #: `strategy.yaml` nesmí nic rozbít.
    pravda: float = 0.0

    def percentil(self, pole: np.ndarray, hodnota: float) -> float:
        """Podíl simulovaných sezón, které dopadly hůř nebo stejně.

        Čte se jako „kde v očekávání ležíme": 0,50 je přesně medián scénáře,
        0,02 znamená, že jen 2 % simulací dopadly takhle špatně nebo hůř.
        """
        return float((pole <= hodnota).mean())


class ChybiPodklad(RuntimeError):
    """Podklad pro losování není k dispozici — viz `podklad()`."""


def podklad(recompute: bool = False):
    """Historické sázky jako podklad losování (týž soubor jako krok 5).

    Přednostně se volá privátní skript, který je umí z databáze přepočítat;
    když v instalaci není, zkusí se rovnou uložený CSV mezivýsledek. Když
    chybí obojí, vyhodí se `ChybiPodklad` — monitoring pak jen řekne, že
    srovnání s očekáváním udělat nejde, a **nespadne**.

    🔴 Bez podkladu se dá dál vypsat skutečnost (kolik sázek, jaký zisk,
    jaký propad). Co nejde, je posoudit, **jestli je ten propad ještě
    normální** — a to je celý smysl monitoringu.
    """
    try:
        from scripts.export_variant_a_bets import load_bets
        return load_bets(recompute=recompute)
    except ImportError:
        pass

    csv = cfg.PROJECT_ROOT / cfg.get_strategy_value("podklad.sazky_csv")
    if not csv.exists():
        raise ChybiPodklad(
            f"Chybí podklad pro losování: {csv} neexistuje a skript, který ho "
            "umí přepočítat z databáze, není v téhle instalaci.\n"
            "Srovnání s očekávaným rozdělením proto udělat nejde; skutečné "
            "výsledky se vypíšou i tak."
        )
    return pd.read_csv(csv, parse_dates=["date_et"])


def ocekavani(n_bets: int, *, sims: int = DEFAULT_SIMS, seed: int = 11,
              bets_podklad: pd.DataFrame | None = None) -> list[Ocekavani]:
    """Rozdělení konce a propadu pro `n_bets` sázek ve všech třech scénářích."""
    zaklad = podklad() if bets_podklad is None else bets_podklad
    blocks = day_blocks(zaklad)
    roi0 = float(zaklad["profit"].mean())
    rng = np.random.default_rng(seed)
    out = []
    for popis, pravda in TRUTHS:
        konce, propady = simuluj(blocks, n_bets, roi0 - pravda, sims, rng)
        out.append(Ocekavani(popis, konce, propady, pravda))
    return out


def hranice_prehodnoceni(*, sims: int = DEFAULT_SIMS, seed: int = 11,
                         bets_podklad: pd.DataFrame | None = None) -> float:
    """p99 propadu ve scénáři ROI = 0 přes tři sezóny, v jednotkách.

    Počítá se živě, aby nemohla utéct proti kroku 5. Když podklad chybí,
    vrací se zapsaná hodnota `PREHODNOTIT_JEDNOTEK`.
    """
    try:
        zaklad = podklad() if bets_podklad is None else bets_podklad
    except Exception:  # noqa: BLE001 — podklad je mezivýsledek, smí chybět
        return PREHODNOTIT_JEDNOTEK
    blocks = day_blocks(zaklad)
    roi0 = float(zaklad["profit"].mean())
    _, propady = simuluj(blocks, HORIZONT_PREHODNOCENI, roi0, sims,
                         np.random.default_rng(seed))
    return float(np.percentile(propady, 99))


def podil_protnuti_pasu(n_bets: int, *, sims: int = DEFAULT_SIMS,
                        seed: int = 7,
                        bets_podklad: pd.DataFrame | None = None) -> float:
    """Jak často cesta protne 5. percentil zisku **někdy během** sezóny.

    🔴 Tohle je důvod, proč se z průběžného zisku nesmí dělat spoušť. Dolní
    okraj pásu je **bodový** 5. percentil: platí pro jeden pohled v jednom
    okamžiku. Kdo se dívá po každém běhu, dělá desítky pohledů a protne ho
    mnohem častěji než v 5 % sezón.

    Měří se tak, že se pás odhadne z jedné poloviny simulovaných cest
    (bodový 5. percentil po každé sázce) a podíl protnutí se spočítá na
    **druhé** polovině — jinak by se pás měřil sám na sobě. Scénář je ten
    nejoptimističtější, tedy za předpokladu, že je všechno v pořádku.
    """
    zaklad = podklad() if bets_podklad is None else bets_podklad
    blocks = day_blocks(zaklad)
    rng = np.random.default_rng(seed)
    cesty = np.empty((sims, n_bets))
    for i in range(sims):
        zisk, _, _ = sample_season(blocks, n_bets, rng)
        cesty[i] = np.cumsum(zisk)
    pul = sims // 2
    pas = np.percentile(cesty[:pul], 5, axis=0)       # bodový 5. percentil
    return float((cesty[pul:] < pas).any(axis=1).mean())


# ══════════════════════════════════════════════════════════════════════════
# Verdikt
# ══════════════════════════════════════════════════════════════════════════

OK, SLEDOVAT, PREHODNOTIT = "ok", "sledovat", "prehodnotit"


def verdikt(s: Stav, oc: list[Ocekavani], hranice: float) -> tuple[str, str]:
    """(kód, věta). Rozhoduje **jen propad**, ne průběžný zisk."""
    if s.max_propad_jednotek >= hranice:
        return PREHODNOTIT, (
            f"propad {s.max_propad_jednotek:.1f} jednotek překročil hranici "
            f"{hranice:.0f} jednotek — to je p99 scénáře „pravidlo "
            f"nefunguje\", tedy území, kde je model nejspíš horší než nic")
    # Nulový scénář se hledá podle HODNOTY, ne podle popisku: popisky jsou
    # ve `strategy.yaml` a přejmenování jednoho z nich nesmí rozbít verdikt.
    nula = min(oc, key=lambda o: abs(o.pravda))
    p95 = float(np.percentile(nula.propady, 95))
    if s.max_propad_jednotek > p95:
        return SLEDOVAT, (
            f"propad {s.max_propad_jednotek:.1f} jednotek je nad p95 scénáře "
            f"„{nula.popis}\" pro {s.n} sázek ({p95:.1f}) — ještě ne hranice "
            f"přehodnocení, ale už to není běžný výkyv")
    return OK, (f"propad {s.max_propad_jednotek:.1f} jednotek je uvnitř toho, "
                f"co krok 5 pro {s.n} sázek čekal i v nejhorším scénáři")


# ══════════════════════════════════════════════════════════════════════════
# Výpis
# ══════════════════════════════════════════════════════════════════════════

def _kc(x: float, znamenko: bool = True) -> str:
    """Koruny s mezerami. ⚠️ Formátuje se JEN číslo — `.replace(',', ' ')`
    přes celý f-string sežere i čárky ve větě (stalo se ve `staking.py`)."""
    return f"{x:{'+' if znamenko else ''},.0f}".replace(",", " ")


def skutecnost_strucne(s: Stav) -> str:
    """Jen to, co se stalo — bez srovnání s očekáváním.

    Používá se, když chybí podklad pro losování: fakta se vypsat dají vždycky,
    posoudit „je ten propad ještě normální?" bez rozdělení ne.
    """
    return (
        f"SKUTEČNOST  {s.od} – {s.do}\n"
        f"  sázek {s.n} (z toho výher {s.vyhry}, "
        f"úspěšnost {s.uspesnost:.1%}, průměrný kurz {s.prumerny_kurz:.2f})\n"
        f"  vsazeno {_kc(s.vsazeno_czk, False)} Kč, "
        f"zisk {_kc(s.zisk_czk)} Kč (ROI {s.roi:+.2%})\n"
        f"  max propad {s.max_propad_jednotek:.1f} jednotek, "
        f"nejdelší série proher {s.nejdelsi_serie_proher}"
        + (f"\n  čeká na výsledek: {s.ceka}" if s.ceka else "")
    )


def zprava(s: Stav, oc: list[Ocekavani], hranice: float, *,
           protnuti: float | None = None) -> str:
    """Celá zpráva jako text (ať jde vypsat i z notebooku)."""
    r = []
    stake = s.vsazeno_czk / s.n if s.n else bt.STAKE_CZK
    r.append(f"\n{'═' * 78}")
    r.append(f"MONITORING — {s.n} vyhodnocených sázek "
             f"({s.od} … {s.do}), jednotka {_kc(stake, False)} Kč")
    if s.ceka:
        r.append(f"  ⏳ {s.ceka} doporučených sázek ještě čeká na výsledek")
    r.append("═" * 78)

    r.append(f"\nSKUTEČNOST")
    r.append(f"  úspěšnost      {s.uspesnost:.1%}  ({s.vyhry} výher, "
             f"{s.n - s.vyhry} proher, nejdelší série proher "
             f"{s.nejdelsi_serie_proher})")
    r.append(f"  ROI            {100 * s.roi:+.2f} %")
    r.append(f"  zisk           {_kc(s.zisk_czk)} Kč "
             f"({s.zisk_jednotek:+.1f} jednotek), vsazeno "
             f"{_kc(s.vsazeno_czk, False)} Kč")
    r.append(f"  propad teď     {s.propad_jednotek:.1f} jednotek = "
             f"{_kc(s.propad_jednotek * stake, False)} Kč")
    r.append(f"  max propad     {s.max_propad_jednotek:.1f} jednotek = "
             f"{_kc(s.max_propad_jednotek * stake, False)} Kč")
    r.append(f"  průměrný kurz  {s.prumerny_kurz:.3f}  (nulový bod "
             f"{100 / s.prumerny_kurz:.1f} % úspěšnosti)")

    r.append(f"\nOČEKÁVÁNÍ Z KROKU 5 pro {s.n} sázek — kde v něm skutečnost leží")
    r.append(f"  {'kdyby skutečné ROI bylo':26s} {'zisk 5.–95. pct':>22s} "
             f"{'percentil':>10s} {'propad p95':>11s} {'percentil':>10s}")
    for o in oc:
        lo, hi = np.percentile(o.konce, [5, 95])
        pz = o.percentil(o.konce, s.zisk_jednotek)
        pp = o.percentil(o.propady, s.max_propad_jednotek)
        r.append(f"  {o.popis:26s} {lo:+8.1f} … {hi:+8.1f} "
                 f"{pz:10.0%} {np.percentile(o.propady, 95):10.1f} "
                 f"{pp:10.0%}")
    r.append("  („percentil\" = kolik simulovaných sezón dopadlo hůř nebo "
             "stejně jako ta naše)")

    kod, veta = verdikt(s, oc, hranice)
    znak = {OK: "✅", SLEDOVAT: "⚠️", PREHODNOTIT: "🔴"}[kod]
    r.append(f"\nVERDIKT  {znak} {veta}.")

    # Rozlišovací schopnost: překrývají se scénáře natolik, že to zatím
    # nic neříká? To je poctivější než tvrdit „daří se nám".
    pz = {o.popis: o.percentil(o.konce, s.zisk_jednotek) for o in oc}
    uvnitr = [p for p in pz.values() if 0.05 < p < 0.95]
    if len(uvnitr) == len(pz):
        r.append(f"  ⚠️ Zisk {s.zisk_jednotek:+.1f} jednotek je slučitelný se "
                 f"VŠEMI třemi scénáři — po {s.n} sázkách mezi nimi tahle "
                 f"čísla ještě nerozlišují.")
        r.append("     Průkaz stojí řádově víc sázek, a čím slabší pravda, "
                 "tím dramatičtěji víc — slabší scénář potřebuje násobně "
                 "delší sérii než ten optimistický.")
    if protnuti is not None:
        r.append(f"  ⚠️ Průběžný zisk se na spodní okraj pásu dívat NESMÍ: "
                 f"i když je všechno v pořádku, protne ho někdy během sezóny "
                 f"{protnuti:.0%} cest.")
    r.append(f"\n  Hranice přehodnocení: {hranice:.0f} jednotek = "
             f"{_kc(hranice * stake, False)} Kč "
             f"(p99 scénáře „pravidlo nefunguje\" na horizontu "
             f"{HORIZONT_PREHODNOCENI} sázek).")
    r.append("  🔴 Propad NENÍ konečná ztráta a sázka se kvůli němu nemění — "
             "ani nahoru, ani dolů.")
    r.append(f"{'═' * 78}")
    return "\n".join(r)


def report(engine=None, *, season: str | None = None, sims: int = DEFAULT_SIMS,
           quiet: bool = False) -> tuple[str, Stav | None]:
    """Spočítá a (pokud ``quiet`` není) vypíše zprávu. Vrací (kód, stav)."""
    engine = engine or get_engine()
    bets = nacti(engine, season=season)
    if bets.empty:
        ceka = pd.read_sql(
            "select count(*) as n from l2.valuation_bets where settled_at is null",
            engine)["n"].iloc[0]
        txt = ("monitoring: zatím žádná vyhodnocená sázka"
               + (f" ({ceka} čeká na výsledek)" if ceka else ""))
        if not quiet:
            print(txt)
        return OK, None

    s = stav(bets, engine)
    try:
        zaklad = podklad()
    except ChybiPodklad as exc:
        # Skutečnost se vypsat dá vždycky; co bez podkladu nejde, je posoudit,
        # jestli je ten propad ještě normální. Říct to nahlas je lepší než
        # spadnout — monitoring není krok, který smí zastavit běh.
        if not quiet:
            print(f"{skutecnost_strucne(s)}\n\n⚠️  {exc}")
        return OK, s
    oc = ocekavani(s.n, sims=sims, bets_podklad=zaklad)
    hranice = hranice_prehodnoceni(sims=sims, bets_podklad=zaklad)
    protnuti = podil_protnuti_pasu(max(s.n, 20), sims=min(sims, 5_000),
                                   bets_podklad=zaklad)
    if not quiet:
        print(zprava(s, oc, hranice, protnuti=protnuti))
    kod, _ = verdikt(s, oc, hranice)
    return kod, s


def main(argv: list[str] | None = None) -> int:
    """CLI — viz docstring modulu.

    :returns: 0 vždy, pokud není ``--strict``; s ním 1 při verdiktu
        🔴 přehodnotit. Výchozí 0 je záměr: monitoring **neblokuje běh**,
        protože prohraná série není vada pipeline.
    """
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--season", help="jen jedna sezóna; výchozí všechny")
    ap.add_argument("--sims", type=int, default=DEFAULT_SIMS,
                    help=f"simulací na rozdělení (výchozí {DEFAULT_SIMS})")
    ap.add_argument("--strict", action="store_true",
                    help="exit 1, když verdikt vyjde 🔴 přehodnotit")
    args = ap.parse_args(argv)

    kod, _ = report(season=args.season, sims=args.sims)
    return 1 if (args.strict and kod == PREHODNOTIT) else 0


if __name__ == "__main__":
    sys.exit(main())
