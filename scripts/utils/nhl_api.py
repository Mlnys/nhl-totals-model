"""NHL API — rozpis a výsledky základní části.

Proč tenhle modul vznikl
------------------------
Do 1. 9. 2026 se seznam odehraných zápasů bral výhradně z BetExploreru, dotazem
``/hockey/usa/nhl-YYYY-YYYY/results/?stage=<id>&month=all``. Ten dotaz je funkční,
ale jeho ``robots.txt`` zakazuje vzory ``/*?stage=``, ``/*?month=``, ``/*?year=``
a ``/*?page=`` — tedy přesně to, co se volalo. Není to technická překážka, je to
vyjádřené přání provozovatele.

Náhradou je oficiální NHL API, které je pro **který zápas existuje, kdy se hrál,
jak dopadl** lepší zdroj v každém ohledu:

* ``gameType == 2`` je přesně stage „Main" — naměřeno **1 312 zápasů v každé
  z pěti sezón 2021/22–2025/26**, tedy 6 560 dohromady, což je přesně obsah
  ``l0.game_list``. Pre-season je ``1``, playoff ``3``.
* Datum je v americké zóně a nepohybuje se podle toho, odkud se ptáme.
  BetExplorer renderuje datum v zóně prohlížeče a přesně na tom L0 kdysi přišla
  o 122 dat a L2 o kurzy u 78 zápasů.
* Skóre je oficiální. Ověřeno proti tomu, co držel BetExplorer, přes všech pět
  sezón: **6 558 / 6 558 přesná shoda řetězce** včetně značek ``AET`` a ``AfP``
  (dva zápasy jsou dvojznačné na týmy+datum a rozhoduje u nich skóre — viz
  `betexplorer.map_to_nhl_ids`).

Co NHL API **nezná**: ``betexplorer_match_id``. Ten je primárním klíčem
``l0.game_list`` i spojovacím klíčem na ``l0.bet_course_bookmaker`` a odvodit se
nedá, takže osmiznakový kód musí pořád přijít od BetExploreru — nově ale
z čistých cest bez query parametrů (`betexplorer.fetch_recent_results`,
`betexplorer.fetch_team_results`).

Formát skóre
------------
`score_string()` skládá řetězec **ve tvaru BetExploreru** (``"3:2AET"``), a to
schválně: ``l0.game_list.score`` ten tvar drží historicky a L1 nad ním počítá
`betexplorer.score_60min`. Kdyby se tvar změnil, opakovaný scrape by přestal být
no-op a 60minutový total by se rozešel s tréninkovými daty.
"""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta
from typing import Iterable

import pandas as pd
import requests

from scripts.utils.teams import TEAM_ABBRS, TEAM_MAP

BASE_URL = "https://api-web.nhle.com/v1"
USER_AGENT = "Mozilla/5.0"

#: ``gameType`` v NHL API. Sbírá se **výhradně** základní část, stejně jako se
#: z BetExploreru bral výhradně stage „Main".
GAME_TYPE_PRESEASON = 1
GAME_TYPE_REGULAR = 2
GAME_TYPE_PLAYOFF = 3

#: ``gameState`` u zápasu, který je dohraný. NHL API používá obojí — ``OFF`` je
#: běžné, ``FINAL`` se drží u části starších zápasů. Naměřeno na pěti sezónách:
#: 6 993× ``OFF``, 530× ``FINAL``.
FINISHED_STATES = ("OFF", "FINAL")

#: ``gameScheduleState`` zápasu, který se hraje podle rozpisu. Jiná hodnota
#: znamená odložený nebo zrušený zápas — ten se nehrál a do historie nepatří.
#: Naměřeno 1. 10. 2026 na rozpisech 2025/26 a 2026/27: všude ``OK``, odložený
#: zápas v datech zatím není, takže přesné kódy ostatních stavů ověřené nejsou.
#: Proto se testuje rovnost s ``OK``, ne výčet kódů odložení.
SCHEDULED_OK = "OK"

#: ``gameOutcome.lastPeriodType`` → značka, kterou u skóre používá BetExplorer.
#: ``AET`` = po prodloužení, ``AfP`` = po nájezdech.
PERIOD_MARKER = {"REG": "", "OT": "AET", "SO": "AfP"}


def season_id(season_start_year: int) -> int:
    """``2025`` → ``20252026`` (tvar, kterým sezónu značí NHL API)."""
    return int(f"{season_start_year}{season_start_year + 1}")


def season_label(season_start_year: int) -> str:
    """``2025`` → ``"2025/2026"`` (tvar používaný v databázi projektu)."""
    return f"{season_start_year}/{season_start_year + 1}"


def _get(url: str, timeout: int = 30, tries: int = 3) -> dict:
    """GET JSON z NHL API s opakováním; **404 vrací prázdný slovník**.

    404 není chyba, ale legitimní odpověď „na tenhle den se nehrálo" —
    proto se nevyhazuje. Ostatní chyby se zkoušejí ``tries``-krát.
    """
    last: Exception | None = None
    for attempt in range(tries):
        try:
            resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
            if resp.status_code == 404:
                return {}
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:  # noqa: BLE001 — poslední pokus se vyhodí dál
            last = exc
            if attempt < tries - 1:
                time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"NHL API neodpovědělo: {url}") from last


def score_string(home_goals, away_goals, last_period: str | None) -> str | None:
    """``(3, 2, "OT")`` → ``"3:2AET"``. Tvar, ve kterém skóre drží BetExplorer.

    Vrací ``None``, když zápas ještě nemá skóre — tedy nikdy nevyrábí ``"0:0"``
    z chybějících dat.
    """
    if home_goals is None or away_goals is None or pd.isna(home_goals) or pd.isna(away_goals):
        return None
    marker = PERIOD_MARKER.get(last_period or "REG")
    if marker is None:
        raise ValueError(f"neznámý lastPeriodType: {last_period!r}")
    return f"{int(home_goals)}:{int(away_goals)}{marker}"


#: Sloupce, které vrací `_games_to_frame()` — i pro prázdnou odpověď. Mimo
#: sezónu API žádný zápas nevrátí a bezejmenný prázdný rámec by shodil až
#: navazující kód, daleko od místa, kde se nic nestalo.
_GAME_COLUMNS = [
    "nhl_game_id", "season", "game_type", "game_state", "schedule_state",
    "date_et", "start_utc",
    "home_abbr", "away_abbr", "home_goals", "away_goals", "last_period",
    "home_team", "away_team", "score",
]


def _games_to_frame(games: Iterable[dict]) -> pd.DataFrame:
    """Společné rozparsování zápasů z libovolného endpointu NHL API."""
    rows = []
    for g in games:
        home, away = g["homeTeam"], g["awayTeam"]
        outcome = g.get("gameOutcome") or {}
        rows.append(
            {
                "nhl_game_id": g["id"],
                "season": season_label(int(str(g["season"])[:4])),
                "game_type": g["gameType"],
                "game_state": g.get("gameState"),
                "schedule_state": g.get("gameScheduleState"),
                "date_et": g.get("gameDate"),
                "start_utc": g.get("startTimeUTC"),
                "home_abbr": home["abbrev"],
                "away_abbr": away["abbrev"],
                "home_goals": home.get("score"),
                "away_goals": away.get("score"),
                "last_period": outcome.get("lastPeriodType"),
            }
        )
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=_GAME_COLUMNS)
    df = df.drop_duplicates("nhl_game_id").reset_index(drop=True)
    # Zkratky se překládají hned tady, aby se do zbytku projektu dostaly už
    # v konvenci plných názvů. Neznámá zkratka zůstane NaN a je vidět — nikdy
    # se netiše nepodstrčí původní kód.
    df["home_team"] = df["home_abbr"].map(TEAM_MAP)
    df["away_team"] = df["away_abbr"].map(TEAM_MAP)
    df["date_et"] = pd.to_datetime(df["date_et"]).dt.date
    df["score"] = [
        score_string(h, a, p)
        for h, a, p in zip(df["home_goals"], df["away_goals"], df["last_period"])
    ]
    return df


def fetch_day(day: date | str) -> pd.DataFrame:
    """Zápasy jednoho dne přes ``/v1/score/{datum}`` — **jeden dotaz**.

    Tohle je varianta pro denní inkrementální běh. Endpoint vrací i zápasy
    ostatních typů, filtr na základní část si dělá volající
    (`finished_regular_season`).
    """
    day = pd.to_datetime(day).date()
    payload = _get(f"{BASE_URL}/score/{day.isoformat()}")
    return _games_to_frame(payload.get("games", []))


def fetch_days(days: Iterable[date | str], delay_s: float = 0.3) -> pd.DataFrame:
    """Zápasy z několika dnů. Jeden dotaz na den, mezi nimi krátká prodleva."""
    frames = []
    for i, day in enumerate(days):
        if i:
            time.sleep(delay_s)
        frames.append(fetch_day(day))
    frames = [f for f in frames if not f.empty]
    if not frames:
        return pd.DataFrame(columns=_GAME_COLUMNS)
    return pd.concat(frames, ignore_index=True).drop_duplicates("nhl_game_id")


def fetch_season(season_start_year: int, delay_s: float = 0.15) -> pd.DataFrame:
    """Celá sezóna přes rozpisy jednotlivých týmů — **32 dotazů**.

    Používá ``/v1/club-schedule-season/{zkratka}/{sezóna}``. Každý zápas přijde
    dvakrát (od domácích i od hostů), duplicity se zahazují podle ``nhl_game_id``.

    Pro denní běh je to zbytečné, na to je `fetch_days()`. Tohle je pro
    jednorázový backfill a pro kontrolu úplnosti.
    """
    sid = season_id(season_start_year)
    games: dict[int, dict] = {}
    for i, abbr in enumerate(TEAM_ABBRS):
        if i:
            time.sleep(delay_s)
        payload = _get(f"{BASE_URL}/club-schedule-season/{abbr}/{sid}")
        for g in payload.get("games", []):
            games[g["id"]] = g
    return _games_to_frame(games.values())


def finished_regular_season(df: pd.DataFrame) -> pd.DataFrame:
    """Jen dohrané zápasy základní části, se skóre.

    Trojí filtr schválně: ``gameType`` odřízne přípravu a playoff, ``gameState``
    rozestavené zápasy a kontrola na ``score`` chytne případ, kdy je zápas
    označený jako dohraný, ale skóre v odpovědi chybí.
    """
    if df.empty:
        return df
    out = df[
        (df["game_type"] == GAME_TYPE_REGULAR)
        & (df["game_state"].isin(FINISHED_STATES))
        & df["score"].notna()
    ]
    return out.reset_index(drop=True)


def season_dates(season_start_year: int) -> tuple[date, date]:
    """Začátek a konec základní části podle NHL API (ne podle odhadu).

    Bere se z ``/v1/schedule/{datum}``, které vedle rozpisu vrací i
    ``regularSeasonStartDate`` a ``regularSeasonEndDate``. Tím odpadá natvrdo
    zapsané „sezóna běží říjen–duben", které od 2026/27 stejně neplatí.
    """
    probe = date(season_start_year, 12, 1)
    payload = _get(f"{BASE_URL}/schedule/{probe.isoformat()}")
    start = payload.get("regularSeasonStartDate")
    end = payload.get("regularSeasonEndDate")
    if not (start and end):
        raise RuntimeError(
            f"NHL API nevrátilo hranice základní části pro {season_label(season_start_year)}"
        )
    return pd.to_datetime(start).date(), pd.to_datetime(end).date()


def days_to_check(engine, season_start_year: int, *, days_back: int, today: date | None = None):
    """Které dny se mají z NHL API stáhnout při inkrementálním běhu.

    Okno je ``[dnes − days_back; dnes]`` **oříznuté na základní část** a navíc
    doplněné o dny od posledního zápasu v ``l0.game_list`` — když běh několik dní
    vypadne, doženou se všechny zameškané dny, ne jen okno.

    Okno má obě meze schválně. U scrapu kurzů měla první verze jen dolní mez
    a při běhu se zadaným datem uprostřed sezóny nabrala i všechny zápasy **po**
    tom dni; na živé sezóně by se to neprojevilo a odhalil to až test.
    """
    today = pd.to_datetime(today).date() if today is not None else date.today()
    start, end = season_dates(season_start_year)

    last = pd.read_sql(
        "select max(date) as d from l0.game_list where season = %(s)s",
        engine, params={"s": season_label(season_start_year)},
    )["d"].iloc[0]

    first = today - timedelta(days=days_back)
    if last is not None and not pd.isna(last):
        last = pd.to_datetime(last).date()
        # Sezóna je dojetá a databáze ji má celou — dál se ptát nemá co přinést.
        # Bez téhle zkratky by mimosezónní běh donekonečna kontroloval poslední
        # dva dny dubna a pokaždé si vyžádal i stránku BetExploreru.
        if today > end and last >= end:
            return []
        # `date` v game_list je datum z BetExploreru (SEČ), tedy o den napřed
        # proti americkému. Jeden den zpět navíc, ať se o ten posun nepřijde.
        first = min(first, last - timedelta(days=1))

    first = max(first, start)
    last_day = min(today, end)
    if first > last_day:
        return []
    return [first + timedelta(days=i) for i in range((last_day - first).days + 1)]
