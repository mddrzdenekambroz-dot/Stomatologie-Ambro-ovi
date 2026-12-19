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

    def corrected_roster(self):
        os.environ['CLINIC_STAFF_IMPORT'] = json.dumps([
            ['První Osoba', 'Asistence a recepce', ['Asistence', 'Recepce']],
            ['Druhá Osoba', 'Recepce']])

    def test_corrected_first_import_does_not_restore_edits_or_deletions(self):
        self.corrected_roster()
        model = dict(team=staff.initial(), tasks=[])
        roster = model['team']['staff']
        self.assertCountEqual([(s['name'], s['role']) for s in roster],
                              [('První Osoba', 'Asistence a recepce'), ('Druhá Osoba', 'Recepce')])
        revision = access.persist(self.store, 1, 0, model, {})
        roster[:] = [s for s in roster if s['name'] == 'První Osoba']
        roster[0].update(role='Odlišná pozice', archived=True)
        revision = access.persist(self.store, 1, revision, model, {})
        self.assertEqual(access.manager(self.store, 1), (model, revision))
        roster.clear()
        revision = access.persist(self.store, 1, revision, model, {})
        self.assertEqual(access.manager(self.store, 1), (model, revision))

    def test_partial_or_manual_pair_is_never_guessed(self):
        self.corrected_roster()
        first = dict(id=secrets.token_hex(12), name='První Osoba', role='Asistence', archived=False)
        manual = dict(first, id='manual', role='Recepce')
        for rows in ([first], [first, manual], [first, dict(manual, id=first['id'])]):
            with self.subTest(count=len(rows), last=rows[-1]['id']):
                model = dict(team=dict(staff=[dict(s) for s in rows], pilotRemoved=True, staffImported=True))
                self.assertFalse(staff.prepare(model))
                self.assertEqual(model['team']['staff'], rows)

    def test_merge_previously_imported_pair_preserves_history_and_other_people(self):
        def person(name, role):
            return dict(id=secrets.token_hex(12), name=name, role=role, archived=False)

        one, two = [person('První Osoba', role) for role in ('Asistence', 'Recepce')]
        unrelated = [person('První Osoba', 'Údržba'), person('Druhá Osoba', 'Recepce')]
        rows = [one, two, *unrelated]
        team = dict(staff=rows, pilotRemoved=True, staffImported=True, approvedDates={'2025-03': True},
                    entries=[dict(id=f'e{i}', person=s['id'], date=f'2025-03-0{i+1}',
                                  start='08:00', end='16:00') for i, s in enumerate(rows)],
                    leave=[dict(id=f'l{i}', person=s['id'], start=f'2025-04-0{i+1}',
                                end=f'2025-04-0{i+1}', status='approved') for i, s in enumerate(rows)])
        before = dict(team=team, tasks=[dict(id=f't{i}', person=s['id'], project=bool(i % 2))
                                       for i, s in enumerate(rows)])
        self.store.put(1, manager=before, **{'pilot-team-backup': {'old': True}})
        self.corrected_roster()
        model, rev = access.manager(self.store, 1)
        self.assertEqual(self.store.get(1, 'manager'), before)
        with self.assertRaises(access.Conflict):
            access.persist(self.store, 1, rev, before, {})
        self.assertEqual(self.store.get(1, 'manager'), before)
        updated = model['team']
        merged, = [s for s in updated['staff'] if s['role'] == 'Asistence a recepce']
        self.assertIn(merged['id'], [one['id'], two['id']])
        self.assertCountEqual(updated['staff'], [merged, *unrelated])
        self.assertEqual(updated['approvedDates'], team['approvedDates'])
        for original, result in [(team['entries'], updated['entries']),
                                 (team['leave'], updated['leave']), (before['tasks'], model['tasks'])]:
            self.assertCountEqual(result, [dict(r, person=merged['id']) for r in original[:2]] + original[2:])
        revision = access.persist(self.store, 1, rev, model, {})
        self.assertGreater(revision, rev)
        self.assertEqual(access.manager(self.store, 1), (model, revision))
        self.assertEqual(self.store.get(1, 'pilot-team-backup'), {'old': True})
        backup = self.store.get(1, 'staff-merge-backup')
        self.assertCountEqual(backup['staff'], [one, two])
        self.assertNotIn('backup', str(model))
        merged['role'] = 'Změněná pozice'
        revision = access.persist(self.store, 1, revision, model, {})
        self.assertEqual(access.manager(self.store, 1), (model, revision))
        self.assertEqual(self.store.get(1, 'staff-merge-backup'), backup)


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

    def login_second(self):
        mail = self.app.auth.login(self.second)
        self.assertEqual(mail.email, self.second['email'])
        return self.app.auth.finish_login(mail.challenge, mail.code)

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
        token, active = self.login_second()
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
            other=session(self.login_second()[0])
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
