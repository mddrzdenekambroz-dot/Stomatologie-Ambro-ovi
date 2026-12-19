"""Synthetic board visibility, timing and transaction invariants."""
from pathlib import Path
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api' / '_clinic'))
import ops_board as board
from collaboration import Rejected
from workday import Context


class BoardTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.people = {
            i: dict(id=i, name=f'Test {i}', admin=i in (1, 4), status='active',
                    permissions=['no_board'] if i == 3 else [])
            for i in range(1, 5)}
        self.now = 1800000000
        self.post = dict(action='publish', nonce='a'*32, title='Porada',
                         body='Nový termín', urgent=True, required=True)

    def ctx(self, uid, data=None):
        return Context(self.db, self.people[uid], 1, self.people, self.now, 'nastenka', data)

    def call(self, uid, data=None):
        with self.db:
            return board.handle(self.ctx(uid, data))

    def test_receipts_are_bound_to_actual_reader_and_remain_private(self):
        p = self.call(1, self.post)['items'][0]
        self.assertEqual([r['name'] for r in p['receipts']], ['Test 2', 'Test 4'])
        self.assertEqual(board.summary(self.ctx(1)), {'nastenka': 0})
        self.assertEqual(board.summary(self.ctx(2)), {'nastenka': 1})
        self.assertNotIn('receipts', self.call(2)['items'][0])
        confirm = dict(action='confirm', id=p['id'])
        for uid, data in [(1, confirm), (3, confirm), (2, dict(confirm, recipient=4))]:
            with self.assertRaises(Rejected):
                self.call(uid, data)
        first = self.call(2, confirm)['items'][0]['confirmed']
        self.now += 70
        self.assertEqual(first, self.call(2, confirm)['items'][0]['confirmed'])
        self.assertEqual(board.summary(self.ctx(2)), {'nastenka': 0})
        self.assertEqual(board.summary(self.ctx(4)), {'nastenka': 1})

    def test_only_active_recipients_are_reminded_after_24_hours(self):
        self.call(1, self.post)
        self.now += 86399
        self.assertFalse(board.overdue(self.ctx(1)))
        self.assertFalse(self.call(2)['items'][0]['overdue'])
        self.now += 1
        self.assertTrue(self.call(2)['items'][0]['overdue'])
        self.assertEqual(board.overdue(self.ctx(1)), {2, 4})
        self.people[3]['permissions'] = []
        self.people[2]['permissions'] = ['no_board']
        self.assertEqual(board.overdue(self.ctx(1)), {4})
        self.assertFalse(self.call(3)['items'][0]['pending'])
        self.assertFalse(self.call(1)['items'][0]['receipts'][0]['available'])
        self.people[4]['status'] = 'disabled'
        self.assertFalse(board.overdue(self.ctx(1)))

    def test_archive_preserves_history_and_stops_pending_confirmations(self):
        post = self.call(1, self.post)['items'][0]
        confirm = dict(action='confirm', id=post['id'])
        archive = dict(action='archive', id=post['id'])
        self.call(2, confirm)
        self.now += 90000
        with self.assertRaises(Rejected):
            self.call(2, archive)
        self.call(1, archive)
        self.assertFalse(self.call(2)['items'])
        self.assertFalse(board.overdue(self.ctx(1)))
        self.assertEqual(board.summary(self.ctx(4)), {'nastenka': 0})
        with self.assertRaises(Rejected):
            self.call(4, confirm)
        self.now += 10
        p = self.call(4, archive)['items'][0]
        self.assertEqual(p['archived'], self.now-10)
        self.assertEqual(p['receipts'][-1]['confirmed'], self.now-90010)

    def test_no_edit_and_no_duplicate_after_lost_reply(self):
        for uid, data in [(2, self.post), (1, dict(self.post, urgent=1)),
                          (1, dict(self.post, body=' ')), (1, dict(self.post, title='X'*121)),
                          (1, dict(self.post, author=2)), (1, dict(action='edit', id=1))]:
            with self.assertRaises(Rejected):
                self.call(uid, data)
        self.call(1, self.post)
        with self.assertRaises(Rejected):
            self.call(1, dict(self.post, title='Upravené'))
        self.assertEqual(len(self.call(1, self.post)['items']), 1)
        self.call(1, dict(self.post, required=False, urgent=False, nonce='b'*32))
        urgent, ordinary = self.call(2)['items']
        self.assertTrue(urgent['urgent'])
        self.assertFalse(ordinary['pending'])
        with self.assertRaises(Rejected):
            self.call(2, dict(action='confirm', id=ordinary['id']))
