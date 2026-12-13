"""Small public projections and scoped changes for an already authorized manager DB.

The caller handles session permissions, revision checks and the database transaction.
Never return a manager record or take one from the client.
"""
from collections import Counter
from datetime import date, datetime
from hashlib import sha256
import re
import secrets
import unicodedata
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


_FIELDS = {
    'stock': {'qty', 'min', 'order'},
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
    for key, row in _index(rows or [], mod).items():
        if mod == 'stock':
            name = row.get('name')
            title = 'Bryndáky' if name == 'Bryndáky pro pacienty' else _label(name, 'Materiál')
            item = dict(name=title, unit=_label(row.get('unit'), 'ks', 8),
                        qty=_count(row.get('qty'), 'qty'), min=_count(row.get('min'), 'min'),
                        order=_count(row.get('order'), 'order'))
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


def change(db, mod, action):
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
    if not fields or not fields <= _FIELDS[mod]:
        raise ValueError('Některá pole nelze v této části upravovat.')
    key = action.get('id')
    if type(key) is not str or not re.fullmatch('[a-f0-9]{32}', key):
        raise ValueError('Neplatný identifikátor položky.')
    item = _index(rows, mod).get(key)
    if item is None:
        raise ValueError('Položka není k dispozici. Obnovte přehled.')
    updates = {k: action[k] for k in fields}
    if mod == 'stock':
        for k, value in updates.items():
            if _count(value, k) is None:
                raise ValueError('Počty zadávejte v celých jednotkách od 0 do 999 999. Minimum je nejvýše 499 999.')
        if 'order' in updates:
            if not updates['order']:
                updates['ordered'] = ''
            elif not item.get('order') or not _safe_date(item.get('ordered')):
                updates['ordered'] = _today()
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
