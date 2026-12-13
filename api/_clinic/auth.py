"""Accounts and opaque server-side sessions for the clinic portal (stdlib only)."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
import unicodedata
from contextlib import contextmanager, closing

MODULES = ('agenda', 'shifts', 'stock', 'devices', 'tasks', 'leave', 'team', 'project')
PERMISSIONS = ('attendance', 'submit', *MODULES, *('edit_' + mod for mod in MODULES))
SESSION_TTL = 8 * 60 * 60
ITERATIONS = 600_000
_BAD_LOGIN = 'Nesprávné uživatelské jméno nebo heslo.'
_DUMMY_SALT = secrets.token_bytes(16)


def _require(condition, message='Neplatné údaje.'):
    if not condition:
        raise ValueError(message)

class FieldError(ValueError):
    def __init__(self, field, reason):
        self.field = field
        super().__init__(reason)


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


def _id(value):
    _require(type(value) in (str, int) and re.fullmatch(r'[1-9][0-9]{0,18}', str(value))
             and int(value) <= 2**63 - 1, 'Neplatné číslo účtu.')
    return int(value)


def _public(row):
    return {**{k: row[k] for k in ('id', 'username', 'name', 'role', 'email', 'status')},
            'admin': bool(row['admin']), 'permissions': json.loads(row['permissions'])}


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
                CREATE TABLE IF NOT EXISTS auth_settings (
                    key TEXT PRIMARY KEY, value INTEGER NOT NULL CHECK(value IN (0,1))
                );
                INSERT OR IGNORE INTO auth_settings VALUES('registration',1);
                CREATE TABLE IF NOT EXISTS auth_changes (
                    id INTEGER PRIMARY KEY, stamp INTEGER NOT NULL, actor INTEGER NOT NULL,
                    account INTEGER, status TEXT NOT NULL, permissions TEXT NOT NULL
                );
            """)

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
            _require(db.execute("SELECT 1 FROM auth_accounts WHERE id=? AND admin=1 "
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
            created = db.execute('SELECT * FROM auth_accounts WHERE id=?',
                                 (cur.lastrowid,)).fetchone()
            return self._session(db, created) if start_session else _public(created)

    @staticmethod
    def _session(db, row):
        _require(row['status'] == 'active')
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        db.execute('DELETE FROM auth_sessions WHERE expires<=?', (now,))
        db.execute('INSERT INTO auth_sessions(token_hash,account,expires) VALUES (?,?,?)',
                   (_token_digest(token), row['id'], now + SESSION_TTL))
        return token, _public(row)

    def login(self, data):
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
            current = db.execute('SELECT * FROM auth_accounts WHERE id=?', (row['id'],)).fetchone()
            _require(current and hmac.compare_digest(digest, current['digest']), _BAD_LOGIN)
            _require(current['status'] != 'pending', 'Registrace čeká na schválení správcem.')
            _require(current['status'] == 'active', 'Přístup je pozastaven. Kontaktujte správce.')
            return self._session(db, current)

    def user(self, token):
        digest = _token_digest(token)
        if not digest:
            return None
        with self._connection() as db:
            row = db.execute("""
                SELECT a.* FROM auth_accounts AS a JOIN auth_sessions AS s ON a.id=s.account
                WHERE s.token_hash=? AND s.expires>? AND a.status='active'""",
                (digest, int(time.time()))).fetchone()
            return _public(row) if row else None

    def logout(self, token):
        digest = _token_digest(token)
        if digest:
            with self._connection(write=True) as db:
                db.execute('DELETE FROM auth_sessions WHERE token_hash=?', (digest,))

    def users(self):
        with self._connection() as db:
            return [_public(row) for row in db.execute(
                "SELECT * FROM auth_accounts ORDER BY status='pending' DESC,admin DESC,name,id")]

    def update(self, actor_id, data):
        _require(isinstance(data, dict))
        target = _id(data.get('id'))
        with self._connection(write=True) as db:
            _require(db.execute("SELECT 1 FROM auth_accounts WHERE id=? AND admin=1 "
                                "AND status='active'", (_id(actor_id),)).fetchone(),
                     'Změnu může provést pouze správce.')
            row = db.execute('SELECT * FROM auth_accounts WHERE id=?', (target,)).fetchone()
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
            _require(all('edit_'+key not in permissions or key in permissions for key in MODULES),
                     'Pro správu oddílu povolte také jeho zobrazení.')
            db.execute('UPDATE auth_accounts SET status=?,permissions=? WHERE id=?',
                       (status, json.dumps(permissions), target))
            db.execute('INSERT INTO auth_changes(stamp,actor,account,status,permissions) VALUES(?,?,?,?,?)',
                       (int(time.time()),actor_id,target,status,json.dumps(permissions)))
            if status != 'active':
                db.execute('DELETE FROM auth_sessions WHERE account=?', (target,))
            return _public(db.execute('SELECT * FROM auth_accounts WHERE id=?',
                                      (target,)).fetchone())

    def password(self, user_id, old, new):
        uid = _id(user_id)
        new = _password(new)
        _require(isinstance(old, str) and len(old) <= 128 and old.isprintable(),
                 'Původní heslo není správné.')
        with self._connection() as db:
            row = db.execute("SELECT * FROM auth_accounts WHERE id=? AND status='active'",
                             (uid,)).fetchone()
        _require(row and hmac.compare_digest(_derive(old, row['salt'], row['iterations']),
                                             row['digest']), 'Původní heslo není správné.')
        _require(new != old, 'Vyberte jiné heslo než dosavadní.')
        salt = secrets.token_bytes(16)
        digest = _derive(new, salt, ITERATIONS)
        with self._connection(write=True) as db:
            cur = db.execute("UPDATE auth_accounts SET salt=?,iterations=?,digest=? "
                             "WHERE id=? AND digest=? AND status='active'",
                             (salt, ITERATIONS, digest, uid, row['digest']))
            _require(cur.rowcount == 1, 'Účet byl mezitím změněn. Přihlaste se znovu.')
            db.execute('DELETE FROM auth_sessions WHERE account=?', (uid,))
        return True
