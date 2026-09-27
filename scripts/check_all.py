#!/usr/bin/env python
"""Jeden příkaz na všechny kontroly, jeden návratový kód (bod T2, zbytek B2).

Do 19. 9. 2026 se kontroly pouštěly každá zvlášť a člověk si musel pamatovat,
které existují. Tady jsou pohromadě::

    python scripts/check_all.py            # všechno, ~30 s
    python scripts/check_all.py --offline  # bez kontrol, které chodí na síť
    python scripts/check_all.py --only pravidlo
    python scripts/check_all.py --list

🔴 **Při selhání se NEPŘESTÁVÁ.** To je hlavní rozdíl proti `main.py`, a je
záměrný: `main.py` staví krok na kroku, takže po chybě by další počítaly
z neúplných dat. Tady jde o zjištění stavu — a kdo pustí sadu kontrol, chce
vědět, co všechno je rozbité, ne co se rozbilo první. Návratový kód je 1,
když selhala **aspoň jedna**.

Co se kontroluje a proti čemu
-----------------------------
====================  ====================================================
`pokryti`             chybí pro běžící sezónu nějaký zápas? (proti NHL API)
`trhy`                nemíchají se v kurzech dva různé trhy? (overround < 1)
`produkce`            počítá produkce totéž co L1 a co backtest? je notebook
                      pořád jen tenký volající?
`pravidlo`            dá pravidlo pořád zapsané číslo a shodne se
                      `betting.py` se zmrazenou definicí řádek po řádku?
`dokumentace`         odpovídá `docs/API.md` docstringům v kódu?
`leak`                neuniklo do verzování něco, co v něm být nemá?
`stara-cesta`         nerozbila se přidáním nového pravidla původní cesta?
====================  ====================================================

⏭️ **Kontroly `pravidlo` a `stara-cesta` potřebují privátní vrstvu** (zmrazenou
definici pravidla, která se nesdílí). V klonu bez ní se **přeskočí** — vypíšou
se jako ⏭️ a exit kód to neovlivní. Je to tentýž vzor jako ``--offline``:
„tohle tady nejde ověřit" je legitimní stav, jen se nesmí tvářit jako
„ověřeno".

⚠️ **Monitoring sázek tu schválně NENÍ** (`scripts/pipeline/monitoring.py`).
Kontroly odpovídají na „počítá se to správně"; monitoring na „jak si vedeme".
První je vada, druhé je výsledek — a prohraná série není důvod, aby něco
svítilo červeně.

⚠️ **Celá sada trvá ~30 sekund**, takže se nevyplatí ji dělit na „rychlou"
a „pomalou" — obě regresní kontroly modelu proběhnou za 1–2 s (Poisson GLM
nad 8 tisíci řádky je levný; drahé je načtení dat z DB, ne fit). Jediné, co
stojí čas, je `pokryti` (~20 s), a to proto, že chodí na **síť**: NHL API
a hlavička MoneyPucku. Proto se dělí podle sítě, ne podle času —
``--offline`` je tam na běh bez připojení, ne na zrychlení.

⚠️ Naměřené časy (19. 9. 2026): pokryti 21 s, trhy 1 s, produkce 2 s,
dokumentace <1 s, pravidlo 2 s, stara-cesta 1 s.
"""

from __future__ import annotations

import argparse
import importlib
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

#: Návratový kód „kontrola se v téhle instalaci pustit nedá". Není to 0 ani 1:
#: „neproběhlo" je třetí stav a slučovat ho s „prošlo" by znamenalo tvrdit
#: něco, co se neověřilo.
PRESKOCENO = -1


class ChybiPrivatniVrstva(RuntimeError):
    """Kontrola potřebuje něco, co není součástí repozitáře.

    Výběrové pravidlo a skripty, které ho hledaly, se nesdílejí — viz
    `strategy.example.yaml`. Kontroly, které na nich stojí, se proto
    v čistém klonu **přeskočí**, nespadnou.

    Je to tentýž vzor jako ``--offline`` u kontrol chodících na síť:
    „tohle tady nejde ověřit" je legitimní stav, jen se nesmí tvářit
    jako „ověřeno".
    """


def _privatni(modul: str, co: str):
    """Naimportuje modul z privátní vrstvy, nebo srozumitelně vysvětlí, že chybí."""
    try:
        return importlib.import_module(modul)
    except ImportError as exc:
        raise ChybiPrivatniVrstva(
            f"{co} ({modul}) není v téhle instalaci — kontrola se nedá pustit"
        ) from exc


# ══════════════════════════════════════════════════════════════════════════
# Jednotlivé kontroly — každá vrací 0 (sedí) nebo 1 (nesedí)
# ══════════════════════════════════════════════════════════════════════════

def kontrola_pokryti() -> int:
    """Pokrytí dat proti NHL API — rozdílem množin NHL ID."""
    from scripts import check_coverage
    return check_coverage.main(["--strict"])


def kontrola_trhy() -> int:
    """Nemíchají se v uložených kurzech dva různé trhy?

    Podíl dvojic (zápas, linie), kde má **nejlepší** kurz overround pod 1 —
    v jednom trhu nemožné. Přesně tímhle se 7. 9. 2026 usvědčilo Betano,
    které v 2023/24 kotovalo trh včetně prodloužení; bez vyřazení by
    kritérium go/no-go vyšlo falešně splněné.

    ⚠️ Kontaminované Betano se **nevyřazuje** — právě na něm se ověřuje, že
    kontrola pořád svítí. Pokud by přestala, neochrání nás ani příště.
    """
    import pandas as pd

    from scripts.utils import betting as bt
    from scripts.utils.config import get_engine
    from scripts.utils.evaluation import CONTAMINATED

    books = pd.read_sql(
        "select season, betexplorer_match_id, goal_line, bookmaker, "
        "over, under from l0.bet_course_bookmaker", get_engine())
    if books.empty:
        print("   l0.bet_course_bookmaker je prázdná — není co kontrolovat")
        return 0

    zname = {(s, b) for s, b in CONTAMINATED}
    tab = bt.mixed_market_check(books)
    spatne = 0
    print(f"   {'sezóna':12s} {'dvojic':>8s} {'overround<1':>12s} {'podíl':>8s}")
    for _, r in tab.iterrows():
        znamy = any(s == r["season"] for s, _ in zname)
        if r["poplach"]:
            znak, popis = ("⚠️", "znám, filtruje CONTAMINATED") if znamy \
                else ("🔴", "NOVÝ POPLACH")
            spatne += not znamy
        else:
            znak, popis = "✅", ""
        print(f"{znak} {r['season']:12s} {r['n']:8d} {r['pod_1']:12d} "
              f"{r['podil']:7.2%}  {popis}")

    # Známý případ musí pořád svítit — kontrola, která nikdy nesvítí, nechrání.
    for s, b in CONTAMINATED:
        radek = tab[tab["season"] == s]
        if not radek.empty and not bool(radek["poplach"].iloc[0]):
            print(f"🔴 {s} / {b} je zapsané jako kontaminované, ale kontrola "
                  f"mlčí — buď se změnila data, nebo přestala fungovat")
            spatne += 1

    if spatne:
        print("🔴 nový poplach: zjistit sázkovku přes bt.bookmaker_line_bias() "
              "a rozhodnout, ne to jen přidat do CONTAMINATED")
    return 1 if spatne else 0


def kontrola_dokumentace() -> int:
    """Odpovídá `docs/API.md` tomu, co je v kódu?

    Referenční dokumentace se generuje z docstringů
    (`scripts/gen_api_docs.py`). Bez téhle kontroly by zastarala první
    změnou signatury a **nikdo by si toho nevšiml** — u dokumentace je to
    zákeřnější než u kódu: rozpor nic nespustí, jen se podle něj někdo
    zařídí.
    """
    from scripts import gen_api_docs
    return gen_api_docs.main(["--check"])


def kontrola_produkce() -> int:
    """Produkce = L1, produkční práh = backtestový, notebooky jsou tenké."""
    from scripts import check_production_v1
    return check_production_v1.main([])


def kontrola_pravidlo() -> int:
    """Zmrazená definice pravidla dá zapsané číslo a shodne se s `betting.py`.

    :raises ChybiPrivatniVrstva: když zmrazená definice není v téhle instalaci
    """
    variant_a = _privatni("scripts.variant_a", "zmrazená definice pravidla")
    return variant_a.main([])


def kontrola_leak() -> int:
    """Neuniklo do verzování něco, co v něm být nemá?"""
    from scripts import check_no_leak
    return check_no_leak.main([])


def kontrola_stara_cesta() -> int:
    """Původní cesta výpočtu se přidáním nového pravidla nerozbila.

    :raises ChybiPrivatniVrstva: když vyhodnocovací skript není k dispozici
    """
    evaluate_model = _privatni("scripts.evaluate_model",
                               "vyhodnocení původní cesty")
    return evaluate_model.main([])


# ══════════════════════════════════════════════════════════════════════════

@dataclass
class Kontrola:
    """Jedna kontrola.

    :param jmeno: identifikátor pro ``--only``
    :param popis: co ověří
    :param fn: funkce bez argumentů vracející 0 (sedí) / 1 (nesedí);
        výjimka se počítá jako selhání a sadu nepřeruší
    :param sit: chodí na cizí server? (vynechává se s ``--offline``)
    :param blokuje: je její selhání důvod NESÁZET? Zastaralá dokumentace
        není — a tvrdit to by znamenalo naučit se ta varování přehlížet.
    """

    jmeno: str
    popis: str
    fn: Callable[[], int]
    sit: bool             # True = chodí na cizí server, bez připojení spadne
    blokuje: bool = True  # False = vada v dokumentaci, ne ve výpočtu


KONTROLY: list[Kontrola] = [
    Kontrola("pokryti", "pokrytí dat proti NHL API — nechybí zápas?",
             kontrola_pokryti, True),
    Kontrola("trhy", "nemíchají se v kurzech dva různé trhy?",
             kontrola_trhy, False),
    Kontrola("produkce", "produkce = L1, práh = backtest, notebooky tenké",
             kontrola_produkce, False),
    Kontrola("dokumentace", "docs/API.md odpovídá docstringům v kódu",
             kontrola_dokumentace, False, blokuje=False),
    # ⚠️ `blokuje=False`: únik do verzování je vážná věc, ale **se sázením
    # nesouvisí**. Tvrdit „nesázet, dokud to nesedí" by bylo věcně špatně —
    # a naučilo by to ta varování přehlížet. Řeší se před commitem, ne před
    # sázkou. Tentýž důvod jako u kontroly `dokumentace`.
    Kontrola("leak", "neuniklo do verzování něco privátního?",
             kontrola_leak, False, blokuje=False),
    Kontrola("pravidlo", "pravidlo dá zapsané číslo a shodne se s betting.py",
             kontrola_pravidlo, False),
    Kontrola("stara-cesta", "původní cesta výpočtu se nerozbila",
             kontrola_stara_cesta, False),
]

PODLE_JMENA = {k.jmeno: k for k in KONTROLY}


def spust(kontroly: list[Kontrola]) -> int:
    """Pustí **všechny** kontroly, vytiskne shrnutí a vrátí 0 / 1.

    🔴 **Selhání sadu nepřeruší** — opak `main.py`. Kdo pustí kontroly, chce
    vědět, co všechno je rozbité, ne co se rozbilo první.
    """
    vysledky: list[tuple[Kontrola, int, float, str]] = []
    for i, k in enumerate(kontroly, 1):
        print(f"\n{'═' * 74}\n[{i}/{len(kontroly)}] {k.jmeno} — {k.popis}\n"
              f"{'═' * 74}")
        t0 = time.time()
        try:
            rc = k.fn()
            chyba = ""
        except ChybiPrivatniVrstva as exc:
            rc, chyba = PRESKOCENO, str(exc)
            print(f"⏭️  přeskočeno: {chyba}")
        except Exception as exc:  # noqa: BLE001
            # 🔴 Výjimka je taky selhání kontroly, ne důvod skončit celou
            # sadu — zbylé kontroly můžou najít další věci.
            rc, chyba = 2, f"{type(exc).__name__}: {exc}"
            print(f"🔴 kontrola spadla: {chyba}")
        vysledky.append((k, rc, time.time() - t0, chyba))

    print(f"\n{'═' * 74}\nSHRNUTÍ\n{'═' * 74}")
    for k, rc, t, chyba in vysledky:
        znak = {0: "✅", 1: "🔴", PRESKOCENO: "⏭️"}.get(rc, "💥")
        print(f"  {znak} {k.jmeno:14s} {t:6.0f} s  {k.popis}"
              + (f"\n       {chyba}" if chyba else ""))

    preskocene = [k for k, rc, _, _ in vysledky if rc == PRESKOCENO]
    spatne = [k for k, rc, _, _ in vysledky if rc not in (0, PRESKOCENO)]
    celkem = sum(t for _, _, t, _ in vysledky)

    if preskocene:
        print(f"\n⏭️  Přeskočeno: {', '.join(k.jmeno for k in preskocene)} — "
              "tyhle kontroly potřebují privátní vrstvu s pravidlem, která "
              "není součástí repozitáře.")

    if spatne:
        jmena = ", ".join(k.jmeno for k in spatne)
        print(f"\n🔴 SELHALO: {jmena} ({celkem:.0f} s)")
        if any(k.blokuje for k in spatne):
            print("   🔴 **Nesázet, dokud to nesedí** — selhala kontrola "
                  "výpočtu nebo dat.")
        else:
            print("   Sázení to nebrání — vada není ve výpočtu ani v datech. "
                  "Opravit se to ale má.")
        return 1

    n = len(vysledky) - len(preskocene)
    slovo = "kontrola prošla" if n == 1 else ("kontroly prošly" if n < 5
                                              else "kontrol prošlo")
    print(f"\n✅ {n} {slovo} ({celkem:.0f} s).")
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI — viz docstring modulu.

    :returns: 0 = všechny kontroly prošly, 1 = aspoň jedna selhala
    """
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", metavar="JMENO",
                    help=f"jen jedna kontrola: {', '.join(PODLE_JMENA)}")
    ap.add_argument("--offline", action="store_true",
                    help="vynechat kontroly, které chodí na cizí server")
    ap.add_argument("--list", action="store_true", dest="vypis",
                    help="jen vypsat, co existuje")
    args = ap.parse_args(argv)

    if args.vypis:
        print(f"{'jméno':14s} {'síť':>5s}  popis")
        for k in KONTROLY:
            print(f"{k.jmeno:14s} {'ano' if k.sit else '—':>5s}  {k.popis}")
        return 0

    if args.only:
        if args.only not in PODLE_JMENA:
            ap.error(f"neznámá kontrola {args.only!r}; "
                     f"k dispozici: {', '.join(PODLE_JMENA)}")
        return spust([PODLE_JMENA[args.only]])

    vybrane = [k for k in KONTROLY if not (args.offline and k.sit)]
    if args.offline:
        print("⚠️ --offline: vynechávám kontroly chodící na síť "
              f"({', '.join(k.jmeno for k in KONTROLY if k.sit)}). "
              "🔴 Před sázením je pustit — chybějící zápas tiše posune práh λ.")
    return spust(vybrane)


if __name__ == "__main__":
    sys.exit(main())
