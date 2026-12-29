"""Use a private temporary clinic and synthetic staff to exercise the mobile roster."""
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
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

STAFF = [['První Osoba', 'Recepční'], ['Druhá Osoba', 'Lékařka']]


class TeamUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=shutil.which('chromium'))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        env = patch.dict(os.environ, CLINIC_STAFF_IMPORT=json.dumps(STAFF))
        env.start()
        self.addCleanup(env.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        app = portal.serve(ROOT, {'bind': '127.0.0.1', 'port': 0}, folder=Path(temp.name))
        threading.Thread(target=ThreadingHTTPServer.serve_forever, args=(app, 0.03), daemon=True).start()
        self.addCleanup(app.server_close)
        self.addCleanup(app.shutdown)
        account = dict(username='spravce', email='manager@example.test', name='Test', phone='777123456',
                       password=secrets.token_urlsafe(24), role='Správce')
        token, _ = app.auth.register(account, bootstrap=True, start_session=True)
        context = self.browser.new_context(viewport={'width': 360, 'height': 780}, is_mobile=True, has_touch=True)
        self.addCleanup(context.close)
        context.add_cookies([dict(name='ambroz_sid', value=token, url=app.origin)])
        p = self.page = context.new_page()
        p.set_default_timeout(5000)
        self.cards = p.locator('.tm-staff .card:not(.empty)')
        self.persist(lambda: p.goto(app.origin + '/vedeni#zamestnanci'))
        expect(self.cards).to_have_count(len(STAFF))
        for name, role in STAFF:
            expect(self.cards.filter(has_text=name)).to_contain_text(role)
        self.assertNotIn(account['phone'], p.content())
        self.assertNotIn(account['email'], p.content())

    def persist(self, action):
        with self.page.expect_response('**/api/persist') as saved:
            action()
        self.assertEqual(saved.value.status, 200)
        self.assertTrue(saved.value.json()['ok'])

    def submit(self):
        self.persist(self.page.locator('#modalForm [type=submit]').click)

    def test_create_edit_deactivate_and_restore(self):
        p = self.page
        p.get_by_role('button', name='Přidat zaměstnance').click()
        # Two employees can have the same name and different jobs.
        p.fill('#modalForm [name=name]', STAFF[0][0])
        p.fill('#modalForm [name=role]', 'Asistence')
        self.submit()
        expect(self.cards.filter(has_text=STAFF[0][0])).to_have_count(2)
        added = self.cards.filter(has_text=re.compile('Asistence|Administrativa'))
        expect(added).to_contain_text('Asistence')
        added.get_by_role('button', name='Upravit').click()
        p.fill('#modalForm [name=role]', 'Administrativa')
        self.submit()
        added.get_by_role('button', name='Deaktivovat').click()
        self.submit()
        self.persist(p.reload)
        expect(added).to_have_count(0)
        p.get_by_role('button', name=re.compile('Neaktivní')).click()
        expect(added).to_contain_text('Administrativa')
        added.get_by_role('button', name='Obnovit').click()
        self.submit()
        self.persist(p.reload)
        expect(self.cards).to_have_count(3)
        expect(added).to_contain_text('Administrativa')
        expect(self.cards.filter(has_text=STAFF[0][1])).to_contain_text(STAFF[0][0])

    def test_deletion_is_confirmed_and_import_does_not_repeat(self):
        p = self.page
        original = self.cards.filter(has_text=STAFF[0][0])
        p.evaluate("""() => {
            for (const {id} of db.team.staff) {
                db.team.entries.push({id:'entry-'+id,person:id,date:'2025-03-11',start:'08:00',
                    end:'16:00',pause:0,lunch:60,paidLunch:true,paused:''})
                db.team.leave.push({id:'leave-'+id,person:id,start:'2025-03-12',end:'2025-03-12',status:'approved'})
            }
            db.tasks[0].person=db.team.staff[0].id
            db.team.approvedDates['2025-03']=true
        }""")
        original.get_by_role('button', name='Smazat').click()
        expect(p.locator('#modalTitle')).to_have_text('Schválená docházka')
        expect(p.locator('#dialog [type=submit]')).to_have_count(0)
        p.locator('#dialog').get_by_role('button', name='Zavřít').click()
        p.evaluate("delete db.team.approvedDates['2025-03']")
        original.get_by_role('button', name='Smazat').click()
        p.locator('#dialog').get_by_role('button', name='Zpět').click()
        expect(original).to_be_visible()
        original.get_by_role('button', name='Smazat').click()
        expect(p.locator('#modalForm')).to_contain_text('docházky (1)')
        self.submit()
        self.persist(p.reload)
        expect(self.cards).to_have_count(1)
        expect(self.cards).to_contain_text(STAFF[1][0])
        self.assertEqual(p.evaluate('db.team.staff.map(s => s.name)'), [STAFF[1][0]])
        remaining = p.evaluate('db.team.staff[0].id')
        self.assertEqual(p.evaluate('db.team.entries.map(e => e.person)'), [remaining])
        self.assertEqual(p.evaluate('db.team.leave.map(l => l.person)'), [remaining])
        self.assertEqual(p.evaluate('db.tasks[0].person'), '')

    def test_current_roster_is_independent_of_future_chair_plan(self):
        p = self.page
        self.assertNotIn('6 křesel', p.locator('body').inner_text())
        self.assertNotIn('2028', p.locator('#rail').text_content())
        self.persist(lambda: p.evaluate("db.ownShift={saved:true};db.mode=6;persist()"))
        expect(self.cards).to_have_count(2)
        p.click('#menu')
        p.locator('#rail').get_by_role('button', name='Měsíční výkazy').click()
        expect(p.locator('.personMenu .card')).to_have_count(2)
        expect(p.locator('.personMenu')).to_contain_text(STAFF[1][0])
        self.persist(p.reload)
        self.assertEqual(p.evaluate('db.mode'), 2)
        self.assertTrue(p.evaluate('db.ownShift.saved'))
        expect(self.cards).to_have_count(2)

    def test_week_times_fill_only_empty_nonholiday_rows(self):
        p = self.page
        p.goto(p.url.split('/vedeni')[0] + '/dochazka.html?m=2026-12')
        p.click('#d2026-12-01 .more')
        p.click('[data-kind=unpaid]')
        p.click('#act [type=submit]')
        p.fill('#d2026-12-02 [data-f=start]', '09:00')
        p.fill('#d2026-12-02 [data-f=end]', '14:00')
        p.click('#options')
        p.click('#setup')
        p.click('#week40')
        p.fill('[name=start3]', '730')
        p.fill('[name=end3]', '700')
        p.click('#act [type=submit]')
        expect(p.locator('#weekError')).to_be_visible()
        p.fill('[name=end3]', '1600')
        p.check('[name=repeat]')
        with p.expect_response('**/api/draft') as saved:
            p.click('#act [type=submit]')
        self.assertEqual(saved.value.status, 200)
        p.reload()
        expect(p.locator('#d2026-12-01')).to_contain_text('Neplacené volno')
        expect(p.locator('#d2026-12-02 [data-f=start]')).to_have_value('09:00')
        expect(p.locator('#d2026-12-03 [data-f=start]')).to_have_value('07:30')
        expect(p.locator('#d2026-12-03 .worked')).to_contain_text('8,5')
        expect(p.locator('#d2026-12-24 [data-f=start]')).to_have_value('')
        p.click('#next')
        expect(p.locator('#d2027-01-07 [data-f=end]')).to_have_value('16:00')

    def test_vacation_uses_shift_without_asking_for_hours(self):
        p = self.page
        p.goto(p.url.split('/vedeni')[0] + '/dochazka.html?m=2026-12')
        day = '#d2026-12-08'
        p.fill(day + ' [data-f=start]', '07:30')
        p.fill(day + ' [data-f=end]', '16:00')
        expect(p.locator('#foot .grand')).to_have_text('8,5 h')
        p.click(day + ' .more')
        p.select_option('#act [name=plan]', '420')
        with p.expect_response(lambda res: res.url.endswith('/api/draft') and 'fromShift' in res.request.post_data) as saved:
            p.click('[data-kind=vacation]')
        self.assertEqual(saved.value.status, 200)
        expect(p.locator('#modal')).not_to_be_visible()
        p.reload()
        expect(p.locator(day + ' .status')).to_have_text('Dovolená')
        expect(p.locator('#foot .grand')).to_have_text('8,5 h')
        for label, amount in [('Odpracováno', '0 h'), ('Dovolená', '8,5 h')]:
            expect(p.locator('#balance .sums > div').filter(has_text=label).locator('b')).to_have_text(amount)
        p.click(day + ' .more')
        expect(p.locator('#credit')).not_to_be_visible()
        expect(p.locator('#asVacation')).to_contain_text('8,5 h')
        p.click('#cancel')
        p.click('#d2026-12-09 .more')
        p.fill('#act [name=start]', '730')
        p.click('[data-kind=vacation]')
        expect(p.locator('#dayError')).not_to_be_empty()
        p.fill('#act [name=end]', '1200')
        p.check('#act [name=split]')
        p.fill('#act [name=start2]', '1300')
        p.fill('#act [name=end2]', '1600')
        p.select_option('#act [name=pause]', '30')
        p.click('[data-kind=vacation]')
        expect(p.locator('#d2026-12-09 .worked')).to_have_text('7')
        p.click('#toast button')
        expect(p.locator('#d2026-12-09 [data-f=end2]')).to_have_value('16:00')

    def test_partial_leave_and_overtime(self):
        p = self.page
        p.goto(p.url.split('/vedeni')[0] + '/dochazka.html?m=2026-12')
        p.click('#d2026-12-01 .more')
        p.fill('#act [name=start]', '800')
        p.fill('#act [name=end]', '1200')
        p.select_option('#act [name=plan]', '480')
        p.select_option('#act [name=partial]', 'vacation')
        expect(p.locator('#act [name=leaveMinutes]')).to_have_value('240')
        expect(p.locator('#shiftSummary')).to_contain_text('Započteno 8 h')
        p.click('#act [type=submit]')
        expect(p.locator('#d2026-12-01 .worked')).to_contain_text('Dovolená 4 h')
        p.click('#d2026-12-02 .more')
        p.fill('#act [name=start]', '800')
        p.fill('#act [name=end]', '1730')
        p.select_option('#act [name=plan]', '480')
        p.click('#useOvertime')
        expect(p.locator('#act [name=ot]')).to_have_value('90')
        with p.expect_response(lambda res: res.url.endswith('/api/draft') and '"ot":90' in res.request.post_data):
            p.click('#act [type=submit]')
        p.reload()
        expect(p.locator('#foot .grand')).to_have_text('17,5 h')
        expect(p.locator('#d2026-12-02 .worked')).to_contain_text('přesčas 1,5 h')
        p.click('#d2026-12-01 .more')
        p.select_option('#act [name=partial]', 'unpaid')
        expect(p.locator('#shiftSummary')).to_contain_text('Započteno 4 h')
        p.click('#act [type=submit]')
        expect(p.locator('#foot .grand')).to_have_text('13,5 h')
