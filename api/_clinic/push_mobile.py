"""Optional Web Push with RFC 8291 payload encryption and RFC 8292 VAPID."""
from __future__ import annotations

import base64
import http.client
import json
import os
import re
import secrets
import ssl
import stat
import time
from pathlib import Path

try:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec, utils
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
except (ImportError, OSError):
    ec = None

# Exact HTTPS authority + provider path. No URL parser ambiguity, redirects or proxies.
_TARGET = re.compile(
    r'https://(?:[a-z0-9][a-z0-9-]{0,62}\.notify\.windows\.com/w/\?token=[a-zA-Z0-9%_~+.=/:-]{1,4096}|'
    r'(?:fcm\.googleapis\.com/(?:fcm/send|wp)/|web\.push\.apple\.com/|'
    r'updates\.push\.services\.mozilla\.com/wpush/v2/)[a-zA-Z0-9_-][a-zA-Z0-9_:.-]{0,2047})')
_CONTACT = re.compile(r'mailto:[A-Za-z0-9._+%-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+')
_INVALID = 'Neplatný odběr oznámení nebo nepodporovaná služba prohlížeče.'


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def _decode(value, length):
    if not isinstance(value, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}={0,2}', value):
        raise ValueError(_INVALID)
    raw = value.rstrip('=')
    data = base64.urlsafe_b64decode(raw + '=' * (-len(raw) % 4))
    if len(data) != length or _b64(data) != raw:
        raise ValueError(_INVALID)
    return data


def _public(key):
    return key.public_key().public_bytes(serialization.Encoding.X962,
                                         serialization.PublicFormat.UncompressedPoint)


def _load_key(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = folder / 'vapid.pem'
    if not file.exists():
        key = ec.generate_private_key(ec.SECP256R1())
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
        # Never overwrite an existing (including damaged) key or expose it via a public route.
        fd = os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_BINARY', 0), 0o600)
        with os.fdopen(fd, 'wb') as out:
            out.write(pem)
    attrs = file.lstat()
    if not stat.S_ISREG(attrs.st_mode) or attrs.st_nlink != 1 or attrs.st_size > 2048:
        raise ValueError
    if os.name == 'posix' and (attrs.st_mode & 0o077 or attrs.st_uid != os.geteuid()):
        raise ValueError
    key = serialization.load_pem_private_key(file.read_bytes(), password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        raise ValueError
    return key


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def _vapid(key, audience, contact):
    header = _b64(_json({'typ':'JWT', 'alg':'ES256'}))
    claims = _b64(_json({'aud':audience, 'exp':int(time.time()) + 3600, 'sub':contact}))
    unsigned = header + '.' + claims
    der = key.sign(unsigned.encode('ascii'), ec.ECDSA(hashes.SHA256()))
    r, s = utils.decode_dss_signature(der)
    return unsigned + '.' + _b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))


def _record(keys, payload):
    if not isinstance(payload, dict) or not all(isinstance(payload.get(k, ''), str)
                                             for k in ('title','body','tag')):
        raise ValueError
    message = {k:payload[k] for k in ('title','body','tag') if k in payload}
    if not message.get('title') or not message.get('body'):
        raise ValueError
    plain = _json(message)
    if len(plain) > 3993:  # Encrypted data including 86-byte header must fit in 4096 bytes.
        raise ValueError
    raw = _decode(keys['p256dh'], 65)
    receiver = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
    sender = ec.generate_private_key(ec.SECP256R1())  # Separate per-message ECDH key.
    public = _public(sender)
    secret = sender.exchange(ec.ECDH(), receiver)
    auth = _decode(keys['auth'], 16)
    ikm = HKDF(hashes.SHA256(), 32, auth, b'WebPush: info\x00' + raw + public).derive(secret)
    salt = secrets.token_bytes(16)
    cek = HKDF(hashes.SHA256(), 16, salt, b'Content-Encoding: aes128gcm\x00').derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b'Content-Encoding: nonce\x00').derive(ikm)
    # RFC 8188: a single final record, padded to a multiple of 128 bytes when possible.
    padded = (plain + b'\x02').ljust(min(3994, (len(plain)//128 + 1)*128), b'\x00')
    return (salt + (4096).to_bytes(4, 'big') + bytes([len(public)]) + public
            + AESGCM(cek).encrypt(nonce, padded, None))


class MobilePush:
    def __init__(self, private: Path, contact: str):
        self.public_key = ''
        self._key = None
        if not ec or not isinstance(contact, str) or len(contact)>261 or not _CONTACT.fullmatch(contact):
            return
        try:
            self._contact = contact
            self._key = _load_key(Path(private))
            self.public_key = _b64(_public(self._key))
        except Exception:
            # Missing/invalid credentials must not prevent the rest of the portal starting.
            self._key = None

    def validate(self, subscription: dict) -> dict:
        if not self.public_key:
            raise ValueError('Mobilní oznámení nejsou na serveru dostupná.')
        try:
            endpoint = subscription['endpoint']
            if not isinstance(endpoint, str) or not _TARGET.fullmatch(endpoint):
                raise ValueError
            keys = subscription['keys']
            point = _decode(keys['p256dh'], 65)
            if point[0] != 4:
                raise ValueError
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
            auth = _decode(keys['auth'], 16)
            return {'endpoint':endpoint, 'keys':{'p256dh':_b64(point), 'auth':_b64(auth)}}
        except (KeyError, TypeError, ValueError):
            raise ValueError(_INVALID) from None

    def send(self, subscription: dict, payload: dict) -> str:
        client = None
        try:
            sub = self.validate(subscription)
            host, path = sub['endpoint'][8:].split('/', 1)
            token = _vapid(self._key, 'https://' + host, self._contact)
            body = _record(sub['keys'], payload)
            headers = {'Authorization': 'vapid t=' + token + ', k=' + self.public_key,
                       'Content-Type':'application/octet-stream', 'Content-Encoding':'aes128gcm',
                       'TTL':'3600', 'Urgency':'high' if payload.get('tag','').startswith('team-') else 'normal'}
            client = http.client.HTTPSConnection(host, timeout=8, context=ssl.create_default_context())
            client.request('POST', '/' + path, body=body, headers=headers)
            code = client.getresponse().status
            if code in (200, 201, 202, 204):
                return 'ok'
            if code in (404, 410):
                return 'gone'
            if code in (408, 425, 429) or 500 <= code < 600:
                return 'retry'
            return 'failed'
        except ssl.SSLError:
            return 'failed'
        except (OSError, http.client.HTTPException):
            return 'retry'
        except Exception:
            return 'failed'
        finally:
            if client is not None:
                try:
                    client.close()
                except OSError:
                    pass
