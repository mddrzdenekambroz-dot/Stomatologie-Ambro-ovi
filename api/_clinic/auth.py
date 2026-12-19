"""Accounts and opaque server-side sessions for the clinic portal (stdlib only)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
import unicodedata
from contextlib import contextmanager, closing
from dataclasses import dataclass

MODULES = ('agenda', 'shifts', 'stock', 'devices', 'tasks', 'leave', 'team', 'project')
PERMISSIONS = ('attendance', 'submit', 'no_chat', 'no_assignments', 'no_board', 'no_incidents',
               'no_checks', 'no_leave_requests', 'diar', 'edit_diar', 'ceniky', *MODULES, *('edit_' + mod for mod in MODULES))
SESSION_TTL = 8 * 60 * 60
MAX_SESSIONS = 5
MAX_PENDING = 50
MAX_LIMIT_BUCKETS = 2048
LIMIT_TTL = 5 * 60
ENROLL_TTL = 10 * 60
LOGIN_MAIL_TTL = 5 * 60
LOGIN_MAIL_ATTEMPTS = 5
LOGIN_MAIL_COOLDOWN = 60
LOGIN_MAIL_WINDOW = 15 * 60
LOGIN_MAIL_LIMIT = 5
ITERATIONS = 600_000
_BAD_LOGIN = 'Nesprávné uživatelské jméno nebo heslo.'
_BAD_CHALLENGE = 'Ověření vypršelo nebo už není platné. Přihlaste se znovu.'
_DUMMY_SALT = secrets.token_bytes(16)


def _require(condition, message='Neplatné údaje.'):
    if not condition:
        raise ValueError(message)

class FieldError(ValueError):
    def __init__(self, field, reason):
        self.field = field
        super().__init__(reason)


class RateLimited(Exception):
    pass


class FactorRequested(FieldError):
    pass


class ProfileConflict(ValueError):
    pass


@dataclass(frozen=True, repr=False)
class LoginMail:
    """Private delivery instructions. Only challenge and mfa may go to the client."""
    challenge: str
    email: str
    code: str
    mfa: bool
    username: str


def _validate(data, key, check, *args):
    try:
        return check(data.get(key), *args)
    except ValueError as exc:
        raise FieldError(key, str(exc)) from None


def _text(value, label, limit):
    _require(isinstance(value, str) and value.strip() and len(value) <= limit
             and value.isprintable() and '<' not in value and '>' not in value,
             f'Zkontrolujte pole „{label}“. Maximální délka je {limit} znaků.')
    return unicodedata.normalize('NFC', value.strip())


def _username(value):
    name = _text(value, 'Uživatelské jméno', 254)
    if '@' in name:
        return _email(name).lower()
    _require(re.fullmatch(r'[^\W_][\w.-]{2,63}', name),
             'Uživatelské jméno musí mít 3 až 64 znaků a začínat písmenem nebo číslicí. '
             'Můžete použít i tečku, pomlčku nebo podtržítko. Případně zvolte svůj e-mail.')
    return name.lower()


def _email(value):
    address = _text(value, 'E-mail', 254)
    local, _, domain = address.rpartition('@')
    _require(0 < len(local) <= 64
             and re.fullmatch(r"[a-zA-Z0-9.!#$%&'*+/=?^_{}|~-]+", local)
             and not local.startswith('.') and not local.endswith('.') and '..' not in local
             and re.fullmatch(r'(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+'
                              r'[a-zA-Z]{2,63}', domain),
             'Zadejte platnou e-mailovou adresu.')
    return local + '@' + domain.lower()


def _phone(value):
    phone = re.sub(r'[\s()-]', '', _text(value, 'Telefon', 32))
    _require(re.fullmatch(r'(?:[1-9][0-9]{8}|(?:\+|00)[1-9][0-9]{7,14})', phone),
             'Zadejte devět číslic nebo celé číslo s mezinárodní předvolbou.')
    return '+' + phone[2:] if phone.startswith('00') else phone


def _password(value):
    _require(isinstance(value, str) and 12 <= len(value) <= 128,
             'Heslo musí mít 12 až 128 znaků.')
    _require(value.strip(), 'Heslo nemůže obsahovat pouze mezery.')
    _require(value.isprintable(), 'Heslo obsahuje neviditelný nebo řídicí znak. Zkuste ho napsat ručně.')
    return value


def _derive(value, salt, iterations):
    return hashlib.pbkdf2_hmac('sha256', value.encode('utf-8'), salt, iterations)


def _token_digest(token):
    if not isinstance(token, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{43}', token):
        return None
    return hashlib.sha256(token.encode('ascii')).digest()


def _mail_mac(challenge, code, row):
    # Bind the code to the account state and a 256-bit client secret absent from SQLite.
    fields = (row['id'], row['owner'], row['email'], row['digest'].hex(),
              row['mfa_secret'].hex() if row['mfa'] else None, code)
    return hmac.digest(challenge.encode('ascii'), json.dumps(fields).encode(), 'sha256')


def _id(value):
    _require(type(value) in (str, int) and re.fullmatch(r'[1-9][0-9]{0,18}', str(value))
             and int(value) <= 2**63 - 1, 'Neplatné číslo účtu.')
    return int(value)


def _public(row):
    return {**{k: row[k] for k in ('id', 'username', 'name', 'role', 'email', 'status')},
            'admin': bool(row['admin']), 'owner': bool(row['owner']), 'mfa': bool(row['mfa']),
            'permissions': json.loads(row['permissions'])}


def _totp(secret, counter):
    """RFC 6238, default Authenticator profile (SHA-1, six digits, 30 s)."""
    digest = hmac.digest(secret, counter.to_bytes(8, 'big'), 'sha1')
    offset = digest[-1] & 15
    value = int.from_bytes(digest[offset:offset+4], 'big') & 0x7fffffff
    return f'{value % 1000000:06d}'


def _otp_text(value):
    if not isinstance(value, str) or len(value) > 64 or not value.isascii():
        return ''
    return value.replace(' ', '').replace('-', '').upper()


def _match_counter(secret, code, last):
    if len(code) == 6 and code.isdigit():
        now = int(time.time()) // 30
        for counter in (now + 1, now, now - 1):
            if counter > last and hmac.compare_digest(_totp(secret, counter), code):
                return counter
    raise FieldError('otp', 'Kód je neplatný nebo již použitý. Zkuste další kód z aplikace.')


def _consume_factor(db, uid, value):
    """Must run inside the same write transaction as the protected operation."""
    row = db.execute('SELECT secret, last_counter FROM auth_mfa WHERE account=?', (uid,)).fetchone()
    if not row:
        return
    if value is None or value == '':
        raise FieldError('otp', 'Zadejte kód z ověřovací aplikace nebo záložní kód.')
    code = _otp_text(value)
    if re.fullmatch('[A-Z2-7]{16}', code):
        digest = hashlib.sha256(code.encode('ascii')).digest()
        if db.execute('DELETE FROM auth_recovery WHERE account=? AND digest=?',
                      (uid, digest)).rowcount == 1:
            return
    counter = _match_counter(row['secret'], code, row['last_counter'])
    db.execute('UPDATE auth_mfa SET last_counter=? WHERE account=?', (counter, uid))


def _issue_codes(db, uid):
    codes = []
    for _ in range(8):
        code = base64.b32encode(secrets.token_bytes(10)).decode('ascii')
        db.execute('INSERT INTO auth_recovery(account,digest) VALUES(?,?)',
                   (uid, hashlib.sha256(code.encode('ascii')).digest()))
        codes.append('-'.join(code[i:i+4] for i in range(0, 16, 4)))
    return codes


class Auth:
    def __init__(self, path):
        self.path = path
        with self._connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS auth_accounts (
                    id INTEGER PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    name TEXT NOT NULL, role TEXT NOT NULL, email TEXT NOT NULL,
                    admin INTEGER NOT NULL CHECK(admin IN (0,1)),
                    status TEXT NOT NULL CHECK(status IN ('pending','active','disabled')),
                    permissions TEXT NOT NULL,
                    salt BLOB NOT NULL, iterations INTEGER NOT NULL, digest BLOB NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS auth_sole_admin
                    ON auth_accounts(admin) WHERE admin=1;
                CREATE TABLE IF NOT EXISTS auth_sessions (
                    token_hash BLOB PRIMARY KEY NOT NULL,
                    account INTEGER NOT NULL REFERENCES auth_accounts(id) ON DELETE CASCADE,
                    expires INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS auth_expiry ON auth_sessions(expires);
                CREATE INDEX IF NOT EXISTS auth_user_sessions ON auth_sessions(account);
                CREATE TABLE IF NOT EXISTS auth_mfa (
                    account INTEGER PRIMARY KEY REFERENCES auth_accounts(id) ON DELETE CASCADE,
                    secret BLOB NOT NULL, last_counter INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS auth_enrollment (
                    account INTEGER PRIMARY KEY REFERENCES auth_accounts(id) ON DELETE CASCADE,
                    session BLOB NOT NULL REFERENCES auth_sessions(token_hash) ON DELETE CASCADE,
                    secret BLOB NOT NULL, expires INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS auth_recovery (
                    account INTEGER NOT NULL REFERENCES auth_mfa(account) ON DELETE CASCADE,
                    digest BLOB NOT NULL, PRIMARY KEY(account, digest)
                );
                CREATE TABLE IF NOT EXISTS auth_login_mail (
                    account INTEGER PRIMARY KEY REFERENCES auth_accounts(id) ON DELETE CASCADE,
                    challenge_hash BLOB UNIQUE NOT NULL, code_mac BLOB NOT NULL,
                    expires REAL NOT NULL, attempts INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS auth_login_sends (
                    account INTEGER NOT NULL REFERENCES auth_accounts(id) ON DELETE CASCADE,
                    sent REAL NOT NULL, PRIMARY KEY(account, sent)
                );
                -- A later reversal of an account change must not revive an old code.
                CREATE TRIGGER IF NOT EXISTS auth_revoke_login_mail
                AFTER UPDATE OF status,admin,email,digest ON auth_accounts
                WHEN OLD.status<>NEW.status OR OLD.admin<>NEW.admin
                  OR OLD.email<>NEW.email OR OLD.digest<>NEW.digest
                BEGIN
                    DELETE FROM auth_login_mail WHERE account=OLD.id;
                END;
                CREATE VIEW IF NOT EXISTS auth_profiles AS
                    SELECT a.id, a.username, a.name, a.role, a.email, a.status, a.admin, a.permissions,
                           EXISTS (SELECT 1 FROM auth_mfa WHERE account=a.id) AS mfa
                    FROM auth_accounts AS a;
                CREATE TABLE IF NOT EXISTS auth_phones (
                    account INTEGER PRIMARY KEY REFERENCES auth_accounts(id) ON DELETE CASCADE,
                    phone TEXT NOT NULL
                );
                -- The sole bootstrap owner is the stable key of the shared workspace.
                -- A second administrator always has their own login and private draft.
                CREATE TABLE IF NOT EXISTS auth_coadmin (
                    slot INTEGER PRIMARY KEY CHECK(slot=1),
                    account INTEGER NOT NULL UNIQUE REFERENCES auth_accounts(id) ON DELETE CASCADE
                );
                CREATE VIEW IF NOT EXISTS clinic_profiles AS
                    SELECT p.id,p.username,p.name,p.role,p.email,p.status,p.permissions,p.mfa,
                           p.admin AS owner,(p.admin OR c.account IS NOT NULL) AS admin
                    FROM auth_profiles p LEFT JOIN auth_coadmin c ON p.id=c.account;
                CREATE TABLE IF NOT EXISTS auth_settings (
                    key TEXT PRIMARY KEY, value INTEGER NOT NULL CHECK(value IN (0,1))
                );
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS auth_limits (
                    bucket BLOB PRIMARY KEY, expires INTEGER NOT NULL, failures INTEGER NOT NULL,
                    pending INTEGER NOT NULL DEFAULT 0
                );
                INSERT OR IGNORE INTO auth_settings VALUES('registration',1);
                CREATE TABLE IF NOT EXISTS auth_changes (
                    id INTEGER PRIMARY KEY, stamp INTEGER NOT NULL, actor INTEGER NOT NULL,
                    account INTEGER, status TEXT NOT NULL, permissions TEXT NOT NULL
                );
            """)
            # The transaction above also protects concurrent upgrades of an existing clinic.
            if not any(row['name'] == 'pending' for row in db.execute('PRAGMA table_info(auth_limits)')):
                db.execute('ALTER TABLE auth_limits ADD COLUMN pending INTEGER NOT NULL DEFAULT 0')

    @contextmanager
    def _connection(self, write=False):
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            with db:
                if write:
                    db.execute('BEGIN IMMEDIATE')
                yield db

    def ready(self):
        with self._connection() as db:
            return bool(db.execute('SELECT 1 FROM auth_accounts WHERE admin=1').fetchone())

    def owner_id(self):
        with self._connection() as db:
            row = db.execute('SELECT id FROM auth_accounts WHERE admin=1').fetchone()
            return row[0] if row else None

    def registration(self):
        with self._connection() as db:
            return bool(db.execute("SELECT value FROM auth_settings WHERE key='registration'").fetchone()[0])

    def set_registration(self, actor_id, value):
        _require(type(value) is bool, 'Neplatný stav registrace.')
        with self._connection(write=True) as db:
            _require(db.execute("SELECT 1 FROM clinic_profiles WHERE id=? AND admin=1 "
                                "AND status='active'", (_id(actor_id),)).fetchone(),
                     'Změnu může provést pouze správce.')
            db.execute("UPDATE auth_settings SET value=? WHERE key='registration'", (int(value),))
            db.execute('INSERT INTO auth_changes(stamp,actor,status,permissions) VALUES(?,?,?,?)',
                       (int(time.time()),actor_id,'opened' if value else 'closed','[]'))

    def history(self):
        with self._connection() as db:
            rows = db.execute("""SELECT h.stamp,h.account,h.status,h.permissions,u.name,u.username
                                  FROM auth_changes h LEFT JOIN auth_accounts u ON u.id=h.account
                                  ORDER BY h.id DESC LIMIT 50""")
            return [dict(dict(row),permissions=json.loads(row['permissions'])) for row in rows]

    def register(self, data, bootstrap=False, *, start_session=False):
        _require(isinstance(data, dict) and type(bootstrap) is bool)
        _require(not start_session or bootstrap)
        username = _validate(data, 'username', _username)
        name = _validate(data, 'name', _text, 'Jméno a příjmení', 100)
        role = _validate(data, 'role', _text, 'Pozice', 100)
        email = _validate(data, 'email', _email)
        phone = _validate(data, 'phone', _phone)
        salt = secrets.token_bytes(16)
        digest = _derive(_validate(data, 'password', _password), salt, ITERATIONS)
        with self._connection(write=True) as db:
            empty = not db.execute('SELECT 1 FROM auth_accounts LIMIT 1').fetchone()
            if bootstrap:
                _require(empty, 'Účet správce už existuje.')
            else:
                _require(not empty, 'Nejdřív založte účet správce.')
                _require(db.execute("SELECT value FROM auth_settings WHERE key='registration'").fetchone()[0],
                         'Registrace je pozastavená. Požádejte správce o její otevření.')
                _require(db.execute("SELECT COUNT(*) FROM auth_accounts WHERE status='pending'").fetchone()[0] < MAX_PENDING,
                         'Registrace je dočasně plná. Kontaktujte správce.')
            if db.execute('SELECT 1 FROM auth_accounts WHERE username=?', (username,)).fetchone():
                raise FieldError('username','Toto uživatelské jméno je obsazené.')
            # Client-supplied admin, status and permissions are never trusted.
            cur = db.execute("""
                INSERT INTO auth_accounts
                    (username,name,role,email,admin,status,permissions,salt,iterations,digest)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (username, name, role, email, int(bootstrap),
                 'active' if bootstrap else 'pending',
                 json.dumps(PERMISSIONS if bootstrap else []), salt, ITERATIONS, digest))
            db.execute('INSERT INTO auth_phones VALUES(?,?)', (cur.lastrowid, phone))
            created = db.execute('SELECT * FROM clinic_profiles WHERE id=?',
                                 (cur.lastrowid,)).fetchone()
            return self._session(db, created) if start_session else _public(created)

    @staticmethod
    def _session(db, row):
        _require(row['status'] == 'active')
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        db.execute('DELETE FROM auth_sessions WHERE expires<=?', (now,))
        db.execute('DELETE FROM auth_enrollment WHERE expires<=?', (now,))
        db.execute('INSERT INTO auth_sessions(token_hash,account,expires) VALUES (?,?,?)',
                   (_token_digest(token), row['id'], now + SESSION_TTL))
        db.execute("""DELETE FROM auth_sessions WHERE rowid IN (
                          SELECT rowid FROM auth_sessions WHERE account=?
                          ORDER BY rowid DESC LIMIT -1 OFFSET ?)""", (row['id'], MAX_SESSIONS))
        return token, _public(row)

    def guarded(self, address, account, operation):
        """Reserve both limits together, without holding a DB lock during password hashing."""
        account = unicodedata.normalize('NFC', account)
        pair = ('login-v1', address, account)
        keys = tuple(hashlib.sha256(json.dumps(key).encode()).digest() for key in (pair, pair[:2]))
        windows = {}
        limited = 'Příliš mnoho neúspěšných pokusů. Počkejte pět minut.'
        with self._connection(write=True) as db:
            now = int(time.time())
            db.execute('DELETE FROM auth_limits WHERE expires<=?', (now,))
            for key, maximum in zip(keys, (8, 40)):
                db.execute('INSERT OR IGNORE INTO auth_limits(bucket,expires,failures) VALUES (?,?,0)',
                           (key, now + LIMIT_TTL))
                row = db.execute('SELECT expires,failures,pending FROM auth_limits WHERE bucket=?',
                                 (key,)).fetchone()
                if row['failures'] + row['pending'] >= maximum:
                    raise RateLimited(limited)
                db.execute('UPDATE auth_limits SET pending=pending+1 WHERE bucket=?', (key,))
                windows[key] = row['expires']
            # Roll back both reservations instead of evicting an unexpired limit.
            if db.execute('SELECT COUNT(*) FROM auth_limits').fetchone()[0] > MAX_LIMIT_BUCKETS:
                raise RateLimited(limited)
        success = failure = False
        try:
            result = operation()
            success = True
            return result
        except (FactorRequested, ProfileConflict):
            raise
        except ValueError:
            failure = True
            raise
        finally:
            with self._connection(write=True) as db:
                for key, expiry in windows.items():
                    # A slow request must never change a newer five-minute window.
                    db.execute('''UPDATE auth_limits SET pending=pending-1,
                                  failures=CASE WHEN ? THEN 0 ELSE failures+? END
                                  WHERE bucket=? AND expires=?''',
                               (success and key == keys[0], failure, key, expiry))
                    db.execute('DELETE FROM auth_limits WHERE bucket=? AND failures=0 AND pending=0',
                               (key,))

    @staticmethod
    def _login_account(db, uid):
        return db.execute("""SELECT p.*, a.digest, m.secret AS mfa_secret
                             FROM clinic_profiles p JOIN auth_accounts a ON p.id=a.id
                             LEFT JOIN auth_mfa m ON m.account=p.id WHERE p.id=?""",
                          (uid,)).fetchone()

    def begin_login(self, data):
        """Authenticate employees or prepare a private mail challenge for an administrator."""
        _require(isinstance(data, dict), _BAD_LOGIN)
        username = _username(data.get('username'))
        password = data.get('password')
        _require(isinstance(password, str) and len(password) <= 128
                 and password.isprintable(), _BAD_LOGIN)
        with self._connection() as db:
            row = db.execute('SELECT * FROM auth_accounts WHERE username=?', (username,)).fetchone()
        digest = _derive(password, row['salt'] if row else _DUMMY_SALT,
                         row['iterations'] if row else ITERATIONS)
        _require(row is not None and hmac.compare_digest(digest, row['digest']), _BAD_LOGIN)
        with self._connection(write=True) as db:
            # Recheck after hashing so changing a password cannot resurrect an old session.
            current = self._login_account(db, row['id'])
            _require(current and hmac.compare_digest(digest, current['digest']), _BAD_LOGIN)
            _require(current['status'] != 'pending', 'Registrace čeká na schválení správcem.')
            _require(current['status'] == 'active', 'Přístup je pozastaven. Kontaktujte správce.')
            if current['admin']:
                return self._begin_mail(db, current)
            if current['mfa'] and data.get('otp') in (None,''):
                raise FactorRequested('otp', 'Zadejte kód z ověřovací aplikace nebo záložní kód.')
            _consume_factor(db, row['id'], data.get('otp'))
            return self._session(db, current)

    login = begin_login

    @staticmethod
    def _begin_mail(db, row):
        try:
            email = _email(row['email'])
        except ValueError:
            raise ValueError('Účet správce nemá platný e-mail. Kontaktujte správce portálu.') from None
        uid, now = row['id'], time.time()
        # Count actual reservations, independently of successful logins or revoked codes.
        db.execute('DELETE FROM auth_login_sends WHERE sent<=?', (now - LOGIN_MAIL_WINDOW,))
        count, last = db.execute('SELECT COUNT(*), MAX(sent) FROM auth_login_sends WHERE account=?',
                                 (uid,)).fetchone()
        if count >= LOGIN_MAIL_LIMIT:
            raise RateLimited('Za 15 minut lze odeslat nejvýše pět kódů. Zkuste to prosím později.')
        if last is not None and now - last < LOGIN_MAIL_COOLDOWN:
            raise RateLimited('Další kód si můžete vyžádat minutu po odeslání posledního kódu.')
        challenge = secrets.token_urlsafe(32)
        code = f'{secrets.randbelow(1_000_000):06d}'
        db.execute('INSERT INTO auth_login_sends(account,sent) VALUES(?,?)', (uid, now))
        db.execute('DELETE FROM auth_login_mail WHERE account=? OR expires<=?', (uid, now))
        db.execute("""INSERT INTO auth_login_mail(account,challenge_hash,code_mac,expires,attempts)
                      VALUES(?,?,?,?,?)""",
                   (uid, _token_digest(challenge), _mail_mac(challenge, code, row),
                    now + LOGIN_MAIL_TTL, LOGIN_MAIL_ATTEMPTS))
        return LoginMail(challenge, email, code, bool(row['mfa']), row['username'])

    def finish_login(self, challenge, code, otp=None):
        """Verify and consume all factors atomically, counting failed attempts durably."""
        digest = _token_digest(challenge)
        if digest is None:
            raise FieldError('challenge', _BAD_CHALLENGE)
        with self._connection(write=True) as db:
            pending = db.execute("""SELECT * FROM auth_login_mail WHERE challenge_hash=?
                                    AND expires>? AND attempts>0""",
                                 (digest, time.time())).fetchone()
            if not pending:
                raise FieldError('challenge', _BAD_CHALLENGE)
            uid = pending['account']
            current = self._login_account(db, uid)
            if not current or current['status'] != 'active' or not current['admin']:
                raise FieldError('challenge', _BAD_CHALLENGE)
            try:
                if (not isinstance(code, str) or not re.fullmatch('[0-9]{6}', code)
                        or not hmac.compare_digest(_mail_mac(challenge, code, current),
                                                   pending['code_mac'])):
                    raise FieldError('code', 'Kód z e-mailu není správný.')
                _consume_factor(db, uid, otp)
            except ValueError as exc:
                # Raising inside this transaction would roll back the attempt counter.
                if pending['attempts'] == 1:
                    db.execute('DELETE FROM auth_login_mail WHERE account=?', (uid,))
                    error = FieldError('challenge', 'Příliš mnoho chybných pokusů. Přihlaste se znovu.')
                else:
                    db.execute('UPDATE auth_login_mail SET attempts=attempts-1 WHERE account=?', (uid,))
                    error = exc
            else:
                db.execute('DELETE FROM auth_login_mail WHERE account=?', (uid,))
                return self._session(db, current)
        raise error

    def user(self, token):
        digest = _token_digest(token)
        if not digest:
            return None
        with self._connection() as db:
            row = db.execute("""
                SELECT a.* FROM clinic_profiles AS a JOIN auth_sessions AS s ON a.id=s.account
                WHERE s.token_hash=? AND s.expires>? AND a.status='active'""",
                (digest, int(time.time()))).fetchone()
            return _public(row) if row else None

    def presence_sessions(self, token, *, only_self=False):
        """Return separate opaque keys for live signals, never reusable for authentication."""
        def key(digest):
            return hashlib.sha256(b'presence-v1/'+digest).hexdigest()
        digest = _token_digest(token)
        if not digest:
            return None, {}
        with self._connection() as db:
            query = """SELECT a.id,a.admin,a.status,a.permissions,s.token_hash
                FROM clinic_profiles AS a JOIN auth_sessions AS s ON a.id=s.account
                WHERE a.status='active' AND s.expires>?"""
            params = (int(time.time()),)
            if only_self:
                query += ' AND s.token_hash=?'
                params += (digest,)
            rows = db.execute(query, params)
            own = key(digest)
            sessions = {
                key(r['token_hash']): dict(id=r['id'],admin=r['admin'],status=r['status'],
                                            permissions=json.loads(r['permissions'])) for r in rows}
            return (own, sessions) if own in sessions else (None, {})

    def logout(self, token):
        digest = _token_digest(token)
        if digest:
            with self._connection(write=True) as db:
                db.execute('DELETE FROM auth_sessions WHERE token_hash=?', (digest,))

    def users(self, *, contacts=False):
        with self._connection() as db:
            rows = db.execute("""SELECT p.*,COALESCE(t.phone,'') AS phone FROM clinic_profiles p
                                 LEFT JOIN auth_phones t ON t.account=p.id
                                 ORDER BY p.status='pending' DESC,p.admin DESC,p.name,p.id""")
            return [dict(_public(r), phone=r['phone']) if contacts else _public(r) for r in rows]

    @staticmethod
    def _profile(db, uid):
        row = db.execute("""SELECT a.id,a.username,a.name,a.role,a.email,COALESCE(t.phone,'') AS phone
                            FROM auth_accounts a LEFT JOIN auth_phones t ON t.account=a.id
                            WHERE a.id=? AND a.status='active'""", (uid,)).fetchone()
        _require(row, 'Přihlaste se prosím znovu.')
        return dict(row)

    def profile(self, uid):
        """Only the account ID resolved from the current session may be supplied."""
        with self._connection() as db:
            return self._profile(db, _id(uid))

    def update_profile(self, uid, token, data):
        """Update only contact details, leaving the login and permissions unchanged."""
        uid = _id(uid)
        session = _token_digest(token)
        required = {'uid', 'email', 'phone', 'previous', 'password'}
        _require(session and isinstance(data, dict) and set(data) in (required, required | {'otp'}))
        _require(type(data['uid']) is int and data['uid'] == uid,
                 'Přihlášený účet se změnil. Obnovte stránku.')
        email = _validate(data, 'email', _email)
        phone = _validate(data, 'phone', _phone)
        digest = self._reauth(uid, data['password'])
        with self._connection(write=True) as db:
            valid = db.execute("""SELECT 1 FROM auth_sessions s JOIN auth_accounts a ON a.id=s.account
                                  WHERE a.id=? AND s.token_hash=? AND s.expires>?
                                  AND a.status='active' AND a.digest=?""",
                               (uid, session, int(time.time()), digest)).fetchone()
            _require(valid, 'Přihlaste se prosím znovu.')
            current = self._profile(db, uid)
            if data['previous'] != {k: current[k] for k in ('email', 'phone')}:
                raise ProfileConflict('Kontaktní údaje se mezitím změnily. Obnovte profil.')
            _consume_factor(db, uid, data.get('otp'))
            db.execute('UPDATE auth_accounts SET email=? WHERE id=?', (email, uid))
            db.execute("""INSERT INTO auth_phones(account,phone) VALUES(?,?)
                          ON CONFLICT(account) DO UPDATE SET phone=excluded.phone""", (uid, phone))
            return dict(current, email=email, phone=phone)

    def coadmin(self, actor_id, token, data):
        """Approve or suspend the other administrator after owner reauthentication."""
        uid, target = _id(actor_id), _id(data.get('id'))
        give = data.get('grant')
        _require(type(give) is bool and uid != target)
        previous = self._reauth(uid, data.get('password'))
        with self._connection(write=True) as db:
            owner = db.execute("""SELECT 1 FROM auth_accounts a JOIN auth_sessions s ON s.account=a.id
                WHERE a.id=? AND a.admin=1 AND a.status='active' AND a.digest=?
                AND s.token_hash=? AND s.expires>?""", (uid, previous, _token_digest(token), int(time.time())))
            _require(owner.fetchone(), 'Změnu musí potvrdit původní správce.')
            row = db.execute('SELECT * FROM clinic_profiles WHERE id=?', (target,)).fetchone()
            _require(row and not row['owner'] and row['status']==data.get('previous')
                     and row['username']==data.get('username'), 'Účet se změnil. Obnovte seznam.')
            _consume_factor(db, uid, data.get('otp'))
            if give:
                _require(not row['admin'] and row['status'] in ('pending','active')
                         and not db.execute('SELECT 1 FROM auth_coadmin').fetchone(),
                         'Zkontrolujte účet a stávající správce.')
                db.execute('INSERT INTO auth_coadmin VALUES(1,?)', (target,))
            else:
                _require(db.execute('DELETE FROM auth_coadmin WHERE account=?', (target,)).rowcount==1,
                         'Tento účet není druhým správcem.')
            perms = json.dumps([k for k in PERMISSIONS if not k.startswith('no_')] if give else [])
            db.execute('UPDATE auth_accounts SET status=?,permissions=? WHERE id=?',
                       ('active' if give else 'disabled', perms, target))
            db.execute('DELETE FROM auth_login_mail WHERE account=?', (target,))
            db.execute('DELETE FROM auth_sessions WHERE account=?', (target,))
            db.execute('INSERT INTO auth_changes(stamp,actor,account,status,permissions) VALUES(?,?,?,?,?)',
                       (int(time.time()), uid, target, 'grant_admin' if give else 'revoke_admin', perms))

    def update(self, actor_id, data):
        _require(isinstance(data, dict))
        target = _id(data.get('id'))
        with self._connection(write=True) as db:
            _require(db.execute("SELECT 1 FROM clinic_profiles WHERE id=? AND admin=1 "
                                "AND status='active'", (_id(actor_id),)).fetchone(),
                     'Změnu může provést pouze správce.')
            row = db.execute('SELECT * FROM clinic_profiles WHERE id=?', (target,)).fetchone()
            _require(row, 'Účet nebyl nalezen.')
            _require(not row['admin'] and data.get('admin', False) is False,
                     'Oprávnění správce nelze měnit.')
            if 'previous' in data:
                _require(data['previous'] == {'status':row['status'],'permissions':json.loads(row['permissions'])},
                         'Oprávnění se mezitím změnila. Zavřete okno a obnovte seznam účtů.')
            status = data.get('status', row['status'])
            permissions = data.get('permissions', json.loads(row['permissions']))
            _require(status in ('pending','active','disabled'), 'Neplatný stav účtu.')
            _require(isinstance(permissions, list) and all(k in PERMISSIONS for k in permissions),
                     'Neplatná oprávnění.')
            permissions = list(dict.fromkeys(permissions)) if status == 'active' else []
            _require('submit' not in permissions or 'attendance' in permissions, 'Odesílání vyžaduje také oprávnění k vlastní docházce.')
            _require(all('edit_'+key not in permissions or key in permissions for key in (*MODULES,'diar')),
                     'Pro správu oddílu povolte také jeho zobrazení.')
            db.execute('UPDATE auth_accounts SET status=?,permissions=? WHERE id=?',
                       (status, json.dumps(permissions), target))
            db.execute('INSERT INTO auth_changes(stamp,actor,account,status,permissions) VALUES(?,?,?,?,?)',
                       (int(time.time()),actor_id,target,status,json.dumps(permissions)))
            if status != 'active':
                db.execute('DELETE FROM auth_sessions WHERE account=?', (target,))
            return _public(db.execute('SELECT * FROM clinic_profiles WHERE id=?',
                                      (target,)).fetchone())

    def _reauth(self, uid, old):
        _require(isinstance(old, str) and len(old) <= 128 and old.isprintable(),
                 'Původní heslo není správné.')
        with self._connection() as db:
            row = db.execute("SELECT * FROM auth_accounts WHERE id=? AND status='active'",
                             (uid,)).fetchone()
        _require(row and hmac.compare_digest(_derive(old, row['salt'], row['iterations']),
                                             row['digest']), 'Původní heslo není správné.')
        return row['digest']

    def password(self, user_id, old, new, otp=None, *, token):
        uid = _id(user_id)
        session = _token_digest(token)
        _require(session, 'Přihlaste se prosím znovu.')
        new = _password(new)
        previous = self._reauth(uid, old)
        _require(new != old, 'Vyberte jiné heslo než dosavadní.')
        salt = secrets.token_bytes(16)
        digest = _derive(new, salt, ITERATIONS)
        with self._connection(write=True) as db:
            cur = db.execute("UPDATE auth_accounts SET salt=?,iterations=?,digest=? "
                             "WHERE id=? AND digest=? AND status='active' AND EXISTS ("
                             "SELECT 1 FROM auth_sessions WHERE account=auth_accounts.id "
                             "AND token_hash=? AND expires>?)",
                             (salt, ITERATIONS, digest, uid, previous, session, int(time.time())))
            _require(cur.rowcount == 1, 'Účet byl mezitím změněn. Přihlaste se znovu.')
            _consume_factor(db, uid, otp)
            db.execute('DELETE FROM auth_sessions WHERE account=?', (uid,))
        return True

    def security(self, user_id, token, data):
        uid = _id(user_id)
        session = _token_digest(token)
        _require(session and isinstance(data, dict))
        action = data.get('action')
        _require(action in ('begin', 'confirm', 'disable', 'logout_others'))
        previous = self._reauth(uid, data.get('password'))
        with self._connection(write=True) as db:
            now = int(time.time())
            valid = db.execute("""SELECT 1 FROM auth_sessions AS s JOIN auth_accounts AS a
                ON s.account=a.id WHERE a.id=? AND s.token_hash=? AND s.expires>?
                AND a.status='active' AND a.digest=?""", (uid, session, now, previous)).fetchone()
            _require(valid, 'Přihlaste se prosím znovu.')
            enabled = db.execute('SELECT 1 FROM auth_mfa WHERE account=?', (uid,)).fetchone()
            if action in ('begin', 'confirm'):
                _require(not enabled, 'Dvoufázové ověření už je zapnuté.')
            if action == 'begin':
                secret = secrets.token_bytes(20)
                db.execute('INSERT OR REPLACE INTO auth_enrollment(account,session,secret,expires) '
                           'VALUES(?,?,?,?)', (uid, session, secret, now + ENROLL_TTL))
                return {'secret': base64.b32encode(secret).decode('ascii')}
            if action == 'confirm':
                pending = db.execute('SELECT secret FROM auth_enrollment WHERE account=? '
                                     'AND session=? AND expires>?', (uid, session, now)).fetchone()
                _require(pending, 'Nastavení vypršelo. Spusťte ho prosím znovu.')
                counter = _match_counter(pending['secret'], _otp_text(data.get('otp')), -1)
                db.execute('INSERT INTO auth_mfa(account,secret,last_counter) VALUES(?,?,?)',
                           (uid, pending['secret'], counter))
                db.execute('DELETE FROM auth_enrollment WHERE account=?', (uid,))
                result = {'mfa': True, 'codes': _issue_codes(db, uid)}
            elif action == 'disable':
                _require(enabled, 'Dvoufázové ověření už je vypnuté.')
                _consume_factor(db, uid, data.get('otp'))
                db.execute('DELETE FROM auth_mfa WHERE account=?', (uid,))
                result = {'mfa': False}
            else:
                result = {'ok': True}
            db.execute('DELETE FROM auth_login_mail WHERE account=?', (uid,))
            db.execute('DELETE FROM auth_sessions WHERE account=? AND token_hash<>?', (uid, session))
            return result
