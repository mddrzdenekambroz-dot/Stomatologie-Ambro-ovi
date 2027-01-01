# Portál kliniky

Zkušební nasazení pro Stomatologii Ambrožovi na Vercelu. Všechny stránky obsluhuje funkce v souboru `api/index.py`. Veřejný adresář obsahuje jen pravidla pro vyhledávače. Nový účet získá přístup teprve po schválení správcem. Práva vidět a spravovat týmové oddíly se ověřují na serveru.

## Nastavení

Použijte samostatné soukromé úložiště Vercel Blob v EU a aktivujte citlivé proměnné pouze pro produkční prostředí. `PORTAL_STATE_KEY` je náhodný šifrovací klíč o 32 bajtech v hexadecimálním tvaru. `PORTAL_SETUP_HASH` je SHA-256 jednorázového aktivačního kódu zapsaného velkými písmeny. Připojení úložiště dodá `BLOB_READ_WRITE_TOKEN`. Žádná z těchto hodnot nepatří do repozitáře. Při dalším nasazení zachovejte klíč i úložiště.

Prázdnou instalaci lze založit jen při explicitním nastavení `PORTAL_ALLOW_SETUP=1`. Po aktivaci tuto hodnotu odstraňte a znovu nasaďte. Bez ní chybějící stav neotevře registraci nového správce.

Po aktivaci otevřete Vedení kliniky a zkontrolujte evidenci zaměstnanců a modelová data ostatních oddílů. Zaměstnanci se hlásí na `/registrace`. Ve správě účtů lze zastavit nové registrace a upravit nebo pozastavit jednotlivé přístupy.

## Zabezpečení a pošta

Každý účet může v nabídce Zabezpečení nastavit druhý faktor TOTP a získat jednorázové záložní kódy. Další přihlášení lze ukončit. Pro nasazení s TOTP používejte pouze verze podporující druhý faktor.

Gmail SMTP používá šifrované spojení na portu 465. V produkci nastavte pouze v prostředí Vercelu citlivé proměnné `ATTENDANCE_FROM` (účet Gmail), `ATTENDANCE_TO` (účetní), `ATTENDANCE_CC` (kopie) a `GMAIL_APP_PASSWORD` (16 znaků, heslo aplikace Google). Znovu nasaďte a otevřete Odeslané výkazy → Ověřit SMTP. Kontrola neodesílá zprávu. Záznam o odeslání se uloží před předáním obsahu. Nejasný výsledek zkontrolujte ve složce Odeslané. Samostatné soubory HTML jsou ukázkové a nepřipojují se k SMTP.

## Můj profil a připomínky

Každý přihlášený uživatel má na hlavní stránce dlaždici **Můj profil** (`/#profil`). Kontaktní e-mail a telefon změní po zadání současného hesla a případně druhého faktoru. Přihlašovací jméno se nemění, i když původně obsahovalo e-mail. Změna se projeví v kontaktech účtu ve správě přístupů. Pracovní pozice, oprávnění a karty v evidenci zaměstnanců se tím nemění.

Připomínky docházky a obědů jsou zpočátku vypnuté. Pro každou zvlášť zvolte pracovní dny a ranní nebo odpolední čas. Víkendy a české svátky se vynechávají. Po začátku vybraného intervalu se připomínka zobrazí v portálu. Tlačítko **Dnes skrýt** platí pro tuto připomínku do půlnoci. Docházka vyžaduje oprávnění k osobnímu výkazu. Portál zohledňuje dnešní uložený zápis, plánované volno a odeslání měsíčního výkazu. Na webu jídelny se objednává samostatně, proto portál nemůže podle skutečné objednávky připomínku obědů vypnout.

Pro mobilní oznámení zvolte **Nastavit zařízení**, připojte osobní telefon a povolte oznámení v prohlížeči. Na iPhonu otevřete portál z ikony přidané na plochu. V profilu u dané připomínky zaškrtněte **Také do telefonu** a uložte nastavení. Oznámení jsou určena všem připojeným zařízením účtu. Před předáním telefonu jinému uživateli zařízení odpojte. Připojením přes profil se automaticky nezapínají oznámení chatu ani úkolů.

Na Vercelu musí mít produkční prostředí nastavenou citlivou proměnnou `CRON_SECRET` s náhodným tajemstvím pro automatické ověření plánovaných úloh. Dvě úlohy v `vercel.json` běží v pracovní dny v 7 a 15 hodin UTC. V Praze jde o intervaly 8–9 a 16–17 hodin v zimě, 9–10 a 17–18 hodin v létě. Mobilní oznámení vyžaduje uložení nastavení před spuštěním úlohy. Server před odesláním uloží záznam do šifrovaného úložiště, aby opakované spuštění neposlalo připomínku dvakrát. Místní server kontroluje termíny po minutě za běhu aplikace.

## Zaměstnanci a přístup do portálu

V části **Vedení kliniky → Zaměstnanci** (`/vedeni#zamestnanci`) je jeden seznam pro oba režimy počtu křesel. Správce může přidat nebo upravit kartu, přesunout ji mezi neaktivní, obnovit nebo trvale smazat. U jmenovců se zobrazuje i pozice. Deaktivace zachová historii. Potvrzené smazání odstraní i docházku a žádosti o dovolenou na dané kartě, úkoly zůstanou bez přiřazení. Schválený měsíc je nejprve nutné znovu otevřít. Samostatný plán obsazení 2028 se spravuje odděleně. Uživatelé s právem Tým vidí jména a pozice aktivních zaměstnanců bez telefonů a e-mailů.

**Přihlašovací účet je samostatný.** Při odchodu zaměstnance pozastavte také jeho přístup v **Účty a oprávnění** (`/#ucty`). Smazání karty neodebírá účet ani osobní měsíční výkazy. Nový účet vyžaduje e-mail a telefon, starší účet bez telefonu se dál přihlásí. Kontakty pro kontrolu nové registrace vidí správci.

První správce může po osobním ověření druhého vlastníka v části **Účty a oprávnění → Posoudit → Schválit jako druhého správce** potvrdit plný přístup heslem a případným druhým faktorem. U aktivního účtu je stejné tlačítko v nabídce **Oprávnění**. Oba správci sdílejí data vedení. Původní správce může druhému přístup odebrat a účet tím pozastavit. Registrační jméno ani název pracovní pozice samy žádné oprávnění neudělují.

Při nasazení server rozpozná původních šest vzorových karet podle identifikátoru, jména a profese. Oddělí jejich docházku a dovolené a uvolní přiřazené úkoly. Při prvním uložení zachová vyřazené podklady v neveřejném záznamu `pilot-team-backup` uvnitř šifrovaného úložiště. Nové ani přejmenované karty nepřepisuje. Volitelná serverová proměnná `CLINIC_STAFF_IMPORT` přijímá JSON pole dvojic jméno a pozice pro jednorázové doplnění seznamu. Patří jen do chráněného nastavení cílového prostředí. Po prvním úspěšném uložení se import neopakuje ani při smazání karty. Po ověření uloženého importu lze proměnnou odstranit. Pro jednu výslovně určenou opravu může jeden řádek obsahovat i třetí prvek, pole dvou původních pozic. Při shodě celého jména a obou těchto pozic se sloučí pouze jednoznačná dvojice importovaných karet. Původní přiřazení zůstane v soukromé záloze `staff-merge-backup`. Oprava se neopakuje po ručních úpravách a nepřidává již smazané zaměstnance. Skutečná jména, kontakty ani exporty nepatří do repozitáře.

## Úkolníček a Týmový chat

Zelená tečka označuje uživatele s portálem v popředí. Při ztrátě spojení přestane stav platit po 55 sekundách. Informaci o psaní vidí pouze ostatní členové daného chatu, po několika sekundách nečinnosti zmizí. Rozepsaný text se neposílá. Stav je šifrovaný a oddělený od databáze kliniky. Vercel používá regionální Runtime Cache s platností 70 sekund. Při nedostupnosti této služby se použije samostatný privátní soubor s posledním stavem, který se při dalších aktualizacích průběžně promazává.

Každý aktivní účet může ve výchozím nastavení zadávat osobní úkoly a psát kolegům. Správce může obě funkce jednotlivě vypnout v Účtech a oprávněních. Osobní úkol a jeho historii vidí pouze zadavatel a řešitel, stav mění řešitel. Obsah chatu je přes portál dostupný jen účastníkům. Zprávy se obnovují při otevřené konverzaci. Konverzace i úkoly se ukládají do databáze kliniky. Nepoužívejte je pro údaje o pacientech nebo hesla.

### Upozornění na zprávy a úkoly

V portálu se upozornění zobrazují automaticky v aktivním okně. Novou zprávu dostanou ostatní oprávnění členové konverzace. U nového úkolu dostane upozornění řešitel. Klepnutí otevře danou konverzaci nebo úkol. Volby pro zprávy a úkoly můžete změnit zvlášť pro portál a pro mobilní oznámení.

Na každém osobním zařízení otevřete v chatu nebo úkolníčku **Upozornění**, zvolte **Povolit na tomto zařízení** a potvrďte žádost prohlížeče. Ve sloupci **Na zařízení** vyberte zprávy a úkoly, uložte nastavení a vyzkoušejte oznámení na všech svých zařízeních. Obědy se zapínají v profilu. Ve Windows nainstalujte portál v Edge nebo Chromu a v systému povolte bannery oznámení. Na Androidu použijte Chrome. Na iPhonu nebo iPadu s verzí 16.4 a vyšší nejprve v Safari přes nabídku Sdílet přidejte portál na plochu a spusťte ho z ikony. Každý telefon potřebuje vlastní souhlas. Doručení ovlivňuje připojení, systémová oprávnění a režim soustředění.

Systémová oznámení mají obecný text a chodí i po odhlášení. Na sdíleném zařízení je nezapínejte. V nabídce Upozornění lze odpojit jednotlivé zařízení nebo všechna zařízení účtu. Portál uchovává nejvýše 20 posledních odkazů na události na účet a šifrované odběry. Klíče pro Web Push se automaticky vytvoří při prvním nastavení ve stejném soukromém úložišti jako ostatní data. Pro zprávy a úkoly se o oznámení požádá až po úspěšném uložení. Pokud služba doručení selže, zpráva i úkol zůstávají přístupné v portálu.

## Docházka a sklad

Gmail posílá jedinou přílohu PDF, kterou server sestavuje z ověřených řádků výkazu. CSV zůstává k samostatnému stažení.

Nové měsíční výkazy používají půlhodinové intervaly. Oběd mezi 12 a 13 hodinou se do pracovní doby započte jednou v rozsahu směny. Dříve odeslané výkazy ponechávají původní hodnoty. Podrobný postup pro Gmail najdete v portálu v části Odeslané výkazy nebo na cestě `/navod-gmail.pdf`.

### Skenování ve skladu

Otevřete **Sklad a nákupy → Kamerou** na `/vedeni#sklad` (správce) nebo **Sklad** na `/#stock` (zaměstnanec). Povolte kameru na webu HTTPS. Zaberte jediný EAN-8 nebo EAN-13 včetně bílých okrajů. Při neostrém obrazu oddalte telefon, vyberte jiný zadní objektiv, případně přisviťte. Prohlížeč musí dané ovládání zpřístupnit. Čtečka nejprve požádá o zadní kameru a po ruční změně si na tomto zařízení zapamatuje vybranou kameru. Po načtení, skrytí stránky nebo po 90 sekundách ji vypne.

Volba **Z fotky** načte snímek z telefonu. Lze také zadat číslo ručně nebo hardwarovou čtečkou a potvrdit klávesou Enter. Kontroluje se délka a kontrolní číslice. Snímky zůstávají na zařízení. Pokud prohlížeč nemá funkční `BarcodeDetector`, kód zpracuje [zabudovaná čtečka ZXing](api/_clinic/ui/ean-reader/README.md).

### Nákup podle EAN

Pouze správce vidí ceny a košík. Při skenování ve vedení se veřejné vyhledávání dotáže na samotný EAN u Medplus, TOPDENTAL Česko, Dentalversender a Edenta. Každý obchod se kontroluje bez přihlášení, nejvýše první nalezený produkt. Nová automatická nabídka musí mít shodný EAN, jednoznačnou cenu v podporované měně a údaj o dostupnosti skladem. Pokud se shodu nepodaří ověřit, použijte odkazy na vyhledávání u dodavatelů. Neznámý EAN lze přiřadit k materiálu nebo založit novou kartu. Zaměstnanecká čtečka kontroluje pouze sklad a k úpravám potřebuje právo spravovat sklad.

Po kontrole varianty a počtu kusů upravte počet balení a zvolte **Do košíku kliniky**. U nízkých zásob vychází návrh z dvojnásobku minima, pokud jedna skladová jednotka odpovídá jednomu balení. U ostatních položek a otevřených objednávek začíná na jednom balení. V košíku se při opakovaném vložení téhož EAN u stejného dodavatele počet nahradí. Košík se ukládá s daty vedení, seskupuje zboží podle obchodů a ceny sčítá samostatně podle měn. Položky bez ceny se do částky nezapočítají.

**Otevřít výrobek** vede do obchodu. Tam ověřte konečnou cenu, DPH, dopravu a dostupnost, vložte zboží do svého košíku a potvrďte objednávku. Přenos do košíků dodavatelů není automatický. Portál zboží neobjednává a jeho vlastní košík nemění zásoby ani evidenci objednávek.

V **Ceny a e-shopy** lze dál ukládat odkazy na konkrétní zboží nebo zadávat neveřejné ceny ručně. Automatická kontrola uložených nabídek s odkazem běží při otevření skladu po 24 hodinách. Uložená cena může být starší. Samostatný návrh nákupu lze exportovat do CSV.

### Katalog dodavatelů

Správce otevře **Sklad a nákupy → Katalog dodavatelů** na `/vedeni#katalog`. Hledání funguje i bez diakritiky, podle názvu, části odkazu nebo kódu z odkazu. Lze vložit i celou adresu z katalogu. Filtry omezí výsledky na konkrétní obchod nebo na odkazy bez názvu. U těchto odkazů se zobrazuje text z adresy výrobku. Po načtení EAN je dostupné také tlačítko **Hledat podle názvu v katalogu**. Pokud se EAN z obchodu liší, portál na rozdíl upozorní a nenabídne nákup podle jiného kódu.

Katalog obsahuje odkazy z veřejných map webů Medplus, TOPDENTAL Česko a Dentalversender k uvedenému dni. Edentu lze prohledat samostatně přes odkaz do e-shopu. Úplnost sortimentu, aktuální dostupnost ani smluvní ceny nelze z map zjistit. **Zjistit cenu** načte veřejné údaje vybraného výrobku, pokud je obchod poskytuje. **Připojit nabídku ke skladu** předvyplní odkaz a obchod u vybraného materiálu. Změnu uložte až po kontrole balení.

Pro aktualizaci připravte mimo repozitář tři soubory XML podle `python tools/build_catalog.py --help` a spusťte `python tools/build_catalog.py ADRESÁŘ --updated RRRR-MM-DD` s datem získání dat. Soubory `api/_clinic/catalog_data/catalog.zlib.*` zahrňte do soukromé serverové části každého nasazení a restartujte aplikaci. Do Gitu ani veřejné části webu je nevkládejte. Bez těchto souborů portál oznámí, že katalog není nahraný. Hledání přes `POST /api/catalog` vyžaduje oprávnění správce a nemění uložená data kliniky.

### Ověření čtečky a nákupů

Testy vyžadují Python 3.12, závislosti projektu, Python Playwright a Chromium (systémové `chromium` nebo `python -m playwright install chromium`). Spusťte `python -m unittest discover -s tests -v`. Testy používají dočasná data a simulované odpovědi obchodů.

Pro kontrolu na telefonu vyzkoušejte známý obal v dobrém světle, změnu objektivu, zastavení kamery, načtení fotky a opakovaný sken. Zkontrolujte kód, balení a měnu. Vložte dvě balení do košíku kliniky, obnovte stránku, ověřte počet a zkušební řádek odeberte. Nevytvářejte objednávku. Ve skladu zaměstnance ověřte, že se po stejném skenu ceny ani košík nezobrazí.

## Omezení pilotu

Používejte pouze testovací údaje. Souběžné změny mají ochranu proti přepsání. Při konfliktu obnovte stránku a změnu zopakujte. Ukládá se jediná šifrovaná kopie stavu, nejvýše 32 MiB před kompresí. Pro skutečný provoz zajistěte databázi, zálohování a posouzení zabezpečení a ochrany osobních údajů. Ekonomika obsahuje ukázkový model. Po konfiguraci SMTP se výkazy z účtů odesílají na skutečné adresy. Automatické objednávky jídel a upozornění v této verzi neběží.

## Mobilní instalace

Odkaz `/#mobil` otevře postup pro telefon i QR kód. Na Androidu 8 a novějším lze nainstalovat podepsaný soubor `/mobil/Ambroz-portal.apk`. Na iPhonu a iPadu otevřete portál v Safari a zvolte Sdílet → Přidat na plochu. Přístup k datům vyžaduje přihlášení a internet. Oznámení se povolují zvlášť. Portál eviduje první zobrazení nabídky u každého účtu, trvalý odkaz zůstává dostupný.

Zdrojový kód pro Android je v adresáři `android`. Při sestavení použijte Android SDK 35 a zkopírujte `api/_clinic/znak-192.png` do `android/res/drawable-xxxhdpi/clinic_icon.png`. Aplikace spouští portál v podporovaném prohlížeči. Pro aktualizaci APK zvyšte versionCode a zachovejte podpisový klíč mimo repozitář i nasazení. Před publikací zkontrolujte podpis, otisk certifikátu v `assetlinks.json`, kontrolní součet APK a adresu portálu v aplikaci i QR kódu.

## Diář HoboSoft

V části `/#diar` se zobrazuje diář. Správce přiděluje zobrazení obsazenosti (`diar`) a zvlášť přenos na recepci (`edit_diar`) přes Účty a oprávnění. Přístup do HoboSoftu má vlastní přihlášení. Oprávnění v portálu ho nenahrazuje.

Stažitelný doplněk pro Chrome a Edge obsahuje zdrojové soubory v `api/_clinic/diar.zip`. Návod je v POSTUP.txt. Po spárování vybrané karty se kontroluje vykreslená časová mřížka přibližně po minutě. Na server se přenáší jen poslední přehled dnů, intervalů a čísel sloupců. Při změně období je potřeba nový náhled. Přesun vyžaduje otevření správné návštěvy v HoboSoftu, kontrolu pacienta, potvrzení předvyplnění a ruční uložení v originálním formuláři.

Jde o pilotní propojení přes zobrazenou stránku. Změny rozložení v HoboSoftu mohou vyžadovat úpravu doplňku. Před použitím na recepci ověřte přesnost přenosu na zkušebním rozvrhu. Prázdné místo nepotvrzuje dostupnost křesla.

## Ceníky

V části `/#ceniky` lze otevřít k tisku nebo stáhnout [základní ceny kliniky](https://www.ambroz-dental.cz/cenik/) po oborech i společně. Správce má přístup automaticky. Zaměstnancům jej povolí v části Účty a oprávnění zaškrtnutím volby Ceníky (`ceniky`). Pracovní pozice přístup neuděluje.

PDF v `api/_clinic/ceniky/` platí od 1. 10. 2026 do 30. 9. 2027. Portál mimo toto období zobrazí upozornění podle pražského času. Ceny se z webu neaktualizují automaticky. Při změně nahraďte všechny čtyři soubory včetně společného `vse.pdf` a upravte údaje o platnosti a počtech položek v `ui/screen.js`.

## Vzory zaměstnaneckých dokumentů

Ve Vedení kliniky → Tým → Vzory dokumentů jsou pro správce k dispozici dva editovatelné Word dokumenty: všeobecné prohlášení o mlčenlivosti a pracovní náplň zubní instrumentářky. Stahují se ze serveru bez automatického doplnění osobních údajů. Před podpisem doplňte údaje zaměstnance, zástupce zaměstnavatele a datum účinnosti a zkontrolujte náplň podle pozice a odborné způsobilosti.

Složka `api/_clinic/vzory/` obsahuje pouze nevyplněné vzory. Do repozitáře ani do modelových dat portálu neukládejte podepsané dokumenty či dokumenty s osobními údaji. Přímé stažení z portálu je omezeno na přihlášeného správce.

### Pracovní manuál

Pro nasazení s manuálem přidejte do soukromé části balíčku soubory `api/_clinic/private/manual.json` a `api/_clinic/private/Pracovni_manual_A5.pdf`. Oba patří pouze do serverové funkce. Adresář `private` je vyloučený z Gitu a při dalším nasazení je nutné soubory zachovat. Portál zobrazuje dlaždici po přihlášení, pokud je k dispozici JSON s kapitolami. Přístup k textu, obrázkům i původnímu PDF vyžaduje aktivní účet kliniky.
