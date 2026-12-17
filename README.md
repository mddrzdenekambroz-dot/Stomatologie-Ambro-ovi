# Portál kliniky

Zkušební nasazení pro Stomatologii Ambrožovi na Vercelu. Všechny stránky obsluhuje funkce v souboru `api/index.py`. Veřejný adresář obsahuje jen pravidla pro vyhledávače. Nový účet získá přístup teprve po schválení správcem. Práva vidět a spravovat týmové oddíly se ověřují na serveru.

## Nastavení

Použijte samostatné soukromé úložiště Vercel Blob v EU a aktivujte citlivé proměnné pouze pro produkční prostředí. `PORTAL_STATE_KEY` je náhodný šifrovací klíč o 32 bajtech v hexadecimálním tvaru. `PORTAL_SETUP_HASH` je SHA-256 jednorázového aktivačního kódu zapsaného velkými písmeny. Připojení úložiště dodá `BLOB_READ_WRITE_TOKEN`. Žádná z těchto hodnot nepatří do repozitáře. Při dalším nasazení zachovejte klíč i úložiště.

Prázdnou instalaci lze založit jen při explicitním nastavení `PORTAL_ALLOW_SETUP=1`. Po aktivaci tuto hodnotu odstraňte a znovu nasaďte. Bez ní chybějící stav neotevře registraci nového správce.

Po aktivaci otevřete Vedení kliniky a zkontrolujte modelová data. Zaměstnanci se hlásí na `/registrace`. Ve správě účtů lze zastavit nové registrace a upravit nebo pozastavit jednotlivé přístupy.

## Zabezpečení a pošta

Každý účet může v nabídce Zabezpečení nastavit druhý faktor TOTP a získat jednorázové záložní kódy. Další přihlášení lze ukončit. Pro nasazení s TOTP používejte pouze verze podporující druhý faktor.

Gmail SMTP používá šifrované spojení na portu 465. V produkci nastavte pouze v prostředí Vercelu citlivé proměnné `ATTENDANCE_FROM` (účet Gmail), `ATTENDANCE_TO` (účetní), `ATTENDANCE_CC` (kopie) a `GMAIL_APP_PASSWORD` (16 znaků, heslo aplikace Google). Znovu nasaďte a otevřete Odeslané výkazy → Ověřit SMTP. Kontrola neodesílá zprávu. Záznam o odeslání se uloží před předáním obsahu. Nejasný výsledek zkontrolujte ve složce Odeslané. Samostatné soubory HTML jsou ukázkové a nepřipojují se k SMTP.

## Úkolníček a Týmový chat

Zelená tečka označuje uživatele s portálem v popředí. Při ztrátě spojení přestane stav platit po 55 sekundách. Informaci o psaní vidí pouze ostatní členové daného chatu, po několika sekundách nečinnosti zmizí. Rozepsaný text se neposílá. Stav je šifrovaný a oddělený od databáze kliniky. Vercel používá regionální Runtime Cache s platností 70 sekund. Při nedostupnosti této služby se použije samostatný privátní soubor s posledním stavem, který se při dalších aktualizacích průběžně promazává.

Každý aktivní účet může ve výchozím nastavení zadávat osobní úkoly a psát kolegům. Správce může obě funkce jednotlivě vypnout v Účtech a oprávněních. Osobní úkol a jeho historii vidí pouze zadavatel a řešitel, stav mění řešitel. Obsah chatu je přes portál dostupný jen účastníkům. Zprávy se obnovují při otevřené konverzaci. Konverzace i úkoly se ukládají do databáze kliniky. Nepoužívejte je pro údaje o pacientech nebo hesla.

### Upozornění na zprávy a úkoly

V portálu se upozornění zobrazují automaticky v aktivním okně. Novou zprávu dostanou ostatní oprávnění členové konverzace. U nového úkolu dostane upozornění řešitel. Klepnutí otevře danou konverzaci nebo úkol. Volby pro zprávy a úkoly můžete změnit zvlášť pro portál a pro mobilní oznámení.

Na svém telefonu otevřete zvonek **Upozornění**, zvolte **Povolit na tomto zařízení** a potvrďte žádost prohlížeče. Poté zvolte **Poslat zkušební oznámení**. Na Androidu použijte Chrome. Na iPhonu nebo iPadu s verzí 16.4 a vyšší nejprve v Safari přes nabídku Sdílet přidejte portál na plochu a spusťte ho z ikony. Každý telefon potřebuje vlastní souhlas. Doručení ovlivňuje připojení, systémová oprávnění a režim soustředění.

Mobilní oznámení mají obecný text a chodí i po odhlášení. Na sdíleném zařízení je nezapínejte. V nabídce Upozornění lze odpojit jednotlivé zařízení nebo všechna zařízení účtu. Portál uchovává nejvýše 20 posledních odkazů na události na účet a šifrované odběry. Klíče pro Web Push se automaticky vytvoří při prvním nastavení ve stejném soukromém úložišti jako ostatní data. Pro zprávy a úkoly se o oznámení požádá až po úspěšném uložení. Pokud služba doručení selže, zpráva i úkol zůstávají přístupné v portálu.

## Docházka a sklad

Gmail posílá jedinou přílohu PDF, kterou server sestavuje z ověřených řádků výkazu. CSV zůstává k samostatnému stažení.

Nové měsíční výkazy používají půlhodinové intervaly. Oběd mezi 12 a 13 hodinou se do pracovní doby započte jednou v rozsahu směny. Dříve odeslané výkazy ponechávají původní hodnoty. Podrobný postup pro Gmail najdete v portálu v části Odeslané výkazy nebo na cestě `/navod-gmail.pdf`.

Čtečka a ruční vstup přijímají EAN-8 a EAN-13. Kamera potřebuje HTTPS, souhlas uživatele a podporu BarcodeDetector v prohlížeči. Snímky zůstávají na zařízení. Skladníci vidí zásobu a kódy, k úpravám je nutné právo spravovat sklad. Ceny a tlačítka pro nákup jsou dostupné pouze správci. Nabídky se načítají z konkrétních veřejných stránek čtyř dodavatelů bez přihlášení. Automatická kontrola běží při otevření skladu po 24 hodinách a vyžaduje uložený odkaz na produkt. U neveřejných cen použijte ruční zadání. Návrh nákupu je CSV k ruční kontrole. Portál žádné zboží neobjednává.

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
