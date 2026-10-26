# NHL Over/Under — model a produkční pipeline

> **In English.** A data pipeline and statistical model for NHL over/under
> (total goals) betting markets. Five data sources feed a layered PostgreSQL
> warehouse (L0 raw → L1 features → L2 model); a Poisson GLM predicts expected
> goals per team, converts them to fair odds and compares them against
> bookmaker prices. The repository contains the **machine**, not the strategy:
> the selection rule, the trained model and the research that produced them are
> deliberately not part of it (see *Co v repozitáři záměrně není*). Everything
> is documented in Czech; [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) has
> diagrams that read without the language.

---

## Co to je

Hledání value bets na počet gólů v zápasech NHL. Data se sbírají z pěti zdrojů,
ukládají do PostgreSQL ve třech vrstvách, model z nich odhadne očekávané góly
obou týmů, sečte je na `λ_total`, převede na férové kurzy a porovná s nabídkou
sázkovek. Co projde výběrovým pravidlem, se zapíše jako doporučená sázka —
a některý z dalších běhů ji sám vyhodnotí.

**Není to hotový výdělek.** Je to experiment s ohraničenou cenou a předem
známou dobou splatnosti; k tomu patří i kód, který měří, jestli se výsledek
ještě vejde do toho, co se čekalo.

## Vrstvy

| vrstva | co v ní je | modul |
|---|---|---|
| **L0** | surová data, věrné zrcadlo zdrojů — výsledky, kurzy po sázkovkách, pokročilé statistiky, brankáři | [`scripts/pipeline/l0.py`](scripts/pipeline/l0.py) |
| **L1** | featury na úrovni tým–zápas: rolling okna, únava, cestování, kvalita brankáře | [`scripts/pipeline/l1_features.py`](scripts/pipeline/l1_features.py) |
| **L2** | Poisson GLM → `λ_total` → férové kurzy → edge → výběr sázek → evidence a vyhodnocení | [`scripts/pipeline/l2_production.py`](scripts/pipeline/l2_production.py) |

Celý tok od zdrojů k sázkovému lístku, včetně diagramů a invariantů, je
v [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). Referenční popis každé funkce
je v [`docs/API.md`](docs/API.md) — 🔴 **generovaný z docstringů, needitovat ručně.**

## Spuštění
Předpokládá běžící PostgreSQL a nainstalované Chromium + chromedriver téže hlavní verze.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
pip install -e .                  # ať `import scripts.…` funguje i v noteboocích

cp .env.example .env              # přístup k databázi
cp strategy.example.yaml strategy.yaml   # výběrové pravidlo (viz níž)
createdb nhl_betting_project      # prázdná databáze a schéma (viz níž)
psql -v ON_ERROR_STOP=1 --single-transaction -d nhl_betting_project \
     -f scripts/migrations/schema.sql

python main.py vse --dry-run      # jen vypíše pořadí kroků
python main.py --only kurzy       # kurzy nejbližšího hracího dne — první, nevratné
python main.py priprava           # sběr dat, kontrola úplnosti, šablona vstupu
#   ↑ tady se ručně doplní startující brankáři do input/input.json
python main.py sazky              # predikce + sázkový lístek
```

Denní běh je **krok `kurzy`, fáze `priprava` (osm kroků) a fáze `sazky`**.
Kurzy jdou první a samostatně, protože jako jediná data se zpětně stáhnout
nedají. Mezi přípravou a sázkami je nutný ruční zásah: startující brankáři
nejsou před zápasem v žádném API a skládají se z konsenzu několika zdrojů.
Chybějící brankář je **tvrdá chyba**, ne tichá výchozí hodnota — jinak by
featura vyšla stejně u všech zápasů a nic by to neohlásilo.

O víkendech, kdy část zápasů začíná odpoledne a zbytek v noci, se hrací den
dělí na dvě dávky (`--davka casne | nocni`), aby se brankáři nočních zápasů
nemuseli hádat půl dne dopředu. Podrobně v
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), kapitola 7.

## Kontroly

```bash
pip install -r requirements-dev.txt     # navíc pytest
python scripts/check_all.py             # všechno najednou, jeden exit kód
python scripts/check_all.py --offline   # bez kontrol chodících na síť
python -m pytest                        # jen unit testy (tests/)
python scripts/check_no_leak.py         # neuniklo do repa něco privátního?
```

🔴 **Při selhání se sada nepřeruší** — opak `main.py`. Kdo pustí kontroly, chce
vědět, co všechno je rozbité, ne co se rozbilo první.

Většina kontrol nejsou jednotkové testy. Ověřují **shodu mezi cestami, které
se nesmějí rozejít**: že produkce počítá featury přesně jako historická vrstva,
že produkční práh odpovídá backtestovému, že notebooky logiku jen volají,
a že dokumentace i schéma databáze odpovídají kódu. Jsou to místa, kde se
v tomhle projektu opravdu něco tiše rozešlo — víc v
[`docs/METHOD.md`](docs/METHOD.md).

Jednotkové testy v [`tests/`](tests) hlídají čisté funkce, na kterých stojí
sázka i její vyhodnocení: skóre po 60 minutách, hlavičky dnů ze zdroje kurzů,
pravděpodobnosti gólů, de-vig, nejlepší kurz, práh λ bez úniku informace,
dávky hracího dne. Běží na vymyšlených vstupech, bez databáze a bez pravidla,
a každý byl ověřený i na podstrčené vadě. Jsou součástí `check_all.py`
(kontrola `testy`, blokuje).

**Na GitHubu** se při každém pushi pustí `check_all.py --offline` v čistém
klonu ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) — tentýž
příkaz jako lokálně.

## Co v repozitáři záměrně není

Repozitář je **kostra projektu, ne jeho úplná záloha.**

| co chybí | proč |
|---|---|
| **výběrové pravidlo** — konkrétní hodnoty v `strategy.yaml` | je to jediná část, která je sama o sobě obchodním rozhodnutím |
| **natrénovaný model** (`model/`) | generuje ho kód z dat; do verzování nepatří |
| **data** (`data/`, dumpy databáze) | znovu stažitelné, a jeden soubor má přes limit GitHubu |
| **výzkum** — hledání featur, volba velikosti sázky, diagnostiky | popisuje, *jak* se k pravidlu došlo |

**Co z toho plyne:** klon se nainstaluje a kontroly doběhnou, ale ty, které
potřebují databázi, model nebo pravidlo, se **přeskočí** jako ⏭️ — ne selžou.
S vlastní databází spočítá klon predikce λ, ale **nesestaví sázku**: zastaví
se na kroku výběru s hláškou, že chybí `strategy.yaml`. Je to záměr, ne
nedodělek.

### Databázové schéma

Prázdnou databázi postaví
[`scripts/migrations/schema.sql`](scripts/migrations/schema.sql) — DDL všech
devíti tabulek ve schématech `l0`, `l1` a `l2` v dnešním stavu:

```bash
createdb nhl_betting_project
psql -v ON_ERROR_STOP=1 --single-transaction -d nhl_betting_project \
     -f scripts/migrations/schema.sql
```

Soubor se **nepíše ručně** — generuje ho z běžící databáze
[`scripts/gen_schema.py`](scripts/gen_schema.py) (`pg_dump --schema-only`)
a kontrola `schema` v `check_all.py` hlídá, že se s databází nerozešel.
Migrace `0001`–`0004` jsou historie pro databázi, která vznikla před nimi
(šest tabulek se zakládalo v prototypech); na databázi postavené ze
`schema.sql` se nespouštějí. `upsert_dataframe_to_postgres()` tabulky sám
nezakládá — dělá `INSERT`, ne `CREATE`.

Tvar pravidla je popsaný v [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
a šablona konfigurace v [`strategy.example.yaml`](strategy.example.yaml) —
chybí jen hodnoty.

## Scraping

Čtyři z pěti zdrojů se stahují. Projekt k tomu má doloženou rozvahu:
změřený `robots.txt` obou komerčních zdrojů, respektované zakázané cesty,
prodlevy, podmíněné stahování a pojistky proti zbytečné zátěži.
Podrobně v [`docs/SCRAPING.md`](docs/SCRAPING.md).

⚠️ **Nízké riziko je dané objemem a tempem, ne neviditelností** — a modul se
za nikoho jiného nevydává.

## Prostředí

| | |
|---|---|
| Python | 3.11 |
| databáze | PostgreSQL |
| prohlížeč | Chromium + chromedriver (headless, jen pro jeden ze zdrojů) |

Přihlašovací údaje se **nikdy nepíšou do kódu** — čtou se z `.env`
přes [`scripts/utils/config.py`](scripts/utils/config.py).
Parametry běhu (linie, okna, prodlevy) jsou v [`config.yaml`](config.yaml)
a ten **ve verzování je**: každé číslo v něm mění výsledky, takže jeho změna
má být vidět v diffu.
