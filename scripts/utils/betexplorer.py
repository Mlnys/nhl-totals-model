"""BetExplorer — identifikátory zápasů, parsování výsledků a 60minutové skóre.

Proč tenhle modul vznikl
------------------------
BetExplorer je jediný ze čtyř zdrojů projektu, který nepoužívá oficiální NHL ID.
Do 21. 8. 2026 si skládal vlastní klíč ve tvaru ``{sezóna}_{pořadí}_{datum}``,
kde ``pořadí`` bylo *pořadí v rámci stažené dávky* — ne vlastnost zápasu. Tentýž
zápas tak dostal při plném scrapu číslo 1178 a při dubnovém číslo 1, každý
částečný scrape vyrobil nové duplicity (66 jich bylo v ``l0.game_list``).

Náhradou je **osmiznakový kód z URL zápasu**, který je na BetExploreru trvalý::

    /hockey/usa/nhl-2025-2026/pittsburgh-penguins-florida-panthers/YumNlaCt/
                                                                  ^^^^^^^^

Na oficiální NHL ID se BetExplorer páruje až v L1, funkcí `expected_moneypuck_score()`
— viz její dokumentace.

Časová zóna
-----------
BetExplorer renderuje datum v zóně prohlížeče, takže Selenium v SEČ vracelo
u 122 zápasů z 6 560 datum o den později než zdrojová stránka. **Datum se proto
nikdy nesmí použít jako součást klíče ani jako spojovací sloupec** — od toho je
`betexplorer_match_id`.
"""

from __future__ import annotations

import re
import time
from datetime import date, timedelta
from typing import Iterable

import numpy as np
import pandas as pd
import requests
from bs4 import BeautifulSoup
from sqlalchemy import text

from scripts.utils.config import get_setting
from scripts.utils.dates import SEASON_START_MONTH
from scripts.utils.teams import TEAM_MAP

BASE_URL = "https://www.betexplorer.com"
USER_AGENT = "Mozilla/5.0"

#: Osmiznakový kód na konci URL zápasu.
_MATCH_ID_RE = re.compile(r"/([A-Za-z0-9]{8})/?$")

#: Odkaz na stage (Main / Play Offs / Pre-season / All Stars) na stránce sezóny.
_STAGE_RE = re.compile(r'href="([^"]*\?stage=([A-Za-z0-9]{8})[^"]*)"[^>]*>([^<]*)<')

#: Skóre ve tvaru "3:2", případně se značkou: "3:2AET", "3:2 AfP".
_SCORE_RE = re.compile(r"(\d+):(\d+)")

#: Značky, u kterých padl gól mimo základní hrací dobu.
#: ``AET`` = po prodloužení, ``AfP`` = po nájezdech.
OVERTIME_MARKERS = ("AET", "AfP")


def season_slug(season_start_year: int) -> str:
    """``2025`` → ``"nhl-2025-2026"``. Archivní sezóny žijí na tomhle tvaru URL."""
    return f"nhl-{season_start_year}-{season_start_year + 1}"


def match_id_from_url(url: str) -> str | None:
    """Vytáhne osmiznakové ID zápasu z URL. Vrací `None`, když tam není."""
    m = _MATCH_ID_RE.search(url.split("?")[0].split("#")[0])
    return m.group(1) if m else None


def _get(url: str, timeout: int = 30) -> str:
    """GET s naším User-Agentem; nenulový HTTP status vyhodí výjimku.

    Jediné místo, kudy modul chodí na BetExplorer — aby se hlavička
    a chování při chybě nemohly lišit dotaz od dotazu.
    """
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    return resp.text


def detect_stages(season_start_year: int) -> dict[str, str]:
    """Načte z URL stránky sezóny mapu ``{popisek: stage_id}``.

    Stage ID je **vázané na sezónu** — ``Main`` je pro 2025/26 ``0jOuaH85``,
    pro 2024/25 ``EiRF9iJ9`` atd. Natvrdo zapsaná hodnota proto pro jinou sezónu
    neplatí a musí se detekovat. Bez parametru ``stage`` vrátí stránka jen
    část sezóny: v běžící sezóně aktuální kalendářní měsíc, po jejím konci
    zhruba posledních 82 zápasů.
    """
    html = _get(f"{BASE_URL}/hockey/usa/{season_slug(season_start_year)}/results/")
    stages: dict[str, str] = {}
    for _href, stage_id, label in _STAGE_RE.findall(html):
        label = label.strip()
        if label:
            stages.setdefault(label, stage_id)
    return stages


def main_stage_id(season_start_year: int) -> str:
    """Stage ID základní části. Projekt zpracovává **jen ji** — pre-season,
    playoff ani All Stars se nečerpají."""
    stages = detect_stages(season_start_year)
    try:
        return stages["Main"]
    except KeyError:
        raise RuntimeError(
            f"Na stránce sezóny {season_slug(season_start_year)} není stage 'Main'. "
            f"Nalezeno: {sorted(stages)}"
        ) from None


#: Sloupce, které vrací `parse_results()` — i když nenajde jediný zápas.
_RESULT_COLUMNS = [
    "betexplorer_match_id", "teams", "home_team", "away_team",
    "score", "date_raw", "season", "url",
]

#: Totéž pro `parse_team_results()`; navíc nese stage a soutěž ze stránky týmu.
_TEAM_RESULT_COLUMNS = [
    "betexplorer_match_id", "teams", "home_team", "away_team",
    "score", "date_raw", "stage", "competition", "url",
]


def parse_results(html: str, season_start_year: int) -> pd.DataFrame:
    """Rozparsuje stránku s výsledky na DataFrame.

    Sloupce: ``betexplorer_match_id``, ``teams``, ``home_team``, ``away_team``,
    ``score``, ``date_raw`` (text ze stránky, **neparsovaný** — rok u běžícího
    kalendářního roku chybí), ``season``, ``url`` (odkaz na detail zápasu,
    odkud se berou kurzy).
    """
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for tr in soup.select("table.table-main tr"):
        link = tr.select_one("td.h-text-left a.in-match")
        if link is None:
            continue  # hlavička nebo neúplný řádek
        cells = tr.find_all("td")
        spans = link.find_all("span", recursive=False)
        rows.append(
            {
                "betexplorer_match_id": match_id_from_url(link["href"]),
                "teams": link.get_text(" ", strip=True),
                "home_team": spans[0].get_text(strip=True),
                "away_team": spans[1].get_text(strip=True),
                "score": cells[1].get_text(strip=True),
                "date_raw": cells[-1].get_text(strip=True),
                "season": f"{season_start_year}/{season_start_year + 1}",
                "url": BASE_URL + link["href"].split("#")[0],
            }
        )
    # Sloupce se vypisují i pro prázdný výsledek. Mimo sezónu stránka žádný
    # zápas nevrátí a bezejmenný prázdný rámec by shodil až navazující kód
    # s `KeyError: 'date_raw'` — tedy daleko od místa, kde se nic nestalo.
    return pd.DataFrame(rows, columns=_RESULT_COLUMNS)


# ---------------------------------------------------------------------------
# 🔴 ODSTRANĚNO: `fetch_results()` — stahovalo výsledky celé sezóny naráz
# přes ``/results/?stage=…&month=all``.
#
# ``robots.txt`` BetExploreru zakazuje **vzory s query parametrem** —
# ``/*?stage=``, ``/*?month=``, ``/*?year=``, ``/*?page=`` a další. Tahle
# funkce byla jediné místo v projektu, které takovou cestu volalo.
#
# Pro pravidelný provoz se nepoužívala už od 1. 9. 2026, kdy ji nahradila
# `fetch_recent_results()` (čistá cesta) doplněná o NHL API. Zůstávala jen
# pro jednorázový historický backfill, který je dávno hotový — data, která
# vyrobila, jsou v databázi.
#
# Kdo potřebuje delší historii, než pokryje čistá cesta, má
# `fetch_team_results()` / `fetch_all_team_results()`: taky čisté cesty,
# dosah zhruba půl sezóny na tým, a slug i ID týmu se dohledávají
# v sitemapě, kterou si provozovatel sám vyžádal v ``robots.txt``.
# ---------------------------------------------------------------------------


def fetch_recent_results(season_start_year: int | None = None) -> pd.DataFrame:
    """Poslední zápasy z **čisté cesty** ``/hockey/usa/nhl/results/`` — 1 dotaz.

    Tohle je náhrada `fetch_results()` pro pravidelný provoz. Cesta neobsahuje
    žádný query parametr, takže žádnému vzoru z ``robots.txt`` neodpovídá.

    Dvě vlastnosti, se kterými se musí počítat — obě naměřené, ne odhadnuté:

    1. **V běžící sezóně vrací jen aktuální kalendářní měsíc** (v zóně
       stránky). Údaj „posledních ~82 zápasů" se naměřil mimo sezónu a v ní
       neplatí. Den po přelomu měsíce tedy na stránce chybí zápasy posledního
       dne předchozího měsíce, které se dohrály až po denním běhu. Ty a delší
       výpadky řeší `fetch_team_results()`.
    2. **Míchá stage.** Na stránce jsou vedle základní části i pre-season
       a playoff (kontrola 1. 9. 2026 vrátila 82 zápasů, všechny playoff).
       Filtr na základní část proto **nesmí** stát na téhle stránce; dělá ho
       NHL API přes ``gameType == 2`` (`nhl_api.finished_regular_season`).

    Na rozdíl od endpointu kurzů se tahle stránka vyřizuje ``x-cache: uncached``,
    tedy **dolehne na jejich aplikační server**. O důvod víc ptát se jednou denně.

    :param season_start_year: rok začátku sezóny kvůli dopočtu roku v datu
        (na stránce chybí u běžícího kalendářního roku). ``None`` = aktuální
        sezóna podle URL ``/hockey/usa/nhl/``.
    """
    if season_start_year is None:
        url = f"{BASE_URL}/hockey/usa/nhl/results/"
        year = _current_season_start_year()
    else:
        url = f"{BASE_URL}/hockey/usa/{season_slug(season_start_year)}/results/"
        year = season_start_year
    return parse_results(_get(url), year)


def _current_season_start_year(today=None) -> int:
    """Rok začátku sezóny, kterou právě ukazuje ``/hockey/usa/nhl/``.

    Stejné pravidlo jako `scripts.utils.dates` — měsíc ≥ 9 je už nová sezóna.
    """
    today = pd.Timestamp.today() if today is None else pd.Timestamp(today)
    return today.year if today.month >= SEASON_START_MONTH else today.year - 1


#: Stránka týmu na BetExploreru. Také **čistá cesta**, také bez query parametrů.
#: ``team_id`` je osmiznakový kód týmu (jiný než kód zápasu), stálý.
_TEAM_RESULTS_URL = BASE_URL + "/hockey/team/{slug}/{team_id}/results/"

#: Odkaz na zápas ze stránky týmu. Ta nepoužívá ``a.in-match`` jako výpis
#: sezóny, takže `parse_results()` na ni nesedí.
_TEAM_MATCH_RE = re.compile(r"^/hockey/([a-z-]+/[a-z0-9-]+)/[a-z0-9-]+/([A-Za-z0-9]{8})/$")

#: Rozpis po třetinách za skóre: ``"8:1 (1:0, 4:1, 3:0)"``. Do databáze nejde.
_PERIODS_RE = re.compile(r"\s*\(.*\)\s*$")


def normalize_score(text: str) -> str:
    """Sjednotí zápis skóre na tvar, který drží ``l0.game_list``.

    Stránka týmu píše ``"4:3 AfP (0:1, 1:1, 2:1, 0:0, 2:0)"``, výpis sezóny
    ``"4:3AfP"``. Databáze je sjednocená na druhý tvar — na ten ze zdroje,
    který se používá pro pravidelný scrape — aby byl opakovaný běh no-op.
    Tatáž past už jednou sklapla: Selenium vracelo přes ``.text`` ``"3:2 AET"``
    s mezerou a rozcházelo se s `requests`.
    """
    out = _PERIODS_RE.sub("", str(text).replace("\xa0", " ")).strip()
    for marker in OVERTIME_MARKERS:
        out = out.replace(f" {marker}", marker)
    return out


def parse_team_results(html: str) -> pd.DataFrame:
    """Rozparsuje stránku týmu ``/hockey/team/{slug}/{team_id}/results/``.

    Je bohatší než výpis sezóny a v několika ohledech spolehlivější:

    * **datum je plné, včetně roku** (``"16.04.2026"``) — žádné ``"Today"``
      ani chybějící rok, takže nezávisí na tom, kdy se scrape pustil;
    * domácí a hostující tým jsou v samostatných buňkách, ne slepené;
    * stage je v hlavičce sekce (``"USA: NHL - Main"``), takže se dá filtrovat
      základní část **i bez NHL API**;
    * skóre nese rozpis po třetinách, který se zahazuje (`normalize_score()`).

    Sloupce odpovídají `parse_results()`, aby se dal výstup poslat do téhož
    `pair_with_nhl_schedule()`.
    """
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for table in soup.select("table.table-main"):
        stage = None
        for tr in table.select("tr"):
            cells = tr.find_all("td")
            if not cells:
                head = tr.select_one("th")
                if head is not None:
                    stage = head.get_text(" ", strip=True) or stage
                continue
            if len(cells) < 5:
                continue
            # Prvním odkazem v řádku je **soupeř**, ne zápas; odkaz na zápas se
            # proto hledá podle tvaru URL, ne podle pořadí.
            hit = [
                (a["href"], _TEAM_MATCH_RE.match(a["href"]))
                for a in tr.select("a[href]")
            ]
            m = next((mm for _href, mm in hit if mm is not None), None)
            if m is None:
                continue
            competition, match_id = m.groups()
            texts = [c.get_text(" ", strip=True) for c in cells]
            home, away, score = texts[-5], texts[-4], texts[-3]
            rows.append(
                {
                    "betexplorer_match_id": match_id,
                    "teams": f"{home} - {away}",
                    "home_team": home,
                    "away_team": away,
                    "score": normalize_score(score),
                    "date_raw": texts[-1],
                    "stage": stage,
                    "competition": competition,
                    "url": BASE_URL + m.group(0),
                }
            )
    return pd.DataFrame(rows, columns=_TEAM_RESULT_COLUMNS)


def fetch_team_results(slug: str, team_id: str) -> pd.DataFrame:
    """Posledních ~50 zápasů jednoho týmu z čisté cesty ``/hockey/team/…/``.

    Záchranná cesta pro případ, kdy denní běh vypadne na dýl, než pokryje
    `fetch_recent_results()`. 32 dotazů (jeden na tým) dosáhne zhruba 50 zápasů
    zpět na tým, tedy řádově tři měsíce programu — pořád bez jediného
    zakázaného parametru.
    """
    return parse_team_results(_get(_TEAM_RESULTS_URL.format(slug=slug, team_id=team_id)))


#: Sitemapa stránek týmů. Sitemapy jsou v ``robots.txt`` přímo uvedené, tedy
#: crawlování výslovně nabízené — opak zakázaných vzorů s query parametry.
_TEAM_SITEMAP = BASE_URL + "/sitemap/hockey/teams/results.xml"

_TEAM_PAGE_RE = re.compile(
    r"<loc>(?:https://www\.betexplorer\.com)?/hockey/team/([a-z0-9-]+)/([A-Za-z0-9]{8})/results/</loc>"
)


def _slugify(team_name: str) -> str:
    """``"St. Louis Blues"`` → ``"st-louis-blues"`` (tvar slugu na BetExploreru)."""
    return team_name.lower().replace(".", "").replace(" ", "-")


def nhl_team_pages(
    abbrs: Iterable[str] | None = None,
    verify_ambiguous: bool = True,
) -> pd.DataFrame:
    """Dohledá v sitemapě stránky 32 NHL týmů: ``slug`` a ``team_id``.

    Slug ani ID týmu se nikam nezapisují natvrdo — kdyby se tým přejmenoval
    (a jeden se přejmenoval: Utah), natvrdo zapsaná hodnota by tiše přestala
    platit. Sitemapa je navíc uvedená přímo v ``robots.txt``, takže je to
    crawlování, které si provozovatel sám vyžádal.

    Slug sedí u 31 z 32 týmů jednoznačně. Toronto má v sitemapě dva záznamy
    (``ShE7Z8G3`` a ``G2lq64wF``); rozhodne se dotazem na obě stránky — ta
    pravá odkazuje na zápasy v ``/hockey/usa/nhl…``, ta druhá je prázdná.

    :param abbrs: zkratky týmů, které se mají dohledat. Bez nich se berou
        **všechny** z `TEAM_MAP`, včetně historických — a to znamená jeden dotaz
        navíc na Arizonu, která od 2024/25 neexistuje a jejíž stránka vrací
        zápasy sezóny 2023/24. Pro konkrétní sezónu předej týmy z rozpisu.
    :param verify_ambiguous: ověřit dvojznačné týmy dotazem (1–2 dotazy navíc).
        S ``False`` se u dvojznačnosti rovnou vyhodí chyba místo tiché volby.
    :raises RuntimeError: když se některý tým nepodaří jednoznačně určit
    """
    wanted = {a for a in abbrs} if abbrs is not None else set(TEAM_MAP)
    sitemap = _get(_TEAM_SITEMAP, timeout=60)
    by_slug: dict[str, list[str]] = {}
    for slug, team_id in _TEAM_PAGE_RE.findall(sitemap):
        by_slug.setdefault(slug, []).append(team_id)

    rows, problems = [], []
    for abbr, name in TEAM_MAP.items():
        if abbr not in wanted:
            continue
        slug = _slugify(name)
        ids = by_slug.get(slug, [])
        if not ids:
            problems.append(f"{name} ({abbr}): v sitemapě není slug '{slug}'")
            continue
        if len(ids) > 1:
            if not verify_ambiguous:
                problems.append(f"{name} ({abbr}): dvojznačný slug '{slug}' → {ids}")
                continue
            ids = [i for i in ids if "/hockey/usa/nhl" in _get(
                _TEAM_RESULTS_URL.format(slug=slug, team_id=i))]
            if len(ids) != 1:
                problems.append(f"{name} ({abbr}): rozlišení nepomohlo → {ids}")
                continue
        rows.append({"abbr": abbr, "team": name, "slug": slug, "team_id": ids[0]})

    if problems:
        raise RuntimeError("Stránky týmů se nepodařilo dohledat: " + "; ".join(problems))
    return pd.DataFrame(rows)


def fetch_all_team_results(
    pages: pd.DataFrame | None = None,
    abbrs: Iterable[str] | None = None,
    delay_s: float = 0.7,
) -> pd.DataFrame:
    """ID zápasů ze stránek všech 32 NHL týmů — **32 dotazů**.

    Záchranná cesta, ne provozní. Každý tým vydá posledních ~50 zápasů, takže
    dohromady to dosáhne řádově tři měsíce zpět — na rozdíl od ~10 dnů, které
    pokryje `fetch_recent_results()`. Zápas přijde dvakrát (od obou týmů),
    duplicity se zahazují.

    **Se všemi týmy nepouštět z cronu.** To je pro případ, kdy denní běh
    delší dobu nevycházel a v ``l0.game_list`` je díra. Denní běh ji volá jen
    s ``abbrs`` týmů, jejichž zápas na výsledkové stránce chybí — typicky po
    přelomu měsíce, sitemapa a jedna až tři stránky.
    """
    pages = nhl_team_pages(abbrs) if pages is None else pages
    frames = []
    for i, row in enumerate(pages.itertuples()):
        if i:
            time.sleep(delay_s)
        frames.append(fetch_team_results(row.slug, row.team_id))
    if not frames:
        return pd.DataFrame(columns=_TEAM_RESULT_COLUMNS)
    return (
        pd.concat(frames, ignore_index=True)
        .drop_duplicates("betexplorer_match_id")
        .reset_index(drop=True)
    )


def parse_score(score: str) -> tuple[int, int] | None:
    """``"3:2AET"`` → ``(3, 2)``. Surové skóre včetně gólu mimo základní dobu."""
    m = _SCORE_RE.search(str(score))
    return (int(m.group(1)), int(m.group(2))) if m else None


def score_60min(score: str) -> str | None:
    """Skóre po základní hrací době jako text ``"h:a"``.

    U značek ``AET`` a ``AfP`` odečte gól vítězi — po 60 minutách byl zápas
    nerozhodný. **Celý model, jeho cílová proměnná i backtest stojí na téhle
    hodnotě**; záměna za skóre včetně prodloužení edge prakticky zlikviduje.

    Vrací `None`, když se skóre nepovede rozpoznat.
    """
    parsed = parse_score(score)
    if parsed is None:
        return None
    home, away = parsed
    if any(marker in str(score) for marker in OVERTIME_MARKERS):
        if home > away:
            home -= 1
        else:
            away -= 1
    return f"{home}:{away}"


def expected_moneypuck_score(score: str) -> tuple[int, int] | None:
    """Skóre, které pro tentýž zápas musí hlásit MoneyPuck.

    Slouží jako **validace párování** BetExplorer → NHL ID. Ověřeno na všech
    6 560 zápasech sezón 2021/22–2025/26, nula výjimek:

    ===========  ==============================  =========
    značka       MoneyPuck se rovná              shoda
    ===========  ==============================  =========
    bez značky   surovému skóre                  5 099/5 099
    ``AET``      **surovému** skóre              984/984
    ``AfP``      **60minutovému** skóre          475/475
    ===========  ==============================  =========

    Tedy: MoneyPuck gól z prodloužení počítá, rozhodující nájezd nepočítá.

    Pozor, tohle pravidlo je **přesná rovnost**, ne tolerance. Dřívější volnější
    formulace („rozdíl 0 nebo 1 gól") propouštěla špatné páry: Ottawa–Detroit
    27. a 28. 2. 2023 se liší jen o jeden gól (6:2 vs. 6:1) a volným pravidlem
    by prošly obě varianty.
    """
    parsed = parse_score(score)
    if parsed is None:
        return None
    if "AfP" in str(score):
        sixty = score_60min(score)
        home, away = sixty.split(":")
        return int(home), int(away)
    return parsed


#: O kolik dnů smí datum z BetExploreru předběhnout datum z MoneyPucku.
#:
#: BetExplorer renderuje čas v zóně prohlížeče, tedy ve středoevropské, která je
#: **před** východoamerickou. Večerní zápas v ET tak na BetExploreru přeteče na
#: následující den; opačný posun nemůže nastat. Datum z BetExploreru je proto
#: buď totožné s datem z MoneyPucku, nebo o jeden den vyšší — nikdy nižší.
#:
#: Není to kosmetika. Anaheim–Dallas hráli 29. a 31. 3. 2022 a **oba zápasy
#: skončily 2:3**; skóre je nerozliší a jediné, co je rozliší, je datum. Kdyby
#: se povolil i posun −1, spároval by se zápas z 30. 3. (BetExplorer) stejně
#: dobře s oběma a párování by přestalo být jednoznačné.
_DAY_SHIFTS = (0, 1)


def map_to_nhl_ids(
    be: pd.DataFrame,
    moneypuck: pd.DataFrame,
    date_column: str = "date",
    *,
    allow_unmatched: bool = False,
) -> pd.DataFrame:
    """Spáruje zápasy BetExploreru s oficiálním NHL ID z MoneyPucku.

    Párování stojí na *domácím týmu, hostujícím týmu, skóre* a datu s posunem
    podle `_DAY_SHIFTS`. **Nepoužívá pořadí zápasů** — to je přesně ta
    konstrukce, která u dvojzápasu téže dvojice ve dvou dnech po sobě
    prokazatelně selhala (Pittsburgh–Florida 4. a 5. 4. 2026 měl prohozené
    skóre).

    :param be: výstup `parse_results()`, navíc se sloupcem `date_column`
        (`datetime.date`) — datum ze stránky
    :param moneypuck: ``l0.game_advanced_stats`` se sloupci ``game_id``, ``date``,
        ``home_team``, ``away_team``, ``home_goals``, ``away_goals``
    :param allow_unmatched: zápas BetExploreru bez protějšku v MoneyPucku
        nevadí — vrátí se jen spárované. Pro živou sezónu, kde MoneyPuck
        vydává se zpožděním (`history.merge_sources`). Nejednoznačnost
        (víc protějšků, NHL ID dvakrát) je chyba i tak.
    :returns: DataFrame ``betexplorer_match_id`` → ``nhl_game_id`` plus sloupce
        ``date_et`` (datum z MoneyPucku) a ``day_shift``
    :raises RuntimeError: když párování není bijekce — tedy když nějaký zápas
        zůstane bez protějšku (jen bez ``allow_unmatched``), dostane víc
        protějšků, nebo si dva zápasy sáhnou na totéž NHL ID. Radši spadnout
        než tiše přilepit špatné skóre.
    """
    expected = be["score"].map(expected_moneypuck_score)
    # Datum chodí z DB jednou jako `datetime.date`, jednou jako `Timestamp`;
    # bez sjednocení by merge nenašel nic a tvářil se, že data prostě nesedí.
    be = be.assign(
        _exp_home=[p[0] if p else None for p in expected],
        _exp_away=[p[1] if p else None for p in expected],
        **{date_column: pd.to_datetime(be[date_column])},
    )

    mp = moneypuck.assign(_mp_date=pd.to_datetime(moneypuck["date"])).drop(columns="date")
    frames = []
    for shift in _DAY_SHIFTS:
        shifted = mp.assign(**{date_column: mp["_mp_date"] + pd.Timedelta(days=shift)})
        hit = be.merge(shifted, on=["home_team", "away_team", date_column], how="inner")
        frames.append(hit.assign(day_shift=shift))

    cand = pd.concat(frames, ignore_index=True)
    cand = cand[
        (cand["home_goals"].astype(int) == cand["_exp_home"])
        & (cand["away_goals"].astype(int) == cand["_exp_away"])
    ]

    _assert_bijection(cand, expected_rows=len(be), allow_unmatched=allow_unmatched)

    return cand.rename(columns={"game_id": "nhl_game_id", "_mp_date": "date_et"})[
        ["betexplorer_match_id", "nhl_game_id", "date_et", "day_shift"]
    ].reset_index(drop=True)


def pair_with_nhl_schedule(
    be: pd.DataFrame,
    api: pd.DataFrame,
    date_column: str = "date",
) -> pd.DataFrame:
    """Spáruje výpis z BetExploreru s rozpisem z NHL API.

    Sesterská funkce `map_to_nhl_ids()`, ale proti jinému zdroji, takže i jiné
    pravidlo na skóre. MoneyPuck gól z prodloužení počítá a rozhodující nájezd
    ne (odtud `expected_moneypuck_score()`); NHL API naopak hlásí **totéž syrové
    skóre včetně značky**, kterou drží BetExplorer. Porovnává se proto přímo
    řetězec ``score`` — ověřeno přes všech pět sezón: **6 558 / 6 558 přesná
    shoda**, nula výjimek.

    Klíč je *domácí tým, hostující tým, datum s posunem 0 nebo +1 den, skóre*.
    Bez skóre by párování nebylo jednoznačné: dvojzápas téže dvojice ve dvou
    dnech po sobě dá na týmy+datum dva kandidáty a rozhodne až skóre. Naměřeno
    na 6 560 zápasech: **2 takové případy** (Pittsburgh–Florida 4./5. 4. 2026,
    Ottawa–Detroit 27./28. 2. 2023) a skóre je rozliší oba.

    Posun jen 0 nebo +1 den (`_DAY_SHIFTS`), protože SEČ je před východním časem
    a opačný posun nemůže nastat. Kdyby se povolil i −1, párování by přestalo
    být jednoznačné.

    :param be: výstup `parse_results()` se sloupcem `date_column`
        (`datetime.date`) — datum ze stránky
    :param api: výstup `nhl_api.finished_regular_season()` — sloupce
        ``nhl_game_id``, ``date_et``, ``home_team``, ``away_team``, ``score``
    :returns: řádky BetExploreru, které mají v NHL API protějšek v základní
        části, obohacené o ``nhl_game_id``, ``date_et`` a ``day_shift``.
        Řádky bez protějšku se **zahazují** — je to pre-season, playoff nebo
        zápas mimo stažené okno, ne chyba.
    :raises RuntimeError: když si na tentýž zápas sáhnou dva protějšky
    """
    if be.empty or api.empty:
        # Mimo sezónu je prázdno na obou stranách normální stav, ne chyba.
        # Sloupce se dodrží, ať navazující kód nepadá na `KeyError`.
        return pd.DataFrame(
            columns=list(be.columns) + ["nhl_game_id", "date_et", "day_shift"]
        )

    be = be.assign(**{date_column: pd.to_datetime(be[date_column])})
    api = api.assign(_api_date=pd.to_datetime(api["date_et"]))

    frames = []
    for shift in _DAY_SHIFTS:
        shifted = api.assign(**{date_column: api["_api_date"] + pd.Timedelta(days=shift)})
        hit = be.merge(
            shifted,
            on=["home_team", "away_team", date_column],
            how="inner",
            suffixes=("", "_api"),
        )
        frames.append(hit.assign(day_shift=shift))

    cand = pd.concat(frames, ignore_index=True)
    # Skóre je tu rozhodčí, ne kontrola: bez něj zůstanou u dvojzápasu dva
    # kandidáti a tiše by se vybral ten první.
    cand = cand[cand["score"] == cand["score_api"]]

    for column, popis in (
        ("betexplorer_match_id", "zápasů BetExploreru má víc protějšků"),
        ("nhl_game_id", "NHL ID je přiřazeno víc než jednou"),
    ):
        counts = cand.groupby(column).size()
        if (counts > 1).any():
            raise RuntimeError(
                f"Párování BetExplorer → NHL API není jednoznačné: "
                f"{(counts > 1).sum()} {popis}"
            )

    # `_api_date` je jen datetime varianta `date_et` kvůli mergi; zpátky se
    # vrací jedno datum, ne dvě skoro stejná.
    return (
        cand.drop(columns="_api_date")
        .assign(date_et=lambda d: pd.to_datetime(d["date_et"]).dt.date)
        .reset_index(drop=True)
    )


def nhl_id_mapping(engine, season: str | None = None, *,
                   allow_unmatched: bool = False) -> pd.DataFrame:
    """Načte z databáze mapování ``betexplorer_match_id`` → ``nhl_game_id``.

    Vrstva L0 je záměrně věrným zrcadlem svých zdrojů, takže NHL ID v tabulkách
    z BetExploreru uložené není — dopočítává se tady, z `l0.game_list`
    a `l0.game_advanced_stats`, pravidlem `expected_moneypuck_score()`.

    :param season: omezí na jednu sezónu (``"2025/2026"``); bez ní vrátí vše
    :param allow_unmatched: viz `map_to_nhl_ids()`. Bez něj v běžící sezóně
        spadne, kdykoli MoneyPuck ještě nevydal zápas, který BetExplorer má.
    """
    where = "where season = %(season)s" if season else ""
    params = {"season": season} if season else None
    games = pd.read_sql(
        f"select game_id as betexplorer_match_id, teams, score, date from l0.game_list {where}",
        engine, params=params,
    )
    stats = pd.read_sql(
        f"select game_id, date, home_team, away_team, home_goals, away_goals "
        f"from l0.game_advanced_stats {where}",
        engine, params=params,
    )
    games[["home_team", "away_team"]] = games["teams"].str.split(" - ", expand=True)
    return map_to_nhl_ids(games, stats, allow_unmatched=allow_unmatched)


# ---------------------------------------------------------------------------
# Kurzy Over/Under po jednotlivých sázkovkách
# ---------------------------------------------------------------------------
#
# Stránka zápasu vykresluje tabulku kurzů JavaScriptem — volá `match_init_old()`,
# což vede na endpoint níž. Selenium tedy potřeba není: stačí se zeptat na tentýž
# endpoint jako prohlížeč a rovnou přijde JSON s hotovou HTML tabulkou.
#
# Endpoint je za CDN s ``cache-control: public, max-age=600``. Dotazy se z drtivé
# většiny vyřídí z cache, aniž by dolehly na jejich aplikační server — a zároveň
# z toho plyne, že **ptát se častěji než jednou za 10 minut nemá smysl**, protože
# přijdou tytéž bajty.

#: Endpoint, na který se stránka zápasu ptá na kurzy Over/Under.
_ODDS_URL = BASE_URL + "/match-odds-old/{match_id}/1/ou/1/en/"

#: Tentýž endpoint pro **nadcházející** zápas. Stránka zápasu volá
#: ``match_init_old('<id>', 0, …)`` místo ``1`` u odehraného; druhý segment
#: URL je ten parametr. Odpovídá ``cache-control: max-age=60`` (archiv 600).
_ODDS_URL_UPCOMING = BASE_URL + "/match-odds-old/{match_id}/0/ou/1/en/"


def fetch_bookmaker_odds(
    match_id: str,
    tries: int | None = None,
    goal_lines: Iterable[float] | None = None,
    *,
    upcoming: bool = False,
) -> list[dict] | None:
    """Kurzy O/U jednoho zápasu, řádek na (linii, sázkovku).

    Vrací ``None``, když se ani po ``tries`` pokusech nepodařilo stáhnout —
    záměrně jinak než prázdný seznam, který znamená „staženo, ale kurzy nejsou“.
    Ten rozdíl je podstatný: prázdný výsledek je platná odpověď (zápas kurzy
    nemá), zatímco ``None`` je selhání, které se má vypsat a znovu zkusit.

    ``goal_lines`` omezí, které linie se vrátí. **Nešetří to zdroj** — endpoint
    posílá všechny linie od 1.5 do 12.5 jedním dotazem a filtr se uplatní až
    tady; šetří to místo v databázi. Výchozí je ``scrape.goal_lines``
    z `config.yaml`. Explicitně předané prázdno znamená „ber všechny linie“.

    ``upcoming=True`` čte kurzy **nadcházejícího** zápasu (záloha OddsPortalu,
    `scripts.pipeline.upcoming_odds`). Tabulka má tentýž tvar jako archiv.
    Trh 60 minut ověřen 4. 11. 2026 souběhem s OddsPortalem (scope Full Time)
    na 4 zápasech: Betano, Chance a Tipsport 72/72 kombinací (zápas × linie
    × sázkovka) na setinu stejně, **i na sudých liniích (4.5, 8.5 …)**, kde se
    trh včetně prodloužení liší o desetiny až celé jednotky kurzu; iFortuna
    14/24 s rozdíly ±0,01–0,2 na lichých i sudých = pohyb kurzu za 13 minut
    mezi staženími. Stránka trh nepojmenuje, takže se to ověřit při každém
    stažení nedá — hlídá jen `bt.mixed_market_check()`.
    """
    if goal_lines is None:
        goal_lines = get_setting("scrape.goal_lines")
    allowed = {float(x) for x in goal_lines} if goal_lines else None
    if tries is None:
        tries = get_setting("scrape.tries")

    url = (_ODDS_URL_UPCOMING if upcoming else _ODDS_URL).format(match_id=match_id)
    for attempt in range(tries):
        try:
            resp = requests.get(
                url,
                headers={"User-Agent": USER_AGENT, "X-Requested-With": "XMLHttpRequest"},
                timeout=30,
            )
            resp.raise_for_status()
            soup = BeautifulSoup(resp.json().get("odds", ""), "html.parser")

            rows = []
            for tr in soup.select("table.table-main tbody tr"):
                line_td = tr.select_one("td.table-main__doubleparameter")
                odds_td = tr.select("td.table-main__detail-odds[data-odd]")
                book_a = tr.select_one("td.h-text-left a")
                if not (line_td and len(odds_td) >= 2 and book_a):
                    continue
                try:
                    line = float(line_td.get_text(strip=True))
                    if allowed is not None and line not in allowed:
                        continue
                    rows.append({
                        "betexplorer_match_id": match_id,
                        "bookmaker": book_a.get_text(strip=True),
                        "goal_line": line,
                        # Pořadí sloupců na stránce: první over, druhý under.
                        "over": float(odds_td[0]["data-odd"]),
                        "under": float(odds_td[1]["data-odd"]),
                    })
                except ValueError:
                    # Řádek bez číselné linie nebo kurzu (hlavička, oddělovač).
                    pass
            return rows
        except Exception:
            if attempt == tries - 1:
                return None
            time.sleep(3 * (attempt + 1))
    return None


def scrape_bookmaker_odds(
    match_ids: Iterable[str],
    *,
    delay_s: float | None = None,
    goal_lines: Iterable[float] | None = None,
    progress_every: int = 100,
) -> tuple[pd.DataFrame, list[str]]:
    """Stáhne kurzy pro zadané zápasy. Vrací ``(DataFrame, seznam nestažených)``.

    Nestažené zápasy se **vrací, ne zamlčují** — volající se má rozhodnout,
    jestli je zkusí znovu, ne zjistit až z chybějících řádků v databázi.
    """
    if delay_s is None:
        delay_s = get_setting("scrape.delay_s")
    match_ids = list(match_ids)
    rows: list[dict] = []
    failed: list[str] = []
    started = time.time()

    for i, match_id in enumerate(match_ids, 1):
        got = fetch_bookmaker_odds(match_id, goal_lines=goal_lines)
        if got is None:
            failed.append(match_id)
        else:
            rows.extend(got)
        if progress_every and i % progress_every == 0:
            elapsed = time.time() - started
            print(f"  {i}/{len(match_ids)}  řádků={len(rows)}  chyb={len(failed)}  "
                  f"{elapsed:.0f}s  ETA {elapsed / i * (len(match_ids) - i):.0f}s", flush=True)
        time.sleep(delay_s)

    columns = ["betexplorer_match_id", "bookmaker", "goal_line", "over", "under"]
    return pd.DataFrame(rows, columns=columns), failed


# ---------------------------------------------------------------------------
# Nadcházející zápasy — ZÁLOHA kurzů OddsPortalu (rozhodnuto 4. 11. 2026)
#
# Hlavním zdrojem kurzů na nadcházející zápasy zůstává OddsPortal. BetExplorer
# se ptá jen na zápasy, ke kterým OddsPortal nic nestáhl
# (`scripts.pipeline.upcoming_odds.scrape`). Zátěž: výpis ligy 1 dotaz + kurzy
# 1 dotaz na zápas; poslední den v měsíci navíc sitemapa a stránka domácího
# týmu za každý zápas, který ve výpisu chybí. Všechno čisté cesty bez query
# parametru — `robots.txt` zakazuje jen vzory s ``?``.
#
# Do 4. 11. 2026 platil závěr ze 17. 9. „pre-match kurzy BetExplorer nemá
# vůbec". Byl to přípravný zápas tři dny dopředu, kdy kurzy ještě nebyly
# vypsané; v sezóně je mají zápasy ~16 h dopředu (~40 h ještě ne).
# ---------------------------------------------------------------------------

#: Výpis nadcházejících zápasů ligy. Server-rendered; ukazuje základní část
#: a **aktuální kalendářní měsíc** v zóně stránky. Jiný měsíc jen přes
#: ``?month=``, který `robots.txt` zakazuje — proto `fetch_team_fixtures()`.
_FIXTURES_URL = BASE_URL + "/hockey/usa/nhl/fixtures/"

#: Nadcházející zápasy jednoho týmu: plné datum s rokem, přes přelom měsíce.
_TEAM_FIXTURES_URL = BASE_URL + "/hockey/team/{slug}/{team_id}/fixtures/"

#: Zóna, ve které BetExplorer bez přihlášení píše data a časy: pevně UTC+1
#: (ne Europe/Prague — v létě se neposouvá). Proti ní se čte „Today“.
PAGE_TZ = "Etc/GMT-1"

#: ``Today 23:00`` | ``Tomorrow 01:30`` | ``06.11. 01:00`` | ``06.11.2026 01:00``
_FIXTURE_DT_RE = re.compile(
    r"^(?:(Today|Tomorrow)|(\d{1,2})\.(\d{1,2})\.(\d{4})?)\s*(\d{1,2}:\d{2})$"
)

FIXTURE_COLUMNS = ["betexplorer_match_id", "home_team", "away_team",
                   "date_page", "time_page"]


def page_today() -> date:
    """Dnešní datum v zóně stránky (`PAGE_TZ`)."""
    return pd.Timestamp.now(tz=PAGE_TZ).date()


def fixture_datetime(text: str, today: date) -> tuple[date, str] | None:
    """Datum a čas zápasu z výpisu → ``(datum, "HH:MM")``; nečitelné → ``None``.

    Datum bez roku (``"02.01. 01:00"``) dostane rok, se kterým leží nejblíž
    ``today`` — jinak by na Silvestra vyšlo o rok zpátky (stejné pravidlo
    jako `oddsportal._date_header`). ``today`` je den v zóně stránky.
    """
    m = _FIXTURE_DT_RE.match(" ".join(str(text).split()))
    if not m:
        return None
    rel, day, month, year, hhmm = m.groups()
    if rel:
        return today + timedelta(days=1 if rel == "Tomorrow" else 0), hhmm
    years = [int(year)] if year else [today.year - 1, today.year, today.year + 1]
    candidates = []
    for y in years:
        try:
            candidates.append(date(y, int(month), int(day)))
        except ValueError:
            pass
    if not candidates:
        return None
    return min(candidates, key=lambda d: abs((d - today).days)), hhmm


def parse_fixtures(html: str, today: date | None = None) -> pd.DataFrame:
    """Výpis ``/hockey/usa/nhl/fixtures/`` (HTML) → nadcházející zápasy. Bez sítě.

    Čas stojí jen v prvním řádku skupiny zápasů se stejným začátkem, další
    řádky ho dědí. Nečitelný čas se **nedědí**: zápasy pod ním dostanou
    ``date_page`` = ``None`` a viditelně se nespárují, místo aby tiše převzaly
    datum předchozí skupiny.
    """
    today = today or page_today()
    rows, current = [], None
    for tr in BeautifulSoup(html, "html.parser").select("table.table-main tr"):
        link = tr.select_one("a.in-match")
        if link is None:
            continue
        cell = tr.select_one("td.table-main__datetime")
        when = cell.get_text(" ", strip=True) if cell else ""
        if when:
            current = fixture_datetime(when, today)
        teams = [s.get_text(strip=True) for s in link.select("span")]
        match_id = match_id_from_url(link.get("href", ""))
        if len(teams) < 2 or match_id is None:
            continue
        rows.append({
            "betexplorer_match_id": match_id,
            "home_team": teams[0],
            "away_team": teams[1],
            "date_page": current[0] if current else None,
            "time_page": current[1] if current else None,
        })
    return pd.DataFrame(rows, columns=FIXTURE_COLUMNS)


def fetch_fixtures() -> pd.DataFrame:
    """Nadcházející zápasy ligy z čisté cesty ``/hockey/usa/nhl/fixtures/`` — 1 dotaz."""
    return parse_fixtures(_get(_FIXTURES_URL))


def parse_team_fixtures(html: str, today: date | None = None) -> pd.DataFrame:
    """Stránka ``/hockey/team/{slug}/{team_id}/fixtures/`` (HTML) → zápasy. Bez sítě.

    Datum je plné, s rokem (``"01.12.2026 01:00"``), a výpis sahá přes přelom
    měsíce. Pořadí buněk je domácí, hosté (tým sám je v ``<strong>``, soupeř
    v odkazu). Odkaz na zápas se hledá podle tvaru URL, ne podle pořadí —
    prvním odkazem v řádku bývá soupeř.
    """
    today = today or page_today()
    rows = []
    for tr in BeautifulSoup(html, "html.parser").select("table.table-main tr"):
        cells = tr.find_all("td")
        if len(cells) < 4:
            continue
        m = next((mm for mm in (_TEAM_MATCH_RE.match(a["href"])
                                for a in tr.select("a[href]")) if mm), None)
        if m is None:
            continue
        when = fixture_datetime(cells[-1].get_text(" ", strip=True), today)
        rows.append({
            "betexplorer_match_id": m.group(2),
            "home_team": cells[1].get_text(" ", strip=True),
            "away_team": cells[2].get_text(" ", strip=True),
            "date_page": when[0] if when else None,
            "time_page": when[1] if when else None,
        })
    return pd.DataFrame(rows, columns=FIXTURE_COLUMNS)


def fetch_team_fixtures(teams: Iterable[str], delay_s: float = 0.7) -> pd.DataFrame:
    """Nadcházející zápasy vyjmenovaných týmů (plné názvy) ze stránek týmů.

    Záchrana pro zápasy, které výpis ligy nemá — **poslední den v měsíci**
    v něm chybí noční zápasy, protože v zóně stránky už patří do dalšího
    měsíce (30. 11. 2026: 1 zápas ze 6). Dotazy: sitemapa + jeden na tým
    (+ 1–2, kdyby šlo o dvojznačné Toronto, viz `nhl_team_pages`).
    """
    name_to_abbr = {name: abbr for abbr, name in TEAM_MAP.items()}
    abbrs = sorted({name_to_abbr[t] for t in teams if t in name_to_abbr})
    if not abbrs:
        return pd.DataFrame(columns=FIXTURE_COLUMNS)
    pages = nhl_team_pages(abbrs)
    frames = []
    for i, row in enumerate(pages.itertuples()):
        if i:
            time.sleep(delay_s)
        frames.append(parse_team_fixtures(
            _get(_TEAM_FIXTURES_URL.format(slug=row.slug, team_id=row.team_id))))
    return (pd.concat(frames, ignore_index=True)
            .drop_duplicates("betexplorer_match_id")
            .reset_index(drop=True))


def matches_to_scrape(
    engine,
    season: str,
    *,
    days_back: int | None = None,
    today=None,
) -> pd.DataFrame:
    """Které zápasy sezóny je potřeba stáhnout — místo celé sezóny pokaždé.

    Vrací sloupce ``betexplorer_match_id``, ``date`` a ``reason``.

    Vybírají se zápasy, které:

    * v ``l0.bet_course_bookmaker`` **ještě nemají** ani jeden řádek, nebo
    * se odehrály během posledních ``days_back`` dnů.

    Ten druhý důvod existuje proto, že sázkovky dokotovávají kurzy ještě chvíli
    kolem zápasu. **Starší odehraný zápas se úmyslně nikdy neptá znovu** — jeho
    kurzy jsou navždy hotové, takže opakovaný dotaz je čistá zátěž pro zdroj
    i pro nás. Denní běh se tím z 1 312 dotazů smrskne na jednotky až desítky.

    Pozn.: ``l0.game_list`` obsahuje jen **odehrané** zápasy. Kurzy na
    nadcházející zápasy jsou jiná úloha (produkce) a berou se ze stránky
    fixtures, ne odsud.
    """
    if days_back is None:
        days_back = get_setting("scrape.days_back")
    today = pd.Timestamp(today).normalize() if today is not None else pd.Timestamp.today().normalize()
    cutoff = today - pd.Timedelta(days=days_back)

    games = pd.read_sql(
        "select game_id as betexplorer_match_id, date from l0.game_list where season = %(s)s",
        engine, params={"s": season},
    )
    games["date"] = pd.to_datetime(games["date"])

    if _table_exists(engine, "l0.bet_course_bookmaker"):
        have = set(pd.read_sql(
            "select distinct betexplorer_match_id from l0.bet_course_bookmaker", engine,
        )["betexplorer_match_id"])
    else:
        # První běh — tabulka ještě neexistuje, takže chybí úplně všechno.
        have = set()

    games["missing"] = ~games["betexplorer_match_id"].isin(have)
    # Okno musí mít OBĚ meze. Se samotným `>= cutoff` nabral běh s datem
    # uprostřed sezóny i všechny zápasy PO tom dni — na živé sezóně by se to
    # neprojevilo (v `game_list` jsou jen odehrané zápasy), ale při zpětném
    # běhu to stáhne zbytek sezóny.
    games["recent"] = (games["date"] >= cutoff) & (games["date"] <= today)

    out = games[games["missing"] | games["recent"]].copy()
    out["reason"] = np.where(out["missing"], "chybí kurzy", f"odehráno do {days_back} dnů")
    return out[["betexplorer_match_id", "date", "reason"]].sort_values("date").reset_index(drop=True)


def _table_exists(engine, qualified_name: str) -> bool:
    """Existuje tabulka? (``to_regclass``, funguje i pro `schema.tabulka`)"""
    with engine.connect() as conn:
        return bool(conn.execute(
            text("select to_regclass(:t) is not null"), {"t": qualified_name}
        ).scalar())


def _assert_bijection(cand: pd.DataFrame, expected_rows: int, *,
                      allow_unmatched: bool = False) -> None:
    """Spadne, pokud párování BetExplorer ↔ NHL ID není vzájemně jednoznačné.

    🔴 **Radši chyba než tiše prohozený zápas.** Pittsburgh–Florida hráli
    4. a 5. 4. 2026 a párování podle pořadí je prohodilo: L1 přilepila skóre
    5:2 zápasu, který skončil 9:4. Nic to tehdy neohlásilo.

    :param expected_rows: kolik zápasů BetExploreru se mělo spárovat
    :param allow_unmatched: zápas bez protějšku chybou není (vypisuje ho
        volající). Nejednoznačnost chybou zůstává vždy — ta znamená
        prohozené skóre, ne zpoždění zdroje.
    :raises RuntimeError: se soupisem všech nalezených nejednoznačností
    """
    per_be = cand.groupby("betexplorer_match_id").size()
    per_nhl = cand.groupby("game_id").size()
    problems = []
    if per_be.size != expected_rows and not allow_unmatched:
        problems.append(f"bez protějšku zůstalo {expected_rows - per_be.size} zápasů BetExploreru")
    if (per_be > 1).any():
        problems.append(f"{(per_be > 1).sum()} zápasů BetExploreru má víc protějšků")
    if (per_nhl > 1).any():
        problems.append(f"{(per_nhl > 1).sum()} NHL ID je přiřazeno víc než jednou")
    if problems:
        raise RuntimeError("Párování BetExplorer → NHL ID není bijekce: " + "; ".join(problems))
