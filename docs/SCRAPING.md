# Scraping — co se stahuje, odkud a s jakou rozvahou

🔴 **Tohle není právní rozbor.** Je to soupis toho, co bylo **změřeno** a jak se
podle toho kód zařídil.

Z webu projekt čerpá ze čtyř zdrojů: dva poskytují veřejná data ke čtení, dva
jsou komerční weby. K nim přistupuje ruční vstup brankářů. Dělit to na
„scrapuje / nescrapuje" nedává smysl — každý zdroj má jiný profil a jiná
pravidla.

| zdroj | povaha | způsob | zátěž denního běhu |
|---|---|---|---|
| **NHL API** | oficiální veřejné API, `robots.txt` povoluje vše | `requests` / `nhl-api-py` | 1–4 dotazy |
| **MoneyPuck** | datový soubor nabízený ke stažení, s podmínkami užití (níž) | `requests`, **podmíněně** | 1 dotaz, obvykle 0 bajtů |
| **BetExplorer** | komerční web | `requests` + bs4, **jen čisté cesty** | 1 dotaz (+ 1 + N jako záloha kurzů, jen při výpadku OddsPortalu) |
| **OddsPortal** | komerční web (SPA) | headless prohlížeč | ⚠️ řádově tisíce podřízených dotazů |
| brankáři | ruční konsenzus z veřejných stránek | — | 0 |

---

## Co se ke zdrojům skutečně změřilo

### `robots.txt` se čte, ne odhaduje

**BetExplorer** nemá `Crawl-delay`. Zakázané jsou **výhradně vzory s query
parametrem** (`/*?stage=`, `/*?month=`, `/*?year=`, `/*?page=`, `/*?timezone=`
a další) plus tři konkrétní cesty. **Žádná čistá cesta zakázaná není** —
ověřeno živě, ne z paměti.

🔴 **Projekt jednu zakázanou cestu používal a přepsal se kvůli tomu.** Původní
stahování výsledků volalo `?stage=…&month=all`, tedy přesně to, co si
provozovatel vymínil. Nahradily ho dvě věci: NHL API (které řekne, **které**
zápasy patří do základní části) a čistá cesta `/results/` (která dodá jen
identifikátor, jejž NHL API nezná). **Denní běh tím spadl ze stažení celé
sezóny na jeden dotaz.**

Funkce, která tu zakázanou cestu volala, byla z projektu **odstraněna** —
včetně jejího použití v historické migraci, která teď na tom místě hlásí
srozumitelnou chybu. Pro delší historii zbývají stránky týmů, což jsou taky
čisté cesty, a slug i ID týmu se dohledávají v **sitemapě, kterou si
provozovatel sám vyžádal v `robots.txt`**.

Výsledková stránka v běžící sezóně ukazuje jen aktuální kalendářní měsíc.
Zápasy posledního večera měsíce, které se dohrály až po denním běhu, proto
denní běh dohledá na stránkách týmů, ale **jen těch, kterých se díra týká**,
ne všech. Měsíční výpis s parametrem, který by to vyřešil jedním dotazem,
je právě jedním ze zakázaných vzorů.

**OddsPortal** zakazuje `*/feed/*`, `*/ajax-*/*` a archivní sezóny. Modul proto
**sám nevolá žádný endpoint** — otevírá jen běžné cesty a nechá stránku, ať si
své zdroje vyžádá sama.

⚠️ **Poctivá poznámka: na jejich server ty zakázané cesty i tak dopadnou**,
protože si je vyžádá jejich vlastní SPA. Obhajitelné to je — přesně totéž udělá
prohlížeč člověka a `robots.txt` mluví o adresách, které si vyžádá robot, ne
o podřízených zdrojích stránky. Ale tvrdit „čteme jen to, co není zakázané" by
nebylo pravdivé, takže to tu stojí.

### Zátěž se počítá v dotazech, ne ve stránkách

⚠️ **Původní odhad zátěže OddsPortalu byl řádově vedle**, protože počítal
stránky. Jedno načtení SPA pošle přes sto HTTP dotazů:

| načtení | dotazů | přeneseno |
|---|---|---|
| přehled ligy (první v session) | ~144 | ~1,5 MB |
| stránka zápasu (další v téže session) | ~146 | ~0,2 MB |

Cache uvnitř jedné session funguje (přenos spadne skoro na desetinu), takže
**jedna session na běh** je výrazně levnější než prohlížeč na zápas — a tak to
modul dělá.

Pro srovnání: denní běh na BetExploreru je **1 dotaz**, tedy o dva řády míň.

### Cache zdroje určuje, jak často má smysl se ptát

Endpoint kurzů BetExploreru odpovídá `cache-control: public, max-age=600`
a `x-cache: cached`. Dotazy se tedy vyřizují **z CDN, aniž by dolehly na jejich
aplikační server** — a zároveň z toho plyne, že **ptát se častěji než jednou za
deset minut nemá smysl**, protože přijdou tytéž bajty.

⚠️ Stránka s výsledky se naopak vyřizuje `x-cache: uncached`, tedy **dolehne**.
Nemá `ETag` ani `Last-Modified`, takže podmíněné dotazy nejdou. O důvod víc
ptát se jednou denně.

### Podmíněné stahování místo opakovaného

MoneyPuck posílá `Last-Modified`, takže na `If-Modified-Since` odpoví
**304 s nulovou délkou těla** místo souboru o více než sto megabajtech.
Stahování se proto smí volat při každém běhu.

Dvě věci, které to dělají spolehlivým:

* **čas souboru se nastavuje podle `Last-Modified` ze serveru**, ne podle
  okamžiku zápisu — jinak by příští podmíněný dotaz tvrdil, že máme novější
  verzi, než jaká vyšla;
* **zápis jde přes dočasný soubor a atomický přesun**, takže přerušené stahování
  nemůže nechat na disku poloviční soubor, který by se přečetl jako platná data.

⚠️ `ETag` ten server posílá taky, ale je *weak* a s příponou; na
`If-None-Match` odpoví 200 a pošle celý soubor. **Nepoužívá se** — a je to
zapsané, aby to někdo „nevylepšil" zpátky.

🔴 **Proč to nebyla kosmetika:** dřív se ten soubor stahoval ručně a nikdo
nevěděl, jak je starý. Při kontrole ležel na disku výtisk o dva měsíce starší
než zdroj.

### Podmínky MoneyPucku

MoneyPuck svá data poskytuje zdarma pro nekomerční užití. Podmínkou je uvádět
**MoneyPuck.com jako zdroj** všude, kde se z jejich dat něco ukazuje, a
stahovat jen soubory vypsané na jejich stránce s daty — jiné jen se svolením.
Kód v repozitáři stahuje jediný soubor, herní data všech týmů, který ta
stránka nabízí ke stažení, a zdroj uvádí v README. Nic se tedy nescrapuje.

---

## Jak se scrapuje

### Inkrementálně, a kritérium je „chybí", ne „přibylo"

Denní běh stahuje jen to, co v databázi **není**, plus krátké okno zpět.

⚠️ **Kritérium schválně není „přibylo nově".** Kdyby bylo, jedno selhání by
znamenalo **trvalou díru** — zápas by se už nikdy nezkusil. Takhle se výpadek
běhu dožene sám.

Zápas, který v databázi je a je starší než okno, se **úmyslně nikdy neptá
znovu**: jeho kurzy se už nezmění, takže opakovaný dotaz je čistá zátěž pro
cizí server.

### Prodlevy odpovídají člověku, ne stroji

Mezi dotazy je pauza řádu desetin sekundy až sekund podle zdroje. U zdroje za
CDN nemá smysl ji snižovat (viz výš), u ostatních jde o slušnost.

### Pojistka proti dni bez dat

Neúspěšný pokus **není zadarmo** — stránka zápasu stojí stovku dotazů a několik
desítek sekund čekání, ať kurzy má, nebo ne. Sázkovky je přitom vypisují na celý
hrací den najednou, takže když je nemá prvních pár zápasů, nemá je ani zbytek.

Běh se proto po několika zápasech za sebou bez dat **vzdá** a vypíše, kolik
nechal nenačtených. Bez té pojistky stál takový běh šestnáct plných načtení
a půl hodiny za nulu dat — což se opravdu stalo.

⚠️ Práh je několik zápasů, ne jeden: ojedinělý zápas se může nenačíst i z jiné
příčiny a kvůli tomu se nemá zahodit celý den.

### Co se stáhlo před chvílí, nestahuje se znovu

Krok kurzů uloží přesnou kopii posledního stažení. Fáze sázek ji použije,
je-li z téhož hracího dne, pokrývá všechny zápasy a není starší než nastavený
limit — jinak by se pár minut po prvním stažení načetly tytéž stránky znovu
a přinesly tytéž kurzy.

### Záloha kurzů jen tam, kde hlavní zdroj nic nedal

Kurzy na nadcházející zápasy má i BetExplorer, a to levněji: výpis ligy
(1 dotaz) a kurzy zápasu (1 dotaz, za CDN s `max-age=60`), bez prohlížeče.
Hlavním zdrojem přesto zůstává OddsPortal — rozhodnuto záměrně, aby se zátěž
rozložila a BetExplorer nenesl i předzápasové kurzy, když už nese výsledky
a historické kurzy. BetExplorer se ptá **jen na zápasy, ke kterým OddsPortal
nic nestáhl**, a jen na ty, které ještě nezačaly.

Všechny cesty zálohy jsou čisté. Výpis ligy ukazuje jen aktuální kalendářní
měsíc; jiný měsíc nabízí stránka jen přes zakázaný `?month=`. Noční zápasy
posledního dne v měsíci (v zóně stránky už patří do dalšího) se proto hledají
na stránkách jejich domácích týmů — stejně jako výsledky po přelomu měsíce.

### Výpadek zdroje se nepolluje

Když zdroj neodpovídá — výpadek celého webu, nebo výpis, který dočasně
neukazuje nic —, krok skončí chybou a zkusí se **znovu jednou, později**, ne
smyčkou dotazů po minutě. Opakované dotazy na server, který má potíže,
nic neurychlí.

### Zpětné stahování se dělí od denního běhu

Historické kurzy jsou vstup pro backtesty, ne pro sázení — nemusí se tedy
stahovat denně. Jsou proto **mimo denní fáze** a pouští se dávkou. Rozdíl není
kosmetický: při denním režimu se každý zápas stahoval třikrát za sezónu,
v dávkovém **jednou**.

---

## Čeho se projekt nedopouští

* **neschovává automatizaci před stránkou.** Headless prohlížeč hlásí
  `navigator.webdriver` pravdivě. Přepínač, který to schovával, byl z kódu
  **odstraněn** — bylo změřeno, že na funkci nezáleží, takže to byl řádek
  s nulovým přínosem a nenulovou cenou na obhajobu. ⚠️ Hlavička `User-Agent`
  ale automatizaci nepřizná: prohlížeč posílá řetězec běžného desktopového
  Chromu, klienti přes `requests` obecné `Mozilla/5.0`;
* **neobchází žádnou platební ani přihlašovací bránu.** Všechna čtená data jsou
  veřejně zobrazená bez účtu;
* **nevolá zakázané endpointy** (viz výš);
* **neběží v mnoha vláknech ani z více adres.** Dotazy jdou sekvenčně, z jednoho
  stroje.

⚠️ **A hlavně, řečeno naplno: nízké riziko je dané objemem a tempem, ne
neviditelností.** Stránky si o návštěvě sbírají analytiku včetně nahrávání
relací, takže headless klient, který scrolluje v pravidelných intervalech
a pak navštíví šestnáct stránek přesně po dvou sekundách, je v jejich datech
rozpoznatelný vzorec. Nikdo se do toho nemá důvod dívat — ale „nepozná se to"
tvrdit nelze a tenhle projekt to netvrdí.

🔴 **Zůstává, co tahle rozvaha neřeší:** podmínky užití komerčních webů typicky
zakazují automatizovaný přístup bez ohledu na `robots.txt`. To respektování
`robots.txt`, prodlev ani objemu nezmění. Je to vědomě přijaté riziko osobního
projektu s nepatrnou zátěží, ne doporučení.
