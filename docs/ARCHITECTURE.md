# Architektura — od zdrojů dat k sázkovému lístku

Mapa celého řešení: kde se data berou, čím projdou a co z nich vypadne.
Referenční popis každé funkce je v [API.md](API.md) (generovaný z docstringů),
obecný postup rozhodování v [METHOD.md](METHOD.md). **Tenhle soubor popisuje,
JAK to funguje, ne PROČ se to tak rozhodlo** — konkrétní rozhodnutí a čísla
v repozitáři záměrně nejsou.

Pipeline je v provozu od začátku sezóny 2026/27. Diagramy jsou v Mermaid, takže se vykreslí v náhledu VS Code i na GitHubu.

---

## 1. Jednou větou

Ze čtyř stahovaných zdrojů a jednorázově spočtených vzdáleností arén se plní
**L0** (surová data), nad nimi **L1** počítá featury na úrovni tým–zápas, **L2**
z nich a z ručně zadaných startujících brankářů Poissonovým GLM spočítá
očekávané góly obou týmů, sečte je na `λ_total`, převede na férové
kurzy a porovná s nabídkou sázkovek — a co projde **variantou A**, zapíše jako
doporučenou sázku, kterou při některém z dalších běhů sám vyhodnotí.

---

## 2. Velký obrázek

```mermaid
flowchart TB
    subgraph SRC["🌐 Externí zdroje"]
        NHL["NHL API<br/>api-web.nhle.com<br/>rozpis, skóre, boxscore"]
        BX["BetExplorer<br/>čistá cesta /results/<br/>+ /match-odds-old/<br/>+ záloha předzápasových kurzů"]
        MP["MoneyPuck<br/>all_teams.csv, přes 100 MB<br/>podmíněné stažení"]
        OP["OddsPortal<br/>Selenium, hlavní zdroj<br/>předzápasových kurzů"]
        GEO["data/teams.csv<br/>+ geopy"]
    end

    subgraph MAN["✋ Ruční vstupy"]
        GOAL["Startující brankáři<br/>konsenzus z 5 stránek<br/>→ input/input.json"]
        CFG["config.yaml<br/>parametry scrapu"]
        ENV[".env<br/>přístup k databázi"]
    end

    subgraph L0["L0 — surová data, zrcadlo zdrojů"]
        GL["l0.game_list<br/>výsledky, klíč BetExploreru"]
        GAS["l0.game_advanced_stats<br/>xG, high-danger…"]
        GT["l0.goalie_tracker<br/>kdo chytal"]
        BCB["l0.bet_course_bookmaker<br/>kurzy odehraných zápasů"]
        OU["l0.odds_upcoming<br/>append-only<br/>+ snímek posledního stažení"]
        DIST["l0.distance<br/>dvojice arén"]
    end

    subgraph L1["L1 — featury nad historií"]
        GF["l1.games_features<br/>1 řádek na zápas, přes 80 sloupců"]
    end

    subgraph L2["L2 — model, pravidlo, evidence"]
        MODEL["model/poisson_model_v1/<br/>Poisson GLM, 11 featur K4"]
        RUN["DayRun — fáze sazky<br/>featury, λ, práh, edge, výběr"]
        TLP["l2.team_lambda_predictions<br/>λ a featury všech zápasů běhu"]
        VB["l2.valuation_bets<br/>evidence doporučených sázek"]
    end

    subgraph OUT["📤 Výstupy"]
        TICKET["Sázkový lístek<br/>zápas, linie, strana,<br/>kurz, sázkovka, částka"]
        MON["Monitoring<br/>propad proti<br/>očekávanému rozdělení"]
        CHK["Kontroly<br/>check_all.py"]
    end

    NHL --> GL
    BX --> GL
    MP --> GAS
    NHL --> GT
    BX --> BCB
    OP --> OU
    BX -.->|"záloha: zápasy<br/>bez kurzů z OddsPortalu"| OU
    NHL -.->|"hrací den je<br/>autorita"| OU
    GEO --> DIST
    ENV -.-> L0

    GL --> GF
    GAS --> GF
    GT --> GF
    DIST --> GF
    CFG -.-> BCB
    CFG -.-> OU

    GF -->|"trénink<br/>mimo denní běh"| MODEL
    GF -->|"historie týmů +<br/>λ odehraných → práh"| RUN
    NHL -->|"rozpis dne"| GOAL
    GOAL --> RUN
    MODEL --> RUN
    OU --> RUN
    RUN --> TLP
    RUN --> VB
    RUN --> TICKET
    GF -->|"výsledek v 60 min<br/>→ vyhodnocení"| VB
    VB --> MON
    GL --> CHK
    GF --> CHK

    classDef src fill:#e8f0fe,stroke:#4285f4,color:#111
    classDef man fill:#fff4e5,stroke:#f9ab00,color:#111
    classDef out fill:#e6f4ea,stroke:#34a853,color:#111
    class NHL,BX,MP,OP,GEO src
    class GOAL,CFG,ENV man
    class TICKET,MON,CHK out
```

🔴 **Dvě hrany, které se snadno přehlédnou a jsou přitom podstatné:**

1. **`l1.games_features → DayRun`** — práh λ se počítá z λ **odehraných**
   zápasů běžící sezóny, které si produkce **dopočítá týmž modelem** z L1.
   Nestojí tedy na tom, že někdo nezapomněl pustit denní běh.
   `l2.team_lambda_predictions` je audit, ne vstup.
2. **`l1.games_features → l2.valuation_bets`** — vyhodnocení sázky bere
   `total_goals` z L1, což je total **v základní hrací době**. Total včetně
   prodloužení by ROI srazilo na zlomek — je to záměna trhu, ne detail.

---

## 3. Zdroje dat

| zdroj | co dodává | jak často | dosah zpět | modul |
|---|---|---|---|---|
| **NHL API** | které zápasy patří do základní části (`gameType == 2`), datum, skóre, boxscore s brankáři | denně, 1–4 dotazy | **celá sezóna** | `utils/nhl_api.py`, `nhlpy` |
| **BetExplorer** `/results/` | `betexplorer_match_id` — primární klíč `l0.game_list` | denně, **1 dotaz** (po přelomu měsíce + stránky dotčených týmů) | 🔴 **v běžící sezóně jen aktuální kalendářní měsíc**; zbytek ze stránek týmů | `utils/betexplorer.py` |
| **BetExplorer** `/match-odds-old/` | historické kurzy po sázkovkách | ⚠️ **čtvrtletně**, ne denně | archiv bez omezení | `utils/betexplorer.py` |
| **MoneyPuck** | pokročilé statistiky (xG, corsi, high-danger) | denně, podmíněně (304 / 0 B) | celá historie od 2008/09 | `utils/moneypuck.py` |
| **OddsPortal** | 🔴 **kurzy na nadcházející zápasy** — hlavní zdroj | v den sázení | ❌ **nikdy** | `utils/oddsportal.py` |
| **BetExplorer** `/fixtures/` + `/match-odds-old/{id}/0/` | kurzy na nadcházející zápasy — **záloha** jen pro zápasy, ke kterým OddsPortal nic nestáhl | v den sázení, jen při výpadku | ❌ **nikdy** | `utils/betexplorer.py`, `pipeline/upcoming_odds.py` |
| **teams.csv + geopy** | vzdálenosti mezi arénami | jednorázově | — | notebook `L0_distance` |

🟡 **Záloha předzápasových kurzů: BetExplorer** (od 4. 11. 2026, po výpadku
OddsPortalu 3. 11.). `upcoming_odds.scrape()` nejdřív stahuje z OddsPortalu;
zápasy, ke kterým nestáhl nic (i když spadl celý), a které ještě nezačaly,
dohledá na BetExploreru — výpis ligy 1 dotaz + 1 dotaz na zápas, bez
prohlížeče. Výpis ligy ukazuje jen aktuální kalendářní měsíc, takže noční
zápasy posledního dne v měsíci se hledají na stránkách domácích týmů. Kurzy
nadcházejícího zápasu dává tentýž endpoint jako archiv pro backtest, jen
s druhým segmentem `0` místo `1`; vypsané jsou zhruba den dopředu.

* **Zdroje se v rámci zápasu nemíchají.** Řádky nesou `source`
  (`oddsportal` / `betexplorer`), každý zápas má kurzy z jednoho zdroje
  a `upcoming_odds.load()` u zápasu ze dvou běhů nechá jen novější zdroj —
  jinak by `bt.best_odds()` bral maximum přes dva weby a dva okamžiky.
* ⚠️ **Trh 60 minut se u zálohy při stažení neověřuje** — stránka ho
  nepojmenuje (OddsPortal ano, `op.ScopeError`). Ověřen byl souběhem obou
  zdrojů na týchž zápasech: kurzy tří sázkovek shodné na setinu i na sudých
  liniích, kde se trh včetně prodloužení liší nejvíc. Při stažení zbývá
  `guard()` (`bt.mixed_market_check`).
* Vypíná se `oddsportal.zaloha_betexplorer` v `config.yaml`. Když vypadnou
  oba zdroje, ten den se nesází.

⚠️ **`betexplorer_match_id` jako jediné nejde dohnat odkudkoli.** Výsledková
stránka v běžící sezóně ukazuje jen aktuální kalendářní měsíc. Zápasy, které
na ní už nejsou a v databázi chybí (typicky večer posledního dne měsíce),
dohledá `l0.vysledky()` sám na stránkách jejich **domácích** týmů; delší díru
řeší `l0.zachrana_vysledky()` přes `bx.fetch_all_team_results()`. Co se
nedohledá, zastaví `DayRun.check_history()` — ten den se nesází.

🔴 **BetExplorer je zároveň jediný bod selhání přípravy.** `l0.game_list` nese
jeho klíč a stojí na ní L1 i predikce, takže když je jeho web mimo provoz,
historie se nedoplní a sázet se nedá — přestože skóre zná i NHL API.
Kurzy na budoucí zápasy (OddsPortal) se stahují nezávisle a uloží se i tak;
záloha kurzů z BetExploreru by ale při jeho výpadku padla spolu s přípravou.

### Ruční vstupy — co člověk musí dodat

| vstup | kde | proč to nejde automaticky |
|---|---|---|
| 🔴 **startující brankáři** | `input/input.json`, pole `home_goalie_id` / `away_goalie_id` | NHL API je před zápasem **nezná**. V aktuálním řešení se skládá konsenzus z pěti stránek: MoneyPuck game-level, DailyFaceoff, Rotowire, GamedayTweets, nhl.com lineup projections. |
| parametry scrapu | `config.yaml` | Každé číslo mění výsledky, proto **patří do verzování** — změna má být vidět v diffu. |
| přístup k databázi | `.env` | 🔴 Nikdy v kódu. Čte se přes `utils/config.py`. |

⚠️ **Chybějící brankář je tvrdá chyba** (`MissingGoalies`, `ValueError`
v `FeatureBuilder.is_backup`), ne tichá jednička. Bez té pojistky by
`opp_backup_goalie` vyšlo 1 u všech zápasů a nic by to neohlásilo.

⚠️ **Zbytek `input.json` se generuje** — datum, oba týmy a `nhl_game_id`
doplní `game_input.build()` z NHL API. Ručně zůstávají jen brankáři.
Předchozí verze se odkládá do `input/archiv_inputs/`, aby šlo zpětně doložit,
s jakým vstupem se ten den počítalo.

---

## 4. L0 — surová data

**L0 je věrné zrcadlo svých zdrojů.** NHL ID se do tabulek z BetExploreru
neukládá; párování patří až do L1 (`bx.map_to_nhl_ids()`).

Tabulka níž je zároveň soupisem **celé databáze**, ať je klíč každé vrstvy
na jednom místě:

| tabulka | primární klíč | obsah | plní |
|---|---|---|---|
| `l0.game_list` | `game_id` — ⚠️ **kód BetExploreru**, ne NHL ID | řádek na odehraný zápas základní části | `l0.vysledky()` |
| `l0.game_advanced_stats` | `game_id` — NHL ID | řádek na zápas | `l0.moneypuck()` |
| `l0.goalie_tracker` | `(game_id, season, goalie_id)` — NHL ID | řádek na brankáře v zápase | `l0.brankari()` |
| `l0.bet_course_bookmaker` | `(betexplorer_match_id, goal_line, bookmaker)` | kurz odehraného zápasu na linii u sázkovky | `l0.kurzy_historie()` |
| `l0.odds_upcoming` | `(event_id, goal_line, bookmaker, captured_at)` | append-only snímky kurzů budoucích zápasů | `upcoming_odds.store()` |
| `l0.distance` | `id`, dvojice týmů | vzdálenost arén | jednorázově |
| `l1.games_features` | `game_id` — NHL ID | řádek na zápas, přes 80 sloupců | `l1_features.to_db()` |
| `l2.team_lambda_predictions` | `(team, opponent, date, source)` | 2 řádky na zápas každého běhu — λ a všech 11 featur | `DayRun.to_db()` |
| `l2.valuation_bets` | `(game_date, home_team, away_team, goal_line, bet_side, source)` | jen doporučené sázky + výsledek | `DayRun.to_db()`, `settlement` |
| ~~`l0.bet_course`~~ | `bet_course_id` | — | 🔴 **nahrazená**, nic z ní nečte |

DDL všech tabulek kromě nahrazené `l0.bet_course` je
v `scripts/migrations/schema.sql` — generuje ho z běžící databáze
`scripts/gen_schema.py` a postaví z něj prázdnou instalaci.

⚠️ **Chybějící hodnota se do databáze ukládá jako `NaN`, ne `NULL`** (tak to
dělá `upsert_dataframe_to_postgres()`). Pandas ji čte správně; v SQL ji
`is null` nenajde a `avg()` nad sloupcem vrátí `NaN` — filtrovat `<> 'NaN'`.

🔴 **Sloupec `game_id` znamená v každé tabulce něco jiného.** V `l0.game_list`
je to **osmiznakový kód BetExploreru** (`OIB33zzB`), všude jinde **oficiální
NHL ID** (`2025021223`). Join přes stejnojmenný sloupec by tedy nevrátil nic
a vypadalo by to jako prázdná data, ne jako chyba. Převod dělá výhradně
`bx.map_to_nhl_ids()`.

### Klíče a párování

```mermaid
flowchart LR
    BE["BetExplorer<br/>YumNlaCt<br/>osmiznakový kód z URL"]
    NHLID["NHL ID<br/>2025021223<br/>bigint"]
    BE -->|"bx.map_to_nhl_ids()<br/>podle skóre + datum 0 nebo +1 den"| NHLID
    NHLID --> MPT["MoneyPuck<br/>l0.game_advanced_stats"]
    NHLID --> GTT["NHL API<br/>l0.goalie_tracker"]
    NHLID --> L1T["l1.games_features"]
```

🔴 **Datum se nikdy nesmí použít jako klíč ani jako jediný spojovací sloupec.**
BetExplorer i OddsPortal renderují čas v zóně prohlížeče. Přesně na tom L2
tiše přišla o kurzy 78 zápasů, a u OddsPortalu by se hrací den 29. 9. 2026
rozpadl na dva (1 zápas + 4 zápasy).

**Pravidlo párování je přesná rovnost, ne tolerance** (ověřeno na 6 560
zápasech, nula výjimek):

| značka skóre | MoneyPuck se rovná |
|---|---|
| bez značky | surovému skóre |
| `AET` (po prodloužení) | **surovému** skóre |
| `AfP` (po nájezdech) | **60minutovému** skóre |

### `l0.odds_upcoming` je append-only

| | |
|---|---|
| zápis | **jen změna** — `store()` porovná s posledním snímkem a shodné přeskočí |
| čtení | `load()` přes `DISTINCT ON … ORDER BY captured_at DESC` = nejnovější |
| rekonstrukce | `load(den, before=…)` řekne, co bylo vidět v době rozhodování |

🔴 **`captured_at` se posílá jako TEXT.** `upsert_dataframe_to_postgres()`
převádí datetime sloupce na `date`, takže timestamp by se usekl a celá
append-only konstrukce by se tiše zhroutila na „jeden snímek na den".

⚠️ **Z tabulky nejde poznat, kdy byl kurz naposledy ověřený.** Nepohnutý
kurz nese čas svého prvního zápisu a kurz, který ze stránky zmizel, v ní
zůstává jako poslední známý. Proto `sazky` hned po kroku `kurzy` nečte
tabulku, ale **snímek posledního stažení** (`data/odds_upcoming_snimek.json`,
`uloz_snimek()` / `cerstvy_snimek()`): přesně to, co viselo na stránce,
použitelné jen pro týž hrací den, všechny zápasy vstupu a do
`oddsportal.snimek_platnost_min` minut. Jinak se stahuje znovu.

---

## 5. L1 — featury nad historií

Vstup jsou tři tabulky L0, výstup `l1.games_features` (přes 80 sloupců, jeden
řádek na zápas). Počítá se **jedna sezóna na běh** — rolling okna se přes
hranici sezóny nepřenášejí.

```mermaid
flowchart TB
    A["l0.game_list<br/>skóre, datum, match_id"] --> P["history.prepare_base()<br/>score_60min, normalizace týmů"]
    B["l0.game_advanced_stats<br/>xG, corsi, high-danger"] --> M
    P --> M["history.merge_sources()<br/>párování na NHL ID, validate=one_to_one"]
    M --> W["history.team_game_rows()<br/>wide → long<br/>1 zápas = 2 řádky tým–zápas"]
    W --> R["rolling_features()<br/>okna 5 a 10, shift(1), min_periods=w"]
    W --> F["fatigue_features()<br/>rest_days, b2b, 3in4, travel_km"]
    C["l0.goalie_tracker"] --> G["goalie_features()<br/>gl.main_goalie_at() k datu zápasu"]
    D["l0.distance"] --> F
    R --> K["combine()"]
    F --> K
    G --> K
    K --> OUT["l1.games_features"]
```

🔴 **`history.team_game_rows()` je SDÍLENÁ s produkcí.** Wide→long byl kdysi
zkopírovaný v L1 i v produkci (bajt v bajt, 1 246 znaků) — kopie se může
rozejít a nic to neohlásí.

🔴 **`gl.main_goalie_at()` počítá hlavního brankáře k DATU zápasu**, ne za
celou sezónu. Sezónní argmax byl leakage: říjnový zápas věděl, kdo bude mít
v dubnu nejvíc startů. Měnilo to ~11 % řádků a referenční ROI znatelně srazilo.

⚠️ **Dvě pasti v názvech sloupců L1** (obojí ověřeno na celé tabulce):
* `travel_diff_km` je `away − home`, ne `home − away` — opačně, než říká název.
* `model_attack_def_mismatch_*` je **rozdíl**, ne interakce. Skutečný součin
  dá 3,5× větší přínos; v modelu se proto dopočítává (`A*B`).

---

## 6. L2 — model, pravidlo, evidence

### Model

**Poisson GLM na úrovni tým–zápas**, cíl = góly týmu.
`λ_total = λ_domácí + λ_hosté` → Poisson pmf → férové kurzy na liniích 3.5–8.5.

Sada **K4, 11 featur** (`model/poisson_model_v1/feature_columns.json`):

| živé z S0 (6) | přidané v K4 (5) |
|---|---|
| `team_x_goals_avg_5`, `is_home`, `opp_goals_against_avg_5`, `opp_x_goals_against_avg_5`, `opp_backup_goalie`, `team_b2b` | `team_high_danger_shots_avg_5`, `opp_high_danger_shots_against_avg_5`, `team_x_goals_avg_10`, `opp_x_goals_against_avg_10`, součin `team_x_goals_avg_5*opp_x_goals_against_avg_5` |

⚠️ **Okno 10 má důsledek pro provoz:** dokud oba týmy nemají deset
odehraných zápasů, `FeatureBuilder._last_n()` vrací `None`, featura je NaN
a **predikce neexistuje**. K tomu práh λ potřebuje minimální počet
odehraných zápasů sezóny, které už λ mají. Prvních několik týdnů sezóny se
proto nesází vůbec — `sazky` to vypíše a skončí bez sázky, ne chybou.

### Výběrové pravidlo

Dvoukrokové, a oba kroky míří na jinou věc:

```
krok 1 (ZÁPAS):  λ_total ≤ kvantil λ ze zápasů odehraných do PŘEDCHOZÍHO DNE
                 téže sezóny — jeden práh na herní den, min. počet zápasů
                 historie. Vybírá nízkoskórové zápasy.
krok 2 (CENA):   jedna linie, jedna strana, edge nad prahem
                 → nanejvýš jedna sázka na zápas
```

🔴 **Konkrétní hodnoty nejsou součástí repozitáře.** Žijí ve `strategy.yaml`,
který ve verzování není; šablona je [`strategy.example.yaml`](../strategy.example.yaml).
Bez něj proběhne sběr dat, featury i predikce λ — zastaví se až výběr sázek.

Mechanika pravidla žije v `scripts/utils/betting.py` (`select_variant_a()`,
`lambda_day_threshold()`, `lambda_threshold_at()`) — **odtud ji volá trénink
i produkce**, aby se nemohly rozejít. Zmrazená referenční definice, která tu
shodu hlídá řádek po řádku, je součástí privátní vrstvy.

⚠️ **Poučení, které tvar pravidla určilo:** podmínka na `λ_total − goal_line`
je podmínka na dvojici *zápas–linie*, kdežto patří na *zápas*. V původním
pravidle uměla tiše vyloučit právě tu podmnožinu, kvůli které se sází —
propuštěná a vyloučená množina byly disjunktní a vydělávala ta vyloučená.

### Denní běh L2 — `DayRun`

```mermaid
flowchart TB
    subgraph N["1 · načtení"]
        A1["load_model()<br/>pkl + feature_columns.json"]
        A2["load_input()<br/>input.json + assert_day_in_season()"]
    end
    subgraph K["2 · kurzy — hned po vstupu"]
        D1["odds()<br/>upcoming_odds.fetch()<br/>snímek kroku kurzy, je-li čerstvý"]
    end
    subgraph H["3 · historie"]
        A3["load_l0()<br/>history.team_game_rows()<br/>průnik zdrojů"]
        A4["check_history()<br/>úplnost před dnem sázky<br/>jinak IncompleteHistory"]
    end
    subgraph P["4 · featury a λ"]
        B1["build_features()<br/>FeatureBuilder.frame()"]
        B2["predict()<br/>λ na tým → λ_total na zápas"]
        B3["fair_odds()<br/>Poisson pmf, linie 3.5–8.5"]
    end
    subgraph T["5 · krok 1 pravidla"]
        C1["threshold()<br/>λ odehraných zápasů z L1<br/>týmž modelem → kvantil"]
    end
    subgraph O["6 · edge"]
        D2["evaluate()<br/>bt.best_odds + devig + edge"]
    end
    subgraph S["7 · krok 2 pravidla"]
        E1["select()<br/>bt.select_variant_a()"]
        E2["ticket()<br/>sázkový lístek"]
    end
    subgraph Z["8 · zápis"]
        F1["to_db()<br/>valuation_bets + team_lambda_predictions"]
    end
    N --> K --> H --> P --> T --> O --> S --> Z
```

**Pořadí určuje nevratnost.** Kurzy jdou hned po vstupu: snímek cen se
zpětně stáhnout nedá, takže nesmí záviset na tom, jestli projde zbytek.
Historie je **průnik** BetExploreru a MoneyPucku — zápas, který má jen jeden
zdroj, se vypíše a vynechá —, a proto ji hned potom `check_history()` porovná
s NHL API: chybí-li zápas odehraný před dnem sázky, běh skončí a nesází se.
Tolerantní párování bez té kontroly by z hlasité chyby udělalo tichou.

### Evidence sázek `l2.valuation_bets`

| co | sloupce |
|---|---|
| klíč | `game_date`, `home_team`, `away_team`, `goal_line`, `bet_side`, `source` |
| **proč se sázka doporučila** | `lambda_total`, `lam_thr`, `best_edge`, `model_prob`, `book_prob`, `odds`, `bookmaker`, `n_books`, `stake_czk` |
| výsledek (doplní se později) | `nhl_game_id`, `total_goals_60`, `win`, `profit_czk`, `settled_at` |

🔴 **Kurz a práh v okamžiku doporučení jsou NENÁVRATNÉ.** Kurz se do zápasu
pohne a práh λ se den ode dne mění. Proto se zapisuje i sázka, která se
nakonec třeba nepodá.

⚠️ **`stake_czk` se ukládá jako hodnota**, ne odkaz na `bt.STAKE_CZK` — kdyby
se konstanta změnila, staré řádky musí zůstat vyhodnocené původní částkou.

---

## 7. Denní běh — `python main.py`

```mermaid
sequenceDiagram
    autonumber
    participant U as Obsluha
    participant M as main.py
    participant DB as PostgreSQL
    participant W as Externí zdroje

    rect rgb(243, 232, 253)
    note over U,W: KROK kurzy — první, protože nevratný
    U->>M: python main.py --only kurzy
    M->>W: OddsPortal · kurzy zápasů hracího dne
    opt zápasy bez kurzů z OddsPortalu (záloha)
    M->>W: BetExplorer · výpis ligy + kurzy těch zápasů
    end
    M->>DB: l0.odds_upcoming (append-only) + snímek na disk
    end

    rect rgb(232, 240, 254)
    note over U,W: FÁZE 1 — priprava
    U->>M: python main.py priprava
    M->>W: vysledky · NHL API + BetExplorer
    M->>DB: l0.game_list
    M->>W: moneypuck · podmíněné stažení
    M->>DB: l0.game_advanced_stats
    M->>W: brankari · boxscore dohraných zápasů
    M->>DB: l0.goalie_tracker
    M->>DB: l1 · featury běžící sezóny
    M->>DB: vyhodnoceni · doplnit výsledek starým sázkám
    M->>U: monitoring · propad proti očekávanému rozdělení
    M->>W: kontrola · pokrytí proti NHL API
    note over M: 🔴 díra v datech = běh KONČÍ
    M->>U: vstup · šablona input.json
    end

    rect rgb(255, 244, 229)
    note over U: ✋ RUČNÍ KROK
    U->>U: doplnit brankáře do input/input.json
    U->>M: python -m scripts.pipeline.game_input --check
    end

    rect rgb(230, 244, 234)
    note over U,W: FÁZE 2 — sazky
    U->>M: python main.py sazky
    M->>M: kurzy ze snímku kroku kurzy<br/>(je-li čerstvý, jinak stáhne znovu)
    M->>DB: úplnost historie před dnem · jinak KONEC
    M->>DB: λ, práh, edge, výběr varianty A
    M->>DB: l2.team_lambda_predictions · l2.valuation_bets
    M->>U: 📄 sázkový lístek
    end
```

**Denně: krok `kurzy`, fáze `priprava`, ruční doplnění brankářů, fáze
`sazky`.** Jednotlivý krok jde pustit `python main.py --only KROK`.

| # | krok | co dělá | fáze |
|---|---|---|---|
| 0 | `kurzy` | kurzy nejbližšího hracího dne → `l0.odds_upcoming` + snímek; **denně jako první**, protože se zpětně stáhnout nedají. 🔴 Selže, když se nestáhne kurz ani jednoho zápasu dne | rucne |
| 1 | `vysledky` | výsledky → `l0.game_list` — **první krok přípravy** | priprava |
| 2 | `moneypuck` | statistiky → `l0.game_advanced_stats` | priprava |
| 3 | `brankari` | odchytané zápasy → `l0.goalie_tracker` | priprava |
| 4 | `l1` | featury → `l1.games_features` | priprava |
| 5 | `vyhodnoceni` | výsledek a zisk k dřívějším sázkám | priprava |
| 6 | `monitoring` | propad proti očekávanému rozdělení | priprava |
| 7 | `kontrola` | pokrytí proti NHL API — 🔴 **při díře běh končí** | priprava |
| 8 | `vstup` | šablona `input.json` | priprava |
| 9 | `sazky` | kurzy (ze snímku) + kontrola historie + predikce + lístek + zápis do `l2` | sazky |
| — | `kurzy-historie` | kurzy **odehraných** zápasů → `l0.bet_course_bookmaker`; ⚠️ **čtvrtletně**, jen pro backtesty | rucne |

🔴 **Pořadí není kosmetika.** L1 potřebuje výsledky, MoneyPuck i brankáře,
jinak spočítá featury z kratší historie — **tiše**; scrape kurzů odehraných
zápasů čte `l0.game_list`. Proto se po selhání kroku další **nespouštějí**.

**Snímek kurzů.** Krok `kurzy` uloží přesnou kopii stažení do
`data/odds_upcoming_snimek.json` (`upcoming_odds.uloz_snimek()`). `sazky` ji
vezme (`upcoming_odds.cerstvy_snimek()`), je-li z téhož hracího dne,
pokrývá všechny zápasy vstupu a není starší než
`oddsportal.snimek_platnost_min`; jinak stahuje znovu. Šetří to opakované
načtení OddsPortalu pár minut po prvním.

### Jak často a kdy to pouštět

| období | jak často | proč |
|---|---|---|
| start sezóny → týden před první možnou sázkou | **stačí párkrát týdně** | pravidlo v tom okně **nesází vůbec**; výpadek běhu se dožene sám |
| pak | **denně**, v den, kdy se chce sázet | kvůli kurzům — ty se zpětně stáhnout nedají |

**Během dne:** několik hodin před prvním zápasem dávky; `sazky` musí
doběhnout **před prvním zápasem**. Zápas, který už začal, OddsPortal
nevypisuje, takže na něj kurz není a nesází se. Těsně před zápasem se
nestahuje nic — cena sázky je tedy kurz v době běhu, ne uzavírací.

### Dvě dávky za den: časné a noční zápasy

O víkendech a svátcích začíná část zápasů odpoledne nebo večer našeho času,
zbytek v noci. Jeden běh by pak buď hádal brankáře nočních zápasů půl dne
dopředu, nebo propásl časné. `--davka casne | nocni` proto omezí kroky
`vstup` a `kurzy` na jednu dávku; `sazky` si ji přečte ze vstupu
(`input.json` nese klíč `davka`) a nesouhlas odmítne.

| | |
|---|---|
| kde se rozhoduje | jediná funkce `game_input.filtr_davky()`, hranice v `config.yaml` (`davka.hranice`) |
| od čeho se počítá | od data hracího dne **podle NHL (ET)**, ne od kalendářního dne u nás |
| práh λ | **jeden na hrací den** pro obě dávky — historie končí předchozím hracím dnem, časné zápasy téhož dne do noční dávky nevstoupí |
| `priprava` | jednou denně, před první dávkou |
| archiv vstupu | `input_{den}_{dávka}.json`, aby se dávky téhož dne nepřepsaly |

---

## 8. Výstupy

| výstup | kde | kdo ho vyrábí |
|---|---|---|
| 📄 **sázkový lístek** | výpis na konzoli / buňka notebooku | `DayRun.ticket()` |
| **evidence sázek** | `l2.valuation_bets` | `DayRun.to_db()`, doplní `settlement` |
| **audit predikcí** | `l2.team_lambda_predictions` | `DayRun.to_db()` — λ i všech 11 featur |
| **monitoring** | výpis | `monitoring.report()` |
| **zpráva o pokrytí** | výpis, exit kód | `check_coverage.py` |
| **archiv vstupů** | `input/archiv_inputs/input_YYYY-MM-DD[_dávka].json` | `game_input.write()` |
| **snímek kurzů** | `data/odds_upcoming_snimek.json` — poslední stažení, přesně jak viselo na stránce | `upcoming_odds.uloz_snimek()` |
| **reprodukce pravidla** | konzole | privátní vrstva (není v repozitáři) |

---

## 9. Kontroly — co hlídá co

```mermaid
flowchart LR
    subgraph CA["scripts/check_all.py — jeden příkaz, jeden exit kód"]
        K0["konfigurace<br/>klíče config.yaml existují?"]
        K9["testy<br/>čisté funkce počítají správně?"]
        K1["pokryti<br/>nechybí zápas?"]
        K2["trhy<br/>nemíchají se dva trhy?"]
        K3["produkce<br/>= L1 a = backtest?"]
        K4["dokumentace<br/>API.md = kód?"]
        K8["schema<br/>schema.sql = databáze?"]
        K7["leak<br/>nic privátního ve verzování?"]
        K5["pravidlo<br/>zapsané číslo sedí?"]
        K6["stara-cesta<br/>nerozbila se?"]
    end
    K0 -->|"proti"| S0["volání get_setting v kódu<br/>(ast)"]
    K9 -->|"proti"| S9["vymyšlené vstupy<br/>tests/ (pytest)"]
    K1 -->|"proti"| S1["NHL API<br/>rozdíl množin ID"]
    K2 -->|"proti"| S2["overround nejlepšího<br/>kurzu pod 1"]
    K3 -->|"proti"| S3["l1.games_features<br/>+ ast: notebooky tenké"]
    K4 -->|"proti"| S4["docstringy v kódu"]
    K8 -->|"proti"| S8["pg_dump --schema-only<br/>běžící databáze"]
    K7 -->|"proti"| S7["index gitu<br/>(co by se commitlo)"]
    K5 -->|"proti"| S5["zmrazená definice<br/>(privátní vrstva)"]
    K6 -->|"proti"| S6["zapsaná čísla<br/>v REGRESE"]
```

🔴 **Při selhání se sada NEPŘERUŠÍ** — opak `main.py`. Kdo pustí kontroly,
chce vědět, co všechno je rozbité, ne co se rozbilo první.

⚠️ **Monitoring v té sadě schválně není.** Kontroly odpovídají na „počítá se
to správně", monitoring na „jak si vedeme" — prohraná série není vada.

| příkaz | co ověří |
|---|---|
| `python scripts/check_all.py` | **všechno najednou, ~30 s** — tohle pustit před sázením; s `--offline` běží i na GitHubu při každém pushi (`.github/workflows/ci.yml`) |
| `python -m pytest` | unit testy čistých funkcí (`tests/`), totéž co kontrola `testy` |
| `python scripts/check_coverage.py --strict` | pro sezónu nechybí žádný zápas |
| `python scripts/check_production_v1.py` | produkce = L1, práh = backtest, notebooky tenké |
| `python scripts/gen_api_docs.py --check` | `docs/API.md` odpovídá kódu |
| `python scripts/gen_schema.py --check` | `scripts/migrations/schema.sql` odpovídá databázi |
| `python -m scripts.pipeline.monitoring` | propad proti očekávanému rozdělení |

---

## 10. Kde co žije — jediný zdroj pravdy

Tabulka existuje proto, že v tomhle projektu se kopie rozešly už **třikrát**
a ani jednou to nic neohlásilo.

| rozhodnutí | jediné místo | kdo volá |
|---|---|---|
| která sezóna běží | `pipeline/season.py` | L0, L1, produkce, kontroly |
| wide → long | `history.team_game_rows()` | L1 i produkce |
| hlavní brankář k datu | `utils/goalies.py` | L1 i produkce |
| nejlepší kurz | `bt.best_odds()` | backtest i produkce |
| pravděpodobnosti gólů | `bt.goal_probs()` | trénink i produkce |
| výběrové pravidlo | `bt.select_variant_a()` + `strategy.yaml` | trénink i produkce |
| práh λ | `bt.lambda_day_threshold()` / `lambda_threshold_at()` | backtest i produkce |
| losování pro simulace | `scripts.utils.simulation` | volba jednotky i monitoring |
| přístup k DB | `utils/config.py` | všechno |
| zápis do DB | `utils/db_upsert.py` | všechno |
| schéma databáze | běžící databáze → `scripts/migrations/schema.sql` (generovaný, `gen_schema.py`) | nová instalace |

### Notebooky vs. `.py`

🔴 **„1:1" znamená TÁŽ VOLANÁ FUNKCE, ne dvě kopie kódu.** Notebooky ve
`scripts/prototypes/` jsou tenké volající — jedna buňka = jeden krok.
Hlídá to `check_production_v1.py`, který notebook rozebere přes `ast`
a zařve, když v něm najde definici funkce, cyklus nebo větvení.

| notebook | bylo řádků kódu | je příkazů |
|---|---|---|
| `L0_Scrapping_list_of_games` | 77 | 9 |
| `L0_moneypuck_data` | 68 | 9 |
| `L0_goalies_nhl_api` | 76 | 9 |
| `L0_Scrapping_bet_course` | 51 | 13 |
| `L1_transformation_history` | 296 | 24 |
| `v1_L2_production_prediction` | 419 | 16 |

⚠️ Tréninkový notebook v seznamu není — je to výzkum a v produkci neběží.

---

## 11. Invarianty — co se nesmí porušit

| # | pravidlo | co se stane, když se poruší |
|---|---|---|
| 1 | 🔴 **Trh je 60 minut** | vypořádání včetně prodloužení edge prakticky zlikviduje |
| 2 | 🔴 **Datum není klíč** | tiché ztráty kurzů; rozpadlý hrací den |
| 3 | 🔴 **Featury počítá jedna funkce pro trénink i produkci** | model dostane jiné vstupy, než na jakých se učil |
| 4 | 🔴 **Práh λ se počítá po DNECH, leak-free** | backtest a produkce se rozejdou |
| 5 | 🔴 **Kontaminované Betano 2023/24 zůstává filtrované** | kritérium go/no-go vyjde falešně splněné |
| 6 | 🔴 **Chybějící brankář je tvrdá chyba** | `opp_backup_goalie` = 1 u všech zápasů, tiše |
| 7 | 🔴 **Přihlašovací údaje jen z `.env`** | únik při prvním commitu |
| 8 | ⚠️ **`captured_at` se posílá jako text** | append-only se zhroutí na jeden snímek denně |
| 9 | ⚠️ **SQL v migracích jen v ASCII** | `UnicodeEncodeError`, rollback transakce |
| 10 | ⚠️ **Sázka se během sezóny nemění** | ploché sázení přestane být ploché |
| 11 | ⚠️ **`l0.game_list.game_id` je kód BetExploreru, ne NHL ID** | join přes stejnojmenný sloupec vrátí prázdno a bude to vypadat jako chybějící data |
| 12 | 🔴 **Hrací den určuje NHL API (datum ET)**, ne datum zdroje kurzů | noční zápas v 01:00 našeho času patří k předchozímu hracímu dni; dávky i práh by se rozjely |
| 13 | 🔴 **Kurzy budoucích zápasů se stahují jen dopředu** — zpětně nikdy | den bez běhu = den bez kurzů a bez sázek; proto krok `kurzy` jde první a sám |
| 14 | ⚠️ **Selhání musí být hlasité** — krok, který nic nestáhl, končí chybou, ne ✅ | tiché „staženo 0" vypadá jako úspěch |

---

## 12. Co je ověřené naživo

Před sezónou se každý článek ověřil zvlášť proti archivu: featury proti L1,
práh proti backtestu, vyhodnocení proti `bt.settle()`. Dohrané sezóny ale
mají všechna data hotová, takže se na nich nemohly projevit vady živého
provozu. V sezóně 2026/27 se proto naostro ověřilo:

* **kurzy** — uložené kurzy odpovídají stránce sázkovek; záloha
  z BetExploreru převzala zápas, který OddsPortal nevypsal, i celý den, kdy
  nevypisoval nic;
* **celá cesta** *kurzy → vstup → kontrola historie → featury → práh →
  výběr* v obou dávkách hracího dne — i v prvních týdnech sezóny, kdy featury
  ani práh ještě neexistovaly a správný výsledek byl „dnes se nesází"; zápasy
  bez featur jsou ve výpisu vidět a sázka na ně nevznikne;
* **přelom měsíce** — zápasy, které výsledková stránka už neukazuje, se
  dohledaly na stránkách domácích týmů;
* **sázkový lístek** — kurz na lístku odpovídal nabídce sázkovky při podání,
  trh na základní hrací dobu;
* **produkce = backtest** — po stažení kurzů odehraných zápasů sezóny
  (`kurzy-historie`) dal backtest na tytéž dny tytéž λ, tentýž práh a tentýž
  výběr zápas po zápasu.

Víc dat potřebuje jen porovnání λ se skutečným počtem gólů v 60 minutách
a rozdělení edge s backtestem; propad hlídá při každé přípravě `monitoring`.
