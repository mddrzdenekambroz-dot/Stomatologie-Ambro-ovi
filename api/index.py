"""Vercel portal. Private credentials are supplied only in production."""
from pathlib import Path
import os, re, sys, threading, hmac, time, secrets
import sqlite3
import ipaddress
from contextlib import closing
from collections import defaultdict,deque
from types import SimpleNamespace
from urllib.parse import urlsplit
ROOT = Path(__file__).resolve().parent / '_clinic'
sys.path.insert(0,str(ROOT))

import portal
from vercel_state import State, Conflict, Unavailable

guard=threading.Lock()
recent=defaultdict(deque)
static=frozenset(('/', '/index.html','/registrace','/logo.png','/navod-gmail.pdf','/app.webmanifest','/pwa.js','/znak-192.png','/znak-512.png'))
static=static.union(portal.DISTRIBUTION_FILES)
auth_reads=frozenset(('/api/state','/api/history','/api/manual','/manual.pdf','/diar/prenos.zip',*portal.PRICE_LISTS,*portal.HR_TEMPLATES))
auth_posts=frozenset(('/api/catalog','/api/price','/api/mailcheck'))
public_posts=frozenset(('/api/bootstrap','/api/login','/api/register','/api/state'))
allowed=frozenset(('/api/today','/api/state','/api/bootstrap','/api/login','/api/logout','/api/register','/api/password','/api/mobile','/api/diar','/diar/prenos.zip',
    '/api/security','/api/reports','/api/mailcheck','/api/price','/api/catalog','/api/assignments','/api/chat','/api/inbox','/api/presence',
    '/api/operating-changes','/zastupy/tisk','/api/workday','/api/work-photo','/api/room-qr',
    '/api/users','/api/history','/api/registration','/api/draft','/api/persist','/api/supplier-orders','/api/lunch','/api/manual','/api/notices','/api/profile','/vedeni','/dochazka.html',
    '/manual.pdf', *portal.PRICE_LISTS, *portal.HR_TEMPLATES))

def verify_storage(snapshot, digest, supplied):
    """Pre-activation check, restricted to a separate private, non-account object."""
    window=int(time.time()//300)
    if snapshot.exists or not re.fullmatch('[a-f0-9]{64}',supplied):return False
    valid=any(hmac.compare_digest(supplied,hmac.digest(bytes.fromhex(digest),
           ('check-storage-v1/'+str(i)).encode(),'sha256').hex()) for i in (window-1,window,window+1))
    if not valid:return False
    blob=snapshot._blob
    path='portal-v1/write-check.bin'
    prev=blob.read(path)
    tag=prev[0] if prev else None
    for i in range(2):
        nonce=secrets.token_bytes(12)
        payload=nonce+snapshot._cipher.encrypt(nonce,secrets.token_bytes(32),b'write-check')
        blob.write(path,payload,tag)
        current=blob.read(path)
        if not current or current[1]!=payload:raise Unavailable()
        if i==0:old=current[0]
        tag=current[0]
    try:blob.write(path,secrets.token_bytes(48),old)
    except Conflict:return True
    raise Unavailable()

class LunchSettings:
    def __init__(self,store):self.store=store
    def handle(self,user,token,data):
        uid=user['id']
        prefs=self.store.get(uid,'meals') or {'emailNew':False,'emailReminder':False,'pushNew':False,'pushReminder':False}
        if data is not None:
            v=data.get('prefs')
            portal.require(data.get('action')=='settings' and type(v) is dict and set(v)==set(prefs)
                           and all(type(item) is bool for item in v.values()),400,'Použijte web jídelny.')
            prefs=v
            self.store.put(uid,meals=v)
        return dict(prefs=prefs,connected=False,available=False,devices=[],mail=False,pushKey='',delivery={},terms='')

class handler(portal.ClinicHandler):
    def reserve_login_mail(self):
        # A challenge and its rate limit must survive the end of this invocation.
        try:
            self.snapshot.commit()
            self.committed=True
        except Conflict:
            raise portal.RequestError(409,'Přihlášení se nepodařilo uložit. Zkuste to prosím znovu.') from None
        except Exception:
            raise portal.RequestError(503,'Ověřovací kód nebyl odeslán. Zkuste se přihlásit za chvíli.') from None

    def reserve_report(self):
        # A booking must exist durably before SMTP DATA can have any effect.
        try:
            self.snapshot.commit()
        except Conflict:
            raise portal.RequestError(409,'Data se mezitím změnila. Výkaz nebyl odeslán. Zkuste to znovu.')
        except Exception:
            raise portal.RequestError(503,'Výkaz nebyl odeslán. Nepodařilo se uložit záznam o odesílání.')

    def finalize_report(self,receipt,stamp,accepted):
        # Merge a receipt into the latest snapshot. Never retry SMTP DATA.
        for attempt in range(3):
            try:
                with State() as current:
                    if not current.exists:raise Unavailable()
                    with closing(sqlite3.connect(current.folder/'odeslani.db')) as db,db:
                        sql=("UPDATE reports SET state='ok' WHERE " if accepted else "DELETE FROM reports WHERE ")
                        changed=db.execute(sql+"receipt=? AND stamp=? AND state='pending'",(receipt,stamp))
                        if changed.rowcount!=1: raise Unavailable()
                        if not accepted:db.execute('DELETE FROM report_period WHERE receipt=?',(receipt,))
                    current.commit()
                    self.committed=True
                    return
            except Conflict: continue
            except Exception: break
        raise portal.RequestError(503,portal.posta.UNCERTAIN)

    def send_header(self,name,value):
        if name.lower()=='referrer-policy':value='no-referrer'
        return super().send_header(name,value)

    def reply(self,obj,status=200,mime='application/json; charset=utf-8',cookie=None,filename=None,*,inline=False):
        state=getattr(self,'snapshot',None)
        persist_limit=status==400 and getattr(self,'save_auth_limit',False)
        if state and self.command=='POST' and self.route not in auth_posts and self.route!='/api/presence' and (200<=status<300 or persist_limit) and not self.committed:
            try:
                if state.exists or self.route=='/api/bootstrap':
                    state.commit(bootstrap=self.route=='/api/bootstrap')
                self.committed=True
            except Conflict:
                return super().reply({'error':'Data se mezitím změnila. Obnovte stránku a zkuste akci znovu.'},409)
            except Exception:
                print('Portal: failed to commit private snapshot',flush=True)
                return super().reply({'error':'Uložení se nepodařilo potvrdit. Obnovte stránku a zkontrolujte stav.'},503)
        if cookie is not None and not self.committed:cookie=None
        return super().reply(obj,status,mime,cookie,filename,inline=inline)

    def load_private(self,app,snapshot):
        self.snapshot=snapshot
        app.auth=portal.Auth(snapshot.folder/'ucty.db')
        if getattr(snapshot,'auth_only',False):
            return None
        app.data=portal.Stored(snapshot.folder/'klinika.db')
        app.database=snapshot.folder/'odeslani.db'
        key=snapshot.folder/'odeslani.key'
        if app.database.exists() and not key.exists():raise Unavailable()
        app.secret=key.read_bytes() if key.exists() else None
        if (self.route in ('/api/notices','/api/profile') or self.route in portal.reminders.ROUTES
                or self.command=='POST' and self.route in ('/api/chat','/api/assignments','/api/workday')):
            portal.notices.configure(app,snapshot.folder)
        return key

    def scheduled(self,app,slot):
        if (self.command!='GET' or os.environ.get('VERCEL_ENV')!='production'
                or not portal.reminders.authorized(self.headers.get('Authorization'))):
            return self.reply({'error':'Nepovolený přístup.'},403)
        # Each retry starts with fresh state. Do not send until the reservation is durable.
        self.team_delivery=None
        for _ in range(3):
            with State() as snapshot:
                if not snapshot.exists:raise Unavailable()
                self.load_private(app,snapshot)
                pending=portal.reminders.reserve(app,slot)
                if pending:
                    try:snapshot.commit()
                    except Conflict:continue
                    self.team_delivery=pending
                return self.reply({'ok':True})
        return self.reply({'error':'Uložení připomínek se nezdařilo.'},503)

    def do_GET(self):
        real=self.server
        self.committed=False
        self.save_auth_limit=False
        self.snapshot=None
        self.route=urlsplit(self.path).path
        host=(self.headers.get('Host') or '').lower()
        prod=os.environ.get('VERCEL_PROJECT_PRODUCTION_URL','')
        self.server=app=SimpleNamespace(online=True,secure=True,preview=False,auth=None,root=ROOT,
            origin='https://'+host,server_port=443,server_address=('',443),lock=guard,tries=recent,
            access_lock=threading.Lock(),cfg={},pin=None,downloads=ROOT,setup_hash=os.environ.get('PORTAL_SETUP_HASH',''))
        try:
            reading=self.command in ('HEAD','GET')
            if reading and (self.route in static or self.route.startswith(portal.ASSET_PREFIX)):
                return super().do_GET()
            if self.route in portal.reminders.ROUTES:
                return self.scheduled(app,portal.reminders.ROUTES[self.route])
            if self.route not in allowed and not (self.route.startswith('/api/view/') and
                    self.route.removeprefix('/api/view/') in portal.MODULES):
                return self.reply({'error':'Stránka nebyla nalezena.'},404)
            if len(self.headers.get_all('Host',[]))!=1 or not re.fullmatch(r'[a-z0-9.-]{1,253}',host):
                return self.reply({'error':'Použijte adresu portálu.'},403)
            token=self.token()
            if self.command=='POST':
                if not self.same_origin(token):
                    return self.reply({'error':'Znovu otevřete portál v prohlížeči.'},403)
                try:portal.body_length(self.headers,self.route)
                except portal.RequestError as ex:return self.reply({'error':ex.reason},ex.status)
            # Unknown or absent cookies cannot authorize any private data. Keep
            # the login screen available at both signed-out workspace URLs.
            if not re.fullmatch('[a-zA-Z0-9_-]{43}',token):
                if reading and self.route in ('/vedeni','/dochazka.html'):
                    return self.page(portal.homepage(ROOT))
                if (reading and self.route!='/api/state') or (not reading and self.route not in public_posts):
                    return self.reply({'error':'Přihlaste se prosím znovu.'},401)
            if self.route=='/api/bootstrap' and os.environ.get('PORTAL_ALLOW_SETUP')!='1':
                return self.reply({'error':'Založení prvního správce je uzavřené.'},409)
            ip=self.headers.get('X-Real-IP','')
            if ip and len(ip)<=45 and '%' not in ip:
                try:self.client_address=(str(ipaddress.ip_address(ip)),0)
                except ValueError:pass
            partial=self.route in (auth_reads if reading else auth_posts)
            with (State(auth_only=True) if partial else State()) as snapshot:
                if not snapshot.exists and (os.environ.get('PORTAL_ALLOW_SETUP')!='1'
                    or not re.fullmatch('[a-f0-9]{64}',app.setup_hash)):raise Unavailable()
                if self.command=='POST' and self.route=='/api/state':
                    if verify_storage(snapshot,app.setup_hash,self.headers.get('X-Storage-Check','')):
                        return self.reply({'verified':True})
                    return self.reply({'error':'Kontrola není dostupná.'},403)
                key=self.load_private(app,snapshot)
                if self.route=='/api/presence':app.live=portal.presence.Cloud(snapshot)
                if os.environ.get('VERCEL_ENV')=='production':
                    app.cfg=portal.posta.gmail_config(os.environ,login_only=self.route=='/api/login')
                if self.route=='/dochazka.html' and self.command=='POST' and app.cfg.get('smtp_host'):
                    if not app.secret:
                        app.secret=secrets.token_bytes(32)
                        key.write_bytes(app.secret)
                    app.reserve_report=self.reserve_report
                    app.finalize_report=self.finalize_report
                if self.route=='/api/lunch':app.lunch=LunchSettings(app.data)
                if self.route=='/api/users' and self.command=='GET' and re.fullmatch(r'[a-z0-9-]+\.vercel\.app',prod):
                    app.origin='https://'+prod
                return super().do_GET()
        except (BrokenPipeError,ConnectionResetError):
            return
        except Exception as exc:
            print('Portal: request unavailable',type(exc).__name__,flush=True)
            return self.reply({'error':'Soukromé úložiště portálu není dostupné. Zkuste to za chvíli znovu.'},503)
        finally:
            self.server=real
            self.snapshot=None
    do_HEAD=do_POST=do_GET
