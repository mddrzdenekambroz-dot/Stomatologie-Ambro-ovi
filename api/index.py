"""Vercel pilot. No clinic server keys, SMTP, live orders or accounting records."""
from pathlib import Path
import os, re, sys, threading, hmac, time, secrets
from collections import defaultdict,deque
from types import SimpleNamespace
from urllib.parse import urlsplit
ROOT = Path(__file__).resolve().parent / '_clinic'
sys.path.insert(0,str(ROOT))

import portal
from vercel_state import State, Conflict, Unavailable

guard=threading.Lock()
recent=defaultdict(deque)
static=frozenset(('/', '/index.html','/registrace','/logo.png','/app.webmanifest','/pwa.js','/znak-192.png','/znak-512.png'))
allowed=frozenset(('/api/state','/api/bootstrap','/api/login','/api/logout','/api/register','/api/password',
    '/api/users','/api/history','/api/registration','/api/draft','/api/persist','/api/lunch','/vedeni','/dochazka.html'))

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
    def send_header(self,name,value):
        if name.lower()=='referrer-policy':value='no-referrer'
        return super().send_header(name,value)

    def reply(self,obj,status=200,mime='application/json; charset=utf-8',cookie=None,filename=None):
        state=getattr(self,'snapshot',None)
        if state and self.command=='POST' and 200<=status<300 and not self.committed:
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
        return super().reply(obj,status,mime,cookie,filename)

    def do_GET(self):
        real=self.server
        self.committed=False
        self.snapshot=None
        self.route=urlsplit(self.path).path
        host=(self.headers.get('Host') or '').lower()
        prod=os.environ.get('VERCEL_PROJECT_PRODUCTION_URL','')
        self.server=app=SimpleNamespace(online=True,secure=True,preview=False,auth=None,root=ROOT,
            origin='https://'+host,server_port=443,server_address=('',443),lock=guard,tries=recent,
            access_lock=threading.Lock(),cfg={},pin=None,downloads=ROOT,setup_hash=os.environ.get('PORTAL_SETUP_HASH',''))
        try:
            if self.route in static and self.command in ('HEAD','GET'):
                return super().do_GET()
            if self.route not in allowed and not self.route.startswith('/api/view/'):
                return self.reply({'error':'Stránka nebyla nalezena.'},404)
            if not re.fullmatch(r'[a-z0-9.-]{1,253}',host):
                return self.reply({'error':'Použijte adresu portálu.'},403)
            if self.command=='POST' and not self.same_origin(self.token()):
                return self.reply({'error':'Znovu otevřete portál v prohlížeči.'},403)
            if not re.fullmatch('[a-f0-9]{64}',app.setup_hash):raise Unavailable()
            ip=self.headers.get('X-Real-IP','')
            if ip and re.fullmatch(r'[a-fA-F0-9.:]{1,45}',ip):
                self.client_address=(ip,0)
            with State() as snapshot:
                if self.command=='POST' and self.route=='/api/state':
                    if verify_storage(snapshot,app.setup_hash,self.headers.get('X-Storage-Check','')):
                        return self.reply({'verified':True})
                    return self.reply({'error':'Kontrola není dostupná.'},403)
                self.snapshot=snapshot
                app.auth=portal.Auth(snapshot.folder/'ucty.db')
                app.data=portal.Stored(snapshot.folder/'klinika.db')
                app.lunch=LunchSettings(app.data)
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
