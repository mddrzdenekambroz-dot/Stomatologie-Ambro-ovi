"""Session transitions with synthetic pages and fully intercepted requests."""
from pathlib import Path
import shutil
import sys
import unittest

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1] / 'api' / '_clinic'
sys.path.insert(0, str(ROOT))
import portal

ORIGIN = 'https://clinic.test'


class SessionUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=shutil.which('chromium'))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        self.context = self.browser.new_context(service_workers='block')
        self.addCleanup(self.context.close)
        self.context.set_default_timeout(5000)
        self.user = dict(id=7, name='Test', username='test', role='Test', admin=True,
                         permissions=['attendance', 'submit'], mfa=False)
        self.state_status = 200
        self.password_status = 200
        self.assets = portal.public_assets(ROOT)
        self.pages = {
            '/': portal.homepage(ROOT),
            '/vedeni': portal.workspace_page(ROOT, 'vedeni.html').replace(
                '/*CLINIC_STATE*/null', portal.js(dict(id=7, name='Test', revision=1, db=None))),
            '/dochazka.html': portal.workspace_page(ROOT, 'formular.html').replace(
                portal.SEED, 'const profileSeed=' + portal.js(dict(
                    id='ucet-7', name='Test', role='Test', portal=True, canSend=False)) + ';')
        }
        self.context.route('**/*', self.respond)

    def respond(self, route):
        path = route.request.url.removeprefix(ORIGIN)
        if path in self.pages:
            return route.fulfill(content_type='text/html; charset=utf-8', body=self.pages[path])
        if path in self.assets:
            body, mime = self.assets[path]
            return route.fulfill(content_type=mime, body=body)
        if path == '/api/state':
            return route.fulfill(status=self.state_status, json=dict(
                ready=True, user=self.user, online=True, mail=False))
        if path == '/api/password':
            if self.password_status == 200:
                self.user = None
            return route.fulfill(status=self.password_status, json=dict(ok=self.user is None))
        if path == '/api/users':
            return route.fulfill(json=dict(users=[]))
        if path == '/api/persist':
            self.payload = route.request.post_data_json
            return route.fulfill(status=503, json=dict(ok=False))
        if path == '/api/draft':
            return route.fulfill(status=503, json=dict(ok=False))
        if path.startswith('/api/'):
            return route.fulfill(json={})
        route.abort()

    def page(self, path):
        p = self.context.new_page()
        p.goto(ORIGIN + path)
        return p

    def test_manager_revalidates_identity_and_preserves_unsaved_changes_on_error(self):
        manager = self.page('/vedeni')
        expect(manager.locator('#saveError')).to_be_visible()
        self.assertEqual(self.payload['uid'], 7)
        self.assertEqual(self.payload['views'], {})
        self.state_status = 503
        manager.evaluate('guard()')
        expect(manager.locator('#saveError')).to_be_visible()
        self.assertTrue(manager.evaluate("!dispatchEvent(new Event('beforeunload',{cancelable:true}))"))
        self.state_status = 200
        self.user['id'] = 8
        manager.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(manager).to_have_url(ORIGIN + '/')

    def test_password_change_signs_out_all_tabs_only_after_success(self):
        manager = self.page('/vedeni')
        expect(manager.locator('#saveError')).to_be_visible()
        manager.locator('#main').click(position={'x': 1, 'y': 1})
        sheet = self.page('/dochazka.html')
        sheet.locator('input[data-f=start]').first.fill('07:30')
        expect(sheet.locator('#retryDraft')).to_be_visible()
        p = self.page('/')
        p.click('#accountSecurity')
        p.click('#accountPassword')
        p.fill('#dlg [name=old]', 'test-current-password')
        for field in ('password', 'repeat'):
            p.fill(f'#dlg [name={field}]', 'test-new-password')
        self.password_status = 400
        p.click('#dlg [type=submit]')
        expect(p.locator('#err')).not_to_be_empty()
        self.assertIsNone(p.evaluate("localStorage.getItem('clinic-logout')"))
        self.password_status = 200
        p.click('#dlg [type=submit]')
        for tab in (p, manager, sheet):
            expect(tab.locator('#entry')).to_be_visible()
        self.assertTrue(p.evaluate("!!localStorage.getItem('clinic-logout')"))

    def test_attendance_keeps_draft_until_access_is_revoked(self):
        self.user['admin'] = False
        sheet = self.page('/dochazka.html')
        start = sheet.locator('input[data-f=start]').first
        start.fill('07:30')
        expect(sheet.locator('#retryDraft')).to_be_visible()
        for status in (503, 200):
            self.state_status = status
            with sheet.expect_response('**/api/state'):
                sheet.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            expect(start).to_have_value('07:30')
        self.user['permissions'] = []
        sheet.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(sheet).to_have_url(ORIGIN + '/')
