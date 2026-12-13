"""Server-side personal lunch menus, consent, single-use order previews and reminders."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from contextlib import closing
from urllib.parse import urlsplit
from collections import defaultdict
import sqlite3, json, time, threading, secrets, hashlib, re
from lunch_provider import Provider,ProviderError
from push_mobile import MobilePush
from lunch_mail import send_lunch
from meal_shapes import canteens,menu,preview

try: PRAGUE=ZoneInfo('Europe/Prague')
except ZoneInfoNotFoundError: PRAGUE=None
try: from cryptography.fernet import Fernet
except (ImportError,OSError): Fernet=None

def today(now):
    if PRAGUE:return datetime.fromtimestamp(now,PRAGUE).date()
    # Local fallback for Windows before the tzdata package has been installed.
    d=datetime.fromtimestamp(now,timezone.utc)
    def change(month):
        last=datetime(d.year,month,31,1,tzinfo=timezone.utc)
        return last-timedelta(days=(last.weekday()+1)%7)
    return (d+timedelta(hours=2 if change(3)<=d<change(10) else 1)).date()

def digest(text):return hashlib.sha256(text.encode()).hexdigest()
def initial():
    return dict(prefs={'emailNew':True,'emailReminder':True,'pushNew':False,'pushReminder':False},
                canteens=[],canteen=0,days=[],updated=0,lastTry=0,log={},skip=[],queue=[],error='',delivery={})
def require(ok,reason):
    if not ok: raise ValueError(reason)
def label(ds):
    vals=[str(int(d[8:]))+'. '+str(int(d[5:7]))+'.' for d in sorted(ds)]
    return ', '.join(vals[:6])+(' a další dny' if len(vals)>6 else '')
def open_lunches(day):
    return [f for f in day['foods'] if f['lunch'] and f['open'] and day['open']]
def ordered(day):
    return any(f['lunch'] and (f['ordered'] or f['basket']) for f in day['foods'])
def current(doc):
    return next((c for c in doc['canteens'] if c['id']==doc['canteen']),None)
def reset_menu(doc):
    doc.update(canteen=0,days=[],updated=0,lastTry=0,log={},skip=[],queue=[],error='',delivery={})

class Lunch:
    interval=1800
    def __init__(self,private,app,clock=time.time):
        self.app,self.clock=app,clock
        self.provider=Provider(private,app.origin)
        self.push=MobilePush(private,app.cfg.get('push_contact','mailto:info@ambroz-dental.cz'))
        self.db=private/'jidelnicky.db'
        self.locks=defaultdict(threading.RLock)
        self.pending={}
        self.events=threading.Event()
        self.stopped=threading.Event()
        self.terms={}
        self.box=None
        if Fernet and self.push.public_key:
            key=private/'mobil.key'
            try:
                if not key.exists():
                    with key.open('xb') as f:f.write(Fernet.generate_key())
                self.box=Fernet(key.read_bytes())
            except (OSError,ValueError):
                self.box=None
        with closing(sqlite3.connect(self.db)) as con,con:
            con.executescript('''CREATE TABLE IF NOT EXISTS lunch(id INTEGER PRIMARY KEY,doc TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS phones(endpoint TEXT PRIMARY KEY, owner INTEGER, data BLOB);''')
    def get(self,uid):
        with closing(sqlite3.connect(self.db)) as con:
            row=con.execute('SELECT doc FROM lunch WHERE id=?',(uid,)).fetchone()
            return json.loads(row[0]) if row else initial()
    def save(self,uid,doc):
        with closing(sqlite3.connect(self.db)) as con,con:
            con.execute('REPLACE INTO lunch VALUES(?,?)',(uid,json.dumps(doc,ensure_ascii=False)))
    def devices(self,uid):
        with closing(sqlite3.connect(self.db)) as con:
            return dict(con.execute('SELECT endpoint,data FROM phones WHERE owner=?',(uid,)))
    def remove(self,uid,ep=None):
        with closing(sqlite3.connect(self.db)) as con,con:
            if ep is None:con.execute('DELETE FROM phones WHERE owner=?',(uid,))
            else:con.execute('DELETE FROM phones WHERE owner=? AND endpoint=?',(uid,ep))
    def subscribe(self,uid,sub):
        require(self.box,'Mobilní upozornění nejsou dostupná. Požádejte správce o nastavení.')
        item=self.push.validate(sub)
        ep=digest(item['endpoint'])
        active=self.devices(uid)
        require(len(active)<8 or ep in active,'Odpojte nejprve nepoužívaná zařízení.')
        with closing(sqlite3.connect(self.db)) as con,con:
            con.execute('REPLACE INTO phones VALUES(?,?,?)',(ep,uid,self.box.encrypt(json.dumps(item).encode())))
    def public(self,uid,doc):
        connected=self.provider.connected(uid)
        v={k:doc[k] for k in ('prefs','delivery')}
        if connected:
            v.update({k:doc[k] for k in ('canteens','canteen','days','updated','skip','error')})
        v.update(connected=connected,available=bool(self.provider.available),
                 mail=bool(self.app.cfg.get('smtp_host')),devices=list(self.devices(uid)),
                 pushKey=self.push.public_key if self.box else '',terms=self.terms.get(uid,'') if connected else '')
        return v
    def trial(self,user,doc,data):
        uid=user['id']
        channel=data.get('channel')
        require(channel in ('email','push') and data.get('approved') is True,'Potvrďte odeslání zkušebního upozornění.')
        require(doc['prefs'][channel+'New'] or doc['prefs'][channel+'Reminder'],'Nejprve zapněte požadovaný druh upozornění.')
        title='Obědy · zkouška upozornění'
        body='Toto je zkušební zpráva z portálu kliniky. Žádné jídlo se neobjednalo.'
        key=secrets.token_hex(16)
        if channel=='email':
            require(self.app.cfg.get('smtp_host'),'Pro e-mail nastavte SMTP.')
            state=send_lunch(self.app.cfg,user['email'],title,body,self.app.origin+'/#obedy',key)
        else:
            addr=data.get('device')
            require(self.box and isinstance(addr,str),'Připojte nejprve své zařízení.')
            value=self.devices(uid).get(addr)
            require(value,'Připojte nejprve své zařízení.')
            try:state=self.push.send(json.loads(self.box.decrypt(value)),dict(title=title,body=body,tag='lunch-'+key))
            except Exception:state='failed'
            if state=='gone':self.remove(uid,addr)
        doc['delivery'][channel]={'state':'failed' if state=='retry' else state,'at':int(self.clock())}
        self.save(uid,doc)
        require(state=='ok','Zprávu se nepodařilo předat. Zkontrolujte nastavení a dostupnost služby.')
        return dict(self.public(uid,doc),notice='Služba přijala zkušební zprávu. Zkontrolujte si '+('e-mail.' if channel=='email' else 'telefon.'))
    def finish(self,uid,token,state,code):
        with self.locks[uid]:
            self.provider.finish(uid,token,state,code)
            doc=self.get(uid)
            reset_menu(doc);doc["canteens"]=[]
            self.pending.pop(uid,None);self.terms.pop(uid,None)
            self.save(uid,doc)
            try:self.catalog(uid,doc)
            except ValueError as ex:doc['error']=str(ex)
            self.save(uid,doc)
            self.events.set()
    def catalog(self,uid,doc):
        choices=canteens(self.provider.call(uid,'list_canteens',{}))
        doc['canteens']=choices
        if not current(doc):reset_menu(doc)
        if len(choices)==1:doc['canteen']=choices[0]['id']
        if current(doc):self.refresh(uid,doc)
        else:doc['error']='' if choices else 'U účtu jídelny není dostupný žádný jídelní lístek.'
    def refresh(self,uid,doc):
        c=current(doc)
        require(c,'Vyberte jídelní lístek.')
        now=int(self.clock())
        first=today(now);last=first+timedelta(days=30)
        doc['lastTry']=now
        try:
            raw=self.provider.call(uid,'list_menu',{'company_id':c['id'],'from':str(first),'to':str(last)})
            days=[d for d in menu(raw,c['instant']) if str(first)<=d['date']<=str(last)]
            doc.update(days=days,updated=now,error='')
            self.observe(uid,doc,now)
            self.save(uid,doc)
        except ValueError as ex:
            doc['error']=str(ex)
            self.save(uid,doc)
            raise
    def observe(self,uid,doc,now):
        # One reminder clock per newly opened date. Store seen IDs independently of
        # menu edits or transient failures. No polling window extends past 31 days.
        date=str(today(now))
        doc['log']={k:v for k,v in doc['log'].items() if k>=date}
        doc['skip']=[s for s in doc['skip'] if s>=date]
        new=[];remind=[]
        for d in doc['days']:
            day=d['date']
            keys={f['id'] for f in open_lunches(d)}
            if not keys:
                if day in doc['log'] and now-doc['log'][day]['first']>=86400:doc['log'][day]['done']=True
                continue
            log=doc['log'].setdefault(day,dict(seen=[],first=now,done=False))
            unseen=keys.difference(log['seen'])
            if unseen:log['seen']=sorted(keys.union(log['seen']))
            if day in doc['skip']:
                if now>=log['first']+86400:log['done']=True
                continue
            if unseen:new.append(day)
            if not log['done'] and now>=log['first']+86400:
                log['done']=True
                if not ordered(d):remind.append(day)
        for event,dates in [('New',[v for v in new if v not in remind]),('Reminder',remind)]:
            if not dates:continue
            for channel,addr in [('email','email')]+[('push',ep) for ep in self.devices(uid)]:
                if not doc['prefs'][channel+event]:continue
                if channel=='email' and not self.app.cfg.get('smtp_host'):continue
                if channel=='push' and not self.box:continue
                doc['queue'].append(dict(event=event,channel=channel,addr=addr,dates=dates,key=secrets.token_hex(16),
                                         ready=now,created=now,tries=0))
    def deliver(self,user,doc):
        uid=user['id'];now=int(self.clock())
        open_days={d['date']:d for d in doc['days'] if open_lunches(d) and d['date'] not in doc['skip']}
        for job in list(doc['queue']):
            if job['ready']>now:continue
            channel,ev=job['channel'],job['event']
            reminder=ev=='Reminder'
            doc['queue'].remove(job)
            days=[d for d in job['dates'] if d in open_days and (not reminder or not ordered(open_days[d]))]
            if not days or not doc['prefs'][channel+ev] or now-job['created']>21600:continue
            # Reserve before handing off to mail/push transport to avoid sending twice on restart.
            self.save(uid,doc)
            title='Připomínka objednávky obědů' if reminder else 'Nové obědy v nabídce'
            body=('Ještě nemáte vybraný oběd na ' if reminder else 'V jídelníčku jsou nové obědy na ')+label(days)
            if channel=='email':
                state=send_lunch(self.app.cfg,user['email'],title,body,self.app.origin+'/#obedy',job['key']) if self.app.cfg.get('smtp_host') else 'failed'
            else:
                item=self.devices(uid).get(job['addr'])
                if not item or not self.box:continue
                try:
                    sub=json.loads(self.box.decrypt(item))
                    state=self.push.send(sub,dict(title=title,body=body,tag='lunch-'+job['key']))
                except Exception:state='failed'
                if state=='gone':self.remove(uid,job['addr'])
            if state=='retry' and job['tries']<3:
                job['ready']=now+(120,600,1800)[job['tries']]
                job['tries']+=1
                doc['queue'].append(job)
            elif state=='retry':state='failed'
            doc['delivery'][channel]={'state':state,'at':now}
        self.save(uid,doc)
    def tick(self):
        for u in self.app.auth.users():
            uid=u['id']
            if u['status']!='active' or self.stopped.is_set():continue
            try:
                with self.locks[uid]:
                    if not self.provider.connected(uid):continue
                    doc=self.get(uid)
                    if not current(doc):continue
                    if not any(doc['prefs'].values()) and not doc['queue']:continue
                    now=int(self.clock())
                    waiting=any(j['ready']<=now for j in doc['queue'])
                    due=any(not v['done'] and v['first']+86400<=now and any(d['date']==k for d in doc['days']) for k,v in doc['log'].items())
                    # If due, verify server-side orders even when the dish was ordered in another app.
                    if now-doc['lastTry']>=self.interval or ((due or waiting) and not doc['error'] and now-doc['lastTry']>=60):
                        self.refresh(uid,doc)
                    if doc['queue'] and not doc['error'] and now-doc['updated']<60:
                        active=next((x for x in self.app.auth.users() if x['id']==uid and x['status']=='active'),None)
                        if active:self.deliver(active,doc)
            except Exception:
                # A failed canteen must never pause the poller for other accounts.
                continue
    def run(self):
        while not self.stopped.is_set():
            self.events.clear()
            try:self.tick()
            except Exception:pass
            self.events.wait(60)
    def stop(self):
        self.stopped.set();self.events.set()

    def find(self,doc,data):
        d=next((d for d in doc['days'] if d['date']==data['date']),None)
        require(d is not None and d['date']>=str(today(self.clock())),'Zvolte datum z aktuálního jídelníčku.')
        item=next((f for f in d['foods'] if f['id']==data['food']),None)
        require(item and item['open'] and d['open'],'Toto jídlo už nelze objednat. Obnovte jídelníček.')
        return d,item
    def before(self,uid,session,doc,data):
        require(type(data.get('amount')) is int and 1<=data['amount']<=20 and type(data.get('food')) is int
                and type(data.get('date')) is str,'Zkontrolujte výběr a počet porcí.')
        require(current(doc) and data.get('company')==doc['canteen'],'Znovu vyberte jídelní lístek.')
        self.pending.pop(uid,None)
        self.refresh(uid,doc)
        day,item=self.find(doc,data)
        amount=data['amount']
        require(amount!=(item['basket'] if current(doc)['instant'] else item['ordered']),
                'Tento počet porcí už je zadaný.')
        args=dict(company_id=doc['canteen'],food_id=item['id'],amount=amount,idempotency_key=secrets.token_urlsafe(27))
        raw=self.provider.call(uid,'place_order',dict(args,dry_run=True))
        require(isinstance(raw,dict) and raw.get('status') in ('preview','needs_confirmation'),
                'Jídelna nepotvrdila náhled. Zkontrolujte stav u jídelny.')
        fields=preview(raw)
        require(item['price'] or any(label.split(' · ')[-1] in ('Cena','Cena za porci','Cena celkem','Celkem','K úhradě','Cena objednávky','Cena jídla')
                and re.search(r'\d',value) for label,value in fields),'Náhled neobsahuje údaje o ceně. Dokončete výběr přímo u jídelny.')
        token=secrets.token_urlsafe(32)
        self.pending[uid]=dict(token=digest(token),session=digest(session),args=args,
                               date=day['date'],food=item['id'],item=item,expires=self.clock()+300)
        return {'preview':dict(token=token,fields=fields,food=item,date=day['date'],amount=amount,instant=current(doc)['instant'])}
    def confirm(self,uid,session,doc,data):
        p=self.pending.get(uid)
        require(p and data.get('approved') is True and isinstance(data.get('token'),str)
                and secrets.compare_digest(p['token'],digest(data['token']))
                and secrets.compare_digest(p['session'],digest(session)) and self.clock()<p['expires']
                and p['args']['company_id']==doc['canteen'],'Platnost náhledu skončila. Zkontrolujte objednávku znovu.')
        self.pending.pop(uid,None)
        self.refresh(uid,doc)
        day,item=self.find(doc,p)
        require(all(item[k]==p['item'][k] for k in ('price','name','ordered','basket')),
                'Změnila se cena, jídlo nebo počet porcí. Otevřete nový náhled.')
        result=self.provider.call(uid,'place_order',dict(p['args'],confirm=True))
        status=result.get('status','') if isinstance(result,dict) else ''
        require(status in ('ordered','changed','saved','duplicate','added_to_basket','in_basket','basket','basket_updated'),
                'Uložení objednávky se nepodařilo ověřit. Neopakujte akci a ověřte stav u jídelny.')
        if day['date'] in doc['skip']:doc['skip'].remove(day['date'])
        self.save(uid,doc)
        basket=current(doc)['instant'] or 'basket' in status
        note='Jídlo je v košíku. Platbu dokončete u jídelny.' if basket else 'Jídelna potvrdila objednávku.'
        if status=='duplicate':note='Požadavek byl již zpracován. Zkontrolujte objednané porce.'
        try:self.refresh(uid,doc)
        except ValueError:note+=' Jídelníček se nepodařilo aktualizovat.'
        return {'notice':note}
    def handle(self,user,session,data=None):
        uid=user['id']
        with self.locks[uid]:
            doc=self.get(uid)
            if data is None:return self.public(uid,doc)
            a=data.get('action')
            if a=='connect':
                require(self.provider.available,'Na serveru je nutné doinstalovat podporu obědů.')
                return {'redirect':self.provider.start(uid,session)}
            if a=='testNotice':return self.trial(user,doc,data)
            if a=='settings':
                prefs=data.get('prefs')
                require(isinstance(prefs,dict) and set(prefs)==set(doc['prefs']) and all(type(v) is bool for v in prefs.values()),'Neplatná volba upozornění.')
                doc['prefs']=prefs
                doc['queue']=[job for job in doc['queue'] if prefs[job['channel']+job['event']]]
            elif a=='subscribe':
                self.subscribe(uid,data.get('subscription'))
            elif a=='unsubscribe':
                ep=data.get('device')
                require(isinstance(ep,str) and re.fullmatch('[a-f0-9]{64}',ep),'Zvolte zařízení.')
                self.remove(uid,ep)
            elif a=='disconnect':
                self.provider.disconnect(uid);self.terms.pop(uid,None);self.pending.pop(uid,None)
                reset_menu(doc);doc["canteens"]=[]
            else:
                require(self.provider.connected(uid),'Propojte vlastní účet Objednávky obědů.')
                try:
                    if a=='select':
                        cid=data.get('company')
                        require(type(cid) is int and any(c['id']==cid for c in doc['canteens']),'Vyberte svoji jídelnu.')
                        if cid!=doc['canteen']:
                            self.pending.pop(uid,None)
                            reset_menu(doc)
                            doc['canteen']=cid
                        self.refresh(uid,doc)
                    elif a=='refresh':
                        self.terms.pop(uid,None)
                        self.catalog(uid,doc)
                    elif a=='skip':
                        day=data.get('date')
                        require(data.get('company')==doc['canteen'] and any(d['date']==day for d in doc['days']),'Zvolte datum na jídelníčku.')
                        require(type(data.get('skip')) is bool,'Vyberte stav dne.')
                        doc['skip']=[x for x in doc['skip'] if x!=day]+([day] if data['skip'] else [])
                    elif a=='preview':return self.before(uid,session,doc,data)
                    elif a=='confirm':
                        result=self.confirm(uid,session,doc,data)
                        return dict(self.public(uid,doc),**result)
                    else:raise ValueError('Neplatná volba.')
                except ProviderError as ex:
                    if ex.code=='terms_not_accepted':
                        try:
                            info=self.provider.call(uid,'get_terms_acceptance_link',{})
                            link=info.get('accept_url','')
                            u=urlsplit(link)
                            if u.scheme=='https' and u.hostname in ('www.objednavkaobedu.cz','objednavkaobedu.cz') and not u.username and not u.password:
                                self.terms[uid]=link
                        except Exception:pass
                    raise
            self.save(uid,doc)
            self.events.set()
            return self.public(uid,doc)

