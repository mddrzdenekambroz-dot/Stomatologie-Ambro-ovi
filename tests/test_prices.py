"""Offline tests for public EAN search. No vendor accounts or HTTP requests."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api' / '_clinic'))
import prices


EAN = '7612412427493'
MED = 'https://www.medplus.cz/kartacky/'
RESULTS = '<a class="list-products__item__title" href="/kartacky/">Kartáčky</a>'


def med_product(ean=EAN, availability='InStock'):
    return f"""
        <link rel="canonical" href="{MED}">
        <h1 itemprop="name">Kartáčky, 8 ks</h1>
        <span itemprop="gtin13">{ean}</span>
        <meta itemprop="priceCurrency" content="CZK">
        <meta itemprop="price" content="229.00">
        <link itemprop="availability" href="http://schema.org/{availability}">
    """


def structured(currency, status='InStock', sku='123'):
    item = {'@type': 'Product', 'gtin13': EAN, 'name': 'Kartáčky', 'sku': sku,
            'offers': {'@type': 'Offer', 'price': '9.99', 'priceCurrency': currency,
                       'availability': 'https://schema.org/' + status}}
    return '<script type="application/ld+json">' + json.dumps(item) + '</script>'


class ProductLookupTest(unittest.TestCase):
    def test_supplier_catalog_product_urls(self):
        examples = {
            'top': ('www.topdentalcz.cz/air-flow-3.0-plus/',
                    'www.topdentalcz.cz/flow-it-alc+2948/',
                    'www.topdentalcz.cz/pagasling-sterilny-tampon-no.-3./',
                    'www.topdentalcz.cz/cc-premium-v.eu-udg/'),
            'dv': ('dentalversender.de/de/p/T11100/renfert-hotty/',
                   'dentalversender.de/de/p/group5512656540794/hydro-c/',
                   'dentalversender.de/de/p/P0122BL1   ULL3/sr-ortholingual-s-dcl-sz/',
                   'dentalversender.de/de/p/P0404A1%20%20%20%20OS36/veracia-sa-sz/'),
        }
        for shop, entries in examples.items():
            for entry in entries:
                with self.subTest(entry=entry):
                    expected = 'https://' + entry.replace(' ', '%20')
                    self.assertEqual(prices.canonical(shop, entry), expected)
                    self.assertEqual(prices.canonical(shop, expected), expected)

    def test_catalog_urls_stay_scoped_to_products(self):
        bad = {
            'top': ('../', 'a../', 'a..0/', 'a.2/../b/', 'index.php/', 'foo+name/',
                    'foo+123/extra/', 'foo%2E5/', 'foo%2Fbar/', 'foo+123/?cart=1'),
            'medplus': ('foo+123/', 'foo.5/'),
            'dv': ('de/p/../item/', 'de/p/%2e%2e/item/', 'de/p/T11100/../item/',
                   'de/p/group5512656540794/item?itemId=2A', 'de/p/T11100/item%20name/',
                   'de/p/P0122BL1%20%2F%20ULL3/item/', 'de/p/P0122BL1%2520%20%20ULL3/item/',
                   'de/p/P0122BL1%20%00%20ULL3/item/', 'de/p/P0122BL1    ULL3/te st/',
                   'de/p/T11100/item/?utm_source=a b', 'de/p/T11100/item/?itemId=1%202'),
        }
        with patch.object(prices, '_fetch') as fetch:
            for shop, paths in bad.items():
                for path in paths:
                    with self.subTest(shop=shop, path=path), self.assertRaises(ValueError):
                        prices.quote(shop, 'https://' + prices._HOST[shop] + '/' + path)
            fetch.assert_not_called()

    def test_only_valid_codes_are_sent(self):
        with patch.object(prices, '_fetch') as fetch:
            for value in (None, '', ['12345678'], 12345678, '00000000', '7612412427494',
                          '7612412427493&x=3', '7612412427493 ', '７６１２４１２４２７４９３'):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    prices.lookup(value)
            fetch.assert_not_called()
        self.assertEqual(prices.search_links('01234565')['medplus'],
                         'https://www.medplus.cz/hledani?q=01234565')

    def test_each_store_returns_at_most_one_verified_offer(self):
        links = prices.search_links(EAN)
        store = {
            links['medplus']: RESULTS + RESULTS.replace('kartacky', 'dalsi'),
            MED: med_product(),
            links['top']: '<h3 class="product-name"><a href="/produkt/"></a></h3>',
            'https://www.topdentalcz.cz/produkt/': structured('CZK'),
            links['edenta']: '<a class="product-miniature__title" href="/endo/hyflex"></a>',
            'https://edenta.eu/endo/hyflex': structured('PLN'),
            links['dv']: '<script type="application/json" id="__NUXT_DATA__">'
                         '["/de/p/P703/produkt/?itemId=123"]</script>',
            'https://dentalversender.de/de/p/P703/produkt/?itemId=123': structured('EUR'),
        }
        with patch.object(prices, '_fetch', side_effect=store.__getitem__) as fetch:
            result = prices.lookup(EAN)
        self.assertCountEqual([c.args[0] for c in fetch.call_args_list], store.keys())
        self.assertEqual(result['links'], links)
        self.assertEqual({q['shop']: q['currency'] for q in result['offers']},
                         {'medplus': 'CZK', 'top': 'CZK', 'edenta': 'PLN', 'dv': 'EUR'})
        self.assertTrue(all(q['ean'] == EAN for q in result['offers']))

    def test_no_guessing_from_result_or_price(self):
        link = prices.search_links(EAN)['medplus']
        for html in (med_product(''), med_product('4006381333931'), med_product('bad'),
                     med_product(availability='OutOfStock'), med_product(availability=''),
                     med_product().replace('itemprop="availability"', ''),
                     med_product() + '<span itemprop="gtin13">4006381333931</span>',
                     med_product().replace(MED, MED + 'wrong/')):
            with self.subTest(html=html), patch.object(prices, '_fetch', side_effect=[RESULTS, html]):
                self.assertIsNone(prices._find_product('medplus', link, EAN))
        # A manually supplied direct link may still return a price with a warning.
        with patch.object(prices, '_fetch', return_value=med_product('')):
            self.assertIn('Shodu EAN nelze ověřit', prices.quote('medplus', MED, EAN)['note'])

    def test_variant_and_stock(self):
        link = prices.search_links(EAN)['dv']
        result = '<a href="/de/p/P703/produkt/?itemId=123">Product</a>'
        unrelated = (f'<meta itemprop="gtin13" content="{EAN}">'
                     '<link itemprop="availability" href="https://schema.org/InStock">')
        for html in (structured('EUR', sku='124'), structured('EUR', status='SoldOut'),
                     structured('EUR', status='PreOrder'), structured('CZK'),
                     unrelated + structured('EUR').replace('gtin13', 'skuAlias'),
                     unrelated + structured('EUR').replace('availability', 'stock')):
            with self.subTest(html=html), patch.object(prices, '_fetch', side_effect=[result, html]):
                self.assertIsNone(prices._find_product('dv', link, EAN))

    def test_off_site_and_non_product_links_are_not_requested(self):
        link = prices.search_links(EAN)['medplus']
        for href in ('https://other.invalid/example/', '//other.invalid/example/', '/cart/addProduct/',
                     'https://www.medplus.cz/fake/?add=1', 'https://www.medplus.cz@other.invalid/kartacky/'):
            with self.subTest(href=href), patch.object(prices, '_fetch',
                    return_value=RESULTS.replace('/kartacky/', href)) as fetch:
                self.assertIsNone(prices._find_product('medplus', link, EAN))
                fetch.assert_called_once_with(link)

    def test_other_shops_still_work_after_a_redirect_or_bad_markup(self):
        links = prices.search_links(EAN)
        def fake(url):
            if url == links['dv']:
                return '<script type="application/json" id="__NUXT_DATA__">bad</script>'
            if url == links['medplus']:
                return RESULTS
            if url == MED:
                return med_product()
            raise ValueError('Nedostupné')
        with patch.object(prices, '_fetch', side_effect=fake):
            self.assertEqual([q['shop'] for q in prices.lookup(EAN)['offers']], ['medplus'])
        with patch.object(prices, 'build_opener') as opener:
            opener.return_value.open.side_effect = HTTPError(MED, 302, 'Moved', {}, None)
            self.assertIsNone(prices._find_product('medplus', links['medplus'], EAN))
            self.assertIsInstance(opener.call_args.args[0], prices._NoRedirect)
            opener.return_value.open.assert_called_once()


if __name__ == '__main__':
    unittest.main()
