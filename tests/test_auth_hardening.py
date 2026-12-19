"""Session and limit invariants using synthetic accounts and local SQLite only."""
import base64
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api' / '_clinic'))
import auth


class SessionTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        fast = patch.object(auth, 'ITERATIONS', 1000)
        fast.start()
        self.addCleanup(fast.stop)
        self.clock = self.enterContext(patch.object(auth.time, 'time', return_value=time.time()))
        self.app = auth.Auth(Path(temp.name) / 'accounts.db')
        self.data = dict(username='owner', email='owner@example.test', name='Test',
                         phone='777123456', role='Test', password=secrets.token_urlsafe(24))
        self.token, owner = self.app.register(self.data, bootstrap=True, start_session=True)
        self.uid = owner['id']
        self.new = secrets.token_urlsafe(24)

    def change(self, token, otp=None):
        return self.app.password(self.uid, self.data['password'], self.new, otp, token=token)

    def login_owner(self, data):
        self.clock.return_value += auth.LOGIN_MAIL_COOLDOWN
        mail = self.app.login(data)
        return self.app.finish_login(mail.challenge, mail.code, data.get('otp'))

    def test_password_change_checks_session_at_write_time(self):
        other, _ = self.login_owner(self.data)
        reauth = self.app._reauth

        def sign_out(*args):
            previous = reauth(*args)
            self.app.logout(self.token)
            return previous

        with patch.object(self.app, '_reauth', sign_out), self.assertRaises(ValueError):
            self.change(self.token)
        self.assertIsNotNone(self.app.user(other))
        self.assertTrue(self.change(other))
        self.assertIsNone(self.app.user(other))
        self.assertEqual(self.login_owner(dict(self.data, password=self.new))[1]['id'], self.uid)

    def test_in_progress_login_does_not_restore_session_after_password_change(self):
        derive = auth._derive

        def finish_change(*args):
            digest = derive(*args)
            with patch.object(auth, '_derive', derive):
                self.change(self.token)
            return digest

        with patch.object(auth, '_derive', finish_change), self.assertRaises(ValueError):
            self.app.login(self.data)
        self.assertIsNone(self.app.user(self.token))
        with self.app._connection() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM auth_sessions').fetchone()[0], 0)
        self.assertEqual(self.login_owner(dict(self.data, password=self.new))[1]['id'], self.uid)

    def test_password_change_requires_factor_and_revokes_all_sessions(self):
        password = self.data['password']
        secret = self.app.security(self.uid, self.token, dict(action='begin', password=password))
        code = auth._totp(base64.b32decode(secret['secret']), int(time.time()) // 30)
        codes = self.app.security(self.uid, self.token, dict(action='confirm', password=password,
                                                             otp=code))['codes']
        other, _ = self.login_owner(dict(self.data, otp=codes[0]))
        with self.assertRaises(auth.FieldError):
            self.change(self.token)
        self.assertIsNotNone(self.app.user(other))
        self.assertTrue(self.change(self.token, codes[1]))
        for token in (self.token, other):
            self.assertIsNone(self.app.user(token))
        self.assertEqual(self.login_owner(dict(self.data, password=self.new, otp=codes[2]))[1]['id'],
                         self.uid)

    def test_permission_updates_are_live_and_suspension_revokes_sessions(self):
        staff = dict(self.data, username='staff', email='staff@example.test',
                     password=secrets.token_urlsafe(24))
        uid = self.app.register(staff)['id']
        self.app.update(self.uid, dict(id=uid, status='active', permissions=['stock', 'edit_stock']))
        token, _ = self.app.login(staff)
        with self.assertRaises(ValueError):
            self.change(token)
        with self.assertRaises(ValueError):
            self.app.update(self.uid, dict(id=uid, permissions=['edit_stock']))
        self.app.update(self.uid, dict(id=uid, permissions=['stock']))
        self.assertEqual(self.app.user(token)['permissions'], ['stock'])
        self.app.update(self.uid, dict(id=uid, status='disabled'))
        self.app.update(self.uid, dict(id=uid, status='active'))
        self.assertIsNone(self.app.user(token))
        self.assertEqual(self.app.presence_sessions(token), (None, {}))
        self.assertIsNotNone(self.app.user(self.token))

    def test_session_limit_and_expiry_apply_to_presence_and_password(self):
        for _ in range(auth.MAX_SESSIONS):
            current, _ = self.login_owner(self.data)
        self.assertIsNone(self.app.user(self.token))
        self.assertEqual(self.app.presence_sessions(None), (None, {}))
        own, sessions = self.app.presence_sessions(current)
        self.assertIn(own, sessions)
        self.assertEqual(len(sessions), auth.MAX_SESSIONS)
        self.assertEqual(self.app.presence_sessions(current, only_self=True),
                         (own, {own: sessions[own]}))
        with patch.object(auth.time, 'time', return_value=time.time() + auth.SESSION_TTL):
            self.assertIsNone(self.app.user(current))
            self.assertEqual(self.app.presence_sessions(current), (None, {}))
            self.assertEqual(self.app.presence_sessions(current, only_self=True), (None, {}))
            with self.assertRaises(ValueError):
                self.change(current)


class GuardTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'accounts.db'
        self.app = auth.Auth(self.path)

    def limits(self):
        with self.app._connection() as db:
            return sorted(tuple(row) for row in db.execute('SELECT failures,pending FROM auth_limits'))

    def failure(self, name='login:test'):
        def rejected():
            raise ValueError('synthetic validation result')
        with self.assertRaises(ValueError):
            self.app.guarded('local', name, rejected)

    def test_legacy_limits_and_overlapping_attempts_on_the_same_database(self):
        self.failure('login:číslo')
        # Recreate the previous three-column format, with an existing counter.
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript('''
                ALTER TABLE auth_limits RENAME TO new_limits;
                CREATE TABLE auth_limits (bucket BLOB PRIMARY KEY, expires INTEGER NOT NULL,
                                          failures INTEGER NOT NULL);
                INSERT INTO auth_limits SELECT bucket,expires,7 FROM new_limits;
                DROP TABLE new_limits;
            ''')
        other = auth.Auth(self.path)

        def complete():
            self.assertEqual(self.limits(), [(7, 1), (7, 1)])
            with self.assertRaises(auth.RateLimited):
                other.guarded('local', 'login:číslo', lambda: self.fail('unexpected extra slot'))
            return 'ok'

        result = self.app.guarded('local', 'login:c\u030ci\u0301slo', complete)
        self.assertEqual(result, 'ok')
        self.assertEqual(self.limits(), [(7, 0)])  # Address limit survives success.

    def test_non_failure_paths_release_slots(self):
        self.failure()
        for error in (auth.FactorRequested('otp', 'test'), auth.ProfileConflict(), RuntimeError()):
            def interrupted():
                raise error
            with self.assertRaises(type(error)):
                self.app.guarded('local', 'login:test', interrupted)
            self.assertEqual(self.limits(), [(1, 0), (1, 0)])

    def test_capacity_never_evicts_live_limits_and_expired_slots_are_reused(self):
        with patch.object(auth, 'MAX_LIMIT_BUCKETS', 2):
            self.failure()
            with self.assertRaises(auth.RateLimited):
                self.app.guarded('local', 'login:second', lambda: self.fail('capacity exceeded'))
            self.assertEqual(self.limits(), [(1, 0), (1, 0)])
            with patch.object(auth.time, 'time', return_value=time.time() + auth.LIMIT_TTL):
                self.app.guarded('local', 'login:second', lambda: True)
            self.assertEqual(self.limits(), [])

    def test_delayed_completion_cannot_reset_the_next_window(self):
        def delayed():
            with patch.object(auth.time, 'time', return_value=time.time() + auth.LIMIT_TTL):
                self.failure()
        self.app.guarded('local', 'login:test', delayed)
        self.assertEqual(self.limits(), [(1, 0), (1, 0)])
