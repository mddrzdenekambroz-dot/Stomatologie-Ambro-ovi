"""Per-account alerts for new messages and assignments. No message bodies or names."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
import re
import sqlite3
import time

from collaboration import check, visible
from push_mobile import MobilePush
import reminders

DEFAULTS = dict(inAppChat=True, inAppTask=True, pushChat=False, pushTask=False)
DEVICES = 6
TRIALS = {'testLunch':'lunch-test','testChat':'chat-test','testTask':'task-test'}


def configure(app, folder, prepare=False):
    """Use the same signing identity as the lunch app. Its keys stay in the encrypted snapshot."""
    app.notice_push = app.notice_box = None
    private, secret = folder/'vapid.pem', folder/'mobil.key'
    app.notice_setup = not private.exists() or not secret.exists()
    if app.notice_setup and not prepare:
        return
    try:
        from cryptography.fernet import Fernet
        push = MobilePush(folder, 'mailto:info@ambroz-dental.cz')
        if not push.public_key:
            return
        if not secret.exists():
            with secret.open('xb') as f:
                f.write(Fernet.generate_key())
        app.notice_box = Fernet(secret.read_bytes())
        app.notice_push = push
    except (ImportError, OSError, ValueError):
        pass
    app.notice_setup = False


def schema(db):
    # All writes, including creation on first use, share the caller's transaction.
    db.execute('''CREATE TABLE IF NOT EXISTS notice_prefs (
        person INTEGER PRIMARY KEY, prefs TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS notice_device (
        device TEXT PRIMARY KEY, person INTEGER NOT NULL, data BLOB NOT NULL)''')
    db.execute('CREATE INDEX IF NOT EXISTS notice_owner ON notice_device(person)')
    db.execute('''CREATE TABLE IF NOT EXISTS notice_event (
        id INTEGER PRIMARY KEY AUTOINCREMENT, person INTEGER NOT NULL,
        kind TEXT NOT NULL, target INTEGER NOT NULL)''')
    db.execute('CREATE INDEX IF NOT EXISTS notice_recent ON notice_event(person,id)')


def preferences(db, uid):
    row = db.execute('SELECT prefs FROM notice_prefs WHERE person=?',(uid,)).fetchone()
    return json.loads(row[0]) if row else DEFAULTS.copy()


def store(db, uid, prefs):
    db.execute('REPLACE INTO notice_prefs VALUES(?,?)',(uid,json.dumps(prefs)))


def read(db, user, devices=False):
    uid = user['id']
    chat = visible(user,'chat')
    tasks = visible(user,'assignments')
    ready = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='notice_event'").fetchone()
    prefs = preferences(db,uid) if ready else DEFAULTS.copy()
    result = dict(prefs=prefs,chat=chat,tasks=tasks,events=[])
    if ready:
        rows = db.execute('SELECT id,kind,target FROM notice_event WHERE person=? ORDER BY id DESC LIMIT 20',(uid,))
        result['events'] = [dict(id=i,kind=k,target=t) for i,k,t in rows
                            if ((k=='chat' and chat and prefs['inAppChat']) or
                                (k=='task' and tasks and prefs['inAppTask']))][::-1]
    if devices:
        result['devices'] = [r[0] for r in db.execute(
            'SELECT device FROM notice_device WHERE person=?',(uid,))] if ready else []
    return result


def feed(app, user):
    with closing(sqlite3.connect(app.data.path,timeout=2)) as db:
        return dict(read(db,user),due=reminders.due(app,user,db))


def payload(kind, target=None):
    text = {'chat':'Máte novou zprávu v chatu.', 'task':'Máte nový úkol v úkolníčku.',
            'attendance':'Nezapomeňte vyplnit dnešní docházku.',
            'lunch':'Nezapomeňte si vyplnit obědy.',
            'chat-test':'Zkouška upozornění na novou zprávu v chatu.',
            'task-test':'Zkouška upozornění na nový úkol.',
            'lunch-test':'Zkouška připomínky · Nezapomeňte si vyplnit obědy.',
            'test':'Zkušební upozornění z portálu kliniky.'}
    return dict(title='Stomatologie Ambrožovi',body=text[kind],
                tag='team-'+kind+('-'+str(target) if target else ''))


def queue(db, recipients, kind, target, pending):
    """Called only for a newly inserted message/task, never for a replay of its nonce."""
    schema(db)
    for uid in recipients:
        prefs = preferences(db,uid)
        if prefs['inApp'+kind.title()]:
            db.execute('INSERT INTO notice_event(person,kind,target) VALUES (?,?,?)',(uid,kind,target))
            db.execute('''DELETE FROM notice_event WHERE person=? AND id NOT IN
                (SELECT id FROM notice_event WHERE person=? ORDER BY id DESC LIMIT 20)''',(uid,uid))
        if prefs['push'+kind.title()]:
            for device, blob in db.execute('SELECT device,data FROM notice_device WHERE person=?',(uid,)):
                pending.append((uid,device,blob,payload(kind,target)))


def send(app, blob, message):
    try:
        sub = json.loads(app.notice_box.decrypt(blob))
        return app.notice_push.send(sub,message)
    except Exception:
        return 'failed'


def deliver(app, pending):
    """The durable commit must precede every external delivery. Never retry a saved chat POST."""
    deadline = time.monotonic()+14
    def dispatch(item):
        if time.monotonic() >= deadline:
            return 'retry'
        return send(app, item[2], item[3])
    with ThreadPoolExecutor(max_workers=min(12,len(pending))) as workers:
        outcomes = list(workers.map(dispatch,pending))
    gone = [item[:3] for item,code in zip(pending,outcomes) if code=='gone']
    if gone:
        with closing(sqlite3.connect(app.data.path,timeout=3)) as db,db:
            db.executemany('DELETE FROM notice_device WHERE person=? AND device=? AND data=?',gone)
    if any(code not in ('ok','gone') for code in outcomes):
        print('Portal: team push not accepted for one or more subscriptions',flush=True)
    return bool(gone)


def handle(app, user, fields, post):
    uid = user['id']
    check(type(fields.get('user')) is int and fields['user']==uid,'Přihlášený účet se změnil.',403)
    action = fields.get('action') if post else None
    params = {'settings':{'prefs'},'subscribe':{'subscription'},'subscribeReminders':{'subscription'},'unsubscribe':{'device'},
              'disconnectAll':set(),'test':{'device'},**{key:set() for key in TRIALS},'prepare':set()}
    if post:
        check(type(action) is str and action in params and set(fields)=={'user','action'}|params[action])
    else:
        check(set(fields)=={'user'})
    if action=='prepare' and getattr(app,'notice_setup',False):
        configure(app,app.data.path.parent,True)
    enabled = bool(app.notice_push and app.notice_box and app.notice_push.public_key)
    if action in ('subscribe','subscribeReminders','test',*TRIALS):
        check(enabled,'Mobilní upozornění nejsou dostupná.',503)
    if action=='subscribe':
        check(visible(user,'chat') or visible(user,'assignments'),'Týmové funkce nejsou povoleny.',403)
    trial = None
    with closing(sqlite3.connect(app.data.path,timeout=5)) as db,db:
        if post:
            db.execute('BEGIN IMMEDIATE')
            schema(db)
        if action=='settings':
            prefs = fields['prefs']
            check(type(prefs) is dict and set(prefs)==set(DEFAULTS)
                  and all(type(v) is bool for v in prefs.values()),'Neplatná volba upozornění.')
            store(db,uid,prefs)
            for k in ('chat','task'):
                if not prefs['inApp'+k.title()]:
                    db.execute('DELETE FROM notice_event WHERE person=? AND kind=?',(uid,k))
        elif action in ('subscribe','subscribeReminders'):
            sub = app.notice_push.validate(fields['subscription'])
            device = hashlib.sha256(sub['endpoint'].encode()).hexdigest()
            phones = read(db,user,True)['devices']
            check(device in phones or len(phones)<DEVICES,'Odpojte nejprve nepoužívaná zařízení.')
            blob = app.notice_box.encrypt(json.dumps(sub).encode())
            db.execute('REPLACE INTO notice_device(device,person,data) VALUES(?,?,?)',(device,uid,blob))
            if action=='subscribe' and not phones:
                prefs = preferences(db,uid)
                if not (prefs['pushChat'] or prefs['pushTask']):
                    prefs.update(pushChat=visible(user,'chat'),pushTask=visible(user,'assignments'))
                    store(db,uid,prefs)
        elif action in ('test','unsubscribe'):
            device = fields['device']
            check(type(device) is str and re.fullmatch('[a-f0-9]{64}',device))
            row = db.execute('SELECT data FROM notice_device WHERE person=? AND device=?',(uid,device)).fetchone()
            check(row,'Zařízení není připojeno k tomuto účtu.',403)
            if action=='unsubscribe':
                db.execute('DELETE FROM notice_device WHERE person=? AND device=?',(uid,device))
            else:
                trial = row[0]
        elif action in TRIALS:
            if action!='testLunch':
                check(visible(user,'chat' if action=='testChat' else 'assignments'),'Tato funkce není dostupná.',403)
            targets = db.execute('SELECT device,data FROM notice_device WHERE person=?',(uid,)).fetchall()
            check(targets,'Nejdřív povolte oznámení na svém zařízení.')
        elif action=='disconnectAll':
            db.execute('DELETE FROM notice_device WHERE person=?',(uid,))
        result = read(db,user,True)
        result.update(due=reminders.due(app,user,db),pushKey=app.notice_push.public_key if enabled else '',
                      needsSetup=bool(getattr(app,'notice_setup',False)))
    if action in TRIALS:
        # A manual test never consumes the scheduled reminder.
        with ThreadPoolExecutor(max_workers=DEVICES) as pool:
            codes = list(pool.map(lambda item: send(app,item[1],payload(TRIALS[action])),targets))
        expired = [(uid,*item) for item,code in zip(targets,codes) if code=='gone']
        if expired:
            with closing(sqlite3.connect(app.data.path,timeout=5)) as db,db:
                db.executemany('DELETE FROM notice_device WHERE person=? AND device=? AND data=?',expired)
                result['devices'] = read(db,user,True)['devices']
        result['testSummary'] = dict(total=len(codes),accepted=codes.count('ok'),expired=len(expired))
    if trial:
        code = send(app,trial,payload('test'))
        result['testResult'] = code
        if code=='gone':
            with closing(sqlite3.connect(app.data.path,timeout=5)) as db,db:
                db.execute('DELETE FROM notice_device WHERE person=? AND device=? AND data=?',(uid,device,trial))
            result['devices'].remove(device)
    return result
