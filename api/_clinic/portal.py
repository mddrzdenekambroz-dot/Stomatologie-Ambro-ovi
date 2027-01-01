"""Stomatologie Ambrožovi • Privátní portál kliniky, Python 3.11+."""
from __future__ import annotations
import sqlite3, ssl, threading, secrets, time, os, re, json, getpass, hmac, csv, hashlib
import base64
import math
from contextlib import closing
from collections import defaultdict,deque
from functools import lru_cache
from html.parser import HTMLParser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from auth import Auth,FieldError,RateLimited,FactorRequested,ProfileConflict,MODULES as SECTIONS
from auth import LoginMail, LOGIN_MAIL_TTL, LOGIN_MAIL_COOLDOWN
import login_mail
import access
import economic_access
import posta
import prices
import purchase
import supplier_orders
import catalog
import staff
import collaboration
import presence
import notices
import reminders
import diary
import operating_changes
import workday
from lunch import Lunch
from lunch_provider import ProviderError
from urllib.parse import parse_qs, urlencode

# Public distribution files are kept outside the operational data snapshot.
DISTRIBUTION_FILES={
    '/mobil/Ambroz-portal.apk': ('mobile/Ambroz-portal.apk','application/vnd.android.package-archive'),
    '/mobil/Ambroz-portal.apk.sha256': ('mobile/Ambroz-portal.apk.sha256','text/plain; charset=utf-8'),
    '/mobil/qr.png': ('mobile/qr.png','image/png'),
    '/.well-known/assetlinks.json': ('mobile/assetlinks.json','application/json'),
    '/pc/Ambroz360-Instalace.exe': ('pc/Ambroz360-Instalace.exe','application/octet-stream'),
    '/pc/Ambroz360-Instalace.sha256': ('pc/Ambroz360-Instalace.sha256','text/plain; charset=utf-8'),
    '/pc/Ambroz360-Windows.zip': ('pc/Ambroz360-Windows.zip','application/zip'),
}

# Unlike DISTRIBUTION_FILES these documents require a session and a separate read permission.
PRICE_LISTS={f'/ceniky/{key}.pdf':key+'.pdf' for key in ('stomatologie','ortodoncie','hygiena','vse')}

# Unfilled personnel templates are served only to a signed-in administrator.
HR_TEMPLATES={f'/vzory/{name}':name for name in (
    'Vzor_Mlcenlivost.docx','Vzor_Pracovni_napln_zubni_instrumentarky.docx')}
HR_TEMPLATE_MIME='application/vnd.openxmlformats-officedocument.wordprocessingml.document'

# Only fixed, public UI resources enter this cache. User data is added later,
# exclusively to no-store responses. Never cache a rendered workspace here.
ASSET_PREFIX='/assets/portal-'
_FONT=re.compile(rb'url\(data:font/woff2;base64,([A-Za-z0-9+/=]+)\)')

def _asset_url(payload, ext):
    return ASSET_PREFIX+hashlib.sha256(payload).hexdigest()+'.'+ext

def _integrity(payload):
    return b'sha384-'+base64.b64encode(hashlib.sha384(payload).digest())

@lru_cache(maxsize=2)
def _bundle(root):
    assets={}
    def add(payload,ext,mime):
        path=_asset_url(payload,ext)
        assets[path]=(payload,mime)
        return path.encode('ascii')
    def font(match):
        payload=base64.b64decode(match[1],validate=True)
        if not payload.startswith(b'wOF2'):
            raise ValueError('Neplatný soubor písma.')
        return b'url('+add(payload,'woff2','font/woff2')+b')'
    names=('icons','ean-reader','scan','meals','shared_ops','shared_team','shared_shifts','module_view',
           'notices','presence','accounts','assignments','messenger','install','diary','profile','manual','daily','operating_changes',
           'ops_board','ops_checks','ops_leave','ops_photos','ops_incidents','workday','screen')
    scripts=b'\n;\n'.join((root/'ui'/(name+'.js')).read_bytes() for name in names)
    faces=re.findall(rb'@font-face\s*\{[^}]*\}',(root/'vedeni.html').read_bytes())[:4]
    fonts=_FONT.sub(font,b'\n'.join(faces))
    style=fonts+b'\n'+b'\n'.join((root/'ui'/(n+'.css')).read_bytes()
                    for n in ('portal','notices','install','diary','scanner','profile','manual','daily','operating_changes',
                              'workday','ops_board','ops_checks','ops_incidents'))
    css=add(style,'css','text/css; charset=utf-8')
    jsfile=add(scripts,'js','application/javascript; charset=utf-8')
    tags=(b'<link rel="stylesheet" href="'+css+b'" integrity="'+_integrity(style)+b'">'
          b'<script data-bundle defer src="'+jsfile+b'" integrity="'+_integrity(scripts)+b'"></script>')
    return assets,tags

def public_assets(root):
    return _bundle(root)[0]

@lru_cache(maxsize=2)
def homepage(root):
    template=(root/'portal.html').read_bytes()
    if (root/'pc/Ambroz360-Instalace.exe').is_file():
        template=template.replace(b'</head>',b'<meta name="pc-installer" content="exe"></head>',1)
    if b'/*PORTAL_COMPONENTS*/' not in template:
        return template
    return (template.replace(b'<style>/*PORTAL_FONTS*//*PORTAL_CSS*/</style>',_bundle(root)[1],1)
            .replace(b'<script>/*PORTAL_COMPONENTS*/</script>',b'',1))

def _share_fonts(root,src):
    # Leave any embedded, separately downloadable HTML document self-contained.
    head,sep,rest=src.partition('</head>')
    def replace(m):
        path=_asset_url(base64.b64decode(m[1],validate=True),'woff2')
        return b'url('+path.encode()+b')' if path in public_assets(root) else m[0]
    return _FONT.sub(replace,head.encode()).decode()+sep+rest

@lru_cache(maxsize=4)
def workspace_page(root, name):
    """Keep the attendance and management forms intact while sharing the portal's live client."""
    src=(root/name).read_text(encoding='utf-8')
    if (root/'ui'/'screen.js').is_file():src=_share_fonts(root,src)
    start=src.index('const teamPresence=(()=>{')
    end=src.index('\n})();',start)+len('\n})();')
    client='\n;\n'.join((root/'ui'/f).read_text(encoding='utf-8') for f in ('notices.js','presence.js'))
    style=(root/'ui'/'notices.css').read_text(encoding='utf-8')
    src=src[:start]+client+src[end:]
    if name=='vedeni.html':
        def ui(filename):
            return (root/'ui'/filename).read_text(encoding='utf-8')
        scanner=ui('ean-reader.js')+'\n;\n'+ui('scan.js')
        stock=ui('purchase.js').replace('/*SHOP_SEARCHES*/null',js(prices.SEARCH_LINKS),1)
        src=src.replace('/*STOCK_SCANNER*/',scanner,1).replace('/*STOCK_PURCHASE*/',stock,1)
        src=src.replace('/*SUPPLIER_ORDERS*/',ui('supplier_orders.js'),1)
        src=src.replace('/*STOCK_CATALOG*/',ui('catalog.js'),1)
        style+='\n'+ui('scanner.css')+'\n'+ui('purchase.css')+'\n'+ui('catalog.css')
        # Keep the planning simulator and external calendar separate.
        marker="function agenda(p){"
        line='return `<div class="stack">'
        pos=src.index(line,src.index(marker))+len(line)
        src=src[:pos]+"""
        <div class="card between"><div><h2>Diář HoboSoft</h2>
        <p class="muted small">Níže jsou modelové návštěvy. Skutečné objednávky upravujte v HoboSoftu.</p></div>
        <a class="btn" href="/#diar">Přejít do diáře ${ic('arrow-right')}</a></div>"""+src[pos:]
    return src.replace('</head>','<style>'+style+'</style></head>',1)

MODULES = set(SECTIONS) - {'shifts', 'project'}
SEED = 'const profileSeed={"id":"custom","name":"","role":""};'
FLAG = 'const LOCAL_SEND=false;'
def js(obj):
    return json.dumps(obj,ensure_ascii=True,separators=(',',':'),allow_nan=False).replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')

class Safe(HTMLParser):
    def handle_starttag(self,tag,attrs):
        if tag not in {'div','table','thead','tbody','tr','th','td','p','span','b','br','strong','small','ul','li','h3','time'}: raise ValueError('Nepovolená značka v přehledu.')
        if any(k!='class' or not re.fullmatch(r'[ A-Za-z0-9_-]{1,70}', v or '') for k,v in attrs): raise ValueError('Nepovolený atribut.')
    def handle_endtag(self,tag):
        self.handle_starttag(tag,[])
    def handle_comment(self,text):
        raise ValueError('Neplatný obsah.')
    handle_decl=handle_comment
    handle_pi=handle_comment

class Stored:
    def __init__(self,path):
        self.path=path
        with closing(sqlite3.connect(path)) as con, con:
            con.execute('CREATE TABLE IF NOT EXISTS state (owner INTEGER,kind TEXT,value TEXT,PRIMARY KEY(owner,kind))')
    def get(self,uid,kind):
        with closing(sqlite3.connect(self.path)) as con, con:
            row=con.execute('SELECT value FROM state WHERE owner=? AND kind=?',(uid,kind)).fetchone()
            return json.loads(row[0]) if row else None
    def put(self,uid,**data):
        with closing(sqlite3.connect(self.path)) as con, con:
            for k,v in data.items():
                con.execute('''INSERT INTO state VALUES(?,?,?) ON CONFLICT(owner,kind)
                    DO UPDATE SET value=excluded.value WHERE state.value IS NOT excluded.value''',(uid,k,js(v)))

class RequestError(Exception):
    def __init__(self,status,reason): self.status,self.reason=status,reason

def require(test,status=403,text='K této části nemáte přístup.'):
    if not test: raise RequestError(status,text)

def _json_object(pairs):
    fields=dict(pairs)
    if len(fields)!=len(pairs):
        raise ValueError('Opakované pole.')
    return fields

def _finite(value):
    number=float(value)
    if not math.isfinite(number):
        raise ValueError('Neplatné číslo.')
    return number

def body_length(headers,path):
    require(len(headers.get_all('Content-Type',[]))==1 and headers.get_content_type()=='application/json',
            415,'Očekáváme data JSON.')
    lengths=headers.get_all('Content-Length',[])
    require(len(lengths)==1 and re.fullmatch('[0-9]{1,9}',lengths[0]) and
            'Transfer-Encoding' not in headers and 'Content-Encoding' not in headers,
            400,'Neplatný formát dat.')
    length=int(lengths[0])
    maximum=2500000 if path=='/api/persist' else 900000 if path in ('/api/draft','/dochazka.html') else 73728 if path=='/api/workday' else 65536 if path in ('/api/diar','/api/operating-changes') else 16384
    require(1<=length<=maximum,413,'Neplatná velikost dat.')
    return length

class ClinicHandler(BaseHTTPRequestHandler):
    server_version='Klinika'
    sys_version=''
    def log_message(self,*a): pass
    def setup(self):
        super().setup()
        self.connection.settimeout(20)
    def reply(self,obj,status=200,mime='application/json; charset=utf-8',cookie=None,filename=None,*,inline=False):
        # On Vercel the adapter commits the encrypted snapshot before reaching here.
        pending=getattr(self,'team_delivery',None)
        if pending and 200<=status<300:
            self.team_delivery=None
            try:
                gone=notices.deliver(self.server,pending)
                if gone and getattr(self,'snapshot',None):
                    self.snapshot.commit()
            except Exception:
                # Delivery / cleanup errors must never invalidate a durable message or task.
                print('Portal: team notification delivery incomplete',flush=True)
        data=obj if isinstance(obj,bytes) else (obj if isinstance(obj,str) else js(obj)).encode()
        self.send_response(status)
        public=getattr(self,'public_asset',False) and status==200 and cookie is None
        self.send_header('Cache-Control','public, max-age=31536000, immutable' if public else 'private, no-store, max-age=0')
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        if not public:self.send_header('Vary','Cookie')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        if not self.server.preview:
            self.send_header('X-Frame-Options','DENY')
            self.send_header('Cross-Origin-Opener-Policy','same-origin')
        if getattr(self.server,'online',False):
            self.send_header('Strict-Transport-Security','max-age=31536000')
        self.send_header('X-Robots-Tag','noindex, nofollow')
        camera='(self)' if mime.startswith('text/html') and urlsplit(self.path).path in ('/','/index.html','/vedeni') else '()'
        self.send_header('Permissions-Policy',f'camera={camera}, microphone=(), geolocation=(), payment=(), usb=()')
        frame="'self' https://chatgpt.com https://*.chatgpt.com" if self.server.preview else "'none'"
        scripts="'nonce-"+self.page_nonce+"'" if hasattr(self,'page_nonce') else "'none'"
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src "+scripts+"; script-src-attr 'none'; style-src 'self' 'unsafe-inline'; manifest-src 'self'; worker-src 'self'; img-src 'self' data: blob:; connect-src 'self'; font-src 'self' data:; base-uri 'none'; frame-ancestors "+frame+"; object-src 'none'; form-action 'self'")
        if cookie is not None:
            # The private preview may be embedded in the owner's browser.
            policy='SameSite=Lax'+('; Secure' if self.server.secure else '')
            if self.server.preview:policy='SameSite=None; Secure; Partitioned'
            self.send_header('Set-Cookie',f'ambroz_sid={cookie}; Path=/; HttpOnly; {policy}; Max-Age={28800 if cookie else 0}')
        if filename:
            disposition='inline' if inline else 'attachment'
            self.send_header('Content-Disposition',disposition+'; filename="'+filename+'"')
        self.end_headers()
        if self.command!='HEAD':self.wfile.write(data)
    def page(self,source):
        if isinstance(source,str):source=source.encode()
        self.page_nonce=secrets.token_urlsafe(24)
        tag=b'<script data-bundle ' if b'<script data-bundle ' in source else b'<script>'
        if source.count(tag)!=1: raise RequestError(500,'Nepodařilo se ověřit šablonu stránky.')
        source=source.replace(tag,b'<script nonce="'+self.page_nonce.encode()+b'"'+tag[7:],1)
        if self.server.preview:
            if isinstance(source,str):source=source.encode()
            proof=self.page_proof(self.token(),int(time.time()//3600))
            tag=b'<meta name="clinic-proof" content="'+proof.encode()+b'">'
            source=source.replace(b'<head>',b'<head>'+tag,1)
        return self.reply(source,mime='text/html; charset=utf-8')
    def page_proof(self,token,hour):
        data=js(['clinic-preview-v1',self.server.origin,token,hour]).encode()
        return hmac.digest(self.server.proof_key,data,'sha256').hex()
    def same_origin(self,token):
        app=self.server
        if self.headers.get('Sec-Fetch-Site','same-origin')!='same-origin':return False
        if len(self.headers.get_all('Origin',[]))>1:return False
        origin=self.headers.get('Origin')
        if origin==app.origin:return True
        if not app.preview:
            # The Windows server may be opened as localhost instead of 127.0.0.1.
            host='localhost:'+str(app.server_port)
            return (not app.secure and app.server_address[0]=='127.0.0.1' and
                    origin=='http://'+host and self.headers.get('Host')==host)
        # A local preview relay may omit Origin or replace it with its own address.
        # Require a same-page secret tied to the browser session. No CORS, wildcards
        # or trust in forwarded headers. A foreign Origin is always rejected.
        if origin not in (None,f'http://127.0.0.1:{app.server_port}',f'http://localhost:{app.server_port}'):
            return False
        proof=self.headers.get('X-Clinic-Proof','')
        if not re.fullmatch('[a-f0-9]{64}',proof):return False
        hour=int(time.time()//3600)
        return any(hmac.compare_digest(proof,self.page_proof(token,hour-i)) for i in range(9))
    def token(self):
        jar=SimpleCookie()
        try:
            jar.load(self.headers.get('Cookie',''))
            return jar['ambroz_sid'].value
        except Exception:return ''
    def limit(self,key,cap=15):
        app=self.server
        with app.lock:
            if len(app.tries)>=4096 and key not in app.tries:
                for stale in list(app.tries):
                    if not app.tries[stale] or app.tries[stale][-1]<time.monotonic()-300:
                        del app.tries[stale]
                require(len(app.tries)<4096,429,'Počkejte prosím několik minut.')
            events=app.tries[key];now=time.monotonic()
            while events and events[0]<now-300:events.popleft()
            require(len(events)<cap,429,'Příliš mnoho pokusů. Počkejte pět minut a zkuste to znovu.')
            events.append(now)
    def guarded(self, account, operation):
        try:
            return self.server.auth.guarded(self.client_address[0],account,operation)
        except RateLimited as ex:
            raise RequestError(429,str(ex))
        except FactorRequested:
            raise
        except ValueError:
            self.save_auth_limit=True
            raise
    def reserve_login_mail(self):
        """Local SQLite has already committed. Cloud storage must commit before SMTP."""

    def login(self, data, key, token):
        auth=self.server.auth
        if 'challenge' in data:
            require(set(data)<={'challenge','code','otp'} and 'code' in data,400,'Neplatný požadavek na ověření.')
            new,user=self.guarded('mail:'+key,lambda:auth.finish_login(data['challenge'],data['code'],data.get('otp')))
        else:
            result=self.guarded('login:'+key,lambda:auth.begin_login(data))
            if isinstance(result,LoginMail):
                self.reserve_login_mail()
                try:
                    login_mail.send(self.server.cfg,result.email,result.code)
                except login_mail.Unavailable:
                    raise RequestError(503,'Ověřovací kód se nepodařilo odeslat. Zkuste to za minutu znovu. Pokud problém trvá, kontaktujte správce portálu.') from None
                local,domain=result.email.rsplit('@',1)
                masked=local[:1]+'***@'+domain[:1]+'***.'+domain.rsplit('.',1)[-1]
                return self.reply(dict(emailRequired=True,challenge=result.challenge,maskedEmail=masked,
                                       mfa=result.mfa,expiresIn=LOGIN_MAIL_TTL,retryAfter=LOGIN_MAIL_COOLDOWN))
            new,user=result
        if token:auth.logout(token)
        return self.reply({'ok':True,'user':user},cookie=new)

    def dispatch(self,post):
        self.team_delivery=None
        self.public_asset=False
        app=self.server
        root=app.root
        auth=app.auth
        path=urlsplit(self.path).path
        token=self.token()
        if post:
            require(self.same_origin(token),403,'Nepodařilo se ověřit adresu portálu. Otevřete původní odkaz v nové kartě a zkuste to znovu.')
            length=body_length(self.headers,path)
            try:
                body=self.rfile.read(length)
                require(len(body)==length,400,'Neúplná data požadavku.')
                data=json.loads(body.decode('utf-8'),object_pairs_hook=_json_object,
                                parse_float=_finite,parse_constant=_finite)
            except (ValueError,RecursionError):
                raise RequestError(400,'Neplatný obsah požadavku.') from None
            require(type(data) is dict,400,'Neplatný obsah požadavku.')
            if path in ('/api/bootstrap','/api/register'):
                for key in ('name','role'):
                    if type(data.get(key)) is str:data[key]=' '.join(data[key].split())
            if path in ('/api/bootstrap','/api/register','/api/login','/api/password','/api/security'):
                self.limit('ip:'+self.client_address[0],80)
                if path in ('/api/bootstrap','/api/register','/api/login'):
                    key=str(data.get('username','')).strip().lower()[:254] if path=='/api/login' else ''
                    if path=='/api/login' and 'challenge' in data:
                        key='mail-'+hashlib.sha256(str(data['challenge'])[:128].encode('utf-8','replace')).hexdigest()
                    self.limit('user:'+self.client_address[0]+':'+hashlib.sha256(key.encode()).hexdigest()+path,15)
            if path=='/api/bootstrap':
                require(not auth.ready(),409,'První správce už existuje.')
                code=str(data.get('code','')).strip().upper()
                if getattr(app,'online',False):
                    if not app.setup_hash or not secrets.compare_digest(hashlib.sha256(code.encode()).hexdigest(),app.setup_hash):
                        return self.reply({'ok':False,'field':'code','error':'Ověřte kód ze souboru Ambroz-aktivace-spravce.txt.'},403)
                elif not (app.preview or app.pin and secrets.compare_digest(code.encode(),app.pin.encode())):
                    return self.reply({'ok':False,'field':'code','error':'Opište aktuální jednorázový kód z okna serveru kliniky. Po restartu se kód mění.'},403)
                auth.register(data,bootstrap=True,start_session=False)
                app.pin=None
                return self.reply({'ok':True,'loginRequired':True})
            if path=='/api/register':
                auth.register(data)
                return self.reply({'ok':True})
            if path=='/api/login':
                return self.login(data,key,token)
            if path=='/api/logout':
                if token:auth.logout(token)
                return self.reply({'ok':True},cookie='')
        if not post:
            if path.startswith(ASSET_PREFIX):
                asset=public_assets(root).get(path)
                require(asset is not None,404,'Soubor není dostupný.')
                self.public_asset=True
                return self.reply(asset[0],mime=asset[1])
            if path in DISTRIBUTION_FILES:
                filename,mime=DISTRIBUTION_FILES[path]
                item=root/filename
                require(item.is_file(),404,'Instalační soubor není dostupný.')
                download=item.suffix in ('.apk','.exe','.zip','.sha256')
                return self.reply(item.read_bytes(),mime=mime,filename=item.name if download else None)
            static={'/app.webmanifest':'application/manifest+json','/pwa.js':'application/javascript; charset=utf-8','/znak-192.png':'image/png','/znak-512.png':'image/png'}
            if path in static:return self.reply((root/path[1:]).read_bytes(),mime=static[path])
            if path in ('/','/index.html','/registrace'):return self.page(homepage(root))
            if path=='/logo.png':return self.reply((root/'logo.png').read_bytes(),mime='image/png')
            if path=='/navod-gmail.pdf':
                doc=root/'navod-gmail.pdf'
                require(doc.is_file(),404,'Návod není dostupný.')
                return self.reply(doc.read_bytes(),mime='application/pdf')
            if path=='/api/state':
                ready=auth.ready()
                account=auth.user(token) if token else None
                manual=bool(account and (root/'private'/'manual.json').is_file())
                return self.reply({'ready':ready,'manual':manual,'online':getattr(app,'online',False),'registration':auth.registration(),'codeNeeded':not ready and not app.preview,'user':account,'mail':bool(app.cfg.get('smtp_host')),'package':(app.downloads/'Ambroz-portal-Windows.zip').is_file(),'transfer':app.preview})
        user=auth.user(token) if token else None
        if not post and path=='/obedy/oauth':
            result='expired'
            if user and self.command=='GET':
                try:
                    query=parse_qs(urlsplit(self.path).query, max_num_fields=16)
                    if 'error' in query:result='cancel'
                    elif len(query.get('state',[]))==len(query.get('code',[]))==1:
                        app.lunch.finish(user['id'],token,query['state'][0],query['code'][0])
                        result='connected'
                except (ValueError,TypeError):
                    result='failed'
            self.send_response(303)
            self.send_header('Location','/?propojeni='+result+'#obedy')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('Cache-Control','private, no-store')
            self.send_header('Content-Length','0')
            self.end_headers()
            return
        if not user and not post and path in ('/vedeni','/dochazka.html'):
            return self.page(homepage(root))
        require(user,401,'Přihlaste se prosím znovu.')
        uid=user['id']
        admin=user['admin']
        can=lambda x: admin or x in user['permissions']
        if path=='/api/manual':
            require(self.command in ('GET','HEAD'),405)
            require(urlsplit(self.path).query=='user='+str(uid),403,'Přihlášený účet se změnil.')
            document=root/'private'/'manual.json'
            require(document.is_file(),404,'Pracovní manuál zatím není k dispozici.')
            return self.reply(document.read_bytes())
        if path=='/manual.pdf':
            require(self.command in ('GET','HEAD'),405)
            require(self.headers.get('Sec-Fetch-Site') in (None,'none','same-origin'))
            if 'Origin' in self.headers:require(self.same_origin(token))
            require(not urlsplit(self.path).query,400,'Neplatný požadavek.')
            document=root/'private'/'Pracovni_manual_A5.pdf'
            require(document.is_file(),404,'PDF pracovního manuálu zatím není k dispozici.')
            return self.reply(document.read_bytes(),mime='application/pdf',filename=document.name,inline=True)
        if path in HR_TEMPLATES:
            require(admin)
            require(self.command in ('GET','HEAD'),405,'Vzory jsou pouze ke stažení.')
            require(self.headers.get('Sec-Fetch-Site') in (None,'none','same-origin'))
            if 'Origin' in self.headers:require(self.same_origin(token))
            require(not urlsplit(self.path).query,400,'Neplatný požadavek.')
            name=HR_TEMPLATES[path]
            doc=root/'vzory'/name
            require(doc.is_file(),404,'Vzor dokumentu není dostupný.')
            return self.reply(doc.read_bytes(),mime=HR_TEMPLATE_MIME,filename=name)
        if path in PRICE_LISTS:
            require(can('ceniky'))
            require(self.command in ('GET','HEAD'),405,'Ceníky jsou pouze ke čtení.')
            require(self.headers.get('Sec-Fetch-Site') in (None,'none','same-origin'))
            if 'Origin' in self.headers:require(self.same_origin(token))
            query=urlsplit(self.path).query
            require(query in ('','download=1'),400,'Neplatný požadavek.')
            name=PRICE_LISTS[path]
            doc=root/'ceniky'/name
            require(doc.is_file(),404,'Ceník není dostupný.')
            return self.reply(doc.read_bytes(),mime='application/pdf',filename='Ambroz-cenik-'+name,inline=not query)
        if path in ('/api/diar','/diar/prenos.zip'):
            require(can('diar'))
            require(not urlsplit(self.path).query,400,'Neplatný požadavek.')
            if path=='/diar/prenos.zip':
                require(not post and can('edit_diar'))
                return self.reply((root/'diar.zip').read_bytes(),mime='application/zip',filename='Ambroz-prenos-terminu.zip')
            if not post:
                return self.reply({**diary.read(app.data),'edit':can('edit_diar'),'uid':uid})
            require(can('edit_diar'))
            self.limit('diary:'+str(uid),35)
            require(type(data.get('uid')) is int and data['uid']==uid,403,'Přihlášený účet se změnil.')
            require(set(data)=={'uid','grid','revision'},400,'Neplatné údaje pro přenos.')
            require(type(data['revision']) is int and data['revision']>=0,400,'Ověřte verzi přehledu.')
            require(data['grid'] is not None or admin)
            with app.access_lock:
                require(auth.user(token)==user,403,'Přístup se změnil. Obnovte stránku.')
                try:
                    result=diary.change(app.data,data['revision'],data['grid'])
                except diary.Conflict:
                    raise RequestError(409,'Přehled se mezitím změnil. Zkontrolujte ho a spusťte nový náhled.')
            return self.reply({**result,'uid':uid,'edit':True})
        if path=='/api/mobile':
            if post:
                self.limit('mobile:'+str(uid),30)
                require(type(data.get('user')) is int and data['user']==uid,403,'Přihlášený účet se změnil.')
                require(set(data)=={'user','action'} and data['action']=='seen',400,'Neplatná volba.')
                if app.data.get(uid,'mobileOffer') is not True:
                    app.data.put(uid,mobileOffer=True)
            else:
                require(urlsplit(self.path).query=='user='+str(uid),403,'Neplatný účet.')
            return self.reply({'offered':app.data.get(uid,'mobileOffer') is True})
        if path=='/api/profile':
            query=urlsplit(self.path).query
            if post:
                require(not query and type(data.get('uid')) is int and data['uid']==uid,
                        403,'Přihlášený účet se změnil. Obnovte stránku.')
                self.limit('profile:'+str(uid),60)
            else:
                require(query=='uid='+str(uid),403,'Neplatný účet.')
            with app.access_lock:
                require(auth.user(token)==user,401,'Přihlaste se prosím znovu.')
                fields=data if post else None
                if post and data.get('action')=='contacts':
                    self.limit('reauth:'+str(uid),12)
                    changes={k:v for k,v in data.items() if k!='action'}
                    contact=self.guarded('account:'+str(uid),lambda:auth.update_profile(uid,token,changes))
                    user={**user,'email':contact['email']}
                    fields=None
                else:
                    contact=auth.profile(uid)
                settings=reminders.profile(app,user,fields)
                require(auth.user(token)==user,401,'Přihlaste se prosím znovu.')
            if post and data.get('action')=='dismiss':
                return self.reply({'due':settings['due']})
            return self.reply({**contact,**settings})
        if path=='/api/notices':
            if post:
                self.limit('notices:'+str(uid),50)
                if data.get('action') in ('test',*notices.TRIALS):self.limit('notice-trial:'+str(uid),5)
                fields=data
            else:
                require(urlsplit(self.path).query=='user='+str(uid),403,'Neplatný účet.')
                fields={'user':uid}
            try:
                result=notices.handle(app,user,fields,post)
            except collaboration.Rejected as exc:
                raise RequestError(exc.status,str(exc)) from None
            require(auth.user(token)==user,401,'Přihlaste se prosím znovu.')
            return self.reply(result)
        if path=='/api/presence':
            require(post,405)
            self.limit('presence:'+str(uid),600)
            try:
                status=presence.handle(app,token,user,data)
                if data['visible']:
                    status['notices']=notices.feed(app,user)
            except collaboration.Rejected as exc:
                raise RequestError(exc.status,str(exc)) from None
            require(auth.user(token)==user,401,'Přihlaste se prosím znovu.')
            return self.reply(status)
        if path in ('/api/workday','/api/work-photo','/api/room-qr'):
            query=urlsplit(self.path).query
            require(path=='/api/workday' or not post,405)
            require(not post or not query,400,'Neplatný požadavek.')
            pending=[]
            def notify(db, recipients, kind, target):
                notices.queue(db,recipients,kind,target,pending)
            try:
                if path=='/api/room-qr':
                    require(collaboration.visible(user,'checks'))
                    match=re.fullmatch(r'room=([1-6])',query)
                    require(match,400,'Neplatná ordinace.')
                    origin='https://ambroz-portal.vercel.app' if getattr(app,'online',False) else app.origin
                    return self.reply(workday.room_qr(origin,int(match[1])),mime='image/png')
                if path=='/api/work-photo':
                    require(self.headers.get('Sec-Fetch-Site') in (None,'none','same-origin'))
                    match=re.fullmatch(r'id=([1-9][0-9]{0,14})',query)
                    require(match,400,'Neplatný výběr fotografie.')
                    photo=workday.handle(app.data,auth,user,'predavky',photo=int(match[1]))
                    require(auth.user(token)==user,401,'Přihlaste se prosím znovu.')
                    return self.reply(photo,mime='image/jpeg')
                if post:
                    self.limit('workday:'+str(uid),160)
                    require(type(data.get('user')) is int and data.pop('user')==uid,403,'Přihlášený účet se změnil.')
                    screen=data.pop('screen',None)
                    with app.access_lock:
                        require(auth.user(token)==user,401,'Přihlaste se prosím znovu.')
                        result=workday.handle(app.data,auth,user,screen,data,emit=notify)
                else:
                    q=parse_qs(query,keep_blank_values=True,max_num_fields=2)
                    require(set(q)=={'screen','user'} and len(q['screen'])==1,400,'Neplatný výběr.')
                    require(q['user']==[str(uid)],403,'Přihlášený účet se změnil.')
                    result=workday.handle(app.data,auth,user,q['screen'][0])
            except collaboration.Rejected as exc:
                raise RequestError(exc.status,str(exc)) from None
            require(auth.user(token)==user,401,'Přihlaste se prosím znovu.')
            self.team_delivery=pending
            return self.reply(result)
        if path in ('/api/chat','/api/assignments','/api/inbox'):
            feature=path[5:]
            if post:
                require(feature!='inbox',405)
                self.limit('team:'+str(uid),240)
                fields=data
            else:
                parts=parse_qs(urlsplit(self.path).query,keep_blank_values=True,max_num_fields=4)
                require(all(len(values)==1 and re.fullmatch('[1-9][0-9]{0,15}',values[0])
                            for values in parts.values()),400,'Neplatný výběr.')
                fields={key:int(value[0]) for key,value in parts.items()}
            try:
                pending=[]
                def emit(db, recipients, kind, target):
                    notices.queue(db,recipients,kind,target,pending)
                result=collaboration.handle(app.data,auth,uid,feature,fields,post,emit)
                if feature=='inbox':
                    result['workday']=workday.handle(app.data,auth,user,'summary')
            except collaboration.Rejected as exc:
                raise RequestError(exc.status,str(exc)) from None
            require(auth.user(token)==user,401,'Přihlaste se prosím znovu.')
            self.team_delivery=pending
            return self.reply(result)
        if path in ('/api/operating-changes','/zastupy/tisk'):
            require(can('agenda') and can('edit_agenda'))
            owner=auth.owner_id()
            params=parse_qs(urlsplit(self.path).query,keep_blank_values=True,max_num_fields=2)
            if path=='/zastupy/tisk':
                require(not post,405)
                require(set(params)=={'draft','revision'} and all(len(v)==1 for v in params.values()),
                        400,'Neplatný výběr rozpisu.')
                obj=operating_changes.read(app.data,owner)
                draft=next((d for d in obj['drafts'] if d['id']==params['draft'][0]),None)
                require(draft is not None,404,'Rozpis není k dispozici.')
                require(str(obj['revision'])==params['revision'][0],409,'Rozpis se změnil. Otevřete poslední verzi v portálu.')
                require(auth.user(token)==user)
                return self.page(operating_changes.print_page(draft))
            if post:
                require(not params and set(data)=={'uid','revision','action'},400,'Neplatný požadavek.')
                require(type(data['uid']) is int and data['uid']==uid,403,'Přihlášený účet se změnil. Obnovte stránku.')
                with app.access_lock:
                    require(auth.user(token)==user)
                    obj=operating_changes.change(app.data,owner,data['revision'],data['action'])
            else:
                require(not params or set(params)=={'draft'} and len(params['draft'])==1,
                        400,'Neplatný výběr rozpisu.')
                obj=operating_changes.read(app.data,owner)
                obj['selected']=params['draft'][0] if params else (obj['drafts'][0]['id'] if obj['drafts'] else '')
            require(auth.user(token)==user)
            draft=next((d for d in obj['drafts'] if d['id']==obj['selected']),None)
            return self.reply(dict(**obj,preview=operating_changes.exports(draft) if draft is not None else None))
        if path=='/api/supplier-orders':
            require(admin)
            require(post,405)
            require(type(data.get('uid')) is int and data['uid']==uid,403,
                    'Přihlášený účet se změnil. Obnovte stránku.')
            require(set(data)=={'uid','revision','change'},400,'Neplatný požadavek.')
            change=supplier_orders.normalize(data['change'], prices.SEARCH_LINKS)
            self.limit('supplier-order:'+str(uid),80)
            with app.access_lock:
                require(auth.user(token)==user,401,'Přihlaste se prosím znovu.')
                result=access.change_supplier_order(app.data,auth.owner_id(),uid,data['revision'],change)
            return self.reply(result)
        if path=='/api/catalog':
            require(admin)
            require(post,405,'Použijte hledání v katalogu.')
            require(set(data)<={'q','shop','labels','page'} and
                    all(isinstance(v,str) for v in data.values()),400,'Neplatný filtr.')
            self.limit('catalog:'+str(uid),180)
            result=catalog.search(urlencode(data))
            require(auth.user(token)==user,401,'Přihlaste se prosím znovu.')
            return self.reply(result)
        if post and path=='/api/price':
            require(admin)
            if set(data)=={'ean'}:
                self.limit('ean:'+str(uid),40)
                reply=prices.lookup(data['ean'])
            else:
                require(set(data)=={'shop','url','ean'} and all(isinstance(v,str) for v in data.values()),400,'Zkontrolujte adresu a kód výrobku.')
                self.limit('price:'+str(uid),60)
                reply=prices.quote(data['shop'],data['url'],data['ean'])
            require(auth.user(token)==user,401,'Přihlaste se prosím znovu.')
            return self.reply(reply)
        if post and path=='/api/security':
            self.limit('reauth:'+str(uid),12)
            result=self.guarded('account:'+str(uid),lambda:auth.security(uid,token,data))
            return self.reply({'ok':True,**result})
        if path=='/api/reports' and not post:
            require(admin)
            params=parse_qs(urlsplit(self.path).query,max_num_fields=4)
            return self.reply(posta.summary(app,params.get('month',[''])[0]))
        if path=='/api/mailcheck' and post:
            require(admin)
            require(not data,400,'Kontrola nepřijímá žádné údaje.')
            self.limit('mailcheck:'+str(uid),4)
            posta.verify(app.cfg)
            return self.reply({'ok':True})
        if path=='/api/today':
            require(can('agenda'))
            options=dict(leave=can('leave'),team=can('team'),tasks=can('tasks'),edit=can('edit_agenda'))
            owner=auth.owner_id()
            with app.access_lock:
                require(auth.user(token)==user,403,'Přístup se změnil. Obnovte stránku.')
                if post:
                    require(options['edit'])
                    require(type(data.get('uid')) is int and data['uid']==uid,403,
                            'Přihlášený účet se změnil. Obnovte stránku.')
                    require(set(data)=={'revision','action','uid','date'} and type(data['action']) is dict,
                            400,'Neplatná změna.')
                result=access.daily_view(app.data,owner,options,
                                         action=data['action'] if post else None,
                                         expected=data['revision'] if post else None,
                                         day_hint=data['date'] if post else None)
                if result.get('configured'):
                    result['changes']=operating_changes.for_day(app.data,owner,result['date'])
            return self.reply(result)
        if path.startswith('/api/view/'):
            mod=path.removeprefix('/api/view/')
            require(mod in MODULES and can(mod))
            edit=can('edit_'+mod)
            owner=auth.owner_id()
            if post:
                require(edit)
                require(type(data.get('uid')) is int and data['uid']==uid,403,'Přihlášený účet se změnil. Obnovte stránku.')
                require(set(data)=={'revision','action','uid'},400,'Neplatná změna.')
                with app.access_lock:
                    require(auth.user(token)==user,403,'Přístup se změnil. Obnovte stránku.')
                    ver=access.edit_module(app.data,owner,uid,mod,data['revision'],data['action'])
                return self.reply({'ok':True,'revision':ver})
            result=access.read(app.data,owner,mod,edit)
            require(auth.user(token)==user)
            return self.reply(result)
        if post and path=='/api/economy':
            require(admin)
            action=data.get('action')
            require(action=='unlock' or (action=='transfer' and app.preview))
            bucket='economy:'+str(uid)
            with app.economic_lock:
                self.limit(bucket,5)
                result=economic_access.verified(root,app.economic_key,data.get('pin'),action=='transfer')
                require(result is not None,403,'Kód majitele není správný. Zadejte samostatný třímístný kód pro ekonomiku.')
                require(auth.user(token)==user,401,'Přihlaste se prosím znovu.')
                with app.lock:app.tries[bucket].clear()
            if action=='transfer':
                return self.reply(result,mime='application/octet-stream',filename='ekonomika.key')
            return self.reply(result)
        if path=='/api/lunch':
            if post:
                require(type(data.get('action')) is str and data.get('uid')==uid,403,'Přihlášený účet se změnil. Obnovte stránku.')
                self.limit('lunch-'+str(uid),80)
                if data.get('action')=='connect':self.limit('start-'+str(uid),6)
                if data.get('action')=='testNotice':self.limit('trial-'+str(uid),4)
            return self.reply(app.lunch.handle(user,token,data if post else None))
        if not post:
            if path=='/api/users':
                require(admin)
                return self.reply({'users':auth.users(contacts=True),'registration':auth.registration(),
                                   'initialized':access.initialized(app.data,auth.owner_id()),
                                   'link':app.origin+'/registrace' if app.secure and not app.preview else None})
            if path=='/api/history':
                require(admin)
                return self.reply({'changes':auth.history()})
            if path=='/vedeni':
                require(admin)
                db,revision=access.manager(app.data,auth.owner_id())
                payload={'id':uid,'name':user['name'],'db':db,'revision':revision}
                if db is None:payload['team']=staff.initial()
                src=workspace_page(root,'vedeni.html')
                return self.page(src.replace('/*CLINIC_STATE*/null',js(payload),1))
            if path=='/dochazka.html':
                require(can('attendance'))
                can_send=can('submit') and (not getattr(app,'online',False) or bool(app.cfg.get('smtp_host')))
                person={'id':'ucet-'+str(uid),'name':user['name'],'role':user['role'],'portal':True,
                        'canSend':can_send,'store':app.data.get(uid,'draft')}
                src=workspace_page(root,'formular.html')
                if not can_send:
                    src=src.replace(posta.TO,'').replace(posta.COPY,'')
                elif app.cfg.get('smtp_host'):
                    person['employeeEmail']=user['email']
                    to,cc=posta.recipients(app.cfg)
                    src=src.replace(posta.TO,to).replace(posta.COPY,cc)
                src=src.replace(FLAG,'const LOCAL_SEND=true;' if app.cfg.get('smtp_host') and can_send else FLAG,1)
                return self.page(src.replace(SEED,'const profileSeed='+js(person)+';',1))
            if path in ('/Ambroz-dochazka-formulare.zip','/Ambroz-dochazka-server.zip','/Ambroz-portal-Windows.zip'):
                require(admin)
                f=app.downloads/(path[1:] if path.endswith('formulare.zip') else 'Ambroz-portal-Windows.zip')
                if app.downloads==root and not f.is_file():raise RequestError(404,'Použijte původní instalační balíček pro Windows.')
                require(f.is_file(),404,'Tento balíček není součástí instalace.')
                return self.reply(f.read_bytes(),mime='application/zip',filename=f.name)
        else:
            if path=='/api/password':
                self.limit('reauth:'+str(uid),12)
                self.guarded('account:'+str(uid),lambda:auth.password(uid,data.get('old'),data.get('password'),data.get('otp'),token=token))
                return self.reply({'ok':True},cookie='')
            if path in ('/api/users','/api/registration'):
                require(admin)
                with app.access_lock:
                    require(auth.user(token)==user)
                    if path=='/api/registration':auth.set_registration(uid,data.get('open'))
                    elif data.get('action')=='coadmin':
                        require(user['owner'])
                        self.limit('reauth:'+str(uid),12)
                        self.guarded('account:'+str(uid),lambda:auth.coadmin(uid,token,data))
                    else:auth.update(uid,data)
                return self.reply({'ok':True})
            if path=='/api/draft':
                require(can('attendance'))
                require(data.get('account')=='ucet-'+str(uid),403,'Přihlášený účet se změnil. Znovu otevřete svůj výkaz.')
                doc=data.get('store')
                require(type(doc) is dict and type(doc.get('months')) is dict and len(doc['months'])<=240,400,'Nesprávný formát výkazů nebo příliš mnoho měsíců.')
                doc['name'],doc['role']=user['name'],user['role']
                for m,book in doc['months'].items():
                    require(re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])',m) and type(book) is dict and type(book.get('rows')) is dict and len(book['rows'])<=31,400,'Neplatný výkaz.')
                app.data.put(uid,draft=doc)
                return self.reply({'ok':True})
            if path=='/api/persist':
                require(admin)
                require('uid' in data,409,'Obnovte stránku po aktualizaci portálu.')
                require(type(data.get('uid')) is int and data['uid']==uid,403,'Přihlášený účet se změnil. Obnovte stránku.')
                snapshots,db=data.get('views'),data.get('db')
                require(type(db) is dict and type(snapshots) is dict and set(snapshots)<=MODULES,400,'Neplatné přehledy.')
                for text in snapshots.values():
                    require(isinstance(text,str),400,'Neplatná data oddílu.')
                    safe=Safe();safe.feed(text);safe.close()
                if db.get('mode')==6:db['mode']=2
                if 'purchaseCart' in db:
                    purchase.validate_cart(db['purchaseCart'])
                with app.access_lock:
                    require(auth.user(token)==user,401,'Přihlaste se prosím znovu.')
                    version=access.persist(app.data,auth.owner_id(),data.get('revision'),db,snapshots,actor=uid)
                changes=[]
                ops=db.get('ops')
                if type(ops) is dict and type(ops.get('stock')) is list:
                    changes=[(r['id'],r['movements'][0]) for r in ops['stock'] if type(r) is dict and type(r.get('id')) is str and type(r.get('movements')) is list and r['movements']]
                return self.reply({'ok':True,'revision':version,'lastMovements':changes})
            if path=='/dochazka.html':
                require(can('attendance') and can('submit'))
                require(bool(app.cfg.get('smtp_host')),503,'Přímé odesílání není nastaveno.')
                posta.validate(data,user)
                self.limit('report:'+str(uid),15)
                require(auth.user(token)==user)
                posta.prepare(app)
                posta.deliver(app,'ucet-'+str(uid),data,employee_email=user['email'])
                return self.reply({'ok':True,'reportId':data['reportId']})
        raise RequestError(404,'Stránka nebyla nalezena.')
    def do_GET(self):
        try:self.dispatch(self.command=='POST')
        except (access.Conflict,ProfileConflict) as ex:
            self.reply({'ok':False,'error':str(ex)},409)
        except (RequestError,posta.Problem) as ex:
            code=ex.status
            self.reply({'ok':False,'error':str(ex) if isinstance(ex,posta.Problem) else ex.reason},code)
        except (BrokenPipeError,ConnectionResetError):pass
        except FieldError as ex:
            self.reply({'ok':False,'field':ex.field,'error':str(ex)},400)
        except ProviderError as ex:
            self.reply({'ok':False,'error':str(ex)},400)
        except (ValueError,TypeError,KeyError,AttributeError,RecursionError,csv.Error) as ex:
            error=str(ex) if type(ex) is ValueError and not str(ex).startswith(('invalid','could not')) else 'Zkontrolujte zadané údaje.'
            self.reply({'ok':False,'error':error},400)
        except Exception as ex:
            print('Chyba',type(ex).__name__,flush=True)
            self.reply({'ok':False,'error':'Požadavek se nezdařil. Zkuste to znovu nebo kontaktujte správce.'},500)
    do_POST=do_HEAD=do_GET

class ClinicServer(ThreadingHTTPServer):
    def serve_forever(self,poll_interval=0.5):
        threading.Thread(target=self.lunch.run,daemon=True,name='obedy').start()
        stopped=threading.Event()
        threading.Thread(target=reminders.run_local,args=(self,stopped),daemon=True,name='pripominky').start()
        try:super().serve_forever(poll_interval)
        finally:
            stopped.set()
            self.lunch.stop()
    def server_close(self):
        if hasattr(self,'lunch'):self.lunch.stop()
        super().server_close()

def serve(root,cfg,preview='',folder=None,downloads=None):
    private=folder or root/'soukrome'
    private.mkdir(mode=0o700,parents=True,exist_ok=True)
    master=private/'odeslani.key'
    if not master.exists():
        with master.open('xb') as f:f.write(secrets.token_bytes(32))
    bind=cfg['bind'];host=cfg.get('hostname') or bind
    tls=bool(cfg.get('certificate'))
    if preview:
        if not re.fullmatch(r'https://[a-z0-9-]+\.chatgpt\.site',preview):raise ValueError('Neplatná adresa.')
    elif not tls and not bind==host=='127.0.0.1':
        raise ValueError('Pro přístup ze sítě nastavte HTTPS certifikát a klíč.')
    if cfg.get('smtp_host'):
        if not (cfg['security'] in ('ssl','starttls') and 0<int(cfg['smtp_port'])<65536 and cfg.get('login') and cfg.get('password') and re.fullmatch(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+',cfg['sender'])):
            raise ValueError('Zkontrolujte konfiguraci SMTP.')
    if tls:
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version=ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(root/cfg['certificate'],root/cfg['key'])
    app=ClinicServer((bind,int(cfg.get('port',8765))),ClinicHandler)
    if tls:app.socket=ctx.wrap_socket(app.socket,server_side=True)
    app.cfg=cfg
    app.root=root
    app.downloads=downloads or root
    app.database=private/'odeslani.db'
    app.secret=master.read_bytes()
    app.proof_key=secrets.token_bytes(32)
    posta.prepare(app)
    app.data=Stored(private/'klinika.db')
    app.auth=Auth(private/'ucty.db')
    app.live=presence.Memory()
    app.secure=bool(tls or preview)
    app.lock=threading.Lock()
    app.access_lock=threading.Lock()
    app.economic_key=private/'ekonomika.key'
    app.economic_lock=threading.Lock()
    app.tries=defaultdict(deque)
    app.preview=bool(preview)
    port='' if app.server_port==(443 if tls else 80) else f':{app.server_port}'
    app.origin=preview or ('https://' if tls else 'http://')+host+port
    app.pin=None if app.auth.ready() or preview else secrets.token_hex(6).upper()
    app.lunch=Lunch(private,app)
    app.notice_push=app.lunch.push
    app.notice_box=app.lunch.box
    return app

def main():
    root=Path(__file__).resolve().parent
    cfg=json.loads((root/'nastaveni.json').read_text(encoding='utf-8-sig'))
    if cfg.get('smtp_host'):
        cfg['password']=os.environ.get('AMBROZ_SMTP_PASSWORD') or getpass.getpass('Heslo SMTP: ')
    elif os.environ.get('GMAIL_APP_PASSWORD'):
        cfg.update(posta.gmail_config({'ATTENDANCE_FROM':posta.COPY,'ATTENDANCE_CC':posta.COPY,
            'ATTENDANCE_TO':posta.TO,'GMAIL_APP_PASSWORD':os.environ['GMAIL_APP_PASSWORD']}))
    with serve(root,cfg) as app:
        print('Portál kliniky běží na',app.origin)
        if app.pin:print('Jednorázový kód pro založení správce:',app.pin)
        if not cfg.get('smtp_host'):print('SMTP není aktivní. K dispozici je odesílání v e-mailové aplikaci.')
        print('Nezavírejte toto okno. Pro ukončení stiskněte Ctrl+C.')
        app.serve_forever()

if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:pass
    except (OSError,ValueError,KeyError,sqlite3.Error) as ex:raise SystemExit(f'Spuštění se nezdařilo. {ex}') from None
