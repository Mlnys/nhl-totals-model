# API — referenční dokumentace

🔴 **Tenhle soubor je GENEROVANÝ. Needituj ho ručně** — přepíše se.
Zdrojem pravdy je docstring vedle funkce; doplň ho tam a pusť
`python scripts/gen_api_docs.py`. Aktuálnost hlídá
`python scripts/check_all.py` (kontrola `dokumentace`).

Rozsah: **35 modulů, 338 funkcí a metod**. Architekturu a tok dat popisuje [ARCHITECTURE.md](ARCHITECTURE.md).

---

## Obsah

**Vstupní bod denního běhu**

- [`main.py`](#mainpy)

**Produkční pipeline (`scripts/pipeline/`)**

- [`scripts/pipeline/__init__.py`](#scriptspipelineinitpy)
- [`scripts/pipeline/game_input.py`](#scriptspipelinegameinputpy)
- [`scripts/pipeline/history.py`](#scriptspipelinehistorypy)
- [`scripts/pipeline/l0.py`](#scriptspipelinel0py)
- [`scripts/pipeline/l1_features.py`](#scriptspipelinel1featurespy)
- [`scripts/pipeline/l2_production.py`](#scriptspipelinel2productionpy)
- [`scripts/pipeline/monitoring.py`](#scriptspipelinemonitoringpy)
- [`scripts/pipeline/season.py`](#scriptspipelineseasonpy)
- [`scripts/pipeline/settlement.py`](#scriptspipelinesettlementpy)
- [`scripts/pipeline/upcoming_odds.py`](#scriptspipelineupcomingoddspy)

**Sdílené utility (`scripts/utils/`)**

- [`scripts/utils/betexplorer.py`](#scriptsutilsbetexplorerpy)
- [`scripts/utils/betting.py`](#scriptsutilsbettingpy)
- [`scripts/utils/config.py`](#scriptsutilsconfigpy)
- [`scripts/utils/dates.py`](#scriptsutilsdatespy)
- [`scripts/utils/db_upsert.py`](#scriptsutilsdbupsertpy)
- [`scripts/utils/evaluation.py`](#scriptsutilsevaluationpy)
- [`scripts/utils/goalies.py`](#scriptsutilsgoaliespy)
- [`scripts/utils/moneypuck.py`](#scriptsutilsmoneypuckpy)
- [`scripts/utils/nhl_api.py`](#scriptsutilsnhlapipy)
- [`scripts/utils/oddsportal.py`](#scriptsutilsoddsportalpy)
- [`scripts/utils/simulation.py`](#scriptsutilssimulationpy)
- [`scripts/utils/teams.py`](#scriptsutilsteamspy)
- [`scripts/utils/transform.py`](#scriptsutilstransformpy)

**Migrace (`scripts/migrations/`)**

- [`scripts/migrations/0001_betexplorer_match_id.py`](#scriptsmigrations0001betexplorermatchidpy)
- [`scripts/migrations/0002_bet_course_bookmaker.py`](#scriptsmigrations0002betcoursebookmakerpy)
- [`scripts/migrations/0003_odds_upcoming.py`](#scriptsmigrations0003oddsupcomingpy)
- [`scripts/migrations/0004_l2_audit.py`](#scriptsmigrations0004l2auditpy)

**Skripty a kontroly (`scripts/`)**

- [`scripts/check_all.py`](#scriptscheckallpy)
- [`scripts/check_coverage.py`](#scriptscheckcoveragepy)
- [`scripts/check_no_leak.py`](#scriptschecknoleakpy)
- [`scripts/check_production_v1.py`](#scriptscheckproductionv1py)
- [`scripts/gen_api_docs.py`](#scriptsgenapidocspy)
- [`scripts/gen_schema.py`](#scriptsgenschemapy)
- [`scripts/scrape_bookmaker_odds.py`](#scriptsscrapebookmakeroddspy)

---

## Vstupní bod denního běhu

### `main.py`

> Jeden vstupní bod denního běhu (bod A3).
>
> Do 17. 9. 2026 se denní běh klikal ručně po noteboocích a **pořadí si musel
> pamatovat člověk**. Pořadí přitom není kosmetika: scrape kurzů čte
> `l0.game_list`, takže bez výsledků neví o včerejších zápasech, a L1 potřebuje
> mít MoneyPuck i brankáře, jinak spočítá featury z kratší historie — tiše.
>
> Dvě fáze, protože jeden krok je nutně ruční
> -------------------------------------------
> Pravděpodobné brankáře NHL API před zápasem nezná; skládají se z pěti zdrojů
> a vybírá se nejpravděpodobnější varianta. Proto::
>
>     python main.py priprava     # data, vyhodnocení starých sázek, šablona
>                                 # vstupu → pak DOPLNIT BRANKÁŘE
>     python main.py sazky        # kurzy, predikce, sázkový lístek
>
> ``python main.py vse`` udělá obojí a mezi tím spadne, pokud brankáři chybí —
> což je správně, protože bez nich by ``opp_backup_goalie`` vyšlo 1 u všech
> zápasů a nic by to neohlásilo.
>
> Dva běhy za den: časné a noční zápasy
> -------------------------------------
> O víkendech začíná část zápasů odpoledne nebo večer našeho času. Aby se
> brankáři nočních zápasů nehádali půl dne dopředu, dá se den rozdělit
> (rozhodnuto 5. 10. 2026)::
>
>     python main.py --only kurzy --davka casne    # odpoledne
>     python main.py priprava --davka casne        # data + vstup jen časných
>     python main.py sazky                         # dávku si přečte ze vstupu
>     python main.py --only kurzy --davka nocni    # večer
>     python main.py --only vstup --davka nocni    # vstup jen nočních zápasů
>     python main.py sazky
>
> ``priprava`` se pouští jednou denně; mezi dávkami se nic nedohání. Bez
> ``--davka`` je všechno jako dřív, tedy celý den najednou.
>
> Notebooky vedle produkce
> ------------------------
> 🟢 **Od 17. 9. 2026 volá tenhle skript výhradně moduly `scripts/pipeline/`.**
> Žádný ``nbconvert``, žádné spouštění notebooků.
>
> Notebooky ve `scripts/prototypes/` zůstávají **prototypy**: každý má jednu
> buňku na krok a volá **tytéž funkce**. Slouží ke zkoušení úprav a k prohlížení
> mezivýsledků; produkce běží odsud. Nezáleží tedy, odkud se běh pustí.
>
> ⚠️ „1:1" znamená **táž volaná funkce**, ne dvě kopie téhož kódu. Kopie se
> rozejde a nic to neohlásí — v tomhle projektu už třikrát. Hlídá to
> `scripts/check_production_v1.py`, který notebooky rozebere a zařve, když
> v nich najde logiku.

**Konstanty**

| název | hodnota |
|---|---|
| `PROJECT_ROOT` | `Path(__file__).resolve().parent` |
| `KROKY` | `[Krok('vysledky', 'výsledky odehraných zápasů → l0.game_list', krok_vysledky, 'priprava'), Krok('moneypuck'…` |
| `KROKY_PODLE_JMENA` | `{k.jmeno: k for k in KROKY}` |

#### `krok_vysledky() -> None`

> Výsledky odehraných zápasů → `l0.game_list`.
>
> NHL API řekne, které zápasy patří do základní části, kdy byly a jak
> dopadly; BetExplorer čistou cestou dodá jen `betexplorer_match_id`.
> **Musí být první** — všechno ostatní na tom stojí.

#### `krok_moneypuck() -> None`

> MoneyPuck → `l0.game_advanced_stats` (bod A4).
>
> Stažení je podmíněné přes ``If-Modified-Since``: když se zdroj nezměnil,
> přijde 304 a nula bajtů (0,3 s). Volat se tedy smí při každém běhu.
>
> ⚠️ **Proč to tu je:** 4. 9. 2026 ležel na disku výtisk o dva měsíce starší
> než zdroj a nikdo o tom nevěděl. Stahování bylo ověřené, ale v denním
> běhu nikdy neběželo — a to je přesně ten rozdíl, který tenhle skript maže.

#### `krok_brankari() -> None`

> Odchytané zápasy brankářů → `l0.goalie_tracker`.
>
> Pozor, tohle je **historie** (kdo skutečně chytal), ne predikce na dnešek.
> Hlavní brankář se z ní počítá k datu zápasu (`gl.main_goalie_at`).

#### `krok_kurzy_historie() -> None`

> Kurzy odehraných zápasů → `l0.bet_course_bookmaker`.
>
> ⚠️ **Do denního běhu tenhle krok nepatří** a je proto vypnutý.
> Rozhodnuto 2. 9. 2026: kurzy odehraných zápasů jsou výhradně vstup pro
> budoucí backtesty, takže stačí čtvrtletně. Denní režim stahuje každý
> zápas 3,0× za sezónu místo jednou. Pouští se ručně:
> ``python main.py --only kurzy-historie``.

#### `krok_kurzy(davka: str | None = None) -> None`

> Kurzy nejbližšího hracího dne → `l0.odds_upcoming`, bez predikce.
>
> S ``davka`` jen zápasy jedné dávky (časné / noční), jinak celý den.
>
> Den určuje NHL API (`uo.next_game_day()`), tedy stejně jako šablonu
> vstupu v kroku `vstup`. Zapisuje se jen změna proti poslednímu snímku,
> takže opakované spuštění téhož dne nic nepřepíše.
>
> ⚠️ **Do denních fází nepatří** a pouští se ručně:
> ``python main.py --only kurzy``. Fáze `sazky` si kurzy stahuje sama —
> jen když tenhle krok neproběhl v posledních
> ``oddsportal.snimek_platnost_min`` minutách; jinak vezme jeho snímek
> (`uo.cerstvy_snimek`).
> Tenhle krok je pro dny, kdy se nesází, a pro případ, že featury
> spadnou: snímek cen se zpětně stáhnout nedá, takže nesmí záviset na
> tom, jestli prošla predikce.
>
> 🔴 **Selže, když NHL API na den (dávku) zápasy má a nestáhne se kurz
> ani jednoho.** Do 10. 10. 2026 skončil ✅ i ve chvíli, kdy OddsPortal
> nevypisoval nic, a tiché „nabízí 0 zápasů" vypadalo jako úspěch.
> Chybí-li kurzy jen u části zápasů (např. už začaly), zůstává u varování.
>
> Od 4. 11. 2026 zápasy, ke kterým OddsPortal nic nestáhl (i když spadl
> celý), a které ještě nezačaly, dohledá **záloha z BetExploreru**
> (`uo.scrape`, vypínač ``oddsportal.zaloha_betexplorer``). Krok tedy selže
> jen tehdy, když nedodá kurzy ani jeden ze zdrojů.

#### `krok_l1() -> None`

> Featury nad historií → `l1.games_features`.
>
> Počítá **jednu sezónu na běh** — rolling okna se přes hranici sezóny
> nepřenášejí. Sezónu bere z `scripts.pipeline.season.current_season()`.

#### `krok_vyhodnoceni() -> None`

> Doplní výsledek a zisk k dřív doporučeným sázkám (bod B1).
>
> Sázka se zapisuje v den, kdy se doporučí — bez výsledku, ten tehdy
> neexistuje. Tenhle krok ji dopočítá, jakmile je zápas v `l1.games_features`.
> Proto **až po** kroku `l1`.
>
> 🔴 Vyhodnocuje se v **základní hrací době** (`total_goals` z L1, tedy
> 60 minut). Total včetně prodloužení by ROI srazil na zlomek.

#### `krok_monitoring() -> None`

> Sedí skutečnost na to, co krok 5 předpověděl? (bod T1)
>
> Až **po** kroku `vyhodnoceni`, aby se počítalo i s dnešními výsledky.
>
> ⚠️ **Nic nezastavuje.** Na rozdíl od `kontrola` tenhle krok neříká, že
> jsou data špatně — říká, jak si vedeme, a to je informace, ne závada.
> Rozhodnutí „přehodnotit" patří člověku; kód ho jen umí doložit číslem.
>
> 🔴 Smysl je jediný: bez očekávaného rozdělení je „prohráváme"
> nerozlišitelné od „tohle je normální výkyv". Při rozptylu jedné sázky a
> nulovém bodě na 62,9 % úspěšnosti je druhá možnost ta pravděpodobnější.

#### `krok_kontrola() -> None`

> Má databáze pro běžící sezónu skutečně všechno? (bod B2)
>
> Pouští se **na konci přípravy**, tedy po doplnění dat a ještě před tím,
> než se ručně dohledávají brankáři. Když data nejsou úplná, nemá smysl
> do vstupu investovat práci — a hlavně se nemá sázet: λ práh se počítá
> z odehraných zápasů sezóny, takže chybějící zápasy ho tiše posunou.
>
> 🔴 **Selhání tady zastaví celý běh.** Je to záměr: nesázet je levnější
> než sázet podle prahu z neúplné historie.

#### `krok_vstup(davka: str | None = None) -> None`

> Šablona `input/input.json` na nejbližší hrací den z NHL API.
>
> Předvyplní všechno kromě brankářů. Ty zůstávají ruční záměrně.
> S ``davka`` jen zápasy jedné dávky; dávka se zapíše do vstupu.

#### `krok_sazky(*, write_db: bool = True, quiet: bool = False, davka: str | None = None) -> None`

> Kurzy, predikce a výběr sázek — varianta A.
>
> Tohle je **týž kód**, jaký volá `v1_L2_production_prediction.ipynb`.
> Dávku bere ze vstupu; ``davka`` ji jen ověří.

#### class `Krok`

> Jeden krok denního běhu.
>
> :param jmeno: identifikátor pro ``--only``
> :param popis: co krok dělá, vypisuje se do hlavičky
> :param fn: funkce bez argumentů; výjimka = selhání kroku
> :param faze: ``priprava`` | ``sazky`` | ``rucne`` (mimo denní běh)

#### `spust(kroky: list[Krok], *, dry_run: bool = False) -> int`

> Pustí kroky za sebou a vrátí 0 / 1.
>
> 🔴 **Při selhání kroku se další NESPOUŠTĚJÍ.** Pořadí není kosmetika —
> scrape kurzů čte `l0.game_list`, L1 potřebuje MoneyPuck i brankáře.
> Krok, který staví na neúplných datech, by chybu neohlásil, jen tiše
> spočítal něco jiného.
>
> ⚠️ Opak `scripts/check_all.py`, kde se po selhání pokračuje — tam jde
> o zjištění stavu, tady o výrobu dat.
>
> :param dry_run: jen vypsat pořadí, nic nespouštět

#### `main(argv: list[str] | None = None) -> int`

> Vstupní bod denního běhu — viz docstring modulu.
>
> :returns: 0 = prošlo, 1 = některý krok selhal


---

## Produkční pipeline (`scripts/pipeline/`)

### `scripts/pipeline/__init__.py`

> Produkční pipeline — jediný zdroj pravdy pro denní běh.
>
> Notebooky ve `scripts/prototypes/` i `main.py` volají **tenhle** kód; ani jeden
> z nich si logiku nedrží sám. Je to jediná podoba, ve které dává „notebook a
> .py jsou 1:1" ověřitelný smysl: dvě kopie téhož kódu se totiž rozejdou a nic
> to neohlásí — přesně tak srazilo useknuté ``poisson.pmf`` referenční ROI
> znatelně dolů, protože backtest a produkce počítaly každý jinak.
>
> Rozdělení:
>
> ``season``
>     která sezóna právě běží a pojistka, že se nesází na den mimo ni
> ``l2_production``
>     denní predikce a výběr sázek (varianta A) — krok za krokem i najednou


### `scripts/pipeline/game_input.py`

> Vstupní seznam zápasů na den (`input/input.json`) — bod A2.
>
> Do 17. 9. 2026 se vypisoval **celý ručně**: datum, oba týmy i oba brankáře.
> Tři ze čtyř údajů přitom zná NHL API a ruční opis je zbytečná příležitost
> k překlepu — prohozené domácí a hosté by model nespadly, jen by mu obrátily
> `is_home` a celý zápas by se spočítal špatně.
>
> Co dělá tenhle modul
> --------------------
> Vygeneruje šablonu na daný hrací den s předvyplněným **vším kromě brankářů**
> a brankáře nechá jako ``null``.
>
> 🔴 **Brankáři zůstávají ruční záměrně** (rozhodnuto dřív a platí to dál).
> NHL API pravděpodobné brankáře před zápasem nezná; skládají se ručně z pěti
> zdrojů a vybírá se nejpravděpodobnější varianta. Automatizovat se to smí nanejvýš
> jako **návrh ke kontrole**, ne jako hodnota, která se použije sama.
>
> ⚠️ Nevyplněný brankář se NESMÍ prohlédnout
> ------------------------------------------
> ``opp_backup_goalie`` se počítá jako „je tohle ID jiné než hlavní brankář?".
> Kdyby zůstalo ``null``, vyjde porovnání True a model dostane „chytá náhradník"
> u každého zápasu — tiše a u všech stejně. Proto :func:`validate` chybějícího
> brankáře hlásí jako chybu a produkční běh na něj spadne.
>
> Dávky (rozhodnuto 5. 10. 2026)
> ------------------------------
> O víkendech začíná část zápasů odpoledne nebo večer našeho času, zbytek
> v noci. Kdo chystá vstup na zápas v 19:00, musel by brankáře nočních zápasů
> hádat zhruba 12 hodin dopředu. ``--davka casne | nocni`` proto vezme jen
> zápasy jedné dávky (`filtr_davky`) a dávku zapíše do vstupu; `DayRun` ji
> odtud převezme. Bez ``--davka`` je to celý den jako dřív.
>
> Spuštění
> --------
> ``python -m scripts.pipeline.game_input``              — nejbližší hrací den
> ``python -m scripts.pipeline.game_input --day 2026-09-29``
> ``python -m scripts.pipeline.game_input --davka casne`` — jen časné zápasy
> ``python -m scripts.pipeline.game_input --check``      — jen zkontroluje stávající

**Konstanty**

| název | hodnota |
|---|---|
| `PROJECT_ROOT` | `Path(__file__).resolve().parents[2]` |
| `INPUT_PATH` | `PROJECT_ROOT / 'input' / 'input.json'` |
| `ARCHIVE_DIR` | `PROJECT_ROOT / 'input' / 'archiv_inputs'` |
| `GOALIE_SOURCES` | `['MoneyPuck game-level (hlavní, udává i procento)', 'https://www.dailyfaceoff.com/starting-goalies', 'https…` |
| `DAVKY` | `('casne', 'nocni')` |
| `ZONA` | `ZoneInfo('Europe/Prague')` |

#### class `MissingGoalies(RuntimeError)`

> Vstup nemá vyplněné brankáře — nesmí se s ním počítat.

#### `casne_zapasy(sched: pd.DataFrame) -> pd.Series`

> Které zápasy rozpisu patří do časné dávky.
>
> Časný = začátek v našem čase před hranicí ``davka.hranice`` (config)
> **v den hracího dne podle NHL** (``date_et``). Noční zápas v 01:00 SEČ
> tedy patří k témuž hracímu dni jako ten v 19:00 předchozího večera, jen
> do jiné dávky. Hranice se skládá jako místní čas a teprve pak lokalizuje,
> takže ji nepřesune ani den změny času.

#### `filtr_davky(sched: pd.DataFrame, davka: str | None) -> pd.DataFrame`

> Zápasy rozpisu jedné dávky; ``None`` = celý den beze změny.
>
> Jediné místo, které o dávce rozhoduje — volá ho `build()` i stahování
> kurzů (`upcoming_odds.schedule`), aby vstup a kurzy nemohly vzít každý
> jiné zápasy.

#### `build(game_day, *, previous: dict | None = None, davka: str | None = None) -> dict`

> Šablona vstupu pro jeden hrací den, případně jen pro jednu dávku.
>
> ``previous`` umožňuje přenést už vyplněné brankáře, když se šablona
> generuje na týž den znovu (například když se ráno přidal zápas).
>
> :raises ValueError: den nemá zápas základní části, nebo zvolená dávka
>     ten den nemá žádný zápas

#### `validate(data: dict) -> None`

> Zkontroluje, že jsou vyplnění oba brankáři u každého zápasu.
>
> :raises MissingGoalies: a vypíše, u kterých zápasů chybí. Bez toho by se
>     ``opp_backup_goalie`` tiše nastavilo na 1 u všech zápasů.

#### `load(path: Path | str = INPUT_PATH) -> dict`

> Načte `input.json`. Bez validace — tu dělá `validate()`.

#### `write(data: dict, path: Path | str = INPUT_PATH, *, archive: bool = True) -> Path`

> Zapíše vstup a předchozí verzi odloží do archivu.
>
> Archiv je tu proto, aby šlo zpětně doložit, **s jakým vstupem** se ten den
> počítalo — hlavně které brankáře jsme čekali. Dávka je v názvu souboru,
> jinak by noční vstup přepsal v archivu časný téhož dne.

#### `main(argv: list[str] | None = None) -> int`

> CLI — vygeneruje šablonu vstupu, nebo (``--check``) ověří stávající.
>
> :returns: 0 = v pořádku, 1 = chybí brankáři (`MissingGoalies`)


### `scripts/pipeline/history.py`

> Historie tým–zápas — společný základ pro L1 i pro produkci.
>
> Obě strany potřebují totéž: spojit `l0.game_list` (BetExplorer) s
> `l0.game_advanced_stats` (MoneyPuck) přes oficiální NHL ID a převést výsledek
> z řádku na zápas na řádek na tým a zápas.
>
> 🔴 **Proto je to tady, a ne dvakrát.** Přesně tenhle blok byl do 24. 8. 2026
> doslova zkopírovaný v L1 i v produkci — v obou 1 246 znaků, bajt v bajt
> stejných. Kopie se rozejde a nic to neohlásí; v tomhle projektu to stálo
> referenční ROI (useknuté ``poisson.pmf``).
>
> ⚠️ Vrací se vždy **jedna sezóna**. Rolling okna se přes hranici sezóny
> nepřenášejí, takže míchat sezóny do jednoho běhu by featury tiše zkazilo.

#### `load_l0(season: str, engine = None) -> dict[str, pd.DataFrame]`

> Surová L0 data jedné sezóny.
>
> :returns: ``{"base", "stats", "dist", "goalies"}``. ``dist`` je statická
>     (vzdálenosti mezi arénami), takže se podle sezóny nefiltruje.

#### `prepare_base(df_base: pd.DataFrame) -> pd.DataFrame`

> Rozloží `teams` a `score` z BetExploreru na sloupce.
>
> 🔴 ``score_60min()`` odečítá gól vítězi u značek ``AET`` i ``AfP``, protože
> po 60 minutách byl zápas nerozhodný. **Celý model i backtest stojí na téhle
> hodnotě** — vypořádání včetně prodloužení edge prakticky zlikviduje.

#### `merge_sources(df_base: pd.DataFrame, df_stats: pd.DataFrame, *, quiet: bool = False) -> pd.DataFrame`

> Spojí BetExplorer s MoneyPuckem přes oficiální NHL ID — **průnik** zdrojů.
>
> Párování dělá `bx.map_to_nhl_ids()` podle **skóre**: MoneyPuck gól
> z prodloužení počítá, rozhodující nájezd nepočítá. Ověřeno na všech
> 6 560 zápasech pěti sezón, nula výjimek. Nejednoznačné párování
> (víc protějšků, jedno NHL ID dvakrát) je pořád tvrdá chyba.
>
> Zápas, který má jen **jeden** ze zdrojů, se do historie nedostane a vypíše
> se (nález C1, 1. 10. 2026). V živé sezóně je to běžný stav: MoneyPuck
> vydává po dávkách, BetExplorer výsledky taky ne hned. Dřív tu byla
> bijekce povinná a L1 i `sazky` na takovém zápase **spadly**; opačný případ
> (MoneyPuck má, BetExplorer ne) inner join tiše zahodil.
>
> 🔴 **Tolerance je bezpečná jen díky kontrole úplnosti** v
> `DayRun.check_history()` (C2): zápas, který v historii chybí, tam zastaví
> sázení. Bez ní by se z hlasité chyby stala tichá — featury o zápas pozadu.
>
> ⚠️ Dřív se páralo přes `prefix_key + datum ±1 den + pořadí v rámci dne`.
> Pořadí ze stránky neodpovídá chronologii, takže u dvojzápasu se prohodilo
> skóre: Pittsburgh–Florida 4. a 5. 4. 2026 dostal přilepené skóre 5:2
> k zápasu, který skončil 9:4.
>
> Konvence sufixů zůstává: ``_x`` = BetExplorer, ``_y`` = MoneyPuck.

#### `_report_unmatched(df_base: pd.DataFrame, df_stats: pd.DataFrame, mapping: pd.DataFrame, *, quiet: bool = False) -> None` *(soukromá)*

> Vypíše zápasy, které má jen jeden ze zdrojů, a proto v historii nejsou.

#### `team_game_rows(df_base: pd.DataFrame, df_stats: pd.DataFrame, *, quiet: bool = False) -> pd.DataFrame`

> Řádek na tým a zápas — to, čemu L1 říká ``team_game_df_pre``.
>
> Jen zápasy, které mají oba zdroje (viz `merge_sources`).


### `scripts/pipeline/l0.py`

> L0 — sběr surových dat. Čtyři zdroje, čtyři funkce.
>
> Přepsáno z notebooků do modulu 17. 9. 2026, aby `main.py` a notebooky volaly
> **týž kód**. Notebooky zůstávají prototypy: jedna buňka na krok.
>
> 🔴 **L0 je věrné zrcadlo svých zdrojů.** NHL ID se do tabulek z BetExploreru
> neukládá — párování patří až do L1 (`scripts/pipeline/history.py`). Jinak by
> se do surové vrstvy zapekl odhad, který se nedá přezkoumat.
>
> Pořadí je věcné
> ---------------
> ``vysledky`` musí být první: `l0.game_list` je to, na co navazuje všechno
> ostatní, a scrape kurzů z něj čte seznam zápasů.
>
> Inkrementálnost
> ---------------
> Všechny čtyři berou to, co v databázi **chybí**, ne „co nově přibylo".
> Rozdíl je podstatný: podle „nově přibylo" by jedno selhání znamenalo trvalou
> díru, kdežto takhle se výpadek dožene sám.
>
> ⚠️ **`vysledky` má jako jediný tvrdý dosah zpět.** Čistá cesta
> `/hockey/usa/nhl/results/` v běžící sezóně ukazuje **jen aktuální kalendářní
> měsíc** (v zóně stránky). Zápasy z konce předchozího měsíce, které denní běh
> nestihl, si `vysledky` dohledá sám na stránkách jejich domácích týmů
> (`_zachrana_cilena`). Na starší a větší díru je `zachrana_vysledky()`
> (32 dotazů, dosah zhruba půl sezóny). Viz `docs/SCRAPING.md`.

**Konstanty**

| název | hodnota |
|---|---|
| `_MP_RENAME` | `{'x_goals_percentage': 'home_x_goals_percentage', 'corsi_percentage': 'home_corsi_percentage', 'fenwick_per…` |
| `_MP_ZAKLAD` | `['game_id', 'date', 'season', 'home_team', 'away_team']` |
| `_MP_VELICINY` | `['goals', 'x_goals', 'x_goals_percentage', 'corsi_percentage', 'fenwick_percentage', 'x_on_goal', 'flurry_a…` |

#### `_say(msg: str, quiet: bool = False) -> None` *(soukromá)*

> Výpis průběhu, umlčitelný přes ``quiet``.
>
> Notebook si mezivýsledky zobrazuje sám (vrácený DataFrame), takže by
> dvojí výpis jen překážel; `main.py` naopak chce vidět, co se děje.

#### `vysledky(*, season_start_year: int | None = None, engine = None, write_db: bool = True, quiet: bool = False) -> pd.DataFrame`

> Které zápasy se odehrály, kdy a jak dopadly.
>
> Práce je rozdělená mezi dva zdroje podle toho, kdo co ví nejlíp:
>
> * **NHL API** — které zápasy patří do základní části (``gameType == 2``),
>   datum a skóre. Oficiální zdroj, žádné parsování HTML.
> * **BetExplorer**, čistá cesta ``/results/`` — pouze
>   ``betexplorer_match_id``. Je to primární klíč `l0.game_list` i spojovací
>   klíč na kurzy; NHL API ho nezná a odvodit se nedá.
>
> Denní běh = **1 dotaz na BetExplorer + 1–4 na NHL API**. Dřív se stahovala
> celá sezóna (~1 MB, 1 312 zápasů) při každém běhu.
>
> Dohraný zápas, který na stránce není, se řeší ve dvou krocích:
>
> 1. **Je už v `l0.game_list`?** Pak to díra není (`_uz_v_databazi`). Dřív se
>    takový zápas hlásil jako chybějící a radila se záchranná cesta.
> 2. **Není ani tam** → cílená záchrana ze stránek domácích týmů
>    (`_zachrana_cilena`). Typicky po přelomu měsíce: časné zápasy
>    posledního dne měsíce se dohrají až po denním běhu a druhý den je
>    stránka, která ukazuje jen nový měsíc, už nevypíše. Co nedohledá ani
>    záchrana, se vypíše 🔴 a zachytí to kontrola úplnosti před sázkou.

#### `_uz_v_databazi(engine, season: str, played: pd.DataFrame) -> pd.Series` *(soukromá)*

> NHL ID dohraných zápasů, které už v `l0.game_list` jsou.
>
> `l0.game_list` NHL ID nenese (L0 je zrcadlo zdroje), takže se uložené
> řádky párují na rozpis týmž pravidlem jako stránka: domácí, hosté, datum
> s posunem 0 nebo +1 den a skóre.

#### `_zachrana_cilena(chybi: pd.DataFrame, rok: int, quiet: bool = False) -> pd.DataFrame` *(soukromá)*

> Dohledá chybějící zápasy na stránkách jejich **domácích** týmů.
>
> Na rozdíl od `zachrana_vysledky()` se neptá na všech 32 týmů, jen na ty,
> kterých se díra týká: sitemapa a jedna stránka na tým. Páruje se týmž
> pravidlem jako výpis sezóny, ale jen proti chybějícím zápasům, takže
> nic jiného nepřidá.

#### `zachrana_vysledky(*, season_start_year: int | None = None, engine = None, quiet: bool = False) -> pd.DataFrame`

> Záchranná cesta pro díru starší než dosah ``/results/``.
>
> Bere rozpisy jednotlivých týmů (``/hockey/team/{slug}/{id}/results/``),
> což je taky čistá cesta: **32 dotazů**, dosah ~50 zápasů na tým, tedy
> ~59 % sezóny. Na ještě starší díru zbývá `bx.fetch_results()` — zakázaná
> cesta, **vědomě a jednou**, ne z cronu.
>
> Nic nezapisuje; vrací, co v databázi chybí, aby se na to dalo podívat.

#### `moneypuck(*, season_start_year: int | None = None, write_db: bool = True, quiet: bool = False) -> pd.DataFrame`

> Pokročilé statistiky zápasů z MoneyPucku.
>
> Stažení je **podmíněné** přes ``If-Modified-Since``: když se zdroj
> nezměnil, přijde 304 a nula bajtů (0,3 s). Volat se tedy smí při každém
> běhu.
>
> ⚠️ **Proč to není kosmetika:** 4. 9. 2026 ležel na disku výtisk
> z 18. 4. 2026, zatímco zdroj byl z 15. 6. 2026 — a kdo notebook pustil,
> netušil, jak stará data čte.

#### `_goalies_from_box(box: dict, team_side: str) -> list[dict]` *(soukromá)*

> Řádky brankářů jedné strany z boxscore NHL API.

#### `brankari(*, season_start_year: int | None = None, engine = None, write_db: bool = True, quiet: bool = False) -> pd.DataFrame`

> Kdo který zápas chytal a jak mu to šlo.
>
> ⚠️ Tohle je **historie**, ne predikce na dnešek. Pravděpodobného brankáře
> na nadcházející zápas NHL API nezná — ten zůstává ruční vstup.
>
> Stahuje se **inkrementálně** (`gl.games_to_track`): zápas, který
> v `l0.goalie_tracker` chybí, nebo se odehrál v posledních `days_back`
> dnech. Do 17. 9. 2026 tu byl filtr ``gameDate > '2026-03-28'``, který by
> v nové sezóně propustil **každý** zápas.

#### `kurzy_historie(*, season: str | None = None, engine = None, write_db: bool = True, quiet: bool = False) -> pd.DataFrame`

> Kurzy **odehraných** zápasů, po jednotlivých sázkovkách.
>
> ⚠️ **Do denního běhu tohle nepatří.** Rozhodnuto 2. 9. 2026: kurzy
> odehraných zápasů jsou výhradně vstup pro budoucí backtesty, takže stačí
> **čtvrtletně**. Denní režim stahuje každý zápas 3,0× za sezónu místo
> jednou.
>
> Ukládá se po sázkovkách, ne jedna agregovaná hodnota — „vezmi maximum" je
> sázkařské rozhodnutí, ne vlastnost zdroje. Nejlepší kurz dopočítá
> `bt.best_odds()`.


### `scripts/pipeline/l1_features.py`

> L1 — featury nad historií jedné sezóny → `l1.games_features`.
>
> Přepsáno z `L1_transformation_history.ipynb` do modulu 17. 9. 2026, aby
> `main.py` a notebook volaly **týž kód**. Notebook zůstává prototypem: má
> jednu buňku na krok, každá zavolá jednu funkci a ukáže, co vrátila.
>
> ⚠️ **Počítá se vždy JEDNA sezóna.** Rolling okna se přes hranici sezóny
> nepřenášejí, takže míchat sezóny do jednoho běhu by featury tiše zkazilo.
> Sezóna se bere z `scripts/pipeline/season.py`, nikde se nezapisuje natvrdo.
>
> Co se počítá
> ------------
> ``rolling_features``   klouzavé průměry 5 a 10 zápasů + odvozené na úrovni zápasu
> ``fatigue_features``   rest days, b2b, 3in4, nacestované km
> ``goalie_features``    hlavní/náhradní brankář, sv_pct za 5 startů, odvozená rizika
> ``combine``            spojení všech tří na úrovni zápasu
>
> 🔴 Všechna rolling okna mají ``shift(1)``, takže do featury nikdy nevstoupí
> zápas, kterého se týká. Bez toho by byl model trénovaný na výsledku, který má
> předpovídat.
>
> 🔴 ``min_periods=w`` znamená, že kratší historie dá **NaN, ne průměr z toho
> mála**. Produkce to musí dělat stejně (`l2_production.FeatureBuilder._last_n`),
> jinak model dostane řádek, jaký nikdy neviděl.

**Konstanty**

| název | hodnota |
|---|---|
| `WINDOWS` | `[5, 10]` |
| `TARGET_COLS` | `['goals', 'goals_against', 'x_goals', 'x_goals_against', 'high_danger_shots', 'high_danger_shots_against', …` |
| `_RENAME` | `{'home_game_id_betx': 'game_id_betx', 'home_game_id_mp': 'game_id_mp', 'home_date_betx': 'date_betx', 'home…` |

#### `_say(msg: str, quiet: bool = False) -> None` *(soukromá)*

> Výpis průběhu, umlčitelný přes ``quiet``.
>
> Notebook si mezivýsledky zobrazuje sám (vrácený DataFrame), takže by
> dvojí výpis jen překážel; `main.py` naopak chce vidět, co se děje.

#### `add_rolling(df: pd.DataFrame, *, group_col: str, date_col: str, target_col: str, windows = WINDOWS) -> pd.DataFrame`

> Klouzavé průměry jedné veličiny přes zadaná okna.
>
> ``shift(1)`` je tu to podstatné — průměr se počítá **ze zápasů před**
> tím současným. ``min_periods=w`` pak zajistí, že kratší historie dá NaN.

#### `_join_sides(team_rows: pd.DataFrame) -> pd.DataFrame` *(soukromá)*

> Z řádků tým–zápas udělá řádek na zápas (``home_*`` a ``away_*``).

#### `rolling_features(team_rows: pd.DataFrame) -> pd.DataFrame`

> Klouzavé průměry a z nich odvozené featury na úrovni zápasu.

#### `fatigue_features(team_rows: pd.DataFrame, df_dist: pd.DataFrame) -> pd.DataFrame`

> Odpočinek, back-to-back, tři zápasy ve čtyřech dnech a nacestované km.
>
> ⚠️ Spojité míry únavy (`rest_days`, `travel_km`) vyšly v kroku 4.5 jako
> **mrtvé** (p = 0,65 a 0,66); model v1 je nepoužívá. Prahové ano —
> ``b2b`` má p = 0,0074. Sloupce se počítají dál, protože se z nich ``b2b``
> odvozuje a protože je levné je mít.
>
> 🔴 ``travel_diff_km`` je ``away − home``, ne ``home − away``. Název to
> neříká a kdo featuru vezme podle jména, dostane ji **obráceně** — ověřeno
> na celé tabulce (shoda 1,0000). `rest_diff` je přitom home − away.

#### `goalie_features(df_g: pd.DataFrame, *, quiet: bool = False) -> pd.DataFrame`

> Kvalita brankáře — kdo chytá a jak mu to šlo za posledních 5 startů.
>
> 🔴 **Hlavní brankář se určuje K DATU ZÁPASU**, ne za celou sezónu.
> Do 7. 9. 2026 se počítal sezónním argmaxem, takže u říjnového zápasu
> featura `opp_backup_goalie` věděla, kdo bude mít v dubnu nejvíc startů.
> Naměřený dopad: **~11 % řádků mění hodnotu**, a nejen na začátku sezóny —
> po 41. zápase pořád 4,9 %. Výpočet je v `scripts/utils/goalies.py`, aby
> ho volala i produkce a nemohly dát jinou odpověď.
>
> ⚠️ ``Int64`` s ``pd.NA`` se převádí na ``float`` s ``NaN``: ``pd.NA`` se
> chová v aritmetice jinak a hlavně se s ním nedá násobit ``goalie_risk_5``.
> NaN je tu správná hodnota — u prvního zápasu týmu v sezóně hlavní brankář
> ještě neexistuje.

#### `combine(rolling: pd.DataFrame, fatigue: pd.DataFrame, goalies: pd.DataFrame) -> pd.DataFrame`

> Spojí tři bloky featur na úrovni zápasu do finálního tvaru.

#### `to_db(final_df: pd.DataFrame, conn_string: str | None = None) -> None`

> Zápis do `l1.games_features`.
>
> ⚠️ ``*_is_backup_starter`` je v databázi ``integer`` a float NaN se do něj
> vložit nedá — zapíše se tedy NULL. ``dtype=object`` je nutné, ne kosmetika:
> ``.map(lambda v: None if …)`` nechá sloupec ``float64`` a pandas si
> ``None`` převede zpátky na NaN, takže by insert spadl na „integer out of
> range" úplně stejně jako bez převodu.

#### `build(season: str, *, engine = None, quiet: bool = False) -> pd.DataFrame`

> Celá L1 pro jednu sezónu. `main.py` volá tohle, notebook po krocích.

#### `run(season: str, *, engine = None, write_db: bool = True, quiet: bool = False) -> pd.DataFrame`

> Spočítá featury jedné sezóny a (volitelně) je zapíše do `l1.games_features`.
>
> Tohle je vstupní bod, který volá `main.py` i prototypový notebook —
> `build()` je čistý výpočet, `run()` k němu přidá zápis.
>
> ⚠️ **Jedna sezóna na běh.** Rolling okna se přes hranici sezóny
> nepřenášejí, takže dávkový přepočet historie je smyčka přes sezóny.
>
> :param write_db: False = jen spočítat a vrátit, nic nezapisovat


### `scripts/pipeline/l2_production.py`

> Denní produkční běh L2 — predikce λ a výběr sázek podle varianty A.
>
> **Jediný zdroj pravdy.** `scripts/prototypes/v1_L2_production_prediction.ipynb`
> i `main.py` volají tenhle modul; ani jeden z nich si logiku nedrží. Notebook
> je tím pádem krok za krokem tentýž běh jako produkce — každá buňka zavolá
> jednu metodu a ukáže, co vrátila.
>
> Proč to takhle
> --------------
> „Notebook a .py jsou 1:1" nemůže znamenat „obojí obsahuje týž kód" — to je
> kopie, a kopie se rozejde, aniž by to cokoli ohlásilo. V tomhle projektu se
> to stalo nejmíň třikrát: wide→long byl bajt v bajt zkopírovaný v L1 i
> v produkci, výběrová pravidla byla ve dvou noteboocích, a useknuté
> ``poisson.pmf`` způsobilo, že backtest ukazoval sázky, které produkce nikdy
> nenavrhne, a nic to neohlásí. 1:1 tedy znamená **táž volaná
> funkce**, a to se dá ověřit — viz `scripts/check_production_v1.py`.
>
> Co běh dělá
> -----------
> 1. načte model v1 (sada K4, 11 featur) a vstupní seznam zápasů
> 2. **stáhne kurzy** — hned po vstupu, ne až po featurách (B2): snímek cen
>    se zpětně stáhnout nedá, takže nesmí záviset na tom, jestli projde zbytek
> 3. z `l0` postaví historii tým–zápas (wide → long)
> 4. **ověří, že historie je úplná** (C2) — jinak se nesází
> 5. dopočítá featury K4 pro každý tým nadcházejícího zápasu
> 6. spočítá λ a z nich fair kurzy na liniích
> 7. **krok 1 varianty A:** práh λ z odehraných zápasů běžící sezóny
> 8. **krok 2 varianty A:** linie, strana a mez edge ze `strategy.yaml`, λ ≤ práh
> 9. vypíše sázkový lístek (ploché sázení, `bt.STAKE_CZK`)
>
> Pořadí určuje nevratnost: co se nedá dohnat (kurzy), jde první; co by
> tiše zkreslilo výsledek (neúplná historie), zastaví běh dřív, než se počítá.
>
> 🔴 Práh λ je místo, kde se produkce a backtest můžou tiše rozejít, a stálo by
> to celý edge. Proto ho počítá `bt.lambda_threshold_at()` — táž funkce, přes
> kterou jde backtest — a λ odehraných zápasů se dopočítává z `l1.games_features`
> **týmž modelem**, jakým se počítá λ nadcházejícího zápasu.

**Konstanty**

| název | hodnota |
|---|---|
| `PROJECT_ROOT` | `Path(__file__).resolve().parents[2]` |
| `MODEL_DIR` | `PROJECT_ROOT / 'model' / 'poisson_model_v1'` |
| `INPUT_PATH` | `PROJECT_ROOT / 'input' / 'input.json'` |
| `ROLL_5` | `5` |
| `ROLL_10` | `10` |
| `FAIR_ODDS_LINES` | `[2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5]` |
| `DB_COLUMN_NAME` | `{'team_x_goals_avg_5*opp_x_goals_against_avg_5': 'xg_interaction'}` |

#### class `IncompleteHistory(RuntimeError)`

> V historii chybí zápas odehraný před dnem sázky — dnes se nesází (C2).
>
> Tvrdá chyba ze stejného důvodu jako `game_input.MissingGoalies`: tiché
> pokračování by spočítalo featury o zápas pozadu a práh λ z kratší
> historie, a nic by to neohlásilo.

#### `_say(msg: str, quiet: bool = False) -> None` *(soukromá)*

> Výpis průběhu, umlčitelný přes ``quiet``.
>
> Notebook si mezivýsledky zobrazuje sám (vrácený DataFrame), takže by
> dvojí výpis jen překážel; `main.py` naopak chce vidět, co se děje.

#### class `FeatureBuilder`

> Featury sady K4 pro zápas, který se teprve odehraje.
>
> Všechno se počítá výhradně ze zápasů **striktně před** dnem zápasu
> (``date_mp < as_of``). Při dopředném běhu to vychází stejně jako prosté
> „posledních pět", protože v datech nic pozdějšího není — ale při zpětném
> přepočtu staršího dne by se bez toho braly nejnovější zápasy, tedy
> budoucnost.
>
> 🔴 **Okno 10 znamená, že tým musí mít odehráno 10 zápasů, ne 5.** L1 to má
> jako ``shift(1).rolling(10, min_periods=10)``, takže na kratší historii je
> NaN a model takový řádek nikdy neviděl. Produkce to musí dělat stejně —
> proto :meth:`_last_n` vrací ``None`` a featura vyjde NaN. **Na takový zápas
> se nesmí vsadit**; nesmí tiše propadnout jako nula.
>
> 🔴 **Součin se nikde neskládá ze sloupce** — dopočítává se tady. Je to
> skutečná interakce; sloupec ``model_attack_def_mismatch_*`` v L1 je
> navzdory názvu rozdíl a v modelu, který obě složky má, nepřidá nic
> (změřeno: rozdíl přidal zlomek toho, co součin).

##### `FeatureBuilder.__init__(self, team_games: pd.DataFrame, goalies: pd.DataFrame, distances: pd.DataFrame, features: list[str], season: str, *, quiet: bool = False)` *(soukromá)*

> Data si builder drží v paměti — jeden načtený stav na hrací den.
>
> :param team_games: dlouhý tvar tým–zápas z `history.team_game_rows()`,
>     tedy **tentýž**, ze kterého počítá L1
> :param goalies: starty brankářů (`is_starter_game`), pro
>     `gl.main_goalie_at()`
> :param distances: `l0.distance`; převede se na slovník v OBOU směrech,
>     protože tabulka drží každou dvojici jen jednou
> :param features: pořadí sloupců podle `feature_columns.json` modelu
> :param season: kvůli hláškám a pojistce `assert_day_in_season()`

##### `FeatureBuilder._team_history(self, team: str, as_of) -> pd.DataFrame` *(soukromá)*

> Zápasy týmu striktně před dnem ``as_of``, chronologicky.

##### `FeatureBuilder._last_n(self, df: pd.DataFrame, n: int, who: str, as_of)` *(soukromá)*

> Posledních ``n`` zápasů; méně než ``n`` = ``None``, jako `min_periods` v L1.

##### `FeatureBuilder.team_attack(self, team: str, as_of) -> dict`

> Útočné featury mého týmu: okno 5 i okno 10.

##### `FeatureBuilder.opponent_defense(self, opponent: str, as_of) -> dict`

> Obranné featury soupeře: okno 5 i okno 10.

##### `FeatureBuilder.goalie_sv_pct(self, goalie_id, as_of)`

> sv_pct brankáře za 5 startů.
>
> ⚠️ **Model v1 tuhle featuru NEPOUŽÍVÁ** — ``opp_goalie_sv_pct`` vyšlo
> v kroku 4.5 jako šum (p = 0,71). Zůstává k porovnání; informaci
> o brankáři nese ``opp_backup_goalie``. Že se nevolá, je důvod, proč
> produkce začne v sezóně sázet o několik dní dřív.

##### `FeatureBuilder.is_backup(self, goalie_id, team: str, as_of) -> int`

> Chytá náhradník? Hlavní brankář se určuje **k datu zápasu**.
>
> Tentýž výpočet jako v L1 — obojí přes `gl.main_goalie_at()`, aby
> trénink a produkce nemohly dát jinou odpověď. Dřív se tu bralo argmax
> přes celou sezónu; při dopředném běhu to vyšlo stejně, ale zpětný běh
> by četl budoucnost.

##### `FeatureBuilder.rest_days(self, team: str, game_date) -> float`

> Dny odpočinku. Model v1 je jako featuru NEPOUŽÍVÁ (p = 0,66), ale
> ``team_b2b`` se z nich odvozuje — a to featura JE (p = 0,0074).
> Spojité míry únavy nefungují, prahové ano.
>
> Tým bez zápasu v sezóně = NaN, a tedy ``team_b2b = 0`` — přesně jako
> v L1, kde první zápas týmu má ``rest_days`` NaN a ``b2b`` 0.

##### `FeatureBuilder.travel_km(self, team: str, opponent: str, is_home: int, game_date) -> float`

> Nacestované km. ⚠️ Model v1 tuhle featuru NEPOUŽÍVÁ (p = 0,65).
> Zůstává pro případ, že se sada featur změní.

##### `FeatureBuilder.row(self, *, team: str, opponent: str, goalie_id, is_home: int, game_date) -> dict`

> Řádek tým–zápas se VŠEMI featurami K4.

##### `FeatureBuilder.game(self, game: dict) -> list[dict]`

> Dva řádky (domácí, hosté) pro jeden zápas ze vstupního JSONu.

##### `FeatureBuilder.frame(self, games_json: dict) -> pd.DataFrame`

> Z celého `input.json` udělá rámec featur — dva řádky na zápas.
>
> Tvar je **tým–zápas**, tedy týž, na jakém je model natrénovaný:
> `λ_total = λ_domácí + λ_hosté`.

#### class `DayRun`

> Jeden hrací den, krok za krokem.
>
> Každá metoda vrací, co spočítala, takže notebook může po každém kroku
> ukázat mezivýsledek a `main.py` je jen zavolá za sebou. Pořadí metod je
> závazné — každá staví na předchozí.
>
> :param season: sezóna; ``None`` = odvodí se ze dne zápasu (doporučeno)
> :param game_day: den, na který se sází; ``None`` = nejbližší den ze vstupu
> :param book_odds: hotové kurzy místo scrapu — pro zpětný běh a pro testy
> :param schedule: hotový rozpis sezóny z NHL API (`na.fetch_season`) místo
>     32 dotazů v :meth:`check_history` — pro zpětný běh a pro testy
> :param davka: ``casne`` | ``nocni`` | ``None``. Platí dávka zapsaná ve
>     vstupu (`game_input.build`); tenhle parametr ji jen **ověří** — když
>     nesedí, běh spadne dřív, než se něco stáhne

##### `DayRun.say(self, msg: str) -> None`

> Výpis kroku, umlčitelný přes ``quiet`` (notebook si tiskne sám).

##### `DayRun.load_model(self) -> list[str]`

> Model v1 a jeho sada featur.
>
> ⚠️ **Pořadí featur z `feature_columns.json` je ZÁVAZNÉ** — podle něj se
> skládá matice. Přeházení sloupců znamená jiné koeficienty na jiných
> featurách a nic to neohlásí.

##### `DayRun.load_input(self) -> dict`

> Seznam zápasů dne a z něj odvozený den, sezóna a dávka.
>
> Dávka (časné / noční zápasy) se bere ze vstupu, ne z parametru: vstup
> je to, k čemu se ručně doplnili brankáři, takže určuje, na co se sází.
> Práh λ je pro obě dávky tentýž — historie končí předchozím hracím dnem.

##### `DayRun.load_l0(self) -> pd.DataFrame`

> Historie tým–zápas z `l0` pro nastavenou sezónu.
>
> Spojení zdrojů a wide→long dělá `scripts/pipeline/history.py`, tedy
> **týž kód jako L1**. Do 17. 9. 2026 měla každá strana vlastní kopii —
> a přesně z takové kopie vznikl kdysi prohozený dvojzápas.
>
> Oddělené od :meth:`load_input` schválně: regresní test
> (`scripts/check_production_v1.py`) potřebuje `FeatureBuilder` pro
> **historickou** sezónu, kde žádný `input.json` neexistuje.

##### `DayRun.check_history(self) -> list`

> Je v historii **každý** zápas sezóny odehraný před dnem sázky? (C2)
>
> Proti NHL API se kontrolují vrstvy, ze kterých běh čte — `l0.game_list`,
> `l0.game_advanced_stats`, `l0.goalie_tracker`, `l1.games_features`
> (`check_coverage.uplnost_pred_dnem`, tytéž funkce jako krok
> `kontrola`) — a navíc historie v paměti, tedy spárované zápasy, ze
> kterých `FeatureBuilder` featury skutečně počítá.
>
> 🔴 **Proč bez tolerance:** v přípravě je chybějící včerejší zápas
> normální zpoždění zdroje. V den sázky by znamenal featury o zápas
> pozadu — u back-to-backu ``team_b2b = 0`` — a práh λ z kratší
> historie. Nic by nespadlo a vsadilo by se na jiná čísla.
>
> 🔴 **Bez téhle kontroly nesmí být párování zdrojů tolerantní**
> (`history.merge_sources`, C1): tolerance udělala z hlasité chyby
> tichou a tady se zase ozve.
>
> :raises IncompleteHistory: když některá vrstva zápas před dnem sázky
>     nemá; výpis řekne který a jak ho dohnat

##### `DayRun.build_features(self) -> pd.DataFrame`

> Featury K4 pro oba týmy každého zápasu ze vstupu.

##### `DayRun.predict(self) -> pd.DataFrame`

> λ každého týmu a z nich λ_total zápasu.
>
> ⚠️ Řádek s NaN featurou model nikdy neviděl (L1 ho zahazuje
> ``dropna()``). Vyjde z něj NaN λ a do výběru sázek se nedostane —
> ale ať je to VIDĚT, ne aby to tiše propadlo.

##### `DayRun.fair_odds(self) -> pd.DataFrame`

> Fair kurzy na liniích. Vzorec žije v `bt.goal_probs()`, aby produkce
> a backtest nemohly počítat každý jinak — dřív měl trénink
> ``poisson.pmf`` useknuté na 12 gólech a produkce plný ``poisson.cdf``.

##### `DayRun.threshold(self) -> float`

> Kvantil λ zápasů odehraných **do předchozího dne téže sezóny**.
>
> Postup:
>
> 1. vezmi odehrané zápasy běžící sezóny z `l1.games_features`
> 2. spočítej jim λ **týmž modelem** (v1), jakým se počítá λ
>    nadcházejícího zápasu — kdyby se lišil, srovnávalo by se jablko
>    s hruškou
> 3. práh = kvantil z λ zápasů striktně PŘED dnem, na který se sází
>
> 🔴 Tři věci, které se nesmí udělat jinak:
>
> * **jeden práh na celý herní den**, ne na zápas (opraveno 15. 9. 2026;
>   po zápasech to produkce nespočítá — pořadí uvnitř dne je artefakt)
> * **historie končí předchozím dnem** — zápasy hrané dnes dřív večer se
>   nezapočítávají, i když jsou dohrané; backtest je taky nezapočítal
> * **práh z minulé sezóny NEPOUŽÍVAT** — skórování se mezi sezónami
>   posouvá, takže by propustil řádově jiný podíl zápasů, než s jakým
>   pravidlo počítá
>
> ⚠️ Předpoklad: L1 běžící sezóny je aktuální. Když zaostane, spočítá se
> práh z kratší historie — tiše a špatným směrem. Proto se vypisuje,
> kolik zápasů v historii je a k jakému datu.

##### `DayRun.odds(self) -> pd.DataFrame`

> Kurzy sázkovek na nadcházející zápasy.
>
> Když se ``book_odds`` předaly do běhu, použijí se; jinak se stáhnou.
> To druhé je jediný článek řetězce, který se nedá ověřit jinak než
> naživo — proto se dá obejít.
>
> 🔴 **V běhu jde hned po :meth:`load_input`** (B2, 1. 10. 2026), ne až
> za featurami: snímek cen se zpětně stáhnout nedá, takže nesmí
> záviset na tom, jestli projde historie nebo predikce. Potřebuje jen
> ``game_day`` ze vstupu.
>
> Proběhl-li krok `kurzy` nedávno (do ``oddsportal.snimek_platnost_min``
> minut) a pokrývá všechny zápasy vstupu, vezme se jeho snímek
> (`uo.cerstvy_snimek`) a OddsPortal se znovu nenačítá. Do 10. 10. 2026
> se stahovalo vždy — pět minut po kroku `kurzy` tedy 11 stránek
> znovu, s 264 z 264 kurzů beze změny.

##### `DayRun.evaluate(self) -> pd.DataFrame`

> De-vig, edge, strana sázky. Vzorce jsou v `scripts/utils/betting.py`,
> aby backtest neměřil jiné sázky, než produkce doporučuje.
>
> ``over_book`` / ``under_book`` se nesou dál záměrně — bez jména
> sázkovky se sázka nedá podat. Notebook je do 17. 9. 2026 vypisoval
> v lístku, ale nikdy je neměl: kurzy se stahovaly jako sbalený řádek
> bez jména. Neprojevilo se to, protože ta buňka nikdy neběžela s daty.

##### `DayRun.select(self) -> pd.DataFrame`

> Krok 2 varianty A: linie, strana a mez edge ze `strategy.yaml`, λ_total ≤ práh.
>
> Klíčem je dvojice týmů, ne NHL ID — zápas se ještě neodehrál.
>
> ⚠️ Když je ``lam_thr`` NaN, neprojde nic (porovnání s NaN je False).
> To je záměr: „práh se nedá spočítat" znamená „dnes se nesází",
> ne „práh je nula".

##### `DayRun.overview(self) -> pd.DataFrame`

> Všechny dnešní zápasy na sázené lince — i ty, na které se nesází.
>
> Je z toho vidět, **proč** zápas neprošel: ``pod_prahem`` False znamená
> „není to nezvykle nízkoskórový zápas", malý ``best_edge`` znamená
> „cena není dost dobrá". Bez toho je prázdný výstup nerozlišitelný
> od rozbitého scrapu.

##### `DayRun.ticket(self) -> pd.DataFrame`

> Sázkový lístek — co a za kolik podat.
>
> Ploché sázení, `bt.STAKE_CZK` na sázku (rozhodnuto 16. 9. 2026).
>
> ⚠️ **Sázka se během sezóny nemění** a nepřepočítává podle toho, jak se
> daří. V tom je celé ploché sázení: nezávisí ani na počtu sázek
> v sezóně (dopředu ho neznáme a kolísá násobně), ani na dosavadním
> výsledku.
>
> 🔴 **Nedohánět ztráty.** I ve scénáři bez jakékoli výhody je medián
> konce sezóny nula, ale průběžný propad bývá hluboký. Propad NENÍ
> konečná ztráta — sezóna se z něj většinou vrátí. Zvyšovat sázku
> uprostřed propadu je jediný
> spolehlivý způsob, jak z dočasného propadu udělat trvalou ztrátu.

##### `DayRun.to_db(self, conn_string: str | None = None) -> None`

> Zápis do `l2` — doporučené sázky a featury, ze kterých vyšly.
>
> `l2.valuation_bets` drží **skutečně doporučené sázky** se vším, z čeho
> jejich vhodnost plyne: λ_total, práh toho dne, edge, kurz **i sázkovku**.
> Výsledek se doplní později (`scripts/pipeline/settlement.py`), jakmile
> je zápas dohraný.
>
> 🔴 **Kurz a práh v okamžiku doporučení jsou NENÁVRATNÉ údaje.** Kurz se
> do zápasu pohne a práh λ se den ode dne mění. Co se nezapíše teď, se
> zpětně nezrekonstruuje — proto se zapisuje i sázka, která se
> nakonec třeba nepodá.
>
> ⚠️ ``stake_czk`` se ukládá **jako hodnota**, ne jako odkaz na konstantu.
> Kdyby se `bt.STAKE_CZK` někdy změnila, staré řádky musí zůstat
> vyhodnocené původní sázkou, jinak přestane sedět historické ROI.

##### `DayRun.run(self, *, write_db: bool = False) -> pd.DataFrame`

> Všechny kroky za sebou. `main.py` volá tohle, notebook po krocích.
>
> Pořadí podle nevratnosti: kurzy hned po vstupu (B2), kontrola
> úplnosti historie (C2) před prvním výpočtem.


### `scripts/pipeline/monitoring.py`

> Monitoring — sedí skutečnost na to, co krok 5 předpověděl? (bod T1)
>
> Evidence sázek (`l2.valuation_bets`) i jejich vyhodnocení
> (`scripts.pipeline.settlement`) existují, ale samy o sobě **neříkají, jestli
> je výsledek v pořádku**. Bez očekávaného rozdělení je „prohráváme"
> nerozlišitelné od „tohle je normální výkyv" — a u strategie, kde je nulový
> bod hodně nad 50 % úspěšnosti, je „normální výkyv" ta pravděpodobnější
> odpověď skoro pořád.
>
> Co se srovnává
> --------------
> Skutečná posloupnost vyhodnocených sázek proti rozdělení, podle kterého se
> volila velikost sázky, a to **stejným losováním** — po hracích dnech, ne po
> sázkách. Kdyby se losovalo po sázkách, propad by vyšel menší, než jaký ve
> skutečnosti hrozí (sázky téhož dne jsou mírně kladně korelované). Proto se
> `day_blocks()` i losování **sdílejí** přes `scripts.utils.simulation` —
> kopie by se rozešla a monitoring by pak měřil proti jinému rozdělení, než
> podle kterého se rozhodovalo o jednotce.
>
> Srovnává se se **třemi scénáři pravdy** naráz, protože právě jejich překryv
> je celá informace:
>
> ===========================  ============================================
> bodový odhad                 kdyby byl nález pravdivý
> dolní mez CI                 kdyby byl slabší, ale skutečný
> pravidlo nefunguje           kdyby edge neexistoval
> ===========================  ============================================
>
> Konkrétní hodnoty jsou ve `strategy.yaml` (`monitoring.truths`).
>
> Dvě čísla, a každé se čte jinak
> -------------------------------
> * **Propad** (max od průběžného vrcholu) se porovnává s rozdělením propadu
>   při *témže počtu sázek*. Je to poctivé srovnání i při opakovaném koukání:
>   „max propad po n sázkách" je veličina, která s n roste, a porovnává se
>   vždy s rozdělením pro aktuální n. Překročení p95 tedy znamená, co říká.
> * 🔴 **Průběžný zisk se takhle číst NESMÍ.** Pás 5.–95. percentilu platí pro
>   *jeden* pohled na konci; kdo se dívá po každém běhu, protne dolní okraj
>   mnohem častěji než v 5 % sezón. Skript proto tu skutečnou míru rovnou
>   spočítá a vypíše, aby se z běžného výkyvu nedělal poplach.
>
> Rozhodovací hranice je z kroku 5 a tenhle skript ji nemění
> ----------------------------------------------------------
> Přehodnotit se má nad propadem, který odpovídá **vysokému percentilu scénáře
> „pravidlo nefunguje"** — tedy za hranicí, kde je model nejspíš horší než nic.
> Hodnota se **počítá živě** z týchž dat a týmž losováním, jakým se volila
> jednotka, aby se obě čísla nemohla rozejít; zapsaná
> `monitoring.prehodnotit_jednotek` ve `strategy.yaml` je jen pojistka pro
> případ, že podklad chybí.
>
> ⚠️ **Monitoring nic nezastavuje ani nemění velikost sázky.** Jen měří a hlásí
> — co s nálezem udělat, je rozhodnutí, ne něco, co si smí kód rozhodnout sám
> (tentýž důvod jako u `bt.mixed_market_check()`). A hlavně: 🔴 propad **není**
> konečná ztráta a na sérii proher se sázka **nezvyšuje ani nesnižuje**.
>
> Spuštění
> --------
> ``python -m scripts.pipeline.monitoring``              — zpráva
> ``python -m scripts.pipeline.monitoring --sims 5000``  — rychleji
> ``python -m scripts.pipeline.monitoring --strict``     — exit 1 při 🔴

**Konstanty**

| název | hodnota |
|---|---|
| `TRUTHS` | `[tuple(t) for t in cfg.get_strategy_value('monitoring.truths')]` |
| `PREHODNOTIT_JEDNOTEK` | `cfg.get_strategy_value('monitoring.prehodnotit_jednotek')` |
| `HORIZONT_PREHODNOCENI` | `cfg.get_strategy_value('monitoring.horizont_prehodnoceni')` |
| `DEFAULT_SIMS` | `20000` |

#### class `Stav`

> Co se skutečně stalo — spočítané z `l2.valuation_bets`.

##### `Stav.roi(self) -> float`

> Zisk ku vsazenému. ⚠️ Ne ku bankrollu — peníze se ze sázek vracejí.

##### `Stav.uspesnost(self) -> float`

> Podíl vyhraných sázek.
>
> ⚠️ Nulový bod **není 50 %** — při kurzu pod 2,0 stojí prohra celou
> jednotku a výhra přinese jen `kurz − 1`. Čte se proti ROI, ne proti
> polovině.

#### `nacti(engine = None, *, season: str | None = None) -> pd.DataFrame`

> Vyhodnocené sázky z evidence, seřazené chronologicky.
>
> ⚠️ **Uvnitř hracího dne se řadí podle `nhl_game_id`** — ne proto, že by
> to bylo správné pořadí (sázky téhož večera se vypořádají prakticky naráz
> a mezistav bankrollu nikdo nevidí), ale proto, že **to pořadí musí být
> jednoznačné**. Táž past jako u prahu λ: expandující okno posouvané zápas
> po zápase dává zápasům téhož večera různý výsledek podle pořadí, které je
> artefakt.
>
> Kolik ta libovůle stojí, je **změřeno**, ne odhadnuto: mezi nejhorším
> a nejlepším pořadím uvnitř dne je rozdíl řádu jednotek procent, tedy
> hluboko pod rozlišením rozhodnutí. Řadit se stejně musí pevně — a shodně
> s tím, jak sázky exportuje volba jednotky (``["date_et", "game_id"]``),
> protože obě strany musí dostat tutéž posloupnost.

#### `_propady(zisky_jednotek: np.ndarray) -> tuple[float, float]` *(soukromá)*

> (aktuální propad, maximální propad) z posloupnosti zisků v jednotkách.

#### `stav(bets: pd.DataFrame, engine = None, *, season: str | None = None) -> Stav`

> Shrne evidenci do jednoho `Stav`.
>
> ⚠️ Zisk se na jednotky převádí **řádek po řádku** přes `stake_czk` toho
> řádku, ne přes `bt.STAKE_CZK`. Kdyby se jednotka někdy změnila, stará
> sázka musí zůstat započítaná původní částkou — jinak by historický propad
> v jednotkách přestal odpovídat tomu, co se doopravdy stalo.

#### `simuluj(blocks, n_bets: int, shift: float, n_sims: int, rng) -> tuple[np.ndarray, np.ndarray]`

> (konečný zisk v jednotkách, max propad v jednotkách) pro každou cestu.
>
> Tenký obal nad `scripts.utils.simulation.simulate_flat_units()` — ta je
> sdílená s volbou jednotky, takže obě strany losují prokazatelně stejně.

#### class `Ocekavani`

> Rozdělení pro daný počet sázek a daný scénář pravdy.

##### `Ocekavani.percentil(self, pole: np.ndarray, hodnota: float) -> float`

> Podíl simulovaných sezón, které dopadly hůř nebo stejně.
>
> Čte se jako „kde v očekávání ležíme": 0,50 je přesně medián scénáře,
> 0,02 znamená, že jen 2 % simulací dopadly takhle špatně nebo hůř.

#### class `ChybiPodklad(RuntimeError)`

> Podklad pro losování není k dispozici — viz `podklad()`.

#### `podklad(recompute: bool = False)`

> Historické sázky jako podklad losování (týž soubor jako krok 5).
>
> Přednostně se volá privátní skript, který je umí z databáze přepočítat;
> když v instalaci není, zkusí se rovnou uložený CSV mezivýsledek. Když
> chybí obojí, vyhodí se `ChybiPodklad` — monitoring pak jen řekne, že
> srovnání s očekáváním udělat nejde, a **nespadne**.
>
> 🔴 Bez podkladu se dá dál vypsat skutečnost (kolik sázek, jaký zisk,
> jaký propad). Co nejde, je posoudit, **jestli je ten propad ještě
> normální** — a to je celý smysl monitoringu.

#### `ocekavani(n_bets: int, *, sims: int = DEFAULT_SIMS, seed: int = 11, bets_podklad: pd.DataFrame | None = None) -> list[Ocekavani]`

> Rozdělení konce a propadu pro `n_bets` sázek ve všech třech scénářích.

#### `hranice_prehodnoceni(*, sims: int = DEFAULT_SIMS, seed: int = 11, bets_podklad: pd.DataFrame | None = None) -> float`

> p99 propadu ve scénáři ROI = 0 přes tři sezóny, v jednotkách.
>
> Počítá se živě, aby nemohla utéct proti kroku 5. Když podklad chybí,
> vrací se zapsaná hodnota `PREHODNOTIT_JEDNOTEK`.

#### `podil_protnuti_pasu(n_bets: int, *, sims: int = DEFAULT_SIMS, seed: int = 7, bets_podklad: pd.DataFrame | None = None) -> float`

> Jak často cesta protne 5. percentil zisku **někdy během** sezóny.
>
> 🔴 Tohle je důvod, proč se z průběžného zisku nesmí dělat spoušť. Dolní
> okraj pásu je **bodový** 5. percentil: platí pro jeden pohled v jednom
> okamžiku. Kdo se dívá po každém běhu, dělá desítky pohledů a protne ho
> mnohem častěji než v 5 % sezón.
>
> Měří se tak, že se pás odhadne z jedné poloviny simulovaných cest
> (bodový 5. percentil po každé sázce) a podíl protnutí se spočítá na
> **druhé** polovině — jinak by se pás měřil sám na sobě. Scénář je ten
> nejoptimističtější, tedy za předpokladu, že je všechno v pořádku.

#### `verdikt(s: Stav, oc: list[Ocekavani], hranice: float) -> tuple[str, str]`

> (kód, věta). Rozhoduje **jen propad**, ne průběžný zisk.

#### `_kc(x: float, znamenko: bool = True) -> str` *(soukromá)*

> Koruny s mezerami. ⚠️ Formátuje se JEN číslo — `.replace(',', ' ')`
> přes celý f-string sežere i čárky ve větě (stalo se ve `staking.py`).

#### `skutecnost_strucne(s: Stav) -> str`

> Jen to, co se stalo — bez srovnání s očekáváním.
>
> Používá se, když chybí podklad pro losování: fakta se vypsat dají vždycky,
> posoudit „je ten propad ještě normální?" bez rozdělení ne.

#### `zprava(s: Stav, oc: list[Ocekavani], hranice: float, *, protnuti: float | None = None) -> str`

> Celá zpráva jako text (ať jde vypsat i z notebooku).

#### `report(engine = None, *, season: str | None = None, sims: int = DEFAULT_SIMS, quiet: bool = False) -> tuple[str, Stav | None]`

> Spočítá a (pokud ``quiet`` není) vypíše zprávu. Vrací (kód, stav).

#### `main(argv: list[str] | None = None) -> int`

> CLI — viz docstring modulu.
>
> :returns: 0 vždy, pokud není ``--strict``; s ním 1 při verdiktu
>     🔴 přehodnotit. Výchozí 0 je záměr: monitoring **neblokuje běh**,
>     protože prohraná série není vada pipeline.


### `scripts/pipeline/season.py`

> Sezóna, na kterou produkce běží.
>
> 🔴 **Proč tenhle modul existuje.** Produkční notebook měl do 17. 9. 2026
> ``season = '2025/2026'`` natvrdo a threshold cell z toho filtrovala
> `l1.games_features`. Kdyby se to 29. 9. nepřepsalo, spočítá se práh λ
> **z odehraných zápasů minulé sezóny** — tedy přesně ta zkratka, která je
> změřeně špatná: podíl propuštěných zápasů by se mezi sezónami rozjel řádově
> místo toho, aby držel cílový kvantil.
>
> **Nespadlo by to.** Vyšlo by číslo, sázelo by se podle něj a nikdo by se to
> nedozvěděl. Proto se sezóna neodvozuje ze zapsané konstanty, ale z data,
> na které se sází — a ještě se to kontroluje proti sezóně, kterou běh dostal.

#### class `SeasonMismatch(RuntimeError)`

> Sází se na den, který do nastavené sezóny nepatří.

#### `current_season(today: date | None = None) -> str`

> Sezóna, která právě běží (resp. naposledy začala), jako ``"YYYY/YYYY"``.
>
> Hranice je září (`dates.SEASON_START_MONTH`), protože NHL od 2026/27
> začíná už v září.

#### `season_of(day) -> str`

> Sezóna, do které patří konkrétní den.

#### `resolve(season: str | None = None, *, game_day = None, today: date | None = None) -> str`

> Sezóna pro běh: zadaná, nebo odvozená ze dne zápasu, nebo z dneška.
>
> Pořadí je záměrné. ``game_day`` má přednost před ``today``, aby šel běh
> pustit zpětně pro kontrolu staršího dne a sezóna se odvodila podle něj,
> ne podle toho, kdy se kontrola spouští.

#### `assert_day_in_season(game_day, season: str) -> None`

> Zařve, když den zápasu nepatří do sezóny, se kterou běh počítá.
>
> Tohle je ta pojistka. Bez ní je „zapomenutá sezóna" tichá chyba, která
> změní práh λ a tím i to, na co se sází.


### `scripts/pipeline/settlement.py`

> Vyhodnocení doporučených sázek — doplní výsledek a zisk.
>
> Doporučené sázky zapisuje `l2_production.DayRun.to_db()` **bez výsledku**,
> protože ten v době rozhodování neexistuje. Tenhle modul je při některém
> z dalších běhů dopočítá: najde řádky bez `settled_at`, jejichž zápas už je
> v `l1.games_features`, a doplní počet gólů, výhru a zisk.
>
> 🔴 **Vyhodnocuje se v ZÁKLADNÍ HRACÍ DOBĚ.** Bere se `l1.games_features
> .total_goals`, což je 60minutový total (`bx.score_60min()` odečítá gól vítězi
> u `AET` i `AfP`). Je to táž hodnota, na které stojí backtest. Kdyby se sem
> dostal total včetně prodloužení, ROI spadne na zlomek — gól v prodloužení
> otočí výsledek sázky u nezanedbatelné části vybraných zápasů.
>
> ⚠️ **Sázka se bere z řádku, ne z `bt.STAKE_CZK`.** Kdyby se konstanta někdy
> změnila, staré řádky musí zůstat vyhodnocené původní částkou — jinak přestane
> sedět historické ROI a monitoring by měřil něco jiného než realitu.
>
> Spuštění
> --------
> ``python -m scripts.pipeline.settlement``            — vyhodnotí, co jde
> ``python -m scripts.pipeline.settlement --prehled``  — jen ukáže stav

**Konstanty**

| název | hodnota |
|---|---|
| `KLIC` | `['game_date', 'home_team', 'away_team', 'goal_line', 'bet_side', 'source']` |

#### `nevyhodnocene(engine = None) -> pd.DataFrame`

> Doporučené sázky, které ještě nemají výsledek.

#### `vysledky(engine, season: str | None = None) -> pd.DataFrame`

> Dohrané zápasy s 60minutovým totalem z `l1.games_features`.

#### `vyhodnot(engine = None, *, conn_string: str | None = None, quiet: bool = False) -> pd.DataFrame`

> Doplní výsledek a zisk ke všem sázkám, jejichž zápas je už v L1.
>
> :returns: řádky, které se právě vyhodnotily (prázdný rámec = nebylo co)

#### `prehled(engine = None) -> pd.DataFrame`

> Co je v evidenci — vyhodnocené i čekající.

#### `main(argv: list[str] | None = None) -> int`

> CLI — vyhodnotí, co jde, nebo jen ukáže stav evidence.
>
> :returns: 0 (vyhodnocení, které nemá co dělat, není chyba — zápas
>     prostě ještě není v L1)


### `scripts/pipeline/upcoming_odds.py`

> Kurzy na NADCHÁZEJÍCÍ zápasy — jediný zdroj ceny, za kterou se sází.
>
> Hlavní zdroj: OddsPortal. Záloha: BetExplorer, jen pro zápasy, ke kterým
> OddsPortal nic nestáhl.
>
> ===============  ==========================================================
> OddsPortal       ✅ **hlavní** (17. 9. 2026): kurzy na otevírací zápas
>                  sezóny vypsané **12 dní dopředu**, linie 3.5–8.5. Trh
>                  60 minut se ověřuje při každém stažení textem podzáložky
>                  (`op.ScopeError`). Zátěž ~114 dotazů na zápas, prohlížeč.
> BetExplorer      🟡 **záloha** (4. 11. 2026, po výpadku OddsPortalu 3. 11.):
>                  ``/match-odds-old/{id}/0/ou/`` — tentýž endpoint jako
>                  archiv kurzů pro backtest. Kurzy ~16 h před zápasem ano,
>                  ~40 h ještě ne. Trh 60 minut ověřen souběhem 4. 11.
>                  (72/72 kombinací i na sudých liniích), stránka ho ale
>                  nepojmenuje — při stažení ho hlídá jen `guard()`. Zátěž
>                  1 + N dotazů, bez prohlížeče.
> ===============  ==========================================================
>
> Závěr ze 17. 9. 2026 „BetExplorer pre-match kurzy nemá vůbec" byl omyl:
> měřil se přípravný zápas tři dny dopředu, kdy kurzy ještě nebyly vypsané.
>
> Zdroje se **nemíchají v rámci zápasu**: každý zápas má kurzy z jednoho zdroje
> (sloupec ``source``), takže `bt.best_odds()` nepočítá maximum přes dva weby.
>
> Proč se stahuje po sázkovkách
> -----------------------------
> 1. **Bez jména sázkovky se sázka nedá podat.** Sbalený řádek je maximum přes
>    sázkovky (ověřeno 4. 9. 2026, 66/66), ale neřekne, u koho to maximum je.
> 2. **Agregace patří do kódu.** Nejlepší kurz dopočítává `bt.best_odds()` —
>    táž funkce jako v backtestu, takže produkce a backtest měří totéž.
> 3. **Pojistky pak fungují i na produkci.** `bt.mixed_market_check()` a
>    `bt.bookmaker_line_bias()` potřebují kurzy po sázkovkách. Bez nich by se
>    případ „Betano kotuje jiný trh" na ostrých datech nedal poznat — a právě
>    ten kdysi vyrobil falešně splněné kritérium go/no-go.
>
> Cena je přijatelná: dominantní náklad je načtení stránky (~114 dotazů),
> klikání na jednotlivé linie běží nad **týmž** načtením. Rozbalení tedy stojí
> čas, ne dotazy navíc.
>
> ⚠️ Co se změřilo a je potřeba hlídat
> ------------------------------------
> * Kotují jen **tři** sázkovky (Betano.cz, Chance.cz, Tipsport.cz);
>   iFortuna.cz, která je v historii čtvrtá, zatím chybí. Maximum ze tří je
>   systematicky horší cena než maximum ze čtyř.
> * Na tenkém předsezónním trhu vyšel na linii 5.5 overround nejlepšího kurzu
>   **0,9929**, tedy pod jedničkou. Není to smíchaný trh — ověřeno srovnáním
>   obou scope: všechny tři sázkovky se mezi ``;2`` a ``;1`` mění na sudých
>   liniích a na liché 5.5 jsou shodné, což je přesně chování, které doména
>   vyžaduje. Je to skutečná neshoda dvou sázkovek v tenkém trhu, ne jiný trh.
>   **Poplach `mixed_market_check()` proto na začátku sezóny nemusí znamenat
>   chybu** — musí se rozhodnout pohledem, ne automaticky.

**Konstanty**

| název | hodnota |
|---|---|
| `TABLE` | `'odds_upcoming'` |
| `SCHEMA` | `'l0'` |
| `SNIMEK_PATH` | `PROJECT_ROOT / 'data' / 'odds_upcoming_snimek.json'` |
| `GAME_KEY` | `['home_team', 'away_team']` |
| `_BEST_COLUMNS` | `GAME_KEY + ['goal_line', 'over', 'under', 'over_book', 'under_book', 'n_books']` |
| `_EMPTY` | `['event_id', 'nhl_game_id', 'goal_line', 'bookmaker', 'over', 'under', *GAME_KEY, 'game_date', 'source']` |
| `SOURCE_OP` | `'oddsportal'` |
| `SOURCE_BX` | `'betexplorer'` |

#### `_say(msg: str, quiet: bool = False) -> None` *(soukromá)*

> Výpis průběhu, umlčitelný přes ``quiet``.
>
> Notebook si mezivýsledky zobrazuje sám (vrácený DataFrame), takže by
> dvojí výpis jen překážel; `main.py` naopak chce vidět, co se děje.

#### `schedule(game_day, davka: str | None = None) -> pd.DataFrame`

> Zápasy hracího dne podle NHL API — **autorita na to, co do dne patří**.
>
> 🔴 Datum z OddsPortalu se k tomu použít NESMÍ. Časy jsou v zóně
> prohlížeče, takže jeden hrací den NHL se tam rozpadne na dva: 29. 9. 2026
> má podle NHL API **pět** zápasů, ale OddsPortal z nich ukazuje jeden na
> 29. 9. a čtyři na 30. 9. (01:00–04:30 SEČ). `op.next_game_day()` by tedy
> na zahajovací večer nabídl **jediný zápas z pěti** a zbylé čtyři by přiřadil
> dalšímu dni — tiše, bez jediného varování.
>
> ``davka`` (``casne`` | ``nocni``) nechá jen zápasy jedné dávky, týmž
> `game_input.filtr_davky` jako vstup; ``None`` = celý den.

#### `next_game_day(*, today: date | None = None, horizon: int = 10) -> date | None`

> Nejbližší den se zápasem základní části, podle NHL API.

#### `scrape(*, game_day, goal_lines = None, davka: str | None = None, quiet: bool = False) -> pd.DataFrame`

> Stáhne kurzy po sázkovkách pro jeden hrací den, případně jednu dávku.
>
> Postup je záměrně „NHL API první": seznam zápasů dne dodá NHL API,
> OddsPortal se na něj **napáruje** přes `op.pair_with_nhl_schedule()`
> (dvojice týmů, posun data 0 nebo +1). Tím se obejde rozpad hracího dne
> přes půlnoc a zároveň se ví, na které zápasy dne kurzy chybí.
>
> Zápasy, ke kterým OddsPortal nic nestáhl — i když spadl celý —, dohledá
> **záloha z BetExploreru** (:func:`zapasy_pro_zalohu`, :func:`scrape_betexplorer`;
> vypínač ``oddsportal.zaloha_betexplorer``). Pád OddsPortalu se proto
> nešíří dál, ale vypíše se i s typem chyby: kurzy z OddsPortalu z toho
> běhu se nepoužijí žádné, takže ani `op.ScopeError` nevede k sázce za
> neověřený trh.
>
> :returns: dlouhý tvar — řádek na (zápas, linii, sázkovku) se sloupcem
>     ``source``. Prázdný rámec je **platná odpověď** (kurzy ještě nejsou
>     vypsané), ne chyba.

#### `zapasy_pro_zalohu(sched: pd.DataFrame, books: pd.DataFrame, *, now = None, quiet: bool = True) -> pd.DataFrame`

> Zápasy rozpisu, které nemají ani jeden kurz a ještě nezačaly.
>
> Rozehraný zápas se nedohledává: OddsPortal ho nevypisuje schválně a sázka
> na něj se podat nedá (31. 10. 2026 tak zůstaly bez kurzů časné zápasy,
> které začaly před během). Chybí-li ``start_utc``, zápas se bere jako
> nezačatý — radši dotaz navíc než tiše chybějící kurz.

#### `scrape_betexplorer(games: pd.DataFrame, *, game_day, goal_lines, quiet: bool = False) -> pd.DataFrame`

> Záloha: kurzy zadaných zápasů rozpisu z BetExploreru, tvar :func:`scrape`.
>
> Výpis ligy (1 dotaz) → párování na rozpis týmž pravidlem jako OddsPortal
> (dvojice týmů, posun data 0 / +1 v zóně stránky) → zápasy, které výpis
> nemá (poslední den v měsíci), ze stránek domácích týmů → kurzy 1 dotaz na
> zápas s pauzou ``scrape.delay_s``. Všechno čisté cesty (viz `bx`).

#### `scrape_oddsportal(sched: pd.DataFrame, *, game_day, goal_lines, v_davce: str = '', quiet: bool = False) -> pd.DataFrame`

> Hlavní zdroj: kurzy zápasů rozpisu z OddsPortalu, tvar :func:`scrape`.

#### `guard(books: pd.DataFrame, *, quiet: bool = False) -> pd.DataFrame`

> Pojistka proti smíchaným trhům, spuštěná hned po stažení.
>
> **Jen varuje, nic nezahazuje** — co se s nálezem udělá, je rozhodnutí,
> ne něco, co si smí kód rozhodnout sám. Tady je to navíc dvojnásob na
> místě: na tenkém předsezónním trhu overround pod 1 vzniká i z poctivé
> neshody sázkovek (změřeno 17. 9. 2026).

#### `to_best(books: pd.DataFrame) -> pd.DataFrame`

> Z kurzů po sázkovkách jeden nejlepší kurz na (zápas, linii).
>
> Maximum se bere **na každé straně zvlášť** — sází se vždy jen jedna
> strana a za ni nejlepší cena. `bt.best_odds()` je táž funkce, kterou
> používá backtest nad historií.

#### `latest_snapshot(event_ids, *, engine = None) -> pd.DataFrame`

> Poslední uložený kurz pro každou trojici (zápas, linie, sázkovka).
>
> ``DISTINCT ON`` je tu podstatné: tabulka je append-only, takže na tutéž
> trojici je řádků víc a „ten aktuální" se musí **vybrat**, ne předpokládat.

#### `store(books: pd.DataFrame, *, captured = None, conn_string: str | None = None, engine = None, quiet: bool = False) -> int`

> Uloží kurzy do `l0.odds_upcoming` — **jen to, co se změnilo**.
>
> Tabulka je append-only: nic se nepřepisuje, takže je vidět, jak se kurz
> mezi vypsáním a zápasem hýbal. Bez změnové detekce by ale každé stažení
> přidalo celou dávku znovu, i když se nic nezměnilo — proto se každý řádek
> porovná s posledním uloženým snímkem a shodné se přeskočí.
>
> ⚠️ ``captured_at`` se posílá jako **text**. `upsert_dataframe_to_postgres()`
> převádí datetime sloupce na ``date``, takže timestamp by se usekl na datum
> a všechna stažení téhož dne by zase spadla na týž klíč. Postgres si text
> na timestamp přetypuje sám.
>
> :returns: kolik řádků se skutečně zapsalo

#### `load(game_day, *, before = None, engine = None) -> pd.DataFrame`

> Nejnovější uložené kurzy pro hrací den — místo nového scrapu.
>
> K čemu to je: opakovaný běh téhož dne nemusí znovu zatěžovat cizí server,
> a zpětná kontrola („za jakou cenu jsme se rozhodovali?") se bez toho
> udělat nedá.
>
> 🔴 Vybírá se **nejnovější snímek na trojici (zápas, linie, sázkovka)**,
> protože tabulka je append-only. ``before`` ten výběr omezí na okamžik
> v minulosti — tím se dá zrekonstruovat, co bylo vidět v době rozhodování.

#### `jeden_zdroj_na_zapas(df: pd.DataFrame) -> pd.DataFrame`

> Nechá u každého zápasu jen kurzy zdroje, který ho stáhl naposledy.
>
> Kurzy jednoho zápasu ze dvou zdrojů (OddsPortal v jednom běhu, záloha
> v jiném) mají různé ``event_id``, takže je ``DISTINCT ON`` v :func:`load`
> nesloučí — a `bt.best_odds()` by pak bral maximum přes dva weby, tedy
> i přes dva různé okamžiky. Bere se zdroj s nejnovějším ``captured_at``.

#### `uloz_snimek(books: pd.DataFrame, *, game_day, davka: str | None = None, stazeno = None, path: Path | None = None) -> None`

> Uloží přesnou kopii právě stažených kurzů, aby je `sazky` nestahoval znovu.
>
> Proč soubor, a ne `l0.odds_upcoming`: tabulka zapisuje jen změnu, takže
> z ní nejde poznat, kdy byl kurz naposledy **ověřený** (kurz, který se
> nepohnul, nese čas svého prvního zápisu), a kurz, který ze stránky
> zmizel, v ní zůstává jako poslední známý. Snímek je přesně to, co viselo
> na stránce v okamžiku stažení. Databáze zůstává záznamem, snímek je jen
> krátkodobá mezipaměť — a ukládá se jen spolu se zápisem do databáze.
>
> Zápis jde přes dočasný soubor a přejmenování, aby přerušený běh nenechal
> poloviční JSON.

#### `cerstvy_snimek(game_day, nhl_game_ids, *, max_min: float | None = None, now = None, path: Path | None = None, quiet: bool = False) -> pd.DataFrame | None`

> Kurzy z posledního stažení, jsou-li ještě použitelné; jinak ``None``.
>
> Použitelné znamená: týž hrací den, **všechny** požadované zápasy a stáří
> nejvýš ``oddsportal.snimek_platnost_min`` minut. Cokoli jiného vrátí
> ``None`` a volající stahuje znovu — tedy totéž chování jako do
> 10. 10. 2026. Vypíše se vždy, odkud kurzy jsou, aby se dalo dohledat,
> za jakou cenu se rozhodovalo.
>
> :param nhl_game_ids: zápasy, na které se kurzy potřebují (zápasy vstupu)
> :returns: kurzy po sázkovkách ve tvaru :func:`scrape`

#### `fetch(*, game_day, goal_lines = None, davka: str | None = None, use_db: bool = False, store_db: bool = True, snimek_pro = None, quiet: bool = False) -> pd.DataFrame`

> Kurzy pro denní běh: stáhnout (nebo načíst), zkontrolovat, agregovat.
>
> Tohle volá `l2_production.DayRun.odds()`. Vrací **nejlepší kurz** na
> (zápas, linii) i se jménem sázkovky, tedy tvar, ve kterém se dá sázet.
> ``davka`` omezí stahování na zápasy jedné dávky; z databáze se čte celý
> den a na dávku ho zúží až spojení se vstupem v `DayRun.evaluate`.
>
> ``snimek_pro`` (NHL ID zápasů) dovolí místo stažení vzít snímek
> posledního stažení (:func:`cerstvy_snimek`), pokud ty zápasy pokrývá
> a není starší než limit z configu. Každé stažení uložené do databáze
> snímek přepíše (:func:`uloz_snimek`).


---

## Sdílené utility (`scripts/utils/`)

### `scripts/utils/betexplorer.py`

> BetExplorer — identifikátory zápasů, parsování výsledků a 60minutové skóre.
>
> Proč tenhle modul vznikl
> ------------------------
> BetExplorer je jediný ze čtyř zdrojů projektu, který nepoužívá oficiální NHL ID.
> Do 21. 8. 2026 si skládal vlastní klíč ve tvaru ``{sezóna}_{pořadí}_{datum}``,
> kde ``pořadí`` bylo *pořadí v rámci stažené dávky* — ne vlastnost zápasu. Tentýž
> zápas tak dostal při plném scrapu číslo 1178 a při dubnovém číslo 1, každý
> částečný scrape vyrobil nové duplicity (66 jich bylo v ``l0.game_list``).
>
> Náhradou je **osmiznakový kód z URL zápasu**, který je na BetExploreru trvalý::
>
>     /hockey/usa/nhl-2025-2026/pittsburgh-penguins-florida-panthers/YumNlaCt/
>                                                                   ^^^^^^^^
>
> Na oficiální NHL ID se BetExplorer páruje až v L1, funkcí `expected_moneypuck_score()`
> — viz její dokumentace.
>
> Časová zóna
> -----------
> BetExplorer renderuje datum v zóně prohlížeče, takže Selenium v SEČ vracelo
> u 122 zápasů z 6 560 datum o den později než zdrojová stránka. **Datum se proto
> nikdy nesmí použít jako součást klíče ani jako spojovací sloupec** — od toho je
> `betexplorer_match_id`.

**Konstanty**

| název | hodnota |
|---|---|
| `BASE_URL` | `'https://www.betexplorer.com'` |
| `USER_AGENT` | `'Mozilla/5.0'` |
| `_MATCH_ID_RE` | `re.compile('/([A-Za-z0-9]{8})/?$')` |
| `_STAGE_RE` | `re.compile('href="([^"]*\\?stage=([A-Za-z0-9]{8})[^"]*)"[^>]*>([^<]*)<')` |
| `_SCORE_RE` | `re.compile('(\\d+):(\\d+)')` |
| `OVERTIME_MARKERS` | `('AET', 'AfP')` |
| `_RESULT_COLUMNS` | `['betexplorer_match_id', 'teams', 'home_team', 'away_team', 'score', 'date_raw', 'season', 'url']` |
| `_TEAM_RESULT_COLUMNS` | `['betexplorer_match_id', 'teams', 'home_team', 'away_team', 'score', 'date_raw', 'stage', 'competition', 'u…` |
| `_TEAM_RESULTS_URL` | `BASE_URL + '/hockey/team/{slug}/{team_id}/results/'` |
| `_TEAM_MATCH_RE` | `re.compile('^/hockey/([a-z-]+/[a-z0-9-]+)/[a-z0-9-]+/([A-Za-z0-9]{8})/$')` |
| `_PERIODS_RE` | `re.compile('\\s*\\(.*\\)\\s*$')` |
| `_TEAM_SITEMAP` | `BASE_URL + '/sitemap/hockey/teams/results.xml'` |
| `_TEAM_PAGE_RE` | `re.compile('<loc>(?:https://www\\.betexplorer\\.com)?/hockey/team/([a-z0-9-]+)/([A-Za-z0-9]{8})/results/</l…` |
| `_DAY_SHIFTS` | `(0, 1)` |
| `_ODDS_URL` | `BASE_URL + '/match-odds-old/{match_id}/1/ou/1/en/'` |
| `_ODDS_URL_UPCOMING` | `BASE_URL + '/match-odds-old/{match_id}/0/ou/1/en/'` |
| `_FIXTURES_URL` | `BASE_URL + '/hockey/usa/nhl/fixtures/'` |
| `_TEAM_FIXTURES_URL` | `BASE_URL + '/hockey/team/{slug}/{team_id}/fixtures/'` |
| `PAGE_TZ` | `'Etc/GMT-1'` |
| `_FIXTURE_DT_RE` | `re.compile('^(?:(Today\|Tomorrow)\|(\\d{1,2})\\.(\\d{1,2})\\.(\\d{4})?)\\s*(\\d{1,2}:\\d{2})$')` |
| `FIXTURE_COLUMNS` | `['betexplorer_match_id', 'home_team', 'away_team', 'date_page', 'time_page']` |

#### `season_slug(season_start_year: int) -> str`

> ``2025`` → ``"nhl-2025-2026"``. Archivní sezóny žijí na tomhle tvaru URL.

#### `match_id_from_url(url: str) -> str | None`

> Vytáhne osmiznakové ID zápasu z URL. Vrací `None`, když tam není.

#### `_get(url: str, timeout: int = 30) -> str` *(soukromá)*

> GET s naším User-Agentem; nenulový HTTP status vyhodí výjimku.
>
> Jediné místo, kudy modul chodí na BetExplorer — aby se hlavička
> a chování při chybě nemohly lišit dotaz od dotazu.

#### `detect_stages(season_start_year: int) -> dict[str, str]`

> Načte z URL stránky sezóny mapu ``{popisek: stage_id}``.
>
> Stage ID je **vázané na sezónu** — ``Main`` je pro 2025/26 ``0jOuaH85``,
> pro 2024/25 ``EiRF9iJ9`` atd. Natvrdo zapsaná hodnota proto pro jinou sezónu
> neplatí a musí se detekovat. Bez parametru ``stage`` vrátí stránka jen
> část sezóny: v běžící sezóně aktuální kalendářní měsíc, po jejím konci
> zhruba posledních 82 zápasů.

#### `main_stage_id(season_start_year: int) -> str`

> Stage ID základní části. Projekt zpracovává **jen ji** — pre-season,
> playoff ani All Stars se nečerpají.

#### `parse_results(html: str, season_start_year: int) -> pd.DataFrame`

> Rozparsuje stránku s výsledky na DataFrame.
>
> Sloupce: ``betexplorer_match_id``, ``teams``, ``home_team``, ``away_team``,
> ``score``, ``date_raw`` (text ze stránky, **neparsovaný** — rok u běžícího
> kalendářního roku chybí), ``season``, ``url`` (odkaz na detail zápasu,
> odkud se berou kurzy).

#### `fetch_recent_results(season_start_year: int | None = None) -> pd.DataFrame`

> Poslední zápasy z **čisté cesty** ``/hockey/usa/nhl/results/`` — 1 dotaz.
>
> Tohle je náhrada `fetch_results()` pro pravidelný provoz. Cesta neobsahuje
> žádný query parametr, takže žádnému vzoru z ``robots.txt`` neodpovídá.
>
> Dvě vlastnosti, se kterými se musí počítat — obě naměřené, ne odhadnuté:
>
> 1. **V běžící sezóně vrací jen aktuální kalendářní měsíc** (v zóně
>    stránky). Údaj „posledních ~82 zápasů" se naměřil mimo sezónu a v ní
>    neplatí. Den po přelomu měsíce tedy na stránce chybí zápasy posledního
>    dne předchozího měsíce, které se dohrály až po denním běhu. Ty a delší
>    výpadky řeší `fetch_team_results()`.
> 2. **Míchá stage.** Na stránce jsou vedle základní části i pre-season
>    a playoff (kontrola 1. 9. 2026 vrátila 82 zápasů, všechny playoff).
>    Filtr na základní část proto **nesmí** stát na téhle stránce; dělá ho
>    NHL API přes ``gameType == 2`` (`nhl_api.finished_regular_season`).
>
> Na rozdíl od endpointu kurzů se tahle stránka vyřizuje ``x-cache: uncached``,
> tedy **dolehne na jejich aplikační server**. O důvod víc ptát se jednou denně.
>
> :param season_start_year: rok začátku sezóny kvůli dopočtu roku v datu
>     (na stránce chybí u běžícího kalendářního roku). ``None`` = aktuální
>     sezóna podle URL ``/hockey/usa/nhl/``.

#### `_current_season_start_year(today = None) -> int` *(soukromá)*

> Rok začátku sezóny, kterou právě ukazuje ``/hockey/usa/nhl/``.
>
> Stejné pravidlo jako `scripts.utils.dates` — měsíc ≥ 9 je už nová sezóna.

#### `normalize_score(text: str) -> str`

> Sjednotí zápis skóre na tvar, který drží ``l0.game_list``.
>
> Stránka týmu píše ``"4:3 AfP (0:1, 1:1, 2:1, 0:0, 2:0)"``, výpis sezóny
> ``"4:3AfP"``. Databáze je sjednocená na druhý tvar — na ten ze zdroje,
> který se používá pro pravidelný scrape — aby byl opakovaný běh no-op.
> Tatáž past už jednou sklapla: Selenium vracelo přes ``.text`` ``"3:2 AET"``
> s mezerou a rozcházelo se s `requests`.

#### `parse_team_results(html: str) -> pd.DataFrame`

> Rozparsuje stránku týmu ``/hockey/team/{slug}/{team_id}/results/``.
>
> Je bohatší než výpis sezóny a v několika ohledech spolehlivější:
>
> * **datum je plné, včetně roku** (``"16.04.2026"``) — žádné ``"Today"``
>   ani chybějící rok, takže nezávisí na tom, kdy se scrape pustil;
> * domácí a hostující tým jsou v samostatných buňkách, ne slepené;
> * stage je v hlavičce sekce (``"USA: NHL - Main"``), takže se dá filtrovat
>   základní část **i bez NHL API**;
> * skóre nese rozpis po třetinách, který se zahazuje (`normalize_score()`).
>
> Sloupce odpovídají `parse_results()`, aby se dal výstup poslat do téhož
> `pair_with_nhl_schedule()`.

#### `fetch_team_results(slug: str, team_id: str) -> pd.DataFrame`

> Posledních ~50 zápasů jednoho týmu z čisté cesty ``/hockey/team/…/``.
>
> Záchranná cesta pro případ, kdy denní běh vypadne na dýl, než pokryje
> `fetch_recent_results()`. 32 dotazů (jeden na tým) dosáhne zhruba 50 zápasů
> zpět na tým, tedy řádově tři měsíce programu — pořád bez jediného
> zakázaného parametru.

#### `_slugify(team_name: str) -> str` *(soukromá)*

> ``"St. Louis Blues"`` → ``"st-louis-blues"`` (tvar slugu na BetExploreru).

#### `nhl_team_pages(abbrs: Iterable[str] | None = None, verify_ambiguous: bool = True) -> pd.DataFrame`

> Dohledá v sitemapě stránky 32 NHL týmů: ``slug`` a ``team_id``.
>
> Slug ani ID týmu se nikam nezapisují natvrdo — kdyby se tým přejmenoval
> (a jeden se přejmenoval: Utah), natvrdo zapsaná hodnota by tiše přestala
> platit. Sitemapa je navíc uvedená přímo v ``robots.txt``, takže je to
> crawlování, které si provozovatel sám vyžádal.
>
> Slug sedí u 31 z 32 týmů jednoznačně. Toronto má v sitemapě dva záznamy
> (``ShE7Z8G3`` a ``G2lq64wF``); rozhodne se dotazem na obě stránky — ta
> pravá odkazuje na zápasy v ``/hockey/usa/nhl…``, ta druhá je prázdná.
>
> :param abbrs: zkratky týmů, které se mají dohledat. Bez nich se berou
>     **všechny** z `TEAM_MAP`, včetně historických — a to znamená jeden dotaz
>     navíc na Arizonu, která od 2024/25 neexistuje a jejíž stránka vrací
>     zápasy sezóny 2023/24. Pro konkrétní sezónu předej týmy z rozpisu.
> :param verify_ambiguous: ověřit dvojznačné týmy dotazem (1–2 dotazy navíc).
>     S ``False`` se u dvojznačnosti rovnou vyhodí chyba místo tiché volby.
> :raises RuntimeError: když se některý tým nepodaří jednoznačně určit

#### `fetch_all_team_results(pages: pd.DataFrame | None = None, abbrs: Iterable[str] | None = None, delay_s: float = 0.7) -> pd.DataFrame`

> ID zápasů ze stránek všech 32 NHL týmů — **32 dotazů**.
>
> Záchranná cesta, ne provozní. Každý tým vydá posledních ~50 zápasů, takže
> dohromady to dosáhne řádově tři měsíce zpět — na rozdíl od ~10 dnů, které
> pokryje `fetch_recent_results()`. Zápas přijde dvakrát (od obou týmů),
> duplicity se zahazují.
>
> **Se všemi týmy nepouštět z cronu.** To je pro případ, kdy denní běh
> delší dobu nevycházel a v ``l0.game_list`` je díra. Denní běh ji volá jen
> s ``abbrs`` týmů, jejichž zápas na výsledkové stránce chybí — typicky po
> přelomu měsíce, sitemapa a jedna až tři stránky.

#### `parse_score(score: str) -> tuple[int, int] | None`

> ``"3:2AET"`` → ``(3, 2)``. Surové skóre včetně gólu mimo základní dobu.

#### `score_60min(score: str) -> str | None`

> Skóre po základní hrací době jako text ``"h:a"``.
>
> U značek ``AET`` a ``AfP`` odečte gól vítězi — po 60 minutách byl zápas
> nerozhodný. **Celý model, jeho cílová proměnná i backtest stojí na téhle
> hodnotě**; záměna za skóre včetně prodloužení edge prakticky zlikviduje.
>
> Vrací `None`, když se skóre nepovede rozpoznat.

#### `expected_moneypuck_score(score: str) -> tuple[int, int] | None`

> Skóre, které pro tentýž zápas musí hlásit MoneyPuck.
>
> Slouží jako **validace párování** BetExplorer → NHL ID. Ověřeno na všech
> 6 560 zápasech sezón 2021/22–2025/26, nula výjimek:
>
> ===========  ==============================  =========
> značka       MoneyPuck se rovná              shoda
> ===========  ==============================  =========
> bez značky   surovému skóre                  5 099/5 099
> ``AET``      **surovému** skóre              984/984
> ``AfP``      **60minutovému** skóre          475/475
> ===========  ==============================  =========
>
> Tedy: MoneyPuck gól z prodloužení počítá, rozhodující nájezd nepočítá.
>
> Pozor, tohle pravidlo je **přesná rovnost**, ne tolerance. Dřívější volnější
> formulace („rozdíl 0 nebo 1 gól") propouštěla špatné páry: Ottawa–Detroit
> 27. a 28. 2. 2023 se liší jen o jeden gól (6:2 vs. 6:1) a volným pravidlem
> by prošly obě varianty.

#### `map_to_nhl_ids(be: pd.DataFrame, moneypuck: pd.DataFrame, date_column: str = 'date', *, allow_unmatched: bool = False) -> pd.DataFrame`

> Spáruje zápasy BetExploreru s oficiálním NHL ID z MoneyPucku.
>
> Párování stojí na *domácím týmu, hostujícím týmu, skóre* a datu s posunem
> podle `_DAY_SHIFTS`. **Nepoužívá pořadí zápasů** — to je přesně ta
> konstrukce, která u dvojzápasu téže dvojice ve dvou dnech po sobě
> prokazatelně selhala (Pittsburgh–Florida 4. a 5. 4. 2026 měl prohozené
> skóre).
>
> :param be: výstup `parse_results()`, navíc se sloupcem `date_column`
>     (`datetime.date`) — datum ze stránky
> :param moneypuck: ``l0.game_advanced_stats`` se sloupci ``game_id``, ``date``,
>     ``home_team``, ``away_team``, ``home_goals``, ``away_goals``
> :param allow_unmatched: zápas BetExploreru bez protějšku v MoneyPucku
>     nevadí — vrátí se jen spárované. Pro živou sezónu, kde MoneyPuck
>     vydává se zpožděním (`history.merge_sources`). Nejednoznačnost
>     (víc protějšků, NHL ID dvakrát) je chyba i tak.
> :returns: DataFrame ``betexplorer_match_id`` → ``nhl_game_id`` plus sloupce
>     ``date_et`` (datum z MoneyPucku) a ``day_shift``
> :raises RuntimeError: když párování není bijekce — tedy když nějaký zápas
>     zůstane bez protějšku (jen bez ``allow_unmatched``), dostane víc
>     protějšků, nebo si dva zápasy sáhnou na totéž NHL ID. Radši spadnout
>     než tiše přilepit špatné skóre.

#### `pair_with_nhl_schedule(be: pd.DataFrame, api: pd.DataFrame, date_column: str = 'date') -> pd.DataFrame`

> Spáruje výpis z BetExploreru s rozpisem z NHL API.
>
> Sesterská funkce `map_to_nhl_ids()`, ale proti jinému zdroji, takže i jiné
> pravidlo na skóre. MoneyPuck gól z prodloužení počítá a rozhodující nájezd
> ne (odtud `expected_moneypuck_score()`); NHL API naopak hlásí **totéž syrové
> skóre včetně značky**, kterou drží BetExplorer. Porovnává se proto přímo
> řetězec ``score`` — ověřeno přes všech pět sezón: **6 558 / 6 558 přesná
> shoda**, nula výjimek.
>
> Klíč je *domácí tým, hostující tým, datum s posunem 0 nebo +1 den, skóre*.
> Bez skóre by párování nebylo jednoznačné: dvojzápas téže dvojice ve dvou
> dnech po sobě dá na týmy+datum dva kandidáty a rozhodne až skóre. Naměřeno
> na 6 560 zápasech: **2 takové případy** (Pittsburgh–Florida 4./5. 4. 2026,
> Ottawa–Detroit 27./28. 2. 2023) a skóre je rozliší oba.
>
> Posun jen 0 nebo +1 den (`_DAY_SHIFTS`), protože SEČ je před východním časem
> a opačný posun nemůže nastat. Kdyby se povolil i −1, párování by přestalo
> být jednoznačné.
>
> :param be: výstup `parse_results()` se sloupcem `date_column`
>     (`datetime.date`) — datum ze stránky
> :param api: výstup `nhl_api.finished_regular_season()` — sloupce
>     ``nhl_game_id``, ``date_et``, ``home_team``, ``away_team``, ``score``
> :returns: řádky BetExploreru, které mají v NHL API protějšek v základní
>     části, obohacené o ``nhl_game_id``, ``date_et`` a ``day_shift``.
>     Řádky bez protějšku se **zahazují** — je to pre-season, playoff nebo
>     zápas mimo stažené okno, ne chyba.
> :raises RuntimeError: když si na tentýž zápas sáhnou dva protějšky

#### `nhl_id_mapping(engine, season: str | None = None, *, allow_unmatched: bool = False) -> pd.DataFrame`

> Načte z databáze mapování ``betexplorer_match_id`` → ``nhl_game_id``.
>
> Vrstva L0 je záměrně věrným zrcadlem svých zdrojů, takže NHL ID v tabulkách
> z BetExploreru uložené není — dopočítává se tady, z `l0.game_list`
> a `l0.game_advanced_stats`, pravidlem `expected_moneypuck_score()`.
>
> :param season: omezí na jednu sezónu (``"2025/2026"``); bez ní vrátí vše
> :param allow_unmatched: viz `map_to_nhl_ids()`. Bez něj v běžící sezóně
>     spadne, kdykoli MoneyPuck ještě nevydal zápas, který BetExplorer má.

#### `fetch_bookmaker_odds(match_id: str, tries: int | None = None, goal_lines: Iterable[float] | None = None, *, upcoming: bool = False) -> list[dict] | None`

> Kurzy O/U jednoho zápasu, řádek na (linii, sázkovku).
>
> Vrací ``None``, když se ani po ``tries`` pokusech nepodařilo stáhnout —
> záměrně jinak než prázdný seznam, který znamená „staženo, ale kurzy nejsou“.
> Ten rozdíl je podstatný: prázdný výsledek je platná odpověď (zápas kurzy
> nemá), zatímco ``None`` je selhání, které se má vypsat a znovu zkusit.
>
> ``goal_lines`` omezí, které linie se vrátí. **Nešetří to zdroj** — endpoint
> posílá všechny linie od 1.5 do 12.5 jedním dotazem a filtr se uplatní až
> tady; šetří to místo v databázi. Výchozí je ``scrape.goal_lines``
> z `config.yaml`. Explicitně předané prázdno znamená „ber všechny linie“.
>
> ``upcoming=True`` čte kurzy **nadcházejícího** zápasu (záloha OddsPortalu,
> `scripts.pipeline.upcoming_odds`). Tabulka má tentýž tvar jako archiv.
> Trh 60 minut ověřen 4. 11. 2026 souběhem s OddsPortalem (scope Full Time)
> na 4 zápasech: Betano, Chance a Tipsport 72/72 kombinací (zápas × linie
> × sázkovka) na setinu stejně, **i na sudých liniích (4.5, 8.5 …)**, kde se
> trh včetně prodloužení liší o desetiny až celé jednotky kurzu; iFortuna
> 14/24 s rozdíly ±0,01–0,2 na lichých i sudých = pohyb kurzu za 13 minut
> mezi staženími. Stránka trh nepojmenuje, takže se to ověřit při každém
> stažení nedá — hlídá jen `bt.mixed_market_check()`.

#### `scrape_bookmaker_odds(match_ids: Iterable[str], *, delay_s: float | None = None, goal_lines: Iterable[float] | None = None, progress_every: int = 100) -> tuple[pd.DataFrame, list[str]]`

> Stáhne kurzy pro zadané zápasy. Vrací ``(DataFrame, seznam nestažených)``.
>
> Nestažené zápasy se **vrací, ne zamlčují** — volající se má rozhodnout,
> jestli je zkusí znovu, ne zjistit až z chybějících řádků v databázi.

#### `page_today() -> date`

> Dnešní datum v zóně stránky (`PAGE_TZ`).

#### `fixture_datetime(text: str, today: date) -> tuple[date, str] | None`

> Datum a čas zápasu z výpisu → ``(datum, "HH:MM")``; nečitelné → ``None``.
>
> Datum bez roku (``"02.01. 01:00"``) dostane rok, se kterým leží nejblíž
> ``today`` — jinak by na Silvestra vyšlo o rok zpátky (stejné pravidlo
> jako `oddsportal._date_header`). ``today`` je den v zóně stránky.

#### `parse_fixtures(html: str, today: date | None = None) -> pd.DataFrame`

> Výpis ``/hockey/usa/nhl/fixtures/`` (HTML) → nadcházející zápasy. Bez sítě.
>
> Čas stojí jen v prvním řádku skupiny zápasů se stejným začátkem, další
> řádky ho dědí. Nečitelný čas se **nedědí**: zápasy pod ním dostanou
> ``date_page`` = ``None`` a viditelně se nespárují, místo aby tiše převzaly
> datum předchozí skupiny.

#### `fetch_fixtures() -> pd.DataFrame`

> Nadcházející zápasy ligy z čisté cesty ``/hockey/usa/nhl/fixtures/`` — 1 dotaz.

#### `parse_team_fixtures(html: str, today: date | None = None) -> pd.DataFrame`

> Stránka ``/hockey/team/{slug}/{team_id}/fixtures/`` (HTML) → zápasy. Bez sítě.
>
> Datum je plné, s rokem (``"01.12.2026 01:00"``), a výpis sahá přes přelom
> měsíce. Pořadí buněk je domácí, hosté (tým sám je v ``<strong>``, soupeř
> v odkazu). Odkaz na zápas se hledá podle tvaru URL, ne podle pořadí —
> prvním odkazem v řádku bývá soupeř.

#### `fetch_team_fixtures(teams: Iterable[str], delay_s: float = 0.7) -> pd.DataFrame`

> Nadcházející zápasy vyjmenovaných týmů (plné názvy) ze stránek týmů.
>
> Záchrana pro zápasy, které výpis ligy nemá — **poslední den v měsíci**
> v něm chybí noční zápasy, protože v zóně stránky už patří do dalšího
> měsíce (30. 11. 2026: 1 zápas ze 6). Dotazy: sitemapa + jeden na tým
> (+ 1–2, kdyby šlo o dvojznačné Toronto, viz `nhl_team_pages`).

#### `matches_to_scrape(engine, season: str, *, days_back: int | None = None, today = None) -> pd.DataFrame`

> Které zápasy sezóny je potřeba stáhnout — místo celé sezóny pokaždé.
>
> Vrací sloupce ``betexplorer_match_id``, ``date`` a ``reason``.
>
> Vybírají se zápasy, které:
>
> * v ``l0.bet_course_bookmaker`` **ještě nemají** ani jeden řádek, nebo
> * se odehrály během posledních ``days_back`` dnů.
>
> Ten druhý důvod existuje proto, že sázkovky dokotovávají kurzy ještě chvíli
> kolem zápasu. **Starší odehraný zápas se úmyslně nikdy neptá znovu** — jeho
> kurzy jsou navždy hotové, takže opakovaný dotaz je čistá zátěž pro zdroj
> i pro nás. Denní běh se tím z 1 312 dotazů smrskne na jednotky až desítky.
>
> Pozn.: ``l0.game_list`` obsahuje jen **odehrané** zápasy. Kurzy na
> nadcházející zápasy jsou jiná úloha (produkce) a berou se ze stránky
> fixtures, ne odsud.

#### `_table_exists(engine, qualified_name: str) -> bool` *(soukromá)*

> Existuje tabulka? (``to_regclass``, funguje i pro `schema.tabulka`)

#### `_assert_bijection(cand: pd.DataFrame, expected_rows: int, *, allow_unmatched: bool = False) -> None` *(soukromá)*

> Spadne, pokud párování BetExplorer ↔ NHL ID není vzájemně jednoznačné.
>
> 🔴 **Radši chyba než tiše prohozený zápas.** Pittsburgh–Florida hráli
> 4. a 5. 4. 2026 a párování podle pořadí je prohodilo: L1 přilepila skóre
> 5:2 zápasu, který skončil 9:4. Nic to tehdy neohlásilo.
>
> :param expected_rows: kolik zápasů BetExploreru se mělo spárovat
> :param allow_unmatched: zápas bez protějšku chybou není (vypisuje ho
>     volající). Nejednoznačnost chybou zůstává vždy — ta znamená
>     prohozené skóre, ne zpoždění zdroje.
> :raises RuntimeError: se soupisem všech nalezených nejednoznačností


### `scripts/utils/betting.py`

> Fair odds, de-vigging, edge a výběrová pravidla value bets.
>
> Tenhle výpočet býval zkopírovaný v tréninkovém i produkčním notebooku.
> Trénink i produkce ho musí počítat identicky — jinak backtest měří jiné
> sázky, než produkce doporučuje — a přitom nic neupozorní, když se rozejdou.
> Proto žije na jednom místě a obojí ho volá odsud.
>
> **Trh je 60 minut.** Všechno tady se týká základní hrací doby bez prodloužení
> a nájezdů — viz `docs/ARCHITECTURE.md`, invariant č. 1. Vypořádání včetně
> prodloužení edge prakticky zlikviduje, a neohlásí to nic.

**Konstanty**

| název | hodnota |
|---|---|
| `GOAL_LINES` | `(3.5, 4.5, 5.5, 6.5, 7.5, 8.5)` |
| `BOOKMAKERS` | `('Betano.cz', 'Chance.cz', 'iFortuna.cz', 'Tipsport.cz')` |
| `LAMBDA_QUANTILE` | `_strategy('pravidlo.lambda_quantile')` |
| `LAMBDA_MIN_HISTORY` | `_strategy('pravidlo.lambda_min_history')` |
| `VARIANT_A_LINE` | `_strategy('pravidlo.line')` |
| `VARIANT_A_SIDE` | `_strategy('pravidlo.side')` |
| `MIN_EDGE` | `_strategy('pravidlo.min_edge')` |
| `SELECTED_LINES` | `_tuple(_strategy('stare_pravidlo.selected_lines'))` |
| `UNDER_MODEL_VS_LINE` | `_tuple(_strategy('stare_pravidlo.under_model_vs_line'))` |
| `OVER_MODEL_VS_LINE` | `_tuple(_strategy('stare_pravidlo.over_model_vs_line'))` |
| `STAKE_CZK` | `_strategy('staking.stake_czk')` |
| `BANKROLL_CZK` | `_strategy('staking.bankroll_czk')` |
| `MIXED_MARKET_ALARM` | `0.05` |

#### `_strategy(path: str, default = None)` *(soukromá)*

> Hodnota ze `strategy.yaml`, nebo `default`, když privátní vrstva chybí.
>
> Import modulu nesmí na chybějícím pravidle spadnout — proto se tu chyba
> polyká a ohlásí se až při volání funkce, která pravidlo potřebuje
> (viz `_require()`).

#### `_require(value, co: str)` *(soukromá)*

> Vrátí hodnotu, nebo vysvětlí, že chybí privátní vrstva s pravidlem.

#### `_tuple(value)` *(soukromá)*

> YAML seznam na tuple (nebo None) — ať se konstanty nedají omylem měnit.

#### `_lambda_quantile(history, q: float, min_history: int) -> float` *(soukromá)*

> Práh z historie λ, nebo NaN, když je historie krátká.
>
> Jediné místo, kde se práh doopravdy počítá — volá ho backtest
> (`lambda_day_threshold`) i produkce (`lambda_threshold_at`). Kdyby to
> každý počítal po svém, rozešly by se přesně jako useknuté `poisson.pmf`.

#### `lambda_day_threshold(games: pd.DataFrame, *, q: float = LAMBDA_QUANTILE, min_history: int = LAMBDA_MIN_HISTORY, lam: str = 'lambda_total', day: str = 'date_et') -> pd.Series`

> Práh λ pro každý řádek — **jeden práh na herní den**, leak-free.
>
> Vstup je řádek na **zápas** jedné sezóny se sloupci `lam` a `day`; rolling
> okna se přes hranici sezóny nepřenášejí, takže se volá po sezónách.
> Vrací `Series` zarovnanou na index vstupu.
>
> Historie se uzavírá **předchozím dnem**: zápas nevstupuje do svého vlastního
> prahu ani do prahu svých souputníků z téhož večera.
>
> ⚠️ **Proč po dnech a ne po zápasech** (rozhodnuto 15. 9. 2026): expandující
> okno posouvané zápas po zápase dává zápasům téhož večera **různý práh**, a to
> podle pořadí `game_id`, které je artefakt. „Pozdější" zápas dokonce dostal
> práh, do kterého vstoupilo λ zápasu, jenž v době výpočtu ještě neproběhl.
> Hlavní důvod je ale produkce: ta počítá jeden práh denně a po zápasech by ho
> replikovat nedokázala. Cena opravy byla v šumu.

#### `lambda_threshold_at(played: pd.DataFrame, as_of, *, q: float = LAMBDA_QUANTILE, min_history: int = LAMBDA_MIN_HISTORY, lam: str = 'lambda_total', day: str = 'date_et') -> float`

> Práh pro **jeden herní den** — tvar, který potřebuje produkce.
>
> `played` je řádek na odehraný zápas běžící sezóny s λ z **téhož modelu**,
> jakým se počítá λ nadcházejícího zápasu. Bere se historie striktně před
> `as_of`, takže výsledek je totožný s tím, co pro ten den dá
> `lambda_day_threshold()` v backtestu — obojí jde přes `_lambda_quantile()`.
>
> Vrací NaN, dokud není odehráno `min_history` zápasů. **NaN znamená
> „dnes se nesází", ne „práh je nula".**
>
> 🔴 **Zkratku „vzít práh z minulé sezóny" NEPOUŽÍVAT.** Je lákavá (byl by
> známý dopředu a λ odehraných zápasů by nebylo potřeba) a je změřeně špatná:
> podíl propuštěných zápasů se mezi sezónami rozjede řádově, protože λ se
> posouvá s tím, na čem je model trénovaný.

#### `select_variant_a(df: pd.DataFrame, *, game_key: list[str], line: float = VARIANT_A_LINE, side: str = VARIANT_A_SIDE, min_edge: float = MIN_EDGE, lam_thr: str = 'lam_thr') -> pd.DataFrame`

> Zafixované pravidlo: jedna strana jedné linie, pod prahem λ, nad edge.
>
> Očekává sloupce `goal_line`, `best_edge`, `bet_side`, `lambda_total`
> a `lam_thr` (z `lambda_day_threshold()` nebo `lambda_threshold_at()`).
> `game_key` je identifikátor zápasu: v tréninku ``["game_id"]``, v produkci
> ``["home_team", "away_team"]`` (zápas se ještě neodehrál, NHL ID neexistuje).
>
> ⚠️ **Žádné okno `model_vs_line`.** Dolní mez toho okna ve starém pravidle
> držela venku právě tu ziskovou oblast — propuštěná a vyloučená množina byly
> disjunktní a vydělávala ta vyloučená. Podmínka patří na **zápas** (λ), ne na
> dvojici zápas–linie.
>
> Řádek s `lam_thr` = NaN neprojde — porovnání s NaN je False. To je záměr:
> na začátku sezóny se nesází, dokud práh není spočítatelný.

#### `best_odds(df: pd.DataFrame, *, key: list[str] | None = None, bookmakers: tuple[str, ...] | None = BOOKMAKERS, min_books: int = 1) -> pd.DataFrame`

> Z kurzů po sázkovkách udělá jeden nejlepší kurz na (zápas, linii).
>
> Vstup je dlouhý tvar — řádek na (zápas, linie, sázkovka) se sloupci
> ``over`` a ``under``. Výstup má na (zápas, linii) jediný řádek s nejlepším
> dostupným kurzem, jménem sázkovky, která ho nabízí, a počtem sázkovek,
> ze kterých se vybíralo.
>
> **Maximum se bere na každé straně zvlášť**, protože se sází vždy jen jedna
> strana a bere se za ni nejlepší cenu — over u jedné sázkovky a under
> u druhé je zcela legitimní. Neplyne z toho arbitráž: `over_book` a
> `under_book` můžou být různé firmy.
>
> ``min_books`` vyhodí řádky, kde kotovalo míň sázkovek než zadaný počet.
> Maximum ze dvou sázkovek je systematicky horší cena než maximum ze čtyř,
> takže při volném prahu se do backtestu míchají dvě různě drahé populace.
> Výchozí 1 zachovává dosavadní chování `l0.bet_course`.
>
> Poznámka k historii: `l0.bet_course` tuhle agregaci držela zapečenou
> v datech, a nekonzistentně — 2024/25 jako průměr, 2025/26 jako maximum.
> Tady je pravidlo vidět a je pro obě sezóny stejné.

#### `overround(over: pd.Series, under: pd.Series) -> pd.Series`

> Součet implikovaných pravděpodobností. Pod 1 = arbitráž, tedy chyba.

#### `_ot_sensitive(line: pd.Series) -> pd.Series` *(soukromá)*

> Je linie citlivá na prodloužení? Ano právě tehdy, když je pod ní sudé číslo.

#### `mixed_market_check(df: pd.DataFrame, *, group: str = 'season', alarm: float = MIXED_MARKET_ALARM, **best_kwargs) -> pd.DataFrame`

> Kolik nejlepších kurzů má overround pod 1 — po skupinách (výchozí sezóna).
>
> Vstup je dlouhý tvar jako pro `best_odds()`. Vrací řádek na skupinu se
> sloupci ``n``, ``pod_1``, ``podil`` a ``poplach``.
>
> Vysoký podíl znamená, že se míchají dva různé trhy (nebo že je rozbité
> párování zápasů) — v obou případech je výsledný „nejlepší kurz" cena,
> kterou nikdo nenabízí.

#### `bookmaker_line_bias(df: pd.DataFrame, *, group: str = 'season') -> pd.DataFrame`

> Odchylka kurzu OVER každé sázkovky od mediánu ostatních, podle typu linie.
>
> ``bias_liche`` je medián odchylky na liniích, kde se oba trhy shodují
> (3.5, 5.5, 7.5), ``bias_sude`` na těch, kde se liší (4.5, 6.5, 8.5).
> ``rozdil`` je ``bias_sude − bias_liche``: sázkovka kotující trh **včetně
> prodloužení** má over levnější právě na sudých liniích, takže vyjde
> výrazně záporný. U skutečného nálezu byl odstup od ostatních řádový, ne
> těsný — proto je ukazatel použitelný, i když není důkaz.
>
> Říká, kam se podívat, když `mixed_market_check()` spustí poplach.
>
> ⚠️ Počítá jen tam, kde kotují **aspoň tři** sázkovky: medián ze dvou leží
> mezi nimi a odchylka by se v něm rozpustila.

#### `goal_probs(lambda_total: float, lines = GOAL_LINES) -> dict[str, float]`

> P(over) a P(under) na liniích pro dané λ_total.
>
> Používá plný ``poisson.cdf``. Trénink dřív skládal pravděpodobnosti
> z ``poisson.pmf`` useknuté na ``max_goals=12``; uříznutá hmota
> ``P(X >= 13)`` se přes ``under = 1 − over`` celá přičetla k UNDER,
> o jednotky desetin p.b. a u nejvyšších λ o násobek toho. Při prahu edge
> to je až třetina prahu.

#### `goal_lines_frame(lambda_total, index = None, lines = GOAL_LINES) -> pd.DataFrame`

> Dlouhý tvar: řádek na (zápas, linie) s fair kurzy modelu.
>
> Vrací sloupce ``goal_line``, ``odds_over``, ``odds_under`` a — pokud je
> ``index`` zadaný — i identifikátor zápasu pod jménem toho indexu.

#### `devig(book_over: pd.Series, book_under: pd.Series) -> tuple[pd.Series, pd.Series]`

> Pravděpodobnosti sázkovky očištěné o marži, sečtou se na 1.

#### `add_edges(df: pd.DataFrame, *, model_over: str, model_under: str, book_over: str, book_under: str) -> pd.DataFrame`

> Doplní de-vigované pravděpodobnosti, edge, stranu sázky a fair kurzy.
>
> ``model_over`` / ``model_under`` jsou jména sloupců s **kurzy** modelu
> (tedy 1/pravděpodobnost), ``book_over`` / ``book_under`` s kurzy sázkovky.
>
> Vrací kopii; vstup zůstává nedotčený.
>
> Pozn.: protože pravděpodobnosti modelu se sečtou na 1 a de-vigované
> pravděpodobnosti sázkovky taky, platí přesně ``edge_under = −edge_over``.
> ``best_edge`` je tedy vždy ``|edge_over|`` a filtr „vsaď jen stranu
> s kladným edge" vyřadí jen přesnou rovnost. Původní kód to psal oklikou
> přes ``fair_book_over > real_model_over``, což je totéž.

#### `select_value_bets(df: pd.DataFrame, *, game_key: list[str], lines = SELECTED_LINES, min_edge: float = MIN_EDGE, under_range: tuple[float, float] = UNDER_MODEL_VS_LINE, over_range: tuple[float, float] = OVER_MODEL_VS_LINE) -> pd.DataFrame`

> Výběrová pravidla + jedna sázka na zápas, ta s nejvyšším edge.
>
> Očekává sloupce ``goal_line``, ``best_edge``, ``bet_side``
> a ``model_vs_line`` (= ``λ_total − goal_line``).
> ``game_key`` je identifikátor zápasu: v tréninku ``["game_id"]``,
> v produkci ``["home_team", "away_team"]`` (produkce NHL ID nemá,
> protože zápas se ještě neodehrál).
>
> 🔴 **Podle tohohle pravidla se nesází** — drží jen regresní čísla původní
> cesty výpočtu.

#### `settle(df: pd.DataFrame, total_goals: str = 'total_goals') -> pd.DataFrame`

> Vyhodnotí sázky proti skutečnému počtu gólů — **v základní hrací době**.
>
> Doplní ``win``, ``real_book_betting_course`` a ``profit`` při sázce 1 jednotky.
> Použitelné jen v backtestu; produkce výsledek zápasu z definice nezná.


### `scripts/utils/config.py`

> Centrální konfigurace připojení k databázi.
>
> Přihlašovací údaje se **nikdy nepíšou do kódu**. Čtou se z proměnných prostředí,
> které se načítají ze souboru `.env` v kořeni projektu (ten je v `.gitignore`).
> Šablona je v `.env.example`.
>
> Použití v notebooku::
>
>     from scripts.utils.config import get_conn_string, get_engine
>
>     conn_string = get_conn_string()      # pro upsert_dataframe_to_postgres()
>     engine = get_engine()                # pro pd.read_sql()
>
> Podporované proměnné prostředí:
>
> ===================  ===========================  ==========================
> Proměnná             Výchozí hodnota              Význam
> ===================  ===========================  ==========================
> ``DATABASE_URL``     (nenastaveno)                úplný SQLAlchemy URL; má
>                                                   přednost před vším ostatním
> ``PGHOST``           ``localhost``                hostitel
> ``PGPORT``           ``5432``                     port
> ``PGDATABASE``       ``nhl_betting_project``      databáze
> ``PGUSER``           ``postgres``                 uživatel
> ``PGPASSWORD``       — **povinné**                heslo
> ===================  ===========================  ==========================

**Konstanty**

| název | hodnota |
|---|---|
| `PROJECT_ROOT` | `Path(__file__).resolve().parents[2]` |
| `ENV_PATH` | `PROJECT_ROOT / '.env'` |
| `_DEFAULTS` | `{'PGHOST': 'localhost', 'PGPORT': '5432', 'PGDATABASE': 'nhl_betting_project', 'PGUSER': 'postgres'}` |
| `_MISSING_PASSWORD_HELP` | `f"Chybí heslo k databázi.\nVytvořte soubor {ENV_PATH} podle šablony {PROJECT_ROOT / '.env.example'} a doplň…` |
| `SETTINGS_PATH` | `PROJECT_ROOT / 'config.yaml'` |
| `STRATEGY_PATH` | `PROJECT_ROOT / 'strategy.yaml'` |
| `STRATEGY_EXAMPLE_PATH` | `PROJECT_ROOT / 'strategy.example.yaml'` |
| `_MISSING_STRATEGY_HELP` | `f'Chybí {STRATEGY_PATH}.\nDrží výběrové pravidlo a staking a do repozitáře záměrně nepatří — vytvořte ho po…` |

#### `load_env(override: bool = False) -> None`

> Načte `.env` z kořene projektu do proměnných prostředí.
>
> :param override: Pokud True, hodnoty z `.env` přepíšou už nastavené
>     proměnné prostředí. Výchozí False — skutečné prostředí má přednost,
>     což umožňuje dočasně přepnout databázi bez editace souboru.

#### `get_conn_string(hide_password: bool = False) -> str`

> Sestaví SQLAlchemy připojovací řetězec pro PostgreSQL.
>
> :param hide_password: Pokud True, vrátí řetězec s heslem nahrazeným
>     hvězdičkami — vhodné do logů a výpisů v notebooku.
> :raises RuntimeError: Když není k dispozici heslo.

#### `get_engine(**kwargs) -> Engine`

> Vrátí SQLAlchemy Engine; opakovaná volání sdílejí tentýž pool.
>
> Případné `kwargs` se předají do `create_engine()`.

#### `get_settings() -> dict`

> Načte `config.yaml` z kořene projektu.
>
> Chybějící soubor je **chyba**, ne důvod k tichým výchozím hodnotám:
> parametry jako `days_back` nebo `goal_lines` mění, co se stáhne a uloží,
> a mlčky dosazená jiná hodnota by se poznala až na chybějících datech.

#### `get_setting(path: str)`

> Hodnota z `config.yaml` tečkovou cestou, např. ``"scrape.days_back"``.
>
> Neexistující cesta vyhodí `KeyError` s celou cestou — překlep v názvu se
> tak ohlásí hned, ne až tím, že se použije `None`.

#### `get_strategy() -> dict`

> Načte `strategy.yaml` z kořene projektu.
>
> Chybějící soubor je **chyba s návodem**, ne důvod k tichým výchozím
> hodnotám. Mlčky dosazený jiný práh by znamenal, že se sází podle něčeho
> jiného, než se backtestovalo — a poznalo by se to až na výsledcích.
>
> :raises FileNotFoundError: Když soubor neexistuje.

#### `has_strategy() -> bool`

> Je privátní vrstva s pravidlem k dispozici?
>
> Pro kód, který se bez pravidla obejde a má to říct srozumitelně místo
> toho, aby spadl — třeba sada kontrol v čistém klonu repozitáře.

#### `get_strategy_value(path: str)`

> Hodnota ze `strategy.yaml` tečkovou cestou, např. ``"pravidlo.line"``.
>
> Neexistující cesta vyhodí `KeyError` s celou cestou — stejně jako
> `get_setting()`, aby se překlep ohlásil hned.


### `scripts/utils/dates.py`

> Práce s daty a sezónami — jediný zdroj pravdy pro celý projekt.
>
> Dříve byly `add_season_column()` a `normalize_date()` zkopírované ve třech
> noteboocích a **žádné dvě verze nebyly stejné**. To způsobilo 66 duplicitních
> řádků v `l0.game_list` (viz níže). Tenhle modul je nahrazuje.
>
> Pravidlo sezóny
> ---------------
> Sezóna je text ``"YYYY/YYYY"``. Zápas patří do sezóny, která **začala** —
> tedy měsíc >= `SEASON_START_MONTH` znamená rok začátku sezóny, jinak rok
> předchozí. Playoff v dubnu až červnu tak spadá do sezóny, která začala loni
> na podzim.
>
> Hranice je **září** (`SEASON_START_MONTH = 9`), protože od sezóny 2026/2027
> NHL začíná už v září. V datech 2021/22–2025/26 žádné zářijové zápasy nejsou,
> takže posun hranice z října na září nic zpětně nepřeštítkuje.
>
> Proč to bylo špatně
> -------------------
> Původní verze v `L0_Scrapping_list_of_games` a `L0_moneypuck_data` odvozovala
> sezónu z **min/max roku celého DataFrame**, ne z data jednotlivého řádku.
> Při scrapu, který pokryl jen duben 2026, viděla jediný rok 2026 a vyrobila
> ``"2026/2027"``. Protože `game_id` má tvar ``{sezóna}_{pořadí}_{datum}``,
> změnil se primární klíč, `ON CONFLICT` neměl co najít a upsert vložil 66
> nových řádků místo aktualizace stávajících.

**Konstanty**

| název | hodnota |
|---|---|
| `SEASON_START_MONTH` | `9` |
| `_DATE_FORMATS` | `('%d.%m.%Y', '%Y-%m-%d', '%Y%m%d')` |

#### `current_season_start_year(today: date | None = None) -> int`

> Rok začátku sezóny, která právě probíhá (resp. naposledy začala).

#### `season_label(d: date) -> str`

> Sezóna jednoho data jako ``"YYYY/YYYY"``.

#### `add_season_column(df: pd.DataFrame, date_column: str, new_column: str = 'season') -> pd.DataFrame`

> Přidá sloupec se sezónou, odvozenou **z data každého řádku zvlášť**.
>
> Vrací **kopii** — vstupní DataFrame se nemění.
>
> :param df: vstupní DataFrame
> :param date_column: název sloupce s datem (cokoli, co spolkne `pd.to_datetime`)
> :param new_column: název nového sloupce

#### `normalize_date(date_str, season_start_year: int | None = None, today: date | None = None) -> date`

> Převede datum ze scrapované stránky na `datetime.date`.
>
> Zvládá:
>
> * ``"Today"`` / ``"Yesterday"`` — BetExplorer je používá u čerstvých zápasů,
>   do minulosti už uvádí konkrétní datum;
> * ``"18.06.2025"``, ``"2025-06-18"``, ``"20250618"``;
> * ``"18.06."`` bez roku — rok se **dopočítá ze sezóny**, ne natvrdo.
>
> Původní verze měly rok zapsaný v kódu (jednou `2025`, jednou `2026`), takže
> po přelomu sezóny tiše vracely chybné datum. Tady se rok odvodí: měsíc
> >= `SEASON_START_MONTH` patří k roku začátku sezóny, jinak k roku
> následujícímu.
>
> Vždy vrací `datetime.date`, nebo `pd.NaT` když se rozpoznání nepovede.
> (Dřív se pro ``"Today"`` vracel text a jinde `date` — nekonzistentní typ.)
>
> :param date_str: text z HTML
> :param season_start_year: rok začátku scrapované sezóny; když se neuvede,
>     použije se sezóna platná k `today`. Při scrapu **archivní** sezóny je
>     potřeba ho předat, jinak by datum bez roku dostalo rok špatný.
> :param today: injektovatelné „dnes" kvůli testovatelnosti


### `scripts/utils/db_upsert.py`

> Idempotentní zápis DataFrame do PostgreSQL.
>
> Jediná cesta, kudy se v projektu zapisuje do databáze — ``INSERT … ON
> CONFLICT DO UPDATE``, takže opakovaný běh je no-op a spadlý běh se dá prostě
> zopakovat.
>
> 🔴 **Datetime sloupce se převádějí na `date`.** Timestamp se tedy **usekne**
> na datum. Kdo potřebuje uložit čas (např. `captured_at` v `l0.odds_upcoming`,
> kde je součástí primárního klíče), musí ho poslat jako **text** — Postgres si
> ho přetypuje sám. Bez toho se append-only tabulka tiše zhroutí na „jeden
> snímek na den".
>
> ⚠️ Funkce pracuje na **kopii** vstupu; do 24. 8. 2026 mutovala rámec volajícího.

#### `upsert_dataframe_to_postgres(df: pd.DataFrame, table_name: str, primary_key: list[str], schema: str, conn_string: str, add_timestamps: bool = True)`

> Univerzální UPSERT funkce: vloží/aktualizuje data z pandas DataFrame do PostgreSQL tabulky.
>
> :param df: Pandas DataFrame s daty k nahrání
> :param table_name: Název tabulky (např. "GAME_LIST")
> :param primary_key: Název primárního klíče (např. "game_id"), popřípadě list PK
> :param schema: Název schématu (např. "L0")
> :param conn_string: PostgreSQL connection string (např. postgresql+psycopg2://user:pass@localhost:5432/db)
> :param add_timestamps: Pokud True, přidá created_at / updated_at timestampy


### `scripts/utils/evaluation.py`

> Vyhodnocení modelu: jeden fixní split i walk-forward, parametrizované sezónami.
>
> Vzniklo 7. 9. 2026 jako krok 3 plánu „model do ziskové podoby". Nahradilo ruční
> úpravy tehdejšího tréninkového notebooku, ve kterém byl split natvrdo
> (trénink 2021/22–2023/24, validace jen 2025/26 — řádek s 2024/2025 zakomentovaný),
> takže se z něj referenční číslo přes obě sezóny bez zásahu do kódu nedalo dostat.
>
> Dělá **přesně totéž** co tehdejší notebook — tytéž utils, tentýž join přes NHL
> ID, tytéž filtry z `bt.select_value_bets()`. Ověřeno proti tehdy publikované
> referenci na desetinu přesně.
>
> Dvě věci, které notebook neuměl a kritérium go/no-go je potřebuje:
>
> * **`walk_forward()`** — model se pro každou vyhodnocovanou sezónu trénuje jen
>   na sezónách před ní. Notebook měl jeden fixní split, takže na 2025/26 pouštěl
>   model starý dvě sezóny.
> * **`tune()` + vnořené ladění** — filtry se vybírají na poslední sezóně
>   tréninkového okna, ne na té, na které se pak měří. Původní prahy vznikly
>   pohledem na ROI jedné sezóny, tedy na cíl.
>
> ⚠️ Ladění je mnohonásobné porovnání. `walk_forward(tuned=True)` proto vrací
> i **počet zkoušených kombinací** a ten patří k výslednému číslu stejně jako CI.
>
> 🔴 **Změřeno, a je to hlavní poučení tohohle modulu: ladění filtrů podle ROI
> jedné sezóny ROI na další sezóně ZHORŠILO.** Není to smůla, je to aritmetika —
> ROI má na jedné sezóně tak velkou směrodatnou chybu, že maximum přes stovku
> kombinací je systematicky nadhodnocené. Mřížka byla jemnější než měřítko.
> Proto se od té doby vybírá podle log-lossu proti trhu, ne podle ROI.

**Konstanty**

| název | hodnota |
|---|---|
| `SEASONS` | `['2021/2022', '2022/2023', '2023/2024', '2024/2025', '2025/2026']` |
| `FEATURES` | `['team_goals_avg_5', 'team_x_goals_avg_5', 'opp_goals_against_avg_5', 'opp_x_goals_against_avg_5', 'opp_goa…` |
| `_TEAM_BASES` | `['goals_avg_5', 'goals_avg_10', 'goals_against_avg_5', 'goals_against_avg_10', 'x_goals_avg_5', 'x_goals_av…` |
| `_ALIASES` | `{'opp_goalie_sv_pct': ('theirs', 'sv_pct_roll_5'), 'opp_backup_goalie': ('theirs', 'is_backup_starter')}` |
| `_TEAM_COLS` | `dict(_ALIASES)` |
| `_GAME_COLS` | `{**{f'game_{c}': ('sym', f'model_{c}') for c in ['expected_total_goals_5', 'expected_total_goals_10', 'expe…` |
| `CONTAMINATED` | `[('2023/2024', 'Betano.cz')]` |
| `FIXED_FILTERS` | `dict(lines=bt.SELECTED_LINES, min_edge=bt.MIN_EDGE, under_range=bt.UNDER_MODEL_VS_LINE, over_range=bt.OVER_…` |
| `GRID` | `{'lines': [(5.5, 6.5), (5.5,), (6.5,), (4.5, 5.5, 6.5)], 'min_edge': [0.02, 0.03, 0.05], 'under_range': [(-…` |
| `MIN_TUNE_BETS` | `80` |
| `_EPS` | `1e-09` |
| `_BENCH_MEMO` | `{}` |

#### `load(engine = None, drop_contaminated: bool = True, verbose: bool = True)`

> `l1.games_features`, kurzy po sázkovkách a mapování na NHL ID.

#### `warn_if_mixed(books: pd.DataFrame) -> pd.DataFrame`

> Zkontroluje kurzy na smíchané trhy a při poplachu vypíše i viníka.
>
> Vrací rámec z `bt.mixed_market_check()`, ať se dá zkontrolovat i ručně.
> Záměrně jen **varuje** a nic nezahazuje: co se s nálezem udělá, je
> rozhodnutí (do `CONTAMINATED`), ne něco, co si smí kód rozhodnout sám.

#### `_resolve(name: str, d: pd.DataFrame, sides: dict[str, str], is_home: int)` *(soukromá)*

> Hodnota featury `name` na řádku tým–zápas.
>
> Zvládá tři tvary: featuru na úrovni týmu (`_TEAM_COLS`), na úrovni zápasu
> (`_GAME_COLS`) a **součin dvou featur** zapsaný jako ``A*B``. Součin je
> jediný způsob, jak do GLM dostat skutečnou interakci — sloupec
> `model_attack_def_mismatch_*` v L1 je rozdíl, tedy lineární kombinace,
> a v modelu, který obě složky má, nepřidá nic (viz `_GAME_COLS`).

#### `_known(name: str) -> bool` *(soukromá)*

> Umíme tuhle featuru spočítat? Součin `A*B` je známý, když jsou obě složky.
>
> Součin se zapisuje jako ``A*B`` a je to jediný způsob, jak do GLM dostat
> skutečnou interakci — sloupec `model_attack_def_mismatch_*` v L1 je
> navzdory názvu **rozdíl** a v modelu, který obě složky má, nepřidá nic.

#### `to_team_rows(df: pd.DataFrame, features: list[str] | None = None, *, require: list[str] | None = None) -> pd.DataFrame`

> Wide → long, řádek na tým a zápas. Odpovídá buňce `1839ba66` v tréninku.
>
> ``features`` umožňuje pustit jinou sadu featur než `FEATURES` — to je celý
> smysl scénářů pro hledání featur. Jména musí být z `_TEAM_COLS` (featury
> závislé na straně) nebo `is_home`.
>
> ``require`` přidává featury, které musí být **nenulové pro zachování řádku**,
> ale do modelu nejdou. Tím se dá dvěma různým sadám featur vnutit **táž
> množina řádků** — bez toho se scénáře nedají porovnat, protože `dropna()`
> níž zahazuje různě velké kusy začátku sezóny (viz „⚠️ První výsledek S1"
> vyhození mrtvých featur zvedlo počet řádků o pětinu a měřítko pak měřilo
> dvě věci naráz — lepší model a víc zápasů).

#### `candidates(train_seasons, val_seasons, df, books, nhl_ids, features: list[str] | None = None, require: list[str] | None = None) -> pd.DataFrame`

> Kandidátní řádky (zápas × linie) pro validaci, **před** filtry.
>
> Model se trénuje výhradně na `train_seasons`. Vrácený rámec už má edge,
> stranu sázky i `model_vs_line`, takže se na něj dají pouštět různé filtry
> bez opakovaného trénování — to je to, co dělá ladění filtrů levným.
>
> ``require`` viz `to_team_rows()` — vnutí pevnou množinu řádků.

#### `bets_from(cand: pd.DataFrame, params: dict | None = None) -> pd.DataFrame`

> Aplikuje filtry a vyhodnotí sázky proti skutečnému 60minutovému výsledku.

#### `run(train_seasons, val_seasons, df = None, books = None, nhl_ids = None, params: dict | None = None) -> pd.DataFrame`

> Jeden fixní split — regresní kontrola proti referenčním číslům.

#### `tune(cand: pd.DataFrame, grid = None, min_bets: int = MIN_TUNE_BETS)`

> Filtry s nejvyšším ROI na daném rámci. Vrací `(params, kombinací, ROI)`.
>
> Pouštět **jen na ladicí sezóně**, nikdy na té, na které se pak reportuje.

#### `walk_forward(seasons = None, *, min_train: int = 2, tuned: bool = False, features: list[str] | None = None, df = None, books = None, nhl_ids = None, verbose: bool = True)`

> Pro každou sezónu od `min_train`-té dál: trénink na předchozích, sázky na ní.
>
> `min_train=2` je výchozí schválně: sezóna trénovaná z jediné předchozí
> (druhá v pořadí) vyšla výrazně záporně a míchá do výsledku model
> postavený na výrazně menším vzorku. Reportovat se má obojí, ne jen to lepší.
>
> S `tuned=True` se filtry vybírají **vnořeně** — na poslední sezóně
> tréninkového okna, kde je model taky mimo vzorek.

#### `summary(bets: pd.DataFrame, n_boot: int = 20000, seed: int = 42) -> dict`

> n, úspěšnost, ROI a bootstrap 95% CI. Parametry jako referenční čísla.

#### `show(label: str, bets: pd.DataFrame) -> dict`

> Jeden řádek shrnutí do konzole.

#### `logit(p) -> np.ndarray`

> log(p / (1−p)), ořezané na (ε, 1−ε), aby jistota nedala nekonečno.

#### `log_loss(y, p) -> np.ndarray`

> Log-loss po řádcích (ne průměr) — ať jde udělat párový bootstrap.

#### `with_outcome(cand: pd.DataFrame) -> pd.DataFrame`

> Doplní ``y`` = skutečnost, že padlo víc gólů než linie (60 minut).

#### `blend_fit(train: pd.DataFrame, use_model: bool = True)`

> Logistický blend `y ~ logit(P_trh) [+ logit(P_model)]`.
>
> Koeficient u ``lg_model`` je **přímá míra informace navíc oproti trhu**.
> Naměřeno 9. 9. 2026: 0,238 (p = 0,0006) proti 0,853 u trhu, tedy model
> je zhruba 4× přeceněný ve vlastní jistotě.

#### `blend_predict(fit, part: pd.DataFrame, use_model: bool = True) -> np.ndarray`

> Předpověď blendu trh + model na nových řádcích.
>
> Protějšek `blend_fit()`. ``use_model=False`` dá samotný překalibrovaný
> trh (varianta M1), takže jde změřit, kolik přidává **model** nad rámec
> toho, že se trh přeškáluje.

#### `market_benchmark(seasons = None, *, min_train: int = 2, features: list[str] | None = None, require: list[str] | None = None, df = None, books = None, nhl_ids = None, n_boot: int = 20000, seed: int = 42, verbose: bool = True) -> dict`

> Poráží model trh? Walk-forward log-loss proti de-vigovanému trhu.
>
> Vrací slovník s ``ll_model``, ``ll_market``, ``ll_blend``, rozdíly proti
> trhu s bootstrap CI, váhu modelu v blendu a rámec po sezónách.
>
> ``features`` umožňuje pustit scénáře featur beze změny kódu:
> ``market_benchmark(features=[f for f in ev.FEATURES if f != "team_goals_avg_5"])``
>
> ``require`` vnutí pevnou množinu řádků (viz `to_team_rows()`). Bez něj
> každá sada featur počítá na své vlastní množině a čísla **nejsou
> srovnatelná** — na porovnávání scénářů slouží `compare_to_baseline()`.

#### `compare_to_baseline(features: list[str], *, baseline: list[str] | None = None, seasons = None, min_train: int = 2, df = None, books = None, nhl_ids = None, n_boot: int = 20000, seed: int = 42, verbose: bool = True) -> dict`

> Scénář featur proti dnešnímu modelu — na PEVNÉ i na vlastní množině řádků.
>
> Vrací dvě čísla, protože měří dvě různé věci, které se snadno smíchají
> v jednu:
>
> * **pevná množina** — řádky, kde umí počítat `baseline` i `features`
>   (`require` = sjednocení obou sad). Obě sady se na ní fitují i vyhodnocují,
>   takže rozdíl je **čistá kvalita modelu**. Tohle je číslo, proti
>   kterému platí předem nastavená branka.
> * **vlastní množina** — každá sada na tom, co sama zvládne. Zahrnuje
>   i to, kolik zápasů scénář získá nebo obětuje (kratší/delší rolling okno
>   posune první sázku v sezóně), tedy **praktický dopad**.
>
> Když scénář vyhraje jen na vlastní množině, je to pořád nález — ale
> jiného druhu a nesmí se vydávat za lepší model.

#### `_zp(res: dict) -> float` *(soukromá)*

> Zpřesnění pravděpodobnosti proti trhu v p.b.

#### `show_comparison(cmp: dict, label: str = 'scénář') -> None`

> Výpis `compare_to_baseline()` — pevná množina nahoře, vlastní pod ní.

#### `sample_needed(roi: float, sigma: float) -> float`

> Kolik sázek je potřeba, aby dolní mez 95% CI vyšla nad nulu.


### `scripts/utils/goalies.py`

> Hlavní brankář týmu — kdo jím byl **k datu zápasu**, ne kdo jím nakonec byl.
>
> Proč to má vlastní modul: do 7. 9. 2026 se hlavní brankář počítal jako ten
> s nejvíc starty **za celou sezónu**, a to na obou stranách:
>
> * v L1 (buňka ``897ce7e0``) to byl **leakage** — u říjnového zápasu featura
>   ``opp_backup_goalie`` věděla, kdo bude mít v dubnu nejvíc startů. Naměřeno
>   na všech pěti sezónách: **měnilo to ~11 % řádků** (napříč sezónami 10–14 %,
>   13,9 %), a nejen na začátku sezóny — po 41. zápase pořád 4,9 %, protože
>   sezónní argmax „ví“ i o brankáři, který tým převezme až v únoru.
> * v produkci (buňka ``795a0105``) to leakage **nebyl**, protože v době běhu
>   jsou v datech jen odehrané zápasy. Byla to ale tichá past pro každý zpětný
>   běh — přesně ta, kterou u ``.tail(5)`` bez filtru data řešila oprava
>   ``_team_history(team, as_of)``.
>
> Obojí teď vede přes tenhle modul, takže trénink a produkce **nemůžou dát
> jinou odpověď** — stejný důvod, proč se ``bt.select_value_bets()`` a
> ``bt.goal_probs()`` nesmějí kopírovat do notebooků.
>
> Vstupem je vždy rámec **startů**, tedy řádky z ``l0.goalie_tracker`` už
> odfiltrované na ``is_starter_game``. Povinné sloupce: ``season``, ``team``,
> ``goalie_id``, ``game_date``.
>
> Remízy v počtu startů se rozhodují **nejnižším ``goalie_id``** — stejně, jak
> to vycházelo staré verzi (``groupby`` řadil podle ``goalie_id`` a následné
> ``drop_duplicates`` nechalo první řádek). Je to libovolné, ale musí to být
> stejné na obou stranách a hlavně deterministické; na začátku sezóny je remíza
> 1:1 běžná.

**Konstanty**

| název | hodnota |
|---|---|
| `REQUIRED` | `['season', 'team', 'goalie_id', 'game_date']` |

#### `_check(starts: pd.DataFrame) -> None` *(soukromá)*

> Ověří, že rámec startů má povinné sloupce.
>
> Radši `KeyError` s jasnou hláškou než tichý prázdný výsledek — chybějící
> sloupec by se jinak projevil až jako „tým nemá hlavního brankáře".

#### `_argmax(counts: dict) -> object` *(soukromá)*

> Brankář s nejvíc starty; při remíze ten s nejnižším ``goalie_id``.

#### `main_goalie_at(starts: pd.DataFrame, as_of, season: str | None = None) -> pd.Series`

> Hlavní brankář každého týmu ke dni ``as_of``, počítaný **striktně před** ním.
>
> Vrací Series indexovanou názvem týmu. Tým, který v sezóně ještě neodehrál
> ani zápas, v ní **není** — volající se musí rozhodnout, co s tím; tichá
> nula by tvrdila „hlavní brankář“ tam, kde se to ještě nedá vědět.
>
> Používá produkce pro nadcházející zápas (``as_of`` = den zápasu).

#### `is_backup_starter(starts: pd.DataFrame) -> pd.Series`

> Pro každý start: byl to k **datu toho zápasu** záložní brankář?
>
> Vrací nullable ``Int64`` zarovnané na index vstupu. ``pd.NA`` znamená
> „nedá se určit“ — první zápas týmu v sezóně, kdy tým ještě žádné starty
> nemá. Takový řádek stejně vypadne v tréninku (``dropna``) i v L1, protože
> ``sv_pct_roll_5`` potřebuje pět předchozích startů. Vyplnit ho nulou by
> znamenalo tvrdit „hlavní brankář“ bez jediného dokladu — tentýž důvod,
> proč se u méně než pěti zápasů vrací NaN místo průměru ze tří.
>
> Používá L1 pro celou historii naráz.

#### `games_to_track(engine, schedule: pd.DataFrame, season: str, *, days_back: int = 2, today = None) -> pd.DataFrame`

> Které zápasy sezóny se mají doptat na brankáře.
>
> Přidáno 17. 9. 2026. Do té doby měl notebook `L0_goalies_nhl_api` filtr
> ``gameDate > '2026-03-28'``, tedy natvrdo zapsané datum konce minulé
> sezóny. 🔴 **V nové sezóně by ho propustil KAŽDÝ zápas**, takže by denní
> běh tahal boxscore všech dosud odehraných zápasů znovu — na konci sezóny
> přes tisíc dotazů denně místo desítky. Nespadlo by to; jen by to bylo
> pomalé a zbytečně hlučné vůči cizímu serveru.
>
> Kritérium je stejné jako u scrapu kurzů (`bx.matches_to_scrape`): bere se
> zápas, který
>
> * **není** v ``l0.goalie_tracker`` vůbec (díra po spadlém běhu), **nebo**
> * se odehrál v okně ``[dnes − days_back; dnes]``.
>
> ⚠️ Kritérium **není** „zápas nově přibyl". Rozdíl je podstatný: zápas,
> u kterého stahování selhalo, se zkusí znovu každý další běh, dokud
> neuspěje. Podle „nově přibylo" by jedno selhání znamenalo trvalou díru.
>
> :param schedule: rozpis z NHL API se sloupci ``id`` a ``gameDate``
>     (tak, jak ho vrací ``client.schedule.team_season_schedule``)
> :returns: podmnožina ``schedule``


### `scripts/utils/moneypuck.py`

> Stažení game-by-game statistik z MoneyPucku.
>
> Dosud se soubor ``data/moneypuck.csv`` stahoval ručně z prohlížeče a notebook
> ho jen četl z disku. Kdo notebook pustil, netušil, jak starý ten soubor je —
> a k 4. 9. 2026 byl na disku výtisk z 18. 4. 2026, zatímco zdroj byl z 15. 6. 2026.
>
> Zdroj je jediné URL vracející HTTP 200 ``text/csv`` (~126 MB, celá liga od
> 2008/09 po zápasech). Ověřeno 4. 9. 2026 přímo z hlaviček:
>
> ===========================  =========================================
> ``last-modified``            **je** → podmíněný dotaz funguje
> ``etag``                     je, ale je *weak* a s příponou ``-gzip``;
>                              server na ``If-None-Match`` odpoví **200**
>                              a pošle celých 126 MB → nepoužívat
> ``If-Modified-Since``        → **304, 0 bajtů** (naměřeno)
> ===========================  =========================================
>
> Proto se ptáme přes ``If-Modified-Since`` odvozený z času lokálního souboru.
> Když se zdroj nezměnil, stáhne se **0 bajtů** místo 126 MB — to je rozdíl,
> který stojí za to, aby stahování vůbec směl volat každý běh notebooku.
>
> Aby to fungovalo, musí čas lokálního souboru odpovídat hlavičce
> ``Last-Modified`` ze serveru, ne okamžiku stažení. :func:`download` ho proto
> po stažení nastavuje podle serveru; kdyby se bral čas zápisu na disk (vždy
> pozdější), server by soubor považoval za aktuální i po jeho změně.
>
> Použití::
>
>     from scripts.utils import moneypuck as mp
>
>     path, refreshed = mp.download()          # 304 → refreshed=False, nic se nestahuje
>     df = mp.load_team_games(season=2025)     # už jen čte z disku
>
> Volat :func:`download` může každý běh — když se zdroj nezměnil, stojí to jeden
> podmíněný dotaz (naměřeno 0,3 s). Žádná další pojistka na „jak často se ptát"
> tu schválně není: čas lokálního souboru je čas **dat na serveru**, ne čas
> poslední kontroly, takže by prahovala něco jiného, než co její jméno slibuje.

**Konstanty**

| název | hodnota |
|---|---|
| `CSV_URL` | `'https://moneypuck.com/moneypuck/playerData/careers/gameByGame/all_teams.csv'` |
| `DEFAULT_PATH` | `PROJECT_ROOT / 'data' / 'moneypuck.csv'` |
| `USER_AGENT` | `'Mozilla/5.0'` |
| `MIN_BYTES` | `50000000` |

#### `_http_date(ts: float) -> str` *(soukromá)*

> Čas souboru v HTTP formátu (``Mon, 15 Jun 2026 10:33:02 GMT``).

#### `remote_last_modified() -> datetime | None`

> Kdy byl zdroj naposledy změněn; ``None``, když to server neřekne.
>
> Samostatný HEAD dotaz — hodí se na kontrolu „je můj soubor aktuální?"
> bez rizika, že se něco stáhne.

#### `download(path: str | Path | None = None, *, force: bool = False, timeout: int = 600) -> tuple[Path, bool]`

> Stáhne CSV z MoneyPucku, ale **jen když se na serveru změnilo**.
>
> :param path: Kam soubor uložit. Výchozí :data:`DEFAULT_PATH`.
> :param force: Stáhnout i tehdy, když je lokální soubor aktuální.
> :param timeout: Timeout jednoho dotazu v sekundách. 126 MB po pomalé lince
>     chvíli trvá, proto je výchozí hodnota velkorysá.
> :returns: Dvojice ``(cesta, stahovalo_se)``. ``stahovalo_se=False`` znamená,
>     že server odpověděl 304 a na disku zůstal beze změny původní soubor.
> :raises requests.HTTPError: Když server odpoví jinak než 200/304.
> :raises RuntimeError: Když je stažený soubor podezřele malý — pak se
>     **nezapíše** a původní zůstane nedotčený.
>
> Zápis jde přes dočasný soubor ve stejném adresáři a až pak se přesune na
> místo. Přerušené stahování tak nemůže nechat na disku poloviční CSV, které
> by `pd.read_csv` přečetl jako platná, jen neúplná data.

#### `local_age_days(path: str | Path | None = None) -> float | None`

> Stáří lokálního souboru ve dnech; ``None``, když soubor není.

#### `load_team_games(season: int | None = None, path: str | Path | None = None, *, home_only: bool = True, situation: str = 'all', include_playoffs: bool = False) -> pd.DataFrame`

> Načte CSV a vyfiltruje řádky, se kterými pracuje L0.
>
> Výchozí filtr je tentýž, jaký měl notebook natvrdo: jeden řádek na zápas
> (``home_or_away == "HOME"``), situace ``all``, bez playoff.
>
> :param season: Rok začátku sezóny (2025 = sezóna 2025/2026). ``None`` =
>     všechny sezóny.
> :param home_only: Nechat jen řádek domácího týmu — jinak by byl každý
>     zápas v datech dvakrát.
> :param include_playoffs: Playoff se do modelu nebere; ``l0.game_list`` drží
>     jen základní část.


### `scripts/utils/nhl_api.py`

> NHL API — rozpis a výsledky základní části.
>
> Proč tenhle modul vznikl
> ------------------------
> Do 1. 9. 2026 se seznam odehraných zápasů bral výhradně z BetExploreru, dotazem
> ``/hockey/usa/nhl-YYYY-YYYY/results/?stage=<id>&month=all``. Ten dotaz je funkční,
> ale jeho ``robots.txt`` zakazuje vzory ``/*?stage=``, ``/*?month=``, ``/*?year=``
> a ``/*?page=`` — tedy přesně to, co se volalo. Není to technická překážka, je to
> vyjádřené přání provozovatele.
>
> Náhradou je oficiální NHL API, které je pro **který zápas existuje, kdy se hrál,
> jak dopadl** lepší zdroj v každém ohledu:
>
> * ``gameType == 2`` je přesně stage „Main" — naměřeno **1 312 zápasů v každé
>   z pěti sezón 2021/22–2025/26**, tedy 6 560 dohromady, což je přesně obsah
>   ``l0.game_list``. Pre-season je ``1``, playoff ``3``.
> * Datum je v americké zóně a nepohybuje se podle toho, odkud se ptáme.
>   BetExplorer renderuje datum v zóně prohlížeče a přesně na tom L0 kdysi přišla
>   o 122 dat a L2 o kurzy u 78 zápasů.
> * Skóre je oficiální. Ověřeno proti tomu, co držel BetExplorer, přes všech pět
>   sezón: **6 558 / 6 558 přesná shoda řetězce** včetně značek ``AET`` a ``AfP``
>   (dva zápasy jsou dvojznačné na týmy+datum a rozhoduje u nich skóre — viz
>   `betexplorer.map_to_nhl_ids`).
>
> Co NHL API **nezná**: ``betexplorer_match_id``. Ten je primárním klíčem
> ``l0.game_list`` i spojovacím klíčem na ``l0.bet_course_bookmaker`` a odvodit se
> nedá, takže osmiznakový kód musí pořád přijít od BetExploreru — nově ale
> z čistých cest bez query parametrů (`betexplorer.fetch_recent_results`,
> `betexplorer.fetch_team_results`).
>
> Formát skóre
> ------------
> `score_string()` skládá řetězec **ve tvaru BetExploreru** (``"3:2AET"``), a to
> schválně: ``l0.game_list.score`` ten tvar drží historicky a L1 nad ním počítá
> `betexplorer.score_60min`. Kdyby se tvar změnil, opakovaný scrape by přestal být
> no-op a 60minutový total by se rozešel s tréninkovými daty.

**Konstanty**

| název | hodnota |
|---|---|
| `BASE_URL` | `'https://api-web.nhle.com/v1'` |
| `USER_AGENT` | `'Mozilla/5.0'` |
| `GAME_TYPE_PRESEASON` | `1` |
| `GAME_TYPE_REGULAR` | `2` |
| `GAME_TYPE_PLAYOFF` | `3` |
| `FINISHED_STATES` | `('OFF', 'FINAL')` |
| `SCHEDULED_OK` | `'OK'` |
| `PERIOD_MARKER` | `{'REG': '', 'OT': 'AET', 'SO': 'AfP'}` |
| `_GAME_COLUMNS` | `['nhl_game_id', 'season', 'game_type', 'game_state', 'schedule_state', 'date_et', 'start_utc', 'home_abbr',…` |

#### `season_id(season_start_year: int) -> int`

> ``2025`` → ``20252026`` (tvar, kterým sezónu značí NHL API).

#### `season_label(season_start_year: int) -> str`

> ``2025`` → ``"2025/2026"`` (tvar používaný v databázi projektu).

#### `_get(url: str, timeout: int = 30, tries: int = 3) -> dict` *(soukromá)*

> GET JSON z NHL API s opakováním; **404 vrací prázdný slovník**.
>
> 404 není chyba, ale legitimní odpověď „na tenhle den se nehrálo" —
> proto se nevyhazuje. Ostatní chyby se zkoušejí ``tries``-krát.

#### `score_string(home_goals, away_goals, last_period: str | None) -> str | None`

> ``(3, 2, "OT")`` → ``"3:2AET"``. Tvar, ve kterém skóre drží BetExplorer.
>
> Vrací ``None``, když zápas ještě nemá skóre — tedy nikdy nevyrábí ``"0:0"``
> z chybějících dat.

#### `_games_to_frame(games: Iterable[dict]) -> pd.DataFrame` *(soukromá)*

> Společné rozparsování zápasů z libovolného endpointu NHL API.

#### `fetch_day(day: date | str) -> pd.DataFrame`

> Zápasy jednoho dne přes ``/v1/score/{datum}`` — **jeden dotaz**.
>
> Tohle je varianta pro denní inkrementální běh. Endpoint vrací i zápasy
> ostatních typů, filtr na základní část si dělá volající
> (`finished_regular_season`).

#### `fetch_days(days: Iterable[date | str], delay_s: float = 0.3) -> pd.DataFrame`

> Zápasy z několika dnů. Jeden dotaz na den, mezi nimi krátká prodleva.

#### `fetch_season(season_start_year: int, delay_s: float = 0.15) -> pd.DataFrame`

> Celá sezóna přes rozpisy jednotlivých týmů — **32 dotazů**.
>
> Používá ``/v1/club-schedule-season/{zkratka}/{sezóna}``. Každý zápas přijde
> dvakrát (od domácích i od hostů), duplicity se zahazují podle ``nhl_game_id``.
>
> Pro denní běh je to zbytečné, na to je `fetch_days()`. Tohle je pro
> jednorázový backfill a pro kontrolu úplnosti.

#### `finished_regular_season(df: pd.DataFrame) -> pd.DataFrame`

> Jen dohrané zápasy základní části, se skóre.
>
> Trojí filtr schválně: ``gameType`` odřízne přípravu a playoff, ``gameState``
> rozestavené zápasy a kontrola na ``score`` chytne případ, kdy je zápas
> označený jako dohraný, ale skóre v odpovědi chybí.

#### `season_dates(season_start_year: int) -> tuple[date, date]`

> Začátek a konec základní části podle NHL API (ne podle odhadu).
>
> Bere se z ``/v1/schedule/{datum}``, které vedle rozpisu vrací i
> ``regularSeasonStartDate`` a ``regularSeasonEndDate``. Tím odpadá natvrdo
> zapsané „sezóna běží říjen–duben", které od 2026/27 stejně neplatí.

#### `days_to_check(engine, season_start_year: int, *, days_back: int, today: date | None = None)`

> Které dny se mají z NHL API stáhnout při inkrementálním běhu.
>
> Okno je ``[dnes − days_back; dnes]`` **oříznuté na základní část** a navíc
> doplněné o dny od posledního zápasu v ``l0.game_list`` — když běh několik dní
> vypadne, doženou se všechny zameškané dny, ne jen okno.
>
> Okno má obě meze schválně. U scrapu kurzů měla první verze jen dolní mez
> a při běhu se zadaným datem uprostřed sezóny nabrala i všechny zápasy **po**
> tom dni; na živé sezóně by se to neprojevilo a odhalil to až test.


### `scripts/utils/oddsportal.py`

> Kurzy z OddsPortalu — zdroj pro **nadcházející** zápasy.
>
> Historie kurzů se bere z BetExploreru (`l0.bet_course_bookmaker`), protože
> u odehraných zápasů je dostupná prostým `requests`. OddsPortal má jinou roli:
> je to zdroj kurzů na zápasy, které se teprve odehrají, tedy jediné, na co se
> reálně sází.
>
> Prověřeno živě 4. 9. 2026 — a je dobře, že se to prověřilo, protože se
> OddsPortal mezitím přepsal a **scraper zapsaný v notebooku přestal fungovat**:
>
> =====================================  =====================================
> co měl původní notebook                jak to je dnes
> =====================================  =====================================
> ``div[data-testid=                     ``data-testid`` na stránce **není
> "over-under-collapsed-row"]``          ani jednou** (0 výskytů v celém HTML);
>                                        tabulka je obyčejná ``<table>``
> ``p[data-testid=                       kurz je ``<p class="font-bold">``
> "odd-container-default"]``             v buňce ``<td>``
> fragment ``…:over-under;2``            trh se dnes jmenuje ``O/U``,
>                                        tedy ``…:O/U;2``
> seznam URL vypsaný ručně               ``/hockey/usa/nhl/`` vrátí 32
>                                        nadcházejících zápasů i s event ID
> =====================================  =====================================
>
> Kdyby se to nezkontrolovalo, scraper by nespadl — vrátil by prázdný DataFrame
> a produkce by tiše nenavrhla žádnou sázku.
>
> Co se naměřilo
> --------------
>
> **Sbalený řádek ukazuje MAXIMUM, ne průměr.** Rozbalením řádku a porovnáním
> s kurzy jednotlivých sázkovek: **66/66 shoda s maximem** (34 dvojic na fotbale,
> 32 na NHL). Maximum se navíc bere na **každé straně zvlášť** — u linie 2.5 byl
> over nejvyšší u Betana (1.75) a under u Chance/Fortuny/Tipsportu (2.19),
> přičemž Betano mělo na underu jen 2.10. To je přesně sémantika
> :func:`scripts.utils.betting.best_odds`, takže se historie a produkce
> v tomhle bodě nerozcházejí.
>
> Shoda s průměrem vyšla 31/66, ale jen na liniích, kde mají všechny sázkovky
> tentýž kurz — tam maximum a průměr splývají a nic to nerozlišuje.
>
> ⚠️ **Sbalený řádek platil do 2. 11. 2026.** Od 3. 11. je u NHL prázdný
> (``0 | - | - | -``): české sázkovky OddsPortal přeřadil do sekce „Betting
> Exchanges", která se objeví jen pod rozbalenou linií
> (:func:`_read_exchange_books`). Produkce čte po sázkovkách
> (:func:`fetch_bookmaker_odds`, ``scrape_many(…, with_bookmakers=True)``),
> takže sbalený řádek nepotřebuje; :func:`fetch_over_under` s dnešní stránkou
> nevrátí nic. Když OddsPortal nedodá kurzy vůbec, zápasy dohledá záloha
> z BetExploreru (`scripts.pipeline.upcoming_odds.scrape`).
>
> **OddsPortal sleduje tytéž čtyři české sázkovky jako BetExplorer**
> (Betano.cz, Chance.cz, iFortuna.cz, Tipsport.cz) — stránka je geolokovaná.
>
> Trh 60 minut
> ------------
>
> ⚠️ Nejdražší detail celého projektu — viz `docs/ARCHITECTURE.md`, invariant
> „Trh je 60 minut". Záměna obou trhů edge nezlikviduje nápadně, jen tiše.
> OddsPortal nabízí u hokeje obě varianty jako podzáložky a rozlišuje je číslo
> ve fragmentu URL:
>
> ======  ==================  ===========================================
> ``;2``  Full Time           **základní hrací doba, 60 minut** ← chceme
> ``;1``  FT including OT     včetně prodloužení a nájezdů
> ======  ==================  ===========================================
>
> Že to není formalita: na zápase Buffalo–Montreal mělo **9 z 11 společných
> linií odlišné kurzy** — např. linie 4.5 měla ``O=1.35 / U=3.45`` na 60 minut,
> ale ``O=1.23 / U=4.54`` včetně prodloužení. Přesně ten směr, který dává smysl
> (s prodloužením padne gólů víc), takže se tím dá i ověřit, že čteme, co si
> myslíme.
>
> Proto :func:`fetch_over_under` scope **kontroluje** a při neshodě vyhodí
> :class:`ScopeError`. Původní scraper na špatné záložce nespadl — jen tiše
> vrátil jiný trh.
>
> Zdvořilost
> ----------
>
> ``robots.txt`` OddsPortalu zakazuje ``*/feed/*`` a řadu ``*/ajax-*/*`` cest,
> tedy právě ty, přes které si SPA dotahuje data; zakázané jsou i archivní
> sezóny (vzory ``*-2024*`` až ``*-1998*``). Tenhle modul proto **sám nevolá
> žádný endpoint** — otevírá jen běžné cesty (``/hockey/usa/nhl/`` a stránky
> zápasů), které zakázané nejsou.
>
> ⚠️ **Neznamená to, že na jejich server nedopadne nic zakázaného.** Prohlížeč,
> který řídíme, si při vykreslení stránky zápasu vyžádá i cesty ze zakázaného
> seznamu — naměřeno 6. 9. 2026 přes CDP: ``/proxy/ajax-event-data-shell/…``,
> ``/proxy/ajax-event-last-results/…``, ``/proxy/feed/postmatch-score/….dat``,
> ``/proxy/match-event/….dat`` a další, celkem 14 na jednu stránku zápasu.
> Obhajitelné to je (přesně totéž udělá prohlížeč člověka a ``robots.txt`` mluví
> o adresách, které si robot vyžádá sám, ne o podřízených zdrojích stránky) —
> a je to ostatně důvod, proč se řídí prohlížeč místo volání endpointů. Ale
> tvrdit „nic zakázaného se nestahuje" by bylo nepravdivé.
>
> Objem — naměřeno 6. 9. 2026, ne odhadnuto:
>
> =========================================  ==========  =============  ========
> načtení                                    HTTP dotazů  z toho na OP   bajtů
> =========================================  ==========  =============  ========
> přehled ligy (první v session)                    144            118  1,56 MB
> stránka zápasu (další v téže session)             146            114  0,21 MB
> **hrací den = 1 výpis + ≤ 16 zápasů**       **≈ 2 400**    **≈ 1 950**  **≈ 5 MB**
> =========================================  ==========  =============  ========
>
> Dřívější údaj „≤ 17 dotazů denně" byl o dva řády vedle — počítal **stránky**,
> ne dotazy. Absolutně je to pořád málo: 17 zobrazení stránek denně je běžná
> návštěva jednoho člověka a ten vygeneruje tytéž podřízené dotazy. Stránka
> odpovídá ``cache-control: max-age=30`` a ``x-cache: uncached``, takže
> **dolehne na jejich server**; server je prostý ``nginx``, bez Cloudflare,
> bez ``Crawl-delay`` a bez hlaviček s limitem. Cache uvnitř jedné session
> funguje (1,56 MB → 0,21 MB na další stránku), takže **jedna session na běh**
> je výrazně levnější než prohlížeč na zápas.
>
> Jako u BetExploreru platí: nízké riziko je dané **objemem, ne neviditelností**.
> Stránka si o návštěvě sbírá Google Analytics, GTM i Microsoft Clarity
> (nahrávání relací), takže headless klient bez pohybu myší, který scrolluje
> v přesně pravidelných intervalech a pak navštíví 16 stránek přesně po 2 s,
> je v jejich datech rozpoznatelný vzorec. Nikdo se do toho nemá důvod dívat —
> ale „nepozná se to" tvrdit nelze, a **tenhle modul se o to ani nepokouší**:
> :func:`make_driver` `navigator.webdriver` neskrývá.
>
> ⚠️ **Chování prohlížeče se nemaskuje.** Modul nevolá žádný z endpointů, které
> ``robots.txt`` zakazuje (``*/feed/*``, ``*/ajax-*/*``) — otevírá jen běžné
> cesty a nechá stránku, ať si své zdroje vyžádá sama, přesně jako prohlížeč
> člověka. Zdrženlivost je v **objemu a tempu**, ne ve vydávání se za někoho
> jiného.
>
> Použití::
>
>     from scripts.utils import oddsportal as op
>
>     with op.driver() as d:
>         games = op.fetch_upcoming(d)                 # 1 dotaz
>         games = op.next_game_day(games)              # nejbližší hrací den
>         odds  = op.scrape_many(d, games)             # 1 dotaz na zápas

**Konstanty**

| název | hodnota |
|---|---|
| `BASE_URL` | `'https://www.oddsportal.com'` |
| `NHL_URL` | `f'{BASE_URL}/hockey/usa/nhl/'` |
| `USER_AGENT` | `'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36'` |
| `SCOPE_FULL_TIME` | `2` |
| `SCOPE_INCLUDING_OT` | `1` |
| `SCOPE_LABELS` | `{'en': {SCOPE_FULL_TIME: 'Full Time', SCOPE_INCLUDING_OT: 'FT including OT'}, 'pl': {SCOPE_FULL_TIME: 'Regu…` |
| `_MATCH_HREF_RE` | `re.compile('^/hockey/h2h/([a-z0-9-]+)-([A-Za-z0-9]{8})/([a-z0-9-]+)-([A-Za-z0-9]{8})/#([A-Za-z0-9]{8})$')` |
| `_DATE_HDR_RE` | `re.compile('^\\d{2} [A-Z][a-z]{2} 20\\d{2}$')` |
| `_REL_DATE_HDR_RE` | `re.compile('^(?:Yesterday\|Today\|Tomorrow), (\\d{1,2} [A-Z][a-z]{2})$')` |
| `_TIME_RE` | `re.compile('^(\\d{2}:\\d{2})')` |
| `_LINE_RE` | `re.compile('^Over/Under\\s*([+-]?[\\d.]+)$')` |
| `_NUM_RE` | `re.compile('^\\d+\\.\\d+$')` |
| `_EXCHANGES` | `'Betting Exchanges'` |
| `_UPCOMING_COLUMNS` | `['event_id', 'match_url', 'home_team', 'away_team', 'date_page', 'time_page', 'starts_page']` |
| `_ODDS_COLUMNS` | `['event_id', 'goal_line', 'over_odds', 'under_odds', 'n_bookmakers', 'payout']` |
| `_BOOK_COLUMNS` | `['event_id', 'goal_line', 'bookmaker', 'over_odds', 'under_odds']` |

#### class `ScopeError(RuntimeError)`

> Stránka neukazuje trh, o který jsme si řekli.
>
> Vzniká, když se po kliknutí na Over/Under nedostaneme na scope 60 minut.
> Je to schválně tvrdá chyba: tiše vrácený trh včetně prodloužení by
> zlikvidoval edge, aniž by cokoli spadlo.

#### `make_driver(headless: bool = True) -> webdriver.Chrome`

> Headless Chrome s parametry, na kterých bylo ověřování dělané.

#### `driver(headless: bool = True)`

> Kontextový manažer nad :func:`make_driver` — vždy zavře prohlížeč.

#### `_accept_cookies(d) -> None` *(soukromá)*

> Odklikne cookie lištu, pokud je. Bez toho překrývá spodek stránky.

#### `_click(d, text: str, wait: float = 3.0) -> bool` *(soukromá)*

> Klikne na první element s přesně tímhle textem.

#### `fetch_upcoming(d, url: str = NHL_URL, wait_s: int | None = None) -> pd.DataFrame`

> Nadcházející zápasy z přehledu ligy — jeden dotaz.
>
> Nahrazuje ruční vypisování URL do notebooku. Naměřeno 4. 9. 2026: **32
> zápasů** od 29. 9. do 11. 10. 2026, každý s trvalým osmiznakovým
> ``event_id`` a odkazem, ze kterého se sestaví adresa stránky zápasu.
>
> :returns: DataFrame se sloupci ``event_id``, ``match_url``, ``home_team``,
>     ``away_team``, ``date_page``, ``time_page``, ``starts_page``.
>     Prázdný (ale otypovaný) DataFrame, když stránka nic nenabízí — mimo
>     sezónu je to správná odpověď, ne chyba.
>
> ⚠️ ``date_page`` a ``time_page`` jsou v **zóně prohlížeče**, ne v zóně
> zápasu. Zápas v 01:00 SEČ je večerní zápas předchozího dne východního času.
> Platí tu tedy totéž pravidlo jako u BetExploreru: **datum se nesmí použít
> jako klíč ani jako jediný spojovací sloupec** — párovat přes NHL API na
> dvojici týmů s posunem 0 nebo +1 den.

#### `_date_header(text: str, today: date | None = None) -> tuple[bool, date | None]` *(soukromá)*

> Je ``text`` hlavička skupiny zápasů, a na jaký den?
>
> Dva tvary: ``"01 Oct 2026"`` a v den zápasu ``"Today, 29 Sep"`` nebo
> ``"Tomorrow, 30 Sep"``. Druhému chybí rok — doplní se tak, aby datum
> leželo co nejblíž dnešku; jinak by „Tomorrow, 01 Jan" na Silvestra vyšlo
> o rok zpátky.
>
> 🔴 Druhý tvar se do 29. 9. 2026 neznal: přehled se zkoušel jen na
> zápasech víc než den dopředu. V první herní den pak dnešní zápasy neměly
> datum a nespárovaly se s NHL API, takže se nestáhl žádný kurz. Vidět to
> bylo jen proto, že `upcoming_odds.scrape()` bere seznam dne z NHL API
> a hlásí, co na OddsPortalu nenašel.
>
> :returns: ``(False, None)``, když to hlavička není; ``(True, None)``, když
>     je, ale datum nejde přečíst — zápasy pod ní se pak viditelně
>     nespárují, místo aby tiše zdědily datum předchozí skupiny.

#### `parse_upcoming(html: str, today: date | None = None) -> pd.DataFrame`

> Přehled ligy (HTML) → seznam zápasů. Bez prohlížeče a bez sítě.
>
> Odděleno od :func:`fetch_upcoming`, aby šlo parsování ověřit na uložené
> stránce — bez dalšího načtení cizího serveru.
>
> :param today: kvůli doplnění roku u hlaviček „Today, …"; ``None`` = dnes

#### `pair_with_nhl_schedule(games: pd.DataFrame, sched: pd.DataFrame, *, zdroj: str = 'OddsPortal') -> pd.DataFrame`

> Přiřadí zápasům z OddsPortalu jejich oficiální ``nhl_game_id``.
>
> Sesterská funkce k :func:`scripts.utils.betexplorer.pair_with_nhl_schedule`.
> Rozdíl je v tom, že u **nadcházejícího** zápasu neexistuje skóre, kterým by
> se dala nejednoznačnost rozhodnout — zbývá dvojice týmů a datum s posunem
> 0 nebo +1 den.
>
> Naměřeno 4. 9. 2026 na prvních dnech sezóny 2026/27: NHL API má 29. 9. pět
> zápasů, OddsPortal z nich jeden na 29. 9. a čtyři na 30. 9., protože 01:00
> SEČ je ještě 29. 9. východního času. Dvojice týmů přitom seděly přesně
> včetně toho, kdo je doma.
>
> Totéž pravidlo páruje i výpis nadcházejících zápasů BetExploreru (záloha
> kurzů, `upcoming_odds.scrape_betexplorer`) — ``games`` pak nese ID zápasu
> BetExploreru ve sloupci ``event_id`` a ``zdroj`` jen upřesní hlášku.
>
> :raises RuntimeError: Když by některý zápas vyšel dvakrát. Radši chyba než
>     tiše prohozený zápas — stejné pravidlo jako u BetExploreru.

#### `next_game_day(games: pd.DataFrame, today: date | None = None) -> pd.DataFrame`

> Zápasy nejbližšího hracího dne — to jediné se denně sází.
>
> Bere první datum, které není v minulosti, a vrátí všechny zápasy toho dne.
> Za jeden hrací den je jich v NHL nejvýš 16.

#### `_read_collapsed(d) -> list[dict]` *(soukromá)*

> Sbalené řádky tabulky O/U: linie, počet sázkovek, over, under, payout.

#### `_open_over_under(d, match_url: str, scope: int, wait_s: int) -> None` *(soukromá)*

> Otevře stránku zápasu, přepne na Over/Under a **ověří scope**.
>
> Fragment v URL sám nestačí: při prvním načtení se tabulka nenaplní, dokud
> se na záložku neklikne. Proto se kliká a teprve pak se čte, jaký scope
> stránka hlásí zpátky ve fragmentu.

#### `_scope_language(html: str) -> str | None` *(soukromá)*

> V jakém jazyce stránka nabízí **obě** podzáložky trhu, nebo ``None``.
>
> Hledá se **přesný text prvku**, ne podřetězec celé stránky. Polský popisek
> základní doby je předponou popisku s prodloužením, takže prosté ``in``
> by „našlo" základní dobu i na stránce, která nabízí jen tu s prodloužením.

#### `fetch_over_under(d, match_url: str, *, goal_lines = None, scope: int = SCOPE_FULL_TIME, wait_s: int | None = None) -> pd.DataFrame`

> Nejlepší kurzy O/U jednoho zápasu — jeden řádek na linii.
>
> Hodnoty jsou **maximum přes sázkovky, na každé straně zvlášť** (naměřeno
> 66/66, viz docstring modulu), takže odpovídají tomu, co nad historií počítá
> :func:`scripts.utils.betting.best_odds`.
>
> ⚠️ Čte sbalený řádek, který je od 3. 11. 2026 prázdný (sázkovky v sekci
> „Betting Exchanges") — s dnešní stránkou nevrátí nic. Produkce ho nevolá.
>
> :param goal_lines: Které linie nechat. ``None`` = ``scrape.goal_lines``
>     z `config.yaml`, tedy tytéž, jaké se ukládají z BetExploreru.
> :param scope: :data:`SCOPE_FULL_TIME` (60 minut) nebo
>     :data:`SCOPE_INCLUDING_OT`. Nesouhlas se zkontroluje.
> :raises ScopeError: Když stránka neukazuje žádaný trh.
> :raises LookupError: Když zápas nemá vypsané kurzy.

#### `fetch_bookmaker_odds(d, match_url: str, *, goal_lines = None, scope: int = SCOPE_FULL_TIME, wait_s: int | None = None) -> pd.DataFrame`

> Kurzy po jednotlivých sázkovkách — rozbalí každý řádek zvlášť.
>
> Dražší než :func:`fetch_over_under` (klik navíc na každou linii), ale řekne
> **u které sázkovky** maximum je. Bez toho se nedá sázet: sbalený řádek
> jméno neuvádí.
>
> Stejná struktura jako `l0.bet_course_bookmaker`, takže se dá porovnávat
> přímo s BetExplorerem.
>
> Sázkovky se čtou z tabulky „Bookmakers" i ze sekce „Betting Exchanges"
> (:func:`_read_exchange_books`) — od 3. 11. 2026 jsou české sázkovky tam
> a sbalený řádek linie ukazuje ``0 | - | - | -``. Linie se proto berou
> z popisků (:func:`_line_labels`), ne z čísel sbaleného řádku.
>
> :raises LookupError: Když žádná linie nemá kurz žádné sázkovky — počítá
>     se jako zápas bez kurzů (``max_consecutive_misses`` v
>     :func:`scrape_many`), ne jako tichý prázdný výsledek.

#### `_line_labels(d) -> list[str]` *(soukromá)*

> Popisky linií v tabulce O/U (``+4.5`` …), i když sbalený řádek nemá kurzy.

#### `_read_exchange_books(d, line_label: str) -> list[dict]` *(soukromá)*

> Řádky sázkovek v sekci „Betting Exchanges" pod rozbalenou linií.
>
> Naměřeno 3. 11. 2026: OddsPortal přeřadil všechny čtyři české sázkovky
> z tabulky „Bookmakers" do sekce „Betting Exchanges". Sekce se objeví jen
> pod **rozbalenou** linií (sbaleno žádná, rozbalená linie jedna, přímo pod
> ní) a řádek vypadá takhle:
> ``Chance.cz | claim bonus | Back | 1.33 | (0) | 3.36 | 95.3%``
>
> Linie v řádku není, proto se sekce čte, jen když je na stránce **právě
> jedna** a nejbližší linie nad ní je ta čtená — jinak by šlo přečíst
> kurzy jiné linie. Bere se jen strana **Back** (kurz, za který se sází);
> „Lay" je cena burzy za opačnou stranu a do maxima nepatří.

#### `_read_books(d, line_label: str) -> list[dict]` *(soukromá)*

> Řádky sázkovek rozbalené pod danou linií.
>
> Rozbalený řádek vypadá takhle:
> ``Betano.cz | claim bonus | +2.5 | 1.75 | 2.10 | 95.5%``
> Linie se v něm opakuje, což slouží jako filtr — na stránce může být
> rozbalených řádků víc.

#### `scrape_many(d, games: pd.DataFrame, *, goal_lines = None, scope: int = SCOPE_FULL_TIME, with_bookmakers: bool = False, delay_s: float | None = None, max_consecutive_misses: int | None = None) -> pd.DataFrame`

> Projde zápasy z :func:`fetch_upcoming` a stáhne jim kurzy.
>
> Zápas, který kurzy zatím nemá, se **přeskočí s varováním** — mimo sezónu
> a pár týdnů před startem to je normální stav, ne chyba. Naopak
> :class:`ScopeError` se nepolyká: to je chyba, po které se nesmí sázet.
>
> :param max_consecutive_misses: Po kolika zápasech **za sebou** bez kurzů
>     se běh vzdá. ``None`` = ``oddsportal.max_consecutive_misses``
>     z `config.yaml`, ``0`` = nevzdávat se nikdy.
>
>     Proč to tu je: neúspěšný pokus **není zadarmo**. Naměřeno 6. 9. 2026 —
>     stránka zápasu stojí ~114 dotazů na jejich server a ``wait_s`` sekund
>     čekání, ať kurzy má, nebo ne. Když je nemá první tři zápasy hracího
>     dne, nemá je s jistotou ani zbylých třináct: kurzy sázkovky vypisují
>     na celý herní den najednou, ne po zápasech. Bez pojistky stál takový
>     běh 16 plných načtení a ~24 minut **za nulu dat** — přesně to se stalo
>     při měření 6. 9., kdy sezóna 2026/27 ještě kurzy vypsané neměla.


### `scripts/utils/simulation.py`

> Losování sezón z historických sázek — sdílená mechanika stakingu a monitoringu.
>
> Odpovídá na otázku „jak by mohla dopadnout sezóna, kdyby platil scénář X?"
> tím, že **přelosuje skutečně odehrané sázky**. Zachová se tím rozdělení kurzů
> i úspěšnosti, což žádný parametrický model neudělá zadarmo.
>
> 🔴 **Losují se celé HRACÍ DNY, ne jednotlivé sázky.**
> Sázky téhož dne jsou mírně kladně korelované — rozptyl denních součtů je
> znatelně vyšší, než by dala nezávislost. Je to na hraně šumu, ale losování po
> sázkách by propad **podhodnotilo**, a u propadu se nemá chybovat směrem dolů.
>
> ⚠️ **Proč je tenhle kód tady a ne v jednom ze dvou volajících.**
> Volba velikosti sázky (`scripts/staking.py`) a průběžný monitoring
> (`scripts.pipeline.monitoring`) musí losovat **prokazatelně stejně** — jinak
> monitoring měří proti jinému rozdělení, než podle kterého se rozhodovalo
> o jednotce, a nikdo se to nedozví. Kopie v obou souborech by se rozešla tiše.
> Je to tentýž důvod, proč výběrové pravidlo žije v `scripts/utils/betting.py`
> a wide→long v `scripts.pipeline.history`.
>
> 🔴 **Tenhle modul schválně nezná žádná konkrétní čísla** — ani scénáře pravdy,
> ani velikost sázky, ani počet sázek za sezónu. Všechno to jsou parametry.
> Hodnoty pro tenhle projekt jsou ve `strategy.yaml`.

#### `day_blocks(bets: pd.DataFrame, *, day: str = 'date_et', profit: str = 'profit', prob: str = 'model_prob_under', odds: str = 'real_book_under') -> list[tuple]`

> Sázky seskupené po hracích dnech.
>
> :param bets: vyhodnocené sázky, řádek na sázku
> :param day: sloupec s hracím dnem — **jednotka losování**
> :param profit: zisk sázky v jednotkách (výhra ``kurz − 1``, prohra ``−1``)
> :param prob: modelová pravděpodobnost (potřebuje ji jen Kelly)
> :param odds: kurz, za který se sázelo (potřebuje ho jen Kelly)
> :returns: seznam trojic polí ``(zisk, pravděpodobnost, kurz)``, jedna
>     trojice na hrací den
>
> Dny se nevrací seřazené podle data schválně — losuje se z nich s vracením,
> takže na pořadí nezáleží.

#### `sample_season(blocks: list[tuple], n_bets: int, rng) -> tuple[np.ndarray, np.ndarray, np.ndarray]`

> Vylosuje hrací dny s vracením, dokud nenasbírá `n_bets` sázek.
>
> Poslední den se **ořízne** na přesný počet sázek, aby všechny simulované
> sezóny měly stejnou délku a jejich propady se daly porovnávat.
>
> :returns: trojice polí délky `n_bets` — ``(zisk, pravděpodobnost, kurz)``

#### `stake_sizes(rule: str, f: float, bank: float, p_model: float, odds: float) -> float`

> Vsazená částka podle pravidla stakingu.
>
> :param rule: ``"flat"`` (pevná částka), ``"propor"`` (podíl aktuálního
>     bankrollu) nebo ``"kelly"``
> :param f: u ``flat``/``propor`` podíl bankrollu, u ``kelly`` **zlomek
>     Kellyho** (0,25 = čtvrtinový)
> :param bank: aktuální bankroll v násobcích počátečního
> :param p_model: modelová pravděpodobnost výhry sázky
> :param odds: kurz
>
> ⚠️ Kelly sází podle **sebedůvěry modelu**, ne podle edge. Když je model
> ve vlastní jistotě přeceněný, přeceňuje Kelly sázku ve stejném poměru —
> proto se v tomhle projektu nepoužívá.

#### `simulate(blocks: list[tuple], rule: str, f: float, n_bets: int, shift: float, n_sims: int, rng, cap: float = 0.25) -> tuple[np.ndarray, np.ndarray]`

> Konečný bankroll a maximální propad pro každou simulovanou sezónu.
>
> :param shift: posun ROI podkladu na scénář pravdy — odečte se od zisku
>     každé sázky, takže rozdělení kurzů i výher zůstane, ale střední
>     hodnota se přesune tam, kam se chce
> :param cap: strop na jednu sázku jako podíl bankrollu; drží Kellyho
>     v mezích, na ploché sázení nedosáhne
> :returns: ``(konce, propady)``, obojí jako podíl bankrollu
>
> Bankroll se modeluje **multiplikativně**, protože úměrné sázení i Kelly
> na něm závisí. Pro ploché sázení v jednotkách je aditivní varianta
> jednodušší a přesnější — viz `simulate_flat_units()`.

#### `simulate_flat_units(blocks: list[tuple], n_bets: int, shift: float, n_sims: int, rng) -> tuple[np.ndarray, np.ndarray]`

> Totéž pro **ploché sázení v jednotkách** — konec a propad, ne podíl.
>
> Ploché sázení je v jednotkách **aditivní**, takže se bankroll modelovat
> nemusí a výsledek nezávisí na jeho velikosti. Losování hracích dnů je
> přitom **totéž** (`sample_season()`), takže obě funkce měří proti témuž
> rozdělení.
>
> :returns: ``(konce, propady)`` v jednotkách sázky


### `scripts/utils/teams.py`

> Názvy týmů NHL.
>
> MoneyPuck i NHL API vracejí třípísmenné zkratky, BetExplorer plné názvy.
> Konvence projektu je **plný název** (`"Utah Mammoth"`), takže se zkratky
> překládají hned při sběru v L0.
>
> Číselník byl doslova zkopírovaný ve dvou noteboocích (`L0_moneypuck_data`
> a `L0_goalies_nhl_api`). Byly shodné, ale kdyby se liga rozšířila nebo tým
> přejmenoval, opravil by se jen jeden z nich a zdroje by se přestaly párovat.

**Konstanty**

| název | hodnota |
|---|---|
| `TEAM_MAP` | `{'ANA': 'Anaheim Ducks', 'ARI': 'Arizona Coyotes', 'BOS': 'Boston Bruins', 'BUF': 'Buffalo Sabres', 'CAR': …` |
| `TEAM_ABBRS` | `tuple(TEAM_MAP)` |

#### `normalize_team_names(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame`

> Přeloží zkratky na plné názvy ve vyjmenovaných sloupcích.
>
> Vrací **kopii** — vstupní DataFrame zůstane nedotčený.
> Hodnota, která už je plným názvem, projde beze změny (`Series.replace`
> nechává neznámé klíče být).

#### `unknown_abbreviations(values) -> set[str]`

> Zkratky, které v číselníku nejsou — kontrola po scrapu nové sezóny.


### `scripts/utils/transform.py`

> Převod zápasů z formátu wide (řádek = zápas) na long (řádek = tým a zápas).
>
> Featury se počítají na úrovni **tým–zápas** — rolling průměry útoku a obrany
> potřebují posloupnost zápasů jednoho týmu, ne posloupnost zápasů. Model je
> proto taky na téhle úrovni a `λ_total = λ_home + λ_away`.
>
> Blok býval doslova zkopírovaný v notebooku `L1_transformation_history`
> i v tehdejším produkčním notebooku — v obou 1 246 znaků, bajt v bajt stejné.
> To je přesně ta duplicita, kde se trénink a produkce můžou rozejít, aniž by to
> cokoli ohlásilo.

**Konstanty**

| název | hodnota |
|---|---|
| `_HOME_SOURCE` | `['game_id_x', 'game_id_y', 'date_x', 'date_y', 'season_x', 'home_team_x', 'away_team_x', 'home_team_GF', 'a…` |
| `_AWAY_SOURCE` | `['game_id_x', 'game_id_y', 'date_x', 'date_y', 'season_x', 'away_team_x', 'home_team_x', 'away_team_GF', 'h…` |
| `_LONG_COLUMNS` | `['game_id_betx', 'game_id_mp', 'date_betx', 'date_mp', 'season', 'team', 'opponent', 'goals', 'goals_agains…` |

#### `wide_to_long(df_merge_all: pd.DataFrame) -> pd.DataFrame`

> Ze zápasů udělá řádky tým–zápas, dva na zápas.
>
> Očekává výsledek mergu `l0.game_list` × `l0.game_advanced_stats` se sufixy
> `_x` / `_y` a s dopočítaným `home_fenwick` / `away_fenwick`.
>
> Vrací sloupce `_LONG_COLUMNS` plus `is_home`, seřazené podle
> `["team", "date_mp"]` — pořadí, na které spoléhají rolling okna.


---

## Migrace (`scripts/migrations/`)

### `scripts/migrations/0001_betexplorer_match_id.py`

> Migrace 0001 — stabilní klíč pro tabulky z BetExploreru.
>
> Co dělá
> -------
> Přepíše hodnoty primárních klíčů v obou tabulkách plněných z BetExploreru:
>
> ===================  ==============================  ==================
> tabulka              staré ID                        nové ID
> ===================  ==============================  ==================
> ``l0.game_list``     ``2025/2026_1178_2026-04-05``   ``YumNlaCt``
> ``l0.bet_course``    ``2024/2025_2_2024-10-04_9.5``  ``rUmt2CfP_9.5``
> ===================  ==============================  ==================
>
> Nové ID je osmiznakový kód z URL zápasu na BetExploreru, který je trvalý.
> Staré se skládalo jako ``{sezóna}_{pořadí}_{datum}``, kde ``pořadí`` bylo pořadí
> v rámci **stažené dávky** — takže každý částečný scrape vyrobil jiný klíč,
> ``ON CONFLICT`` neměl co najít a upsert vložil duplicity místo aktualizace.
>
> Zároveň opraví ``l0.game_list.date`` u zápasů, kde Selenium kvůli časové zóně
> prohlížeče uložilo datum o den později, než ukazuje zdrojová stránka.
>
> Co nedělá
> ---------
> **Nepřidává žádný sloupec a nemění schéma.** Párování na oficiální NHL ID
> (MoneyPuck, NHL API) zůstává úkolem vrstvy L1 — L0 má být věrným zrcadlem
> zdroje. Funkce pro to párování je `scripts.utils.betexplorer.map_to_nhl_ids()`.
>
> Spuštění
> --------
> ``python -m scripts.migrations.0001_betexplorer_match_id --dry-run`` vypíše, co
> by se stalo, a nic nezapíše. Bez ``--dry-run`` migruje. Skript je idempotentní —
> opakované spuštění na už zmigrované databázi neudělá nic.

**Konstanty**

| název | hodnota |
|---|---|
| `SEASONS` | `(2021, 2022, 2023, 2024, 2025)` |
| `_DB_DAY_SHIFTS` | `(0, 1)` |
| `_BC_DAY_SHIFTS` | `(0, 1, -1)` |
| `_ALREADY_MIGRATED` | `re.compile('^[A-Za-z0-9]{8}$')` |
| `_BC_DATE_COUNT` | `"\nselect count(*) c\nfrom l0.bet_course b\njoin l0.game_list g on g.game_id = split_part(b.bet_course_id, …` |
| `_BC_DATE_UPDATE` | `"\nupdate l0.bet_course b set date = g.date, updated_at = now()\nfrom l0.game_list g\nwhere g.game_id = spl…` |

#### `_norm(value) -> str` *(soukromá)*

> Sjednotí mezery — Selenium vrací ``"3:2 AfP"``, stránka ``"3:2AfP"``.

#### `fetch_reference(seasons = SEASONS) -> pd.DataFrame`

> Stáhla z BetExploreru výsledky základní části všech sezón.
>
> 🔴 **Nefunkční a je to záměr.** Stála na `bx.fetch_results()`, tedy na
> cestě s ``?stage=``, kterou ``robots.txt`` BetExploreru zakazuje. Ta
> funkce byla z projektu odstraněna.
>
> Migrace je **historická a už aplikovaná** — data, která tímhle vznikla,
> jsou v databázi. Kdyby se někdy musela pustit znovu, reference se musí
> poskládat z čistých cest (`bx.fetch_all_team_results()`) nebo z NHL API,
> ne obnovením zakázané cesty.

#### `_resolve(left: pd.DataFrame, ref: pd.DataFrame, on: list[str], shifts) -> pd.DataFrame` *(soukromá)*

> Spáruje řádky s referencí na `on` + datum s tolerancí, a ověří bijekci.
>
> Kandidáti s menším posunem data mají přednost, takže dvojzápas téže dvojice
> ve dvou dnech po sobě se rozhodne přesnou shodou data a nezůstane dvojznačný.

#### `build_game_list_mapping(engine, ref: pd.DataFrame) -> pd.DataFrame`

> ``l0.game_list.game_id`` → ``betexplorer_match_id`` + datum ze zdroje.

#### `build_bet_course_mapping(engine, ref: pd.DataFrame) -> pd.DataFrame`

> ``l0.bet_course.bet_course_id`` → ``{match_id}_{goal_line}``.

#### `normalize_scores(engine, dry_run: bool = False) -> int`

> Sjednotí zápis skóre na tvar ze zdrojové stránky (``"3:2AET"``).
>
> Selenium vracelo ``.text`` s mezerou před značkou (``"3:2 AET"``), `requests`
> dostane HTML bez ní. Hodnoty jsou totožné, ale dokud se tvary liší, hlásí
> každý scrape 1 459 „změněných" řádků, které se ve skutečnosti nezměnily.

#### `align_bet_course_dates(engine, dry_run: bool = False) -> int`

> Srovná ``l0.bet_course.date`` na datum téhož zápasu v ``l0.game_list``.
>
> Obě tabulky braly datum odjinud: `game_list` z výpisu výsledků, `bet_course`
> z atributu ``p#match-date[data-dt]`` na detailu zápasu. Lišily se u 210
> řádků. Dokud se datum používalo jako spojovací klíč, byl to tichý výpadek
> kurzů; teď už jen nekonzistence, ale nechat ji tam nemá důvod.

#### `apply(engine, gl_map: pd.DataFrame, bc_map: pd.DataFrame) -> None`

> Zapíše obě mapování v jedné transakci.

#### `main() -> int`

> CLI — viz docstring modulu. Idempotentní, má ``--dry-run``.


### `scripts/migrations/0002_bet_course_bookmaker.py`

> Migrace 0002 — kurzy po jednotlivých sázkovkách.
>
> Co dělá
> -------
> Zakládá ``l0.bet_course_bookmaker`` a plní ji z CSV staženého skriptem
> ``scripts/scrape_bookmaker_odds.py``.
>
> ===============================  ===========================================
> sloupec                          význam
> ===============================  ===========================================
> ``betexplorer_match_id``         trvalé osmiznakové ID zápasu (PK, část 1)
> ``goal_line``                    linie O/U (PK, část 2)
> ``bookmaker``                    název sázkovky (PK, část 3)
> ``over`` / ``under``             kurz té sázkovky na té linii
> ``season``                       ``"YYYY/YYYY"``, jen pro pohodlné filtrování
> ===============================  ===========================================
>
> Proč vzniká
> -----------
> ``l0.bet_course`` drží **jednu agregovanou** hodnotu na (zápas, linii) — a drží
> ji nekonzistentně: 2024/25 jako průměr ze sázkovek, 2025/26 jako maximum.
> Agregace je přitom sázkařské rozhodnutí, ne vlastnost zdroje; zapečená v datech
> se nedá změnit, přezkoumat ani zjistit, u které sázkovky cenu vzít.
>
> Tahle tabulka je proto **věrné zrcadlo zdroje** — endpointu
> ``/match-odds-old/{match_id}/1/ou/1/en/``, který kurzy po sázkovkách vypisuje.
> Nejlepší kurz z ní dopočítá ``scripts.utils.betting.best_odds()``, kde je
> pravidlo vidět a je pro obě sezóny stejné.
>
> Ověřeno před zápisem: pro 2024/25 je tahle tabulka **striktní nadmnožinou**
> ``l0.bet_course`` — 0 dvojic (zápas, linie), které by v ní chyběly, a 535 navíc
> (32 ze dvou zápasů z 27. 10. 2024, které kurzy nikdy neměly, a 503 na okrajových
> liniích 9.0–12.5). ``best_odds()`` na ní reprodukuje dřív změřenou agregaci
> maxim na 0,0.
>
> Co nedělá
> ---------
> **Nesahá na ``l0.bet_course``.** Ta se smí zrušit teprve tehdy, až
> ``best_odds()`` nad touhle tabulkou prokazatelně zreprodukuje sezónu 2025/26
> (ověřené maximum, 160/160 proti archivu) — dokud ten důkaz není, je
> ``l0.bet_course`` jediným nositelem kurzů té sezóny.
>
> Stejně jako 0001 nepřidává NHL ID — párování patří do L1.
>
> Spuštění
> --------
> ``python -m scripts.migrations.0002_bet_course_bookmaker --dry-run --csv A.csv --csv B.csv``
> vypíše, co by se stalo, a nic nezapíše. Bez ``--dry-run`` migruje.
> Skript je idempotentní — opakované spuštění nad týmiž CSV nic nezmění.

**Konstanty**

| název | hodnota |
|---|---|
| `TABLE` | `'bet_course_bookmaker'` |
| `SCHEMA` | `'l0'` |
| `PRIMARY_KEY` | `['betexplorer_match_id', 'goal_line', 'bookmaker']` |
| `COLUMNS` | `['betexplorer_match_id', 'goal_line', 'bookmaker', 'over', 'under', 'season']` |
| `CREATE_SQL` | `f'\nCREATE TABLE IF NOT EXISTS {SCHEMA}.{TABLE} (\n    betexplorer_match_id text             NOT NULL,\n   …` |

#### `load_csvs(paths: list[str]) -> pd.DataFrame`

> Načte a slepí CSV, omezí na sázené linie a zkontroluje jednoznačnost klíče.

#### `report_against_bet_course(engine, df: pd.DataFrame) -> None`

> Kontrola, že nová tabulka nic ze staré nezahazuje.
>
> Pro sezóny, které vstup pokrývá, se porovnávají dvojice (zápas, linie).
> Chybí-li v novém vstupu dvojice, kterou stará tabulka má, je to důvod
> migraci nespouštět — přišlo by se o kurzy.

#### `main() -> None`

> CLI — viz docstring modulu. Idempotentní, má ``--dry-run``.


### `scripts/migrations/0003_odds_upcoming.py`

> Migrace 0003 — tabulka pro kurzy na NADCHÁZEJÍCÍ zápasy.
>
> Proč nová tabulka
> -----------------
> `l0.bet_course_bookmaker` je klíčovaná ``betexplorer_match_id``, který
> u zápasu, jenž se ještě neodehrál, **neexistuje** — BetExplorer ho sice má,
> ale spárovat se dá až přes skóre, tedy po zápase. Produkční zdroj je navíc
> OddsPortal (rozhodnuto měřením 17. 9. 2026, viz níž), který má vlastní
> ``event_id``.
>
> Míchat obojí do jedné tabulky by znamenalo mít primární klíč, který je
> u poloviny řádků cizí. Tahle tabulka je proto samostatná a drží, **co jsme
> viděli v okamžiku rozhodování** — po zápase se kurzy dosypou do
> `l0.bet_course_bookmaker` z BetExploreru jako dosud.
>
> Proč po sázkovkách, ne rovnou nejlepší kurz
> -------------------------------------------
> Stejný důvod jako u `l0.bet_course_bookmaker`: „vezmi maximum" je sázkařské
> rozhodnutí, ne vlastnost zdroje, a zapečené v datech se nedá přezkoumat.
> Agregaci dělá `bt.best_odds()` v kódu — tedy **táž funkce jako backtest**.
>
> Praktický důvod navíc: bez jména sázkovky se sázka nedá podat. Sbalený řádek
> OddsPortalu jméno neuvádí, takže by lístek říkal „vsaď za 1,70" a neřekl kde.
>
> Proč je klíčem ČAS stažení, ne den
> ----------------------------------
> ⚠️ **Opraveno 17. 9. 2026, před prvním ostrým použitím.**
> První verze měla v klíči ``captured_date``, takže dvě stažení téhož dne se
> navzájem přepsala. To je špatně: kurzy se mezi vypsáním a zápasem hýbou
> a stažení „ráno" i „těsně před zápasem" padne na týž den — přišlo by se tak
> o záznam ceny, za kterou se reálně sázelo.
>
> Tabulka je proto **append-only**: klíčem je ``captured_at`` a nic se nikdy
> nepřepisuje. Aby z toho nerostla hromada identických řádků, dělá
> `upcoming_odds.store()` **změnovou detekci** — zapíše jen řádky, jejichž kurz
> se od posledního uloženého snímku liší. Opakované stažení beze změny tedy
> nezapíše nic a chová se jako no-op, ale každý pohyb kurzu zůstane.
>
> 🔴 **Nejnovější snímek se vybírá dotazem, ne tím, že by byl v tabulce jediný.**
> Dělá to `upcoming_odds.load()` přes ``DISTINCT ON (event_id, goal_line,
> bookmaker) … ORDER BY captured_at DESC``. Kdo by si sáhl do tabulky přímo
> a zapomněl na to, dostal by promíchané kurzy z různých okamžiků.
>
> ⚠️ **`captured_at` se do databáze posílá jako TEXT, ne jako timestamp.**
> `upsert_dataframe_to_postgres()` totiž každý datetime sloupec převádí na
> ``date`` (viz `scripts/utils/db_upsert.py`) — poslaný jako timestamp by se
> usekl na datum a celá append-only konstrukce by se tiše zhroutila zpátky
> na „jeden snímek na den". Postgres si text na timestamp přetypuje sám.
>
> ``captured_date`` zůstává jako běžný sloupec, protože „dej mi snímky ze dne
> zápasu" je nejčastější dotaz a přes datum se ptá pohodlněji než přes čas.
>
> Spuštění
> --------
> ``python -m scripts.migrations.0003_odds_upcoming --dry-run`` vypíše, co by
> se stalo. Bez ``--dry-run`` tabulku vytvoří. Idempotentní — ``IF NOT EXISTS``.

**Konstanty**

| název | hodnota |
|---|---|
| `TABLE` | `'l0.odds_upcoming'` |
| `DDL` | `"\nCREATE TABLE IF NOT EXISTS l0.odds_upcoming (\n    event_id       text              NOT NULL,\n    nhl_g…` |
| `INDEX` | `'\nCREATE INDEX IF NOT EXISTS odds_upcoming_game_date_idx\n    ON l0.odds_upcoming (game_date, captured_dat…` |

#### `exists(conn) -> bool`

> Existuje už `l0.odds_upcoming`?

#### `main(argv: list[str] | None = None) -> int`

> CLI — viz docstring modulu. Idempotentní, má ``--dry-run``.


### `scripts/migrations/0004_l2_audit.py`

> Migrace 0004 — `l2.valuation_bets` se mění na evidenci doporučených sázek.
>
> Rozhodnuto 17. 9. 2026. Dvě věci.
>
> 1. `l2.valuation_bets` — přestavba
> -----------------------------------
> Tabulka vznikla v prototypu jako **kontrolní**: ukládali se do ní všichni
> kandidáti na sázku a nikdo s ní dál nepracoval. Chyběl jí přitom `lam_thr`,
> `game_date` i `season`, takže z databáze nešlo poznat ani **kdy** se
> vyhodnocovalo, ani **proč** zápas neprošel krokem 1 varianty A.
>
> Nově je to **evidence skutečně doporučených sázek** se vším, z čeho jejich
> vhodnost plyne (λ_total, práh, edge, kurz, sázkovka), a s místem na výsledek.
> Ten se doplní při některém z dalších běhů, jakmile je zápas dohraný, a řádek
> se rovnou vyhodnotí při sázce `bt.STAKE_CZK`.
>
> 🔴 **Proč je to důležité dřív než cokoli jiného:** kurz v okamžiku doporučení
> je **nenávratný údaj**, stejně jako kurzy na nadcházející zápasy. Co se
> v listopadu nezapíše, se zpětně nezrekonstruuje.
>
> ⚠️ **Nevybraní kandidáti se už neukládají.** Není to ztráta: kurzy **všech**
> zápasů hracího dne leží v `l0.odds_upcoming`, takže „co bylo v nabídce"
> zůstává doložitelné, a proč zápas neprošel, ukáže `run.overview()` v běhu.
>
> ⚠️ **Stará data se zahazují (`DROP TABLE`).** Je to 154 řádků z dubnových běhů
> baseline verze, tedy prototypová kontrolní data bez data zápasu. Záloha je
> v ``temp_outputs/zaloha_l2_valuation_bets_2026-09-17.csv``.
>
> 2. `l2.team_lambda_predictions` — chybí všechny čtyři nové featury K4
> --------------------------------------------------------------------
> Tabulka má napevno sloupce sady S0, takže produkce v1 do ní ukládá jen průnik
> a čtyři featury K4 zahazuje. Zpětná kontrola „počítala produkce totéž co L1?"
> proto z databáze udělat nejde.
>
> ⚠️ Součin ``team_x_goals_avg_5*opp_x_goals_against_avg_5`` dostává v databázi
> jméno ``xg_interaction``. Hvězdička je v názvu sloupce povolená, ale jen
> v uvozovkách a v každém dotazu — název, který nutí každého k uvozovkám, je
> past. Mapování drží `l2_production.DB_COLUMN_NAME`.
>
> Spuštění
> --------
> ``python -m scripts.migrations.0004_l2_audit --dry-run`` vypíše, co by se
> stalo. Bez ``--dry-run`` migruje. Idempotentní.

**Konstanty**

| název | hodnota |
|---|---|
| `ZALOHA` | `Path('temp_outputs/zaloha_l2_valuation_bets_2026-09-17.csv')` |
| `LAMBDA_SLOUPCE` | `{'team_high_danger_shots_avg_5': 'double precision', 'opp_high_danger_shots_against_avg_5': 'double precisi…` |
| `ZNAK_NOVE_TABULKY` | `'profit_czk'` |
| `BETS_DDL` | `"\nCREATE TABLE l2.valuation_bets (\n    game_date       date              NOT NULL,\n    home_team       t…` |

#### `sloupce(conn, schema: str, tabulka: str) -> set[str]`

> Jména sloupců tabulky — pro idempotentní `ADD COLUMN IF NOT EXISTS`.

#### `main(argv: list[str] | None = None) -> int`

> CLI — viz docstring modulu. Idempotentní, má ``--dry-run``.


---

## Skripty a kontroly (`scripts/`)

### `scripts/check_all.py`

> Jeden příkaz na všechny kontroly, jeden návratový kód (bod T2, zbytek B2).
>
> Do 19. 9. 2026 se kontroly pouštěly každá zvlášť a člověk si musel pamatovat,
> které existují. Tady jsou pohromadě::
>
>     python scripts/check_all.py            # všechno, ~30 s
>     python scripts/check_all.py --offline  # bez kontrol, které chodí na síť
>     python scripts/check_all.py --only pravidlo
>     python scripts/check_all.py --list
>
> 🔴 **Při selhání se NEPŘESTÁVÁ.** To je hlavní rozdíl proti `main.py`, a je
> záměrný: `main.py` staví krok na kroku, takže po chybě by další počítaly
> z neúplných dat. Tady jde o zjištění stavu — a kdo pustí sadu kontrol, chce
> vědět, co všechno je rozbité, ne co se rozbilo první. Návratový kód je 1,
> když selhala **aspoň jedna**.
>
> Co se kontroluje a proti čemu
> -----------------------------
> ====================  ====================================================
> `konfigurace`         jde přečíst každý klíč `config.yaml`, na který se kód
>                       ptá? (jinak spadne až krok, který ho čte)
> `testy`               projdou unit testy čistých funkcí (`tests/`)?
> `pokryti`             chybí pro běžící sezónu nějaký zápas? (proti NHL API)
> `trhy`                nemíchají se v kurzech dva různé trhy? (overround < 1)
> `produkce`            počítá produkce totéž co L1 a co backtest? je notebook
>                       pořád jen tenký volající?
> `pravidlo`            dá pravidlo pořád zapsané číslo a shodne se
>                       `betting.py` se zmrazenou definicí řádek po řádku?
> `dokumentace`         odpovídá `docs/API.md` docstringům v kódu?
> `schema`              odpovídá `scripts/migrations/schema.sql` schématu
>                       databáze? (jinak by klon stavěl jinou databázi)
> `leak`              neuniklo do verzování něco, co v něm být nemá?
> `stara-cesta`         nerozbila se přidáním nového pravidla původní cesta?
> ====================  ====================================================
>
> ⏭️ **Část kontrol potřebuje něco, co v repozitáři záměrně není** — zmrazenou
> definici pravidla, `.env` s přístupem k databázi nebo natrénovaný model.
> V čistém klonu se takové kontroly **přeskočí**: vypíšou se jako ⏭️ a exit kód
> to neovlivní. Je to tentýž vzor jako ``--offline``: „tohle tady nejde ověřit"
> je legitimní stav, jen se nesmí tvářit jako „ověřeno".
>
> 🔴 **Chybějící předpoklad se nesmí zaměnit za rozbitý.** Když `.env` existuje
> a databáze přesto neodpoví, je to porucha a svítí červeně — jinak by tahle
> tolerance uměla zamlčet výpadek v den, kdy se sází. Rozlišuje se podle
> existence souboru, ne podle typu chyby; viz `ChybiPredpoklad`.
>
> ⚠️ V úplné instalaci (s databází, modelem i pravidlem) se tedy nepřeskakuje
> nic a běží všech deset.
>
> ⚠️ **Na GitHubu běží při každém pushi `check_all.py --offline`** — tentýž
> příkaz jako doma, jen v čistém klonu (`.github/workflows/ci.yml`). Co tam
> nejde ověřit (databáze, model, pravidlo), se přeskočí; `testy`, `konfigurace`,
> `dokumentace` a `leak` proběhnou naostro.
>
> ⚠️ **Monitoring sázek tu schválně NENÍ** (`scripts/pipeline/monitoring.py`).
> Kontroly odpovídají na „počítá se to správně"; monitoring na „jak si vedeme".
> První je vada, druhé je výsledek — a prohraná série není důvod, aby něco
> svítilo červeně.
>
> ⚠️ **Celá sada trvá ~30 sekund**, takže se nevyplatí ji dělit na „rychlou"
> a „pomalou" — obě regresní kontroly modelu proběhnou za 1–2 s (Poisson GLM
> nad 8 tisíci řádky je levný; drahé je načtení dat z DB, ne fit). Jediné, co
> stojí čas, je `pokryti` (~20 s), a to proto, že chodí na **síť**: NHL API
> a hlavička MoneyPucku. Proto se dělí podle sítě, ne podle času —
> ``--offline`` je tam na běh bez připojení, ne na zrychlení.
>
> ⚠️ Naměřené časy (19. 9. 2026): pokryti 21 s, trhy 1 s, produkce 2 s,
> dokumentace <1 s, pravidlo 2 s, stara-cesta 1 s; později přidané schema
> <1 s (25. 10.) a testy 1 s (26. 10.).

**Konstanty**

| název | hodnota |
|---|---|
| `PRESKOCENO` | `-1` |
| `KONTROLY` | `[Kontrola('konfigurace', 'každý klíč config.yaml, na který se kód ptá, existuje', kontrola_konfigurace, Fal…` |
| `PODLE_JMENA` | `{k.jmeno: k for k in KONTROLY}` |

#### class `ChybiPredpoklad(RuntimeError)`

> Kontrola potřebuje něco, co není součástí repozitáře.
>
> Tři důvody, všechny legitimní a všechny **záměrné**:
>
> ==================  ====================================================
> privátní vrstva     výběrové pravidlo a skripty, které ho hledaly —
>                     viz `strategy.example.yaml`
> `.env`              přihlašovací údaje k databázi se nesdílejí
> `model/`            natrénovaný model je generovatelný, ne vstup
> ==================  ====================================================
>
> Kontroly, které na nich stojí, se proto v čistém klonu **přeskočí,
> nespadnou**. Je to tentýž vzor jako ``--offline`` u kontrol chodících
> na síť: „tohle tady nejde ověřit" je legitimní stav, jen se nesmí
> tvářit jako „ověřeno".
>
> 🔴 **Chybějící předpoklad NENÍ totéž co rozbitý předpoklad.** Když
> `.env` existuje a databáze přesto neodpoví, nebo když `model/` je na
> místě a soubor v něm je poškozený, je to **skutečné selhání** a svítí
> červeně — jinak by tahle tolerance uměla zamlčet výpadek v den, kdy se
> sází. Rozlišuje se proto podle existence souboru, ne podle typu chyby.

#### `_privatni(modul: str, co: str)` *(soukromá)*

> Naimportuje modul z privátní vrstvy, nebo srozumitelně vysvětlí, že chybí.

#### `_vyzaduj_databazi() -> None` *(soukromá)*

> Zastaví kontrolu, když v projektu není `.env` s přístupem k databázi.
>
> ⚠️ Kontroluje se **existence souboru**, ne to, jestli spojení naváže.
> Nedostupná databáze při existujícím `.env` je porucha, kterou je potřeba
> vidět červeně.

#### `_vyzaduj_model() -> None` *(soukromá)*

> Zastaví kontrolu, když v projektu není natrénovaný model.
>
> ⚠️ Stejně jako u databáze: chybí-li celý adresář, je to očekávaný stav
> klonu. Poškozený soubor uvnitř existujícího adresáře je porucha.

#### `kontrola_konfigurace() -> int`

> Jde přečíst každý klíč `config.yaml`, na který se kód ptá?
>
> Projde ``scripts/`` a ``main.py`` přes `ast`, posbírá všechna volání
> ``get_setting("…")`` s literálem a každé zkusí přečíst. Chybějící klíč
> se jinak projeví až v kroku, který ho čte: 6. 10. 2026 tak `priprava`
> spadla v `vysledky` na ``KeyError: results.nhl_api_delay_s``, protože
> nová sekce vložená doprostřed jiné sebrala klíč pod sebe. Ověřovací
> skripty to nechytily, protože `vysledky` nevolaly.
>
> ⚠️ Volání, jehož argument není literál, se ověřit nedá — vypíše se,
> ale kontrolu neshodí.

#### `kontrola_testy() -> int`

> Unit testy čistých funkcí (`tests/`) — počítají produkční funkce, jak mají?
>
> Testy běží na vymyšlených vstupech, bez databáze, modelu a pravidla, takže
> projdou i v čistém klonu a na GitHubu. Každý byl ověřený i na podstrčené
> vadě (neodečtené prodloužení, dnešek v prahu λ, useknutý chvost
> v `goal_probs()` …).
>
> 🔴 **Blokuje.** Neprošlý test znamená, že funkce, na které stojí sázka
> nebo její vyhodnocení, počítá jinak, než má.
>
> :raises ChybiPredpoklad: když není nainstalovaný pytest
>     (``pip install -r requirements-dev.txt``)

#### `kontrola_pokryti() -> int`

> Pokrytí dat proti NHL API — rozdílem množin NHL ID.
>
> :raises ChybiPredpoklad: když v projektu není `.env` s přístupem k databázi

#### `kontrola_trhy() -> int`

> Nemíchají se v uložených kurzech dva různé trhy?
>
> Podíl dvojic (zápas, linie), kde má **nejlepší** kurz overround pod 1 —
> v jednom trhu nemožné. Přesně tímhle se 7. 9. 2026 usvědčilo Betano,
> které v 2023/24 kotovalo trh včetně prodloužení; bez vyřazení by
> kritérium go/no-go vyšlo falešně splněné.
>
> ⚠️ Kontaminované Betano se **nevyřazuje** — právě na něm se ověřuje, že
> kontrola pořád svítí. Pokud by přestala, neochrání nás ani příště.
>
> :raises ChybiPredpoklad: když v projektu není `.env` s přístupem k databázi

#### `kontrola_dokumentace() -> int`

> Odpovídá `docs/API.md` tomu, co je v kódu?
>
> Referenční dokumentace se generuje z docstringů
> (`scripts/gen_api_docs.py`). Bez téhle kontroly by zastarala první
> změnou signatury a **nikdo by si toho nevšiml** — u dokumentace je to
> zákeřnější než u kódu: rozpor nic nespustí, jen se podle něj někdo
> zařídí.

#### `kontrola_schema() -> int`

> Odpovídá `scripts/migrations/schema.sql` schématu běžící databáze?
>
> Soubor je druhá kopie schématu vedle databáze (`scripts/gen_schema.py`).
> Bez téhle kontroly by se rozešel první novou migrací a klon by pak
> stavěl databázi, se kterou kód nepracuje — a nic by to neohlásilo.
>
> :raises ChybiPredpoklad: když v projektu není `.env` nebo na ``PATH``
>     není ``pg_dump``

#### `kontrola_produkce() -> int`

> Produkce = L1, produkční práh = backtestový, notebooky jsou tenké.
>
> :raises ChybiPredpoklad: když chybí natrénovaný model nebo `.env`

#### `kontrola_pravidlo() -> int`

> Zmrazená definice pravidla dá zapsané číslo a shodne se s `betting.py`.
>
> :raises ChybiPredpoklad: když zmrazená definice není v téhle instalaci

#### `kontrola_leak() -> int`

> Neuniklo do verzování něco, co v něm být nemá?

#### `kontrola_stara_cesta() -> int`

> Původní cesta výpočtu se přidáním nového pravidla nerozbila.
>
> :raises ChybiPredpoklad: když vyhodnocovací skript není k dispozici

#### class `Kontrola`

> Jedna kontrola.
>
> :param jmeno: identifikátor pro ``--only``
> :param popis: co ověří
> :param fn: funkce bez argumentů vracející 0 (sedí) / 1 (nesedí);
>     výjimka se počítá jako selhání a sadu nepřeruší
> :param sit: chodí na cizí server? (vynechává se s ``--offline``)
> :param blokuje: je její selhání důvod NESÁZET? Zastaralá dokumentace
>     není — a tvrdit to by znamenalo naučit se ta varování přehlížet.

#### `spust(kontroly: list[Kontrola]) -> int`

> Pustí **všechny** kontroly, vytiskne shrnutí a vrátí 0 / 1.
>
> 🔴 **Selhání sadu nepřeruší** — opak `main.py`. Kdo pustí kontroly, chce
> vědět, co všechno je rozbité, ne co se rozbilo první.

#### `main(argv: list[str] | None = None) -> int`

> CLI — viz docstring modulu.
>
> :returns: 0 = všechny kontroly prošly, 1 = aspoň jedna selhala


### `scripts/check_coverage.py`

> Má databáze pro běžící sezónu opravdu všechno? (17. 9. 2026)
>
> ::
>
>     python scripts/check_coverage.py                    # běžící sezóna
>     python scripts/check_coverage.py --season 2025/2026
>     python scripts/check_coverage.py --strict           # exit 1 při díře
>
> Proč to existuje
> ----------------
> Dosavadní kontroly hlídaly, jestli se **výpočet** shoduje
> (`check_production_v1.py`). Nehlídaly, jestli jsou v databázi **všechna data**.
> To je jiná otázka a v tomhle projektu už jednou bolela: starý scraper bral
> seznam zápasů z `l0.bet_course`, takže si vlastní díru zabetonoval a dva
> zápasy z 27. 10. 2024 zůstaly bez kurzů, dokud si toho někdo nevšiml ručně.
>
> 🔴 **Autoritou na to, co MÁ existovat, je NHL API** — ne počet řádků, ne
> „vypadá to plně". Bez nezávislé pravdy se „máme 0 zápasů" nedá odlišit od
> „nic se ještě nehrálo" a od „scraper je rozbitý". Přesně tenhle rozdíl
> u OddsPortalu čtyři měsíce nikdo neviděl: scraper vracel prázdno a tvářil se,
> že je klid.
>
> Co se kontroluje
> ----------------
> ====================== ============================= ==========================
> vrstva                 co                            proti čemu
> ====================== ============================= ==========================
> `l0.game_list`         odehrané zápasy zákl. části   NHL API
> `l0.game_advanced_stats` tytéž zápasy                NHL API
> `l0.goalie_tracker`    tytéž zápasy                  NHL API
> `l1.games_features`    tytéž zápasy                  průnik obou zdrojů L0
> `l0.bet_course_bookmaker` kurzy k odehraným zápasům  `l0.game_list`
> `l0.odds_upcoming`     kurzy na nejbližší hrací den  NHL API (rozpis dne)
> skóre                  shoda řetězce                 NHL API vs `l0.game_list`
> ====================== ============================= ==========================
>
> ⚠️ **Čerstvá díra není totéž co díra.** Zdroje mají různé zpoždění: MoneyPuck
> sype CSV po dávkách, BetExplorer kurzy dokotovává. Chybějící včerejší zápas je
> proto normální stav, chybějící zápas z minulého týdne je chyba. Skript to
> proto rozlišuje a jako problém hlásí **jen díry starší než `--lag` dnů**.
> Bez toho by kontrola svítila červeně pořád a přestalo by se na ni koukat.
>
> ⏳ **Ne každá vrstva blokuje sázení.** Kurzy odehraných zápasů
> (`l0.bet_course_bookmaker`) jsou jen vstupem budoucích backtestů a stahují se
> čtvrtletně, takže díra v nich je v denním provozu očekávaný stav. Hlásí se
> (⏳), ale do exit kódu ``--strict`` se nepočítá — jinak by kontrola zastavila
> každý denní běh zhruba dva dny po startu sezóny, a to kvůli vrstvě, na které
> sázka vůbec nestojí. Tentýž princip jako ``blokuje`` v `check_all.py`.

**Konstanty**

| název | hodnota |
|---|---|
| `PROJECT_ROOT` | `Path(__file__).resolve().parents[1]` |
| `DEFAULT_LAG` | `2` |
| `MAX_VYPIS` | `10` |

#### class `Nalez`

> Výsledek kontroly jedné vrstvy.
>
> ``chybi`` je seznam trojic ``(nhl_game_id, datum, je_cerstve)``.
>
> ``blokuje`` říká, jestli díra v téhle vrstvě znamená **nesázet**. Většina
> vrstev ano — featury i práh λ se počítají z nich. Kurzy odehraných zápasů
> ne: jsou jen vstupem budoucích backtestů a stahují se čtvrtletně, takže
> díra v nich je v denním provozu očekávaný stav. Viz :func:`shrnuti`.

##### `Nalez.stare(self) -> list`

> Chybějící zápasy mimo okno zpoždění — tedy skutečné díry.

##### `Nalez.cerstve(self) -> int`

> Chybějící zápasy UVNITŘ okna zpoždění — normální stav, ne problém.
>
> Zdroje mají různé zpoždění, takže chybějící včerejší zápas je
> očekávaný. Bez tohohle rozlišení by kontrola svítila červeně pořád
> a přestalo by se na ni koukat.

##### `Nalez.diry(self) -> int`

> Počet skutečných děr (mimo okno zpoždění).

##### `Nalez.ok(self) -> bool`

> Je vrstva v pořádku? Čerstvé chybějící zápasy se nepočítají.

#### `_stare_a_cerstve(chybejici: pd.DataFrame, lag_od: date) -> list` *(soukromá)*

> Označí každý chybějící zápas příznakem „je to čerstvé".

#### `nhl_pravda(season_start_year: int) -> pd.DataFrame`

> Dohrané zápasy základní části podle NHL API — 32 dotazů.
>
> Tohle je jediná nezávislá pravda, kterou máme. Počet zápasů se jako
> kontrola použít **nedá**: od 2026/27 jich je 1 344 místo 1 312, a stejně
> by to neřeklo, KTERÝ chybí.

#### `zkontroluj_game_list(engine, pravda: pd.DataFrame, season: str, lag_od: date) -> tuple[Nalez, pd.DataFrame]`

> `l0.game_list` proti NHL API. Vrací i spárování pro další kontroly.

#### `zkontroluj_podle_nhl_id(engine, pravda: pd.DataFrame, season: str, lag_od: date, *, tabulka: str, sloupec: str, jak_dohnat: str, poznamka: str = '') -> Nalez`

> Tabulka klíčovaná NHL ID proti NHL API — prostý rozdíl množin.

#### `zkontroluj_kurzy_historie(engine, paired: pd.DataFrame, season: str, lag_od: date) -> Nalez`

> Kolik odehraných zápasů má v `l0.bet_course_bookmaker` kurzy.
>
> ⏳ **Sázení neblokuje.** Kurzy odehraných zápasů jsou výhradně vstupem
> budoucích backtestů a stahují se čtvrtletně (`python main.py --only
> kurzy-historie`), ne denně. Do 29. 9. 2026 se jejich díra počítala do
> exit kódu ``--strict`` — a protože čtvrtletní dávka z definice zaostává,
> zastavila by kontrola každý denní běh zhruba dva dny po startu sezóny.

#### `zkontroluj_l1(engine, pravda: pd.DataFrame, season: str, lag_od: date, l0_hotovo: set) -> Nalez`

> `l1.games_features` proti tomu, co je v L0 k dispozici.
>
> ⚠️ Měří se proti **průniku obou zdrojů L0**, ne proti NHL API. L1 spojuje
> `game_list` s `game_advanced_stats`, takže na zápas, který má jen jeden
> z nich, featury nasčítat nemůže — a nebyla by to chyba L1.

#### `vrstvy_historie(engine, pravda: pd.DataFrame, season: str, lag_od: date) -> tuple[list[Nalez], pd.DataFrame]`

> Čtyři vrstvy, ze kterých se počítají featury i práh λ.
>
> Sdílí ji `main` (krok `kontrola`, okno zpoždění 2 dny) i
> :func:`uplnost_pred_dnem` (krok `sazky`, bez tolerance), aby obě kontroly
> měřily totéž stejným kódem.
>
> :returns: ``(nálezy, paired)`` — ``paired`` je `l0.game_list` spárovaný
>     s NHL API, pro kontroly kurzů a skóre

#### `uplnost_pred_dnem(engine, season: str, den, *, sched: pd.DataFrame | None = None) -> tuple[list[Nalez], pd.DataFrame]`

> Je v databázi **každý** zápas sezóny odehraný před dnem sázky? (C2)
>
> Tatáž kontrola jako krok `kontrola`, jen bez okna zpoždění: díra je
> každý dohraný zápas **striktně před** ``den``. V přípravě se čerstvá
> díra toleruje, protože se ještě dožene; v den sázky už ne — featury by
> vyšly o zápas pozadu (u back-to-backu ``team_b2b = 0``) a práh λ
> z kratší historie. Nic z toho nespadne, jen se tiše vsadí na jiná čísla.
>
> Navíc se hlídá, že zápas, který se podle rozpisu před ``den`` hrát měl,
> NHL API opravdu vede jako dohraný. Odložený nebo zrušený zápas
> (``schedule_state`` jiný než ``OK``) se jen vypíše — nehrál se, do
> historie nepatří.
>
> :param den: den, na který se sází (datum NHL API, tedy ET)
> :param sched: hotový rozpis sezóny místo 32 dotazů na NHL API (testy)
> :returns: ``(nálezy, pravda)`` — ``pravda`` = dohrané zápasy základní
>     části striktně před ``den``, pro kontrolu historie v paměti

#### `zkontroluj_kurzy_budouci(engine, season: str) -> Nalez`

> Které zápasy nejbližšího hracího dne nemají stažené kurzy?
>
> Rozpis dne z NHL API se s `l0.odds_upcoming` páruje přes
> ``nhl_game_id``, které tam zapisuje `uo.scrape()` z téhož párování.
> Je tedy vidět, **který** zápas kurzy nemá, i s dávkou a začátkem
> v našem čase. Zápas, který už začal, se dohnat nedá — kurzy na něj
> OddsPortal po výkopu nevypisuje.
>
> ⏳ ``blokuje=False``: kurzy se stahují zvlášť (`--only kurzy`, o víkendu
> po dávkách), takže po časné dávce noční zápasy kurzy mít ještě nemají.
> Je to informace, ne díra v datech, ze kterých se sází.
>
> ⚠️ Do 10. 10. 2026 vrstva svítila ✅ **vždy**: počítaly se jen zápasy
> s kurzy a seznam chybějících zůstával prázdný, takže by kontrola mlčela
> i při nule stažených kurzů z celého dne.

#### `zkontroluj_skore(paired: pd.DataFrame) -> Nalez`

> Shoda skóre mezi NHL API a `l0.game_list` — kontrola zadarmo.
>
> Párování ji vynucuje (skóre je v klíči), takže neshoda se projeví jako
> nespárovaný řádek. Vypisuje se zvlášť, protože „zápas chybí" a „zápas má
> jiné skóre" se řeší jinak.

#### `zkontroluj_moneypuck_stari() -> str`

> Je CSV na disku shodné se zdrojem?
>
> ⚠️ **Neměří se stáří proti hodinám, ale proti serveru.** Mimo sezónu
> MoneyPuck nic nevydává, takže tříměsíční soubor je naprosto v pořádku —
> hlásit ho jako problém by kontrolu znevěrohodnilo. Ptáme se proto na
> hlavičku `Last-Modified` (jeden dotaz, žádné stahování).
>
> Právě tohle 4. 9. 2026 selhalo opačně: na disku ležel výtisk o dva měsíce
> STARŠÍ než zdroj a nikdo o tom nevěděl.

#### `vypis(nalezy: list[Nalez], lag: int, *, cerstve: str | None = None) -> None`

> Vytiskne tabulku nálezů: vrstva, kolik mělo být, kolik je, co chybí.
>
> Vrstva, která sázení neblokuje, se při díře značí ⏳ místo 🔴 a místo
> seznamu zápasů dostane jeden řádek — u čtvrtletní dávky kurzů by jinak
> výpis rostl s každým dnem sezóny a přehlušil skutečné díry.
>
> :param lag: okno zpoždění ve dnech, jen do hlavičky výpisu
> :param cerstve: vlastní vysvětlivka ke sloupci „čerstvé" (kontrola
>     v den sázky ho chápe jinak než příprava)

#### `shrnuti(nalezy: list[Nalez], *, strict: bool) -> int`

> Závěrečný verdikt a exit kód.
>
> 🔴 Do exit kódu se počítají **jen vrstvy, které blokují sázení**
> (`Nalez.blokuje`). Díra ve čtvrtletní dávce kurzů odehraných zápasů je
> v denním provozu očekávaná; kdyby se počítala, zastavila by ``--strict``
> — a s ním `main.py` i `check_all.py` — každý běh zhruba dva dny po startu
> sezóny.
>
> Odděleno od :func:`main`, aby šlo rozhodovací pravidlo ověřit bez sítě
> a bez databáze.
>
> :returns: 1, když je ``strict`` a některá blokující vrstva má díru mimo
>     okno zpoždění; jinak 0

#### `main(argv: list[str] | None = None) -> int`

> CLI — viz docstring modulu.
>
> :returns: 0 vždy, pokud není ``--strict``; s ním 1 při díře ve vrstvě,
>     která blokuje sázení (viz :func:`shrnuti`). `main.py` ho volá se
>     ``--strict`` a při nenulovém kódu běh zastaví.


### `scripts/check_no_leak.py`

> Neuniklo do repozitáře něco, co v něm být nemá?
>
> ::
>
>     python scripts/check_no_leak.py            # co by git právě teď commitnul
>     python scripts/check_no_leak.py --all      # i soubory, které git ignoruje
>     python scripts/check_no_leak.py --self-test  # ověří, že kontrola umí zčervenat
>
> 🔴 **Proč to existuje: `.gitignore` je slib, a sliby se tiše rozcházejí.**
> Repozitář je kostra projektu, ne jeho úplná záloha — výběrové pravidlo,
> natrénovaný model a skripty, kterými se k pravidlu došlo, v něm být nesmějí.
> Jenže ignorovaný soubor je **neviditelný**: chybějící řádek v `.gitignore` se
> nijak neprojeví, dokud se něco nezveřejní. A commit je nevratný — co se jednou
> dostane do historie, zůstane v ní i po pozdější opravě.
>
> Proto se to nehlídá disciplínou, ale kontrolou, která se dá pustit.
>
> Co se kontroluje
> ----------------
> ====================  ====================================================
> `soubory`             není sledovaný soubor, který má být privátní?
> `cisla`               nejsou ve sledovaných souborech naměřené výsledky?
> `konstanty`           nejsou v kódu literály výběrového pravidla?
> `proza`               nejsou hodnoty pravidla v docstringu nebo komentáři?
> `cesty`               nejsou v kódu absolutní cesty z vývojářova stroje?
> `vystupy`             nemají notebooky uložené výstupy (data z databáze)?
> `soulad`              odpovídá `PRIVATNI` v `gen_api_docs.py` `.gitignore`?
> ====================  ====================================================
>
> 🔴 **Obsah se čte z INDEXU, ne z disku**, jakmile git existuje a proběhl
> `git add`. Rozdíl je podstatný u notebooků: `nbstripout` je `clean` filtr,
> takže výstupy zůstávají v pracovní kopii a mizí až cestou do commitu.
> Kontrola se ptá na to, co by se doopravdy zveřejnilo.
>
> ⚠️ **Kontrola `cisla` schválně hledá VÝSLEDKY, ne parametry.** Hodnoty jako
> kvantil nebo gólová linie se v kódu legitimně vyskytují na spoustě míst
> (`GOAL_LINES`, meze grafů, testovací data), takže hledat je by znamenalo
> stovky falešných poplachů — a kontrola, která pořád svítí, je kontrola,
> na kterou se přestane koukat. Naměřená čísla jsou naopak nezaměnitelná:
> nikdo nenapíše výsledek ROI s desetinnou čárkou omylem.
>
> 🔴 **Parametry pravidla proto hlídá `proza` podle KONTEXTU, ne podle čísla.**
> Samo číslo linie nebo kvantilu je všude; prozradí ho až věta, která ho
> spojí s tím, k čemu slouží („99% kvantil", „linie 9.5, OVER", „edge > 0,77").
> Do 29. 10. 2026 se hledalo jen přiřazení `NAZEV = hodnota` a takové věty
> v docstrinzích a komentářích notebooku prošly od prvního commitu.
>
> 🔴 **V tomhle souboru nesmí být jediné skutečné číslo** — je ve `VYJIMKY`,
> takže na sebe sám nevidí. Vzory i self-test proto pracují se zjevně
> smyšlenými hodnotami.

**Konstanty**

| název | hodnota |
|---|---|
| `KOREN` | `Path(__file__).resolve().parents[1]` |
| `ZAKAZANE_SOUBORY` | `['CLAUDE.md', 'strategy.yaml', '.env', 'model/**', 'data/**', 'temp_outputs/**', 'docs_and_notes/**', 'inpu…` |
| `ZAKAZANA_CISLA` | `['\\bROI\\s*[+−-]\\s*\\d', '[+−-]\\d+[,.]\\d+\\s*%\\s*(?:ROI\|na sázku)', '\\bCI\\s*=?\\s*\\[[+−-]', '\\bn\\…` |
| `ZAKAZANE_CESTY` | `['/home/[a-z][a-z0-9_-]*/', 'C:\\\\Users\\\\']` |
| `TEXTOVE` | `{'.py', '.ipynb', '.md', '.yaml', '.yml', '.json', '.txt', '.cfg', '.toml'}` |
| `VYJIMKY` | `{'scripts/check_no_leak.py'}` |

#### `_git(*args) -> str | None` *(soukromá)*

> Spustí git; vrátí výstup, nebo None když tu git/repozitář není.

#### `sledovane_soubory(vsechno: bool = False) -> tuple[list[Path], str]`

> Soubory, na které se kontrola dívá, a odkud se vzaly.
>
> Přednostně se ptáme **gitu** — jen on ví, co by se doopravdy commitlo,
> a bere v úvahu celý `.gitignore` včetně vzorů, které by se ručně
> napodobovaly špatně.
>
> Než repozitář vznikne, git neexistuje. Tehdy se prochází strom a použije
> se ``git check-ignore``, když je k dispozici; jinak se kontrolují všechny
> soubory a řekne se to nahlas.

#### `kontrola_soubory(soubory: list[Path]) -> list[str]`

> Není sledovaný soubor, který má zůstat privátní?

#### `_z_indexu(rel: str) -> str | None` *(soukromá)*

> Obsah souboru tak, jak leží v INDEXU — tedy po git filtrech.
>
> 🔴 Tohle není totéž co obsah na disku. `nbstripout` je `clean` filtr:
> výstupy notebooku zůstávají v pracovní kopii a mizí až cestou do indexu.
> Kontrola, která se ptá disku, by tedy hlásila poplach na něčem, co se
> nikdy nedostane do commitu — a naopak by nevšimla ničeho, co by filtr
> do indexu naopak přidal.
>
> Vrací None, když soubor v indexu není (ještě neproběhl `git add`, nebo
> tu git vůbec není); volající pak sáhne na disk.

#### `_text(p: Path) -> str | None` *(soukromá)*

> Obsah textového souboru, nebo None u binárního / nečitelného.
>
> Přednost má verze z indexu, protože kontrola se ptá na to, **co by se
> commitlo**, ne co je na disku. Na disk se sahá, až když soubor v indexu
> není.

#### `_hledej(soubory: list[Path], vzory: list[str], popis: str) -> list[str]` *(soukromá)*

> Najde vzory v textových souborech; vrátí seznam nálezů `soubor:řádek`.

#### `vzory_z_strategy() -> list[str]`

> Literály výběrového pravidla odvozené ze `strategy.yaml`.
>
> 🔴 Odvozují se **z konfigurace, ne ze zapsaného seznamu**. Kdyby se
> pravidlo změnilo a vzory zůstaly, kontrola by hlídala staré hodnoty
> a nové by propustila — tedy přesně ta tichá vada, které má bránit.
>
> Bez `strategy.yaml` se vrátí prázdno: v klonu bez privátní vrstvy není
> co hledat a nemá smysl to hlásit jako závadu.

#### `_pravidlo() -> dict | None` *(soukromá)*

> Sekce `pravidlo` ze `strategy.yaml`, nebo None bez privátní vrstvy.

#### `_cislo(x) -> str` *(soukromá)*

> Číslo tak, jak se píše v textu: tečka i čárka, bez okolních číslic.

#### `vzory_prozy_ze_strategy() -> list[str]`

> Hodnoty pravidla ve větě, která prozradí, k čemu slouží.
>
> Odvozují se ze `strategy.yaml` stejně jako `vzory_z_strategy()` — v tomhle
> souboru tedy žádná skutečná hodnota není. Ukázky v komentářích jsou
> smyšlené.
>
> ⚠️ Mezi slovem „strana" a hodnotou nesmí být uvozovka: ``strana ==
> "over"`` v obecném kódu, který obsluhuje obě strany, nic neprozrazuje.

#### `_ukazky_prozy() -> tuple[list[str], list[str]]` *(soukromá)*

> Věty pro self-test kontroly `proza`, složené za běhu ze `strategy.yaml`.
>
> Vrací (úniky, které musí najít, čistý kód, který najít nesmí). Bez
> `strategy.yaml` dvakrát prázdno — kontrola pak nemá co hledat.

#### `kontrola_vystupy(soubory: list[Path]) -> list[str]`

> Nemají notebooky uložené výstupy?
>
> Výstupy nesou data z databáze a dělají soubory zbytečně velké. Hlídá to
> sice `nbstripout` jako git filtr, ale ten se dá zapomenout nainstalovat —
> a tahle kontrola ho tím pádem zároveň ověřuje.
>
> ⚠️ Ptá se **indexu, ne disku** (viz `_z_indexu`). Notebook, který si
> někdo pustil a nechal v něm výstupy, je naprosto v pořádku, dokud je
> filtr cestou do commitu odstraní. Kontrola, která by na to hlásila
> poplach, by svítila skoro pořád — a přestalo by se na ni koukat.

#### `kontrola_soulad() -> list[str]`

> Odpovídá `PRIVATNI` v `gen_api_docs.py` tomu, co ignoruje `.gitignore`?
>
> Dva seznamy téhož jsou přesně ten druh duplicity, která se tiše rozejde.
> Rozejití by se projevilo až tím, že `docs/API.md` popisuje modul, který
> v repozitáři není — tedy dokumentací, podle které se někdo zařídí.

#### `main(argv: list[str] | None = None) -> int`

> CLI — viz docstring modulu.
>
> :returns: 0 = nic neuniklo, 1 = aspoň jeden nález

#### `_koren(docasny: Path)` *(soukromá)*

> Dočasně přepne kořen projektu — jen pro self-test.
>
> `_hledej()` hlásí cesty relativní ke `KOREN`, takže soubory v dočasném
> adresáři by jinak `relative_to()` neuměl spočítat.

#### `_self_test() -> int` *(soukromá)*

> Podstrčí závadné soubory a ověří, že je kontrola najde.
>
> 🔴 Kontrola, která nikdy nesvítila červeně, ověřená není — tohle je
> tentýž princip, jakým se ověřovalo pokrytí dat i hlídač smíchaných trhů.


### `scripts/check_production_v1.py`

> Počítá produkce v1 totéž co L1, co backtest — a totéž jako `main.py`?
>
> ::
>
>     python scripts/check_production_v1.py
>
> Tři kontroly. Každá hlídá jedno místo, kde se produkce může tiše rozejít
> s tím, na čem se pravidlo měřilo.
>
> **1. Featury.** Produkce si featury počítá sama z L0 (`FeatureBuilder`),
> zatímco model byl natrénovaný na tom, co spočítala L1. Kdyby se to rozešlo,
> dostane model jiné vstupy, než na jakých se učil — a nic to neohlásí. Test
> pustí produkční kód na **historický** den a porovná s `l1.games_features`.
>
> ⚠️ Historická data jsou tu schválně: je to jediné místo, kde existuje
> nezávislá pravda k porovnání. Neznamená to, že produkce má být backtest.
>
> 🔴 U sady K4 je to důležitější než u S0, protože přibyly featury s **oknem 10**
> (tým musí mít odehráno 10 zápasů, ne 5) a **součin** dvou featur, který se
> nikde neskládá ze sloupce — produkce ho musí dopočítat.
>
> **2. Práh λ.** Backtest počítá práh pro každý herní den
> (`bt.lambda_day_threshold()`), produkce jedno číslo pro jeden den
> (`bt.lambda_threshold_at()`). Musí to být tatáž hodnota, jinak produkce sází
> na jiné zápasy než ty, na kterých se měřilo. Je to přesně ten mechanismus
> jako useknuté `poisson.pmf`, jen na jiném místě.
>
> **3. Notebook nesmí obsahovat logiku.** (Přibylo 17. 9. 2026.) Tvrzení
> „notebook a `main.py` jsou 1:1" platí jen tehdy, když notebook **nic
> nepočítá** — jen volá `scripts/pipeline/l2_production.py`. Kdyby si někdo
> do buňky napsal vlastní výpočet, obě cesty by se rozešly a předchozí dvě
> kontroly by to nezachytily, protože obě testují modul, ne notebook.
> Tenhle test proto rozebere notebook a ověří, že v něm není ani jedna
> definice funkce, cyklus nebo výpočet mimo volání `run.…`.

**Konstanty**

| název | hodnota |
|---|---|
| `PROJECT_ROOT` | `Path(__file__).resolve().parents[1]` |
| `PROTOTYPY` | `PROJECT_ROOT / 'scripts' / 'prototypes'` |
| `PIPELINE_NOTEBOOKS` | `['L0_Scrapping_list_of_games', 'L0_moneypuck_data', 'L0_goalies_nhl_api', 'L0_Scrapping_bet_course', 'L1_tr…` |
| `NOTEBOOK` | `PROTOTYPY / 'v1_L2_production_prediction.ipynb'` |
| `REF_SEASON` | `'2025/2026'` |
| `N_SAMPLE` | `60` |
| `ZAKAZANE_UZLY` | `(ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.For, ast.AsyncFor, ast.While, ast.If, ast.Try, as…` |

#### `historicky_run(season: str = REF_SEASON) -> DayRun`

> `DayRun` pro historickou sezónu — bez `input.json`, bez kurzů.

#### `check_features(run: DayRun) -> int`

> Produkční `FeatureBuilder.row()` proti `l1.games_features`.

#### `check_threshold(run: DayRun) -> int`

> Produkční tvar prahu proti backtestovému, den po dni.

#### `check_notebook_thin() -> int`

> Notebooky denního běhu smějí volat, ne počítat.
>
> Bez téhle kontroly je „notebook a main.py jsou 1:1" jen tvrzení: stačí,
> aby si někdo do buňky rozepsal výpočet, a obě cesty se tiše rozejdou.
> Předchozí dvě kontroly by to nezachytily — testují modul, ne notebook.

#### `main(argv: list[str] | None = None) -> int`

> :returns: 0 = sedí, 1 = produkce se rozchází (pro `scripts/check_all.py`)


### `scripts/gen_api_docs.py`

> Vygeneruje `docs/API.md` z kódu — každý modul, každá funkce, každá třída.
>
> ::
>
>     python scripts/gen_api_docs.py            # přepíše docs/API.md
>     python scripts/gen_api_docs.py --check    # exit 1, když je soubor zastaralý
>     python scripts/gen_api_docs.py --stdout   # jen vypsat
>
> 🔴 **Referenční dokumentace se NEPÍŠE ručně.** Ruční kopie docstringů je přesně
> ten druh duplicity, který se v tomhle projektu už třikrát tiše rozešel
> (wide→long v L1 i v produkci, výběrová pravidla ve dvou noteboocích, useknuté
> `poisson.pmf`). U dokumentace je to zákeřnější než u kódu: rozpor nic nespustí,
> jen se podle něj někdo zařídí. Zdrojem pravdy je tedy **docstring vedle
> funkce** a tenhle skript ho jen posbírá.
>
> ⚠️ **Čte se přes `ast`, nikoli importem.** Import by spustil moduly (a s nimi
> připojení k databázi, `sys.path.insert`, stahování), takže by dokumentace
> nešla vygenerovat bez běžící DB. `ast` čte soubor jako text.
>
> ⚠️ Aktuálnost hlídá `scripts/check_all.py` (kontrola `dokumentace`), která
> volá tenhle skript s ``--check``. Bez toho by soubor zastaral první změnou
> signatury a nikdo by si toho nevšiml.
>
> Co se do výstupu nedostane
> --------------------------
> * `__init__.py` bez obsahu a `setup.py`
> * `temp_outputs/` (zálohy, ne kód)
> * `provoz/` (lokální provozní manuál a pomocné skripty mimo git)
> * notebooky — ty jsou tenké volající, logika je v modulech

**Konstanty**

| název | hodnota |
|---|---|
| `KOREN` | `pathlib.Path(__file__).resolve().parent.parent` |
| `CIL` | `KOREN / 'docs' / 'API.md'` |
| `VYNECHAT` | `{'.venv', '__pycache__', 'temp_outputs', '.git', '.ipynb_checkpoints', 'provoz', 'tests'}` |
| `VYNECHAT_SOUBORY` | `{'setup.py'}` |
| `PRIVATNI` | `{'scripts/variant_a.py', 'scripts/evaluate_model.py', 'scripts/export_variant_a_bets.py', 'scripts/staking.…` |
| `SKUPINY` | `[('main.py', 'Vstupní bod denního běhu'), ('scripts/pipeline/', 'Produkční pipeline (`scripts/pipeline/`)')…` |

#### `soubory() -> list[pathlib.Path]`

> Všechny .py soubory projektu, které mají smysl dokumentovat.

#### `skupina(rel: str) -> str`

> Do které sekce soubor patří (první trefený prefix ze `SKUPINY`).

#### `podpis(uzel) -> str`

> Signatura funkce jako text, včetně výchozích hodnot a návratového typu.
>
> ⚠️ Skládá se z AST, ne z `inspect` — modul se kvůli dokumentaci nespouští.

#### `odsad(text: str) -> str`

> Docstring jako blok citace, aby se neslil s okolním textem.

#### `konstanty(strom: ast.Module) -> list[tuple[str, str]]`

> Veřejné konstanty modulu (VELKÁ_PÍSMENA) i s hodnotou.

#### `modul_md(p: pathlib.Path) -> str`

> Markdown pro jeden modul.

#### `vygeneruj() -> str`

> Celý `docs/API.md` jako text.

#### `zkontroluj_architekturu() -> list[str]`

> Odkazuje `docs/ARCHITECTURE.md` jen na věci, které v kódu existují?
>
> Architektura se na rozdíl od `API.md` **píše ručně** — popisuje tok dat
> a rozhodnutí, což z kódu vygenerovat nejde. Tím pádem může zastarat, a to
> nejtišeji při přejmenování funkce: text dál zní rozumně, jen popisuje něco,
> co už neexistuje.
>
> Kontroluje se to, co jde ověřit mechanicky: každá zmíněná cesta k modulu
> a každé `modul.funkce()` nebo `Trida.metoda()`. Tvrzení o tom, **jak** data
> tečou, kontrolovat neumí — ta hlídá `scripts/check_all.py` jako celek.
>
> :returns: seznam nálezů (prázdný = v pořádku)

#### `jmena_v_kodu() -> set[str]`

> Jména všech funkcí, metod a tříd v projektu — pro kontrolu odkazů.

#### `main(argv: list[str] | None = None) -> int`

> CLI — viz docstring modulu.
>
> :returns: 0 = zapsáno / aktuální; 1 = (jen s ``--check``) soubor je
>     zastaralý nebo chybí


### `scripts/gen_schema.py`

> Vygeneruje `scripts/migrations/schema.sql` z běžící databáze — DDL všech tabulek.
>
> ::
>
>     python scripts/gen_schema.py            # přepíše scripts/migrations/schema.sql
>     python scripts/gen_schema.py --check    # exit 1, když se soubor a databáze rozešly
>     python scripts/gen_schema.py --stdout   # jen vypsat
>
> Proč soubor existuje
> --------------------
> Šest z devíti tabulek vzniklo v prototypech a migrace `0001`–`0004` je
> nezaložily, jen upravovaly. Klon namířený na prázdný Postgres proto končil
> na ``relation "l0.game_list" does not exist``. Tenhle soubor je **dnešní
> stav** schémat `l0`, `l1` a `l2` a postaví je od nuly::
>
>     createdb nhl_betting_project
>     psql -v ON_ERROR_STOP=1 --single-transaction -d nhl_betting_project \
>          -f scripts/migrations/schema.sql
>
> Migrace zůstávají jako historie pro databázi, která vznikla před nimi. Na
> databázi postavenou z tohohle souboru se **nespouštějí** — co dělají, už
> v něm je.
>
> 🔴 **Soubor se NEPÍŠE ručně.** Je to druhá kopie schématu vedle databáze
> a dvě kopie se rozejdou (`docs/METHOD.md`, bod 7). Zdrojem pravdy je
> databáze a tenhle skript ji jen opíše přes ``pg_dump --schema-only``.
> Aktuálnost hlídá `scripts/check_all.py` (kontrola `schema`), která volá
> skript s ``--check``. Po nové migraci tedy: migrace →
> ``python scripts/gen_schema.py`` → commit obojího.
>
> Co se do souboru nedostane
> --------------------------
> * `l0.bet_course` — nahrazená tabulkou `l0.bet_course_bookmaker`, nic z ní
>   nečte; v databázi leží jen jako záloha
> * vlastník a práva (``--no-owner --no-privileges``) — patří instalaci,
>   ne schématu
> * data
> * řádky, které se mění dump od dumpu i beze změny schématu: komentáře
>   pg_dump (hlavička s verzí), náhodný klíč ``\restrict`` a nastavení
>   relace ``SET``. Bez toho by kontrola zčervenala po povýšení pg_dump nebo
>   při každém dumpu, ne po změně schématu.
>
> ⚠️ Potřebuje ``pg_dump`` na ``PATH`` v hlavní verzi aspoň takové jako server.
> Přihlašovací údaje bere z `.env` přes `config.get_conn_string()` — heslo
> předává proměnnou prostředí, ne na příkazové řádce, kde by bylo vidět ve
> výpisu procesů. Proměnná ``DATABASE_URL`` v prostředí má přednost před
> `.env`, takže jde skript dočasně namířit na jinou databázi.

**Konstanty**

| název | hodnota |
|---|---|
| `KOREN` | `pathlib.Path(__file__).resolve().parent.parent` |
| `CIL` | `KOREN / 'scripts' / 'migrations' / 'schema.sql'` |
| `SCHEMATA` | `('l0', 'l1', 'l2')` |
| `VYNECHAT_TABULKY` | `('l0.bet_course',)` |
| `HLAVICKA` | `'-- Database schema of the project: all tables in l0, l1 and l2 as they are now.\n--\n-- GENERATED by scrip…` |
| `_SUM` | `re.compile('^(--\|SET \|SELECT pg_catalog\\.set_config\\(\|\\\\(un)?restrict )')` |

#### class `ChybiPgDump(RuntimeError)`

> ``pg_dump`` není na ``PATH`` — schéma se nedá z databáze vytáhnout.

#### `_pripojeni() -> tuple[str, dict[str, str]]` *(soukromá)*

> Adresa databáze pro libpq a prostředí s heslem.
>
> :returns: ``(uri bez hesla, os.environ doplněné o PGPASSWORD)``

#### `dump() -> str`

> Surový ``pg_dump --schema-only`` schémat projektu.
>
> :raises ChybiPgDump: když ``pg_dump`` není na ``PATH``
> :raises RuntimeError: když pg_dump skončí chybou (nedostupná databáze,
>     starší pg_dump než server …)

#### `normalizuj(surovy: str) -> str`

> Z dumpu nechá jen příkazy, které schéma staví, a předřadí hlavičku.
>
> Vyhodí řádky podle `_SUM` a slije prázdné řádky po jednom. Na nic
> jiného nesahá — pořadí objektů i sloupců je pg_dumpu.

#### `vygeneruj() -> str`

> Obsah `scripts/migrations/schema.sql` podle běžící databáze.

#### `main(argv: list[str] | None = None) -> int`

> CLI — viz docstring modulu.
>
> :returns: 0 = zapsáno / aktuální; 1 = (jen s ``--check``) soubor se
>     rozešel s databází nebo chybí; 2 = ``pg_dump`` chybí


### `scripts/scrape_bookmaker_odds.py`

> Stáhne O/U kurzy po sázkovkách z BetExploreru a uloží do `l0.bet_course_bookmaker`.
>
> Vlastní práce se zdrojem je v `scripts.utils.betexplorer` — tenhle skript je jen
> obal pro příkazovou řádku a cron. Notebook `L0_Scrapping_bet_course` volá tytéž
> funkce, aby se ruční a automatický běh nemohly rozejít.
>
> Režimy
> ------
> ``--incremental`` (výchozí)
>     Stáhne jen zápasy, které v databázi ještě nejsou, plus zápasy odehrané
>     během posledních ``scrape.days_back`` dnů. To je režim pro denní provoz —
>     při ~7,3 zápasu denně jde o ~15 dotazů, tedy asi 10 sekund.
>
> ``--full``
>     Celá sezóna, 1 312 dotazů, ~23 minut. Pro jednorázový backfill archivní
>     sezóny. Nepouštět opakovaně: zápas, který už v databázi je a je starší než
>     okno, se svoje kurzy už nezmění, takže je to čistá zátěž pro zdroj.
>
> Parametry (``goal_lines``, ``days_back``, ``delay_s``, ``tries``) se berou
> z `config.yaml`, sekce ``scrape``.
>
> Příklady
> --------
> ::
>
>     python scripts/scrape_bookmaker_odds.py 2026/2027                  # denní běh
>     python scripts/scrape_bookmaker_odds.py 2023/2024 --full           # backfill
>     python scripts/scrape_bookmaker_odds.py 2026/2027 --dry-run        # jen výpis
>     python scripts/scrape_bookmaker_odds.py 2023/2024 --full --csv out.csv

**Konstanty**

| název | hodnota |
|---|---|
| `TABLE` | `'bet_course_bookmaker'` |
| `SCHEMA` | `'l0'` |
| `PRIMARY_KEY` | `['betexplorer_match_id', 'goal_line', 'bookmaker']` |

#### `report_changes(engine, fresh: pd.DataFrame) -> None`

> Vypíše, kolik kurzů se oproti databázi **skutečně** změnilo.
>
> Tohle je měřicí bod, ne kosmetika. Okno ``days_back`` existuje na základě
> domněnky, že sázkovky kurzy po zápase ještě dokotovávají — a nikdo zatím
> neověřil, jestli je to pravda. Když se po měsíci provozu ukáže, že počet
> změn je trvale nula, dá se okno v `config.yaml` snížit na 1 nebo 0
> a bude to podložené měřením místo odhadu.

#### `check_mixed_markets(fresh: pd.DataFrame) -> None`

> Nekotuje některá sázkovka jiný trh než ostatní?
>
> Tohle je pojistka, která vznikla až po škodě. Betano.cz v sezóně 2023/24
> kotovalo O/U **včetně prodloužení**, zatímco ostatní tři základní hrací
> dobu — a protože `bt.best_odds()` bere maximum na každé straně zvlášť,
> míchal se over z jednoho trhu a under z druhého. Backtest z toho udělal
> edge, který neexistuje: bez vyřazení vycházelo kritérium go/no-go
> **falešně splněné**. Přitom to bylo poznat zadarmo — velká část nejlepších
> kurzů měla overround pod 1, tedy bezrizikovou arbitráž, jaká neexistuje.
>
> Kontroluje se hned po stažení, ne až při vyhodnocení, aby se na to přišlo
> ve chvíli, kdy je jasné, odkud data přišla.

#### `main() -> None`

> CLI — viz docstring modulu.


---

*Vygenerováno `scripts/gen_api_docs.py` z docstringů v kódu.*
