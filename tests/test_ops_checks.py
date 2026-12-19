"""Prague room-day snapshots, authorization and safe concurrent updates."""
from datetime import datetime
from pathlib import Path
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api' / '_clinic'))
import ops_checks
from collaboration import Rejected
from workday import Context, PRAGUE


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.people = {i:dict(id=i, name=f'Test {i}', admin=i==1, permissions=[]) for i in range(1,4)}
        self.now = int(datetime(2028,6,1,23,59,tzinfo=PRAGUE).timestamp())
        self.base = dict(day='2028-06-01', revision=0)
        self.tick = dict(self.base, action='mark', room=1, slot='am', index=0, version=0, done=True)

    def ctx(self, uid=2, data=None):
        return Context(self.db, self.people[uid], 1, self.people, self.now, 'kontroly', data)

    def call(self, data=None, uid=2):
        with self.db:
            return ops_checks.handle(self.ctx(uid,data))

    def test_shared_marks_actor_and_corrective_audit(self):
        self.assertEqual(len(self.call()['rooms']), 2)
        self.assertEqual(ops_checks.summary(self.ctx()), {'kontroly':0})
        self.call(self.tick)
        self.assertEqual(ops_checks.summary(self.ctx()), {'kontroly':1})
        r = self.call(uid=3)['rooms']
        self.assertEqual(r[0]['marks']['am'][0], dict(name='Test 2', at=self.now, canUndo=False))
        self.assertIsNone(r[1]['marks']['am'][0])
        undo = dict(self.tick, version=1, done=False)
        with self.assertRaises(Rejected) as denied:
            self.call(undo, uid=3)
        self.assertEqual(denied.exception.status, 403)
        self.call(undo, uid=1)
        h = self.call(dict(action='history', day=self.base['day'], room=1))['archive']
        self.assertEqual([(e['name'],e['done']) for e in h['changes']], [('Test 1',False),('Test 2',True)])

    def test_day_and_template_frozen_after_first_mark(self):
        prev = self.call(self.tick)['rooms'][0]
        edit = dict(self.base, action='template', room=1, am=['Nová rána'], pm=['Nové večery'])
        with self.assertRaises(Rejected):
            self.call(edit)
        self.assertEqual(prev['lists'], self.call(edit, uid=1)['rooms'][0]['lists'])
        self.assertEqual(self.call()['templates'], [])
        self.now += 60
        m = self.call()
        self.assertEqual(m['day'],'2028-06-02')
        self.assertEqual(m['rooms'][0]['lists']['am'],edit['am'])
        self.assertEqual(m['rooms'][0]['marks']['am'], [None])
        self.assertEqual(ops_checks.summary(self.ctx()), {'kontroly':0})
        with self.assertRaises(Rejected) as stale:
            self.call(dict(self.tick, revision=1))
        self.assertEqual(stale.exception.status,409)
        self.call(dict(self.tick, revision=1, day=m['day']))
        self.assertEqual(ops_checks.summary(self.ctx()), {'kontroly':0})
        archive = self.call(dict(action='history', day=edit['day'], room=1))['archive']
        self.assertEqual(archive['changes'][0]['title'],prev['lists']['am'][0])
        self.now += 89*86400
        self.assertEqual(len(self.call()['history']),1)
        with self.assertRaises(Rejected):
            self.call(dict(action='history', day=edit['day'], room=1))

    def test_invalid_inputs_and_concurrent_changes(self):
        for bad in [dict(room=3),dict(room=True),dict(slot='day'),dict(done=1),dict(index=-1),
                    dict(index=True),dict(name='Someone'),dict(version=False),dict(uid=1)]:
            with self.assertRaises(Rejected):
                self.call(dict(self.tick, **bad))
        self.call(self.tick)
        for data in [self.tick, dict(self.tick, index=1)]:
            with self.assertRaises(Rejected) as stale:
                self.call(data, uid=3)
            self.assertEqual(stale.exception.status,409)
        self.assertEqual(self.call()['rooms'][0]['version'],1)

    def test_admin_room_count_and_template_validation(self):
        config = dict(self.base, action='rooms', count=6)
        with self.assertRaises(Rejected):
            self.call(config)
        for invalid in [True, 7, 0]:
            with self.assertRaises(Rejected):
                self.call(dict(config,count=invalid),uid=1)
        for invalid in [['A',' a '],[],['x'*101],['x']*13]:
            with self.assertRaises(Rejected):
                self.call(dict(self.base,action='template',room=1,am=invalid,pm=['Večer']),uid=1)
        self.assertEqual(len(self.call(config, uid=1)['rooms']), 6)
        with self.assertRaises(Rejected):
            self.call(config, uid=1)
        self.call(dict(self.tick, revision=1, room=6))
        with self.assertRaises(Rejected):
            self.call(dict(config,count=2,revision=1),uid=1)
