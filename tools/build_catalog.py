"""Build the private clinic index from three previously downloaded XML sitemaps.

Run python tools/build_catalog.py INPUT_DIRECTORY [--updated YYYY-MM-DD].
Use the following relative input paths, keeping the files outside the repository.

cz/med-products.xml   https://www.medplus.cz/content/sitemaps/domain_1_sitemap_image.products.xml
cz/top-images.xml     https://www.topdentalcz.cz/sitemap-image.xml
intl/dv-product.xml   https://dentalversender.de/de/sitemap/product/?index=2

The tool makes no network requests. Include the generated catalog_data/ directory
only in the private deployment, then restart the workers to pick up the snapshot.
"""
import argparse
from datetime import date, datetime, timezone
import html
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api' / '_clinic'))
import catalog
import prices


FILES = {'medplus': 'cz/med-products.xml', 'top': 'cz/top-images.xml', 'dv': 'intl/dv-product.xml'}
CHUNK_SIZE = 230_000
SITEMAP = '{http://www.sitemaps.org/schemas/sitemap/0.9}'
IMAGE = '{http://www.google.com/schemas/sitemap-image/1.1}'


def product_path(shop, url):
    """Keep only supplier product paths, preserving the published trailing slash."""
    prefix = catalog.PREFIXES[shop]
    if not url.startswith(prefix) or '?' in url or '#' in url:
        raise ValueError(f'{shop}: neplatná adresa produktu.')
    # Apply the same product and ID rules as the existing supplier quote tool.
    path = prices.canonical(shop, url)[len(prefix):]
    return path if url.endswith('/') else path.rstrip('/')


def products(shop, file):
    root = ET.parse(file).getroot()
    if root.tag != SITEMAP + 'urlset' or not len(root):
        raise ValueError(f'{shop}: prázdná nebo neplatná mapa webu.')
    seen = set()
    for node in root:
        path = product_path(shop, node.findtext(SITEMAP + 'loc') or '')
        if path in seen:
            raise ValueError(f'{shop}: duplicitní adresa produktu.')
        seen.add(path)
        raw = node.findtext(IMAGE + 'image/' + IMAGE + 'title') or ''
        title = ' '.join(html.unescape(raw).split())
        yield shop, path, title


def sort_key(row):
    shop, path, title = row
    text = catalog.fold(title or path.rstrip('/').split('/')[-1])
    parts = re.split('([0-9]+)', text)
    return tuple(int(v) if i % 2 else v for i, v in enumerate(parts)), shop, path


def build(source, output, updated):
    rows = []
    totals = {}
    for shop, filename in FILES.items():
        before = len(rows)
        rows.extend(products(shop, source / filename))
        totals[shop] = len(rows) - before
    rows.sort(key=sort_key)
    # Header with the snapshot date, then TSV rows. Titles have normalized
    # whitespace, and paths are URL-quoted. No images, offers or clinic data.
    lines = ''.join(f'{shop}\t{path}\t{title}\n' for shop, path, title in rows)
    data = zlib.compress((updated.isoformat() + '\n' + lines).encode(), level=9)
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as temp:
        staging = Path(temp)
        for i, start in enumerate(range(0, len(data), CHUNK_SIZE)):
            (staging / f'catalog.zlib.{i:03d}').write_bytes(data[start:start + CHUNK_SIZE])
        old = set(output.glob('catalog.zlib.[0-9][0-9][0-9]'))
        for part in staging.iterdir():
            target = output / part.name
            part.replace(target)
            old.discard(target)
        for stale in old:
            stale.unlink()
    return totals


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('source', type=Path)
    parser.add_argument('--updated', type=date.fromisoformat, default=datetime.now(timezone.utc).date())
    args = parser.parse_args()
    print(build(args.source, catalog.DATA, args.updated))
