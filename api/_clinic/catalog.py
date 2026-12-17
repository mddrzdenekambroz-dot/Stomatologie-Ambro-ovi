"""Read-only, paginated access to the private supplier index built by tools/build_catalog.py."""
from datetime import date
from functools import lru_cache
from pathlib import Path
import re
import unicodedata
from urllib.parse import parse_qs, unquote
import zlib


DATA = Path(__file__).resolve().parent / 'catalog_data'
PREFIXES = {
    'medplus': 'https://www.medplus.cz/',
    'top': 'https://www.topdentalcz.cz/',
    'dv': 'https://dentalversender.de/de/p/',
}
PAGE_SIZE = 30


def fold(text):
    """Make accents, case and separator characters optional in searches."""
    plain = unicodedata.normalize('NFKD', text.casefold()).encode('ascii', 'ignore').decode()
    return re.sub('[^a-z0-9]+', ' ', plain).strip()


@lru_cache(maxsize=1)
def _load(directory):
    # One immutable snapshot per worker. The builder already sorted the rows.
    parts = sorted(directory.glob('catalog.zlib.[0-9][0-9][0-9]'))
    if not parts:
        raise FileNotFoundError
    data = b''.join(path.read_bytes() for path in parts)
    lines = iter(zlib.decompress(data).splitlines())
    updated = date.fromisoformat(next(lines, b'').decode('ascii')).isoformat()
    totals = dict.fromkeys(PREFIXES, 0)
    rows = []
    for line in lines:
        shop, path, title = line.decode().split('\t')
        # A match may span punctuation but not the boundary between title and URL.
        keywords = fold(title).replace(' ', '') + ' ' + fold(unquote(path)).replace(' ', '')
        rows.append((shop, path, title, keywords))
        totals[shop] += 1
    return updated, totals, rows


def _filters(query):
    invalid = 'Neplatný filtr katalogu.'
    try:
        params = parse_qs(query, keep_blank_values=True, max_num_fields=4, errors='strict')
    except ValueError:
        raise ValueError(invalid) from None
    if set(params) - {'shop', 'q', 'labels', 'page'} or any(len(v) != 1 for v in params.values()):
        raise ValueError(invalid)
    shop = params.get('shop', [''])[0]
    labels = params.get('labels', [''])[0]
    page = params.get('page', ['1'])[0]
    q = params.get('q', [''])[0].strip()
    if (shop not in ('', *PREFIXES) or labels not in ('', 'yes', 'no')
            or not re.fullmatch('[1-9][0-9]{0,4}', page) or len(q) > 256):
        raise ValueError(invalid)
    # A complete pasted URL identifies one page. For normal text, match only
    # titles and product paths so that "med" cannot match the entire Medplus shop.
    if q.startswith('https://'):
        return shop, labels, int(page), (), q.replace(' ', '%20')
    terms = [fold(unquote(word)).replace(' ', '') for word in q.split()]
    terms = tuple(dict.fromkeys(t for t in terms if t))
    if len(terms) > 32 or (q and not terms):
        raise ValueError(invalid)
    return shop, labels, int(page), terms, ''


def search(raw_query):
    """Called after the portal verifies administrator access. No supplier requests."""
    shop, labels, page, terms, url = _filters(raw_query)
    result = dict(items=[], count=0, page=page, pageSize=PAGE_SIZE,
                  updated='', totals=dict.fromkeys(PREFIXES, 0))
    try:
        updated, totals, rows = _load(DATA)
    except (OSError, zlib.error, ValueError, KeyError):
        return dict(result, unavailable=True)
    result.update(updated=updated, totals=totals.copy())
    start = (page - 1) * PAGE_SIZE
    count = 0
    for key, path, title, keywords in rows:
        if shop and key != shop:
            continue
        if labels and bool(title) != (labels == 'yes'):
            continue
        if url and PREFIXES[key] + path != url:
            continue
        if terms and not all(term in keywords for term in terms):
            continue
        if start <= count < start + PAGE_SIZE:
            ident = unquote(path.split('/', 1)[0]) if key == 'dv' else ''
            result['items'].append(dict(shop=key, name=title, ident=ident, url=PREFIXES[key] + path))
        count += 1
    result['count'] = count
    return result
