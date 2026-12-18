"""Small pilot deployment: one encrypted, conditional snapshot per environment.

The request owns its own temporary directory. Finish all local transactions and
commit successfully *before* returning success or an authentication cookie.
An ambiguous remote failure must never fall back to an unguarded overwrite.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import tempfile
from urllib.parse import urlencode
import zipfile
from contextlib import closing

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class Conflict(Exception):
    """Another request committed first. Refresh before retrying."""


class Unavailable(Exception):
    """No authoritative state available. Never expose upstream error details."""


# The deployment package, economics, reports and workspace files never enter
# this list. Keys used by the lunch module are inside the encrypted envelope.
FILES = ('ucty.db', 'klinika.db', 'odeslani.key', 'odeslani.db', 'jidelnicky.db',
         'mobil.key', 'vapid.pem', 'obedy.db', 'obedy.key')
MAX_SIZE = 32 * 1024 * 1024
MAX_BLOB = MAX_SIZE + 65536
_MAGIC = b'A360\x01'


def _cipher():
    raw = os.environ.get('PORTAL_STATE_KEY', '').strip()
    if re.fullmatch(r'[0-9a-fA-F]{64}', raw):
        key = bytes.fromhex(raw)
    elif re.fullmatch(r'[a-zA-Z0-9_-]{43}=?', raw):
        key = base64.urlsafe_b64decode(raw.rstrip('=') + '=')
    else:
        raise Unavailable()
    return AESGCM(key)


def _etag(value):
    # Do not accept a missing, weak or wildcard write precondition.
    if (not isinstance(value, str) or not re.fullmatch(r'[!-~]{1,256}', value)
            or value.startswith('W/') or '*' in value or ',' in value):
        raise Unavailable()
    return value


class _Blob:
    """Use the Vercel SDK resolver for OIDC or a private server token.

    vercel-blob 0.6.4 does not expose cache bypass on GET or if_match on PUT.
    Mirror the official @vercel/blob 2.9.0 API v13 transport for these flags.
    Never forward the bearer token through redirects or a caller-provided URL.
    """
    def __init__(self):
        from vercel.blob.sync import SyncBlobServiceOptions
        cred = SyncBlobServiceOptions().credentials_factory()
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,63}', cred.store_id):
            raise Unavailable()
        self.store = cred.store_id
        self._auth = {'authorization': 'Bearer ' + cred.token,
                      'x-vercel-blob-store-id': self.store, 'x-api-version': '13'}

    def read(self, name):
        host = self.store.lower() + '.private.blob.vercel-storage.com'
        with closing(http.client.HTTPSConnection(host, timeout=12)) as conn:
            conn.request('GET', '/' + name + '?cache=0',
                         headers={**self._auth, 'cache-control': 'no-cache, no-store'})
            with conn.getresponse() as res:
                if res.status == 404:
                    return None
                if res.status != 200:
                    raise Unavailable()
                tag = _etag(res.getheader('etag'))
                payload = res.read(MAX_BLOB + 1)
                if not payload or len(payload) > MAX_BLOB:
                    raise Unavailable()
                return tag, payload

    def write(self, name, payload, expected):
        headers = {**self._auth, 'x-vercel-blob-access': 'private',
                   'x-content-type': 'application/octet-stream',
                   'x-add-random-suffix': '0', 'x-allow-overwrite': '0'}
        if expected is not None:
            headers.update({'x-allow-overwrite': '1', 'x-if-match': _etag(expected)})
        with closing(http.client.HTTPSConnection('vercel.com', timeout=15)) as conn:
            conn.request('PUT', '/api/blob/?' + urlencode({'pathname': name}),
                         body=payload, headers=headers)
            with conn.getresponse() as res:
                if res.status in (409, 412):
                    raise Conflict()
                result = json.loads(res.read(16384))
                if not 200 <= res.status < 300:
                    if result.get('error', {}).get('code') == 'precondition_failed':
                        raise Conflict()
                    raise Unavailable()
                if result.get('pathname') != name:
                    raise Unavailable()
                return _etag(result.get('etag'))


def _pack(folder):
    out = io.BytesIO()
    size = 0
    with zipfile.ZipFile(out, 'w') as archive:
        for name in FILES:
            path = folder / name
            if not path.exists():
                continue
            attrs = path.lstat()
            size += attrs.st_size
            if size > MAX_SIZE or not stat.S_ISREG(attrs.st_mode) or attrs.st_nlink != 1:
                raise Unavailable()
            if name.endswith('.db') and any((folder / (name + extra)).exists()
                                            for extra in ('-wal','-journal')):
                raise Unavailable()
            # Fixed ZIP metadata allows unchanged snapshots to skip the write.
            archive.writestr(zipfile.ZipInfo(name), path.read_bytes(), zipfile.ZIP_DEFLATED)
    return out.getvalue()


def _unpack(folder, payload, *, auth_only=False):
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = archive.namelist()
        if (len(names) != len(set(names)) or not set(names) <= set(FILES)
                or sum(f.file_size for f in archive.infolist()) > MAX_SIZE):
            raise Unavailable()
        for name in names:
            if auth_only and name != 'ucty.db':
                continue
            path = folder / name
            with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),'wb') as f:
                f.write(archive.read(name))


def _check_owner(folder):
    path = folder / 'ucty.db'
    if not path.is_file() or path.is_symlink():
        raise Unavailable()
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
        if db.execute("SELECT COUNT(*) FROM auth_accounts WHERE admin=1 AND status='active'").fetchone()[0] != 1:
            raise Unavailable()


class State:
    def __init__(self, *, auth_only=False):
        self._auth_only = bool(auth_only)
        self._tmp = None
        self.exists = False
        self._tag = None
        self._digest = None
        scope = os.environ.get('VERCEL_ENV', 'development')
        if scope not in ('production', 'preview', 'development'):
            raise Unavailable()
        self._name = 'portal-v1/' + scope + '.bin'
        self._aad = _MAGIC + self._name.encode('ascii')

    @property
    def auth_only(self):
        """Only the account database is extracted. This snapshot cannot be committed."""
        return self._auth_only

    def __enter__(self):
        if self._tmp is not None or hasattr(self, 'folder'):
            raise Unavailable()
        try:
            self._cipher = _cipher()
            self._blob = _Blob()
            self._tmp = tempfile.TemporaryDirectory(prefix='clinic-')
            self.folder = Path(self._tmp.name).resolve()
            item = self._blob.read(self._name)
            if item is not None:
                tag, sealed = item
                if not sealed.startswith(_MAGIC):
                    raise Unavailable()
                offset = len(_MAGIC)
                plain = self._cipher.decrypt(sealed[offset:offset+12], sealed[offset+12:], self._aad)
                _unpack(self.folder, plain, auth_only=self.auth_only)
                _check_owner(self.folder)
                if not self.auth_only:
                    self._digest = hashlib.sha256(plain).digest()
                self._tag = _etag(tag)
                self.exists = True
            return self
        except Exception:
            self.__exit__(None, None, None)
            raise Unavailable() from None

    def commit(self, *, bootstrap=False):
        if self.auth_only or not self._tmp or (not self.exists and bootstrap is not True):
            raise Unavailable()
        if bootstrap and self.exists:
            raise Conflict()
        try:
            _check_owner(self.folder)
            plain = _pack(self.folder)
            digest = hashlib.sha256(plain).digest()
            if digest == self._digest:
                return False
            nonce = secrets.token_bytes(12)
            sealed = _MAGIC + nonce + self._cipher.encrypt(nonce, plain, self._aad)
            if len(sealed) > MAX_BLOB:
                raise Unavailable()
            self._tag = _etag(self._blob.write(self._name, sealed, self._tag))
            self._digest = digest
            self.exists = True
            return True
        except Conflict:
            raise
        except Exception:
            raise Unavailable() from None

    def __exit__(self, *_):
        if self._tmp:
            self._tmp.cleanup()
            self._tmp = None
        self._blob = self._cipher = None
