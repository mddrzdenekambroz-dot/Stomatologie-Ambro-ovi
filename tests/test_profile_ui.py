"""Use isolated accounts and a mobile browser. No real notifications or user data."""
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import shutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1] / 'api' / '_clinic'
sys.path.insert(0, str(ROOT))
import portal


class ProfileUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=shutil.which('chromium'))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        app = self.app = portal.serve(ROOT, {'bind': '127.0.0.1', 'port': 0}, folder=Path(temp.name))
        threading.Thread(target=ThreadingHTTPServer.serve_forever, args=(app, 0.03), daemon=True).start()
        self.addCleanup(app.server_close)
        self.addCleanup(app.shutdown)
        owner = dict(username='owner', email='owner@example.test', phone='777123451',
                     password=secrets.token_urlsafe(24), name='Test', role='Správce')
        self.owner_token, self.owner = app.auth.register(owner, bootstrap=True, start_session=True)

    def employee(self, username, permissions):
        account = dict(username=username, email=username+'@example.test', phone='777123452',
                       password=secrets.token_urlsafe(24), name='Test', role='Recepční')
        uid = self.app.auth.register(account)['id']
        self.app.auth.update(self.owner['id'], dict(id=uid, status='active', permissions=permissions))
        token, _ = self.app.auth.login(account)
        return self.page(token), account

    def page(self, token):
        context = self.browser.new_context(viewport={'width': 360, 'height': 780},
                                           is_mobile=True, has_touch=True, locale='cs-CZ')
        self.addCleanup(context.close)
        context.route('**/*', lambda route: route.continue_()
                      if route.request.url.startswith(self.app.origin+'/') else route.abort())
        context.add_cookies([dict(name='ambroz_sid', value=token, url=self.app.origin)])
        p = context.new_page()
        p.set_default_timeout(6000)
        return p

    def save(self, p, selector, status=200):
        with p.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/profile')) as saved:
            p.click(selector)
        self.assertEqual(saved.value.status, status)

    def test_manual_is_private_and_available_to_all_active_staff(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = shutil.copytree(ROOT, Path(temp.name) / 'app',
                               ignore=shutil.ignore_patterns('private', '__pycache__'))
        chapters = [
            dict(title='Začátek směny', blocks=[dict(type='p', text='Fixture-A <b>test</b> & kontrola')]),
            dict(title='Konec směny', blocks=[dict(type='p', text='Fixture-B')]),
        ]
        (root / 'private').mkdir()
        (root / 'private' / 'manual.json').write_text(json.dumps(dict(chapters=chapters)), encoding='utf-8')
        pdf = b'%PDF-1.4\n%Synthetic handbook\n%%EOF'
        (root / 'private' / 'Pracovni_manual_A5.pdf').write_bytes(pdf)
        self.app.root = root
        home = self.app.origin + '/'
        api = home + 'api/manual?user='
        staff, _ = self.employee('reader', ['no_chat', 'no_assignments'])
        uid = staff.request.get(home+'api/state').json()['user']['id']
        guest = self.pw.request.new_context()
        self.addCleanup(guest.dispose)
        self.assertNotIn('Fixture-A', guest.get(home).text())
        self.assertFalse(guest.get(home+'private/manual.json').ok)
        self.assertFalse(guest.get(home+'private/Pracovni_manual_A5.pdf').ok)
        self.assertEqual(guest.get(home+'manual.pdf').status, 401)
        self.assertEqual(staff.request.get(home+'manual.pdf?download=1').status, 400)
        self.assertEqual(guest.get(api+str(uid)).status, 401)
        self.assertEqual(staff.request.get(api+str(self.owner['id'])).status, 403)

        for page, account_id in [(staff, uid), (self.page(self.owner_token), self.owner['id'])]:
            document = page.request.get(home+'manual.pdf')
            self.assertEqual(document.status, 200)
            self.assertEqual(document.headers['content-type'], 'application/pdf')
            self.assertEqual(document.headers['content-disposition'], 'inline; filename="Pracovni_manual_A5.pdf"')
            self.assertIn('no-store', document.headers['cache-control'])
            self.assertEqual(document.body(), pdf)
            page.goto(home)
            tile = page.locator('.tile[href="#manual"]')
            expect(tile).to_contain_text('Pracovní manuál')
            self.assertNotIn('Fixture-A', page.content())
            with page.expect_response(api+str(account_id)) as response:
                tile.click()
            self.assertEqual(response.value.status, 200)
            self.assertIn('no-store', response.value.headers['cache-control'])
            self.assertEqual(response.value.json()['chapters'], chapters)
            expect(page).to_have_url(home+'#manual')
            expect(page.locator('#manualSearch')).to_be_visible()
            article = page.locator('#manualArticle')
            expect(article).to_contain_text(chapters[0]['title'])
            expect(article).to_contain_text(chapters[0]['blocks'][0]['text'])
            expect(article.locator('b', has_text='test')).to_have_count(0)
            search = page.locator('#manualSearch')
            search.fill('konec smeny')
            expect(article).to_contain_text('Fixture-B')
            search.fill('nenalezeno')
            expect(article).to_contain_text('Nic jsme nenašli')
            search.fill('kontrola')
            expect(article).to_contain_text('Fixture-A')
            article.get_by_role('button',name='Další').click()
            expect(article).to_contain_text('Fixture-B')
            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 360)

    def test_mobile_contact_edit_and_reauthentication(self):
        p, account = self.employee('staff', ['attendance'])
        p.goto(self.app.origin+'/')
        p.click('.tile[href="#profil"]')
        email = p.locator('#profileContacts [name=email]')
        phone = p.locator('#profileContacts [name=phone]')
        password = p.locator('#profileContacts [name=password]')
        expect(email).to_have_value(account['email'])
        expect(phone).to_have_value(account['phone'])
        expect(p.locator('#saveContacts')).to_be_disabled()
        self.assertLessEqual(p.evaluate('document.documentElement.scrollWidth'), 360)
        phone.fill('123')
        password.fill(account['password'])
        p.click('#saveContacts')
        expect(p.locator('#profileContactStatus')).to_contain_text('devět číslic')
        email.fill('updated@example.test')
        phone.fill('+420 777 123 459')
        password.fill('wrong-password-for-test')
        self.save(p, '#saveContacts', 400)
        expect(p.locator('#profileContactStatus.error')).not_to_be_empty()
        expect(password).to_have_value('')
        p.reload()
        expect(email).to_have_value(account['email'])
        expect(phone).to_have_value(account['phone'])
        email.fill('updated@example.test')
        phone.fill('+420 777 123 459')
        password.fill(account['password'])
        self.save(p, '#saveContacts')
        expect(p.locator('#profileContactStatus')).to_contain_text('uložené')
        expect(password).to_have_value('')
        p.reload()
        expect(email).to_have_value('updated@example.test')
        expect(phone).to_have_value('+420777123459')
        user = p.request.get(self.app.origin+'/api/state').json()['user']
        self.assertEqual(user['username'], account['username'])
        self.assertEqual(user['permissions'], ['attendance'])
        self.assertEqual(p.request.get(self.app.origin+'/api/users').status, 403)
        manager = self.page(self.owner_token)
        manager.goto(self.app.origin+'/#profil')
        expect(manager.locator('#profileContacts [name=email]')).to_have_value(self.owner['email'])
        manager.goto(self.app.origin+'/#ucty')
        expect(manager.locator(f'[data-user="{user["id"]}"]')).to_contain_text('+420777123459')

    def test_reminders_are_personal_and_respect_attendance_access(self):
        p, _ = self.employee('first', ['attendance'])
        p.goto(self.app.origin+'/#profil')
        attendance = p.locator('[name=attendanceEnabled]')
        lunch = p.locator('[name=lunchEnabled]')
        expect(attendance).not_to_be_checked()
        expect(lunch).not_to_be_checked()
        attendance.check()
        expect(p.locator('[name=attendancePush]')).to_be_disabled()
        for day in range(1, 6):
            p.locator(f'[name=attendanceDay][value="{day}"]').set_checked(day in (1, 3))
        p.select_option('[name=attendanceSlot]', 'morning')
        self.save(p, '#saveReminders')
        expect(p.locator('#profileReminderStatus')).to_contain_text('uložené')
        p.reload()
        expect(attendance).to_be_checked()
        expect(lunch).not_to_be_checked()
        expect(p.locator('[name=attendanceSlot]')).to_have_value('morning')
        self.assertEqual(p.locator('[name=attendanceDay]:checked').evaluate_all(
            'days=>days.map(d=>d.value)'), ['1', '3'])
        q, _ = self.employee('second', ['no_chat', 'no_assignments'])
        q.goto(self.app.origin+'/#profil')
        expect(q.locator('[name=attendanceEnabled]')).to_be_disabled()
        other_lunch = q.locator('[name=lunchEnabled]')
        expect(other_lunch).not_to_be_checked()
        other_lunch.check()
        expect(q.locator('[name=lunchPush]')).to_be_disabled()
        q.locator('[name=lunchDay][value="4"]').uncheck()
        q.click('#saveReminders')
        expect(q.locator('#profileReminderStatus.error')).to_contain_text('alespoň jeden den')
        q.locator('[name=lunchDay][value="2"]').check()
        q.select_option('[name=lunchSlot]', 'afternoon')
        self.assertLessEqual(q.evaluate('document.documentElement.scrollWidth'), 360)
        self.save(q, '#saveReminders')
        expect(q.locator('#profileReminderStatus')).to_contain_text('uložené')
        q.reload()
        expect(other_lunch).to_be_checked()
        expect(q.locator('[name=lunchSlot]')).to_have_value('afternoon')
        expect(q.locator('[name=lunchDay]:checked')).to_have_value('2')
        q.click('#profileDevices')
        expect(q.locator('#ntDialog')).to_be_visible()
        p.reload()
        expect(attendance).to_be_checked()
        expect(lunch).not_to_be_checked()

    @patch.object(portal.reminders, 'datetime', wraps=datetime)
    def test_dismissal_hides_only_one_reminder_for_today(self, clock):
        # A working Thursday in Prague. Only the reminder clock changes.
        clock.now.return_value = datetime(2026, 8, 6, 17, tzinfo=timezone.utc)
        p, _ = self.employee('staff', ['attendance'])
        p.goto(self.app.origin+'/#profil')
        for kind in ('attendance', 'lunch'):
            p.locator(f'[name={kind}Enabled]').check()
            p.locator(f'[name={kind}Day][value="4"]').check()
        self.save(p, '#saveReminders')
        expect(p.locator('#profileReminderStatus')).to_contain_text('uložené')
        p.reload()
        attendance = p.locator('#personalReminders [data-kind=attendance]')
        lunch = p.locator('#personalReminders [data-kind=lunch]')
        expect(attendance.locator('a')).to_have_attribute('href', '/dochazka.html?m=2026-08')
        expect(lunch.locator('a')).to_have_attribute('href', '/#obedy')
        self.assertLessEqual(p.evaluate('document.documentElement.scrollWidth'), 360)
        self.save(p, '#personalReminders [data-kind=lunch] button')
        expect(lunch).to_have_count(0)
        expect(attendance).to_be_visible()
        p.reload()
        expect(attendance).to_be_visible()
        expect(lunch).to_have_count(0)
        expect(p.locator('[name=lunchEnabled]')).to_be_checked()
        clock.now.return_value += timedelta(weeks=1)
        p.reload()
        expect(lunch).to_be_visible()
