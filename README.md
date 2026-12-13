# Portál kliniky

Zkušební nasazení pro Stomatologii Ambrožovi na Vercelu. Všechny stránky obsluhuje funkce v souboru `api/index.py`. Veřejný adresář obsahuje jen pravidla pro vyhledávače. Nový účet získá přístup teprve po schválení správcem. Práva vidět a spravovat týmové oddíly se ověřují na serveru.

## Nastavení

Použijte samostatné soukromé úložiště Vercel Blob v EU a aktivujte citlivé proměnné pouze pro produkční prostředí. `PORTAL_STATE_KEY` je náhodný šifrovací klíč o 32 bajtech v hexadecimálním tvaru. `PORTAL_SETUP_HASH` je SHA-256 jednorázového aktivačního kódu zapsaného velkými písmeny. Připojení úložiště dodá `BLOB_READ_WRITE_TOKEN`. Žádná z těchto hodnot nepatří do repozitáře. Při dalším nasazení zachovejte klíč i úložiště.

Po aktivaci otevřete Vedení kliniky a zkontrolujte modelová data. Zaměstnanci se hlásí na `/registrace`. Ve správě účtů lze zastavit nové registrace a upravit nebo pozastavit jednotlivé přístupy.

## Omezení pilotu

Používejte pouze testovací údaje. Souběžné změny mají ochranu proti přepsání. Při konfliktu obnovte stránku a změnu zopakujte. Ukládá se jediná šifrovaná kopie stavu, nejvýše 32 MiB před kompresí. Pro skutečný provoz zajistěte databázi, zálohování a posouzení zabezpečení a ochrany osobních údajů. Ekonomika obsahuje ukázkový model. Příjemci pošty jsou zkušební adresy. Automatická objednávka jídel, upozornění a SMTP v této verzi neběží.
