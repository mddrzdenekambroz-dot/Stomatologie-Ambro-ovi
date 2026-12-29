"""Attendance reminder decisions with private temporary fixtures."""
from contextlib import closing
from datetime import date
import hmac
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api' / '_clinic'))
from attendance_reminder import needed
import posta


DAY = date(2026, 12, 16)  # Wednesday


class AttendanceReminderTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.book = {'rows': {}}
        self.draft = {'months': {'2026-12': self.book}}
        data = SimpleNamespace(get=lambda uid, key: self.draft if (uid, key) == (7, 'draft') else None)
        self.app = SimpleNamespace(data=data, secret=b'test', database=Path(temp.name) / 'reports.db')

    def test_calendar_and_schedule(self):
        for day in (date(2026, 12, 19), date(2026, 12, 24), date(2026, 4, 6)):
            self.assertFalse(needed(self.app, 7, day))
        self.assertTrue(needed(self.app, 7, DAY))
        self.draft['weekly'] = ['', '', 0, '', '', '', '']
        self.assertTrue(needed(self.app, 7, DAY))  # Existing month has its own schedule.
        self.draft['months'].clear()
        self.assertFalse(needed(self.app, 7, DAY))
        self.assertTrue(needed(self.app, 7, date(2026, 12, 17)))
        self.assertFalse(self.app.database.exists())

    def test_draft_scoped_to_account_and_day(self):
        work = dict(start='08:30', end='12:00')
        complete = [dict(work, partial='unpaid', leaveMinutes=270), work, dict(work, start2='13:00', end2='16:00'), dict(kind='vacation', credit=0),
                    dict(kind='unpaid', credit=0, plan=480), dict(plan=0), dict(plan='0'), *[dict(kind=k) for k in ('sick', 'off', 'other', 'comp')]]
        for row in complete:
            with self.subTest(row=row):
                self.book['rows'][DAY.isoformat()] = row
                self.assertFalse(needed(self.app, 7, DAY))
                self.assertTrue(needed(self.app, 8, DAY))
                self.assertTrue(needed(self.app, 7, date(2026, 12, 17)))
        for row in (dict(work, partial='vacation'), dict(work, partial='comp', leaveMinutes=1320),
                    None, '', {}, dict(plan=480), dict(plan=''), dict(kind='vacation'),
                    dict(kind='unpaid', credit=480), dict(kind='unpaid'),
                    dict(start='08:30'), dict(work, start='08:15'), dict(work, end='08:00'),
                    dict(work, start2='13:00'), dict(work, start2='11:00', end2='14:00'),
                    dict(work, pause=300), dict(work, ot=300), dict(kind='holiday', credit=480)):
            with self.subTest(row=row):
                self.book['rows'][DAY.isoformat()] = row
                self.assertTrue(needed(self.app, 7, DAY))
        self.book['sent'] = '16. 12. 2026'
        self.assertFalse(needed(self.app, 7, DAY))

    def test_receipt_scoped_to_account_and_month(self):
        posta.prepare(self.app)
        key = hmac.new(self.app.secret, b'ucet-7', 'sha256').hexdigest()
        with closing(sqlite3.connect(self.app.database)) as db:
            db.execute("INSERT INTO reports(receipt, employee, state) VALUES ('r', ?, 'pending')", (key,))
            db.execute("INSERT INTO report_period VALUES ('r', '2026-12')")
            db.commit()
            self.assertFalse(needed(self.app, 7, DAY))
            db.execute("UPDATE reports SET state='ok'")
            db.commit()
            self.assertFalse(needed(self.app, 7, DAY))
            self.assertTrue(needed(self.app, 8, DAY))
            self.assertTrue(needed(self.app, 7, date(2027, 1, 4)))
