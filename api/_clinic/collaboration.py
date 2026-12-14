"""Participant-only staff work and messages in the clinic database."""
from contextlib import closing
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import re
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS team_room(
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, direct TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS team_member(
 room INTEGER REFERENCES team_room(id), person INTEGER, seen INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY (room,person));
CREATE INDEX IF NOT EXISTS team_people ON team_member(person,room);
CREATE TABLE IF NOT EXISTS team_message(
 id INTEGER PRIMARY KEY, room INTEGER NOT NULL REFERENCES team_room(id),
 author INTEGER NOT NULL, text TEXT NOT NULL, at TEXT NOT NULL,
 nonce TEXT NOT NULL, signature TEXT NOT NULL, UNIQUE(author,nonce));
CREATE INDEX IF NOT EXISTS team_thread ON team_message(room,id);
CREATE TABLE IF NOT EXISTS team_job(
 id INTEGER PRIMARY KEY, creator INTEGER NOT NULL, assignee INTEGER NOT NULL,
 title TEXT NOT NULL,due TEXT NOT NULL,status TEXT NOT NULL,
 at TEXT NOT NULL,updated TEXT NOT NULL,version INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS team_event(
 id INTEGER PRIMARY KEY, job INTEGER NOT NULL REFERENCES team_job(id),
 author INTEGER NOT NULL,status TEXT NOT NULL,note TEXT NOT NULL,at TEXT NOT NULL,
 nonce TEXT NOT NULL,signature TEXT NOT NULL, UNIQUE(author,nonce));
CREATE INDEX IF NOT EXISTS team_by_job ON team_event(job,id);
"""
DENIED = 'K této konverzaci nebo úkolu nemáte přístup.'


class Rejected(Exception):
    def __init__(self,status,reason):
        super().__init__(reason)
        self.status=status


def check(ok,reason='Zkontrolujte zadané údaje.',status=400):
    if not ok:
        raise Rejected(status,reason)


def number(n):
    check(type(n) is int and 0<n<2**53)
    return n


def text(s,limit,optional=False,multi=False):
    check(type(s) is str and len(s)<=limit and all(
        c.isprintable() or c=='\u00a0' or (multi and c in '\r\n\t') for c in s),
        f'Zkontrolujte text. Maximum je {limit} znaků.')
    s=s.strip().replace('\r\n','\n').replace('\r','\n')
    check(optional or s,'Doplňte prosím text.')
    return s


def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def visible(info,area):
    return info['status']=='active' and (info['admin'] or 'no_'+area not in info['permissions'])


def person(info):
    return {k:info[k] for k in ('id','name','role')}


def members(db,room):
    return [r[0] for r in db.execute('SELECT person FROM team_member WHERE room=? ORDER BY person',(room,))]


def replay(db,area,uid,fields):
    nonce=fields.get('nonce')
    check(type(nonce) is str and re.fullmatch('[a-fA-F0-9]{32}',nonce))
    signature=sha256(json.dumps(fields,sort_keys=True).encode()).hexdigest()
    # Do not duplicate a submission after a lost response or a cloud retry.
    sql=('SELECT id,signature FROM team_message WHERE author=? AND nonce=?'
         if area=='chat' else 'SELECT job,signature FROM team_event WHERE author=? AND nonce=?')
    previous=db.execute(sql,(uid,nonce)).fetchone()
    if previous:
        check(previous[1]==signature,'Tento požadavek už byl použit. Obnovte seznam.',409)
    return previous[0] if previous else None,nonce,signature


def tasks(db,uid,people):
    mine={}
    for row in db.execute('SELECT * FROM team_job WHERE creator=? OR assignee=? ORDER BY updated DESC,id DESC',(uid,uid)):
        item=dict(row)
        for key in ('creator','assignee'):
            item[key+'Name']=people[item[key]]['name']
        item['events']=[]
        mine[row['id']]=item
    for event in db.execute("""SELECT job,author,e.status,note,e.at FROM team_event e
      JOIN team_job j ON j.id=e.job WHERE j.creator=? OR j.assignee=? ORDER BY e.id""",(uid,uid)):
        item=dict(event)
        mine[item.pop('job')]['events'].append(item)
    return list(mine.values())


def record_task(db,uid,d,active,emit):
    action=d.get('action')
    check(action in ('create','update'))
    previous,nonce,signature=replay(db,'assignments',uid,d)
    if previous:
        return {'id':previous}
    note=text(d.get('note',''),1200,True,True)
    at=now()
    if action=='create':
        check(set(d)<={'user','action','title','assignee','due','note','nonce'})
        assignee=number(d.get('assignee'))
        check(assignee!=uid and assignee in active,'Vyberte jiného aktivního člena týmu.')
        title=text(d.get('title'),140)
        due=d.get('due','')
        check(type(due) is str and (not due or re.fullmatch('[0-9]{4}-[0-9]{2}-[0-9]{2}',due)))
        if due:
            try: date.fromisoformat(due)
            except ValueError: raise Rejected(400,'Opravte datum splnění.') from None
        status='new'
        job=db.execute("""INSERT INTO team_job(creator,assignee,title,due,status,at,updated,version)
                         VALUES(?,?,?,?,?,?,?,1)""",(uid,assignee,title,due,status,at,at)).lastrowid
    else:
        check(set(d)<={'user','action','id','version','status','note','nonce'})
        job=number(d.get('id'))
        row=db.execute('SELECT * FROM team_job WHERE id=? AND (creator=? OR assignee=?)',
                       (job,uid,uid)).fetchone()
        check(row,DENIED,403)
        status=d.get('status','')
        check(status in ('working','rejected','done','') and (note or status),'Přidejte poznámku nebo zvolte stav.')
        check(not status or row['assignee']==uid,'Stav může změnit jen řešitel úkolu.',403)
        check(number(d.get('version'))==row['version'],'Úkol se mezitím změnil. Obnovte seznam a ověřte změny.',409)
        check(row['version']<100,'Úkol dosáhl limitu 100 záznamů. Založte navazující úkol.')
        db.execute('UPDATE team_job SET status=?,updated=?,version=version+1 WHERE id=?',
                   (status or row['status'],at,job))
    db.execute('INSERT INTO team_event(job,author,status,note,at,nonce,signature) VALUES(?,?,?,?,?,?,?)',
               (job,uid,status,note,at,nonce,signature))
    if emit and action=='create':
        emit(db,[assignee],'task',job)
    return {'id':job}


def room_list(db,uid):
    result=[]
    for row in db.execute("""SELECT r.id,r.title,m.seen,
       (SELECT MAX(id) FROM team_message WHERE room=r.id) AS last
       FROM team_member m JOIN team_room r ON r.id=m.room WHERE m.person=?
       ORDER BY last DESC,r.id DESC""",(uid,)):
        rid=row['id']
        last=None
        unread=0
        if row['last']:
            last=dict(db.execute('SELECT id,author,text,at FROM team_message WHERE room=? AND id=?',
                                 (rid,row['last'])).fetchone())
            if len(last['text'])>180:
                last['text']=last['text'][:180]+'…'
            unread=db.execute('SELECT COUNT(*) FROM team_message WHERE room=? AND id>? AND author!=?',
                              (rid,row['seen'],uid)).fetchone()[0]
        result.append(dict(id=rid,title=row['title'],members=members(db,rid),last=last,unread=unread))
    return result


def conversation(db,uid,d,post,people,active,emit):
    if post and d.get('action')=='create':
        check(set(d)<={'user','action','title','members'})
        invited=d.get('members')
        check(type(invited) is list and 1<=len(invited)<=50,'Vyberte jednoho až 50 kolegů.')
        group=sorted({number(i) for i in invited}|{uid})
        check(len(group)==len(invited)+1 and set(group)<=active,'Vyberte jiné aktivní členy týmu.')
        title=text(d.get('title',''),80,True)
        direct=None
        if len(group)==2:
            check(not title,'Soukromá konverzace se pojmenovává podle účastníků.')
            direct=':'.join(map(str,group))
            existing=db.execute('SELECT id FROM team_room WHERE direct=?',(direct,)).fetchone()
            if existing: return {'id':existing[0]}
        else:
            check(title,'Zadejte název skupiny.')
        check(db.execute('SELECT COUNT(*) FROM team_member WHERE person=?',(uid,)).fetchone()[0]<250,
              'Dosáhli jste limitu konverzací. Použijte stávající skupinu.')
        room=db.execute('INSERT INTO team_room(title,direct) VALUES(?,?)',(title,direct)).lastrowid
        db.executemany('INSERT INTO team_member(room,person) VALUES(?,?)',[(room,i) for i in group])
        return {'id':room}

    room=number(d.get('room'))
    group=members(db,room)
    check(uid in group,DENIED,403)
    writable=any(i!=uid and i in active for i in group)
    if not post:
        check(set(d)<={'room','before','user'})
        before=number(d['before']) if 'before' in d else 2**53
        rows=list(db.execute('SELECT id,author,text,at FROM team_message WHERE room=? AND id<? ORDER BY id DESC LIMIT 61',
                             (room,before)))
        return dict(members=[person(people[i]) for i in group],writable=writable,
                    messages=[dict(r) for r in reversed(rows[:60])],more=len(rows)>60)
    if d.get('action')=='read':
        check(set(d)=={'user','action','room','until'})
        latest=number(d['until'])
        check(db.execute('SELECT 1 FROM team_message WHERE room=? AND id=?',(room,latest)).fetchone())
        db.execute('UPDATE team_member SET seen=MAX(seen,?) WHERE room=? AND person=?',(latest,room,uid))
        return {'ok':True}
    check(d.get('action')=='send' and set(d)=={'user','action','room','text','nonce'})
    previous,nonce,signature=replay(db,'chat',uid,d)
    if previous: return {'id':previous}
    check(writable,'V konverzaci není dostupný žádný další příjemce.',403)
    message=text(d['text'],2000,multi=True)
    mid=db.execute('INSERT INTO team_message(room,author,text,at,nonce,signature) VALUES(?,?,?,?,?,?)',
                   (room,uid,message,now(),nonce,signature)).lastrowid
    if emit:
        emit(db,[i for i in group if i!=uid and i in active],'chat',room)
    return {'id':mid}


def handle(store,auth,uid,area,fields,post,emit=None):
    check(number(fields.get('user'))==uid,'Účet se změnil. Obnovte stránku.',403)
    people={u['id']:u for u in auth.users()}
    check(uid in people and visible(people[uid],area),DENIED,403)
    active={i for i,info in people.items() if visible(info,area)}
    with closing(sqlite3.connect(store.path,timeout=10)) as db,db:
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='team_event'").fetchone():
            db.executescript('BEGIN IMMEDIATE;\n'+SCHEMA+'\nCOMMIT;')
        db.execute('BEGIN IMMEDIATE' if post else 'BEGIN')
        if area=='inbox':
            check(not post and set(fields)=={'user'})
            unread=opened=0
            if visible(people[uid],'chat'):
                unread=db.execute("""SELECT COUNT(*) FROM team_message t JOIN team_member m ON m.room=t.room
                       WHERE m.person=? AND t.id>m.seen AND t.author!=?""",(uid,uid)).fetchone()[0]
            if visible(people[uid],'assignments'):
                opened=db.execute("SELECT COUNT(*) FROM team_job WHERE assignee=? AND status IN ('new','working')",
                                  (uid,)).fetchone()[0]
            return dict(unread=unread,opened=opened)
        if post and fields.get('action')!='read':
            # Leave room for unrelated clinic data in the bounded pilot snapshot.
            size=db.execute('PRAGMA page_count').fetchone()[0]*db.execute('PRAGMA page_size').fetchone()[0]
            check(size < 20*1024*1024,'Prostor pro týmová data je plný. Kontaktujte správce.',507)
        if area=='chat' and (post or 'room' in fields):
            return conversation(db,uid,fields,post,people,active,emit)
        if area=='assignments' and post:
            return record_task(db,uid,fields,active,emit)
        check(not post and set(fields)=={'user'})
        result=dict(me=uid,people=[person(u) for i,u in people.items() if i in active])
        if area=='assignments':
            result['tasks']=tasks(db,uid,people)
        else:
            result['rooms']=room_list(db,uid)
        return result
