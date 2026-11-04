#!/usr/bin/env python
"""Jeden vstupní bod denního běhu (bod A3).

Do 17. 9. 2026 se denní běh klikal ručně po noteboocích a **pořadí si musel
pamatovat člověk**. Pořadí přitom není kosmetika: scrape kurzů čte
`l0.game_list`, takže bez výsledků neví o včerejších zápasech, a L1 potřebuje
mít MoneyPuck i brankáře, jinak spočítá featury z kratší historie — tiše.

Dvě fáze, protože jeden krok je nutně ruční
-------------------------------------------
Pravděpodobné brankáře NHL API před zápasem nezná; skládají se z pěti zdrojů
a vybírá se nejpravděpodobnější varianta. Proto::

    python main.py priprava     # data, vyhodnocení starých sázek, šablona
                                # vstupu → pak DOPLNIT BRANKÁŘE
    python main.py sazky        # kurzy, predikce, sázkový lístek

``python main.py vse`` udělá obojí a mezi tím spadne, pokud brankáři chybí —
což je správně, protože bez nich by ``opp_backup_goalie`` vyšlo 1 u všech
zápasů a nic by to neohlásilo.

Dva běhy za den: časné a noční zápasy
-------------------------------------
O víkendech začíná část zápasů odpoledne nebo večer našeho času. Aby se
brankáři nočních zápasů nehádali půl dne dopředu, dá se den rozdělit
(rozhodnuto 5. 10. 2026)::

    python main.py --only kurzy --davka casne    # odpoledne
    python main.py priprava --davka casne        # data + vstup jen časných
    python main.py sazky                         # dávku si přečte ze vstupu
    python main.py --only kurzy --davka nocni    # večer
    python main.py --only vstup --davka nocni    # vstup jen nočních zápasů
    python main.py sazky

``priprava`` se pouští jednou denně; mezi dávkami se nic nedohání. Bez
``--davka`` je všechno jako dřív, tedy celý den najednou.

Notebooky vedle produkce
------------------------
🟢 **Od 17. 9. 2026 volá tenhle skript výhradně moduly `scripts/pipeline/`.**
Žádný ``nbconvert``, žádné spouštění notebooků.

Notebooky ve `scripts/prototypes/` zůstávají **prototypy**: každý má jednu
buňku na krok a volá **tytéž funkce**. Slouží ke zkoušení úprav a k prohlížení
mezivýsledků; produkce běží odsud. Nezáleží tedy, odkud se běh pustí.

⚠️ „1:1" znamená **táž volaná funkce**, ne dvě kopie téhož kódu. Kopie se
rozejde a nic to neohlásí — v tomhle projektu už třikrát. Hlídá to
`scripts/check_production_v1.py`, který notebooky rozebere a zařve, když
v nich najde logiku.
"""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

PROJECT_ROOT = Path(__file__).resolve().parent


def krok_vysledky() -> None:
    """Výsledky odehraných zápasů → `l0.game_list`.

    NHL API řekne, které zápasy patří do základní části, kdy byly a jak
    dopadly; BetExplorer čistou cestou dodá jen `betexplorer_match_id`.
    **Musí být první** — všechno ostatní na tom stojí.
    """
    from scripts.pipeline import l0
    l0.vysledky()


def krok_moneypuck() -> None:
    """MoneyPuck → `l0.game_advanced_stats` (bod A4).

    Stažení je podmíněné přes ``If-Modified-Since``: když se zdroj nezměnil,
    přijde 304 a nula bajtů (0,3 s). Volat se tedy smí při každém běhu.

    ⚠️ **Proč to tu je:** 4. 9. 2026 ležel na disku výtisk o dva měsíce starší
    než zdroj a nikdo o tom nevěděl. Stahování bylo ověřené, ale v denním
    běhu nikdy neběželo — a to je přesně ten rozdíl, který tenhle skript maže.
    """
    from scripts.pipeline import l0
    l0.moneypuck()


def krok_brankari() -> None:
    """Odchytané zápasy brankářů → `l0.goalie_tracker`.

    Pozor, tohle je **historie** (kdo skutečně chytal), ne predikce na dnešek.
    Hlavní brankář se z ní počítá k datu zápasu (`gl.main_goalie_at`).
    """
    from scripts.pipeline import l0
    l0.brankari()


def krok_kurzy_historie() -> None:
    """Kurzy odehraných zápasů → `l0.bet_course_bookmaker`.

    ⚠️ **Do denního běhu tenhle krok nepatří** a je proto vypnutý.
    Rozhodnuto 2. 9. 2026: kurzy odehraných zápasů jsou výhradně vstup pro
    budoucí backtesty, takže stačí čtvrtletně. Denní režim stahuje každý
    zápas 3,0× za sezónu místo jednou. Pouští se ručně:
    ``python main.py --only kurzy-historie``.
    """
    from scripts.pipeline import l0
    l0.kurzy_historie()


def krok_kurzy(davka: str | None = None) -> None:
    """Kurzy nejbližšího hracího dne → `l0.odds_upcoming`, bez predikce.

    S ``davka`` jen zápasy jedné dávky (časné / noční), jinak celý den.

    Den určuje NHL API (`uo.next_game_day()`), tedy stejně jako šablonu
    vstupu v kroku `vstup`. Zapisuje se jen změna proti poslednímu snímku,
    takže opakované spuštění téhož dne nic nepřepíše.

    ⚠️ **Do denních fází nepatří** a pouští se ručně:
    ``python main.py --only kurzy``. Fáze `sazky` si kurzy stahuje sama —
    jen když tenhle krok neproběhl v posledních
    ``oddsportal.snimek_platnost_min`` minutách; jinak vezme jeho snímek
    (`uo.cerstvy_snimek`).
    Tenhle krok je pro dny, kdy se nesází, a pro případ, že featury
    spadnou: snímek cen se zpětně stáhnout nedá, takže nesmí záviset na
    tom, jestli prošla predikce.

    🔴 **Selže, když NHL API na den (dávku) zápasy má a nestáhne se kurz
    ani jednoho.** Do 10. 10. 2026 skončil ✅ i ve chvíli, kdy OddsPortal
    nevypisoval nic, a tiché „nabízí 0 zápasů" vypadalo jako úspěch.
    Chybí-li kurzy jen u části zápasů (např. už začaly), zůstává u varování.

    Od 4. 11. 2026 zápasy, ke kterým OddsPortal nic nestáhl (i když spadl
    celý), a které ještě nezačaly, dohledá **záloha z BetExploreru**
    (`uo.scrape`, vypínač ``oddsportal.zaloha_betexplorer``). Krok tedy selže
    jen tehdy, když nedodá kurzy ani jeden ze zdrojů.
    """
    from scripts.pipeline import upcoming_odds as uo
    day = uo.next_game_day()
    if day is None:
        print("⚠️  V nejbližších 10 dnech nemá NHL API žádný zápas základní "
              "části — mimo sezónu je to správná odpověď.")
        return
    best = uo.fetch(game_day=day, davka=davka)
    if best.empty and not uo.schedule(day, davka).empty:
        v_davce = f", dávka {davka}" if davka else ""
        raise RuntimeError(f"na {day}{v_davce} se nestáhl kurz ani jednoho "
                           f"zápasu — důvod je ve výpisu výš; zkusit znovu později")


def krok_l1() -> None:
    """Featury nad historií → `l1.games_features`.

    Počítá **jednu sezónu na běh** — rolling okna se přes hranici sezóny
    nepřenášejí. Sezónu bere z `scripts.pipeline.season.current_season()`.
    """
    from scripts.pipeline import l1_features
    from scripts.pipeline.season import current_season
    l1_features.run(current_season())


def krok_vyhodnoceni() -> None:
    """Doplní výsledek a zisk k dřív doporučeným sázkám (bod B1).

    Sázka se zapisuje v den, kdy se doporučí — bez výsledku, ten tehdy
    neexistuje. Tenhle krok ji dopočítá, jakmile je zápas v `l1.games_features`.
    Proto **až po** kroku `l1`.

    🔴 Vyhodnocuje se v **základní hrací době** (`total_goals` z L1, tedy
    60 minut). Total včetně prodloužení by ROI srazil na zlomek.
    """
    from scripts.pipeline import settlement
    settlement.vyhodnot()


def krok_monitoring() -> None:
    """Sedí skutečnost na to, co krok 5 předpověděl? (bod T1)

    Až **po** kroku `vyhodnoceni`, aby se počítalo i s dnešními výsledky.

    ⚠️ **Nic nezastavuje.** Na rozdíl od `kontrola` tenhle krok neříká, že
    jsou data špatně — říká, jak si vedeme, a to je informace, ne závada.
    Rozhodnutí „přehodnotit" patří člověku; kód ho jen umí doložit číslem.

    🔴 Smysl je jediný: bez očekávaného rozdělení je „prohráváme"
    nerozlišitelné od „tohle je normální výkyv". Při rozptylu jedné sázky a
    nulovém bodě na 62,9 % úspěšnosti je druhá možnost ta pravděpodobnější.
    """
    from scripts.pipeline import monitoring
    monitoring.report()


def krok_kontrola() -> None:
    """Má databáze pro běžící sezónu skutečně všechno? (bod B2)

    Pouští se **na konci přípravy**, tedy po doplnění dat a ještě před tím,
    než se ručně dohledávají brankáři. Když data nejsou úplná, nemá smysl
    do vstupu investovat práci — a hlavně se nemá sázet: λ práh se počítá
    z odehraných zápasů sezóny, takže chybějící zápasy ho tiše posunou.

    🔴 **Selhání tady zastaví celý běh.** Je to záměr: nesázet je levnější
    než sázet podle prahu z neúplné historie.
    """
    from scripts import check_coverage
    rc = check_coverage.main(["--strict"])
    if rc:
        raise RuntimeError(
            "pokrytí dat není úplné — dohnat chybějící zápasy a pustit znovu "
            "(detaily viz výpis výš; jednotlivý krok jde pustit `--only …`)")


def krok_vstup(davka: str | None = None) -> None:
    """Šablona `input/input.json` na nejbližší hrací den z NHL API.

    Předvyplní všechno kromě brankářů. Ty zůstávají ruční záměrně.
    S ``davka`` jen zápasy jedné dávky; dávka se zapíše do vstupu.
    """
    from scripts.pipeline import game_input
    rc = game_input.main(["--davka", davka] if davka else [])
    if rc:
        raise RuntimeError("šablona vstupu se nepodařila (viz výpis výš)")


def krok_sazky(*, write_db: bool = True, quiet: bool = False,
               davka: str | None = None) -> None:
    """Kurzy, predikce a výběr sázek — varianta A.

    Tohle je **týž kód**, jaký volá `v1_L2_production_prediction.ipynb`.
    Dávku bere ze vstupu; ``davka`` ji jen ověří.
    """
    from scripts.pipeline.l2_production import DayRun
    run = DayRun(quiet=quiet, davka=davka)
    run.run(write_db=write_db)


@dataclass
class Krok:
    """Jeden krok denního běhu.

    :param jmeno: identifikátor pro ``--only``
    :param popis: co krok dělá, vypisuje se do hlavičky
    :param fn: funkce bez argumentů; výjimka = selhání kroku
    :param faze: ``priprava`` | ``sazky`` | ``rucne`` (mimo denní běh)
    """

    jmeno: str
    popis: str
    fn: Callable[[], None]
    faze: str          # "priprava" | "sazky" | "rucne"


KROKY: list[Krok] = [
    Krok("vysledky", "výsledky odehraných zápasů → l0.game_list",
         krok_vysledky, "priprava"),
    Krok("moneypuck", "pokročilé statistiky → l0.game_advanced_stats",
         krok_moneypuck, "priprava"),
    Krok("brankari", "odchytané zápasy → l0.goalie_tracker",
         krok_brankari, "priprava"),
    Krok("l1", "featury nad historií → l1.games_features",
         krok_l1, "priprava"),
    Krok("vyhodnoceni", "doplnit výsledek a zisk k dřívějším sázkám",
         krok_vyhodnoceni, "priprava"),
    Krok("monitoring", "sedí propad a zisk na očekávání z kroku 5?",
         krok_monitoring, "priprava"),
    Krok("kontrola", "pokrytí dat proti NHL API — nic nechybí?",
         krok_kontrola, "priprava"),
    Krok("vstup", "šablona input.json z NHL API (brankáři ručně!)",
         krok_vstup, "priprava"),
    Krok("sazky", "kurzy + predikce + sázkový lístek",
         krok_sazky, "sazky"),
    Krok("kurzy", "kurzy nejbližšího hracího dne → l0.odds_upcoming (bez predikce)",
         krok_kurzy, "rucne"),
    Krok("kurzy-historie", "kurzy odehraných zápasů (ČTVRTLETNĚ, ne denně)",
         krok_kurzy_historie, "rucne"),
]

KROKY_PODLE_JMENA = {k.jmeno: k for k in KROKY}


def spust(kroky: list[Krok], *, dry_run: bool = False) -> int:
    """Pustí kroky za sebou a vrátí 0 / 1.

    🔴 **Při selhání kroku se další NESPOUŠTĚJÍ.** Pořadí není kosmetika —
    scrape kurzů čte `l0.game_list`, L1 potřebuje MoneyPuck i brankáře.
    Krok, který staví na neúplných datech, by chybu neohlásil, jen tiše
    spočítal něco jiného.

    ⚠️ Opak `scripts/check_all.py`, kde se po selhání pokračuje — tam jde
    o zjištění stavu, tady o výrobu dat.

    :param dry_run: jen vypsat pořadí, nic nespouštět
    """
    for i, k in enumerate(kroky, 1):
        hlavicka = f"[{i}/{len(kroky)}] {k.jmeno} — {k.popis}"
        print(f"\n{'═' * 74}\n{hlavicka}\n{'═' * 74}")
        if dry_run:
            continue
        t0 = time.time()
        try:
            k.fn()
        except Exception as exc:  # noqa: BLE001
            print(f"\n🔴 krok `{k.jmeno}` selhal po {time.time() - t0:.0f} s: "
                  f"{type(exc).__name__}: {exc}")
            print(f"   Další kroky se NESPOUŠTĚJÍ — stavěly by na neúplných datech.")
            return 1
        print(f"✅ {k.jmeno} hotovo za {time.time() - t0:.0f} s")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Vstupní bod denního běhu — viz docstring modulu.

    :returns: 0 = prošlo, 1 = některý krok selhal
    """
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("faze", nargs="?", default="vse",
                    choices=["priprava", "sazky", "vse"],
                    help="priprava = data a vstup; sazky = predikce a lístek")
    ap.add_argument("--only", metavar="KROK",
                    help=f"jen jeden krok: {', '.join(KROKY_PODLE_JMENA)}")
    ap.add_argument("--dry-run", action="store_true",
                    help="jen vypíše, co by se spustilo")
    ap.add_argument("--no-db", action="store_true",
                    help="nezapisovat výsledky do l2")
    ap.add_argument("--davka", choices=["casne", "nocni"],
                    help="jen časné, nebo jen noční zápasy dne (kroky vstup, "
                         "kurzy; sazky ji ověří proti vstupu)")
    args = ap.parse_args(argv)

    if args.davka:
        KROKY_PODLE_JMENA["vstup"].fn = lambda: krok_vstup(davka=args.davka)
        KROKY_PODLE_JMENA["kurzy"].fn = lambda: krok_kurzy(davka=args.davka)
    if args.no_db or args.davka:
        KROKY_PODLE_JMENA["sazky"].fn = lambda: krok_sazky(
            write_db=not args.no_db, davka=args.davka)

    if args.only:
        if args.only not in KROKY_PODLE_JMENA:
            ap.error(f"neznámý krok {args.only!r}; "
                     f"k dispozici: {', '.join(KROKY_PODLE_JMENA)}")
        return spust([KROKY_PODLE_JMENA[args.only]], dry_run=args.dry_run)

    faze = {"priprava": ["priprava"], "sazky": ["sazky"],
            "vse": ["priprava", "sazky"]}[args.faze]
    vybrane = [k for k in KROKY if k.faze in faze]

    rc = spust(vybrane, dry_run=args.dry_run)
    if rc == 0 and args.faze == "priprava":
        print("\n🔴 DOPLŇ BRANKÁŘE do input/input.json, pak spusť "
              "`python main.py sazky`.")
        print("   Kontrola: `python -m scripts.pipeline.game_input --check`")
    return rc


if __name__ == "__main__":
    sys.exit(main())
