"""Installation links work before and after authentication, with an inert fixture."""
from http.server import ThreadingHTTPServer
from pathlib import Path
import secrets
import shutil
import sys
import tempfile
import threading
import unittest

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1] / 'api' / '_clinic'
sys.path.insert(0, str(ROOT))
import portal


class DownloadTest(unittest.TestCase):
    def test_mobile_and_pc_links(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name) / 'app'
        shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns('pc', 'catalog_data'))
        (root / 'pc').mkdir()
        name = 'Ambroz360-Instalace.exe'
        (root / 'pc' / name).write_bytes(b'download fixture')
        app = portal.serve(root, {'bind':'127.0.0.1','port':0}, folder=Path(temp.name) / 'data')
        threading.Thread(target=ThreadingHTTPServer.serve_forever, args=(app, .03), daemon=True).start()
        self.addCleanup(app.server_close)
        self.addCleanup(app.shutdown)
        token, _ = app.auth.register(dict(username='owner', email='owner@example.test',
            name='Test', phone='777123456', role='Test', password=secrets.token_urlsafe(24)),
            bootstrap=True, start_session=True)
        with sync_playwright() as pw, pw.chromium.launch(executable_path=shutil.which('chromium')) as browser:
            p = browser.new_page(viewport={'width':320,'height':800}, accept_downloads=True)
            p.set_default_timeout(6000)

            def check(mobile, pc):
                phone, desktop = p.locator('#'+mobile), p.locator('#'+pc)
                desktop.wait_for()
                self.assertTrue(phone.is_visible())
                self.assertEqual(desktop.get_attribute('href'), '/pc/'+name)
                self.assertAlmostEqual(phone.bounding_box()['y'], desktop.bounding_box()['y'], delta=2)
                self.assertTrue(p.evaluate('document.documentElement.scrollWidth <= innerWidth+1'))
                with p.expect_download() as download:
                    desktop.click()
                self.assertEqual(download.value.suggested_filename, name)
                self.assertEqual(download.value.path().read_bytes(), b'download fixture')

            for path in ('/', '/registrace'):
                p.goto(app.origin+path)
                check('mobileEntry', 'desktopEntry')
            p.set_viewport_size(dict(width=1200, height=850))
            p.click('#mobileEntry')
            check('mobileApk', 'desktopDownload')
            self.assertEqual(p.locator('#mobileApk').get_attribute('href'), '/mobil/Ambroz-portal.apk')
            p.click('#mobileClose')
            p.context.add_cookies([dict(name='ambroz_sid', value=token, url=app.origin)])
            p.goto(app.origin+'/')
            check('mobileOfferOpen', 'desktopOfferOpen')
            p.click('#mobileDismiss')
            check('mobileDashboard', 'desktopDashboard')
