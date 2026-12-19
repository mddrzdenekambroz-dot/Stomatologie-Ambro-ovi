"""Private incident photos. Caller checks access to the parent incident."""
import base64
import binascii
from io import BytesIO

from collaboration import Rejected, check, number

PREFIX = 'data:image/jpeg;base64,'
INPUT_LIMIT = 40 * 1024
MAX_SIDE = 960
STORAGE_LIMIT = 3 * 1024 * 1024
INVALID = 'Fotku se nepodařilo načíst. Vyberte jinou fotografii.'


def _clean(value):
    check(type(value) is str and value.startswith(PREFIX)
          and len(value) <= len(PREFIX) + 4*((INPUT_LIMIT+2)//3), INVALID)
    try:
        from PIL import Image
    except ImportError:
        raise Rejected(503, 'Zpracování fotek je nedostupné. Uložte záznam bez fotky.') from None
    try:
        raw = base64.b64decode(value[len(PREFIX):], validate=True)
        check(len(raw) <= INPUT_LIMIT, INVALID)
        with Image.open(BytesIO(raw), formats=('JPEG',)) as original:
            check(max(original.size) <= MAX_SIDE and original.mode in ('L', 'RGB'), INVALID)
            # Always encode clean pixels again. Never retain camera metadata or source bytes.
            clean = original.convert('RGB')
            clean.info.clear()
            for quality in (78, 62, 45, 28):
                out = BytesIO()
                clean.save(out, format='JPEG', optimize=True, quality=quality)
                if out.tell() <= 36 * 1024:
                    return out.getvalue()
    except (ValueError, OSError, SyntaxError, binascii.Error, Image.DecompressionBombError):
        raise Rejected(400, INVALID) from None
    raise Rejected(400, 'Fotka je příliš velká. Vyberte menší snímek.')


def _ensure(db):
    db.execute('CREATE TABLE IF NOT EXISTS ops_photo (incident INTEGER PRIMARY KEY, jpeg BLOB NOT NULL)')


def store(c, record_id, data_url):
    number(record_id)
    jpeg = _clean(data_url)
    _ensure(c.db)
    used = c.db.execute('SELECT COALESCE(SUM(length(jpeg)),0) FROM ops_photo').fetchone()[0]
    check(used + len(jpeg) <= STORAGE_LIMIT,
          'Úložiště fotek je plné. Odeberte starší fotky nebo uložte záznam bez fotky.', 409)
    added = c.db.execute('INSERT OR IGNORE INTO ops_photo VALUES(?,?)', (record_id, jpeg))
    check(added.rowcount == 1, 'Záznam již obsahuje fotografii.', 409)


def read(c, record_id):
    _ensure(c.db)
    row = c.db.execute('SELECT jpeg FROM ops_photo WHERE incident=?', (number(record_id),)).fetchone()
    check(row is not None, 'Fotka není dostupná.', 404)
    return row[0]


def remove(c, record_id):
    _ensure(c.db)
    c.db.execute('DELETE FROM ops_photo WHERE incident=?', (number(record_id),))
