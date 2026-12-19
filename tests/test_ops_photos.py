"""Synthetic in-memory photo fixtures. No employee or patient data."""
import base64
from io import BytesIO
from pathlib import Path
import shutil
import sqlite3
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1] / 'api' / '_clinic'
sys.path.insert(0, str(ROOT))
import ops_photos as photos


def fixture(size=(80, 60), kind='JPEG'):
    buf = BytesIO()
    tags = Image.Exif()
    tags[270] = 'test-private-camera-metadata'
    Image.new('RGB', size, 'tan').save(buf, kind, exif=tags)
    return photos.PREFIX + base64.b64encode(buf.getvalue()).decode('ascii')


class PhotoTest(unittest.TestCase):
    def setUp(self):
        self.ctx = SimpleNamespace(db=sqlite3.connect(':memory:'))
        self.addCleanup(self.ctx.db.close)

    def test_metadata_removal_and_key_isolation(self):
        photos.store(self.ctx, 1, fixture())
        data = photos.read(self.ctx, 1)
        self.assertNotIn(b'test-private-camera-metadata', data)
        with Image.open(BytesIO(data)) as decoded:
            self.assertEqual((decoded.format, decoded.size), ('JPEG', (80, 60)))
            self.assertFalse(decoded.getexif())
        with self.assertRaises(photos.Rejected):
            photos.store(self.ctx, 1, fixture((12, 12)))
        photos.remove(self.ctx, 2)
        self.assertEqual(photos.read(self.ctx, 1), data)
        photos.remove(self.ctx, 1)
        with self.assertRaises(photos.Rejected) as error:
            photos.read(self.ctx, 1)
        self.assertEqual(error.exception.status, 404)

    def test_type_dimension_and_budget_limits(self):
        for value in (None, '', photos.PREFIX+'!', fixture(kind='PNG'), fixture((961, 10)),
                      photos.PREFIX + 'A'*55000):
            with self.assertRaises(photos.Rejected):
                photos.store(self.ctx, 1, value)
        photos.store(self.ctx, 1, fixture())
        with patch.object(photos, 'STORAGE_LIMIT', len(photos.read(self.ctx, 1))):
            with self.assertRaises(photos.Rejected) as error:
                photos.store(self.ctx, 2, fixture())
            self.assertEqual(error.exception.status, 409)
            photos.remove(self.ctx, 1)
            photos.store(self.ctx, 2, fixture())

    def test_browser_downsizes_before_upload(self):
        with sync_playwright() as pw, pw.chromium.launch(executable_path=shutil.which('chromium')) as browser:
            page = browser.new_page()
            page.add_script_tag(path=str(ROOT / 'ui' / 'ops_photos.js'))
            result = page.evaluate("""async () => {
                const canvas=document.createElement('canvas')
                canvas.width=1600
                canvas.height=1200
                const blob=await new Promise(resolve=>canvas.toBlob(resolve))
                return opPhoto.read(new File([blob], 'example.png', {type:'image/png'}))
            }""")
        photos.store(self.ctx, 1, result)
        with Image.open(BytesIO(photos.read(self.ctx, 1))) as decoded:
            self.assertEqual(decoded.size, (960, 720))
