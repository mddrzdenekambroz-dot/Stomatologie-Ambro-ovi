"""Private holiday roster editing and publication previews; all data synthetic."""

from http.server import ThreadingHTTPServer
from pathlib import Path
import secrets
import re
import shutil
import sys
import tempfile
import threading
import unittest

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1] / 'api' / '_clinic'
sys.path.insert(0, str(ROOT))
import operating_changes
import portal


def row(choice='cover', **data):
    common = dict(date='2041-12-23', service='dental', kind=choice,
                  start='', end='', provider='', place='', phone='')
    if choice == 'cover':
        common.update(start='08:00', end='11:00', provider='Lékař Modelový',
                      place='Testovací ulice 7', phone='000 000 000')
    return dict(common, **data)

def draft(*rows):
    return dict(title='Vánoční provoz – test', intro='Pouze testovací údaje.',
                terms='Před návštěvou zavolejte.', confirmed=False,
                entries=list(rows) or [row()])

class OperatingChangesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=shutil.which('chromium'))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.app = portal.serve(ROOT, {'bind': '127.0.0.1', 'port': 0}, folder=Path(temp))
        threading.Thread(target=ThreadingHTTPServer.serve_forever,
                         args=(self.app, 0.02), daemon=True).start()
        self.addCleanup(self.app.server_close)
        self.addCleanup(self.app.shutdown)
        self.token, self.owner = self.account('owner')

    def account(self, username, permissions=()):
        raw = dict(username=username, email=username+'@example.test', phone='777123451',
                   password=secrets.token_urlsafe(24), name='Zkušební účet', role='Recepční')
        if username == 'owner':
            return self.app.auth.register(raw, bootstrap=True, start_session=True)
        uid = self.app.auth.register(raw)['id']
        self.app.auth.update(self.owner['id'], dict(id=uid, status='active', permissions=list(permissions)))
        return self.app.auth.login(raw)

    def page(self, token=None):
        context = self.browser.new_context(viewport={'width': 390, 'height': 820}, locale='cs-CZ')
        self.addCleanup(context.close)
        context.route('**/*', lambda route: route.continue_()
                      if route.request.url.startswith(self.app.origin+'/') else route.abort())
        if token:
            context.add_cookies([dict(name='ambroz_sid', value=token, url=self.app.origin)])
        p = context.new_page()
        p.set_default_timeout(6000)
        return p

    def request(self, page, method, data=None, path='/api/operating-changes'):
        return page.request.fetch(self.app.origin+path, method=method, data=data,
                                  headers={'Origin': self.app.origin})

    def test_api_permissions_validation_and_revision(self):
        anon = self.page()
        self.assertEqual(self.request(anon, 'GET').status, 401)
        viewer, _ = self.account('viewer', ['agenda'])
        self.assertEqual(self.request(self.page(viewer), 'GET').status, 403)
        self.assertEqual(self.request(self.page(viewer), 'GET',
                                     path='/zastupy/tisk?draft=invalid&revision=0').status, 403)
        token, editor = self.account('editor', ['agenda','edit_agenda'])
        p = self.page(token)
        payload = dict(uid=editor['id'], revision=0,
                       action=dict(id='', draft=draft(row(end='07:55'))))
        self.assertEqual(self.request(p, 'POST', payload).status, 400)
        payload['action']['draft'] = draft(row(date='2041-02-29'))
        self.assertEqual(self.request(p, 'POST', payload).status, 400)
        payload['action']['draft'] = draft(row('closed', start='08:00'))
        self.assertEqual(self.request(p, 'POST', payload).status, 400)
        payload['action']['draft'] = draft()
        payload['uid'] = self.owner['id']
        self.assertEqual(self.request(p, 'POST', payload).status, 403)
        payload['uid'] = editor['id']
        saved = self.request(p, 'POST', payload)
        self.assertEqual(saved.status, 200, saved.text())
        obj = saved.json()
        self.assertEqual(self.request(p, 'POST', payload).status, 409)
        self.assertEqual(operating_changes.for_day(self.app.data, self.owner['id'], '2041-12-23'), [])
        payload['revision'] = obj['revision']
        payload['action']['id'] = obj['selected']
        payload['action']['draft']['confirmed'] = True
        self.assertEqual(self.request(p, 'POST', payload).status, 200)
        rows = operating_changes.for_day(self.app.data, self.owner['id'], '2041-12-23')
        self.assertEqual(rows, [dict(date='2041-12-23', service='dental', kind='cover',
                                     start='08:00', end='11:00', provider='Lékař Modelový')])
        self.assertEqual(self.request(p, 'GET', path=f"/zastupy/tisk?draft={obj['selected']}&revision=1").status, 409)
        payload['revision'] += 1
        payload['action'] = dict(remove=obj['selected'])
        after = self.request(p, 'POST', payload)
        self.assertEqual(after.status, 200)
        self.assertEqual(after.json()['drafts'], [])
        self.assertEqual(operating_changes.for_day(self.app.data, self.owner['id'], '2041-12-23'), [])

    def test_mobile_editor_and_print_from_saved_data(self):
        p = self.page(self.token)
        p.goto(self.app.origin+'/')
        p.click('.tile[href="#zastupy"]')
        p.locator('[name=title]').fill('Vánoční provoz <dovolena>')
        p.locator('[name=terms]').fill('Před návštěvou volejte & ověřte dostupnost.')
        entry = p.locator('[data-entry]').first
        for key, value in row().items():
            if key not in ('kind', 'service'):
                entry.locator(f'[name={key}]').fill(value)
        p.click('#ocAdd')
        second = p.locator('[data-entry]').nth(1)
        second.locator('[name=kind]').select_option('closed')
        second.locator('[name=service]').select_option('hygiene')
        expect(second.locator('[name=phone]')).to_be_hidden()
        second.locator('[name=date]').fill('2041-12-31')
        expect(p.locator('#ocOutput')).to_be_hidden()
        p.click('#ocSave')
        expect(p.locator('#ocStatus')).to_contain_text('Uloženo')
        for field in ('#ocWeb','#ocFb'):
            expect(p.locator(field)).to_have_value(
                re.compile(r'23\. 12\. 2041.*000 000 000.*31\. 12\. 2041.*Dentální hygiena', re.DOTALL))
        p.locator('#ocOutput summary').click()
        expect(p.locator('#ocHtml')).to_have_value(re.compile(r'&lt;dovolena&gt;.*&amp;', re.DOTALL))
        self.assertLessEqual(p.evaluate('document.documentElement.scrollWidth'), 390)
        with p.expect_popup() as popup:
            p.get_by_role('link', name='Otevřít černobílý tisk A4').click()
        printer = popup.value
        expect(printer.locator('h1')).to_have_text('Vánoční provoz <dovolena>')
        expect(printer.locator('li')).to_have_count(2)
        expect(printer.locator('.terms')).to_contain_text('ověřte dostupnost')
        self.assertIn(b'%PDF', printer.pdf(prefer_css_page_size=True)[:8])
        p.reload()
        expect(p.locator('#ocWeb')).to_have_value(re.compile('000 000 000'))
        p.locator('[name=terms]').fill('Upravené podmínky.')
        expect(p.locator('#ocOutput')).to_be_hidden()
        p.click('#ocSave')
        expect(p.locator('#ocFb')).to_have_value(re.compile('Upravené podmínky.'))


class OperatingChangesModelTest(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = portal.Stored(folder/'klinika.db')
        self.actor = 8

    def change(self, value, revision=0, key=''):
        return operating_changes.change(self.store, self.actor, revision, dict(id=key, draft=value))

    def test_one_saved_source_for_every_export(self):
        model = draft(
            row('closed', service='hygiene', date='2041-12-31'),
            row(start='09:15', end='10:45', phone='+420000000000'))
        model.update(title='Zkušební <návštěvy>', terms='Podmínka & kontrola.')
        created = self.change(model)
        identifier = created['selected']
        data = operating_changes.read(self.store, self.actor)['drafts'][0]
        self.assertEqual(data['id'], identifier)
        self.assertEqual([x['date'] for x in data['entries']], ['2041-12-23','2041-12-31'])
        previews = operating_changes.exports(data)
        for key in ('web','facebook','webHtml'):
            self.assertIn('09:15–10:45', previews[key])
            self.assertIn('+420 000 000 000', previews[key])
            self.assertIn('Dentální hygiena: Neordinujeme', previews[key])
        self.assertIn('&lt;návštěvy&gt;', previews['webHtml'])
        self.assertIn('Podmínka &amp; kontrola.', previews['webHtml'])
        self.assertNotIn('<návštěvy>', previews['webHtml'])
        printable = operating_changes.print_page(data)
        for value in ('size:A4 portrait','Zkušební &lt;návštěvy&gt;', '+420 000 000 000',
                      'Podmínka &amp; kontrola.', 'document.getElementById'):
            self.assertIn(value, printable)
        self.assertNotIn('Lékař Modelový', operating_changes.print_page(
            self.change(dict(model,entries=[row('closed')]),1,identifier)['drafts'][0]))
        self.assertEqual(operating_changes.read(self.store, self.actor+1), {'revision':0,'drafts':[]})

    def test_confirmed_projection_and_stale_writes(self):
        model = draft(row('closed', service='hygiene'),
                                          row())
        first = self.change(model)
        self.assertEqual(operating_changes.for_day(self.store,self.actor,'2041-12-23'), [])
        with self.assertRaises(operating_changes.Conflict):
            self.change(model)
        model['confirmed'] = True
        second = self.change(model, first['revision'], first['selected'])
        result = operating_changes.for_day(self.store,self.actor,'2041-12-23')
        self.assertEqual([x['kind'] for x in result], ['cover','closed'])
        self.assertEqual(set(result[0]), {'date','service','kind','start','end','provider'})
        self.assertEqual(operating_changes.for_day(self.store,self.actor,'2041-12-24'), [])
        operating_changes.change(self.store,self.actor,second['revision'],dict(remove=first['selected']))
        self.assertEqual(operating_changes.for_day(self.store,self.actor,'2041-12-23'), [])

    def test_rejects_bad_dates_hours_and_duplicate_without_partial_saves(self):
        entries = [
            [row(date='2041-02-29')],
            [row(start='12:30', end='11:00')],
            [row(phone='neveřejná čísla')],
            [row('closed', phone='000 000 000')],
            [row(), row()],
        ]
        for rows in entries:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.change(draft(*rows))
        self.assertEqual(operating_changes.read(self.store, self.actor), {'revision':0,'drafts':[]})
