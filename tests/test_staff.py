"""Private roster migration and administrator privileges with synthetic data only."""
import json
import os
from pathlib import Path
import secrets
import shutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1] / 'api' / '_clinic'
sys.path.insert(0, str(ROOT))
import access
import portal
import shared_team
import staff
import vercel_state


class StaffMigrationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = portal.Stored(Path(temp.name) / 'data.db')
        env = patch.dict(os.environ, CLINIC_STAFF_IMPORT=json.dumps([
            ['První Osoba', 'Asistence'], ['První Osoba', 'Recepce']]))
        env.start()
        self.addCleanup(env.stop)

    def test_existing_database_is_preserved_and_import_runs_once(self):
        team = dict(staff=[dict(id=k, name=name, role=role, archived=False)
                           for k, (name, role) in staff.SAMPLES.items()],
                    entries=[dict(person=k, id='e'+k) for k in staff.SAMPLES],
                    leave=[dict(person=k, id='l'+k) for k in staff.SAMPLES],
                    approvedDates={'2025-01': True})
        team['staff'][1]['name'] = 'Změněná Osoba'
        team['staff'].append(dict(id='manual', name=staff.SAMPLES['a'][0],
                                  role=staff.SAMPLES['a'][1], archived=True))
        before = dict(team=team, tasks=[dict(id='x', person='a'), dict(id='y', person='b')],
                      crewNames={'O':'Plánovaná Osoba'}, purchaseCart=[], other=[12])
        self.store.put(1, manager=before)
        model, rev = access.manager(self.store, 1)
        self.assertEqual(self.store.get(1,'manager'), before)
        self.assertEqual([r['person'] for r in model['tasks']], ['', 'b'])
        self.assertEqual(model['team']['entries'], [dict(person='b', id='eb')])
        self.assertEqual(model['team']['leave'], [dict(person='b', id='lb')])
        self.assertEqual(model['team']['approvedDates'], team['approvedDates'])
        people = model['team']['staff']
        self.assertEqual(len({s['id'] for s in people}),4)
        self.assertEqual(people[:2], [team['staff'][1],team['staff'][-1]])
        view = shared_team.read(model,'team',False)
        self.assertEqual(len(view['current']),3)
        self.assertTrue(all(set(s)=={'name','role'} for s in view['current']))
        self.assertEqual([i['name'] for i in view['items'] if i['named']],['Plánovaná Osoba'])
        with self.assertRaises(access.Conflict):
            access.persist(self.store, 1, rev, before, {})
        version = access.persist(self.store, 1, rev, model, {})
        self.assertEqual(version, 1)
        backup = self.store.get(1,'pilot-team-backup')
        self.assertEqual(len(backup['staff']),5)
        self.assertNotIn('backup',str(model))
        self.assertEqual(access.manager(self.store,1), (model, version))
        people.pop()
        version = access.persist(self.store,1,version,model,{})
        self.assertEqual(access.manager(self.store,1), (model, version))
        self.assertEqual(self.store.get(1,'pilot-team-backup'), backup)
        self.assertEqual(model['other'],[12])

    def test_invalid_or_duplicate_records_cannot_merge_names(self):
        for raw in ('[["One", "Role"], ["one", "Role"]]','["Incomplete"]','[["<x>", "Role"]]'):
            with patch.dict(os.environ, CLINIC_STAFF_IMPORT=raw), self.assertRaises(ValueError):
                staff.initial()


class SecondAdministratorTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.app = app = portal.serve(ROOT, {'bind':'127.0.0.1','port':0}, folder=self.folder)
        threading.Thread(target=portal.ThreadingHTTPServer.serve_forever,args=(app,0.03),daemon=True).start()
        self.addCleanup(app.server_close)
        self.addCleanup(app.shutdown)
        self.owner = dict(username='owner',email='owner@example.test',name='Správce',role='Test',
                          phone='777123456',password=secrets.token_urlsafe(24))
        self.token, self.me = app.auth.register(self.owner, bootstrap=True, start_session=True)
        self.second = dict(self.owner,username='second',name='Další Osoba',role='Správce',
                           email='second@example.test',admin=True,owner=True,coadmin=True)
        self.target = app.auth.register(self.second)
        self.grant = dict(id=self.target['id'], username='second', previous='pending',
                          grant=True, password=self.owner['password'])

    def test_only_confirmed_owner_can_assign_second_admin(self):
        auth = self.app.auth
        self.assertFalse(self.target['admin'])
        self.assertNotIn('phone',auth.users()[0])
        with self.assertRaises(ValueError):
            auth.update(self.me['id'], dict(id=self.target['id'],admin=True))
        for token, changes in (('invalid',{}),(self.token,dict(password='wrong')),
                               (self.token,dict(username='wrong')),(self.token,dict(previous='active'))):
            with self.assertRaises(ValueError):
                auth.coadmin(self.me['id'],token,dict(self.grant,**changes))
        auth.coadmin(self.me['id'],self.token,self.grant)
        token, active = auth.login(self.second)
        self.assertTrue(active['admin'])
        self.assertFalse(active['owner'])
        self.assertEqual(auth.owner_id(),self.me['id'])
        vercel_state._check_owner(self.folder)
        auth.set_registration(active['id'], False)
        with self.assertRaises(ValueError):
            auth.update(active['id'], dict(id=self.me['id'],status='disabled'))
        with self.assertRaises(ValueError):
            auth.coadmin(active['id'],token,dict(self.grant,id=self.me['id'],username='owner'))
        auth.coadmin(self.me['id'],self.token,dict(self.grant,previous='active',grant=False))
        self.assertIsNone(auth.user(token))
        self.assertTrue(auth.user(self.token)['admin'])
        self.assertEqual([e['status'] for e in auth.history()],['revoke_admin','closed','grant_admin'])

    def test_mobile_approval_and_shared_workspace(self):
        with sync_playwright() as pw, pw.chromium.launch(executable_path=shutil.which('chromium')) as browser:
            def session(token):
                page=browser.new_page(viewport={'width':360,'height':780},is_mobile=True,has_touch=True)
                page.set_default_timeout(6000)
                page.context.add_cookies([dict(name='ambroz_sid', value=token, url=self.app.origin)])
                return page
            p=session(self.token)
            p.goto(self.app.origin+'/#ucty')
            p.click('[data-rights]')
            p.click('#coadmin')
            p.check('#dlg [name=verified]')
            p.fill('#dlg [name=password]',self.owner['password'])
            p.click('#dlg [type=submit]')
            expect(p.locator('[data-revoke]')).to_be_visible()
            with p.expect_response('**/api/persist'):
                p.goto(self.app.origin+'/vedeni#zamestnanci')
            other=session(self.app.auth.login(self.second)[0])
            with other.expect_response('**/api/persist'):
                other.goto(self.app.origin+'/vedeni#zamestnanci')
            other.get_by_role('button',name='Přidat zaměstnance').click()
            other.fill('#modalForm [name=name]','Nová Osoba')
            other.fill('#modalForm [name=role]','Recepční')
            with other.expect_response('**/api/persist') as saved:
                other.click('#modalForm [type=submit]')
            self.assertEqual(saved.value.status,200)
            p.reload()
            expect(p.locator('.tm-staff')).to_contain_text('Nová Osoba')
            self.assertIsNone(self.app.data.get(self.target['id'],'manager'))
            self.assertEqual(other.request.get(self.app.origin+'/api/users').status,200)
