"""Handovers and maintenance issues. Only the author and named recipients participate."""
import hashlib
import json
import re
import secrets

import access
import collaboration
import shared_ops
from collaboration import check, number, text

SCREENS = ('predavky', 'zavady')
PLACES = ('Recepce', 'Stomatologie', 'Ortodoncie', 'Dentální hygiena',
          *(f'Ordinace č. {n}' for n in range(1, 7)), 'Zázemí', 'Celá klinika')
DENIED = 'K této akci nemáte přístup.'
STALE = 'Záznam se mezitím změnil. Obnovte přehled a zkontrolujte poslední stav.'


def _ensure(db):
    db.execute("""CREATE TABLE IF NOT EXISTS ops_incident (
        id INTEGER PRIMARY KEY, screen TEXT, author INTEGER, title TEXT, body TEXT, place TEXT,
        audience TEXT, urgent INTEGER, device TEXT, photo INTEGER, created INTEGER, updated INTEGER,
        status TEXT DEFAULT 'open', version INTEGER DEFAULT 1, worker INTEGER, job INTEGER, assignee INTEGER,
        nonce TEXT, signature TEXT, UNIQUE(author, nonce))""")
    db.execute("""CREATE TABLE IF NOT EXISTS ops_incident_to (
        incident INTEGER REFERENCES ops_incident(id), person INTEGER, PRIMARY KEY (incident,person))""")
    db.execute("""CREATE INDEX IF NOT EXISTS ops_incident_person ON ops_incident_to(person,incident)""")
    db.execute("""CREATE TABLE IF NOT EXISTS ops_incident_log (
        id INTEGER PRIMARY KEY, incident INTEGER REFERENCES ops_incident(id),
        author INTEGER, at INTEGER, action TEXT, note TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS ops_incident_history ON ops_incident_log(incident,id)")


def _members(c, feature='incidents'):
    return {i for i,p in c.active.items() if p.get('status','active') == 'active'
            and (p['admin'] or 'no_'+feature not in p['permissions'])}


def _responsible(r, active):
    # A disabled worker may be replaced by another original recipient.
    return next((i for i in (r['worker'],r['assignee']) if i in active), None)


def _waiting(c):
    _ensure(c.db)
    active = _members(c)
    for r in c.db.execute("""SELECT i.screen,i.worker,i.assignee,i.urgent,i.created,t.person
        FROM ops_incident i JOIN ops_incident_to t ON i.id=t.incident WHERE i.status!='done'"""):
        uid = r['person']
        if uid in active and _responsible(r,active) in (None,uid):
            yield r


def overdue(c):
    return {r['person'] for r in _waiting(c) if r['urgent'] or c.now-r['created'] >= 86400}


def overdue_screens(c):
    return {r['screen'] for r in _waiting(c)
            if r['person']==c.uid and (r['urgent'] or c.now-r['created'] >= 86400)}


def summary(c):
    counts = dict.fromkeys(SCREENS,0)
    for r in _waiting(c):
        if r['person'] == c.uid:
            counts[r['screen']] += 1
    return counts


def _audience(db, key):
    return {r[0] for r in db.execute('SELECT person FROM ops_incident_to WHERE incident=?',(key,))}


def _participant(c, r):
    return r and c.uid in _members(c) and (r['author']==c.uid or c.uid in _audience(c.db,r['id']))


def photo_allowed(c, record_id):
    _ensure(c.db)
    r = c.db.execute('SELECT id,author FROM ops_incident WHERE id=? AND photo=1',(number(record_id),)).fetchone()
    return bool(_participant(c,r))


def _devices(c):
    if c.screen!='zavady' or not c.can('devices'):
        return {}
    model,_ = access._load(c.db,c.owner)
    return {d['id']: d['name']+' · '+d['room'] for d in shared_ops.read(model,'devices',False)['items']}


def _create(c, devices, active):
    d = c.data
    check(set(d) <= {'action','title','body','place','audience','to','urgent','device','photo','nonce'})
    nonce = d.get('nonce')
    check(type(nonce) is str and re.fullmatch('[a-f0-9]{32}',nonce))
    signature = hashlib.sha256(json.dumps([c.screen,d],sort_keys=True).encode()).hexdigest()
    prior = c.db.execute('SELECT signature FROM ops_incident WHERE author=? AND nonce=?',(c.uid,nonce)).fetchone()
    if prior:
        check(prior[0]==signature,'Původní záznam už je uložený. Obnovte přehled.',409)
        return
    title = text(d.get('title'),120)
    body = text(d.get('body',''),900,optional=True,multi=True)
    place, audience, urgent = d.get('place'), d.get('audience'), d.get('urgent',False)
    check(place in PLACES and audience in ('team','group','person') and type(urgent) is bool)
    device = d.get('device','')
    check(type(device) is str and (not device or device in devices),'Vybraný přístroj není dostupný.')
    photo = d.get('photo','')
    check(type(photo) is str)
    choices = d.get('to')
    check(type(choices) is list and len(choices)<=100,'Vyberte příjemce.')
    targets = {number(i) for i in choices}
    others = active-{c.uid}
    check(len(targets)==len(choices) and targets<=others,'Zkontrolujte výběr příjemců.',409)
    if audience=='team':
        check(targets==others,'Složení týmu se změnilo. Obnovte přehled a ověřte příjemce.',409)
        if not others:
            targets.add(c.uid)
    else:
        check(targets and (audience!='person' or len(targets)==1),'Vyberte příjemce.')
    total = c.db.execute("SELECT COUNT(*) FROM ops_incident WHERE screen=? AND status!='done'",(c.screen,)).fetchone()[0]
    check(total<100,'Uzavřete prosím vyřešené záznamy. Je již otevřeno 100 položek.')
    key = c.db.execute("""INSERT INTO ops_incident
        (screen,author,title,body,place,audience,urgent,device,photo,created,updated,nonce,signature)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (c.screen,c.uid,title,body,place,audience,urgent,device,bool(photo),c.now,c.now,nonce,signature)).lastrowid
    c.db.executemany('INSERT INTO ops_incident_to VALUES(?,?)',[(key,i) for i in targets])
    if photo:
        import ops_photos
        ops_photos.store(c,key,photo)


def _task(c, r, choices):
    target = number(c.data.get('assignee'))
    check(target in choices,'Vyberte příjemce s přístupem k úkolům.',403)
    # Initialize the existing shared schema inside this transaction, without committing.
    for sql in collaboration.SCHEMA.split(';'):
        if sql.strip():
            c.db.execute(sql)
    data = dict(action='create',title=r['title'],note=r['place']+' · '+r['body'] if r['body'] else r['place'],
                assignee=target, nonce=secrets.token_hex(16))
    result = collaboration.record_task(c.db,c.uid,data,choices,c.emit)
    c.db.execute('UPDATE ops_incident SET job=?,assignee=? WHERE id=?',(result['id'],target,r['id']))


def _actions(c, r, targets, active, tasks):
    if r['status']=='done':
        return [], []
    worker = _responsible(r,active)
    owner = r['author']==c.uid
    mine = c.uid in targets and worker in (None,c.uid)
    actions = ['note'] if r['version']<40 else []
    if mine:
        if r['worker']!=c.uid:
            actions.append('take')
        elif r['status']=='accepted':
            actions.append('work')
    if owner or (mine and c.uid==r['worker']):
        actions.append('close')
    choices = []
    if owner and not r['job'] and c.uid in tasks:
        choices = sorted((({worker} if worker else targets) & tasks)-{c.uid})
        if choices:
            actions.append('task')
    return actions, choices


def _change(c, active, tasks):
    d = c.data
    key, action = number(d.get('id')), d.get('action')
    check(action in ('take','work','close','note','task','removePhoto'))
    check(set(d) <= {'action','id','version'} | ({'assignee'} if action=='task' else {'note'}))
    r = c.db.execute('SELECT * FROM ops_incident WHERE id=? AND screen=?',(key,c.screen)).fetchone()
    check(_participant(c,r),DENIED,403)
    check(number(d.get('version'))==r['version'],STALE,409)
    actions, choices = _actions(c,r,_audience(c.db,key),active,tasks)
    note = text(d.get('note',''),400,optional=action!='note',multi=True)
    if action=='removePhoto':
        check(r['photo'] and (r['author']==c.uid or c.admin),DENIED,403)
        import ops_photos
        ops_photos.remove(c,key)
        c.db.execute('UPDATE ops_incident SET photo=0 WHERE id=?',(key,))
    else:
        check(action in actions,DENIED,403)
        if action=='task':
            _task(c,r,set(choices))
        elif action=='take':
            c.db.execute("UPDATE ops_incident SET status='accepted',worker=? WHERE id=?",(c.uid,key))
        elif action in ('work','close'):
            c.db.execute('UPDATE ops_incident SET status=? WHERE id=?',('working' if action=='work' else 'done',key))
    c.db.execute('INSERT INTO ops_incident_log(incident,author,at,action,note) VALUES(?,?,?,?,?)',
                 (key,c.uid,c.now,action,note))
    c.db.execute('UPDATE ops_incident SET updated=?,version=version+1 WHERE id=?',(c.now,key))


def handle(c):
    active = _members(c)
    check(c.screen in SCREENS and c.uid in active,DENIED,403)
    _ensure(c.db)
    devices = _devices(c)
    tasks = _members(c,'assignments') & active
    if c.post:
        if c.data.get('action')=='create':
            _create(c,devices,active)
        else:
            _change(c,active,tasks)
    rows = c.db.execute("""SELECT * FROM ops_incident WHERE screen=? AND
        (author=? OR id IN (SELECT incident FROM ops_incident_to WHERE person=?))
        ORDER BY status='done',urgent AND status!='done' DESC,updated DESC,id DESC""",(c.screen,c.uid,c.uid))
    items = []
    closed = 0
    for r in rows:
        if r['status']=='done':
            closed += 1
            if closed>30:
                break
        key = r['id']
        targets = _audience(c.db,key)
        actions, choices = _actions(c,r,targets,active,tasks)
        if r['photo'] and (r['author']==c.uid or c.admin):
            actions.append('removePhoto')
        history = [dict(step) for step in c.db.execute(
            'SELECT author,action,note,at FROM ops_incident_log WHERE incident=? ORDER BY id DESC LIMIT 10',(key,))]
        mine = c.uid in targets and _responsible(r,active) in (None,c.uid) and r['status']!='done'
        job = r['job'] if c.uid in tasks and c.uid in (r['author'],r['assignee']) else None
        item = {k:r[k] for k in ('id','title','place','body','urgent','created','status','author','audience',
                                  'worker','photo','version','assignee')}
        items.append(dict(item,targets=sorted(targets),device=devices.get(r['device']),job=job,actions=actions,
                          choices=choices,history=history,mine=mine,late=mine and c.now-r['created']>=86400))
    people = [dict(id=i,name=c.active[i]['name'],role=c.active[i]['role']) for i in sorted(active)]
    return dict(items=items,devices=devices,people=people,places=PLACES,me=c.uid)
