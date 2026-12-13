"""Private OAuth 2.1 / MCP client for Objednávka obědů. No network activity at startup."""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.parse import urlencode, urlsplit

try:
    from cryptography.fernet import Fernet, InvalidToken
except (ImportError, OSError):
    Fernet = None

_HOST = 'www.objednavkaobedu.cz'
_URL = 'https://' + _HOST
_RESOURCE = _URL + '/mcp'
_SCOPES = 'mcp:ordering:read mcp:ordering:write'
_VERSION = '2025-06-18'
_REGISTER, _TOKEN, _REVOKE = ('/mcp-oauth/' + p for p in ('register', 'token', 'revoke'))
_TOOLS = frozenset(('list_accessible_canteens', 'list_canteens', 'list_menu',
                    'order_history', 'place_order', 'get_terms_acceptance_link'))
_MESSAGES = {
    'unavailable': 'Propojení obědů není na tomto serveru dostupné. Kontaktujte správce.',
    'storage': 'Nepodařilo se bezpečně uložit nebo načíst propojení obědů. Kontaktujte správce.',
    'registration': 'Jídelna nepřijala registraci portálu. Požádejte správce o kontrolu adresy portálu.',
    'state': 'Platnost odkazu vypršela nebo se změnilo přihlášení. Spusťte propojení znovu.',
    'auth': 'Propojte prosím svůj účet Objednávky obědů znovu.',
    'scope': 'Při propojení účtu povolte prohlížení a objednávky.',
    'network': 'Od jídelny nepřišlo potvrzení. Před dalším pokusem zkontrolujte své objednávky.',
    'protocol': 'Jídelna vrátila neplatnou odpověď. Zkontrolujte své objednávky přímo v jídelně.',
    'terms_not_accepted': 'Nejdříve se seznamte s podmínkami jídelny a potvrďte je přímo u ní.',
    'access': 'Nemáte přístup k této jídelně nebo účtu.',
    'deadline': 'Čas na objednání nebo změnu jídla už uplynul.',
    'credit': 'Zkontrolujte si kredit a případné neuhrazené platby přímo v jídelně.',
    'soup_limit': 'Počet polévek nesmí překročit počet hlavních jídel.',
    'permanent_offer_date_required': 'U stálé nabídky zvolte den objednávky.',
    'invalid_date': 'Zkontrolujte zvolené datum.',
    'range_too_large': 'Vyberte období nejvýše 31 dnů.',
    'invalid_arguments': 'Zkontrolujte údaje a zkuste znovu načíst nabídku.',
    'not_found': 'Požadovaná položka už není dostupná.',
    'idempotency_conflict': 'Toto potvrzení patří k jiné objednávce. Zkontrolujte objednávky.',
    'idempotency_busy': 'Objednávka se ještě zpracovává. Za chvíli zkontrolujte stav.',
    'rate_limited': 'Jídelna dočasně omezila počet požadavků. Zkuste to později.',
    'rejected': 'Jídelna požadavek odmítla. Zkontrolujte pravidla objednávání přímo v jídelně.',
    'error': 'Požadavek se nepodařilo ověřit. Zkontrolujte stav přímo v jídelně.',
}
_BUSINESS = frozenset(('terms_not_accepted', 'access', 'deadline', 'credit', 'soup_limit',
                       'permanent_offer_date_required', 'invalid_date', 'range_too_large',
                       'invalid_arguments', 'not_found', 'idempotency_conflict',
                       'idempotency_busy', 'rate_limited', 'rejected', 'error'))
_REGISTER_LOCK = threading.Lock()
_USER_LOCKS = [threading.Lock() for _ in range(64)]


class ProviderError(ValueError):
    """Only local, fixed messages and codes reach the portal."""
    def __init__(self, code: str):
        self.code = code if isinstance(code, str) and code in _MESSAGES else 'error'
        super().__init__(_MESSAGES[self.code])


def _require(ok, code='protocol'):
    if not ok:
        raise ProviderError(code)


def _post(path: str, data: dict, bearer: str = '') -> dict:
    # HTTPSConnection verifies TLS and never follows a redirect or retries a POST.
    _require(path in (_REGISTER, _TOKEN, _REVOKE, '/mcp') and bool(bearer) == (path == '/mcp'))
    headers = {'Accept': 'application/json', 'User-Agent': 'Ambroz-Portal/1.0'}
    if bearer:
        headers.update({'Authorization': 'Bearer ' + bearer, 'MCP-Protocol-Version': _VERSION,
                        'Accept': 'application/json, text/event-stream'})
    if path in (_TOKEN, _REVOKE):
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
        body = urlencode(data).encode('ascii')
    else:
        headers['Content-Type'] = 'application/json'
        try:
            body = json.dumps(data, allow_nan=False).encode()
        except (ValueError, TypeError, RecursionError):
            raise ProviderError('invalid_arguments') from None
    limit = 4_000_000 if bearer else 64_000
    try:
        with closing(http.client.HTTPSConnection(_HOST, timeout=12)) as conn:
            conn.request('POST', path, body=body, headers=headers)
            with conn.getresponse() as res:
                if res.status == 429:
                    raise ProviderError('rate_limited')
                if 400 <= res.status < 500:
                    if path == _REGISTER:
                        raise ProviderError('registration')
                    if path == _TOKEN or res.status == 401:
                        raise ProviderError('auth')
                    if res.status == 403:
                        raise ProviderError('scope')
                    raise ProviderError('invalid_arguments')
                _require(200 <= res.status < 300, 'network')
                if path == _REVOKE:
                    return {}
                raw = res.read(limit + 1)
    except (OSError, http.client.HTTPException):
        raise ProviderError('network') from None
    _require(len(raw) <= limit)
    try:
        result = json.loads(raw.decode('utf-8'))
    except (ValueError, RecursionError):
        raise ProviderError('protocol') from None
    _require(isinstance(result, dict))
    return result


def _digest(text):
    return hashlib.sha256(text.encode()).digest()


def _token(client, **grant):
    now = time.time()
    value = _post(_TOKEN, dict(client_id=client, resource=_RESOURCE, **grant))
    access, refresh = value.get('access_token'), value.get('refresh_token')
    _require(isinstance(access, str) and re.fullmatch(r'[A-Za-z0-9._~+/-]{1,16384}=*', access)
             and isinstance(refresh, str) and 0 < len(refresh) <= 8192 and refresh.isprintable()
             and refresh != grant.get('refresh_token')
             and str(value.get('token_type', 'Bearer')).lower() == 'bearer', 'auth')
    scopes = value.get('scope', _SCOPES)
    _require(isinstance(scopes, str) and set(scopes.split()) == set(_SCOPES.split()), 'scope')
    lifetime = value.get('expires_in', 3600)
    _require(re.fullmatch(r'[1-9][0-9]{0,8}', str(lifetime)), 'auth')
    return dict(client=client, access=access, refresh=refresh,
                until=now + min(int(lifetime), 3600), refresh_until=now + 30*86400)


def _rpc(access, tool, args):
    # The provider documents a stateless, single-JSON-response MCP endpoint.
    req_id = secrets.token_hex(12)
    result = _post('/mcp', dict(jsonrpc='2.0', id=req_id, method='tools/call',
                               params=dict(name=tool, arguments=args)), access)
    _require(result.get('jsonrpc') == '2.0' and result.get('id') == req_id)
    if 'error' in result:
        error = result['error']
        _require(isinstance(error, dict) and type(error.get('code')) is int)
        raise ProviderError({-32001: 'auth', -32002: 'scope',
                             -32602: 'invalid_arguments'}.get(error['code'], 'protocol'))
    payload = result.get('result')
    _require(isinstance(payload, dict) and type(payload.get('isError', False)) is bool)
    content = payload.get('structuredContent')
    _require(isinstance(content, (dict, list)))
    if payload.get('isError') or isinstance(content, dict) and content.get('error'):
        code = content.get('error') if isinstance(content, dict) else None
        raise ProviderError(code if isinstance(code, str) and code in _BUSINESS else 'error')
    return content


class Provider:
    def __init__(self, private: Path, origin: str):
        self.available = False
        self._states = {}
        if Fernet is None:
            return
        try:
            origin = origin.rstrip('/')
            url = urlsplit(origin)
            if (not url.hostname or url.username is not None or url.path or url.query or url.fragment
                    or url.port == 0 or ' ' in origin or origin != url.scheme + '://' + url.netloc
                    or not origin.isascii() or not origin.isprintable() or '\\' in origin
                    or not (url.scheme == 'https' or url.scheme == 'http'
                            and url.hostname in ('localhost', '127.0.0.1', '::1'))):
                return
            self._callback = origin + '/obedy/oauth'
            private = Path(private)
            private.mkdir(mode=0o700, parents=True, exist_ok=True)
            self._path = private / 'obedy.db'
            key = private / 'obedy.key'
            with _REGISTER_LOCK:
                if not key.exists():
                    # Never silently replace a lost key protecting existing links.
                    if self._path.exists():
                        return
                    with os.fdopen(os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'wb') as f:
                        f.write(Fernet.generate_key())
                self._box = Fernet(key.read_bytes())
                with self._db() as db:
                    db.executescript("""
                        CREATE TABLE IF NOT EXISTS clients (
                            callback TEXT PRIMARY KEY, client TEXT, created REAL, used INTEGER);
                        CREATE TABLE IF NOT EXISTS links (uid INTEGER PRIMARY KEY, sealed BLOB);
                    """)
            self.available = True
        except (OSError, ValueError, sqlite3.Error):
            # A missing optional dependency/key must not disable attendance.
            return

    @contextmanager
    def _db(self):
        try:
            with closing(sqlite3.connect(self._path)) as db, db:
                yield db
        except sqlite3.Error:
            raise ProviderError('storage') from None

    def _lock(self, uid):
        _require(self.available, 'unavailable')
        _require(type(uid) is int and 0 < uid < 2**63, 'auth')
        return _USER_LOCKS[uid % len(_USER_LOCKS)]

    def _client(self):
        with _REGISTER_LOCK:
            with self._db() as db:
                row = db.execute('SELECT client,created,used FROM clients WHERE callback=?',
                                 (self._callback,)).fetchone()
            # Unused registrations expire on the provider after seven days.
            if row and (row[2] or time.time() - row[1] < 6*86400):
                return row[0]
            meta = _post(_REGISTER, dict(client_name='Stomatologie Ambrožovi',
                         redirect_uris=[self._callback], token_endpoint_auth_method='none',
                         grant_types=['authorization_code', 'refresh_token'],
                         response_types=['code'], scope=_SCOPES))
            client = meta.get('client_id')
            callbacks = meta.get('redirect_uris', [self._callback])
            _require(isinstance(client, str) and 0 < len(client) <= 512 and client.isprintable()
                     and callbacks == [self._callback]
                     and meta.get('token_endpoint_auth_method', 'none') == 'none',
                     'registration')
            with self._db() as db:
                db.execute('REPLACE INTO clients VALUES(?,?,?,0)', (self._callback, client, time.time()))
            return client

    def _load(self, uid):
        with self._db() as db:
            row = db.execute('SELECT sealed FROM links WHERE uid=?', (uid,)).fetchone()
        if not row:
            return None, None
        try:
            info = json.loads(self._box.decrypt(row[0]))
        except (InvalidToken, ValueError, TypeError):
            return None, row[0]
        if info.get('uid') != uid or info.get('callback') != self._callback:
            return None, row[0]
        return info, row[0]

    def _seal(self, uid, info):
        return self._box.encrypt(json.dumps(dict(info, uid=uid, callback=self._callback)).encode())

    def connected(self, uid: int) -> bool:
        try:
            with self._lock(uid):
                info, _ = self._load(uid)
                return bool(info and info['refresh_until'] > time.time())
        except ProviderError:
            return False

    def start(self, uid: int, session: str) -> str:
        with self._lock(uid):
            _require(isinstance(session, str) and session, 'state')
            client = self._client()
            state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
            challenge = base64.urlsafe_b64encode(_digest(verifier)).rstrip(b'=').decode()
            self._states[uid] = (_digest(session), _digest(state), time.monotonic() + 600,
                                 verifier, client)
            return _URL + '/mcp-oauth/authorize?' + urlencode(dict(
                response_type='code', client_id=client, redirect_uri=self._callback,
                resource=_RESOURCE, scope=_SCOPES, state=state,
                code_challenge=challenge, code_challenge_method='S256'))

    def finish(self, uid: int, session: str, state: str, code: str) -> None:
        with self._lock(uid):
            pending = self._states.get(uid)
            _require(pending and isinstance(session, str) and isinstance(state, str)
                     and secrets.compare_digest(pending[0], _digest(session))
                     and secrets.compare_digest(pending[1], _digest(state)), 'state')
            _, _, deadline, verifier, client = self._states.pop(uid)
            _require(time.monotonic() < deadline, 'state')
            _require(isinstance(code, str) and 0 < len(code) <= 8192 and code.isprintable(), 'auth')
            info = _token(client, grant_type='authorization_code', code=code,
                          redirect_uri=self._callback, code_verifier=verifier)
            with self._db() as db:
                db.execute('REPLACE INTO links VALUES(?,?)', (uid, self._seal(uid, info)))
                db.execute('UPDATE clients SET used=1 WHERE callback=? AND client=?',
                           (self._callback, client))

    def disconnect(self, uid: int) -> None:
        with self._lock(uid):
            self._states.pop(uid, None)
            info, _ = self._load(uid)
            with self._db() as db:
                db.execute('DELETE FROM links WHERE uid=?', (uid,))
            if info:
                for kind in ('refresh', 'access'):
                    try:
                        _post(_REVOKE, dict(client_id=info['client'], token=info[kind],
                                            token_type_hint=kind + '_token'))
                    except ProviderError:
                        pass  # The user can also revoke access in the canteen profile.

    def _replace(self, uid, old, new):
        with self._db() as db:
            changed = db.execute('UPDATE links SET sealed=? WHERE uid=? AND sealed=?',
                                 (new, uid, old)).rowcount
            _require(changed == 1, 'auth')

    def call(self, uid: int, tool: str, args: dict) -> dict | list:
        _require(isinstance(tool, str) and tool in _TOOLS and type(args) is dict, 'invalid_arguments')
        if tool == 'place_order':
            _require(type(args.get('dry_run', False)) is bool and type(args.get('confirm', False)) is bool
                     and args.get('dry_run', False) != args.get('confirm', False)
                     and isinstance(args.get('idempotency_key'), str)
                     and re.fullmatch('[A-Za-z0-9._:-]{16,128}', args['idempotency_key']),
                     'invalid_arguments')
        with self._lock(uid):
            info, sealed = self._load(uid)
            _require(info and time.time() < info['refresh_until'], 'auth')
            if time.time() + 60 >= info['until']:
                # Commit a random tombstone BEFORE rotating. After a crash, timeout or
                # parallel disconnect, no process may reuse the spent refresh token.
                marker = secrets.token_bytes(32)
                self._replace(uid, sealed, marker)
                try:
                    info = _token(info['client'], grant_type='refresh_token',
                                  refresh_token=info['refresh'])
                except ProviderError:
                    raise ProviderError('auth') from None
                sealed = self._seal(uid, info)
                self._replace(uid, marker, sealed)
            try:
                content = _rpc(info['access'], tool, args)
            except ProviderError as error:
                if error.code in ('auth', 'scope'):
                    with self._db() as db:
                        db.execute('DELETE FROM links WHERE uid=? AND sealed=?', (uid, sealed))
                raise
            # Never forward a credential even if a provider echoes a header.
            raw = json.dumps(content, ensure_ascii=False)
            _require(info['access'] not in raw and info['refresh'] not in raw)
            return content
