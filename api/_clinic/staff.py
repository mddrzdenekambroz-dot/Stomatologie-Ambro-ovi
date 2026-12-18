"""One-time transition from the pilot to the clinic's private staff directory."""
import json
import os
import re
import secrets
import unicodedata
from collections import Counter


# These identifiers belonged to the original pilot. Never match by name or ID alone.
SAMPLES = {
    'a': ('Adam Veselý', 'Zubní lékař'),
    'b': ('Klára Malá', 'Ortodontistka'),
    'c': ('Lucie Procházková', 'Dentální hygienistka'),
    'd': ('Petra Černá', 'Zdravotní sestra'),
    'e': ('Jana Nová', 'Zdravotní sestra'),
    'f': ('Eva Hájková', 'Recepční'),
}


def _key(name, role):
    return tuple(' '.join(unicodedata.normalize('NFC', s).casefold().split()) for s in (name, role))


def _merge(model, name, role, previous):
    """Only join the specifically identified pair of original import records."""
    team = model['team']
    old = [_key(name, title) for title in previous]
    matches = [s for s in team['staff'] if _key(s['name'], s['role']) in old]
    if len(matches) != 2 or {_key(s['name'], s['role']) for s in matches} != set(old):
        return
    ids = Counter(s['id'] for s in team['staff'])
    if any(not re.fullmatch('[0-9a-f]{24}', s['id']) or ids[s['id']] != 1 for s in matches):
        return
    if any(_key(s['name'], s['role']) == _key(name, role) for s in team['staff']):
        return
    # Prefer the active card, preserving the original ID and all operational records.
    keep, other = sorted(matches, key=lambda s: bool(s.get('archived')))
    saved = {'staff': [dict(keep), dict(other)]}
    keep['role'] = role
    for field in ('entries', 'leave', 'tasks'):
        source = model if field == 'tasks' else team
        saved[field] = []
        for row in source.get(field, []):
            if row.get('person') == other['id']:
                saved[field].append(row.get('id'))
                row['person'] = keep['id']
    team['staff'].remove(other)
    return saved


def _import(model, backup):
    team = model['team']
    raw = os.getenv('CLINIC_STAFF_IMPORT', '')
    if not raw or team.get('staffMergedV1'):
        return
    try:
        roster = json.loads(raw)
        if not isinstance(roster, list) or not 1 <= len(roster) <= 300:
            raise ValueError
        records = []
        correction = None
        for item in roster:
            if not isinstance(item, list) or len(item) not in (2, 3):
                raise ValueError
            name, role = item[:2]
            old = item[2] if len(item) == 3 else []
            if len(item) == 3 and (correction or not isinstance(old, list) or len(old) != 2):
                raise ValueError
            if not all(isinstance(s, str) and s.strip() and s.isprintable()
                       and len(s) <= 100 and not set('<>') & set(s) for s in [name, role, *old]):
                raise ValueError
            pair = (' '.join(name.split()), ' '.join(role.split()))
            records.append(pair)
            if old:
                correction = (*pair, old)
        keys = {_key(*row) for row in records}
        if len(keys) != len(records):
            raise ValueError
        if correction:
            previous = {_key(correction[0], title) for title in correction[2]}
            if len(previous) != 2 or keys & previous:
                raise ValueError
    except (ValueError, RecursionError):
        raise ValueError('Chyba v soukromém seznamu zaměstnanců.') from None
    if correction:
        if team.get('staffImported'):
            saved = _merge(model, *correction)
            if saved:
                backup['merge'] = saved
        team['staffMergedV1'] = True
    if team.get('staffImported'):
        return
    known = {_key(s['name'], s['role']) for s in team['staff']}
    for name, role in records:
        if _key(name, role) not in known:
            team['staff'].append(dict(id=secrets.token_hex(12), name=name, role=role, archived=False))
    team['staffImported'] = True


def prepare(model):
    """Update an isolated model. Return displaced records for private recovery."""
    team = model.setdefault('team', dict(staff=[], entries=[], leave=[], approvedDates={}))
    if not isinstance(team, dict) or not isinstance(team.get('staff'), list):
        raise ValueError('Zkontrolujte evidenci zaměstnanců.')
    backup = {}
    if not team.get('pilotRemoved'):
        counts = Counter(s['id'] for s in team['staff'])
        remove = {s['id'] for s in team['staff']
                  if counts[s['id']] == 1 and SAMPLES.get(s['id']) == (s.get('name'), s.get('role'))}
        if remove:
            for field, key in [('staff', 'id'), ('leave', 'person'), ('entries', 'person')]:
                rows = team.get(field, [])
                backup[field] = [r for r in rows if r.get(key) in remove]
                team[field] = [r for r in rows if r.get(key) not in remove]
            backup['assignments'] = []
            for task in model.get('tasks', []):
                if task.get('person') in remove:
                    backup['assignments'].append([task.get('id'), task['person']])
                    task['person'] = ''
        team['pilotRemoved'] = True
    _import(model, backup)
    return backup


def initial():
    model = {}
    prepare(model)
    return model['team']
