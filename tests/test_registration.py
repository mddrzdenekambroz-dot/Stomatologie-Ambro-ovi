"""Verify employee contact collection with an isolated clinic and synthetic accounts."""
from http.server import ThreadingHTTPServer
from pathlib import Path
import secrets
import shutil
import sys
import tempfile
import threading
import unittest

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1] / 'api' / '_clinic'
sys.path.insert(0, str(ROOT))
import portal


class ContactTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = app = portal.serve(ROOT, {'bind':'127.0.0.1','port':0}, folder=Path(temp.name))
        threading.Thread(target=ThreadingHTTPServer.serve_forever, args=(app, 0.03), daemon=True).start()
        self.addCleanup(app.server_close)
        self.addCleanup(app.shutdown)
        self.account = dict(name='Test', username='testuser', role='Test',
                            email='test@example.test', phone='777123456', password=secrets.token_urlsafe(24))

    def test_api_checks_both_contacts(self):
        with sync_playwright() as pw:
            request = pw.request.new_context(base_url=self.app.origin, extra_http_headers={'Origin':self.app.origin})
            data = dict(self.account, code=self.app.pin)
            for path in ('/api/bootstrap','/api/register'):
                for key, value in (('email','invalid'), ('phone',''), ('phone','123'), ('phone','777123456x')):
                    with self.subTest(path=path, key=key, value=value):
                        response = request.post(path, data={**data, key:value})
                        self.assertEqual(response.status, 400)
                        self.assertEqual(response.json()['field'], key)
                self.assertEqual(request.post(path, data=data).status, 200)
                data = dict(self.account, username='staff', email='staff@example.test', phone='00421 901 123 456')
            request.dispose()

    def test_mobile_registration_and_admin_contacts(self):
        token, _ = self.app.auth.register(self.account, bootstrap=True, start_session=True)
        with sync_playwright() as pw, pw.chromium.launch(executable_path=shutil.which('chromium')) as browser:
            p = browser.new_page(viewport={'width':360,'height':780}, is_mobile=True, has_touch=True)
            p.set_default_timeout(5000)
            p.goto(self.app.origin+'/registrace')
            for key, value in dict(self.account, username='staff', email='',
                                   phone='', repeat=self.account['password']).items():
                p.fill(f'input[name={key}]', value)
            submit = p.locator('#act [type=submit]')
            submit.click()
            expect(p.locator('[name=email]')).to_be_focused()
            expect(p.locator('#msg-email')).to_contain_text('e-mailovou adresu')
            p.fill('[name=email]', 'staff@example.test')
            submit.click()
            expect(p.locator('[name=phone]')).to_be_focused()
            expect(p.locator('#msg-phone')).to_contain_text('telefonní číslo')
            p.fill('[name=phone]', '123')
            submit.click()
            expect(p.locator('#msg-phone')).to_contain_text('devět číslic')
            p.fill('[name=phone]', '+420 777 456 123')
            with p.expect_response('**/api/register') as result:
                submit.click()
            self.assertEqual(result.value.status, 200)
            self.assertEqual(p.request.get(self.app.origin+'/api/users').status, 401)
            p.close()
            p = browser.new_page()
            p.set_default_timeout(5000)
            p.context.add_cookies([dict(name='ambroz_sid', value=token, url=self.app.origin)])
            p.goto(self.app.origin+'/#ucty')
            p.fill('#accountSearch','777 456 123')
            expect(p.locator('#list .ac-info')).to_contain_text('+420777456123')
            p.click('#list [data-rights]')
            expect(p.locator('.ac-id')).to_contain_text('staff@example.test')
            expect(p.locator('.ac-id')).to_contain_text('+420777456123')
