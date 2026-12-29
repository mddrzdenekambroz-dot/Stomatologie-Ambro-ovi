"""Today board projection, role boundaries and an actual browser edit."""
from datetime import date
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
import access
import daily
import portal
import shared_shifts

DAY = date(2026, 12, 21)


def fixture():
    return dict(mode=2, crewNames={'S1':'Testovací Lékař'},
                visits={'sensitive':'HIDDEN PATIENT DATA'},
                team=dict(pilotRemoved=True, staff=[
                    dict(id='one', name='První Osoba', role='Recepční', phone='777222333'),
                    dict(id='two', name='Druhá Osoba', role='Recepční')],
                    leave=[dict(id='l1', person='one', start=DAY.isoformat(), end=DAY.isoformat(),
                                status='approved', reason='HIDDEN LEAVE'),
                           dict(id='l2', person='two', start=DAY.isoformat(), end=DAY.isoformat(),
                                status='pending')]),
                tasks=[dict(id='t1', title='Pacient: HIDDEN PRIVATE', person='one',
                            due=DAY.isoformat(), project=False),
                       dict(id='t2', title='Není dnes', due='2026-12-22', project=False)])


class DailyTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(shared_shifts, 'today', return_value=DAY))

    def test_scoped_projection_and_nothing_inferred(self):
        model = fixture()
        minimal = daily.project(model, [], DAY)
        self.assertNotIn('absenceCount', minimal)
        self.assertNotIn('tasks', minimal)
        self.assertNotIn('plannedPerson', minimal['schedule'][0])
        self.assertEqual(minimal['exceptions'], [])
        rich = daily.project(model, [], DAY, leave=True, team=True, tasks=True)
        self.assertEqual(rich['absenceCount'], 1)
        self.assertEqual(rich['schedule'][0]['plannedPerson'], 'Testovací Lékař')
        self.assertEqual(len(rich['tasks']), 1)
        self.assertEqual(rich['tasks'][0]['role'], 'Recepční')
        self.assertNotIn('HIDDEN', json.dumps(rich))
        self.assertNotIn('777222333', json.dumps(rich))

    def test_future_planner_is_not_presented_as_today(self):
        model = fixture()
        model['mode'] = 6
        snapshot = daily.project(model, [], DAY)
        self.assertEqual(snapshot['scheduleStatus'], 'planned')
        self.assertEqual(snapshot['schedule'], daily.project(fixture(), [], DAY)['schedule'])

    def test_check_key_scope_status_and_day(self):
        model = fixture()
        rows = []
        record = dict(kind='gap', slot='S1', assignee='R1', status='working')
        daily.change(model, rows, DAY, record)
        with self.assertRaises(ValueError):
            daily.change(model, rows, DAY, record)
        with self.assertRaises(ValueError):
            daily.change(model, rows, DAY, {**record, 'slot': 'S2'})
        with self.assertRaises(ValueError):
            daily.change(model, rows, DAY, {**record, 'status': '<script>'})
        with self.assertRaises(ValueError):
            daily.change(model, rows, date(2026,12,22), {'id':rows[0]['id'],'remove':True})
        self.assertNotIn('id', daily.project(model, rows, DAY)['exceptions'][0])


class DailyBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=shutil.which('chromium'))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        self.enterContext(patch.object(shared_shifts, 'today', return_value=DAY))
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = self.app = portal.serve(ROOT, {'bind':'127.0.0.1','port':0}, folder=folder)
        threading.Thread(target=app.serve_forever,args=(.05,),daemon=True).start()
        self.addCleanup(app.server_close)
        self.addCleanup(app.shutdown)
        account = dict(username='spravce',email='admin@example.test',name='Test',phone='777123456',
                       password=secrets.token_urlsafe(24),role='Správce')
        token, _ = app.auth.register(account, bootstrap=True, start_session=True)
        with access._transaction(app.data, True) as db:
            access._put(db, app.auth.owner_id(), 'manager', fixture())
        ctx = self.browser.new_context(viewport={'width':360,'height':780},is_mobile=True,has_touch=True)
        self.addCleanup(ctx.close)
        ctx.add_cookies([dict(name='ambroz_sid',value=token,url=app.origin)])
        self.p = ctx.new_page()

    def test_board_mount_and_save(self):
        p = self.p
        p.goto(self.app.origin + '/')
        p.get_by_role('link', name='Dnes na klinice', exact=False).click()
        expect(p.get_by_role('heading',name='Obsazení ordinací')).to_be_visible()
        expect(p.get_by_text('V plánu: Testovací Lékař')).to_be_visible()
        expect(p.get_by_text('Schválené absence v evidenci dnes:')).to_contain_text('1')
        p.get_by_text('Přidat provozní výjimku').click()
        form=p.locator('#dailyAdd')
        form.locator('[name=kind]').select_option('gap')
        form.locator('[name=slot]').select_option('S1')
        form.locator('[name=assignee]').select_option('R1')
        form.locator('[name=status]').select_option('working')
        with p.expect_response('**/api/today') as response:
            form.get_by_role('button',name='Přidat výjimku').click()
        self.assertEqual(response.value.status,200)
        expect(p.get_by_text('Nepokrytá směna / asistence · Stomatologie · ordinace 1')).to_be_visible()
        expect(p.get_by_text('Odpovídá: Ranní recepce')).to_be_visible()
        p.reload()
        expect(p.locator('.pill').get_by_text('Řeší se',exact=True)).to_be_visible()
        self.assertNotIn('HIDDEN',p.content())


class DailyHTTPTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(shared_shifts, 'today', return_value=DAY))
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = portal.serve(ROOT, {'bind':'127.0.0.1','port':0}, folder=folder)
        threading.Thread(target=self.app.serve_forever,args=(.05,),daemon=True).start()
        self.addCleanup(self.app.server_close)
        self.addCleanup(self.app.shutdown)
        admin = dict(username='spravce', email='admin@example.test', name='Test', phone='777123456',
                     password=secrets.token_urlsafe(24), role='Správce')
        self.token, self.admin = self.app.auth.register(admin, bootstrap=True, start_session=True)
        with access._transaction(self.app.data, True) as db:
            access._put(db, self.app.auth.owner_id(), 'manager', fixture())

    def request(self, token, post=None):
        from urllib.request import Request, urlopen
        from urllib.error import HTTPError
        r = Request(self.app.origin + '/api/today',
                    headers={'Cookie':'ambroz_sid='+token, 'Origin':self.app.origin,
                             'Content-Type':'application/json'},
                    data=json.dumps(post).encode() if post is not None else None)
        try:
            with urlopen(r, timeout=4) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def test_confirmed_schedule_is_visible_but_public_contact_is_not(self):
        import operating_changes
        owner = self.app.auth.owner_id()
        draft = dict(title='Celoplošný modelový rozpis', intro='Poznámka k publikaci',
                     terms='Podmínky publikace', confirmed=False,
                     entries=[dict(date=DAY.isoformat(), service='dental', kind='cover',
                                   start='08:00', end='11:00', provider='Testovací zástup',
                                   place='U Zkoušky 1', phone='999000123')])
        saved = operating_changes.change(self.app.data, owner, 0, dict(id='', draft=draft))
        draft_id = saved['selected']
        self.assertEqual(self.request(self.token)[1]['changes'], [])
        draft['confirmed'] = True
        operating_changes.change(self.app.data, owner, 1, dict(id=draft_id, draft=draft))
        status, board = self.request(self.token)
        self.assertEqual(status, 200)
        self.assertEqual(board['changes'], [dict(date=DAY.isoformat(), service='dental',
                         kind='cover', start='08:00', end='11:00', provider='Testovací zástup')])
        self.assertNotIn('999', json.dumps(board['changes']))
        self.assertNotIn('place', board['changes'][0])

    def test_scoped_http_access_and_stale_edits(self):
        employee = dict(username='recepce',email='recipient@example.test',name='Recepce Test',
                        phone='777222222',password=secrets.token_urlsafe(24),role='Recepční')
        created = self.app.auth.register(employee)
        uid = created['id']
        self.app.auth.update(self.admin['id'],dict(id=uid,status='active',permissions=[]))
        token, _ = self.app.auth.login(dict(username=employee['username'],password=employee['password']))
        self.assertEqual(self.request(token)[0],403)
        self.app.auth.update(self.admin['id'],dict(id=uid,permissions=['agenda']))
        status,board = self.request(token)
        self.assertEqual(status,200)
        self.assertFalse(board['edit'])
        self.assertNotIn('absenceCount',board)
        self.assertNotIn('tasks',board)
        self.assertNotIn('plannedPerson',board['schedule'][0])
        entry = dict(revision=board['revision'],date=board['date'],uid=uid,
                     action=dict(kind='cover',slot='S1',assignee='A',status='open'))
        self.assertEqual(self.request(token,entry)[0],403)
        self.app.auth.update(self.admin['id'],dict(id=uid,permissions=['agenda','edit_agenda','leave']))
        self.assertEqual(self.request(token,{**entry,'date':'2026-12-20'})[0],409)
        status,board = self.request(token,entry)
        self.assertEqual(status,200)
        self.assertEqual(board['absenceCount'],1)
        self.assertEqual(board['exceptions'][0]['assignee'],'Asistence A')
        self.assertEqual(self.request(token,entry)[0],409)
