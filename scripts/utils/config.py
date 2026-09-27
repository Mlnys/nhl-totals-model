"""Centrální konfigurace připojení k databázi.

Přihlašovací údaje se **nikdy nepíšou do kódu**. Čtou se z proměnných prostředí,
které se načítají ze souboru `.env` v kořeni projektu (ten je v `.gitignore`).
Šablona je v `.env.example`.

Použití v notebooku::

    from scripts.utils.config import get_conn_string, get_engine

    conn_string = get_conn_string()      # pro upsert_dataframe_to_postgres()
    engine = get_engine()                # pro pd.read_sql()

Podporované proměnné prostředí:

===================  ===========================  ==========================
Proměnná             Výchozí hodnota              Význam
===================  ===========================  ==========================
``DATABASE_URL``     (nenastaveno)                úplný SQLAlchemy URL; má
                                                  přednost před vším ostatním
``PGHOST``           ``localhost``                hostitel
``PGPORT``           ``5432``                     port
``PGDATABASE``       ``nhl_betting_project``      databáze
``PGUSER``           ``postgres``                 uživatel
``PGPASSWORD``       — **povinné**                heslo
===================  ===========================  ==========================
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

import yaml
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

#: Kořen projektu — `scripts/utils/config.py` → o dvě úrovně výš.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

#: Umístění souboru s přihlašovacími údaji.
ENV_PATH = PROJECT_ROOT / ".env"

_DEFAULTS = {
    "PGHOST": "localhost",
    "PGPORT": "5432",
    "PGDATABASE": "nhl_betting_project",
    "PGUSER": "postgres",
}

_MISSING_PASSWORD_HELP = (
    "Chybí heslo k databázi.\n"
    f"Vytvořte soubor {ENV_PATH} podle šablony {PROJECT_ROOT / '.env.example'} "
    "a doplňte do něj PGPASSWORD, nebo nastavte proměnnou prostředí PGPASSWORD."
)


def load_env(override: bool = False) -> None:
    """Načte `.env` z kořene projektu do proměnných prostředí.

    :param override: Pokud True, hodnoty z `.env` přepíšou už nastavené
        proměnné prostředí. Výchozí False — skutečné prostředí má přednost,
        což umožňuje dočasně přepnout databázi bez editace souboru.
    """
    load_dotenv(ENV_PATH, override=override)


def get_conn_string(hide_password: bool = False) -> str:
    """Sestaví SQLAlchemy připojovací řetězec pro PostgreSQL.

    :param hide_password: Pokud True, vrátí řetězec s heslem nahrazeným
        hvězdičkami — vhodné do logů a výpisů v notebooku.
    :raises RuntimeError: Když není k dispozici heslo.
    """
    load_env()

    url = os.getenv("DATABASE_URL")
    if url:
        return url

    host = os.getenv("PGHOST", _DEFAULTS["PGHOST"])
    port = os.getenv("PGPORT", _DEFAULTS["PGPORT"])
    database = os.getenv("PGDATABASE", _DEFAULTS["PGDATABASE"])
    user = os.getenv("PGUSER", _DEFAULTS["PGUSER"])
    password = os.getenv("PGPASSWORD")

    if not password:
        raise RuntimeError(_MISSING_PASSWORD_HELP)

    shown = "***" if hide_password else quote_plus(password)
    return (
        f"postgresql+psycopg2://{quote_plus(user)}:{shown}"
        f"@{host}:{port}/{database}"
    )


@lru_cache(maxsize=None)
def get_engine(**kwargs) -> Engine:
    """Vrátí SQLAlchemy Engine; opakovaná volání sdílejí tentýž pool.

    Případné `kwargs` se předají do `create_engine()`.
    """
    return create_engine(get_conn_string(), **kwargs)


# ---------------------------------------------------------------------------
# Parametry běhu (config.yaml)
# ---------------------------------------------------------------------------

#: Soubor s parametry běhu. Na rozdíl od `.env` **patří do verzování** —
#: každé číslo v něm ovlivňuje výsledky, takže jeho změna má být vidět v diffu.
SETTINGS_PATH = PROJECT_ROOT / "config.yaml"


@lru_cache(maxsize=None)
def get_settings() -> dict:
    """Načte `config.yaml` z kořene projektu.

    Chybějící soubor je **chyba**, ne důvod k tichým výchozím hodnotám:
    parametry jako `days_back` nebo `goal_lines` mění, co se stáhne a uloží,
    a mlčky dosazená jiná hodnota by se poznala až na chybějících datech.
    """
    if not SETTINGS_PATH.exists():
        raise FileNotFoundError(
            f"Chybí {SETTINGS_PATH}. Je součástí repozitáře — pokud tam není, "
            "něco se nezkopírovalo."
        )
    with SETTINGS_PATH.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def get_setting(path: str):
    """Hodnota z `config.yaml` tečkovou cestou, např. ``"scrape.days_back"``.

    Neexistující cesta vyhodí `KeyError` s celou cestou — překlep v názvu se
    tak ohlásí hned, ne až tím, že se použije `None`.
    """
    node = get_settings()
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            raise KeyError(f"v {SETTINGS_PATH.name} chybí '{path}'")
        node = node[part]
    return node


# ---------------------------------------------------------------------------
# Výběrové pravidlo a staking (strategy.yaml)
# ---------------------------------------------------------------------------
#
# Na rozdíl od `config.yaml` tenhle soubor **do verzování NEPATŘÍ**. Drží
# hodnoty, které samy o sobě tvoří obchodní rozhodnutí projektu — jaké zápasy
# se vybírají, na jakou linii a stranu se sází a jak velká je sázka. Šablona
# se zástupnými hodnotami je `strategy.example.yaml`.
#
# ⚠️ **Není to návrat k „pravidla do configu", který `config.yaml` schválně
# odmítá.** Ten zákaz mířil na možnost pustit backtest s jinými prahy než
# produkci. Tady je jediný soubor a jediná načítací funkce, takže trénink
# i produkce čtou prokazatelně totéž — a zmrazená definice pravidla si tu
# shodu dál ověřuje řádek po řádku.

#: Soubor s výběrovým pravidlem a stakingem. **Není ve verzování.**
STRATEGY_PATH = PROJECT_ROOT / "strategy.yaml"

#: Šablona, která ve verzování je. Má tutéž strukturu a zástupné hodnoty.
STRATEGY_EXAMPLE_PATH = PROJECT_ROOT / "strategy.example.yaml"

_MISSING_STRATEGY_HELP = (
    f"Chybí {STRATEGY_PATH}.\n"
    "Drží výběrové pravidlo a staking a do repozitáře záměrně nepatří — "
    f"vytvořte ho podle šablony {STRATEGY_EXAMPLE_PATH.name} a doplňte "
    "skutečné hodnoty.\n"
    "Bez něj se dají spustit sběr dat (L0), featury (L1) i predikce, "
    "ale ne výběr sázek."
)


@lru_cache(maxsize=None)
def get_strategy() -> dict:
    """Načte `strategy.yaml` z kořene projektu.

    Chybějící soubor je **chyba s návodem**, ne důvod k tichým výchozím
    hodnotám. Mlčky dosazený jiný práh by znamenal, že se sází podle něčeho
    jiného, než se backtestovalo — a poznalo by se to až na výsledcích.

    :raises FileNotFoundError: Když soubor neexistuje.
    """
    if not STRATEGY_PATH.exists():
        raise FileNotFoundError(_MISSING_STRATEGY_HELP)
    with STRATEGY_PATH.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def has_strategy() -> bool:
    """Je privátní vrstva s pravidlem k dispozici?

    Pro kód, který se bez pravidla obejde a má to říct srozumitelně místo
    toho, aby spadl — třeba sada kontrol v čistém klonu repozitáře.
    """
    return STRATEGY_PATH.exists()


def get_strategy_value(path: str):
    """Hodnota ze `strategy.yaml` tečkovou cestou, např. ``"pravidlo.line"``.

    Neexistující cesta vyhodí `KeyError` s celou cestou — stejně jako
    `get_setting()`, aby se překlep ohlásil hned.
    """
    node = get_strategy()
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            raise KeyError(f"ve {STRATEGY_PATH.name} chybí '{path}'")
        node = node[part]
    return node
