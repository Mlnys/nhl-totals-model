# Metoda — jak se v tomhle projektu rozhoduje

Tenhle dokument popisuje **postup**, ne výsledky. Konkrétní čísla, natrénovaný
model ani výběrové pravidlo součástí repozitáře nejsou (viz README); to, co
zbývá, je ale přenositelnější — je to soubor pravidel, která vznikla
z omylů, jež se na tomhle projektu opravdu staly.

---

## 1. Měřítko pokroku nesmí být totéž co kritérium úspěchu

Kritérium projektu je návratnost. Jenže návratnost se měří na **vybraných
sázkách**, kterých je řádově stovky za sezónu, a rozptyl jedné sázky je velký.
Směrodatná chyba je pak tak veliká, že rozdíly mezi variantami v ní zmizí.

**Co se stalo, když se to přehlédlo:** ladění filtrů přes mřížku desítek
kombinací vybralo tu s nejvyšší návratností na ladicí sezóně. Na další sezóně
doručila zlomek toho, co slibovala. Není to smůla — je to aritmetika:
**maximum ze stovky zašuměných odhadů je systematicky nadhodnocené**, a to
o víc, než kolik celý hledaný efekt dělá. Mřížka byla jemnější než měřítko.

**Náprava:** jako měřítko pokroku slouží **log-loss proti de-vigovanému trhu**,
počítaný na *všech* dvojicích (zápas, linie), ne jen na vybraných sázkách. Má
o řád víc pozorování, takže pozná zlepšení, které by návratnost utopila v šumu.
Návratnost zůstala kritériem go/no-go, ale **přestala být měřítkem pokroku**.

⚠️ Vedlejší, ale podstatné: trh je v tomhle srovnání **soupeř, ne pravda**.
Otázka „je model lepší než trh" má odpověď, kterou jde změřit; otázka „je model
dobrý" ne.

## 2. Vyhodnocuje se jen dopředu v čase

Model se pro každou vyhodnocovanou sezónu trénuje **výhradně na sezónách před
ní** (walk-forward). Rotace sezón (natrénuj na čtyřech, vyhodnoť na páté) se
používá jen jako **diagnostika stability** a hlásí se odděleně — kritérium
rozhodovat nesmí, a to ze tří konkrétních důvodů:

* kurzy nejsou napříč sezónami táž veličina (jeden zdroj si mezi sezónami
  změnil výchozí agregaci a scrape to převzal),
* sázkovky se v čase zpřesňují, takže edge vytěžitelný dřív nemusí být
  vytěžitelný dnes — chronologické vyhodnocení to zachytí, rotace to zprůměruje
  pryč,
* mění se i délka sezóny.

**Ladění filtrů je součást modelu, ne nastavení.** Pokud se ladí, musí se ladit
**vnořeně** — na poslední sezóně tréninkového okna, ne na té, na které se pak
měří.

## 3. Počet zkoušených variant patří k výsledku stejně jako interval spolehlivosti

Když se projde dvacet kombinací featur a vybere ta nejlepší, dolní mez intervalu
se dostane nad nulu skoro jistě — a nebude to nic znamenat.

Proto:

* **kombinace featur se nevybírají podle návratnosti**, ale podle kalibrace
  (bod 1). Návratnost se změří až na vítězi, **jednou**;
* **zapisuje se, kolik variant se zkusilo**. Nástroj to vrací sám, aby to
  nezáviselo na tom, jestli si to někdo pamatuje;
* mřížka hledání se drží **schválně malá**. Každá další kombinace zvyšuje
  šanci, že vyhraje šum.

## 4. Předregistrace — a co dělat, když se její pravidlo spustí

U rozhodujících testů se **předem** zapíše hypotéza, seznam testů, rozhodovací
pravidla a věta „co tenhle test NEumí".

🔴 **Poučení, které stálo nejvíc:** předregistrace má smysl jen tehdy, když se
její pravidlo respektuje i ve chvíli, kdy vyjde nepohodlně. Na tomhle projektu
se jednou hlavní test vyslovil proti hypotéze, práce ale pokračovala dalším,
nepředregistrovaným testem — a ten závěr obrátil. Výsledek může být správný;
**ověřený není**, a tak je i zapsaný. Dokud ho nepotvrdí nezávislá data, nesmí
se o něm mluvit jako o ověřeném.

## 5. Interval spolehlivosti se počítá na správné jednotce

Bootstrap se dělá **klastrovaně po zápasech**, ne po sázkách. U variant, kde na
jeden zápas připadají dvě sázky, by šlo o závislá pozorování a interval by vyšel
**falešně úzký**.

Ze stejného důvodu se simulace sezóny losují **po hracích dnech**: sázky téhož
dne jsou mírně kladně korelované, takže losování po sázkách by propad
**podhodnotilo** — a u propadu se nemá chybovat směrem dolů.

⚠️ **U hraničních výsledků se přeměří přes víc losování.** Jeden výsledek vyšel
s jedním seedem těsně nad nulou a s ostatními na nule; první číslo by se jinak
vydávalo za splněné kritérium.

## 6. Měřit, ne odhadovat — a měřit na celém rozsahu

Několik závěrů v tomhle projektu bylo **špatně, protože se odhadovaly z názvu
nebo ze vzorku z jednoho konce**:

| domněnka | jak to bylo doopravdy |
|---|---|
| sloupec `…_mismatch_…` je interakce | je to **rozdíl** — v modelu, které obě složky má, nemůže přidat skoro nic |
| `travel_diff` je „domácí − hosté" | je to **opačně**; kdo ji vezme podle názvu, dostane ji obrácenou |
| tabulka kurzů drží maximum | jednu sezónu ano, jinou **průměr** — zdroj si mezi sezónami změnil výchozí zobrazení |
| jeden ze zdrojů kurzů funguje | scraper byl **tiše rozbitý**; nespadl, jen vracel prázdno |

🔴 **Společný jmenovatel: ani jedna z těch vad by nespadla.** Vrátily by číslo,
podle kterého by se někdo zařídil. Proto platí pravidlo **„ověřit, teprve pak
měnit"** — a u scrapovaných zdrojů **vzorek přes celý rozsah**, ne jen ze
současnosti.

## 7. Dvě kopie téhož výpočtu se rozejdou. Vždycky.

Nejdražší chyba projektu: tentýž výpočet byl ve dvou souborech, jeden z nich se
opravil a druhý ne. **Nic to neohlásilo** — backtest ukazoval sázky, které
produkce nikdy nenavrhne.

Odtud plynou konstrukční pravidla:

* **jediný zdroj pravdy pro každý výpočet.** Výběrové pravidlo, převod
  wide→long, losování pro simulace i agregace kurzů žijí každý na jednom místě
  a volá je odtud trénink i produkce;
* **agregace patří do kódu, ne do dat.** „Vezmi nejlepší kurz" není vlastnost
  zdroje, ale rozhodnutí — zapečené v datech nebo ve view se nedá přezkoumat
  a jeho změna není vidět v diffu;
* **notebooky nesmějí počítat.** Jsou to prototypy; logika je v modulech
  a notebook ji jen volá. **Hlídá to test**, který notebook rozebere a zařve,
  když v něm najde definici funkce, cyklus nebo výpočet;
* **referenční dokumentace se negeneruje ručně.** Ruční kopie docstringů je
  tatáž duplicita, jen zákeřnější: rozpor nic nespustí, jen se podle něj někdo
  zařídí.

## 8. Kontrola, která nikdy nesvítila červeně, ověřená není

Každá pojistka v projektu se ověřuje **v obou směrech**: že projde na dobrých
datech *a* že selže na podstrčené vadě.

Příklady, které se takhle ověřily: kontrola pokrytí dat (podstrčené chybějící
zápasy), hlídač smíchaných trhů (známý historický případ), kontrola dokumentace
(podstrčené přejmenování funkce), kontrola úniku do repozitáře (podstrčená
naměřená čísla).

**Autoritou na to, co má existovat, je nezávislý zdroj — ne počet řádků.**
Bez něj se „máme nula zápasů" nedá odlišit od „nic se ještě nehrálo" a od
„scraper je rozbitý".

⚠️ A obráceně: **kontrola, která svítí pořád, je kontrola, na kterou se přestane
koukat.** Proto se čerstvá díra v datech nehlásí jako díra, monitoring
neblokuje běh a zastaralá dokumentace nezakazuje sázet. Stalo se to i tak:
kontrola dokumentace zčervenala každý den jen proto, že generovaný soubor
nesl datum vygenerování — a opravit se to muselo dřív, než si na ni někdo
zvykne nekoukat.

## 9. Propad není konečná ztráta

Poslední bod je o čtení výsledků, ne o jejich výpočtu, a plete se nejčastěji.

**Propad** je nejhlubší propadnutí od průběžného vrcholu. I ve scénáři, kdy
pravidlo nefunguje vůbec, je medián konce sezóny nula — a přesto jsou propady
hluboké, protože při kurzu pod dva stojí prohra celou jednotku a výhra
přinese jen zlomek.

Z toho plyne:

* velikost sázky se volí tak, aby byl přijatelný **nejhorší** scénář, ne aby
  byl co nejvýnosnější ten optimistický;
* sázka se **nezvyšuje po sérii proher** — to je spolehlivý způsob, jak
  z dočasného propadu udělat trvalý;
* sázka se **nezvyšuje ani po dobré sezóně**. Jedna sezóna není důkaz;
* **spouští jen propad, ne průběžný zisk.** Dolní okraj pásu zisku je *bodový*
  percentil: platí pro jeden pohled. Kdo se dívá po každém běhu, protne ho
  mnohem častěji — změřeno, a je to většina cest, i když je všechno v pořádku.

🔴 **Skutečné riziko není ruina, ale že se to nedozvíme.** Sezóna končící mírně
v plusu je slučitelná s tím, že pravidlo funguje, i s tím, že nefunguje vůbec.
Kolik dat je potřeba na rozhodnutí, se dá spočítat **dopředu** — a mělo by se,
než se začne.

## 10. Ověřeno na historii neznamená ověřeno naživo

Pipeline se před sezónou ověřovala proti dohraným sezónám. Tam byla všechna
data hotová a všechny zdroje úplné — a právě proto se na nich nemohla
projevit celá skupina vad, které přinesly první dny živé sezóny: hlavička
data „dnes / zítra" bez roku, stránka zdroje náhodně v jiném jazyce, sezóna
bez jediného odehraného zápasu, tým bez zápasu, zdroj, který včerejší zápas
ještě nevydal, výsledková stránka, která v běžící sezóně ukazuje jen
aktuální měsíc.

Pomohlo, že pravidlo prvních několik týdnů sezóny ze své podstaty nesází:
pipeline běžela naostro, ale bez peněz. Z toho období zůstala tři pravidla:

* **každý krok, který nic nevyrobil, musí selhat nahlas.** Několik vad se
  neprojevilo pádem, ale tichým „hotovo" — kontrola, která svítila zeleně
  i při nule nalezených záznamů, a stahování, které skončilo úspěšně, když
  zdroj nevypisoval vůbec nic;
* **tolerance jen spolu s kontrolou.** Když se spojení zdrojů povolí, aby
  zpožděný zdroj neshodil celý běh, musí za ním stát kontrola úplnosti, která
  v den sázky zastaví všechno. Samotná tolerance udělá z hlasité chyby
  tichou;
* **oprava se ověřuje i na tom, co nemění.** Jedna oprava přidala do
  konfigurace novou sekci doprostřed jiné a tím jí sebrala klíč; ověřovací
  testy ten krok nespouštěly, takže to odhalil až další ostrý běh. Od té doby
  kontrola přečte každý klíč konfigurace, na který se kód ptá.
