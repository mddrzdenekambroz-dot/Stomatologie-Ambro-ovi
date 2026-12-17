"""Read public product metadata from supported suppliers. No accounts or orders."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser
import http.client
import json
import re
import ssl
import time
from urllib.parse import parse_qsl, urlsplit
from urllib.request import build_opener, HTTPSHandler, HTTPRedirectHandler, Request
from urllib.error import HTTPError

from shared_ops import valid_ean


_HOST = {'medplus': 'www.medplus.cz', 'dv': 'dentalversender.de',
         'top': 'www.topdentalcz.cz', 'edenta': 'edenta.eu'}
SEARCH_LINKS = {
    'medplus': 'https://www.medplus.cz/hledani?q={ean}',
    'dv': 'https://dentalversender.de/de/search?q={ean}',
    'top': 'https://www.topdentalcz.cz/nalezene-produkty/{ean}/',
    'edenta': 'https://edenta.eu/search-result?search_query={ean}',
}
_SLUG = r'[a-z0-9][a-z0-9_-]{1,253}'
# TOPDENTAL includes decimals, abbreviations and a numeric suffix in slugs.
# A dot cannot start a segment, repeat or introduce a file extension.
_TOP_SLUG = r'[a-z0-9](?:[a-z0-9_-]|\.(?=[0-9-]|[a-z]{1,6}-|/?$)){1,253}(?:\+[0-9]{1,8})?'
# Dentalversender publishes several product ID formats, including padded
# model codes. Only the space escape is allowed, and only inside such a code.
_DV_ID = (r'(?:P[0-9]{3,18}|T[0-9]{5}|group[0-9]{12,14}|'
          r'P[0-9]{4,5}[A-Z]{1,2}[0-9]?(?:%20){3,4}[A-Z][A-Z0-9]{1,5})')
_ROUTES = {
    'medplus': re.compile('/'+_SLUG+'/?'),
    'top': re.compile('/'+_TOP_SLUG+'/?'),
    'dv': re.compile('/de/p/'+_DV_ID+r'/[a-zA-Z0-9][a-zA-Z0-9_-]{0,253}/?'),
    'edenta': re.compile(r'/(?:[a-z]{2}/)?'+_SLUG+'/'+_SLUG+'/?'),
}
_BAD_URL = 'Vložte přímou adresu výrobku z vybraného e-shopu.'
_MISSING = 'Veřejnou cenu nelze spolehlivě ověřit. Zkontrolujte výrobek v e-shopu.'
_MAX_BYTES = 1_500_000
_TIMEOUT = 8
_GTINS = ('gtin', 'gtin8', 'gtin12', 'gtin13', 'gtin14', 'ean')


def canonical(shop, url):
    """Rebuild the URL from a fixed host, one product slug and optional item id."""
    if type(shop) is not str or shop not in _HOST or type(url) is not str or len(url) > 1600:
        raise ValueError(_BAD_URL)
    url = url.strip(' ')
    if not url or not url.isascii() or not url.isprintable() or '\\' in url:
        raise ValueError(_BAD_URL)
    try:
        parts = urlsplit(url if '://' in url else 'https://' + url)
        params = parse_qsl(parts.query, keep_blank_values=True, max_num_fields=24)
    except ValueError:
        raise ValueError(_BAD_URL) from None
    host = _HOST[shop]
    root = host.removeprefix('www.')
    if ' ' in url and (shop != 'dv' or url.count(' ') != parts.path.count(' ')):
        raise ValueError(_BAD_URL)
    path = parts.path.replace(' ', '%20')
    if (parts.scheme not in ('http', 'https') or parts.netloc.lower() not in (root, 'www.'+root)
            or not _ROUTES[shop].fullmatch(path)):
        raise ValueError(_BAD_URL)
    query = ''
    for key, value in params:
        if key.startswith('utm_') or key in ('gclid', 'fbclid', 'msclkid', '_gl'):
            continue
        if (shop == 'dv' and key == 'itemId' and not query
                and re.fullmatch('[0-9]{1,18}',value)):
            query = '?itemId=' + value
        else:
            raise ValueError(_BAD_URL)
    return 'https://' + host + path.rstrip('/') + ('' if shop=='edenta' else '/') + query


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _download(shop, url):
    return _fetch(canonical(shop, url))


def _fetch(url):
    """Only called with canonical product URLs or fixed numeric search URLs."""
    # A fresh opener has no cookies, sign-in or automatic redirects.
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    client = build_opener(_NoRedirect(), HTTPSHandler(context=context))
    request = Request(url, headers={'Accept':'text/html', 'Accept-Encoding':'identity',
                                    'User-Agent':'ClinicStock/1.0 (public product prices)'})
    try:
        deadline = time.monotonic() + _TIMEOUT
        with client.open(request,timeout=_TIMEOUT) as response:
            if response.status != 200:
                raise ValueError('E-shop nevrátil stránku výrobku. Ověřte přímý odkaz a dostupnost bez přihlášení.')
            if (response.getheader('Content-Type','').split(';')[0].strip().lower() != 'text/html'
                    or response.getheader('Content-Encoding','identity').lower() != 'identity'
                    or (response.length is not None and response.length > _MAX_BYTES)):
                raise ValueError(_MISSING)
            raw = bytearray()
            while len(raw) <= _MAX_BYTES:
                if time.monotonic() > deadline:
                    raise TimeoutError
                chunk = response.read1(min(_MAX_BYTES + 1 - len(raw), 65536))
                if not chunk:
                    break
                raw.extend(chunk)
            if len(raw) > _MAX_BYTES or response.length:
                raise ValueError(_MISSING)
            return raw.decode('utf-8-sig')
    except HTTPError as exc:
        exc.close()
        raise ValueError('E-shop neumožnil přímé načtení. Otevřete odkaz a ověřte cenu ručně.') from None
    except (OSError, http.client.HTTPException, UnicodeError):
        raise ValueError('E-shop neodpověděl správně. Zkuste ověření ceny později.') from None


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields = {}
        self.capture = None

    def _add(self, key, value):
        if value:
            self.fields.setdefault(key, []).append(value)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        prop = (attrs.get('itemprop') or '').lower()
        if tag == 'script' and attrs.get('type') == 'application/ld+json':
            self.capture = (tag, 'ld', [])
        elif tag == 'meta' and (attrs.get('property') or attrs.get('name')) in ('og:description','description'):
            self._add('description', attrs.get('content'))
        elif tag == 'link' and attrs.get('rel')=='canonical':
            self._add('canonical', attrs.get('href'))
        elif tag == 'link' and attrs.get('rel')=='alternate' and attrs.get('hreflang')=='cs':
            self._add('cs',attrs.get('href'))
        elif prop == 'availability':
            self._add('availability', attrs.get('href') or attrs.get('content'))
        elif prop in ('price','pricecurrency','name',*_GTINS):
            if attrs.get('content') is not None:
                self._add(prop, attrs['content'])
            elif tag not in ('meta','link'):
                self.capture = (tag, prop, [])
        elif 'js-product-price-note' in (attrs.get('class') or '').split():
            self.capture = (tag, 'vat', [])

    def handle_data(self, data):
        if self.capture:
            self.capture[2].append(data)

    def handle_endtag(self, tag):
        if self.capture and self.capture[0] == tag:
            _, field, text = self.capture
            self.capture = None
            self._add(field, ''.join(text).strip())


def _one(values):
    unique = set(values)
    if len(unique) != 1:
        raise ValueError(_MISSING)
    return unique.pop()


def _price(value, descriptions=()):
    if type(value) not in (int, float, str):
        raise ValueError(_MISSING)
    raw = str(value).strip()
    if re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{3}){1,2}\.[0-9]{2}', raw):
        # Some supplier JSON uses a dot as BOTH group and decimal separator.
        # Require the identical German price independently in the page metadata.
        group, fraction = raw.rsplit('.',1)
        display = group + ',' + fraction
        pattern = r'(?<![0-9.,])' + re.escape(display) + r'\s*(?:€|EUR)'
        if not any(re.search(pattern, s) for s in descriptions):
            raise ValueError(_MISSING)
        raw = group.replace('.', '') + '.' + fraction
    if re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{3}){1,2},[0-9]{2}', raw):
        raw = raw.replace('.', '')
    if not re.fullmatch(r'[0-9]{1,8}(?:[.,][0-9]{1,2})?', raw):
        raise ValueError(_MISSING)
    price = float(raw.replace(',', '.'))
    if price <= 0:
        raise ValueError(_MISSING)
    return price


def _structured(shop, fields, url, codes, availability):
    products = []
    for script in fields.get('ld', ()):
        doc = json.loads(script)
        nodes = doc if type(doc) is list else [doc]
        products.extend(n for n in nodes if type(n) is dict and n.get('@type') == 'Product')
    if len(products) != 1:
        raise ValueError(_MISSING)
    product = products[0]
    offers = product.get('offers')
    if type(offers) is dict:
        offers = [offers]
    if type(offers) is not list or len(offers) != 1 or type(offers[0]) is not dict:
        raise ValueError(_MISSING)
    offer = offers[0]
    currencies = {'dv':('EUR',), 'edenta':('PLN','CZK','EUR'), 'top':('CZK',)}
    currency = offer.get('priceCurrency')
    if offer.get('@type')!='Offer' or currency not in currencies[shop]:
        raise ValueError(_MISSING)
    if offer.get('availability'):
        availability.append(offer['availability'])
    if offer.get('url'):
        _same_product(shop, url, offer['url'])
    requested = urlsplit(url).query.removeprefix('itemId=')
    if requested and str(product.get('sku')) != requested:
        raise ValueError('Nesouhlasí varianta výrobku. Zkontrolujte odkaz v e-shopu.')
    for obj in (product, offer, offer.get('itemOffered')):
        if type(obj) is dict:
            codes.extend(str(obj[key]) for key in _GTINS if obj.get(key) not in (None, ''))
    descriptions = fields.get('description', ()) if shop == 'dv' else ()
    price = _price(offer.get('price'), descriptions)
    if shop == 'dv':
        lower_bound = any(re.search(r'\bab\s+[0-9]', s, re.I) for s in descriptions)
        note = 'Orientační cena „od“ bez DPH.' if lower_bound else 'Orientační cena bez DPH.'
    else:
        note = 'Může jít o cenu „od“. Ověřte zahrnutí DPH.'
    return product.get('name'), price, currency, note


def _same_product(shop, url, declared):
    other = canonical(shop, declared)
    if url.partition('?')[0] != other.partition('?')[0]:
        raise ValueError('Odkaz a údaje e-shopu neodpovídají stejnému výrobku.')
    if '?' in other and '?' in url and other != url:
        raise ValueError('Odkaz a údaje e-shopu neodpovídají stejné variantě.')


def _extract(shop, url, ean, html, *, automatic=False):
    page = _Page()
    page.feed(html)
    page.close()
    fields = page.fields
    canonical_links = fields.get('canonical', fields.get('cs', ()) if shop=='medplus' else ())
    for link in canonical_links:
        _same_product(shop, url, link)
    codes = [v for k in _GTINS for v in fields.get(k, ())]
    availability = list(fields.get('availability', ()))
    if shop != 'medplus':
        product_codes, product_stock = [], []
        name, price, currency, note = _structured(shop, fields, url, product_codes, product_stock)
        # A related item elsewhere in the HTML may also expose an EAN or stock
        # status. The selected JSON-LD product/offer must provide both itself.
        if automatic and (not product_codes or not product_stock):
            raise ValueError(_MISSING)
        codes.extend(product_codes)
        availability.extend(product_stock)
    else:
        name = _one(fields.get('name', ()))
        currency = _one(fields.get('pricecurrency', ()))
        if currency != 'CZK':
            raise ValueError(_MISSING)
        price = _price(_one(fields.get('price', ())))
        vat = ' '.join(fields.get('vat', ())).strip().lower()
        note = {'s dph':'Cena s DPH.', 'bez dph':'Cena bez DPH.'}.get(vat, 'Ověřte zahrnutí DPH.')
    if type(name) is not str:
        raise ValueError(_MISSING)
    name = ' '.join(name.split())
    if not name or len(name)>240 or not name.isprintable() or '<' in name or '>' in name:
        raise ValueError(_MISSING)
    source = _one(codes) if codes else ''
    if source and not valid_ean(source):
        raise ValueError('E-shop neposkytl platný kód EAN-8 nebo EAN-13. Ověřte výrobek ručně.')
    if ean and source and ean != source:
        raise ValueError('EAN v e-shopu nesouhlasí se skladovou položkou. Zkontrolujte výrobek i balení.')
    if automatic and (not source or not availability or any(
            state not in ('https://schema.org/InStock', 'http://schema.org/InStock', 'InStock')
            for state in availability)):
        raise ValueError(_MISSING)
    if not source:
        note += ' Shodu EAN nelze ověřit.'
    elif not ean:
        note += ' Porovnejte EAN s obalem.'
    note += ' Zkontrolujte variantu a počet kusů v balení.'
    return dict(name=name, price=price, currency=currency, ean=source, url=url, note=note,
                checked=datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z'))


def quote(shop, url, ean=''):
    url = canonical(shop, url)
    if ean != '' and not valid_ean(ean):
        raise ValueError('Zkontrolujte kód EAN-8 nebo EAN-13 u skladové položky.')
    try:
        return _extract(shop, url, ean, _download(shop, url))
    except (json.JSONDecodeError, RecursionError, OverflowError, AssertionError, UnicodeError):
        raise ValueError(_MISSING) from None


def search_links(ean):
    if not valid_ean(ean):
        raise ValueError('Zkontrolujte kód EAN-8 nebo EAN-13 u skladové položky.')
    return {shop: template.format(ean=ean) for shop, template in SEARCH_LINKS.items()}


class _SearchResults(HTMLParser):
    """Read only product links. A search result is never itself a trusted quote."""
    def __init__(self, shop):
        super().__init__()
        self.shop = shop
        self.product_heading = False
        self.nuxt = False
        self.url = None

    def candidate(self, href):
        if self.url or not href:
            return
        if href.startswith('/') and not href.startswith('//'):
            href = 'https://' + _HOST[self.shop] + href
        try:
            self.url = canonical(self.shop, href)
        except ValueError:
            pass

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get('class') or '').split()
        if tag == 'h3':
            self.product_heading = 'product-name' in classes
        if tag == 'script' and self.shop == 'dv':
            self.nuxt = attrs.get('type') == 'application/json' and attrs.get('id') == '__NUXT_DATA__'
        if tag == 'a' and (
                (self.shop == 'medplus' and 'list-products__item__title' in classes)
                or (self.shop == 'edenta' and 'product-miniature__title' in classes)
                or (self.shop == 'top' and self.product_heading)
                or self.shop == 'dv'):
            self.candidate(attrs.get('href'))

    def handle_endtag(self, tag):
        if tag == 'h3':
            self.product_heading = False
        if tag == 'script':
            self.nuxt = False

    def handle_data(self, data):
        # Dentalversender renders its variant links in a flat Nuxt JSON array.
        if self.nuxt and not self.url:
            links = json.loads(data)
            if isinstance(links, list):
                for value in links:
                    if isinstance(value, str) and value.startswith('/de/p/') and '?itemId=' in value:
                        self.candidate(value)
                        if self.url:
                            break


def _find_product(shop, link, ean):
    # At most one search and one product request per supplier. Reject partial
    # or unverified matches even if there is only one item in the results.
    try:
        page = _SearchResults(shop)
        page.feed(_fetch(link))
        page.close()
        if page.url:
            html = _download(shop, page.url)
            return dict(shop=shop, **_extract(shop, page.url, ean, html, automatic=True))
    except (ValueError, RecursionError, OverflowError, AssertionError):
        # Search links stay available even when a supplier's markup changes.
        pass
    return None


def lookup(ean):
    links = search_links(ean)
    with ThreadPoolExecutor(max_workers=len(links)) as pool:
        jobs = [pool.submit(_find_product, shop, link, ean) for shop, link in links.items()]
        offers = [offer for job in jobs if (offer := job.result())]
    return {'offers': offers, 'links': links}
