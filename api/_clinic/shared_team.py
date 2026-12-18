"""Narrow views of the public roster and the manager's planned leave records."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import date, timedelta
from functools import lru_cache

from shared_shifts import holidays, today


# The manager's crew.js uses these same positions and placeholders. Account
# names, roles and personal attendance are deliberately separate from this plan.
ROSTER = {
    'S1': ('Zubní lékař', 'Zubní lékař S1', 'Stomatologie · S1'),
    'S2': ('Zubní lékař', 'Druhý zubní lékař', 'Stomatologie · S2'),
    'O': ('Ortodontistka', 'Ortodontistka O', 'Ortodoncie · O1 a O2'),
    'H1': ('Dentální hygienistka', 'Dentální hygienistka H1', 'Hygiena · H1'),
    'H2': ('Dentální hygienistka', 'Druhá hygienistka', 'Hygiena · H2'),
    'A': ('Zubní instrumentářka', 'Asistence A', 'Asistence A'),
    'B': ('Sestra / instrumentářka', 'Třetí asistentka', 'Asistence B'),
    'C': ('Zdravotní sestra', 'Asistence C', 'Asistence C'),
    'R1': ('Recepční', 'Recepce R1', 'Ranní recepce'),
    'R2': ('Recepční', 'Druhá recepční', 'Odpolední recepce'),
    'DPP': ('Administrativa, úklid a údržba', 'Jedna osoba na DPP', 'Pouze DPP'),
}
CURRENT = frozenset(('S1', 'O', 'H1', 'A', 'C', 'R1'))
PRIVATE = re.compile(r'pacient|telefon|mobil|rodne cislo|diagno|nemoc|neschop|lecb|osetren|vysetren|'
                     r'mzd|plat\b|odmen|salary|rozpoc|naklad|\bczk\b|\bkc\b|\bwww\.')


def _label(raw, role=False):
    """Keep only shareable names and titles, including Czech and compound names."""
    if not isinstance(raw, str) or not raw.isprintable():
        return ''
    text = ' '.join(unicodedata.normalize('NFKC', raw).split())
    if not text or len(text) > (100 if role else 64) or not text[0].isalpha():
        return ''
    allowed = " .’-ʻ'–" + (",/·" if role else "")
    if any(not c.isalpha() and c not in allowed for c in text):
        return ''
    plain = ''.join(c for c in unicodedata.normalize('NFD', text) if not unicodedata.combining(c))
    return '' if PRIVATE.search(plain.casefold()) else text


def _roster(db):
    six = db.get('mode') == 6
    names = db.get('crewNames') or {}
    if type(names) is not dict:
        raise ValueError('Zkontrolujte obsazení týmu ve Vedení kliniky.')
    people = []
    for key, (role, default, where) in ROSTER.items():
        if six or key in CURRENT:
            custom = names.get(key)
            name = (_label(custom) or 'Člen týmu') if custom else default
            people.append(dict(id=key, name=name, role=role, where=where,
                               named=bool(custom)))
    # Only team readers see current public labels. Never include contact or account data.
    current = []
    for row in _records(db.get('team', {}), 'staff'):
        if not row.get('archived'):
            name = _label(row.get('name'))
            role = _label(row.get('role'), role=True)
            current.append(dict(name=name or 'Člen týmu', role=role or 'Člen týmu'))
    return dict(six=six, items=people, current=current)


def _rename(db, action):
    key, raw = action['id'], action['name']
    if key not in ROSTER or (db.get('mode') != 6 and key not in CURRENT):
        raise ValueError('Tato pozice není v aktuálním plánu.')
    if type(raw) is not str or len(raw) > 64 or (raw and not _label(raw)):
        raise ValueError('Zadejte pouze jméno s případným titulem, nejvýše 64 znaků.')
    value = _label(raw)
    names = db.get('crewNames', {})
    if type(names) is not dict:
        raise ValueError('Zkontrolujte obsazení týmu ve Vedení kliniky.')
    original = ROSTER[key][1]
    target = (value or original).casefold()
    for other, (_, default, _) in ROSTER.items():
        if other != key and target == (_label(names.get(other)) or default).casefold():
            raise ValueError('Toto jméno už je uvedené u jiné pozice.')
    if value and value != original:
        names[key] = value
    else:
        names.pop(key, None)
    db['crewNames'] = names


def _date(value):
    if isinstance(value, str) and re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
        try:
            parsed = date.fromisoformat(value)
            if parsed.year >= 1900:
                return parsed
        except ValueError:
            pass
    return None


@lru_cache(maxsize=32)
def _days_off(year):
    return frozenset(holidays(year))


def _working(day):
    return day.weekday() < 5 and day not in _days_off(day.year)


def _days(start, end):
    return sum(_working(start + timedelta(days=i)) for i in range((end - start).days + 1))


def _records(team, key):
    rows = team.get(key, [])
    if type(rows) is not list or any(type(row) is not dict for row in rows):
        raise ValueError('Zkontrolujte evidenci ve Vedení kliniky.')
    return rows


def _leave_rows(db):
    team = db.get('team', {})
    if type(team) is not dict:
        raise ValueError('Chybí podklady o týmu.')
    staff = {row['id']: row for row in _records(team, 'staff')
             if isinstance(row.get('id'), str) and row['id'] and not row.get('archived')}
    leaves = _records(team, 'leave')
    ids = Counter(row['id'] for row in leaves if isinstance(row.get('id'), str))
    for row in leaves:
        person = row.get('person')
        if (row.get('status') not in ('approved', 'pending') or type(person) is not str
                or person not in staff):
            continue
        start, end = _date(row.get('start')), _date(row.get('end'))
        if not start or not end or start > end or end.year > start.year + 1:
            continue
        # An opaque reference is only supplied to approvers and never contains a
        # staff ID. Duplicate or malformed references cannot select a request.
        ref = None
        key = row.get('id')
        if type(key) is str and key and ids[key] == 1:
            ref = hashlib.sha256(('leave:' + key).encode('utf-8')).hexdigest()[:32]
        yield row, staff[person], start, end, ref


def _leave(db, edit):
    first = today()
    last = first + timedelta(days=89)
    rows = list(_leave_rows(db))
    approved = [(row['person'], start, end) for row, _, start, end, _ in rows
                if row['status'] == 'approved' and end >= first and start <= last]
    counts = []
    for i in range(90):
        day = first + timedelta(days=i)
        if _working(day):
            n = len({person for person, a, b in approved if a <= day <= b})
            if n:
                counts.append(dict(date=day.isoformat(), count=n))
    result = dict(start=first.isoformat(), end=last.isoformat(), counts=counts)
    if edit:
        starts = sorted(r[2] for r in rows)
        ends = sorted(r[3] for r in rows)
        pending = []
        for row, member, start, end, ref in rows:
            if row['status'] != 'pending' or not ref:
                continue
            overlap = bisect_right(starts, end) - bisect_left(ends, start) > 1
            pending.append(dict(id=ref, name=_label(member.get('name')) or 'Člen týmu',
                                start=start.isoformat(), end=end.isoformat(),
                                days=_days(start, end), overlap=overlap))
        result['pending'] = sorted(pending, key=lambda x: x['start'])
    return result


def _decide(db, action):
    decision = action['status']
    if decision not in ('approved', 'rejected'):
        raise ValueError('Žádost můžete schválit nebo zamítnout.')
    rows = list(_leave_rows(db))
    for leave, _, start, end, ref in rows:
        if ref != action['id'] or leave['status'] != 'pending':
            continue
        if decision == 'approved':
            if not _days(start, end):
                raise ValueError('Období musí obsahovat pracovní den.')
            for entry in _records(db['team'], 'entries'):
                if entry.get('person') == leave['person']:
                    day = _date(entry.get('date'))
                    if not day or start <= day <= end:
                        raise ValueError('Zkontrolujte docházku zaměstnance v tomto období.')
            for other, _, a, b, _ in rows:
                if (other is not leave and other['person'] == leave['person']
                        and a <= end and start <= b):
                    raise ValueError('Zaměstnanec už má na toto období jinou žádost nebo dovolenou.')
        leave['status'] = decision
        return
    raise ValueError('Žádost už nečeká na schválení. Obnovte přehled.')


def read(db, mod, edit):
    if type(db) is dict:
        if mod == 'team':
            return _roster(db)
        if mod == 'leave':
            return _leave(db, edit is True)
    raise ValueError('Tento přehled není dostupný.')


def change(db, mod, action):
    if (type(db) is dict and type(action) is dict and type(action.get('id')) is str
            and action['id']):
        if mod == 'team' and set(action) == {'id', 'name'}:
            return _rename(db, action)
        if mod == 'leave' and set(action) == {'id', 'status'}:
            return _decide(db, action)
    raise ValueError('Zkontrolujte údaje změny.')
