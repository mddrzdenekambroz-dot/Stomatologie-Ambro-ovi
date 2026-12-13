"""Second check for the signed-in owner. No account credentials or clear PIN in the application."""
from pathlib import Path
import base64, hashlib, hmac, json, re


def derive(secret, salt, code):
    material = hmac.digest(secret, b'clinic:owner:v2\0'+code.encode('ascii'), 'sha256')
    return hashlib.pbkdf2_hmac('sha256', material, salt, 600_000, 32)


def verified(root, key_path, code, export=False):
    if not isinstance(code,str) or not re.fullmatch(r'[0-9]{3}', code):
        raise ValueError('Zadejte třímístný kód majitele.')
    try:
        secret = key_path.read_bytes()
        doc = json.loads((root/'ekonomika.enc').read_text('ascii'))
        if len(secret) != 32 or not hmac.compare_digest(hashlib.sha256(secret).hexdigest(), doc['kid']):
            raise OSError()
        salt = bytes.fromhex(doc['salt'])
        if len(salt) != 16:raise OSError()
    except (OSError,ValueError,TypeError,KeyError):
        raise ValueError('Chybí správný klíč k ekonomice. Na serveru kliniky vložte soubor ekonomika.key do složky soukrome podle návodu pro správce.') from None
    key=derive(secret, salt, code)
    if not hmac.compare_digest(doc['check'],hmac.digest(key,b'clinic:owner:verify:v2','sha256').hex()):
        return None
    if export:
        return secret
    return {'access':base64.b64encode(key).decode('ascii'), 'sealed':doc['sealed'], 'profile':doc['kid'][:32]}

