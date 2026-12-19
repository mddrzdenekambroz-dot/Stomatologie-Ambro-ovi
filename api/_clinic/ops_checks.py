"""One shared pair of checklists per room and Prague calendar day."""
import json
from datetime import date, timedelta

from collaboration import check, number, text

DEFAULT = {
    'am': ['Zkontrolovat připravenost pracoviště', 'Ověřit dostupnost materiálu',
           'Zkontrolovat stav přístrojů', 'Potvrdit připravenost ordinace'],
    'pm': ['Potvrdit splnění provozního řádu', 'Doplnit materiál',
           'Zapsat případné závady', 'Předat pracoviště'],
}
STALE = 'Kontrolní seznam se změnil. Obnovte stránku a ověřte poslední zápis.'
SLOTS = ('am', 'pm')


def _ensure(db):
    db.execute("""CREATE TABLE IF NOT EXISTS ops_checks_config(
        id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL,
        rooms INTEGER NOT NULL, templates TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS ops_checks_day(
        day TEXT NOT NULL, room INTEGER NOT NULL, lists TEXT NOT NULL,
        events TEXT NOT NULL, done INTEGER NOT NULL, total INTEGER NOT NULL,
        pending INTEGER NOT NULL, PRIMARY KEY(day,room))""")


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'))


def _template(items):
    check(type(items) is list and 1 <= len(items) <= 12, 'Pro každou část dne zadejte 1 až 12 položek.')
    lines = [text(item, 100) for item in items]
    check(len(set(line.casefold() for line in lines)) == len(lines), 'Každou položku uveďte jen jednou.')
    return lines


def _save_config(c, count, templates, revision):
    d = c.data
    check(c.admin, 'Nastavení může upravit jen správce.', 403)
    if d['action'] == 'rooms':
        check(set(d) == {'action', 'count', 'revision', 'day'})
        count = number(d['count'])
        check(count <= 6, 'Vyberte počet ordinací od 1 do 6.')
        check(not c.db.execute('SELECT 1 FROM ops_checks_day WHERE day=? AND room>?',
                               (c.today, count)).fetchone(),
              'Rušená ordinace už má dnešní zápis. Změnu proveďte zítra před první kontrolou.')
    else:
        check(set(d) == {'action', 'room', 'revision', 'day', 'am', 'pm'})
        room = number(d['room'])
        check(room <= count)
        templates[room - 1] = {slot: _template(d[slot]) for slot in SLOTS}
    c.db.execute('INSERT OR REPLACE INTO ops_checks_config VALUES (1,?,?,?)',
                 (revision + 1, count, _json(templates)))
    return count, revision + 1


def _progress(c, room, template, updating):
    row = c.db.execute('SELECT lists,events FROM ops_checks_day WHERE day=? AND room=?',
                       (c.today, room)).fetchone()
    # Changing a template never relabels past work or interrupts a started day.
    lists, events = (json.loads(row[0]), json.loads(row[1])) if row else (template, [])
    marks = {s: [None] * len(lists[s]) for s in SLOTS}

    def apply(event):
        s, i, done, uid, name, at = event
        marks[s][i] = dict(name=name, at=at, canUndo=uid == c.uid or c.admin) if done else None

    for event in events:
        apply(event)
    if updating:
        d = c.data
        check(set(d) == {'action', 'room', 'day', 'revision', 'version', 'slot', 'index', 'done'})
        slot, index, done = d['slot'], d['index'], d['done']
        check(slot in SLOTS and type(index) is int and 0 <= index < len(marks[slot])
              and type(done) is bool and type(d['version']) is int)
        check(d['version'] == len(events), STALE, 409)
        mark = marks[slot][index]
        check(bool(mark) != done, STALE, 409)
        check(not mark or mark['canUndo'], 'Položku může vrátit jen její autor nebo správce.', 403)
        check(len(events) < 96, 'Denní limit změn pro tuto ordinaci byl vyčerpán.')
        event = [slot, index, done, c.uid, c.user['name'], c.now]
        events.append(event)
        apply(event)
        started = {e[0] for e in events}
        pending = sum(not all(marks[s]) for s in started)
        total = sum(len(items) for items in marks.values())
        complete = sum(bool(mark) for items in marks.values() for mark in items)
        c.db.execute('INSERT OR REPLACE INTO ops_checks_day VALUES (?,?,?,?,?,?,?)',
                     (c.today, room, _json(lists), _json(events), complete, total, pending))
    return dict(room=room, lists=lists, marks=marks, version=len(events))


def _history(c, cutoff):
    check(set(c.data) == {'action', 'day', 'room'})
    day, room = c.data['day'], number(c.data['room'])
    check(type(day) is str and len(day) == 10 and cutoff <= day <= c.today and room <= 6)
    row = c.db.execute('SELECT lists,events FROM ops_checks_day WHERE day=? AND room=?',
                       (day, room)).fetchone()
    check(row, 'Pro tento den není uložený záznam.', 404)
    lists, events = json.loads(row[0]), json.loads(row[1])
    changes = [dict(slot=s, title=lists[s][i], done=done, name=name, at=at)
               for s, i, done, _, name, at in reversed(events)]
    return dict(day=day, room=room, changes=changes)


def handle(c):
    _ensure(c.db)
    saved = c.db.execute('SELECT rooms,templates,revision FROM ops_checks_config WHERE id=1').fetchone()
    count, templates, revision = (saved[0], json.loads(saved[1]), saved[2]) if saved else (2, [DEFAULT] * 6, 0)
    cutoff = (date.fromisoformat(c.today) - timedelta(days=89)).isoformat()
    updating, archive = None, None
    d = c.data
    if c.post and d.get('action') == 'history':
        archive = _history(c, cutoff)
    elif c.post:
        check(d.get('day') == c.today, 'Začal nový den. Obnovte stránku pro dnešní kontroly.', 409)
        check(type(d.get('revision')) is int and d['revision'] == revision, STALE, 409)
        if d.get('action') in ('rooms', 'template'):
            count, revision = _save_config(c, count, templates, revision)
        else:
            check(d.get('action') == 'mark')
            updating = number(d.get('room'))
            check(updating <= count)
        c.db.execute('DELETE FROM ops_checks_day WHERE day<?', (cutoff,))
    rooms = [_progress(c, n, templates[n - 1], n == updating) for n in range(1, count + 1)]
    history = [dict(r) for r in c.db.execute("""SELECT day,room,done,total FROM ops_checks_day
               WHERE day BETWEEN ? AND ? ORDER BY day DESC,room""", (cutoff, c.today))]
    return dict(day=c.today, revision=revision, rooms=rooms, admin=c.admin,
                templates=templates[:count] if c.admin else [], history=history, archive=archive)


def summary(c):
    _ensure(c.db)
    pending = c.db.execute('SELECT COALESCE(SUM(pending),0) FROM ops_checks_day WHERE day=?', (c.today,))
    return {'kontroly': pending.fetchone()[0]}
