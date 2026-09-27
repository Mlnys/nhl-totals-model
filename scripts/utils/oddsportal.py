"""Kurzy z OddsPortalu — zdroj pro **nadcházející** zápasy.

Historie kurzů se bere z BetExploreru (`l0.bet_course_bookmaker`), protože
u odehraných zápasů je dostupná prostým `requests`. OddsPortal má jinou roli:
je to zdroj kurzů na zápasy, které se teprve odehrají, tedy jediné, na co se
reálně sází.

Prověřeno živě 4. 9. 2026 — a je dobře, že se to prověřilo, protože se
OddsPortal mezitím přepsal a **scraper zapsaný v notebooku přestal fungovat**:

=====================================  =====================================
co bylo v `baseline_L2_production_…`   jak to je dnes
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
SCOPE_LABELS = {SCOPE_FULL_TIME: "Full Time", SCOPE_INCLUDING_OT: "FT including OT"}

_MATCH_HREF_RE = re.compile(
    r"^/hockey/h2h/([a-z0-9-]+)-([A-Za-z0-9]{8})/([a-z0-9-]+)-([A-Za-z0-9]{8})/#([A-Za-z0-9]{8})$"
)
_DATE_HDR_RE = re.compile(r"^\d{2} [A-Z][a-z]{2} 20\d{2}$")
_TIME_RE = re.compile(r"^(\d{2}:\d{2})")
_LINE_RE = re.compile(r"^Over/Under\s*([+-]?[\d.]+)$")
_NUM_RE = re.compile(r"^\d+\.\d+$")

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

    soup = BeautifulSoup(d.page_source, "html.parser")
    rows, seen, current_date = [], set(), None

    # Datum je v DOM jako hlavička nad skupinou zápasů, ne v samotném řádku,
    # takže se prochází sekvenčně a drží se poslední viděná hlavička.
    for el in soup.find_all(["div", "a", "span", "p"]):
        text = el.get_text(" ", strip=True)
        if _DATE_HDR_RE.match(text):
            current_date = text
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

        parsed = None
        if current_date:
            with contextlib.suppress(ValueError):
                parsed = datetime.strptime(current_date, "%d %b %Y").date()

        rows.append({
            "event_id": m.group(5),
            "match_url": BASE_URL + el["href"],
            "home_team": TEAM_MAP.get(home.strip(), home.strip()),
            "away_team": TEAM_MAP.get(away.strip(), away.strip()),
            "date_page": parsed,
            "time_page": start,
            "starts_page": current_date,
        })

    if not rows:
        logger.info("OddsPortal: přehled ligy nevrátil žádný zápas (mimo sezónu?)")
        return pd.DataFrame(columns=_UPCOMING_COLUMNS)
    return pd.DataFrame(rows, columns=_UPCOMING_COLUMNS)


def pair_with_nhl_schedule(games: pd.DataFrame, sched: pd.DataFrame) -> pd.DataFrame:
    """Přiřadí zápasům z OddsPortalu jejich oficiální ``nhl_game_id``.

    Sesterská funkce k :func:`scripts.utils.betexplorer.pair_with_nhl_schedule`.
    Rozdíl je v tom, že u **nadcházejícího** zápasu neexistuje skóre, kterým by
    se dala nejednoznačnost rozhodnout — zbývá dvojice týmů a datum s posunem
    0 nebo +1 den.

    Naměřeno 4. 9. 2026 na prvních dnech sezóny 2026/27: NHL API má 29. 9. pět
    zápasů, OddsPortal z nich jeden na 29. 9. a čtyři na 30. 9., protože 01:00
    SEČ je ještě 29. 9. východního času. Dvojice týmů přitom seděly přesně
    včetně toho, kdo je doma.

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
                f"párování OddsPortal ↔ NHL API není jednoznačné, {key} se opakuje: "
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

    want = SCOPE_LABELS[scope]
    # Výchozí scope po kliknutí je Full Time; na jiný se musí kliknout zvlášť.
    if f":O/U;{scope}" not in d.current_url:
        _click(d, want, 4)

    # Kontrola 1: fragment hlásí scope, který chceme.
    if f":O/U;{scope}" not in d.current_url:
        raise ScopeError(
            f"{match_url}: čekal jsem scope ';{scope}' ({want}), "
            f"ale URL hlásí {d.current_url.split('#')[-1]!r}"
        )

    # Kontrola 2: stránka vůbec obě varianty nabízí. Kdyby se struktura
    # změnila a čísla scope dostala jiný význam, tahle podmínka to zachytí —
    # samotné číslo ve fragmentu by se tvářilo správně dál.
    text = BeautifulSoup(d.page_source, "html.parser").get_text(" ", strip=True)
    missing = [lab for lab in SCOPE_LABELS.values() if lab not in text]
    if missing:
        raise ScopeError(
            f"{match_url}: stránka nenabízí podzáložk{'u' if len(missing) == 1 else 'y'} "
            f"{missing} — nevím, který trh čtu"
        )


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
    out = []
    for r in rows:
        if wanted is not None and r["goal_line"] not in wanted:
            continue
        label = f"Over/Under {r['line_label']}"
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
            books = _read_books(d, r["line_label"])
            if books:
                break
        for b in books:
            out.append({"event_id": event_id, "goal_line": r["goal_line"], **b})
        with contextlib.suppress(Exception):
            el.click()
            time.sleep(1.0)

    return pd.DataFrame(out, columns=_BOOK_COLUMNS)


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
