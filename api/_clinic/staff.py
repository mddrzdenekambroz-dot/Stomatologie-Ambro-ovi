"""One-time transition from the pilot to the clinic's private staff directory."""
import json
import os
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


def _import(team):
    raw = os.getenv('CLINIC_STAFF_IMPORT', '')
    if not raw or team.get('staffImported'):
        return
    try:
        roster = json.loads(raw)
        if not isinstance(roster, list) or not 1 <= len(roster) <= 300:
            raise ValueError
        records = []
        for pair in roster:
            if (not isinstance(pair, list) or len(pair) != 2 or
                    not all(isinstance(s, str) and s.strip() and s.isprintable()
                            and len(s) <= 100 and not set('<>') & set(s) for s in pair)):
                raise ValueError
            records.append(tuple(' '.join(s.split()) for s in pair))
        if len({_key(*row) for row in records}) != len(records):
            raise ValueError
    except (ValueError, RecursionError):
        raise ValueError('Chyba v soukromém seznamu zaměstnanců.') from None
    # Match the entire pair. Two people can have the same name but different roles.
    known = {_key(s['name'], s['role']) for s in team['staff']}
    for name, role in records:
        if _key(name, role) not in known:
            team['staff'].append(dict(id=secrets.token_hex(12), name=name, role=role, archived=False))
    # A subsequent edit, deactivation or deletion must survive the next page load.
    team['staffImported'] = True


def prepare(model):
    """Update an isolated model. Return only displaced pilot data for private recovery."""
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
    _import(team)
    return backup


def initial():
    model = {}
    prepare(model)
    return model['team']
