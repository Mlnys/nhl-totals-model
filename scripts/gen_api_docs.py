#!/usr/bin/env python
"""Vygeneruje `docs/API.md` z kódu — každý modul, každá funkce, každá třída.

::

    python scripts/gen_api_docs.py            # přepíše docs/API.md
    python scripts/gen_api_docs.py --check    # exit 1, když je soubor zastaralý
    python scripts/gen_api_docs.py --stdout   # jen vypsat

🔴 **Referenční dokumentace se NEPÍŠE ručně.** Ruční kopie docstringů je přesně
ten druh duplicity, který se v tomhle projektu už třikrát tiše rozešel
(wide→long v L1 i v produkci, výběrová pravidla ve dvou noteboocích, useknuté
`poisson.pmf`). U dokumentace je to zákeřnější než u kódu: rozpor nic nespustí,
jen se podle něj někdo zařídí. Zdrojem pravdy je tedy **docstring vedle
funkce** a tenhle skript ho jen posbírá.

⚠️ **Čte se přes `ast`, nikoli importem.** Import by spustil moduly (a s nimi
připojení k databázi, `sys.path.insert`, stahování), takže by dokumentace
nešla vygenerovat bez běžící DB. `ast` čte soubor jako text.

⚠️ Aktuálnost hlídá `scripts/check_all.py` (kontrola `dokumentace`), která
volá tenhle skript s ``--check``. Bez toho by soubor zastaral první změnou
signatury a nikdo by si toho nevšiml.

Co se do výstupu nedostane
--------------------------
* `__init__.py` bez obsahu a `setup.py`
* `temp_outputs/` (zálohy, ne kód)
* `provoz/` (lokální provozní manuál a pomocné skripty mimo git)
* notebooky — ty jsou tenké volající, logika je v modulech
"""

from __future__ import annotations

import argparse
import ast
import pathlib
import re
import sys

KOREN = pathlib.Path(__file__).resolve().parent.parent
CIL = KOREN / "docs" / "API.md"

#: `provoz/` je lokální provozní manuál s pomocnými skripty, mimo git
#: (`.git/info/exclude`). Ze stejného důvodu jako `PRIVATNI` níž: dokumentace
#: by v klonu popisovala soubory, které v repozitáři nejsou. `tests/` jsou
#: v gitu, ale nejsou rozhraní — co hlídají, je u testů samotných.
VYNECHAT = {".venv", "__pycache__", "temp_outputs", ".git", ".ipynb_checkpoints",
            "provoz", "tests"}
VYNECHAT_SOUBORY = {"setup.py"}

#: Moduly privátní vrstvy — do `docs/API.md` se negenerují.
#:
#: Výběrové pravidlo a skripty, kterými se k němu došlo, nejsou součástí
#: repozitáře (viz `.gitignore`). Kdyby je dokumentace popisovala, odkazovala
#: by v klonu na moduly, které tam nejsou — a kontrola `dokumentace`
#: v `check_all.py` by padala na každém čistém klonu.
#:
#: 🔴 **Tenhle seznam a `.gitignore` se musí držet v souladu.** Rozejití se
#: pozná samo: `API.md` by začal popisovat modul, který v repozitáři není,
#: nebo by naopak zmizel modul, který v něm je — obojí kontrola `dokumentace`
#: ohlásí jako zastaralý soubor.
PRIVATNI = {
    "scripts/variant_a.py",
    "scripts/evaluate_model.py",
    "scripts/export_variant_a_bets.py",
    "scripts/staking.py",
    "scripts/season_outlook.py",
    "scripts/benchmark_vs_market.py",
    "scripts/diagnose_volume.py",
    "scripts/diagnose_volume_drift.py",
    "scripts/diagnose_threshold_windows.py",
    "scripts/diagnose_rolling_stability.py",
}

#: Pořadí a nadpisy skupin. Klíč je prefix cesty; co se netrefí, spadne
#: do „ostatní" — díky tomu nový soubor z dokumentace nevypadne.
SKUPINY = [
    ("main.py", "Vstupní bod denního běhu"),
    ("scripts/pipeline/", "Produkční pipeline (`scripts/pipeline/`)"),
    ("scripts/utils/", "Sdílené utility (`scripts/utils/`)"),
    ("scripts/migrations/", "Migrace (`scripts/migrations/`)"),
    ("scripts/", "Skripty a kontroly (`scripts/`)"),
]


def soubory() -> list[pathlib.Path]:
    """Všechny .py soubory projektu, které mají smysl dokumentovat."""
    out = []
    for p in sorted(KOREN.rglob("*.py")):
        rel = p.relative_to(KOREN)
        if set(rel.parts) & VYNECHAT or p.name in VYNECHAT_SOUBORY:
            continue
        if rel.as_posix() in PRIVATNI:
            continue
        if p.name == "__init__.py" and not p.read_text().strip():
            continue
        out.append(p)
    return out


def skupina(rel: str) -> str:
    """Do které sekce soubor patří (první trefený prefix ze `SKUPINY`)."""
    for prefix, nadpis in SKUPINY:
        if rel == prefix or rel.startswith(prefix):
            return nadpis
    return "Ostatní"


def podpis(uzel) -> str:
    """Signatura funkce jako text, včetně výchozích hodnot a návratového typu.

    ⚠️ Skládá se z AST, ne z `inspect` — modul se kvůli dokumentaci nespouští.
    """
    a = uzel.args
    kusy: list[str] = []

    def s(n) -> str:
        return ast.unparse(n) if n is not None else ""

    pozicni = a.posonlyargs + a.args
    vychozi = [None] * (len(pozicni) - len(a.defaults)) + list(a.defaults)
    for i, (arg, d) in enumerate(zip(pozicni, vychozi)):
        t = f"{arg.arg}: {s(arg.annotation)}" if arg.annotation else arg.arg
        if d is not None:
            t += f" = {s(d)}"
        kusy.append(t)
        if a.posonlyargs and i == len(a.posonlyargs) - 1:
            kusy.append("/")
    if a.vararg:
        kusy.append(f"*{a.vararg.arg}")
    elif a.kwonlyargs:
        kusy.append("*")
    for arg, d in zip(a.kwonlyargs, a.kw_defaults):
        t = f"{arg.arg}: {s(arg.annotation)}" if arg.annotation else arg.arg
        if d is not None:
            t += f" = {s(d)}"
        kusy.append(t)
    if a.kwarg:
        kusy.append(f"**{a.kwarg.arg}")

    navrat = f" -> {s(uzel.returns)}" if uzel.returns else ""
    return f"{uzel.name}({', '.join(kusy)}){navrat}"


def odsad(text: str) -> str:
    """Docstring jako blok citace, aby se neslil s okolním textem."""
    if not text:
        return "> *(bez popisu)*"
    return "\n".join("> " + r if r.strip() else ">"
                     for r in text.strip().split("\n"))


def konstanty(strom: ast.Module) -> list[tuple[str, str]]:
    """Veřejné konstanty modulu (VELKÁ_PÍSMENA) i s hodnotou."""
    out = []
    for n in strom.body:
        cil = None
        if isinstance(n, ast.Assign) and len(n.targets) == 1:
            cil = n.targets[0]
        elif isinstance(n, ast.AnnAssign):
            cil = n.target
        if not isinstance(cil, ast.Name) or not cil.id.isupper():
            continue
        try:
            hodnota = ast.unparse(n.value) if n.value is not None else ""
        except Exception:  # noqa: BLE001
            hodnota = "…"
        if len(hodnota) > 110:
            hodnota = hodnota[:107] + "…"
        out.append((cil.id, hodnota))
    return out


def modul_md(p: pathlib.Path) -> str:
    """Markdown pro jeden modul."""
    rel = p.relative_to(KOREN).as_posix()
    strom = ast.parse(p.read_text())
    r = [f"### `{rel}`", ""]

    doc = ast.get_docstring(strom)
    r += [odsad(doc), ""] if doc else ["> *(modul bez docstringu)*", ""]

    if (k := konstanty(strom)):
        r.append("**Konstanty**")
        r.append("")
        r.append("| název | hodnota |")
        r.append("|---|---|")
        for jmeno, hodnota in k:
            # Svislítko by rozbilo sloupce tabulky.
            bezpecna = hodnota.replace("|", "\\|")
            r.append(f"| `{jmeno}` | `{bezpecna}` |")
        r.append("")

    def fce(uzly, uroven: int, prefix: str = "") -> None:
        for n in uzly:
            if isinstance(n, ast.ClassDef):
                zakl = ", ".join(ast.unparse(b) for b in n.bases)
                r.append(f"{'#' * uroven} class `{n.name}"
                         f"{f'({zakl})' if zakl else ''}`")
                r.append("")
                r.append(odsad(ast.get_docstring(n)))
                r.append("")
                fce(n.body, uroven + 1, prefix=f"{n.name}.")
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                zn = " *(soukromá)*" if n.name.startswith("_") else ""
                r.append(f"{'#' * uroven} `{prefix}{podpis(n)}`{zn}")
                r.append("")
                r.append(odsad(ast.get_docstring(n)))
                r.append("")

    fce(strom.body, 4)
    return "\n".join(r)


def vygeneruj() -> str:
    """Celý `docs/API.md` jako text."""
    fs = soubory()
    pocet_f = sum(
        len([x for x in ast.walk(ast.parse(p.read_text()))
             if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))])
        for p in fs)

    r = [
        "# API — referenční dokumentace",
        "",
        "🔴 **Tenhle soubor je GENEROVANÝ. Needituj ho ručně** — přepíše se.",
        "Zdrojem pravdy je docstring vedle funkce; doplň ho tam a pusť",
        "`python scripts/gen_api_docs.py`. Aktuálnost hlídá",
        "`python scripts/check_all.py` (kontrola `dokumentace`).",
        "",
        f"Rozsah: **{len(fs)} modulů, {pocet_f} funkcí a metod**. "
        "Architekturu a tok dat popisuje [ARCHITECTURE.md](ARCHITECTURE.md).",
        "",
        "---",
        "",
        "## Obsah",
        "",
    ]

    podle_skupin: dict[str, list[pathlib.Path]] = {}
    for p in fs:
        podle_skupin.setdefault(
            skupina(p.relative_to(KOREN).as_posix()), []).append(p)
    poradi = [n for _, n in SKUPINY] + ["Ostatní"]
    poradi = list(dict.fromkeys(poradi))

    for nadpis in poradi:
        if nadpis not in podle_skupin:
            continue
        r.append(f"**{nadpis}**")
        r.append("")
        for p in podle_skupin[nadpis]:
            rel = p.relative_to(KOREN).as_posix()
            kotva = rel.replace("/", "").replace(".", "").replace("_", "")
            r.append(f"- [`{rel}`](#{kotva})")
        r.append("")

    for nadpis in poradi:
        if nadpis not in podle_skupin:
            continue
        r += ["---", "", f"## {nadpis}", ""]
        for p in podle_skupin[nadpis]:
            r += [modul_md(p), ""]

    # Bez data vygenerování: výstup smí záviset jen na kódu. S datem `--check`
    # zčervenal každý další den, i když se v kódu nic nezměnilo (13. 10. 2026),
    # a každé přegenerování měnilo v diffu patičku.
    r += ["---", "",
          "*Vygenerováno `scripts/gen_api_docs.py` z docstringů v kódu.*", ""]
    return "\n".join(r)


def zkontroluj_architekturu() -> list[str]:
    """Odkazuje `docs/ARCHITECTURE.md` jen na věci, které v kódu existují?

    Architektura se na rozdíl od `API.md` **píše ručně** — popisuje tok dat
    a rozhodnutí, což z kódu vygenerovat nejde. Tím pádem může zastarat, a to
    nejtišeji při přejmenování funkce: text dál zní rozumně, jen popisuje něco,
    co už neexistuje.

    Kontroluje se to, co jde ověřit mechanicky: každá zmíněná cesta k modulu
    a každé `modul.funkce()` nebo `Trida.metoda()`. Tvrzení o tom, **jak** data
    tečou, kontrolovat neumí — ta hlídá `scripts/check_all.py` jako celek.

    :returns: seznam nálezů (prázdný = v pořádku)
    """
    arch = KOREN / "docs" / "ARCHITECTURE.md"
    if not arch.exists():
        return [f"{arch.relative_to(KOREN)} neexistuje"]
    text = arch.read_text()
    nalezy: list[str] = []

    # 1) cesty k modulům, např. `scripts/pipeline/l0.py` nebo `utils/config.py`
    for cesta in sorted(set(re.findall(r"`([\w/]+\.py)`", text))):
        if not ((KOREN / cesta).exists() or (KOREN / "scripts" / cesta).exists()):
            nalezy.append(f"modul neexistuje: {cesta}")

    # 2) volání typu `bt.best_odds()`, `history.team_game_rows()`, `DayRun.ticket()`
    znama = jmena_v_kodu()
    for volani in sorted(set(re.findall(r"`(\w+)\.(\w+)\(\)`", text))):
        _, fn = volani
        if fn not in znama:
            nalezy.append(f"funkce neexistuje: {volani[0]}.{fn}()")
    return nalezy


def jmena_v_kodu() -> set[str]:
    """Jména všech funkcí, metod a tříd v projektu — pro kontrolu odkazů."""
    out: set[str] = set()
    for p in soubory():
        for n in ast.walk(ast.parse(p.read_text())):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                out.add(n.name)
    return out


def main(argv: list[str] | None = None) -> int:
    """CLI — viz docstring modulu.

    :returns: 0 = zapsáno / aktuální; 1 = (jen s ``--check``) soubor je
        zastaralý nebo chybí
    """
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true",
                    help="nic nezapisuje; exit 1, když je docs/API.md zastaralý")
    ap.add_argument("--stdout", action="store_true", help="vypsat na výstup")
    args = ap.parse_args(argv)

    novy = vygeneruj()

    if args.stdout:
        print(novy)
        return 0

    if args.check:
        # Architektura se kontroluje vždy — je ruční, takže zastarat může
        # i tehdy, když je API.md v pořádku.
        nalezy = zkontroluj_architekturu()
        for n in nalezy:
            print(f"🔴 docs/ARCHITECTURE.md — {n}")

        if not CIL.exists():
            print(f"🔴 {CIL.relative_to(KOREN)} neexistuje — pusť "
                  f"`python scripts/gen_api_docs.py`")
            return 1
        if nalezy:
            return 1
        if CIL.read_text() != novy:
            # Řádkový rozdíl stačí: říct, že se to rozešlo, a kde.
            stare = CIL.read_text().split("\n")
            nove = novy.split("\n")
            kde = next((i for i, (a, b) in enumerate(zip(stare, nove)) if a != b),
                       min(len(stare), len(nove)))
            print(f"🔴 {CIL.relative_to(KOREN)} je zastaralý (první rozdíl na "
                  f"řádku {kde + 1}) — pusť `python scripts/gen_api_docs.py`")
            return 1
        print(f"✅ {CIL.relative_to(KOREN)} odpovídá kódu; "
              f"docs/ARCHITECTURE.md neodkazuje na nic neexistujícího")
        return 0

    CIL.parent.mkdir(parents=True, exist_ok=True)
    CIL.write_text(novy)
    print(f"zapsáno {CIL.relative_to(KOREN)} ({novy.count(chr(10))} řádků)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
