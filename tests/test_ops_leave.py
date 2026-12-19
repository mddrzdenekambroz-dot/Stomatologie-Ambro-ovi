"""Synthetic vacation requests and concurrent changes to the manager calendar."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api' / '_clinic'))
import access
from collaboration import Rejected
import ops_leave
from workday import Context


class VacationTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict('os.environ', CLINIC_STAFF_IMPORT=''))
        self.now = int(datetime(2027, 1, 4, tzinfo=timezone.utc).timestamp())
        self.active = {i: dict(id=i, name=n, role='Test', admin=i in (1, 4),
            email='private@example.test', permissions=[]) for i, n in enumerate(
            ('Vedoucí', 'Alice', 'Bára', 'Správce', 'Cyril'), 1)}
        self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute('CREATE TABLE state(owner, kind, value, PRIMARY KEY(owner,kind))')
        self.period = dict(action='submit',start='2027-07-05',end='2027-07-07')

    def context(self, who, data=None):
        return Context(self.db, self.active[who], 1, self.active, self.now, 'volno', data)

    def visit(self, who, data=None):
        with self.db:
            self.db.execute('BEGIN')
            return ops_leave.handle(self.context(who,data))

    def plan(self, **fields):
        team = dict(staff=[dict(id=str(i),name=p['name'],role=p['role']) for i,p in self.active.items()],
                    entries=[],leave=[],pilotRemoved=True)
        team.update(fields)
        access._put(self.db,1,'manager',dict(team=team,private='owner-secret'))

    def test_owner_requires_second_admin_and_cannot_forge_applicant(self):
        self.active.pop(4)
        own = self.visit(1, self.period)
        self.assertFalse(own['otherAdmin'])
        self.assertEqual(ops_leave.summary(self.context(1))['volno'],0)
        self.assertEqual(own['requests'][0]['days'],1)
        for action in ('approved','rejected'):
            with self.assertRaises(Rejected):
                self.visit(1,dict(action=action,id=1))
        with self.assertRaises(Rejected):
            self.visit(2,dict(self.period,applicant=5))
        self.active[4] = dict(self.active[1],id=4,name='Správce')
        self.visit(4,dict(action='approved',id=1,revision=0))
        approved = self.visit(1)['requests'][0]
        self.assertFalse(approved['linked'])
        self.assertEqual(approved['status'],'approved')
        self.assertIsNone(access._load(self.db,1)[0])

    def test_approval_updates_roster_once_and_keeps_notes_private(self):
        self.plan()
        self.visit(2, dict(self.period,cover=3,note='personal-note'))
        self.assertEqual(ops_leave.summary(self.context(1))['volno'],1)
        self.assertEqual(self.visit(3)['requests'],[])
        m = self.visit(1)
        ids = {p['name']:p['id'] for p in m['roster']}
        decision = dict(action='approved',id=1,revision=m['revision'],card=ids['Alice'],
                        coverCard=ids['Bára'],reply='review-note')
        for bad in (dict(card=ids['Cyril']),dict(coverCard=ids['Alice']),dict(revision=7)):
            with self.assertRaises(Rejected):
                self.visit(1,dict(decision,**bad))
        self.visit(1,decision)
        with self.assertRaises(Rejected):
            self.visit(1,decision)
        model,revision = access._load(self.db,1)
        self.assertEqual(revision,1)
        leave, = model['team']['leave']
        self.assertEqual((leave['person'],leave['status']),('2','approved'))
        self.assertEqual(model['private'],'owner-secret')
        self.assertTrue(self.visit(2)['requests'][0]['linked'])
        self.assertEqual(self.visit(2)['requests'][0]['reply'],'review-note')
        self.assertEqual(self.visit(3)['covers'][0]['name'],'Alice')
        self.assertFalse(self.visit(5)['covers'])
        for value in (self.visit(3),self.visit(5),model['team']):
            for hidden in ('personal-note','review-note','owner-secret','private@example.test'):
                self.assertNotIn(hidden,json.dumps(value))
        leave['status']='cancelled'
        access._put(self.db,1,'manager',model)
        self.assertEqual(self.visit(2)['requests'][0]['status'],'cancelled')
        self.assertFalse(self.visit(3)['covers'])
        self.visit(2,self.period)

    def test_attendance_and_manager_leave_conflicts_are_atomic(self):
        self.plan(entries=[dict(person='2',date=self.period['end'])])
        self.visit(2,dict(self.period,cover=3))
        cards = {p['name']:p['id'] for p in self.visit(1)['roster']}
        decision = dict(action='approved',id=1,revision=0,card=cards['Alice'],coverCard=cards['Bára'])
        with self.assertRaises(ValueError):
            self.visit(1,decision)
        for member in ('2','3'):
            self.plan(leave=[dict(person=member,id='conflict',status='pending',**self.period)])
            with self.assertRaises((ValueError,Rejected)):
                self.visit(1,decision)
            model, rev = access._load(self.db,1)
            self.assertEqual(rev,0)
            self.assertEqual(len(model['team']['leave']),1)
        self.assertEqual(self.visit(2)['requests'][0]['status'],'pending')

    def test_cover_unavailable_and_withdrawal(self):
        self.visit(2,dict(self.period,cover=3))
        self.visit(3,self.period)
        approval = dict(action='approved',id=1,revision=0)
        for who in (1,3):
            with self.assertRaises(Rejected):
                self.visit(who,approval)
        with self.assertRaises(Rejected):
            self.visit(2,dict(action='withdrawn',id=2))
        self.visit(3,dict(action='withdrawn',id=2))
        self.visit(1,approval)
        with self.assertRaises(Rejected):
            self.visit(3,self.period)
        self.visit(5,dict(self.period,cover=3))
        with self.assertRaises(Rejected):
            self.visit(1,dict(approval,id=3))
        self.visit(1,dict(action='rejected',id=3,reply='Zkuste jiný termín.'))
        self.assertEqual(self.visit(5)['requests'][0]['status'],'rejected')
        with self.assertRaises(Rejected):
            self.visit(5,dict(action='withdrawn',id=3))

    def test_staff_import_mapping_stable_until_first_commit(self):
        roster = [['MDDr. Alice', 'Lékařka'], ['Ing. Bára', 'Hygienistka']]
        self.enterContext(patch.dict('os.environ', CLINIC_STAFF_IMPORT=json.dumps(roster)))
        self.plan(staff=[])
        self.visit(2,self.period)
        cards = self.visit(1)['roster']
        self.assertEqual(len(cards), 2)
        approval = dict(action='approved',id=1,revision=0,card=cards[0]['id'])
        with self.assertRaises(Rejected):
            self.visit(1,dict(approval,card=cards[1]['id']))
        self.plan(staff=[], approvedDates={'2027-07':'2027-08-01'})
        with self.assertRaises(Rejected):
            self.visit(1,approval)
        self.plan(staff=[])
        self.visit(1,approval)
        team = access._load(self.db,1)[0]['team']
        self.assertEqual(team['leave'][0]['person'],team['staff'][0]['id'])

    def test_dates_identity_and_double_click(self):
        for bad in (dict(end='2027-07-06'),dict(start='2027-06-31'),dict(start='2026-01-03'),
                    dict(cover=True),dict(cover=2),dict(cover=99),dict(note='x'*401)):
            with self.assertRaises(Rejected):
                self.visit(2,dict(self.period,**bad))
        self.visit(2,self.period)
        with self.assertRaises(Rejected):
            self.visit(2,self.period)
        self.assertEqual(len(self.visit(2)['requests']),1)
