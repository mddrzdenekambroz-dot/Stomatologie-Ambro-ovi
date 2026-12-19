"""Exercise the actual portal bundle with synthetic accounts and no external traffic."""
from pathlib import Path
import shutil
import sys
import unittest

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1] / 'api' / '_clinic'
sys.path.insert(0, str(ROOT))
import portal

ORIGIN = 'https://clinic.test'
PASSWORD = 'synthetic-password'
CHALLENGE = 'synthetic-challenge'


class EmailLoginUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=shutil.which('chromium'))
        cls.assets = portal.public_assets(ROOT)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        context = self.browser.new_context(service_workers='block', locale='cs-CZ',
                                           viewport={'width': 360, 'height': 780},
                                           is_mobile=True, has_touch=True)
        self.addCleanup(context.close)
        context.set_default_timeout(5000)
        self.user = dict(id=7, name='Test', username='test', email='test@example.test',
                         role='Test', admin=True, permissions=[], mfa=False)
        self.logins = []
        self.responses = []
        self.ready = True
        self.session = None
        self.keep_cookie = True
        context.route('**/*', self.respond)
        self.p = context.new_page()
        self.p.clock.install()
        self.p.goto(ORIGIN + '/')
        self.code = self.p.locator('[name=code]')
        self.otp = self.p.locator('[name=otp]')
        self.submit = self.p.locator('#act [type=submit]')
        self.password = self.p.locator('[name=password]')

    def respond(self, route):
        path = route.request.url.removeprefix(ORIGIN)
        if path == '/':
            return route.fulfill(content_type='text/html; charset=utf-8', body=portal.homepage(ROOT))
        if path in self.assets:
            body, mime = self.assets[path]
            return route.fulfill(content_type=mime, body=body)
        if path == '/logo.png':
            return route.fulfill(content_type='image/png', body=(ROOT / 'logo.png').read_bytes())
        if path == '/api/state':
            return route.fulfill(json=dict(ready=self.ready, online=True, user=self.session))
        if path == '/api/bootstrap':
            self.ready = True
            return route.fulfill(json=dict(ok=True, loginRequired=True))
        if path == '/api/login':
            self.logins.append(route.request.post_data_json)
            if self.responses:
                status, body = self.responses.pop(0)
                return route.fulfill(status=status, json=body)
            if self.keep_cookie:
                self.session = self.user
            return route.fulfill(json=dict(ok=True, user=self.user))
        if path == '/api/users':
            return route.fulfill(json=dict(users=[]))
        if path == '/api/profile?uid=7':
            prefs = dict(enabled=False, days=[], slot='morning', push=False)
            return route.fulfill(json=dict(self.user, phone='777123456', slots={'morning': 'Ráno'},
                                           prefs=dict(attendance=prefs, lunch=prefs), due=[]))
        if path.startswith('/api/'):
            return route.fulfill(json=dict(offered=True))
        route.abort()

    def sign_in(self):
        self.p.fill('[name=username]', self.user['username'])
        self.password.fill(PASSWORD)
        self.submit.click()

    def start_email(self):
        self.responses.append((200, dict(emailRequired=True, challenge=CHALLENGE, expiresIn=300,
                                         retryAfter=60, maskedEmail='t***@e***.test',
                                         mfa=self.user['mfa'])))
        self.sign_in()
        expect(self.code).to_be_focused()

    def test_mobile_paste_single_submit_and_admin_security(self):
        old_password = self.password.element_handle()
        self.start_email()
        self.assertEqual(old_password.evaluate('el=>el.value'), '')
        expect(self.password).to_have_count(0)
        expect(self.otp).to_have_count(0)
        expect(self.p.locator('#emailHelp')).to_contain_text('t***@e***.test')
        expect(self.p.locator('#emailHelp')).to_contain_text('5 minut')
        expect(self.code).to_have_attribute('autocomplete', 'one-time-code')
        self.assertLessEqual(self.p.evaluate('document.documentElement.scrollWidth'), 360)
        self.code.fill('123')
        self.submit.click()
        expect(self.code).to_have_attribute('aria-invalid', 'true')
        self.assertEqual(self.logins, [dict(username='test', password=PASSWORD)])
        self.code.evaluate("""el=>{
            const data=new DataTransfer()
            data.setData('text/plain', ' 001 234 ')
            el.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,cancelable:true}))
        }""")
        expect(self.code).to_have_value('001234')
        saved = self.p.evaluate("""JSON.stringify([localStorage,sessionStorage,location.href,
                                  document.body.innerHTML])""")
        for secret in (PASSWORD, CHALLENGE, '001234'):
            self.assertNotIn(secret, saved)
        self.p.eval_on_selector('#act', 'form=>{form.requestSubmit();form.requestSubmit()}')
        self.p.click('#accountSecurity')
        self.assertEqual(self.logins[1:], [dict(challenge=CHALLENGE, code='001234')])
        expect(self.p.locator('#dlg')).to_contain_text('Povinné')
        expect(self.p.locator('#factorAction')).to_contain_text('Zapnout ověření aplikací')
        self.p.click('#emailProfile')
        expect(self.p.locator('#profileContacts [name=email]')).to_have_value(self.user['email'])

    def test_admin_app_factor_and_recovery(self):
        self.user['mfa'] = True
        self.start_email()
        self.code.fill('001234')
        self.submit.click()
        expect(self.otp).to_be_focused()
        self.assertEqual(len(self.logins), 1)
        self.responses.append((400, dict(field='otp', error='Chybný kód z aplikace.')))
        self.otp.fill('666666')
        self.submit.click()
        expect(self.p.locator('#err')).to_contain_text('Chybný kód z aplikace.')
        expect(self.otp).to_be_focused()
        expect(self.otp).to_have_value('')
        expect(self.code).to_have_value('001234')
        recovery = 'ABCD-EFGH-IJKL-MNOP'
        self.otp.fill(recovery)
        self.submit.click()
        self.p.click('#accountSecurity')
        self.p.click('#factorAction')
        expect(self.p.locator('#securityHint')).to_contain_text('heslo a kód z e-mailu')
        self.assertEqual(self.logins[1:], [dict(challenge=CHALLENGE, code='001234', otp=otp)
                                           for otp in ('666666', recovery)])

    def test_invalid_code_retry_and_expiry(self):
        self.start_email()
        self.responses.append((400, dict(field='code', error='Chybný kód z e-mailu.')))
        self.code.fill('099999')
        self.submit.click()
        expect(self.p.locator('#err')).to_contain_text('Chybný kód z e-mailu.')
        expect(self.code).to_be_focused()
        expect(self.code).to_have_value('')
        self.p.clock.fast_forward(61000)
        expect(self.p.locator('#emailRetry')).to_contain_text('znovu zadejte heslo')
        self.p.click('#emailBack')
        expect(self.password).to_have_value('')
        expect(self.password).to_be_focused()
        expect(self.p.locator('[name=username]')).to_have_value('test')
        self.assertEqual(len(self.logins), 2)
        self.start_email()
        self.p.clock.fast_forward(301000)
        expect(self.p.locator('#act .note')).to_contain_text('Platnost kódu vypršela')
        expect(self.password).to_have_value('')
        self.assertEqual(len(self.logins), 3)

    def test_delivery_failure_and_server_revocation(self):
        self.responses.append((503, dict(error='E-mail se nepodařilo odeslat.')))
        self.sign_in()
        expect(self.p.locator('#err')).to_contain_text('nepodařilo odeslat')
        expect(self.code).to_have_count(0)
        for status, field in ((400, 'challenge'), (409, None), (429, None)):
            self.start_email()
            self.responses.append((status, dict(field=field, error='Zkuste to znovu.')))
            self.code.fill('123456')
            self.submit.click()
            expect(self.p.locator('#act .note')).to_contain_text('Zkuste to znovu.')
            expect(self.password).to_have_value('')

    def test_cookie_verification_still_required(self):
        self.keep_cookie = False
        self.start_email()
        self.code.fill('123456')
        self.submit.click()
        expect(self.p.locator('#act .note')).to_contain_text('cookie')
        expect(self.password).to_have_value('')

    def test_new_admin_returns_to_login_before_first_email(self):
        self.ready = False
        self.p.reload()
        fields = dict(name='Test', role='Správce', phone='777123456', email=self.user['email'],
                      username=self.user['username'], password=PASSWORD, repeat=PASSWORD)
        for field, value in fields.items():
            self.p.fill(f'#act [name={field}]', value)
        self.submit.click()
        expect(self.p.locator('#act .note')).to_contain_text('Účet správce byl vytvořen')
        expect(self.password).to_have_value('')
        expect(self.p.locator('[name=username]')).to_have_value(self.user['username'])
        self.assertEqual(self.logins, [])
        self.start_email()

    def test_employee_login_with_authenticator(self):
        self.user.update(admin=False, mfa=True)
        self.responses.append((400, dict(field='otp', error='Zadejte kód.')))
        self.sign_in()
        expect(self.otp).to_be_focused()
        expect(self.code).to_have_count(0)
        self.otp.fill('123456')
        self.submit.click()
        self.p.click('#accountSecurity')
        expect(self.p.locator('#emailProfile')).to_have_count(0)
        expect(self.p.locator('#factorAction')).to_contain_text('Vypnout dvoufázové ověření')
        self.assertEqual(self.logins[-1], dict(username='test', password=PASSWORD, otp='123456'))

    def test_employee_password_login(self):
        self.user.update(admin=False)
        self.sign_in()
        expect(self.p.locator('#accountSecurity')).to_be_visible()
        self.assertEqual(self.logins, [dict(username='test', password=PASSWORD)])
