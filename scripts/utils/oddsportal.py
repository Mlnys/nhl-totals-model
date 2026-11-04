"""Kurzy z OddsPortalu — zdroj pro **nadcházející** zápasy.

Historie kurzů se bere z BetExploreru (`l0.bet_course_bookmaker`), protože
u odehraných zápasů je dostupná prostým `requests`. OddsPortal má jinou roli:
je to zdroj kurzů na zápasy, které se teprve odehrají, tedy jediné, na co se
reálně sází.

Prověřeno živě 4. 9. 2026 — a je dobře, že se to prověřilo, protože se
OddsPortal mezitím přepsal a **scraper zapsaný v notebooku přestal fungovat**:

=====================================  =====================================
co měl původní notebook                jak to je dnes
=====================================  =====================================
``div[data-testid=                     ``data-testid`` na stránce **není
"over-under-collapsed-row"]``          ani jednou** (0 výskytů v celém HTML);
                                       tabulka je obyčejná ``<table>``
``p[data-testid=                       kurz je ``<p class="font-bold">``
"odd-container-default"]``             v buňce ``<td>``
fragment ``…:over-under;2``            trh se dnes jmenuje ``O/U``,
                                       tedy ``…:O/U;2``
seznam URL vypsaný ručně               ``/hockey/usa/nhl/`` vrátí 32
                                       nadcházejících zápasů i s event ID
=====================================  =====================================

Kdyby se to nezkontrolovalo, scraper by nespadl — vrátil by prázdný DataFrame
a produkce by tiše nenavrhla žádnou sázku.

Co se naměřilo
--------------

**Sbalený řádek ukazuje MAXIMUM, ne průměr.** Rozbalením řádku a porovnáním
s kurzy jednotlivých sázkovek: **66/66 shoda s maximem** (34 dvojic na fotbale,
32 na NHL). Maximum se navíc bere na **každé straně zvlášť** — u linie 2.5 byl
over nejvyšší u Betana (1.75) a under u Chance/Fortuny/Tipsportu (2.19),
přičemž Betano mělo na underu jen 2.10. To je přesně sémantika
:func:`scripts.utils.betting.best_odds`, takže se historie a produkce
v tomhle bodě nerozcházejí.

Shoda s průměrem vyšla 31/66, ale jen na liniích, kde mají všechny sázkovky
tentýž kurz — tam maximum a průměr splývají a nic to nerozlišuje.

⚠️ **Sbalený řádek platil do 2. 11. 2026.** Od 3. 11. je u NHL prázdný
(``0 | - | - | -``): české sázkovky OddsPortal přeřadil do sekce „Betting
Exchanges", která se objeví jen pod rozbalenou linií
(:func:`_read_exchange_books`). Produkce čte po sázkovkách
(:func:`fetch_bookmaker_odds`, ``scrape_many(…, with_bookmakers=True)``),
takže sbalený řádek nepotřebuje; :func:`fetch_over_under` s dnešní stránkou
nevrátí nic. Když OddsPortal nedodá kurzy vůbec, zápasy dohledá záloha
z BetExploreru (`scripts.pipeline.upcoming_odds.scrape`).

**OddsPortal sleduje tytéž čtyři české sázkovky jako BetExplorer**
(Betano.cz, Chance.cz, iFortuna.cz, Tipsport.cz) — stránka je geolokovaná.

Trh 60 minut
------------

⚠️ Nejdražší detail celého projektu — viz `docs/ARCHITECTURE.md`, invariant
„Trh je 60 minut". Záměna obou trhů edge nezlikviduje nápadně, jen tiše.
OddsPortal nabízí u hokeje obě varianty jako podzáložky a rozlišuje je číslo
ve fragmentu URL:

======  ==================  ===========================================
``;2``  Full Time           **základní hrací doba, 60 minut** ← chceme
``;1``  FT including OT     včetně prodloužení a nájezdů
======  ==================  ===========================================

Že to není formalita: na zápase Buffalo–Montreal mělo **9 z 11 společných
linií odlišné kurzy** — např. linie 4.5 měla ``O=1.35 / U=3.45`` na 60 minut,
ale ``O=1.23 / U=4.54`` včetně prodloužení. Přesně ten směr, který dává smysl
(s prodloužením padne gólů víc), takže se tím dá i ověřit, že čteme, co si
myslíme.

Proto :func:`fetch_over_under` scope **kontroluje** a při neshodě vyhodí
:class:`ScopeError`. Původní scraper na špatné záložce nespadl — jen tiše
vrátil jiný trh.

Zdvořilost
----------

``robots.txt`` OddsPortalu zakazuje ``*/feed/*`` a řadu ``*/ajax-*/*`` cest,
tedy právě ty, přes které si SPA dotahuje data; zakázané jsou i archivní
sezóny (vzory ``*-2024*`` až ``*-1998*``). Tenhle modul proto **sám nevolá
žádný endpoint** — otevírá jen běžné cesty (``/hockey/usa/nhl/`` a stránky
zápasů), které zakázané nejsou.

⚠️ **Neznamená to, že na jejich server nedopadne nic zakázaného.** Prohlížeč,
který řídíme, si při vykreslení stránky zápasu vyžádá i cesty ze zakázaného
seznamu — naměřeno 6. 9. 2026 přes CDP: ``/proxy/ajax-event-data-shell/…``,
``/proxy/ajax-event-last-results/…``, ``/proxy/feed/postmatch-score/….dat``,
``/proxy/match-event/….dat`` a další, celkem 14 na jednu stránku zápasu.
Obhajitelné to je (přesně totéž udělá prohlížeč člověka a ``robots.txt`` mluví
o adresách, které si robot vyžádá sám, ne o podřízených zdrojích stránky) —
a je to ostatně důvod, proč se řídí prohlížeč místo volání endpointů. Ale
tvrdit „nic zakázaného se nestahuje" by bylo nepravdivé.

Objem — naměřeno 6. 9. 2026, ne odhadnuto:

=========================================  ==========  =============  ========
načtení                                    HTTP dotazů  z toho na OP   bajtů
=========================================  ==========  =============  ========
přehled ligy (první v session)                    144            118  1,56 MB
stránka zápasu (další v téže session)             146            114  0,21 MB
**hrací den = 1 výpis + ≤ 16 zápasů**       **≈ 2 400**    **≈ 1 950**  **≈ 5 MB**
=========================================  ==========  =============  ========

Dřívější údaj „≤ 17 dotazů denně" byl o dva řády vedle — počítal **stránky**,
ne dotazy. Absolutně je to pořád málo: 17 zobrazení stránek denně je běžná
návštěva jednoho člověka a ten vygeneruje tytéž podřízené dotazy. Stránka
odpovídá ``cache-control: max-age=30`` a ``x-cache: uncached``, takže
**dolehne na jejich server**; server je prostý ``nginx``, bez Cloudflare,
bez ``Crawl-delay`` a bez hlaviček s limitem. Cache uvnitř jedné session
funguje (1,56 MB → 0,21 MB na další stránku), takže **jedna session na běh**
je výrazně levnější než prohlížeč na zápas.

Jako u BetExploreru platí: nízké riziko je dané **objemem, ne neviditelností**.
Stránka si o návštěvě sbírá Google Analytics, GTM i Microsoft Clarity
(nahrávání relací), takže headless klient bez pohybu myší, který scrolluje
v přesně pravidelných intervalech a pak navštíví 16 stránek přesně po 2 s,
je v jejich datech rozpoznatelný vzorec. Nikdo se do toho nemá důvod dívat —
ale „nepozná se to" tvrdit nelze, a **tenhle modul se o to ani nepokouší**:
:func:`make_driver` `navigator.webdriver` neskrývá.

⚠️ **Chování prohlížeče se nemaskuje.** Modul nevolá žádný z endpointů, které
``robots.txt`` zakazuje (``*/feed/*``, ``*/ajax-*/*``) — otevírá jen běžné
cesty a nechá stránku, ať si své zdroje vyžádá sama, přesně jako prohlížeč
člověka. Zdrženlivost je v **objemu a tempu**, ne ve vydávání se za někoho
jiného.

Použití::

    from scripts.utils import oddsportal as op

    with op.driver() as d:
        games = op.fetch_upcoming(d)                 # 1 dotaz
        games = op.next_game_day(games)              # nejbližší hrací den
        odds  = op.scrape_many(d, games)             # 1 dotaz na zápas
"""

from __future__ import annotations

import contextlib
import logging
import re
import time
from datetime import date, datetime

import pandas as pd
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from scripts.utils.config import get_setting
from scripts.utils.teams import TEAM_MAP

logger = logging.getLogger(__name__)

BASE_URL = "https://www.oddsportal.com"

#: Přehled ligy = nadcházející zápasy. Čistá cesta, robots.txt ji nezakazuje.
NHL_URL = f"{BASE_URL}/hockey/usa/nhl/"

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"
)

#: Scope = podzáložka trhu. Viz oddíl „Trh 60 minut" v docstringu modulu.
SCOPE_FULL_TIME = 2
SCOPE_INCLUDING_OT = 1

#: Popisky podzáložek, podle kterých se pozná, že stránka vůbec obě nabízí.
#:
#: **Po jazycích.** Naměřeno 29. 9. 2026: když session nezačne přehledem ligy,
#: ukáže OddsPortal podzáložky polsky, přestože zbytek stránky je anglicky.
#: Kontrola hledající jen „Full Time" pak hlásila `ScopeError` u správného
#: trhu. Neznámý jazyk je dál `ScopeError` — nový popisek se musí ověřit,
#: ne odhadnout.
SCOPE_LABELS = {
    "en": {SCOPE_FULL_TIME: "Full Time", SCOPE_INCLUDING_OT: "FT including OT"},
    "pl": {SCOPE_FULL_TIME: "Regulaminowy czas gry (FT)",
           SCOPE_INCLUDING_OT: "Regulaminowy czas gry (FT) z dogrywkami (OT)"},
}

_MATCH_HREF_RE = re.compile(
    r"^/hockey/h2h/([a-z0-9-]+)-([A-Za-z0-9]{8})/([a-z0-9-]+)-([A-Za-z0-9]{8})/#([A-Za-z0-9]{8})$"
)
_DATE_HDR_RE = re.compile(r"^\d{2} [A-Z][a-z]{2} 20\d{2}$")
#: V den zápasu píše přehled místo data „Today, 29 Sep" / „Tomorrow, 30 Sep"
#: — **bez roku**. Naměřeno 29. 9. 2026, první herní den sezóny.
_REL_DATE_HDR_RE = re.compile(r"^(?:Yesterday|Today|Tomorrow), (\d{1,2} [A-Z][a-z]{2})$")
_TIME_RE = re.compile(r"^(\d{2}:\d{2})")
_LINE_RE = re.compile(r"^Over/Under\s*([+-]?[\d.]+)$")
_NUM_RE = re.compile(r"^\d+\.\d+$")
#: Nadpis sekce, kam OddsPortal 3. 11. 2026 přeřadil české sázkovky.
_EXCHANGES = "Betting Exchanges"

_UPCOMING_COLUMNS = [
    "event_id", "match_url", "home_team", "away_team",
    "date_page", "time_page", "starts_page",
]
_ODDS_COLUMNS = [
    "event_id", "goal_line", "over_odds", "under_odds", "n_bookmakers", "payout",
]
_BOOK_COLUMNS = ["event_id", "goal_line", "bookmaker", "over_odds", "under_odds"]


class ScopeError(RuntimeError):
    """Stránka neukazuje trh, o který jsme si řekli.

    Vzniká, když se po kliknutí na Over/Under nedostaneme na scope 60 minut.
    Je to schválně tvrdá chyba: tiše vrácený trh včetně prodloužení by
    zlikvidoval edge, aniž by cokoli spadlo.
    """


# ---------------------------------------------------------------------------
# Prohlížeč
# ---------------------------------------------------------------------------

def make_driver(headless: bool = True) -> webdriver.Chrome:
    """Headless Chrome s parametry, na kterých bylo ověřování dělané."""
    opts = Options()
    if headless:
        opts.add_argument("--headless=new")
    # 🔴 `--disable-blink-features=AutomationControlled` tu SCHVÁLNĚ NENÍ.
    # Dělal jedinou věc: `navigator.webdriver` hlásil `False` místo `True`.
    # Změřeno, že na funkci nezáleží — bez něj se načte totéž. Byl to tedy
    # řádek s nulovým přínosem, který se jako jediný v projektu dal číst jako
    # maskování automatizace. Nepřidávat zpátky.
    for arg in (
        "--disable-gpu",
        "--no-sandbox",
        "--window-size=1920,2400",
        "--lang=en-US",
        f"--user-agent={USER_AGENT}",
    ):
        opts.add_argument(arg)
    return webdriver.Chrome(options=opts)


@contextlib.contextmanager
def driver(headless: bool = True):
    """Kontextový manažer nad :func:`make_driver` — vždy zavře prohlížeč."""
    d = make_driver(headless=headless)
    try:
        yield d
    finally:
        d.quit()


def _accept_cookies(d) -> None:
    """Odklikne cookie lištu, pokud je. Bez toho překrývá spodek stránky."""
    for el in d.find_elements(By.CSS_SELECTOR, "#onetrust-accept-btn-handler"):
        try:
            el.click()
            time.sleep(1)
            return
        except Exception:  # noqa: BLE001 — lišta zmizí sama, není to chyba
            pass


def _click(d, text: str, wait: float = 3.0) -> bool:
    """Klikne na první element s přesně tímhle textem."""
    for el in d.find_elements(By.XPATH, f"//*[normalize-space(text())='{text}']"):
        try:
            d.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            time.sleep(0.3)
            el.click()
            time.sleep(wait)
            return True
        except Exception:  # noqa: BLE001 — překrytý element, zkus další
            continue
    return False


# ---------------------------------------------------------------------------
# Seznam nadcházejících zápasů
# ---------------------------------------------------------------------------

def fetch_upcoming(d, url: str = NHL_URL, wait_s: int | None = None) -> pd.DataFrame:
    """Nadcházející zápasy z přehledu ligy — jeden dotaz.

    Nahrazuje ruční vypisování URL do notebooku. Naměřeno 4. 9. 2026: **32
    zápasů** od 29. 9. do 11. 10. 2026, každý s trvalým osmiznakovým
    ``event_id`` a odkazem, ze kterého se sestaví adresa stránky zápasu.

    :returns: DataFrame se sloupci ``event_id``, ``match_url``, ``home_team``,
        ``away_team``, ``date_page``, ``time_page``, ``starts_page``.
        Prázdný (ale otypovaný) DataFrame, když stránka nic nenabízí — mimo
        sezónu je to správná odpověď, ne chyba.

    ⚠️ ``date_page`` a ``time_page`` jsou v **zóně prohlížeče**, ne v zóně
    zápasu. Zápas v 01:00 SEČ je večerní zápas předchozího dne východního času.
    Platí tu tedy totéž pravidlo jako u BetExploreru: **datum se nesmí použít
    jako klíč ani jako jediný spojovací sloupec** — párovat přes NHL API na
    dvojici týmů s posunem 0 nebo +1 den.
    """
    wait_s = wait_s if wait_s is not None else get_setting("oddsportal.wait_s")
    d.get(url)
    time.sleep(5)
    _accept_cookies(d)
    for _ in range(6):
        d.execute_script("window.scrollBy(0, 2000);")
        time.sleep(1.2)

    games = parse_upcoming(d.page_source)
    if games.empty:
        logger.info("OddsPortal: přehled ligy nevrátil žádný zápas (mimo sezónu?)")
    return games


def _date_header(text: str, today: date | None = None) -> tuple[bool, date | None]:
    """Je ``text`` hlavička skupiny zápasů, a na jaký den?

    Dva tvary: ``"01 Oct 2026"`` a v den zápasu ``"Today, 29 Sep"`` nebo
    ``"Tomorrow, 30 Sep"``. Druhému chybí rok — doplní se tak, aby datum
    leželo co nejblíž dnešku; jinak by „Tomorrow, 01 Jan" na Silvestra vyšlo
    o rok zpátky.

    🔴 Druhý tvar se do 29. 9. 2026 neznal: přehled se zkoušel jen na
    zápasech víc než den dopředu. V první herní den pak dnešní zápasy neměly
    datum a nespárovaly se s NHL API, takže se nestáhl žádný kurz. Vidět to
    bylo jen proto, že `upcoming_odds.scrape()` bere seznam dne z NHL API
    a hlásí, co na OddsPortalu nenašel.

    :returns: ``(False, None)``, když to hlavička není; ``(True, None)``, když
        je, ale datum nejde přečíst — zápasy pod ní se pak viditelně
        nespárují, místo aby tiše zdědily datum předchozí skupiny.
    """
    if _DATE_HDR_RE.match(text):
        try:
            return True, datetime.strptime(text, "%d %b %Y").date()
        except ValueError:
            return True, None
    m = _REL_DATE_HDR_RE.match(text)
    if not m:
        return False, None
    today = today or date.today()
    kandidati = []
    for rok in (today.year - 1, today.year, today.year + 1):
        with contextlib.suppress(ValueError):
            kandidati.append(datetime.strptime(f"{m.group(1)} {rok}", "%d %b %Y").date())
    if not kandidati:
        return True, None
    return True, min(kandidati, key=lambda d: abs((d - today).days))


def parse_upcoming(html: str, today: date | None = None) -> pd.DataFrame:
    """Přehled ligy (HTML) → seznam zápasů. Bez prohlížeče a bez sítě.

    Odděleno od :func:`fetch_upcoming`, aby šlo parsování ověřit na uložené
    stránce — bez dalšího načtení cizího serveru.

    :param today: kvůli doplnění roku u hlaviček „Today, …"; ``None`` = dnes
    """
    soup = BeautifulSoup(html, "html.parser")
    rows, seen = [], set()
    current_text, current_date = None, None

    # Datum je v DOM jako hlavička nad skupinou zápasů, ne v samotném řádku,
    # takže se prochází sekvenčně a drží se poslední viděná hlavička.
    for el in soup.find_all(["div", "a", "span", "p"]):
        text = el.get_text(" ", strip=True)
        je_hlavicka, den = _date_header(text, today)
        if je_hlavicka:
            current_text, current_date = text, den
            continue
        if el.name != "a" or not el.get("href"):
            continue
        m = _MATCH_HREF_RE.match(el["href"])
        if not m or m.group(5) in seen:
            continue
        seen.add(m.group(5))

        label = re.sub(r"\s+", " ", text)
        tm = _TIME_RE.match(label)
        start = tm.group(1) if tm else None
        teams = label[len(start):].strip() if start else label
        home, _, away = teams.partition(" - ")

        rows.append({
            "event_id": m.group(5),
            "match_url": BASE_URL + el["href"],
            "home_team": TEAM_MAP.get(home.strip(), home.strip()),
            "away_team": TEAM_MAP.get(away.strip(), away.strip()),
            "date_page": current_date,
            "time_page": start,
            "starts_page": current_text,
        })

    if not rows:
        return pd.DataFrame(columns=_UPCOMING_COLUMNS)
    return pd.DataFrame(rows, columns=_UPCOMING_COLUMNS)


def pair_with_nhl_schedule(games: pd.DataFrame, sched: pd.DataFrame, *,
                           zdroj: str = "OddsPortal") -> pd.DataFrame:
    """Přiřadí zápasům z OddsPortalu jejich oficiální ``nhl_game_id``.

    Sesterská funkce k :func:`scripts.utils.betexplorer.pair_with_nhl_schedule`.
    Rozdíl je v tom, že u **nadcházejícího** zápasu neexistuje skóre, kterým by
    se dala nejednoznačnost rozhodnout — zbývá dvojice týmů a datum s posunem
    0 nebo +1 den.

    Naměřeno 4. 9. 2026 na prvních dnech sezóny 2026/27: NHL API má 29. 9. pět
    zápasů, OddsPortal z nich jeden na 29. 9. a čtyři na 30. 9., protože 01:00
    SEČ je ještě 29. 9. východního času. Dvojice týmů přitom seděly přesně
    včetně toho, kdo je doma.

    Totéž pravidlo páruje i výpis nadcházejících zápasů BetExploreru (záloha
    kurzů, `upcoming_odds.scrape_betexplorer`) — ``games`` pak nese ID zápasu
    BetExploreru ve sloupci ``event_id`` a ``zdroj`` jen upřesní hlášku.

    :raises RuntimeError: Když by některý zápas vyšel dvakrát. Radši chyba než
        tiše prohozený zápas — stejné pravidlo jako u BetExploreru.
    """
    cols = list(games.columns) + ["nhl_game_id", "date_et", "day_shift"]
    if games.empty or sched.empty:
        return pd.DataFrame(columns=cols)

    left = games.assign(_d=pd.to_datetime(games["date_page"]))
    right = sched.assign(_api=pd.to_datetime(sched["date_et"]))

    frames = []
    for shift in (0, 1):
        shifted = right.assign(_d=right["_api"] + pd.Timedelta(days=shift))
        hit = left.merge(shifted, on=["home_team", "away_team", "_d"],
                         how="inner", suffixes=("", "_api"))
        frames.append(hit.assign(day_shift=shift))
    cand = pd.concat(frames, ignore_index=True)
    if cand.empty:
        return pd.DataFrame(columns=cols)

    for key in ("event_id", "nhl_game_id"):
        dup = cand[key].duplicated(keep=False)
        if dup.any():
            raise RuntimeError(
                f"párování {zdroj} ↔ NHL API není jednoznačné, {key} se opakuje: "
                f"{sorted(cand.loc[dup, key].unique())}"
            )

    out = cand.drop(columns=[c for c in ("_d", "_api") if c in cand])
    out["date_et"] = pd.to_datetime(out["date_et"]).dt.date
    return out[[c for c in cols if c in out]].reset_index(drop=True)


def next_game_day(games: pd.DataFrame, today: date | None = None) -> pd.DataFrame:
    """Zápasy nejbližšího hracího dne — to jediné se denně sází.

    Bere první datum, které není v minulosti, a vrátí všechny zápasy toho dne.
    Za jeden hrací den je jich v NHL nejvýš 16.
    """
    if games.empty:
        return games
    today = today or date.today()
    future = games[games["date_page"].notna() & (games["date_page"] >= today)]
    if future.empty:
        return games.iloc[0:0]
    first = future["date_page"].min()
    return future[future["date_page"] == first].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Kurzy jednoho zápasu
# ---------------------------------------------------------------------------

def _read_collapsed(d) -> list[dict]:
    """Sbalené řádky tabulky O/U: linie, počet sázkovek, over, under, payout."""
    soup = BeautifulSoup(d.page_source, "html.parser")
    out = []
    for tr in soup.find_all("tr"):
        line = None
        for span in tr.find_all("span"):
            m = _LINE_RE.match(span.get_text(strip=True))
            if m:
                line = m.group(1)
                break
        if line is None:
            continue
        cells = tr.get_text("|", strip=True).split("|")
        nums = [c for c in cells if _NUM_RE.match(c)]
        counts = [c for c in cells if c.isdigit()]
        payout = [c for c in cells if c.endswith("%")]
        if len(nums) < 2:
            continue
        out.append({
            "line_label": line,
            "goal_line": float(line),
            "over_odds": float(nums[0]),
            "under_odds": float(nums[1]),
            "n_bookmakers": int(counts[-1]) if counts else None,
            "payout": payout[0] if payout else None,
        })
    return out


def _open_over_under(d, match_url: str, scope: int, wait_s: int) -> None:
    """Otevře stránku zápasu, přepne na Over/Under a **ověří scope**.

    Fragment v URL sám nestačí: při prvním načtení se tabulka nenaplní, dokud
    se na záložku neklikne. Proto se kliká a teprve pak se čte, jaký scope
    stránka hlásí zpátky ve fragmentu.
    """
    d.get(match_url)
    try:
        WebDriverWait(d, wait_s).until(EC.presence_of_element_located(
            (By.XPATH, "//*[normalize-space(text())='Over/Under']")))
    except Exception as exc:  # noqa: BLE001
        raise LookupError(
            f"{match_url}: záložka Over/Under se do {wait_s}s neobjevila — "
            "zápas nejspíš zatím nemá vypsané kurzy"
        ) from exc
    time.sleep(2)
    _accept_cookies(d)

    if not _click(d, "Over/Under", 3):
        raise LookupError(f"{match_url}: na záložku Over/Under se nedá kliknout")

    # Výchozí scope po kliknutí je Full Time; na jiný se musí kliknout zvlášť.
    if f":O/U;{scope}" not in d.current_url:
        for popisky in SCOPE_LABELS.values():
            if _click(d, popisky[scope], 4):
                break

    # Kontrola 1: fragment hlásí scope, který chceme.
    if f":O/U;{scope}" not in d.current_url:
        raise ScopeError(
            f"{match_url}: čekal jsem scope ';{scope}' "
            f"({SCOPE_LABELS['en'][scope]}), "
            f"ale URL hlásí {d.current_url.split('#')[-1]!r}"
        )

    # Kontrola 2: stránka vůbec obě varianty nabízí. Kdyby se struktura
    # změnila a čísla scope dostala jiný význam, tahle podmínka to zachytí —
    # samotné číslo ve fragmentu by se tvářilo správně dál.
    if _scope_language(d.page_source) is None:
        raise ScopeError(
            f"{match_url}: stránka nenabízí podzáložky „Full Time“ a „FT including "
            f"OT“ v žádném známém jazyce ({', '.join(SCOPE_LABELS)}) — nevím, "
            f"který trh čtu"
        )


def _scope_language(html: str) -> str | None:
    """V jakém jazyce stránka nabízí **obě** podzáložky trhu, nebo ``None``.

    Hledá se **přesný text prvku**, ne podřetězec celé stránky. Polský popisek
    základní doby je předponou popisku s prodloužením, takže prosté ``in``
    by „našlo" základní dobu i na stránce, která nabízí jen tu s prodloužením.
    """
    texty = {el.get_text(" ", strip=True)
             for el in BeautifulSoup(html, "html.parser").find_all(True)}
    for jazyk, popisky in SCOPE_LABELS.items():
        if all(p in texty for p in popisky.values()):
            return jazyk
    return None


def fetch_over_under(
    d,
    match_url: str,
    *,
    goal_lines=None,
    scope: int = SCOPE_FULL_TIME,
    wait_s: int | None = None,
) -> pd.DataFrame:
    """Nejlepší kurzy O/U jednoho zápasu — jeden řádek na linii.

    Hodnoty jsou **maximum přes sázkovky, na každé straně zvlášť** (naměřeno
    66/66, viz docstring modulu), takže odpovídají tomu, co nad historií počítá
    :func:`scripts.utils.betting.best_odds`.

    ⚠️ Čte sbalený řádek, který je od 3. 11. 2026 prázdný (sázkovky v sekci
    „Betting Exchanges") — s dnešní stránkou nevrátí nic. Produkce ho nevolá.

    :param goal_lines: Které linie nechat. ``None`` = ``scrape.goal_lines``
        z `config.yaml`, tedy tytéž, jaké se ukládají z BetExploreru.
    :param scope: :data:`SCOPE_FULL_TIME` (60 minut) nebo
        :data:`SCOPE_INCLUDING_OT`. Nesouhlas se zkontroluje.
    :raises ScopeError: Když stránka neukazuje žádaný trh.
    :raises LookupError: Když zápas nemá vypsané kurzy.
    """
    wait_s = wait_s if wait_s is not None else get_setting("oddsportal.wait_s")
    if goal_lines is None:
        goal_lines = get_setting("scrape.goal_lines")
    wanted = {float(x) for x in goal_lines} if goal_lines else None

    _open_over_under(d, match_url, scope, wait_s)

    rows = []
    for _ in range(int(wait_s / 2)):
        time.sleep(2)
        rows = _read_collapsed(d)
        if len(rows) > 1:
            break

    event_id = match_url.split("#")[-1].split(":")[0]
    out = [
        {"event_id": event_id, "goal_line": r["goal_line"],
         "over_odds": r["over_odds"], "under_odds": r["under_odds"],
         "n_bookmakers": r["n_bookmakers"], "payout": r["payout"]}
        for r in rows
        if wanted is None or r["goal_line"] in wanted
    ]
    if not out:
        logger.warning("OddsPortal: %s nevrátil žádnou z linií %s", match_url, sorted(wanted or []))
    return pd.DataFrame(out, columns=_ODDS_COLUMNS)


def fetch_bookmaker_odds(
    d,
    match_url: str,
    *,
    goal_lines=None,
    scope: int = SCOPE_FULL_TIME,
    wait_s: int | None = None,
) -> pd.DataFrame:
    """Kurzy po jednotlivých sázkovkách — rozbalí každý řádek zvlášť.

    Dražší než :func:`fetch_over_under` (klik navíc na každou linii), ale řekne
    **u které sázkovky** maximum je. Bez toho se nedá sázet: sbalený řádek
    jméno neuvádí.

    Stejná struktura jako `l0.bet_course_bookmaker`, takže se dá porovnávat
    přímo s BetExplorerem.

    Sázkovky se čtou z tabulky „Bookmakers" i ze sekce „Betting Exchanges"
    (:func:`_read_exchange_books`) — od 3. 11. 2026 jsou české sázkovky tam
    a sbalený řádek linie ukazuje ``0 | - | - | -``. Linie se proto berou
    z popisků (:func:`_line_labels`), ne z čísel sbaleného řádku.

    :raises LookupError: Když žádná linie nemá kurz žádné sázkovky — počítá
        se jako zápas bez kurzů (``max_consecutive_misses`` v
        :func:`scrape_many`), ne jako tichý prázdný výsledek.
    """
    wait_s = wait_s if wait_s is not None else get_setting("oddsportal.wait_s")
    if goal_lines is None:
        goal_lines = get_setting("scrape.goal_lines")
    wanted = {float(x) for x in goal_lines} if goal_lines else None

    _open_over_under(d, match_url, scope, wait_s)

    labels = []
    for _ in range(int(wait_s / 2)):
        time.sleep(2)
        labels = _line_labels(d)
        if len(labels) > 1:
            break

    event_id = match_url.split("#")[-1].split(":")[0]
    out = []
    for line_label in labels:
        goal_line = float(line_label)
        if wanted is not None and goal_line not in wanted:
            continue
        label = f"Over/Under {line_label}"
        els = d.find_elements(By.XPATH, f"//span[normalize-space(text())='{label}']")
        if not els:
            continue
        el = els[0]
        d.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
        time.sleep(0.4)
        try:
            el.click()
        except Exception:  # noqa: BLE001
            d.execute_script("arguments[0].click();", el)

        books = []
        for _ in range(8):
            time.sleep(1.2)
            books = _read_books(d, line_label)
            known = {b["bookmaker"] for b in books}
            books += [b for b in _read_exchange_books(d, line_label)
                      if b["bookmaker"] not in known]
            if books:
                break
        for b in books:
            out.append({"event_id": event_id, "goal_line": goal_line, **b})
        with contextlib.suppress(Exception):
            el.click()
            time.sleep(1.0)

    if not out:
        raise LookupError(
            f"{match_url}: žádná linie nemá kurz žádné sázkovky "
            f"(tabulka „Bookmakers“ ani sekce „{_EXCHANGES}“)"
        )
    return pd.DataFrame(out, columns=_BOOK_COLUMNS)


def _line_labels(d) -> list[str]:
    """Popisky linií v tabulce O/U (``+4.5`` …), i když sbalený řádek nemá kurzy."""
    soup = BeautifulSoup(d.page_source, "html.parser")
    out = []
    for tr in soup.find_all("tr"):
        for span in tr.find_all("span"):
            m = _LINE_RE.match(span.get_text(strip=True))
            if m:
                if m.group(1) not in out:
                    out.append(m.group(1))
                break
    return out


def _read_exchange_books(d, line_label: str) -> list[dict]:
    """Řádky sázkovek v sekci „Betting Exchanges" pod rozbalenou linií.

    Naměřeno 3. 11. 2026: OddsPortal přeřadil všechny čtyři české sázkovky
    z tabulky „Bookmakers" do sekce „Betting Exchanges". Sekce se objeví jen
    pod **rozbalenou** linií (sbaleno žádná, rozbalená linie jedna, přímo pod
    ní) a řádek vypadá takhle:
    ``Chance.cz | claim bonus | Back | 1.33 | (0) | 3.36 | 95.3%``

    Linie v řádku není, proto se sekce čte, jen když je na stránce **právě
    jedna** a nejbližší linie nad ní je ta čtená — jinak by šlo přečíst
    kurzy jiné linie. Bere se jen strana **Back** (kurz, za který se sází);
    „Lay" je cena burzy za opačnou stranu a do maxima nepatří.
    """
    soup = BeautifulSoup(d.page_source, "html.parser")
    sections = [h.find_parent("section") for h in soup.find_all("h2")
                if h.get_text(strip=True) == _EXCHANGES]
    sections = [s for s in sections if s is not None]
    if len(sections) != 1:
        if sections:
            logger.warning("OddsPortal: %d sekcí „%s“ místo jedné — linii %s nečtu",
                           len(sections), _EXCHANGES, line_label)
        return []
    nad = sections[0].find_previous(
        lambda t: t.name == "span" and _LINE_RE.match(t.get_text(strip=True)) is not None)
    if nad is None or nad.get_text(strip=True) != f"Over/Under {line_label}":
        return []

    out, seen = [], set()
    for div in sections[0].find_all("div"):
        cells = div.get_text("|", strip=True).split("|")
        nums = [c for c in cells if _NUM_RE.match(c)]
        if len(nums) != 2 or cells.count("Back") != 1 or "Lay" in cells:
            continue
        name = cells[0]
        if name in seen or name in ("Back", "Lay") or name.lower() == "claim bonus":
            continue
        seen.add(name)
        out.append({"bookmaker": name, "over_odds": float(nums[0]),
                    "under_odds": float(nums[1])})
    return out


def _read_books(d, line_label: str) -> list[dict]:
    """Řádky sázkovek rozbalené pod danou linií.

    Rozbalený řádek vypadá takhle:
    ``Betano.cz | claim bonus | +2.5 | 1.75 | 2.10 | 95.5%``
    Linie se v něm opakuje, což slouží jako filtr — na stránce může být
    rozbalených řádků víc.
    """
    soup = BeautifulSoup(d.page_source, "html.parser")
    out = []
    for tr in soup.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.find_all("td")]
        if len(cells) < 4:
            continue
        joined = "|".join(cells)
        if "Bookmakers" in joined or "Over/Under" in joined:
            continue
        if line_label not in cells:
            continue
        nums = [c for c in cells if _NUM_RE.match(c)]
        if len(nums) < 2:
            continue
        name = cells[0].replace("claim bonus", "").strip()
        if not name:
            continue
        out.append({"bookmaker": name, "over_odds": float(nums[0]),
                    "under_odds": float(nums[1])})
    return out


def scrape_many(
    d,
    games: pd.DataFrame,
    *,
    goal_lines=None,
    scope: int = SCOPE_FULL_TIME,
    with_bookmakers: bool = False,
    delay_s: float | None = None,
    max_consecutive_misses: int | None = None,
) -> pd.DataFrame:
    """Projde zápasy z :func:`fetch_upcoming` a stáhne jim kurzy.

    Zápas, který kurzy zatím nemá, se **přeskočí s varováním** — mimo sezónu
    a pár týdnů před startem to je normální stav, ne chyba. Naopak
    :class:`ScopeError` se nepolyká: to je chyba, po které se nesmí sázet.

    :param max_consecutive_misses: Po kolika zápasech **za sebou** bez kurzů
        se běh vzdá. ``None`` = ``oddsportal.max_consecutive_misses``
        z `config.yaml`, ``0`` = nevzdávat se nikdy.

        Proč to tu je: neúspěšný pokus **není zadarmo**. Naměřeno 6. 9. 2026 —
        stránka zápasu stojí ~114 dotazů na jejich server a ``wait_s`` sekund
        čekání, ať kurzy má, nebo ne. Když je nemá první tři zápasy hracího
        dne, nemá je s jistotou ani zbylých třináct: kurzy sázkovky vypisují
        na celý herní den najednou, ne po zápasech. Bez pojistky stál takový
        běh 16 plných načtení a ~24 minut **za nulu dat** — přesně to se stalo
        při měření 6. 9., kdy sezóna 2026/27 ještě kurzy vypsané neměla.
    """
    delay_s = delay_s if delay_s is not None else get_setting("oddsportal.delay_s")
    if max_consecutive_misses is None:
        max_consecutive_misses = get_setting("oddsportal.max_consecutive_misses")
    fetch = fetch_bookmaker_odds if with_bookmakers else fetch_over_under

    frames, misses = [], 0
    for row in games.itertuples(index=False):
        try:
            df = fetch(d, row.match_url, goal_lines=goal_lines, scope=scope)
        except LookupError as exc:
            misses += 1
            logger.warning("přeskakuji %s – %s: %s", row.home_team, row.away_team, exc)
            if max_consecutive_misses and misses >= max_consecutive_misses:
                logger.warning(
                    "OddsPortal: %d zápasů za sebou bez kurzů → končím a nechávám "
                    "zbylých %d nenačtených. Kurzy na tenhle hrací den zřejmě ještě "
                    "nejsou vypsané; zkus to znovu blíž k zápasu.",
                    misses, len(games) - len(frames) - misses,
                )
                break
            continue
        misses = 0
        if df.empty:
            continue
        df = df.assign(home_team=row.home_team, away_team=row.away_team,
                       date_page=row.date_page)
        frames.append(df)
        time.sleep(delay_s)

    if not frames:
        cols = (_BOOK_COLUMNS if with_bookmakers else _ODDS_COLUMNS) + [
            "home_team", "away_team", "date_page"]
        return pd.DataFrame(columns=cols)
    return pd.concat(frames, ignore_index=True)
