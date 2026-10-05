"""Vstupní seznam zápasů na den (`input/input.json`) — bod A2.

Do 17. 9. 2026 se vypisoval **celý ručně**: datum, oba týmy i oba brankáře.
Tři ze čtyř údajů přitom zná NHL API a ruční opis je zbytečná příležitost
k překlepu — prohozené domácí a hosté by model nespadly, jen by mu obrátily
`is_home` a celý zápas by se spočítal špatně.

Co dělá tenhle modul
--------------------
Vygeneruje šablonu na daný hrací den s předvyplněným **vším kromě brankářů**
a brankáře nechá jako ``null``.

🔴 **Brankáři zůstávají ruční záměrně** (rozhodnuto dřív a platí to dál).
NHL API pravděpodobné brankáře před zápasem nezná; skládají se ručně z pěti
zdrojů a vybírá se nejpravděpodobnější varianta. Automatizovat se to smí nanejvýš
jako **návrh ke kontrole**, ne jako hodnota, která se použije sama.

⚠️ Nevyplněný brankář se NESMÍ prohlédnout
------------------------------------------
``opp_backup_goalie`` se počítá jako „je tohle ID jiné než hlavní brankář?".
Kdyby zůstalo ``null``, vyjde porovnání True a model dostane „chytá náhradník"
u každého zápasu — tiše a u všech stejně. Proto :func:`validate` chybějícího
brankáře hlásí jako chybu a produkční běh na něj spadne.

Dávky (rozhodnuto 5. 10. 2026)
---------------------------------
O víkendech začíná část zápasů odpoledne nebo večer našeho času, zbytek
v noci. Kdo chystá vstup na zápas v 19:00, musel by brankáře nočních zápasů
hádat zhruba 12 hodin dopředu. ``--davka casne | nocni`` proto vezme jen
zápasy jedné dávky (`filtr_davky`) a dávku zapíše do vstupu; `DayRun` ji
odtud převezme. Bez ``--davka`` je to celý den jako dřív.

Spuštění
--------
``python -m scripts.pipeline.game_input``              — nejbližší hrací den
``python -m scripts.pipeline.game_input --day 2026-09-29``
``python -m scripts.pipeline.game_input --davka casne`` — jen časné zápasy
``python -m scripts.pipeline.game_input --check``      — jen zkontroluje stávající
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from scripts.utils import nhl_api as na
from scripts.utils.config import get_setting

PROJECT_ROOT = Path(__file__).resolve().parents[2]
INPUT_PATH = PROJECT_ROOT / "input" / "input.json"
ARCHIVE_DIR = PROJECT_ROOT / "input" / "archiv_inputs"

#: Zdroje, ze kterých se skládá konsenzus o startujícím brankáři.
GOALIE_SOURCES = [
    "MoneyPuck game-level (hlavní, udává i procento)",
    "https://www.dailyfaceoff.com/starting-goalies",
    "https://www.rotowire.com/hockey/starting-goalies.php",
    "https://gamedaytweets.com/goalies",
    "https://www.nhl.com/news/nhl-lineup-projections-2025-26-season",
]


#: Dávky hracího dne. ``None`` = celý den.
DAVKY = ("casne", "nocni")

#: Hranice dávky se počítá v našem čase — podle něj se plánuje běh.
ZONA = ZoneInfo("Europe/Prague")


class MissingGoalies(RuntimeError):
    """Vstup nemá vyplněné brankáře — nesmí se s ním počítat."""


def casne_zapasy(sched: pd.DataFrame) -> pd.Series:
    """Které zápasy rozpisu patří do časné dávky.

    Časný = začátek v našem čase před hranicí ``davka.hranice`` (config)
    **v den hracího dne podle NHL** (``date_et``). Noční zápas v 01:00 SEČ
    tedy patří k témuž hracímu dni jako ten v 19:00 předchozího večera, jen
    do jiné dávky. Hranice se skládá jako místní čas a teprve pak lokalizuje,
    takže ji nepřesune ani den změny času.
    """
    hod, minuty = map(int, str(get_setting("davka.hranice")).split(":"))
    start = pd.to_datetime(sched["start_utc"], utc=True).dt.tz_convert(ZONA)
    mez = (pd.to_datetime(sched["date_et"])
           + pd.Timedelta(hours=hod, minutes=minuty)).dt.tz_localize(ZONA)
    return start < mez


def filtr_davky(sched: pd.DataFrame, davka: str | None) -> pd.DataFrame:
    """Zápasy rozpisu jedné dávky; ``None`` = celý den beze změny.

    Jediné místo, které o dávce rozhoduje — volá ho `build()` i stahování
    kurzů (`upcoming_odds.schedule`), aby vstup a kurzy nemohly vzít každý
    jiné zápasy.
    """
    if davka is None or sched.empty:
        return sched
    if davka not in DAVKY:
        raise ValueError(f"neznámá dávka {davka!r}; k dispozici: {', '.join(DAVKY)}")
    casne = casne_zapasy(sched)
    return sched[casne if davka == "casne" else ~casne].reset_index(drop=True)


def build(game_day, *, previous: dict | None = None, davka: str | None = None) -> dict:
    """Šablona vstupu pro jeden hrací den, případně jen pro jednu dávku.

    ``previous`` umožňuje přenést už vyplněné brankáře, když se šablona
    generuje na týž den znovu (například když se ráno přidal zápas).

    :raises ValueError: den nemá zápas základní části, nebo zvolená dávka
        ten den nemá žádný zápas
    """
    sched = na.fetch_day(game_day)
    if sched.empty:
        raise ValueError(f"NHL API nemá na {pd.Timestamp(game_day).date()} žádný zápas")
    sched = sched[sched["game_type"] == na.GAME_TYPE_REGULAR]
    if sched.empty:
        raise ValueError(
            f"{pd.Timestamp(game_day).date()} má jen zápasy mimo základní část "
            f"(příprava nebo playoff) — model je na ně netrénovaný, nesází se")
    vse = len(sched)
    sched = filtr_davky(sched, davka)
    if sched.empty:
        raise ValueError(
            f"{pd.Timestamp(game_day).date()} nemá v dávce {davka!r} žádný zápas "
            f"(celkem {vse}) — pusť jinou dávku, nebo bez --davka")

    znamy: dict[tuple, dict] = {}
    for g in (previous or {}).get("games", []):
        znamy[(g.get("date"), g.get("home_team"), g.get("away_team"))] = g

    games = []
    for _, g in sched.sort_values("start_utc").iterrows():
        key = (str(g["date_et"]), g["home_team"], g["away_team"])
        old = znamy.get(key, {})
        games.append({
            "date": str(g["date_et"]),
            "nhl_game_id": int(g["nhl_game_id"]),
            "home_team": g["home_team"],
            "away_team": g["away_team"],
            "home_goalie_id": old.get("home_goalie_id"),
            "away_goalie_id": old.get("away_goalie_id"),
        })
    return {"davka": davka, "games": games}


def validate(data: dict) -> None:
    """Zkontroluje, že jsou vyplnění oba brankáři u každého zápasu.

    :raises MissingGoalies: a vypíše, u kterých zápasů chybí. Bez toho by se
        ``opp_backup_goalie`` tiše nastavilo na 1 u všech zápasů.
    """
    chybi = []
    for g in data.get("games", []):
        for strana in ("home_goalie_id", "away_goalie_id"):
            if not g.get(strana):
                chybi.append(f"{g['home_team']} – {g['away_team']}: {strana}")
    if chybi:
        raise MissingGoalies(
            "ve vstupu chybí brankáři, takže se nedá počítat "
            "`opp_backup_goalie`:\n  " + "\n  ".join(chybi)
            + "\n\nDoplň je ručně. Zdroje:\n  - " + "\n  - ".join(GOALIE_SOURCES))


def load(path: Path | str = INPUT_PATH) -> dict:
    """Načte `input.json`. Bez validace — tu dělá `validate()`."""
    return json.loads(Path(path).read_text())


def write(data: dict, path: Path | str = INPUT_PATH, *, archive: bool = True) -> Path:
    """Zapíše vstup a předchozí verzi odloží do archivu.

    Archiv je tu proto, aby šlo zpětně doložit, **s jakým vstupem** se ten den
    počítalo — hlavně které brankáře jsme čekali. Dávka je v názvu souboru,
    jinak by noční vstup přepsal v archivu časný téhož dne.
    """
    path = Path(path)
    if archive and path.exists():
        ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
        stare = load(path)
        den = (stare.get("games") or [{}])[0].get("date", "neznamy")
        pripona = f"_{stare['davka']}" if stare.get("davka") else ""
        cil = ARCHIVE_DIR / f"input_{den}{pripona}.json"
        cil.write_text(json.dumps(stare, indent=2, ensure_ascii=False))
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    return path


def main(argv: list[str] | None = None) -> int:
    """CLI — vygeneruje šablonu vstupu, nebo (``--check``) ověří stávající.

    :returns: 0 = v pořádku, 1 = chybí brankáři (`MissingGoalies`)
    """
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--day", help="hrací den (YYYY-MM-DD); výchozí nejbližší")
    ap.add_argument("--davka", choices=DAVKY,
                    help="jen časné, nebo jen noční zápasy dne; výchozí celý den")
    ap.add_argument("--path", default=str(INPUT_PATH))
    ap.add_argument("--check", action="store_true",
                    help="nic negeneruje, jen zkontroluje stávající vstup")
    args = ap.parse_args(argv)

    path = Path(args.path)

    if args.check:
        data = load(path)
        try:
            validate(data)
        except MissingGoalies as exc:
            print(f"🔴 {exc}")
            return 1
        print(f"✅ {path.name}: {len(data['games'])} zápasů, brankáři vyplnění")
        return 0

    if args.day:
        day = pd.Timestamp(args.day).date()
    else:
        from scripts.pipeline import upcoming_odds as uo
        day = uo.next_game_day()
        if day is None:
            print("⚠️  V nejbližších 10 dnech nemá NHL API žádný zápas "
                  "základní části — mimo sezónu je to správná odpověď.")
            return 0

    previous = load(path) if path.exists() else None
    data = build(day, previous=previous, davka=args.davka)
    write(data, path)

    davka = f", dávka {args.davka}" if args.davka else ""
    print(f"✅ {path} — {len(data['games'])} zápasů na {day}{davka}")
    for g in data["games"]:
        stav = "✔" if g["home_goalie_id"] and g["away_goalie_id"] else "⟵ DOPLNIT BRANKÁŘE"
        print(f"   {g['home_team']} – {g['away_team']}  {stav}")
    if any(not (g["home_goalie_id"] and g["away_goalie_id"]) for g in data["games"]):
        print("\n🔴 Doplň brankáře ručně, jinak běh spadne. Zdroje:")
        for s in GOALIE_SOURCES:
            print(f"   - {s}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
