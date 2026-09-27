"""Migrace 0001 — stabilní klíč pro tabulky z BetExploreru.

Co dělá
-------
Přepíše hodnoty primárních klíčů v obou tabulkách plněných z BetExploreru:

===================  ==============================  ==================
tabulka              staré ID                        nové ID
===================  ==============================  ==================
``l0.game_list``     ``2025/2026_1178_2026-04-05``   ``YumNlaCt``
``l0.bet_course``    ``2024/2025_2_2024-10-04_9.5``  ``rUmt2CfP_9.5``
===================  ==============================  ==================

Nové ID je osmiznakový kód z URL zápasu na BetExploreru, který je trvalý.
Staré se skládalo jako ``{sezóna}_{pořadí}_{datum}``, kde ``pořadí`` bylo pořadí
v rámci **stažené dávky** — takže každý částečný scrape vyrobil jiný klíč,
``ON CONFLICT`` neměl co najít a upsert vložil duplicity místo aktualizace.

Zároveň opraví ``l0.game_list.date`` u zápasů, kde Selenium kvůli časové zóně
prohlížeče uložilo datum o den později, než ukazuje zdrojová stránka.

Co nedělá
---------
**Nepřidává žádný sloupec a nemění schéma.** Párování na oficiální NHL ID
(MoneyPuck, NHL API) zůstává úkolem vrstvy L1 — L0 má být věrným zrcadlem
zdroje. Funkce pro to párování je `scripts.utils.betexplorer.map_to_nhl_ids()`.

Spuštění
--------
``python -m scripts.migrations.0001_betexplorer_match_id --dry-run`` vypíše, co
by se stalo, a nic nezapíše. Bez ``--dry-run`` migruje. Skript je idempotentní —
opakované spuštění na už zmigrované databázi neudělá nic.
"""

from __future__ import annotations

import argparse
import re
import sys

import pandas as pd
from sqlalchemy import text

from scripts.utils import betexplorer as bx
from scripts.utils.config import get_engine
from scripts.utils.dates import normalize_date

#: Sezóny, které jsou v databázi.
SEASONS = (2021, 2022, 2023, 2024, 2025)

#: O kolik dnů smí datum uložené v DB předběhnout datum ze zdrojové stránky.
#: Selenium renderuje v zóně stroje, `requests` dostane výchozí zónu serveru;
#: empiricky se liší u 122 z 6 560 zápasů, vždy o +1 den.
_DB_DAY_SHIFTS = (0, 1)

#: `bet_course` bere datum z atributu ``p#match-date[data-dt]``, ne z výpisu
#: výsledků, takže se od něj může lišit na obě strany.
_BC_DAY_SHIFTS = (0, 1, -1)

_ALREADY_MIGRATED = re.compile(r"^[A-Za-z0-9]{8}$")


def _norm(value) -> str:
    """Sjednotí mezery — Selenium vrací ``"3:2 AfP"``, stránka ``"3:2AfP"``."""
    return re.sub(r"\s+", "", str(value))


def fetch_reference(seasons=SEASONS) -> pd.DataFrame:
    """Stáhla z BetExploreru výsledky základní části všech sezón.

    🔴 **Nefunkční a je to záměr.** Stála na `bx.fetch_results()`, tedy na
    cestě s ``?stage=``, kterou ``robots.txt`` BetExploreru zakazuje. Ta
    funkce byla z projektu odstraněna.

    Migrace je **historická a už aplikovaná** — data, která tímhle vznikla,
    jsou v databázi. Kdyby se někdy musela pustit znovu, reference se musí
    poskládat z čistých cest (`bx.fetch_all_team_results()`) nebo z NHL API,
    ne obnovením zakázané cesty.
    """
    raise NotImplementedError(
        "fetch_reference() stála na cestě zakázané v robots.txt BetExploreru "
        "(bx.fetch_results, ?stage=) a ta byla z projektu odstraněna.\n"
        "Migrace 0001 je historická a už aplikovaná — data, která vyrobila, "
        "jsou v databázi.\n"
        "Kdyby ji bylo potřeba pustit znovu, poskládej referenci z čistých "
        "cest: bx.fetch_all_team_results()."
    )


def _resolve(left: pd.DataFrame, ref: pd.DataFrame, on: list[str], shifts) -> pd.DataFrame:
    """Spáruje řádky s referencí na `on` + datum s tolerancí, a ověří bijekci.

    Kandidáti s menším posunem data mají přednost, takže dvojzápas téže dvojice
    ve dvou dnech po sobě se rozhodne přesnou shodou data a nezůstane dvojznačný.
    """
    frames = []
    for shift in shifts:
        shifted = ref.assign(
            date=[d + pd.Timedelta(days=shift) for d in ref["date"]]
        ).astype({"date": "object"})
        frames.append(
            left.merge(shifted, on=on + ["date"], how="inner").assign(day_shift=shift)
        )
    cand = pd.concat(frames, ignore_index=True)
    cand = cand.assign(_prio=cand["day_shift"].abs()).sort_values("_prio")
    resolved = cand.drop_duplicates(on + ["date"], keep="first")

    missing = len(left) - len(resolved)
    collisions = (resolved.groupby("betexplorer_match_id").size() > 1).sum()
    if missing or collisions:
        raise RuntimeError(
            f"Párování není bijekce: {missing} řádků bez protějšku, "
            f"{collisions} match_id přiřazeno víc než jednou."
        )
    return resolved.drop(columns="_prio")


def build_game_list_mapping(engine, ref: pd.DataFrame) -> pd.DataFrame:
    """``l0.game_list.game_id`` → ``betexplorer_match_id`` + datum ze zdroje."""
    gl = pd.read_sql("select game_id, teams, score, date from l0.game_list", engine)
    if gl["game_id"].map(lambda g: bool(_ALREADY_MIGRATED.match(g))).all():
        return pd.DataFrame(columns=["game_id", "betexplorer_match_id", "date_web"])

    # Skóre je součástí klíče: dvojzápas téže dvojice ve dvou dnech po sobě
    # se jinak podle týmů a data rozlišit nedá.
    key = lambda df: df["teams"].map(_norm) + "|" + df["score"].map(_norm)
    resolved = _resolve(
        gl.assign(match_key=key(gl)),
        ref.assign(match_key=key(ref))[["match_key", "betexplorer_match_id", "date"]],
        on=["match_key"],
        shifts=_DB_DAY_SHIFTS,
    )
    return resolved.assign(
        date_web=[d - pd.Timedelta(days=s) for d, s in zip(resolved["date"], resolved["day_shift"])]
    )[["game_id", "betexplorer_match_id", "date_web", "day_shift"]]


def build_bet_course_mapping(engine, ref: pd.DataFrame) -> pd.DataFrame:
    """``l0.bet_course.bet_course_id`` → ``{match_id}_{goal_line}``."""
    bc = pd.read_sql("select bet_course_id, teams, date, goal_line from l0.bet_course", engine)
    if bc["bet_course_id"].map(lambda k: bool(_ALREADY_MIGRATED.match(k.split("_")[0]))).all():
        return pd.DataFrame(columns=["bet_course_id", "new_id"])

    games = bc.drop_duplicates(["teams", "date"])[["teams", "date"]]
    resolved = _resolve(
        games.assign(match_key=games["teams"].map(_norm)),
        ref.assign(match_key=ref["teams"].map(_norm))[["match_key", "betexplorer_match_id", "date"]],
        on=["match_key"],
        shifts=_BC_DAY_SHIFTS,
    )
    out = bc.merge(resolved[["teams", "date", "betexplorer_match_id"]], on=["teams", "date"])
    out["new_id"] = out["betexplorer_match_id"] + "_" + out["goal_line"].astype(str)
    if out["new_id"].duplicated().any():
        raise RuntimeError("Nové bet_course_id nejsou unikátní.")
    return out[["bet_course_id", "new_id"]]


def normalize_scores(engine, dry_run: bool = False) -> int:
    """Sjednotí zápis skóre na tvar ze zdrojové stránky (``"3:2AET"``).

    Selenium vracelo ``.text`` s mezerou před značkou (``"3:2 AET"``), `requests`
    dostane HTML bez ní. Hodnoty jsou totožné, ale dokud se tvary liší, hlásí
    každý scrape 1 459 „změněných" řádků, které se ve skutečnosti nezměnily.
    """
    sql = r"regexp_replace(score, '\s+', '', 'g')"
    n = pd.read_sql(f"select count(*) c from l0.game_list where score <> {sql}", engine).c[0]
    if n and not dry_run:
        with engine.begin() as conn:
            conn.execute(text(f"update l0.game_list set score = {sql} where score <> {sql}"))
    return int(n)


_BC_DATE_COUNT = """
select count(*) c
from l0.bet_course b
join l0.game_list g on g.game_id = split_part(b.bet_course_id, '_', 1)
where b.date <> g.date
"""

_BC_DATE_UPDATE = """
update l0.bet_course b set date = g.date, updated_at = now()
from l0.game_list g
where g.game_id = split_part(b.bet_course_id, '_', 1) and b.date <> g.date
"""


def align_bet_course_dates(engine, dry_run: bool = False) -> int:
    """Srovná ``l0.bet_course.date`` na datum téhož zápasu v ``l0.game_list``.

    Obě tabulky braly datum odjinud: `game_list` z výpisu výsledků, `bet_course`
    z atributu ``p#match-date[data-dt]`` na detailu zápasu. Lišily se u 210
    řádků. Dokud se datum používalo jako spojovací klíč, byl to tichý výpadek
    kurzů; teď už jen nekonzistence, ale nechat ji tam nemá důvod.
    """
    n = pd.read_sql(_BC_DATE_COUNT, engine).c[0]
    if n and not dry_run:
        with engine.begin() as conn:
            conn.execute(text(_BC_DATE_UPDATE))
    return int(n)


def apply(engine, gl_map: pd.DataFrame, bc_map: pd.DataFrame) -> None:
    """Zapíše obě mapování v jedné transakci."""
    with engine.begin() as conn:
        if len(gl_map):
            conn.execute(text("create temp table _gl (old text, new text, dt date) on commit drop"))
            conn.execute(
                text("insert into _gl values (:old, :new, :dt)"),
                [
                    {"old": r.game_id, "new": r.betexplorer_match_id, "dt": r.date_web}
                    for r in gl_map.itertuples()
                ],
            )
            conn.execute(
                text(
                    "update l0.game_list g set game_id = m.new, date = m.dt, "
                    "updated_at = now() from _gl m where g.game_id = m.old"
                )
            )
        if len(bc_map):
            conn.execute(text("create temp table _bc (old text, new text) on commit drop"))
            conn.execute(
                text("insert into _bc values (:old, :new)"),
                [{"old": r.bet_course_id, "new": r.new_id} for r in bc_map.itertuples()],
            )
            conn.execute(
                text(
                    "update l0.bet_course b set bet_course_id = m.new, updated_at = now() "
                    "from _bc m where b.bet_course_id = m.old"
                )
            )


def main() -> int:
    """CLI — viz docstring modulu. Idempotentní, má ``--dry-run``."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="jen vypiš, nic nezapisuj")
    args = parser.parse_args()

    engine = get_engine()
    print("Stahuji referenční výsledky z BetExploreru…")
    ref = fetch_reference()
    print(f"  celkem {len(ref)} zápasů\n")

    gl_map = build_game_list_mapping(engine, ref)
    bc_map = build_bet_course_mapping(engine, ref)

    scores = normalize_scores(engine, dry_run=True)
    bc_dates = align_bet_course_dates(engine, dry_run=True) if bc_map.empty else None

    if gl_map.empty and bc_map.empty and not scores and not bc_dates:
        print("Databáze už je zmigrovaná, není co dělat.")
        return 0

    print(f"l0.game_list:  {len(gl_map)} řádků dostane nové game_id")
    if len(gl_map):
        shifted = gl_map[gl_map["day_shift"] != 0]
        print(f"               {len(shifted)} z nich má opravit i datum (posun o den)")
    print(f"               {scores} řádků má sjednotit zápis skóre")
    print(f"l0.bet_course: {len(bc_map)} řádků dostane nové bet_course_id")
    if bc_dates is not None:
        print(f"               {bc_dates} řádků má srovnat datum podle game_list")

    if args.dry_run:
        print("\n--dry-run: nic nezapsáno.")
        return 0

    apply(engine, gl_map, bc_map)
    normalize_scores(engine)
    align_bet_course_dates(engine)
    print("\nHotovo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
