"""Small public projections and scoped changes for an already authorized manager DB.

The caller handles session permissions, revision checks and the database transaction.
Never return a manager record or take one from the client.
"""
from collections import Counter
from datetime import date, datetime, timezone
from hashlib import sha256
import re
import secrets
import unicodedata
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import supplier_orders


_FIELDS = {
    'stock': {'qty', 'min', 'order', 'ean'},
    'devices': {'next'},
    'tasks': {'done', 'due'},
    'project': {'done', 'due'},
}
_TITLES = {
    'tasks': (
        'Objednat materiál na hygienu', 'Potvrdit termín servisní kontroly',
        'Připravit podklady pro účetní', 'Projednat návrh nové recepce',
        'Zkontrolovat expirace materiálu', 'Aktualizovat ceník',
    ),
    'project': (
        'Rozvržení šesti křesel', 'Návrh centrální recepce', 'Ověřit integraci s Hobosoftem',
        'Financování a smlouvy', 'Objednat vybavení ordinací', 'Dokončit stavební úpravy',
        'Instalace techniky a IT', 'Nábor a školení týmu', 'Kontrola provozních podmínek',
        'Zkušební provoz a otevření',
    ),
}
_CATEGORIES = (
    (r'materiál|sklad|zásob|expirac', 'Sklad a materiál'),
    (r'servis|reviz|přístroj|vybaven', 'Přístroje a vybavení'),
    (r'recepc', 'Recepce'),
    (r'školení|nábor|směn', 'Organizace týmu'),
    (r'úklid|dezinfek|steriliz', 'Úklid a sterilizace'),
)
_ROLES = {
    'Zubní lékař', 'Zubní lékařka', 'Ortodontista', 'Ortodontistka', 'Dentální hygienistka',
    'Dentální hygienista', 'Zdravotní sestra', 'Zubní instrumentářka', 'Recepční',
    'Administrativa', 'Úklid', 'Údržba', 'Asistence a recepce',
}
# The manager's material, unit, device and room fields are public labels, as in staff.js.
_PRIVATE = re.compile(
    r'@|[<>€$]|https?:|www\.|pacient|telefon|mobil|rodne cislo|diagno|nemoc|neschop|lecb|'
    r'osetren|vysetren|mzd|plat\b|odmen|salary|rozpoc|naklad|platba|cena|\b(?:czk|kc|eur)\b')
_ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}')


def _today():
    try:
        return datetime.now(ZoneInfo('Europe/Prague')).date().isoformat()
    except ZoneInfoNotFoundError:  # local Windows host without tzdata
        return date.today().isoformat()


def _label(value, fallback='', limit=96):
    if type(value) is not str or len(value) > limit or not value.isprintable():
        return fallback
    text = ' '.join(unicodedata.normalize('NFKC', value).split())
    plain = ''.join(c for c in unicodedata.normalize('NFD', text.lower())
                    if not unicodedata.category(c).startswith('M'))
    if (not text or len(text) > limit or _PRIVATE.search(plain)
            or sum(c.isdigit() for c in text) >= 5):
        return fallback
    return text


def _safe_date(value, task=False):
    if type(value) is str and re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
        try:
            year = date.fromisoformat(value).year
            if (2020 <= year <= 2099) if task else (1900 <= year <= 2199):
                return value
        except ValueError:
            pass
    return ''


def _count(value, key):
    limit = 499999 if key == 'min' else 999999
    return value if type(value) is int and 0 <= value <= limit else None


def valid_ean(code):
    """Keep leading zeroes. GS1 check digit has weight 1 at the right edge."""
    return (type(code) is str and len(code) in (8, 13) and code.isascii() and code.isdigit()
            and len(set(code)) > 1
            and sum(int(c) * (1 if n % 2 == 0 else 3)
                    for n, c in enumerate(reversed(code))) % 10 == 0)


def _validate_ean(code, taken):
    if code == '':
        return
    if not valid_ean(code):
        raise ValueError('Použijte platný kód EAN-8 nebo EAN-13 včetně kontrolní číslice.')
    if code in taken:
        raise ValueError('Tento kód EAN už používá jiná skladová položka.')


def _movement(item, action):
    amount = _count(action['amount'], 'qty')
    if action['movement'] not in ('in', 'out') or not amount:
        raise ValueError('Vyberte příjem nebo výdej a zadejte kladný celý počet jednotek.')
    qty = _count(item.get('qty'), 'qty')
    if qty is None:
        raise ValueError('Nejprve doplňte platný počet jednotek skladem.')
    if action['movement'] == 'out':
        if amount > qty:
            raise ValueError('Nelze vydat více jednotek, než je skladem.')
        return dict(qty=qty - amount)
    if qty + amount > 999999:
        raise ValueError('Zásoba by překročila limit 999 999 jednotek.')
    pending = _count(item.get('order', 0), 'order')
    if pending is None:
        raise ValueError('Nejprve zkontrolujte počet objednaných jednotek.')
    return dict(qty=qty + amount, order=max(0, pending - amount))


def _history(before, after, actor):
    history = before.get('movements')
    history = history[:20] if type(history) is list else []
    old = _count(before.get('qty'), 'qty')
    new = _count(after.get('qty'), 'qty')
    if old is not None and new is not None and old != new:
        now = datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
        history.insert(0, dict(at=now, actor=actor, delta=new-old, qty=new))
    return history[:20]


def prepare_stock(current, payload, actor):
    """Validate the manager save and preserve server-side history across dashboard saves."""
    rows = _table(payload, 'stock') or []
    taken = set()
    for row in rows:
        if type(row) is dict and 'ean' in row:
            code = row['ean']
            _validate_ean(code, taken)
            if code:
                taken.add(code)
    previous = _index(_table(current, 'stock') or [], 'stock')
    for key, row in _index(rows, 'stock').items():
        history = _history(previous.get(key, {}), row, actor)
        if history:
            row['movements'] = history
        else:
            row.pop('movements', None)


def _table(db, mod):
    if type(mod) is not str or mod not in _FIELDS:
        raise ValueError('Neznámá část portálu.')
    if type(db) is not dict:
        return None
    if mod in _TITLES:
        rows = db.get('tasks')
    else:
        ops = db.get('ops')
        rows = ops.get(mod) if type(ops) is dict else None
    return rows if type(rows) is list else None


def _index(rows, mod):
    # Hide raw IDs and make a token valid only in the module where it was issued.
    clean = [r for r in rows if type(r) is dict and type(r.get('id')) is str
             and _ID.fullmatch(r['id'])]
    counts = Counter(r['id'] for r in clean)
    output = {}
    for r in clean:
        if counts[r['id']] != 1:
            continue
        if mod in _TITLES and r.get('project') is not (mod == 'project'):
            continue
        key = sha256((mod + '/' + r['id']).encode()).hexdigest()[:32]
        output[key] = r
    return output


def _owners(db):
    team = db.get('team')
    staff = team.get('staff') if type(team) is dict else None
    roles = {}
    for row in staff if type(staff) is list else ():
        if type(row) is dict and not row.get('archived') and type(row.get('id')) is str and row['id']:
            role = _label(row.get('role'))
            roles[row['id']] = role if role in _ROLES else 'Člen týmu'
    return roles


def _task(row, mod, owners):
    title = row.get('title')
    custom = title not in _TITLES[mod]
    if custom:
        text = _label(title).lower()
        title = next((name for pattern, name in _CATEGORIES if re.search(pattern, text)),
                     'Milník rozšíření' if mod == 'project' else 'Provozní úkol')
    person = row.get('person')
    role = owners.get(person) if type(person) is str else None
    return dict(title=title, custom=custom, role=role or 'Nepřiřazeno',
                due=_safe_date(row.get('due'), task=True), done=row.get('done') is True)


def _stock_priority(r):
    if r['order']:
        return 1
    return 0 if r['qty'] is None or r['min'] is None or r['qty'] <= r['min'] else 2


def read(db, mod, edit):
    """Project public fields only. An editor may reopen a finished task."""
    rows = _table(db, mod)
    templates = list(_TITLES.get(mod, ())) if rows is not None and edit is True else []
    owners = _owners(db) if rows and mod in _TITLES else {}
    items = []
    tracked = supplier_orders.open_units(db) if mod == 'stock' else {}
    for key, row in _index(rows or [], mod).items():
        if mod == 'stock':
            name = row.get('name')
            title = 'Bryndáky' if name == 'Bryndáky pro pacienty' else _label(name, 'Materiál')
            item = dict(name=title, unit=_label(row.get('unit'), 'ks', 8),
                        qty=_count(row.get('qty'), 'qty'), min=_count(row.get('min'), 'min'),
                        order=_count(row.get('order'), 'order'))
            if tracked.get(row['id']):
                item['order'] = (item['order'] or 0) + tracked[row['id']]
                item['supplierPending'] = True
            if valid_ean(row.get('ean')):
                item['ean'] = row['ean']
        elif mod == 'devices':
            item = dict(name=_label(row.get('name'), 'Přístroj'),
                        room=_label(row.get('room'), 'Bez umístění'),
                        next=_safe_date(row.get('next')))
        else:
            if mod == 'tasks' and edit is not True and row.get('done'):
                continue
            item = _task(row, mod, owners)
        items.append(dict(id=key, **item))
    if mod == 'stock':
        items.sort(key=_stock_priority)
    elif mod == 'devices':
        items.sort(key=lambda r: r['next'] or '~')
    else:
        items.sort(key=lambda r: (mod == 'tasks' and r['done'], r['due'] or '~'))
    return dict(items=items, today=_today(), templates=templates)


def change(db, mod, action, *, actor=None):
    """Apply one validated operation in place. Validate the entire input before writing."""
    rows = _table(db, mod)
    if rows is None:
        raise ValueError('Správce musí nejdřív připravit tuto část portálu.')
    if type(action) is not dict:
        raise ValueError('Neplatný požadavek.')
    if mod in _TITLES and action.get('create') is True:
        if set(action) != {'create', 'title', 'due'} or action['title'] not in _TITLES[mod]:
            raise ValueError('Vyberte položku z nabídky.')
        due = _safe_date(action['due'], task=True)
        if not due:
            raise ValueError('Zadejte platný termín od roku 2020 do roku 2099.')
        rows.append(dict(id=secrets.token_hex(16), title=action['title'], due=due,
                         project=mod == 'project', person='', done=False, budget=0, cost=0))
        return
    fields = set(action) - {'id'}
    is_movement = mod == 'stock' and fields == {'movement', 'amount'}
    if not fields or (not is_movement and not fields <= _FIELDS[mod]):
        raise ValueError('Některá pole nelze v této části upravovat.')
    key = action.get('id')
    if type(key) is not str or not re.fullmatch('[a-f0-9]{32}', key):
        raise ValueError('Neplatný identifikátor položky.')
    item = _index(rows, mod).get(key)
    if item is None:
        raise ValueError('Položka není k dispozici. Obnovte přehled.')
    updates = _movement(item, action) if is_movement else {k: action[k] for k in fields}
    if mod == 'stock':
        if supplier_orders.open_units(db)[item['id']]:
            if updates.get('order', 0):
                raise ValueError('Položka již čeká v dodavatelské objednávce.')
            if updates.get('ean', item.get('ean')) != item.get('ean'):
                raise ValueError('EAN nelze měnit, dokud není dodavatelská objednávka uzavřená.')
            old = _count(item.get('qty'), 'qty')
            if 'qty' in updates and (old is None or type(updates['qty']) is not int or updates['qty'] > old):
                raise ValueError('Dodávku musí správce potvrdit v dodavatelských objednávkách.')
        for k, value in updates.items():
            if k == 'ean':
                _validate_ean(value, (r.get('ean') for r in rows if type(r) is dict and r is not item))
            elif _count(value, k) is None:
                raise ValueError('Počty zadávejte v celých jednotkách od 0 do 999 999. Minimum je nejvýše 499 999.')
        if 'order' in updates:
            if not updates['order']:
                updates['ordered'] = ''
            elif not item.get('order') or not _safe_date(item.get('ordered')):
                updates['ordered'] = _today()
        if actor is not None and 'qty' in updates and updates['qty'] != item.get('qty'):
            updates['movements'] = _history(item, updates, actor)
    elif mod == 'devices':
        if not _safe_date(updates['next']):
            raise ValueError('Zadejte platné datum od roku 1900 do roku 2199.')
        log = item.get('log', [])
        if type(log) is not list or any(type(r) is not dict or not _safe_date(r.get('date')) for r in log):
            raise ValueError('Požádejte správce o kontrolu servisních záznamů.')
        if any(r['date'] >= updates['next'] for r in log):
            raise ValueError('Další kontrola musí být po posledním servisu.')
    else:
        if 'done' in updates and type(updates['done']) is not bool:
            raise ValueError('Zvolte platný stav.')
        if 'due' in updates and not _safe_date(updates['due'], task=True):
            raise ValueError('Zadejte platný termín od roku 2020 do roku 2099.')
    item.update(updates)
