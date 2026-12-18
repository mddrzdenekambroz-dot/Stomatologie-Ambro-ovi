"""Personal reminder decisions and reservations, without any push delivery."""
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api' / '_clinic'))
import notices
import reminders


MONDAY = datetime(2026, 3, 2, 7, tzinfo=timezone.utc)
TUESDAY = MONDAY + timedelta(days=1)
ON = dict(enabled=True, days=[1, 2], slot='morning')
PUSH = dict(ON, push=True)


class ReminderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        data = SimpleNamespace(path=Path(temp.name) / 'portal.db', get=Mock(return_value=None))
        self.user = dict(id=1, admin=False, permissions=['attendance'], status='active')
        self.other = dict(self.user, id=2)
        self.app = SimpleNamespace(data=data, secret=None, auth=Mock(), online=False,
                                   notice_push=Mock(), notice_box=Mock())
        self.app.auth.users.return_value = [self.user, self.other]
        clock = patch.object(reminders, 'datetime', wraps=datetime)
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        self.clock.now.return_value = MONDAY

    def devices(self):
        with closing(sqlite3.connect(self.app.data.path)) as db, db:
            notices.schema(db)
            db.executemany('INSERT INTO notice_device VALUES(?,?,?)',
                           [('a', 1, b'first'), ('b', 1, b'second'), ('c', 2, b'other')])

    def save(self, previous=None, **changes):
        if previous is None:
            previous = reminders.profile(self.app, self.user)['prefs']
        prefs = deepcopy(previous)
        for key, update in changes.items():
            prefs[key].update(update)
        fields = dict(uid=1, action='settings', previous=previous, prefs=prefs)
        return reminders.profile(self.app, self.user, fields)

    def due(self, now, user=None):
        with closing(sqlite3.connect(self.app.data.path)) as db:
            return reminders.due(self.app, user or self.user, db, now)

    def test_opt_in_and_stale_settings(self):
        self.devices()
        before = reminders.profile(self.app, self.user)['prefs']
        self.assertTrue(all(not o['enabled'] and not o['push'] for o in before.values()))
        after = self.save(lunch=ON)
        self.assertEqual(after['due'], [dict(kind='lunch', day='2026-03-02')])
        self.assertEqual(self.due(MONDAY, self.other), [])
        self.assertEqual(reminders.reserve(self.app, 'morning', MONDAY), [])
        with self.assertRaises(reminders.ProfileConflict):
            self.save(previous=before, attendance=ON)
        self.assertEqual(reminders.profile(self.app, self.user)['prefs'], after['prefs'])

    def test_validation(self):
        with self.assertRaises(ValueError):
            self.save(lunch=PUSH)  # No paired devices.
        self.devices()
        for invalid in [dict(days=[]), dict(days=[True]), dict(days=[6]), dict(days=[1, 1]),
                        dict(slot='night'), dict(enabled=1), dict(push='yes'), dict(extra=True),
                        dict(push=True, enabled=False)]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.save(lunch=dict(ON, **invalid))
        self.user['permissions'] = []
        with self.assertRaises(ValueError):
            self.save(attendance=ON)
        self.app.online = True
        with patch.dict('os.environ', CRON_SECRET=''), self.assertRaises(ValueError):
            self.save(lunch=PUSH)
        self.assertEqual(self.due(MONDAY), [])

    def test_workdays_and_prague_time(self):
        self.save(lunch=dict(ON, days=[1]))
        self.assertEqual(self.due(MONDAY - timedelta(seconds=1)), [])
        self.assertTrue(self.due(MONDAY))
        self.assertEqual(self.due(TUESDAY), [])
        self.assertEqual(self.due(MONDAY + timedelta(days=5)), [])
        self.assertEqual(self.due(MONDAY.replace(month=4, day=6)), [])  # Easter Monday
        self.assertEqual(self.due(MONDAY.replace(hour=23)), [])  # Tuesday in Prague
        for month, hour in ((3, 8), (6, 9)):
            self.clock.now.return_value = MONDAY.replace(month=month)
            self.assertIn(f'{hour}:00–{hour+1}:00', reminders.profile(self.app, self.user)['slots']['morning'])

    def test_dismissal_is_for_one_topic_and_day(self):
        self.devices()
        self.save(lunch=PUSH, attendance=ON)
        fields = dict(uid=1, action='dismiss', kind='lunch', day='2026-03-02')
        reminders.profile(self.app, self.user, fields)
        self.assertEqual(self.due(MONDAY), [dict(kind='attendance', day='2026-03-02')])
        self.assertEqual(reminders.reserve(self.app, 'morning', MONDAY), [])
        self.clock.now.return_value = TUESDAY
        with self.assertRaises(ValueError):
            reminders.profile(self.app, self.user, fields)
        self.assertEqual({e['kind'] for e in self.due(TUESDAY)}, {'attendance', 'lunch'})

    def test_disabled_or_no_longer_eligible(self):
        self.devices()
        self.save(attendance=PUSH, lunch=PUSH)
        for status in ('disabled', 'pending'):
            self.user['status'] = status
            self.assertEqual(self.due(MONDAY), [])
            self.assertEqual(reminders.reserve(self.app, 'morning', MONDAY), [])
        self.user['status'] = 'active'
        self.user['permissions'] = []
        self.assertEqual(self.due(MONDAY), [dict(kind='lunch', day='2026-03-02')])
        self.user['permissions'] = ['attendance']
        self.app.data.get.return_value = {'months': {'2026-03': {'rows': {'2026-03-02': {'plan': 0}}}}}
        self.assertEqual(self.due(MONDAY), [dict(kind='lunch', day='2026-03-02')])

    def test_reserve_once_per_topic_day_for_own_devices(self):
        self.devices()
        self.save(lunch=PUSH, attendance=dict(PUSH, slot='afternoon'))
        self.assertEqual(reminders.reserve(self.app, 'afternoon', MONDAY), [])
        for day in (MONDAY, TUESDAY):
            for slot, hour, kind in [('morning', 7, 'lunch'), ('afternoon', 15, 'attendance')]:
                now = day.replace(hour=hour, minute=25)
                pending = reminders.reserve(self.app, slot, now)
                self.assertCountEqual(pending, [(1, 'a', b'first', notices.payload(kind)),
                                                (1, 'b', b'second', notices.payload(kind))])
                self.assertEqual(reminders.reserve(self.app, slot, now + timedelta(minutes=1)), [])

    def test_cron_authorization_fails_closed(self):
        with patch.dict('os.environ', CRON_SECRET=''):
            self.assertFalse(reminders.authorized('Bearer '))
        with patch.dict('os.environ', CRON_SECRET='test-only'):
            for bad in (None, '', 'test-only', 'Bearer wrong', 'Bearer test-only '):
                self.assertFalse(reminders.authorized(bad))
            self.assertTrue(reminders.authorized('Bearer test-only'))
