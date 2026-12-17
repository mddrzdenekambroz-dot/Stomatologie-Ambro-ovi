"""Synthetic, offline sitemap fixtures. The deployment catalog is never needed."""
from datetime import date
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import build_catalog as builder
import catalog


DAY = date(2026, 12, 17)


class CatalogTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / 'index'
        data = patch.object(catalog, 'DATA', self.output)
        data.start()
        self.addCleanup(data.stop)
        self.addCleanup(catalog._load.cache_clear)
        self.sitemap('medplus', [(f'brush-{i}', f'Kartáček {i}') for i in range(32, 0, -1)])
        self.sitemap('top', [('plik+42/', '  Špička\t &amp;\n držák ')])
        self.sitemap('dv', [('P0122BL1   ULL3/bur/', ''), ('P123/aliases/', 'Fräser')])

    def sitemap(self, shop, rows):
        root = ET.Element(builder.SITEMAP + 'urlset')
        for path, name in rows:
            row = ET.SubElement(root, builder.SITEMAP + 'url')
            ET.SubElement(row, builder.SITEMAP + 'loc').text = catalog.PREFIXES[shop] + path
            if name:
                image = ET.SubElement(row, builder.IMAGE + 'image')
                ET.SubElement(image, builder.IMAGE + 'loc').text = 'https://other.invalid/photo.jpg'
                ET.SubElement(image, builder.IMAGE + 'title').text = name
        file = self.root / builder.FILES[shop]
        file.parent.mkdir(parents=True, exist_ok=True)
        ET.ElementTree(root).write(file, encoding='utf-8')

    def build(self):
        with patch.object(builder, 'CHUNK_SIZE', 100):
            builder.build(self.root, self.output, DAY)

    def test_snapshot_and_pagination(self):
        self.build()
        data = catalog.search('')
        self.assertEqual(data['totals'], dict(medplus=32, top=1, dv=2))
        self.assertEqual((data['updated'], data['count'], data['pageSize']), ('2026-12-17', 35, 30))
        first = catalog.search('shop=medplus&labels=yes&q=kartacek')
        last = catalog.search('shop=medplus&page=2&q=KARTÁČEK')
        self.assertEqual((first['page'], first['count'], len(first['items'])), (1, 32, 30))
        self.assertEqual([x['name'] for x in first['items'] + last['items']],
                         [f'Kartáček {i}' for i in range(1, 33)])
        self.assertEqual(first['items'][0]['url'], 'https://www.medplus.cz/brush-1')
        self.assertEqual(catalog.search('page=3')['items'], [])
        self.assertEqual(catalog.search('labels=yes')['count'], 34)

    def test_names_ids_and_url_search(self):
        self.build()
        row, = catalog.search('labels=no')['items']
        self.assertEqual(row, dict(shop='dv', name='', ident='P0122BL1   ULL3',
                                   url='https://dentalversender.de/de/p/P0122BL1%20%20%20ULL3/bur/'))
        for term in (row['url'], 'ull3', 'bur', 'P0122BL1 ULL3', 'P0122BL1%20%20%20ULL3'):
            self.assertEqual(catalog.search(urlencode({'q': term}))['items'], [row])
        self.assertEqual(catalog.search('shop=top&labels=no')['count'], 0)
        self.assertEqual(catalog.search('q=fraser+p123')['count'], 1)
        self.assertEqual(catalog.search('q=drzak+SPICKA')['items'], [
            dict(shop='top', name='Špička & držák', ident='', url='https://www.topdentalcz.cz/plik+42/')])

    def test_unavailable_if_missing_or_incomplete(self):
        self.assertTrue(catalog.search('')['unavailable'])
        self.build()
        parts = sorted(self.output.iterdir())
        self.assertGreater(len(parts), 1)
        parts[-1].write_bytes(b'')
        self.assertTrue(catalog.search('')['unavailable'])

    def test_reject_invalid_filters(self):
        for query in ('shop=other', 'labels=ean', 'page=0', 'page=-1', 'page=1.5', 'q=%FF',
                      'page=1&page=2', 'export=yes', 'q=' + 'x' * 257):
            with self.subTest(query=query), self.assertRaises(ValueError):
                catalog.search(query)

    def test_reject_invalid_sources_without_replacing_saved_index(self):
        self.build()
        for url in ('https://www.medplus.cz@other.invalid/brush/', 'https://www.medplus.cz/../',
                    'https://www.medplus.cz/brush/?action=add', 'https://www.medplus.cz/a%2Fb/'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                builder.product_path('medplus', url)
        for rows in ([], [('brush/', 'A'), ('brush/', 'B')], [('../', 'Wrong')]):
            self.sitemap('medplus', rows)
            with self.assertRaises(ValueError):
                self.build()
        self.assertEqual(catalog.search('')['count'], 35)


if __name__ == '__main__':
    unittest.main()
