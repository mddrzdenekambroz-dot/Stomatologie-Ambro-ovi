"""Private leave requests. Only approved dates enter the manager's roster."""
from collections import Counter
import hashlib
import re
import secrets

import access
from collaboration import check, number, text
import shared_team
import staff


def ensure(db):
    db.execute("""CREATE TABLE IF NOT EXISTS ops_leave (
        id INTEGER PRIMARY KEY, applicant INTEGER NOT NULL, name TEXT NOT NULL,
        start TEXT NOT NULL, end TEXT NOT NULL, days INTEGER NOT NULL,
        cover INTEGER, substitute TEXT, note TEXT NOT NULL, created INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending', reply TEXT, decided INTEGER, reviewer INTEGER,
        reviewer_name TEXT, card TEXT, cover_card TEXT, link TEXT UNIQUE)""")
    db.execute('CREATE INDEX IF NOT EXISTS ops_leave_owner ON ops_leave(applicant,status,end)')


def summary(c):
    if not c.admin:
        return {'volno': 0}
    ensure(c.db)
    return {'volno': c.db.execute("SELECT COUNT(*) FROM ops_leave WHERE status='pending' AND applicant<>?",
                                  (c.uid,)).fetchone()[0]}


def _plan(c, writing=False):
    model, rev = access._load(c.db, c.owner)
    cards, links = {}, {}
    if model is not None:
        known = {row['id'] for row in model.get('team', {}).get('staff', [])}
        if writing:
            access._prepare(c.db, c.owner, model)
        else:
            staff.prepare(model)
        team = model['team']
        if c.admin:
            # First-time imports generate random IDs even on read. Bind a new
            # row to its unique name & role until the migration is committed.
            people = team['staff']
            check(len(set(p['id'] for p in people)) == len(people),
                  'Opravte duplicitní karty ve Vedení kliniky.')
            for p in people:
                if p.get('archived'):
                    continue
                ident = p['id'] if p['id'] in known else None
                key = hashlib.sha256(repr((ident, p['name'], p['role'])).encode()).hexdigest()[:32]
                check(key not in cards, 'Ověřte duplicitní jména v evidenci zaměstnanců.')
                cards[key] = p
        for row in team.get('leave', []):
            if row.get('id'):
                links[row['id']] = row if row['id'] not in links else None
    return model, rev, cards, links


def _status(r, links):
    if not r['link']:
        return r['status']
    entry = links.get(r['link'])
    if not entry or any(entry.get(k) != r[field] for k, field in (
            ('person', 'card'), ('start', 'start'), ('end', 'end'))):
        return 'changed'
    if entry.get('status') == 'cancelled':
        return 'cancelled'
    return 'approved' if entry.get('status') == 'approved' else 'changed'


def _overlap(c, start, end):
    return c.db.execute("""SELECT * FROM ops_leave WHERE status IN ('pending','approved')
        AND start<=? AND end>=?""", (end, start))


def _submit(c):
    d = c.data
    check(set(d) <= {'action', 'start', 'end', 'note', 'cover'})
    a, b = shared_team._date(d.get('start')), shared_team._date(d.get('end'))
    check(a and b and c.today <= d['start'] <= d['end'] and b.year <= a.year+1,
          'Zvolte období od dneška, nejvýše přes dva kalendářní roky.')
    days = shared_team._days(a, b)
    check(days, 'Vyberte alespoň jeden pracovní den mimo české svátky.')
    cover = d.get('cover')
    if cover is not None:
        check(number(cover) != c.uid and cover in c.active, 'Vyberte jiného dostupného kolegu.')
    note = text(d.get('note', ''), 400, True, True)
    links = _plan(c)[3]
    for r in _overlap(c, d['start'], d['end']):
        if _status(r, links) in ('pending', 'approved'):
            check(r['applicant'] != c.uid, 'V tomto termínu už máte žádost nebo schválenou dovolenou.', 409)
            check(r['status'] != 'approved' or r['cover'] != c.uid,
                  'V tomto termínu už máte schválený zástup. Kontaktujte správce.', 409)
    count = c.db.execute("SELECT COUNT(*) FROM ops_leave WHERE status='pending' AND applicant=?", (c.uid,))
    check(count.fetchone()[0] < 12, 'Nejprve vyřešte předchozí čekající žádosti.')
    c.db.execute("""INSERT INTO ops_leave(applicant,name,start,end,days,cover,substitute,note,created)
        VALUES(?,?,?,?,?,?,?,?,?)""", (c.uid, c.user['name'], d['start'], d['end'], days, cover,
                                       c.active[cover]['name'] if cover else None, note, c.now))


def _name(value):
    # Accounts often omit academic titles displayed in the staff directory.
    return re.sub(r'^(?:(?:mddr|mudr|ing|bc|mgr|dr)\.\s*)+', '', ' '.join(value.casefold().split()))


def _card(c, uid, value, cards):
    if not cards or not uid:
        check(value is None, 'Evidence zaměstnanců se změnila. Obnovte přehled.', 409)
        return None
    check(type(value) is str and value in cards, 'Vyberte aktuální kartu zaměstnance.')
    person = cards[value]['id']
    name = _name(c.active[uid]['name'])
    matches = {p['id'] for p in cards.values() if _name(p['name']) == name}
    check(not matches or person in matches, 'Zvolená karta neodpovídá jménu na účtu.')
    check(not any(other != uid and _name(p['name']) == _name(cards[value]['name']) != name
                  for other, p in c.active.items()),
          'Vybraná karta má jméno jiného uživatele. Ověřte údaje ve vedení kliniky.')
    return person


def _approve(c, r):
    d = c.data
    check(r['applicant'] in c.active and (not r['cover'] or r['cover'] in c.active),
          'Žadatel nebo navržený zástup již nemá aktivní přístup.', 409)
    check(r['end'] >= c.today, 'Termín už uplynul. Žádost nelze schválit.')
    model, rev, cards, links = _plan(c, True)
    check(type(d.get('revision')) is int and d['revision'] == rev,
          'Plán se mezitím změnil. Obnovte přehled a ověřte zástup.', 409)
    person = _card(c, r['applicant'], d.get('card'), cards)
    cover = _card(c, r['cover'], d.get('coverCard'), cards)
    check(not cover or cover != person, 'Žadatel a zástup musí mít různé karty.')
    for other in _overlap(c, r['start'], r['end']):
        if r['id'] == other['id'] or _status(other, links) not in ('pending', 'approved'):
            continue
        busy = {other['applicant']}
        booked = {other['card']}
        if other['status'] == 'approved':
            busy.add(other['cover'])
            booked.add(other['cover_card'])
        check(r['applicant'] not in busy and (not person or person not in booked),
              'Žadatel má ve stejném termínu jinou dovolenou nebo zástup.', 409)
        check(not r['cover'] or r['cover'] not in busy and (not cover or cover not in booked),
              'Navržený zástup má v tomto období žádost, dovolenou nebo jiný zástup.', 409)
    if not person:
        return None, None, None
    for month, closed in (model['team'].get('approvedDates') or {}).items():
        check(not closed or not r['start'][:7] <= month <= r['end'][:7],
              'Měsíc má schválenou docházku. Nejdříve ji zkontrolujte ve Vedení kliniky.', 409)
    if cover:
        for leave, _, a, b, _ in shared_team._leave_rows(model):
            check(leave['person'] != cover or a.isoformat() > r['end'] or b.isoformat() < r['start'],
                  'Zástup má v evidenci vedení jinou žádost nebo dovolenou.', 409)
    # Use the same attendance and overlap checks as the manager. Do not copy
    # either private note, account IDs or replacement into the shared calendar.
    link = secrets.token_hex(16)
    model['team'].setdefault('leave', []).append(dict(id=link, person=person,
        start=r['start'], end=r['end'], status='pending'))
    ref = hashlib.sha256(('leave:' + link).encode()).hexdigest()[:32]
    shared_team.change(model, 'leave', dict(id=ref, status='approved'))
    access._put(c.db, c.owner, 'manager', model)
    access._put(c.db, c.owner, 'revision', rev + 1)
    c.db.execute('DELETE FROM state WHERE owner=0')
    return person, cover, link


def _decide(c):
    d = c.data
    status = d.get('action')
    check(status in ('approved','rejected','withdrawn'))
    fields = {'action','id'}
    if status != 'withdrawn':
        check(c.admin, 'Žádosti schvaluje správce.', 403)
        fields.add('reply')
    if status == 'approved':
        fields.update(('revision','card','coverCard'))
    check(set(d) <= fields)
    r = c.db.execute('SELECT * FROM ops_leave WHERE id=?', (number(d.get('id')),)).fetchone()
    check(r and (r['applicant'] == c.uid) == (status == 'withdrawn'),
          'Rozhodnout může pouze jiný správce. Stáhnout žádost může jen žadatel.', 403)
    check(r['status'] == 'pending', 'Žádost už byla vyřízena. Obnovte přehled.', 409)
    reply = text(d.get('reply', ''), 400, True, True)
    card, replacement, link = _approve(c,r) if status == 'approved' else (None, None, None)
    updated = c.db.execute("""UPDATE ops_leave SET status=?,reply=?,decided=?,reviewer=?,
        reviewer_name=?,card=?,cover_card=?,link=? WHERE id=? AND status='pending'""",
        (status, reply, c.now, c.uid, c.user['name'], card, replacement, link, r['id']))
    check(updated.rowcount == 1, 'Žádost už byla vyřízena.', 409)


def handle(c):
    ensure(c.db)
    if c.post:
        if c.data.get('action') == 'submit':
            _submit(c)
        else:
            _decide(c)
    model, rev, cards, links = _plan(c)
    rows = c.db.execute("""SELECT * FROM ops_leave WHERE ? OR applicant=? OR
        (cover=? AND status='approved' AND end>=?)
        ORDER BY status='pending' DESC, created DESC, id DESC""", (c.admin, c.uid, c.uid, c.today))
    requests, covers = [], []
    closed = 0
    for r in rows:
        status = _status(r, links)
        if r['cover'] == c.uid and status == 'approved' and r['end'] >= c.today:
            covers.append({k:r[k] for k in ('name','start','end')})
        if not c.admin and r['applicant'] != c.uid:
            continue
        if status != 'pending' and (status != 'approved' or r['end'] < c.today):
            closed += 1
            if closed > 100:
                continue
        item = {k:r[k] for k in ('id','name','start','end','days','note','created','substitute',
                                   'reply','decided','reviewer_name')}
        item.update(status=status, mine=r['applicant']==c.uid, linked=bool(r['link']))
        requests.append(item)
    options = [dict(id=u['id'], name=u['name'], role=u['role']) for u in c.active.values() if u['id'] != c.uid]
    duplicates = Counter((p['name'],p['role']) for p in cards.values())
    roster = [dict(id=key, name=p['name'], role=p['role'], suffix=p['id'][-6:]
                  if duplicates[p['name'],p['role']]>1 else '') for key,p in cards.items()]
    return dict(today=c.today, requests=requests, covers=covers, admin=c.admin,
                revision=rev if c.admin else None, roster=roster, options=options,
                otherAdmin=any(u['admin'] for u in c.active.values() if u['id']!=c.uid))
