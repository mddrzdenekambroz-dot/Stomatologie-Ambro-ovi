"""Role-scoped operational picture; does not consume patient or attendance data."""
from datetime import date
import secrets

import shared_ops
import shared_shifts
import shared_team

KINDS = {
    'absence': 'Náhlá absence',
    'cover': 'Domluvený zástup',
    'gap': 'Nepokrytá směna / asistence',
    'room': 'Změna ordinace',
    'closure': 'Omezení provozu',
}
STATES = {'open': 'K dořešení', 'working': 'Řeší se', 'done': 'Vyřešeno'}
_NOTICE_KINDS = ('meeting', 'training', 'service', 'limited', 'closed')
_SLOTS = ('S1', 'S2', 'O', 'H1', 'H2', 'A', 'B', 'C', 'R1', 'R2')
MAX_EXCEPTIONS = 120


def project(model, exceptions, day, *, leave=False, team=False, tasks=False, edit=False):
    iso = day.isoformat()
    result = dict(date=iso, configured=model is not None, edit=edit)
    if model is None:
        return result
    agenda = shared_shifts.read(model, 'agenda', False)
    active = next((r for r in agenda['days'] if r['date'] == iso), None)
    if active is not None:
        result.update(
            schedule=[dict(room=room, spans=spans) for room, spans in
                      zip(agenda['columns'], active['slots']) if spans],
            holiday=active['holiday'], scheduleStatus='planned' if not active['holiday'] else 'closed',
        )
        if team:
            roster = {r['id']: r for r in shared_team.read(model, 'team', False)['items']}
            keys = ('S1', 'O', 'H1')
            labels = {room: roster.get(key, {}) for room, key in zip(agenda['columns'], keys)}
            for slot in result['schedule']:
                profile = labels[slot['room']]
                slot['plannedPerson'] = profile.get('name') if profile.get('named') else None
    else:
        future = agenda['start'] > iso
        closed = day.weekday() >= 5 and not future
        result.update(schedule=[], holiday='', scheduleStatus='closed' if closed else 'unknown')

    result['notices'] = sorted({
        n['kind'] for n in model.get('scheduleNotices', [])
        if isinstance(n, dict) and n.get('date') == iso and n.get('kind') in _NOTICE_KINDS
    })
    if leave:
        # Keep the existing leave boundaries: only counts, never absence reasons.
        result['absenceCount'] = (len({row['person'] for row, _, start, end, _ in
                                       shared_team._leave_rows(model)
                                       if row['status'] == 'approved' and start <= day <= end})
                                  if shared_team._working(day) else 0)
    if tasks:
        result['tasks'] = [
            {key: value for key, value in row.items() if key != 'id'}
            for row in shared_ops.read(model, 'tasks', False)['items']
            if row['due'] and row['due'] <= iso
        ]
    names = {p['id']: p for p in shared_team.read(model, 'team', False)['items']} if team else {}
    output = []
    for row in exceptions:
        if row['date'] != iso:
            continue
        slot, assignee = row['slot'], row['assignee']
        if slot not in shared_team.CURRENT or (assignee and assignee not in shared_team.CURRENT):
            continue
        entry = dict(kind=row['kind'], status=row['status'],
                     slot=shared_team.ROSTER[slot][2],
                     assignee=shared_team.ROSTER[assignee][2] if assignee else '')
        if names.get(assignee, {}).get('named'):
            entry['assigneeName'] = names[assignee]['name']
        if edit:
            entry['id'] = row['id']
        output.append(entry)
    result['exceptions'] = output
    if edit:
        slots = _slots(model)
        result['slots'] = {key: shared_team.ROSTER[key][2] for key in slots}
        result['kinds'], result['states'] = KINDS, STATES
    return result


def _slots(model):
    return tuple(s for s in _SLOTS if s in shared_team.CURRENT)


def change(model, rows, day: date, action):
    if type(action) is not dict:
        raise ValueError('Zkontrolujte údaje změny.')
    if set(action) == {'id', 'status', 'assignee'}:
        for i, row in enumerate(rows):
            if row['id'] == action['id'] and row['date'] == day.isoformat():
                values = {**row, 'status': action['status'], 'assignee': action['assignee']}
                _validate(model, values)
                rows[i] = values
                return
        raise ValueError('Výjimka už není v dnešním přehledu.')
    if set(action) == {'id', 'remove'} and action['remove'] is True:
        for i, row in enumerate(rows):
            if row['id'] == action['id'] and row['date'] == day.isoformat():
                rows.pop(i)
                return
        raise ValueError('Výjimka už není v dnešním přehledu.')
    if set(action) != {'kind', 'slot', 'assignee', 'status'}:
        raise ValueError('Zkontrolujte údaje změny.')
    values = {**action, 'id': secrets.token_hex(12), 'date': day.isoformat()}
    _validate(model, values)
    if sum(row['date'] == day.isoformat() for row in rows) >= 24:
        raise ValueError('Přehled má nejvýše 24 výjimek na jeden den.')
    if any((row['date'], row['kind'], row['slot']) ==
           (values['date'], values['kind'], values['slot']) for row in rows):
        raise ValueError('Tato výjimka už v dnešním přehledu je.')
    rows.append(values)
    del rows[:-MAX_EXCEPTIONS]


def _validate(model, record):
    if (any(type(record[k]) is not str for k in ('kind', 'slot', 'assignee', 'status')) or
            record['kind'] not in KINDS or record['status'] not in STATES or
            record['slot'] not in _slots(model) or
            (record['assignee'] and record['assignee'] not in _slots(model))):
        raise ValueError('Zvolte platný druh, pracoviště, odpovědnou pozici a stav.')
