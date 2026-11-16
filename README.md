# NHL Totals Model

[![checks](https://github.com/Mlnys/nhl-totals-model/actions/workflows/ci.yml/badge.svg)](https://github.com/Mlnys/nhl-totals-model/actions/workflows/ci.yml)

An end-to-end data project: a layered PostgreSQL warehouse, a Poisson model
and a daily production pipeline that look for value bets on **total goals in
NHL games** (over/under, settled on the 60-minute result). It has been in
production since the opening night of the 2026/27 season.

> **This repository holds the machine, not the strategy.** The concrete
> selection rule, the trained model and the research behind them are
> deliberately left out — see [What is deliberately not
> here](#what-is-deliberately-not-here). Code comments, the CLI and the
> documents in [`docs/`](docs) are in Czech; this README is the English entry
> point, and the diagrams in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
> are readable without knowing Czech.

## Project in numbers

| | |
|---|---|
| **In production** | since the opening night of the 2026/27 season (29 Sep 2026) |
| **History** | five complete regular seasons, 2021/22–2025/26 (6,560 games), plus the current season as it is played |
| **Odds** | ~139,000 historical odds rows for those five seasons (up to 4 bookmakers × 6 goal lines), plus pre-match odds captured live on game days — stored append-only, because they can never be fetched later |
| **Warehouse** | 5 sources → 3 layers → 9 tables; 80+ columns per game in the feature layer |
| **Code** | 12,000+ lines of Python |
| **Quality** | 60+ unit tests and 10 consistency checks, run by CI on every push |

## What it does

Every game day, in this order:

1. **Odds first.** Download over/under odds for the day's games from every
   bookmaker. It is the only data that can never be fetched later, so it runs
   first and on its own.
2. **Prepare.** Pull results, advanced stats and goalie appearances, rebuild
   the feature layer, settle earlier bets, check the bankroll drawdown, verify
   that no game of the season is missing, and generate the day's input file.
3. **Starting goalies** are added manually. No source confirms them with
   certainty before the game, so the input is a consensus of several sites —
   and a missing goalie stops the run instead of falling back to a silent
   default.
4. **Bets.** Build features for the day's games, predict expected goals for
   each team (λ), turn them into fair odds on every goal line and compare
   those with the best available price. The selection rule picks at most one
   bet per game and writes it to the bet log; a later run settles it.

On weekends and holidays, some games start in the European afternoon and the
rest at night. The game day is then run in two batches, so that the starting
goalies for the night games do not have to be guessed half a day in advance.

**It is not a proven money-maker.** It is an experiment with a bounded cost and
a known horizon, and part of the code measures whether live results still fall
within what the backtest led to expect.

## How it works

```mermaid
flowchart LR
    subgraph SRC["Sources"]
        NHL["NHL API<br/>schedule, scores, goalies"]
        MP["MoneyPuck.com<br/>xG, shot metrics"]
        BX["BetExplorer<br/>historical odds,<br/>fallback pre-match odds"]
        OP["OddsPortal<br/>pre-match odds"]
    end

    subgraph DB["PostgreSQL"]
        L0[("L0 raw<br/>mirror of each source")]
        L1[("L1 features<br/>one row per game")]
        L2[("L2 predictions<br/>and bet log")]
    end

    GK["Starting goalies<br/>manual input"]
    M["Poisson GLM<br/>expected goals λ"]
    E["fair odds vs<br/>best price = edge"]
    R{"selection rule<br/>(private)"}
    T["bet slip"]

    NHL & MP & BX & OP --> L0
    L0 --> L1
    L1 --> M
    GK --> M
    M --> E
    L0 -->|"today's odds"| E
    E --> R
    R --> T
    R --> L2
    L1 -->|"60-minute result"| L2
```

| layer | what it holds | module |
|---|---|---|
| **L0** | raw data, a faithful mirror of each source with its own keys — results, odds per bookmaker, advanced stats, goalies, arena distances | [`scripts/pipeline/l0.py`](scripts/pipeline/l0.py) |
| **L1** | one row per game: goals and expected goals over the last 5 and 10 games, shot metrics (Corsi, Fenwick, high-danger shots), rest and back-to-backs, travel, goalie form | [`scripts/pipeline/l1_features.py`](scripts/pipeline/l1_features.py) |
| **L2** | Poisson GLM → λ → fair odds → edge → bet selection → bet log and settlement | [`scripts/pipeline/l2_production.py`](scripts/pipeline/l2_production.py) |

The full flow with every table, key and invariant is in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md); every function is described in
[`docs/API.md`](docs/API.md), which is generated from docstrings.

## Data sources

| source | what it provides | how it is obtained |
|---|---|---|
| [NHL API](https://api-web.nhle.com) | regular-season games, dates, scores, goalie boxscores | public JSON API |
| [MoneyPuck.com](https://moneypuck.com) | advanced team stats per game — expected goals, Corsi, Fenwick, high-danger shots | the game-level data file offered for download on their data page, fetched only when it has changed |
| [BetExplorer](https://www.betexplorer.com) | match ids, historical odds per bookmaker, and a fallback for pre-match odds | public pages, within `robots.txt` |
| [OddsPortal](https://www.oddsportal.com) | pre-match odds per bookmaker (primary source) | headless browser, on game days only |
| arena coordinates + [geopy](https://geopy.readthedocs.io) | travel distances between arenas | computed once |

**Advanced statistics are provided by [MoneyPuck.com](https://moneypuck.com).**
The repository itself contains no data from any source — only the code that
downloads it.

Each web source has a documented assessment: measured `robots.txt` of both
odds sites, forbidden paths respected, delays, conditional downloads and
safeguards against needless load — see [`docs/SCRAPING.md`](docs/SCRAPING.md).
The low risk comes from volume and pace, not from being invisible.

## Key parts of the project

**Warehouse.** L0 mirrors each source with its own keys, L1 holds one row of
features per game, L2 holds predictions and the bet log. Loads are idempotent
upserts; the table of live odds is append-only, because its history cannot be
fetched again.

**Source matching.** Each source has its own game id, team naming and time
zone. Games are paired by teams and exact score, with a date shift of 0 or +1
day; an ambiguous pair is an error, never a guess. The game day is always the
NHL's (Eastern time), never the date a source displays.

**Features.** Rolling features use only games played before the one being
predicted, and the threshold the selection rule applies on a given day is
computed only from previous days of the same season — the same way in the
backtest and in production.

**Shared calculations.** Training, backtest and production import the same
functions (for example [`scripts/utils/betting.py`](scripts/utils/betting.py));
notebooks only call modules. A check recomputes production features and
thresholds from the historical layer and compares them row by row.

**Checks before betting.** The history must be complete before a betting day,
a step that downloads nothing fails instead of reporting success, and odds of
two different markets (60 minutes vs. including overtime) must never mix. See
[Checks and CI](#checks-and-ci).

**Evaluation.** Walk-forward backtests, bootstrap confidence intervals
clustered by game, progress measured by log-loss against the de-vigged market
rather than by backtest profit, and new hypotheses pre-registered before they
are tested — see [`docs/METHOD.md`](docs/METHOD.md).

## What is deliberately not here

The repository is **the skeleton of the project, not its complete backup.**

| missing | why |
|---|---|
| **the selection rule** — the values in `strategy.yaml` | it is the one part that is a business decision in itself |
| **the trained model** (`model/`) | generated by code from data; it does not belong in version control |
| **data** (`data/`, database dumps) | can be downloaded again, and one file exceeds GitHub's limit |
| **research** — feature search, stake sizing, diagnostics | it describes *how* the rule was reached |

**What follows from that:** a clone installs and the checks run, but those that
need the database, the model or the rule are **skipped** (⏭️), not failed. With
its own database a clone computes λ predictions but **does not build a bet** —
it stops at the selection step, saying that `strategy.yaml` is missing. That is
by design. The shape of the rule is described in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and its configuration template
is [`strategy.example.yaml`](strategy.example.yaml) — only the values are
missing.

## Running it

Requires a running PostgreSQL, and Chromium with chromedriver of the same major
version.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
pip install -e .                         # so that `import scripts.…` works in notebooks too

cp .env.example .env                     # database credentials
cp strategy.example.yaml strategy.yaml   # selection rule (placeholders)
createdb nhl_betting_project             # empty database with the full schema
psql -v ON_ERROR_STOP=1 --single-transaction -d nhl_betting_project \
     -f scripts/migrations/schema.sql

python main.py vse --dry-run             # only print the order of steps
python main.py --only kurzy              # odds for the next game day — first, irreversible
python main.py priprava                  # data collection, completeness check, input file
#   ↑ starting goalies are added to input/input.json manually here
python main.py sazky                     # predictions + bet slip
```

The CLI speaks Czech: `kurzy` = odds, `priprava` = preparation (eight steps),
`sazky` = bets, `vse` = everything, `--davka casne | nocni` = early / night
batch.

**Database schema.** [`scripts/migrations/schema.sql`](scripts/migrations/schema.sql)
builds all nine tables in the `l0`, `l1` and `l2` schemas as they are today. It
is **not written by hand**: [`scripts/gen_schema.py`](scripts/gen_schema.py)
generates it from the running database (`pg_dump --schema-only`), and the
`schema` check makes sure the two have not drifted apart. Migrations
`0001`–`0004` are history for the database that predates them; they are not
run on a database built from `schema.sql`.

Credentials are **never in code** — they are read from `.env` through
[`scripts/utils/config.py`](scripts/utils/config.py). Run parameters (goal
lines, windows, delays) live in [`config.yaml`](config.yaml), which **is**
version-controlled: every number in it changes results, so a change has to
show up in the diff.

## Checks and CI

```bash
pip install -r requirements-dev.txt     # adds pytest
python scripts/check_all.py             # everything at once, one exit code
python scripts/check_all.py --offline   # without checks that need the network
python -m pytest                        # unit tests only
```

The suite **does not stop at the first failure** — the opposite of `main.py`.
Whoever runs the checks wants to know everything that is broken, not just what
broke first. A failing blocking check means: do not bet today.

| check | what it guards | in a clean clone |
|---|---|---|
| `konfigurace` | every `config.yaml` key the code asks for exists | ✅ |
| `testy` | unit tests of the pure functions in [`tests/`](tests) | ✅ |
| `dokumentace` | `docs/API.md` matches the docstrings | ✅ |
| `leak` | nothing private has reached the git index | ✅ |
| `trhy` | odds never mix two different markets | ⏭️ needs the database |
| `schema` | `schema.sql` matches the database | ⏭️ needs the database |
| `produkce` | production features = historical layer, production threshold = backtest, notebooks stay thin | ⏭️ needs the database and model |
| `pravidlo` | the rule reproduces its recorded result and matches `betting.py` | ⏭️ private layer |
| `stara-cesta` | the original calculation path still works | ⏭️ private layer |
| `pokryti` | no game of the season is missing, against the NHL API | not run offline |

Most of these are not unit tests. They check **agreement between paths that
must not drift apart** — production against the historical layer, the
production threshold against the backtest, documentation and schema against
the code. Those are exactly the places where something in this project once
drifted silently.

The unit tests cover the pure functions that a bet and its settlement rest on:
the 60-minute score, date headers from both odds sites, reading odds from the
page, the switch to the fallback odds source, goal probabilities, de-vigging,
best price, the leakage-free threshold, game-day batches. They run
on made-up inputs, without a database and without the rule, and each was also
checked against a planted bug.

**On GitHub**, every push runs `check_all.py --offline` in a clean clone
([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) — the same command as
locally.

## Repository layout

| path | what |
|---|---|
| [`main.py`](main.py) | the single entry point: phases `priprava` and `sazky`, manual steps `kurzy` and `kurzy-historie` |
| [`scripts/pipeline/`](scripts/pipeline) | the layers and the daily run (`DayRun`), settlement, monitoring |
| [`scripts/utils/`](scripts/utils) | source clients, betting math, evaluation, configuration |
| [`scripts/`](scripts) | checks (`check_*.py`) and generators of the schema and API docs |
| [`scripts/migrations/`](scripts/migrations) | `schema.sql` (generated) and historical migrations |
| [`scripts/prototypes/`](scripts/prototypes) | thin notebooks that only call the modules |
| [`tests/`](tests) | unit tests |
| [`docs/`](docs) | architecture, API reference (generated), method, scraping — in Czech |

## Environment

| | |
|---|---|
| Python | 3.11 |
| database | PostgreSQL (developed on 17) |
| browser | Chromium + chromedriver (headless, for one source only) |
