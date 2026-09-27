"""Práce s daty a sezónami — jediný zdroj pravdy pro celý projekt.

Dříve byly `add_season_column()` a `normalize_date()` zkopírované ve třech
noteboocích a **žádné dvě verze nebyly stejné**. To způsobilo 66 duplicitních
řádků v `l0.game_list` (viz níže). Tenhle modul je nahrazuje.

Pravidlo sezóny
---------------
Sezóna je text ``"YYYY/YYYY"``. Zápas patří do sezóny, která **začala** —
tedy měsíc >= `SEASON_START_MONTH` znamená rok začátku sezóny, jinak rok
předchozí. Playoff v dubnu až červnu tak spadá do sezóny, která začala loni
na podzim.

Hranice je **září** (`SEASON_START_MONTH = 9`), protože od sezóny 2026/2027
NHL začíná už v září. V datech 2021/22–2025/26 žádné zářijové zápasy nejsou,
takže posun hranice z října na září nic zpětně nepřeštítkuje.

Proč to bylo špatně
-------------------
Původní verze v `L0_Scrapping_list_of_games` a `L0_moneypuck_data` odvozovala
sezónu z **min/max roku celého DataFrame**, ne z data jednotlivého řádku.
Při scrapu, který pokryl jen duben 2026, viděla jediný rok 2026 a vyrobila
``"2026/2027"``. Protože `game_id` má tvar ``{sezóna}_{pořadí}_{datum}``,
změnil se primární klíč, `ON CONFLICT` neměl co najít a upsert vložil 66
nových řádků místo aktualizace stávajících.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd

#: Měsíc, od kterého se počítá nová sezóna. NHL od 2026/27 začíná v září.
SEASON_START_MONTH = 9

#: Formáty data, které se ve zdrojích vyskytují, v pořadí zkoušení.
_DATE_FORMATS = (
    "%d.%m.%Y",   # BetExplorer s rokem, např. "18.06.2025"
    "%Y-%m-%d",   # ISO
    "%Y%m%d",     # MoneyPuck
)


def current_season_start_year(today: date | None = None) -> int:
    """Rok začátku sezóny, která právě probíhá (resp. naposledy začala)."""
    today = today or date.today()
    return today.year if today.month >= SEASON_START_MONTH else today.year - 1


def season_label(d: date) -> str:
    """Sezóna jednoho data jako ``"YYYY/YYYY"``."""
    start = d.year if d.month >= SEASON_START_MONTH else d.year - 1
    return f"{start}/{start + 1}"


def add_season_column(
    df: pd.DataFrame,
    date_column: str,
    new_column: str = "season",
) -> pd.DataFrame:
    """Přidá sloupec se sezónou, odvozenou **z data každého řádku zvlášť**.

    Vrací **kopii** — vstupní DataFrame se nemění.

    :param df: vstupní DataFrame
    :param date_column: název sloupce s datem (cokoli, co spolkne `pd.to_datetime`)
    :param new_column: název nového sloupce
    """
    dates = pd.to_datetime(df[date_column])

    season_start = dates.dt.year.where(
        dates.dt.month >= SEASON_START_MONTH, dates.dt.year - 1
    )

    out = df.copy()
    # Int64 kvůli chybějícím datům — jinak by z NaN vznikl float a z něj "2025.0".
    season_start = season_start.astype("Int64")
    out[new_column] = season_start.astype(str) + "/" + (season_start + 1).astype(str)
    # Řádek bez data nesmí dostat sezónu "<NA>/<NA>".
    out.loc[dates.isna(), new_column] = pd.NA
    return out


def normalize_date(
    date_str,
    season_start_year: int | None = None,
    today: date | None = None,
) -> date:
    """Převede datum ze scrapované stránky na `datetime.date`.

    Zvládá:

    * ``"Today"`` / ``"Yesterday"`` — BetExplorer je používá u čerstvých zápasů,
      do minulosti už uvádí konkrétní datum;
    * ``"18.06.2025"``, ``"2025-06-18"``, ``"20250618"``;
    * ``"18.06."`` bez roku — rok se **dopočítá ze sezóny**, ne natvrdo.

    Původní verze měly rok zapsaný v kódu (jednou `2025`, jednou `2026`), takže
    po přelomu sezóny tiše vracely chybné datum. Tady se rok odvodí: měsíc
    >= `SEASON_START_MONTH` patří k roku začátku sezóny, jinak k roku
    následujícímu.

    Vždy vrací `datetime.date`, nebo `pd.NaT` když se rozpoznání nepovede.
    (Dřív se pro ``"Today"`` vracel text a jinde `date` — nekonzistentní typ.)

    :param date_str: text z HTML
    :param season_start_year: rok začátku scrapované sezóny; když se neuvede,
        použije se sezóna platná k `today`. Při scrapu **archivní** sezóny je
        potřeba ho předat, jinak by datum bez roku dostalo rok špatný.
    :param today: injektovatelné „dnes" kvůli testovatelnosti
    """
    today = today or date.today()

    if isinstance(date_str, (date, datetime)):
        return date_str.date() if isinstance(date_str, datetime) else date_str

    if date_str is None or (isinstance(date_str, float) and pd.isna(date_str)):
        return pd.NaT

    text = str(date_str).strip()

    if text.lower() == "today":
        return today
    if text.lower() == "yesterday":
        return today - timedelta(days=1)

    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue

    # Datum bez roku, např. "18.06." nebo "18.06"
    for fmt in ("%d.%m.", "%d.%m"):
        try:
            parsed = datetime.strptime(text, fmt)
        except ValueError:
            continue
        start = (
            season_start_year
            if season_start_year is not None
            else current_season_start_year(today)
        )
        year = start if parsed.month >= SEASON_START_MONTH else start + 1
        return date(year, parsed.month, parsed.day)

    return pd.NaT
