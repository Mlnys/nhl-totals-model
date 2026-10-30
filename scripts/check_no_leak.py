#!/usr/bin/env python
"""Neuniklo do repozitáře něco, co v něm být nemá?

::

    python scripts/check_no_leak.py            # co by git právě teď commitnul
    python scripts/check_no_leak.py --all      # i soubory, které git ignoruje
    python scripts/check_no_leak.py --self-test  # ověří, že kontrola umí zčervenat

🔴 **Proč to existuje: `.gitignore` je slib, a sliby se tiše rozcházejí.**
Repozitář je kostra projektu, ne jeho úplná záloha — výběrové pravidlo,
natrénovaný model a skripty, kterými se k pravidlu došlo, v něm být nesmějí.
Jenže ignorovaný soubor je **neviditelný**: chybějící řádek v `.gitignore` se
nijak neprojeví, dokud se něco nezveřejní. A commit je nevratný — co se jednou
dostane do historie, zůstane v ní i po pozdější opravě.

Proto se to nehlídá disciplínou, ale kontrolou, která se dá pustit.

Co se kontroluje
----------------
====================  ====================================================
`soubory`             není sledovaný soubor, který má být privátní?
`cisla`               nejsou ve sledovaných souborech naměřené výsledky?
`konstanty`           nejsou v kódu literály výběrového pravidla?
`proza`               nejsou hodnoty pravidla v docstringu nebo komentáři?
`cesty`               nejsou v kódu absolutní cesty z vývojářova stroje?
`vystupy`             nemají notebooky uložené výstupy (data z databáze)?
`soulad`              odpovídá `PRIVATNI` v `gen_api_docs.py` `.gitignore`?
====================  ====================================================

🔴 **Obsah se čte z INDEXU, ne z disku**, jakmile git existuje a proběhl
`git add`. Rozdíl je podstatný u notebooků: `nbstripout` je `clean` filtr,
takže výstupy zůstávají v pracovní kopii a mizí až cestou do commitu.
Kontrola se ptá na to, co by se doopravdy zveřejnilo.

⚠️ **Kontrola `cisla` schválně hledá VÝSLEDKY, ne parametry.** Hodnoty jako
kvantil nebo gólová linie se v kódu legitimně vyskytují na spoustě míst
(`GOAL_LINES`, meze grafů, testovací data), takže hledat je by znamenalo
stovky falešných poplachů — a kontrola, která pořád svítí, je kontrola,
na kterou se přestane koukat. Naměřená čísla jsou naopak nezaměnitelná:
nikdo nenapíše výsledek ROI s desetinnou čárkou omylem.

🔴 **Parametry pravidla proto hlídá `proza` podle KONTEXTU, ne podle čísla.**
Samo číslo linie nebo kvantilu je všude; prozradí ho až věta, která ho
spojí s tím, k čemu slouží („99% kvantil", „linie 9.5, OVER", „edge > 0,77").
Do 29. 10. 2026 se hledalo jen přiřazení `NAZEV = hodnota` a takové věty
v docstrinzích a komentářích notebooku prošly od prvního commitu.

🔴 **V tomhle souboru nesmí být jediné skutečné číslo** — je ve `VYJIMKY`,
takže na sebe sám nevidí. Vzory i self-test proto pracují se zjevně
smyšlenými hodnotami.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import subprocess
import sys
from pathlib import Path

KOREN = Path(__file__).resolve().parents[1]

#: Soubory, které se nikdy nesmějí ocitnout ve verzování. Glob vzory se
#: vyhodnocují proti cestě relativní ke kořeni projektu.
ZAKAZANE_SOUBORY = [
    "CLAUDE.md",
    "strategy.yaml",
    ".env",
    "model/**",
    "data/**",
    "temp_outputs/**",
    "docs_and_notes/**",
    "input/input.json",
    "input/archiv_inputs/**",
    "**/*.pkl",
    "**/feature_columns.json",
    "**/*.docx",
    "**/*:Zone.Identifier",
]

#: Naměřené výsledky, které se v repozitáři nesmějí objevit.
#:
#: Jsou to **výsledky, ne parametry** — počty sázek, ROI, meze intervalů
#: spolehlivosti a rozhodovací hranice. Každý z nich je sám o sobě informace
#: o tom, kde a jak silně je trh vychýlený.
#:
#: 🔴 Když se pravidlo nebo jeho čísla někdy změní, musí se změnit i tady.
#: Zdrojem pravdy je `strategy.yaml`, ze kterého se část vzorů odvozuje
#: automaticky (viz `vzory_z_strategy()`).
#: ⚠️ Ukázky v komentářích jsou SMYŠLENÉ. Skutečné číslo zapsané sem by
#: prošlo — tenhle soubor je ve `VYJIMKY` a kontrola na sebe nevidí.
ZAKAZANA_CISLA = [
    r"\bROI\s*[+−-]\s*\d",           # „ROI +99,99 %"
    r"[+−-]\d+[,.]\d+\s*%\s*(?:ROI|na sázku)",
    r"\bCI\s*=?\s*\[[+−-]",          # „CI [+9,99 %; +99,99 %]"
    r"\bn\s*=\s*\d{3,}\b.{0,40}ROI",
    r"\b\d+\s*jednotek?\s*=\s*\d",   # „77 jednotek = 123 456 Kč"
    r"[+−-]\d+[,.]\d+\s*p\.\s?b\.",  # „+9,99 p.b." — zpřesnění modelu
    r"\b\d[\d  ]*\d\s*Kč",      # „9 999 Kč" — konkrétní částka
]

#: Absolutní cesty a osobní údaje.
ZAKAZANE_CESTY = [
    r"/home/[a-z][a-z0-9_-]*/",
    r"C:\\Users\\",
]

#: Přípony, ve kterých se hledá text. Binární soubory se přeskakují.
TEXTOVE = {".py", ".ipynb", ".md", ".yaml", ".yml", ".json", ".txt", ".cfg", ".toml"}

#: Soubory, které smějí obsahovat cokoli — jsou to samy kontroly.
VYJIMKY = {"scripts/check_no_leak.py"}


# ══════════════════════════════════════════════════════════════════════════
# Co by git commitnul
# ══════════════════════════════════════════════════════════════════════════

def _git(*args: str) -> str | None:
    """Spustí git; vrátí výstup, nebo None když tu git/repozitář není."""
    try:
        out = subprocess.run(["git", "-C", str(KOREN), *args],
                             capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout if out.returncode == 0 else None


def sledovane_soubory(vsechno: bool = False) -> tuple[list[Path], str]:
    """Soubory, na které se kontrola dívá, a odkud se vzaly.

    Přednostně se ptáme **gitu** — jen on ví, co by se doopravdy commitlo,
    a bere v úvahu celý `.gitignore` včetně vzorů, které by se ručně
    napodobovaly špatně.

    Než repozitář vznikne, git neexistuje. Tehdy se prochází strom a použije
    se ``git check-ignore``, když je k dispozici; jinak se kontrolují všechny
    soubory a řekne se to nahlas.
    """
    if not vsechno:
        ls = _git("ls-files", "-z")
        if ls is not None:
            cesty = [p for p in ls.split("\0") if p]
            # i nové, ještě nepřidané soubory — ty by šly do prvního commitu
            st = _git("status", "--porcelain", "-z", "--untracked-files=all") or ""
            for kus in st.split("\0"):
                if kus[:2] in ("??", " M", "M ", "A ", "AM") and len(kus) > 3:
                    cesty.append(kus[3:])
            return [KOREN / c for c in sorted(set(cesty))], "git"

    vse = [p for p in KOREN.rglob("*")
           if p.is_file() and ".git" not in p.parts and ".venv" not in p.parts]
    return sorted(vse), "strom (git ještě neexistuje)"


# ══════════════════════════════════════════════════════════════════════════
# Jednotlivé kontroly
# ══════════════════════════════════════════════════════════════════════════

def kontrola_soubory(soubory: list[Path]) -> list[str]:
    """Není sledovaný soubor, který má zůstat privátní?"""
    problemy = []
    for p in soubory:
        rel = p.relative_to(KOREN).as_posix()
        for vzor in ZAKAZANE_SOUBORY:
            if p.relative_to(KOREN).match(vzor) or rel == vzor:
                problemy.append(f"{rel} — odpovídá zakázanému vzoru {vzor!r}")
                break
    return problemy


def _z_indexu(rel: str) -> str | None:
    """Obsah souboru tak, jak leží v INDEXU — tedy po git filtrech.

    🔴 Tohle není totéž co obsah na disku. `nbstripout` je `clean` filtr:
    výstupy notebooku zůstávají v pracovní kopii a mizí až cestou do indexu.
    Kontrola, která se ptá disku, by tedy hlásila poplach na něčem, co se
    nikdy nedostane do commitu — a naopak by nevšimla ničeho, co by filtr
    do indexu naopak přidal.

    Vrací None, když soubor v indexu není (ještě neproběhl `git add`, nebo
    tu git vůbec není); volající pak sáhne na disk.
    """
    try:
        out = subprocess.run(["git", "-C", str(KOREN), "show", f":{rel}"],
                             capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    try:
        return out.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _text(p: Path) -> str | None:
    """Obsah textového souboru, nebo None u binárního / nečitelného.

    Přednost má verze z indexu, protože kontrola se ptá na to, **co by se
    commitlo**, ne co je na disku. Na disk se sahá, až když soubor v indexu
    není.
    """
    if p.suffix.lower() not in TEXTOVE:
        return None
    z_indexu = _z_indexu(p.relative_to(KOREN).as_posix())
    if z_indexu is not None:
        return z_indexu
    try:
        return p.read_text(encoding="utf-8", errors="strict")
    except (OSError, UnicodeDecodeError):
        return None


def _hledej(soubory: list[Path], vzory: list[str], popis: str) -> list[str]:
    """Najde vzory v textových souborech; vrátí seznam nálezů `soubor:řádek`."""
    slozene = [re.compile(v) for v in vzory]
    problemy = []
    for p in soubory:
        rel = p.relative_to(KOREN).as_posix()
        if rel in VYJIMKY:
            continue
        t = _text(p)
        if t is None:
            continue
        for i, radek in enumerate(t.splitlines(), 1):
            for vz in slozene:
                if vz.search(radek):
                    problemy.append(f"{rel}:{i} — {popis}: {radek.strip()[:90]}")
                    break
    return problemy


def vzory_z_strategy() -> list[str]:
    """Literály výběrového pravidla odvozené ze `strategy.yaml`.

    🔴 Odvozují se **z konfigurace, ne ze zapsaného seznamu**. Kdyby se
    pravidlo změnilo a vzory zůstaly, kontrola by hlídala staré hodnoty
    a nové by propustila — tedy přesně ta tichá vada, které má bránit.

    Bez `strategy.yaml` se vrátí prázdno: v klonu bez privátní vrstvy není
    co hledat a nemá smysl to hlásit jako závadu.
    """
    pravidlo = _pravidlo()
    if not pravidlo:
        return []

    vzory = []
    for klic in ("lambda_quantile", "min_edge", "line", "lambda_min_history"):
        hodnota = pravidlo.get(klic)
        if hodnota is None:
            continue
        # Přiřazení konstanty v kódu, ne jakýkoli výskyt čísla: hledá se
        # `NECO = <hodnota>`, tedy tvar, kterým by se pravidlo zapeklo zpátky.
        vzory.append(rf"^[A-Z_]{{3,}}\s*(?::[^=]+)?=\s*{re.escape(str(hodnota))}\b")
    return vzory


def _pravidlo() -> dict | None:
    """Sekce `pravidlo` ze `strategy.yaml`, nebo None bez privátní vrstvy."""
    try:
        from scripts.utils import config as cfg
        if not cfg.has_strategy():
            return None
        return cfg.get_strategy_value("pravidlo")
    except Exception:  # noqa: BLE001 — chybějící konfigurace není závada
        return None


def _cislo(x) -> str:
    """Číslo tak, jak se píše v textu: tečka i čárka, bez okolních číslic."""
    s = f"{x:g}" if isinstance(x, float) else str(x)
    return r"(?<![\d.,])" + re.escape(s).replace(r"\.", "[.,]") + r"(?![\d])"


def vzory_prozy_ze_strategy() -> list[str]:
    """Hodnoty pravidla ve větě, která prozradí, k čemu slouží.

    Odvozují se ze `strategy.yaml` stejně jako `vzory_z_strategy()` — v tomhle
    souboru tedy žádná skutečná hodnota není. Ukázky v komentářích jsou
    smyšlené.

    ⚠️ Mezi slovem „strana" a hodnotou nesmí být uvozovka: ``strana ==
    "over"`` v obecném kódu, který obsluhuje obě strany, nic neprozrazuje.
    """
    p = _pravidlo()
    if not p:
        return []
    q, line, edge, n, side = (p.get(k) for k in (
        "lambda_quantile", "line", "min_edge", "lambda_min_history", "side"))

    vzory = []
    if q is not None:
        pct = _cislo(round(q * 100, 6))
        vzory += [
            # „99% kvantil", „pod 99 % kvantilem"
            rf"(?i){pct}\s*%\s*(?:kvantil|quantil|percentil)",
            # „kvantil 0,99", „quantile = 0.99"
            rf"(?i)(?:kvantil|quantil|percentil)\w*\W{{1,6}}(?:{_cislo(q)}|{pct}\s*%)",
            # „propustil by 77 % místo 99 %"
            rf"(?i)(?:místo|instead of)\s+{pct}\s*%",
        ]
    if line is not None:
        vzory.append(  # „linie 9.5", „linie: jen 9.5", „NA LINCE 9.5"
            rf"(?i)\b(?:linie|lince|linii|line|lines)\b[^\w\n]{{0,15}}"
            rf"(?:jen\s+|only\s+)?{_cislo(line)}")
    if side:
        s = re.escape(side)
        vzory += [
            # „strana: jen OVER"
            rf"(?i)\b(?:strana|side)\b[^\w\n\"']{{0,15}}(?:jen\s+|only\s+)?{s}\b",
            rf"(?i)\bjen\s+{s}\b",
            # „většina sázek je OVER"
            rf"\b(?:je|jsou|is|are)\s+{re.escape(side.upper())}\b",
        ]
        if line is not None:
            vzory += [  # „9.5, OVER", „OVER 9.5"
                rf"(?i){_cislo(line)}[^\n]{{0,15}}\b{s}\b",
                rf"(?i)\b{s}\b[^\n]{{0,15}}{_cislo(line)}",
            ]
    if edge is not None:
        vzory.append(  # „edge > 0,77"
            rf"(?i)edge\w*\s*(?:>|≥|>=|nad|above|over)\s*"
            rf"(?:{_cislo(edge)}|{_cislo(round(edge * 100, 6))}\s*%)")
    if n is not None:
        vzory += [  # „min. 999 zápasů s λ"
            rf"(?i)(?:min\.?|minim\w*|alespoň|aspoň|nejméně|at least)\s+"
            rf"{_cislo(n)}\s+(?:\w+\s+)?(?:zápas|games)",
            rf"(?i){_cislo(n)}\s+(?:odehraných\s+)?zápasů\s+(?:\w+\s+)?s\s+λ",
        ]
    return vzory


def _ukazky_prozy() -> tuple[list[str], list[str]]:
    """Věty pro self-test kontroly `proza`, složené za běhu ze `strategy.yaml`.

    Vrací (úniky, které musí najít, čistý kód, který najít nesmí). Bez
    `strategy.yaml` dvakrát prázdno — kontrola pak nemá co hledat.
    """
    p = _pravidlo()
    if not p:
        return [], []
    q, line, edge, n, side = (p.get(k) for k in (
        "lambda_quantile", "line", "min_edge", "lambda_min_history", "side"))
    carka = lambda x: f"{x:g}".replace(".", ",")              # noqa: E731
    uniky = [
        f"Sází se pod {round(q * 100, 6):g}% kvantilem λ.",
        f"8. krok 2: linie {line:g}, {side.upper()}, edge > {carka(edge)}",
        f"linie {line:g} · {side.upper()} · λ ≤ práh",
        f"#   strana:         jen {side.upper()}",
        f"práh potřebuje min. {n} zápasů s λ",
        f"propustil by řádově víc místo {round(q * 100, 6):g} %",
    ]
    ciste = [
        f'na_lince = m["bet_side"] == "{side}"',
        f'"model_prob": np.where(strana == "{side}",',
        f"goal_lines: [{line - 1:g}, {line:g}, {line + 1:g}]",
    ]
    return uniky, ciste


def kontrola_vystupy(soubory: list[Path]) -> list[str]:
    """Nemají notebooky uložené výstupy?

    Výstupy nesou data z databáze a dělají soubory zbytečně velké. Hlídá to
    sice `nbstripout` jako git filtr, ale ten se dá zapomenout nainstalovat —
    a tahle kontrola ho tím pádem zároveň ověřuje.

    ⚠️ Ptá se **indexu, ne disku** (viz `_z_indexu`). Notebook, který si
    někdo pustil a nechal v něm výstupy, je naprosto v pořádku, dokud je
    filtr cestou do commitu odstraní. Kontrola, která by na to hlásila
    poplach, by svítila skoro pořád — a přestalo by se na ni koukat.
    """
    problemy = []
    for p in soubory:
        if p.suffix != ".ipynb" or not p.exists():
            continue
        obsah = _text(p)
        if obsah is None:
            problemy.append(f"{p.relative_to(KOREN)} — nejde přečíst")
            continue
        try:
            nb = json.loads(obsah)
        except json.JSONDecodeError as exc:
            problemy.append(f"{p.relative_to(KOREN)} — nejde přečíst: {exc}")
            continue
        s_vystupem = sum(1 for c in nb.get("cells", []) if c.get("outputs"))
        if s_vystupem:
            problemy.append(
                f"{p.relative_to(KOREN)} — {s_vystupem} buněk má uložený výstup "
                f"i v indexu (filtr `nbstripout` neběží: pusť "
                f"`nbstripout --install` a znovu `git add`)")
    return problemy


def kontrola_soulad() -> list[str]:
    """Odpovídá `PRIVATNI` v `gen_api_docs.py` tomu, co ignoruje `.gitignore`?

    Dva seznamy téhož jsou přesně ten druh duplicity, která se tiše rozejde.
    Rozejití by se projevilo až tím, že `docs/API.md` popisuje modul, který
    v repozitáři není — tedy dokumentací, podle které se někdo zařídí.
    """
    from scripts.gen_api_docs import PRIVATNI

    ignorovane = set()
    for radek in (KOREN / ".gitignore").read_text(encoding="utf-8").splitlines():
        radek = radek.strip()
        if radek.startswith("scripts/") and radek.endswith(".py"):
            ignorovane.add(radek)

    problemy = []
    for chybi in sorted(ignorovane - PRIVATNI):
        problemy.append(f"{chybi} je v .gitignore, ale chybí v PRIVATNI "
                        f"(gen_api_docs.py) — API.md by ho popisoval")
    for chybi in sorted(PRIVATNI - ignorovane):
        problemy.append(f"{chybi} je v PRIVATNI, ale .gitignore ho neignoruje "
                        f"— commitnul by se, a dokumentaci by neměl")
    return problemy


# ══════════════════════════════════════════════════════════════════════════

def main(argv: list[str] | None = None) -> int:
    """CLI — viz docstring modulu.

    :returns: 0 = nic neuniklo, 1 = aspoň jeden nález
    """
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--all", action="store_true", dest="vsechno",
                    help="projít i soubory, které git ignoruje")
    ap.add_argument("--self-test", action="store_true", dest="self_test",
                    help="ověřit, že kontrola umí zčervenat")
    args = ap.parse_args(argv)

    if args.self_test:
        return _self_test()

    soubory, zdroj = sledovane_soubory(args.vsechno)
    print(f"kontroluje se {len(soubory)} souborů (zdroj: {zdroj})")
    if zdroj.startswith("strom"):
        print("⚠️  git tu ještě není, takže se kontrolují VŠECHNY soubory — "
              "část nálezů níž zmizí, jakmile bude `.gitignore` v platnosti.")

    sekce = [
        ("soubory", kontrola_soubory(soubory)),
        ("cisla", _hledej(soubory, ZAKAZANA_CISLA, "naměřený výsledek")),
        ("konstanty", _hledej(soubory, vzory_z_strategy(), "literál pravidla")),
        ("proza", _hledej(soubory, vzory_prozy_ze_strategy(), "pravidlo v próze")),
        ("cesty", _hledej(soubory, ZAKAZANE_CESTY, "absolutní cesta")),
        ("vystupy", kontrola_vystupy(soubory)),
        ("soulad", kontrola_soulad()),
    ]

    celkem = 0
    for jmeno, problemy in sekce:
        if problemy:
            celkem += len(problemy)
            print(f"\n🔴 {jmeno}: {len(problemy)} nálezů")
            for p in problemy[:25]:
                print(f"   {p}")
            if len(problemy) > 25:
                print(f"   … a dalších {len(problemy) - 25}")
        else:
            print(f"✅ {jmeno}")

    if celkem:
        print(f"\n🔴 CELKEM {celkem} nálezů — tohle se nesmí commitnout.")
        return 1
    print("\n✅ Nic, co by do repozitáře nepatřilo.")
    return 0


@contextlib.contextmanager
def _koren(docasny: Path):
    """Dočasně přepne kořen projektu — jen pro self-test.

    `_hledej()` hlásí cesty relativní ke `KOREN`, takže soubory v dočasném
    adresáři by jinak `relative_to()` neuměl spočítat.
    """
    global KOREN                                             # noqa: PLW0603
    puvodni, KOREN = KOREN, docasny
    try:
        yield
    finally:
        KOREN = puvodni


def _self_test() -> int:
    """Podstrčí závadné soubory a ověří, že je kontrola najde.

    🔴 Kontrola, která nikdy nesvítila červeně, ověřená není — tohle je
    tentýž princip, jakým se ověřovalo pokrytí dat i hlídač smíchaných trhů.
    """
    import tempfile

    print("SELF-TEST — kontrola musí každý případ najít\n")
    pripady = [
        # 🔴 Hodnoty ve fixturách jsou SMYŠLENÉ, a musí takové zůstat. Tenhle
        # soubor je ve `VYJIMKY`, tedy jediný, na který se kontrola nedívá —
        # skutečné číslo zapsané sem by prošlo právě tou dírou, kterou ta
        # výjimka nutně dělá.
        ("naměřený výsledek", "vysledek.md", "Výsledek: ROI +99,99 % na 999 sázkách.",
         ZAKAZANA_CISLA, "naměřený výsledek"),
        ("rozhodovací hranice", "hranice.md", "Přehodnotit nad 77 jednotek = 123 456 Kč.",
         ZAKAZANA_CISLA, "naměřený výsledek"),
        ("zpřesnění v p.b.", "featury.md", "Sada přidala +9,99 p.b. proti výchozí.",
         ZAKAZANA_CISLA, "naměřený výsledek"),
        ("částka v Kč", "sazka.md", "Na každou sázku jde 9 999 Kč.",
         ZAKAZANA_CISLA, "naměřený výsledek"),
        ("absolutní cesta", "cesta.py", 'sys.path.insert(0, "/home/nekdo/projekt")',
         ZAKAZANE_CESTY, "absolutní cesta"),
    ]

    chyby = 0
    with tempfile.TemporaryDirectory() as td:
        for popis, jmeno, obsah, vzory, label in pripady:
            p = Path(td) / jmeno
            p.write_text(obsah, encoding="utf-8")
            with _koren(Path(td)):
                nalezy = _hledej([p], vzory, label)
            if nalezy:
                print(f"  ✅ {popis}: nalezeno")
            else:
                print(f"  🔴 {popis}: NENALEZENO — kontrola by to propustila")
                chyby += 1

        # a naopak: běžný kód nesmí spouštět poplach
        p = Path(td) / "cisty.py"
        p.write_text("GOAL_LINES = (3.5, 4.5, 5.5, 6.5)\nMIXED_MARKET_ALARM = 0.05\n",
                     encoding="utf-8")
        with _koren(Path(td)):
            falesne = _hledej([p], ZAKAZANA_CISLA + ZAKAZANE_CESTY, "x")
        if falesne:
            print(f"  🔴 falešný poplach na běžném kódu: {falesne}")
            chyby += 1
        else:
            print("  ✅ běžný kód poplach nespouští")

        # pravidlo v próze — ukázky se skládají za běhu ze strategy.yaml
        uniky, ciste = _ukazky_prozy()
        if not uniky:
            print("  ⏭️  pravidlo v próze: bez strategy.yaml není co hledat")
        vzory = vzory_prozy_ze_strategy()
        for i, veta in enumerate(uniky):
            p = Path(td) / f"proza_{i}.py"
            p.write_text(veta, encoding="utf-8")
            with _koren(Path(td)):
                nalezeno = _hledej([p], vzory, "x")
            if nalezeno:
                print(f"  ✅ pravidlo v próze ({i + 1}/{len(uniky)}): nalezeno")
            else:
                print(f"  🔴 pravidlo v próze ({i + 1}/{len(uniky)}): NENALEZENO")
                chyby += 1
        if ciste:
            p = Path(td) / "proza_cisty.py"
            p.write_text("\n".join(ciste), encoding="utf-8")
            with _koren(Path(td)):
                falesne = _hledej([p], vzory, "x")
            if falesne:
                print(f"  🔴 pravidlo v próze: falešný poplach na běžném kódu: {falesne}")
                chyby += 1
            else:
                print("  ✅ pravidlo v próze: běžný kód poplach nespouští")

    print(f"\n{'🔴 self-test SELHAL' if chyby else '✅ self-test prošel'}")
    return 1 if chyby else 0


if __name__ == "__main__":
    sys.exit(main())
