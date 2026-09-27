"""Stažení game-by-game statistik z MoneyPucku.

Dosud se soubor ``data/moneypuck.csv`` stahoval ručně z prohlížeče a notebook
ho jen četl z disku. Kdo notebook pustil, netušil, jak starý ten soubor je —
a k 4. 9. 2026 byl na disku výtisk z 18. 4. 2026, zatímco zdroj byl z 15. 6. 2026.

Zdroj je jediné URL vracející HTTP 200 ``text/csv`` (~126 MB, celá liga od
2008/09 po zápasech). Ověřeno 4. 9. 2026 přímo z hlaviček:

===========================  =========================================
``last-modified``            **je** → podmíněný dotaz funguje
``etag``                     je, ale je *weak* a s příponou ``-gzip``;
                             server na ``If-None-Match`` odpoví **200**
                             a pošle celých 126 MB → nepoužívat
``If-Modified-Since``        → **304, 0 bajtů** (naměřeno)
===========================  =========================================

Proto se ptáme přes ``If-Modified-Since`` odvozený z času lokálního souboru.
Když se zdroj nezměnil, stáhne se **0 bajtů** místo 126 MB — to je rozdíl,
který stojí za to, aby stahování vůbec směl volat každý běh notebooku.

Aby to fungovalo, musí čas lokálního souboru odpovídat hlavičce
``Last-Modified`` ze serveru, ne okamžiku stažení. :func:`download` ho proto
po stažení nastavuje podle serveru; kdyby se bral čas zápisu na disk (vždy
pozdější), server by soubor považoval za aktuální i po jeho změně.

Použití::

    from scripts.utils import moneypuck as mp

    path, refreshed = mp.download()          # 304 → refreshed=False, nic se nestahuje
    df = mp.load_team_games(season=2025)     # už jen čte z disku

Volat :func:`download` může každý běh — když se zdroj nezměnil, stojí to jeden
podmíněný dotaz (naměřeno 0,3 s). Žádná další pojistka na „jak často se ptát"
tu schválně není: čas lokálního souboru je čas **dat na serveru**, ne čas
poslední kontroly, takže by prahovala něco jiného, než co její jméno slibuje.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
from datetime import datetime, timezone
from email.utils import formatdate, parsedate_to_datetime
from pathlib import Path

import pandas as pd
import requests

from scripts.utils.config import PROJECT_ROOT

logger = logging.getLogger(__name__)

#: Jediný zdroj game-by-game dat. Vrací HTTP 200 ``text/csv``, ~126 MB.
CSV_URL = (
    "https://moneypuck.com/moneypuck/playerData/careers/gameByGame/all_teams.csv"
)

#: Kam se soubor ukládá. Je přes limit GitHubu (100 MB) → patří do `.gitignore`.
DEFAULT_PATH = PROJECT_ROOT / "data" / "moneypuck.csv"

USER_AGENT = "Mozilla/5.0"

#: Pod tuhle velikost odpověď nevypadá na kompletní soubor. Slouží jako pojistka
#: proti tomu, aby chybová stránka nebo useknutý přenos přepsaly platná data.
MIN_BYTES = 50_000_000


def _http_date(ts: float) -> str:
    """Čas souboru v HTTP formátu (``Mon, 15 Jun 2026 10:33:02 GMT``)."""
    return formatdate(ts, usegmt=True)


def remote_last_modified() -> datetime | None:
    """Kdy byl zdroj naposledy změněn; ``None``, když to server neřekne.

    Samostatný HEAD dotaz — hodí se na kontrolu „je můj soubor aktuální?"
    bez rizika, že se něco stáhne.
    """
    resp = requests.head(CSV_URL, headers={"User-Agent": USER_AGENT}, timeout=30)
    resp.raise_for_status()
    raw = resp.headers.get("Last-Modified")
    return parsedate_to_datetime(raw) if raw else None


def download(
    path: str | Path | None = None,
    *,
    force: bool = False,
    timeout: int = 600,
) -> tuple[Path, bool]:
    """Stáhne CSV z MoneyPucku, ale **jen když se na serveru změnilo**.

    :param path: Kam soubor uložit. Výchozí :data:`DEFAULT_PATH`.
    :param force: Stáhnout i tehdy, když je lokální soubor aktuální.
    :param timeout: Timeout jednoho dotazu v sekundách. 126 MB po pomalé lince
        chvíli trvá, proto je výchozí hodnota velkorysá.
    :returns: Dvojice ``(cesta, stahovalo_se)``. ``stahovalo_se=False`` znamená,
        že server odpověděl 304 a na disku zůstal beze změny původní soubor.
    :raises requests.HTTPError: Když server odpoví jinak než 200/304.
    :raises RuntimeError: Když je stažený soubor podezřele malý — pak se
        **nezapíše** a původní zůstane nedotčený.

    Zápis jde přes dočasný soubor ve stejném adresáři a až pak se přesune na
    místo. Přerušené stahování tak nemůže nechat na disku poloviční CSV, které
    by `pd.read_csv` přečetl jako platná, jen neúplná data.
    """
    path = Path(path) if path is not None else DEFAULT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)

    headers = {"User-Agent": USER_AGENT}
    if path.exists() and not force:
        headers["If-Modified-Since"] = _http_date(path.stat().st_mtime)

    with requests.get(CSV_URL, headers=headers, timeout=timeout, stream=True) as resp:
        if resp.status_code == 304:
            logger.info("MoneyPuck: beze změny (304), zůstává %s", path)
            return path, False
        resp.raise_for_status()

        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=path.name + ".", suffix=".part", delete=False
        ) as tmp:
            tmp_path = Path(tmp.name)
            size = 0
            for chunk in resp.iter_content(chunk_size=1 << 20):
                tmp.write(chunk)
                size += len(chunk)

        if size < MIN_BYTES:
            tmp_path.unlink(missing_ok=True)
            raise RuntimeError(
                f"MoneyPuck vrátil jen {size} bajtů (čekáno aspoň {MIN_BYTES}). "
                "Soubor na disku zůstal nezměněný."
            )

        # Čas souboru podle serveru, ne podle okamžiku zápisu — jinak by příští
        # `If-Modified-Since` tvrdil, že máme novější verzi, než jaká vyšla.
        stamp = resp.headers.get("Last-Modified")
        shutil.move(str(tmp_path), str(path))
        if stamp:
            ts = parsedate_to_datetime(stamp).timestamp()
            os.utime(path, (ts, ts))

    logger.info("MoneyPuck: staženo %.1f MB do %s", size / 1e6, path)
    return path, True


def local_age_days(path: str | Path | None = None) -> float | None:
    """Stáří lokálního souboru ve dnech; ``None``, když soubor není."""
    path = Path(path) if path is not None else DEFAULT_PATH
    if not path.exists():
        return None
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return (datetime.now(timezone.utc) - mtime).total_seconds() / 86400


def load_team_games(
    season: int | None = None,
    path: str | Path | None = None,
    *,
    home_only: bool = True,
    situation: str = "all",
    include_playoffs: bool = False,
) -> pd.DataFrame:
    """Načte CSV a vyfiltruje řádky, se kterými pracuje L0.

    Výchozí filtr je tentýž, jaký měl notebook natvrdo: jeden řádek na zápas
    (``home_or_away == "HOME"``), situace ``all``, bez playoff.

    :param season: Rok začátku sezóny (2025 = sezóna 2025/2026). ``None`` =
        všechny sezóny.
    :param home_only: Nechat jen řádek domácího týmu — jinak by byl každý
        zápas v datech dvakrát.
    :param include_playoffs: Playoff se do modelu nebere; ``l0.game_list`` drží
        jen základní část.
    """
    path = Path(path) if path is not None else DEFAULT_PATH
    if not path.exists():
        raise FileNotFoundError(
            f"Chybí {path}. Stáhni ho přes moneypuck.download()."
        )

    df = pd.read_csv(path)
    if season is not None:
        df = df[df["season"] == season]
    if home_only:
        df = df[df["home_or_away"] == "HOME"]
    if situation is not None:
        df = df[df["situation"] == situation]
    if not include_playoffs:
        df = df[df["playoffGame"] == 0]
    return df.reset_index(drop=True)
