"""Administrator login against a temporary SQLite database, with no mail transport."""
import base64
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import secrets
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api' / '_clinic'))
import auth


class EmailLoginTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(auth, 'ITERATIONS', 1_000))
        self.clock = self.enterContext(patch.object(auth.time, 'time', return_value=1_800_000_000))
        self.path = Path(temp) / 'accounts.db'
        self.app = auth.Auth(self.path)
        self.owner = dict(username='owner', email='contact@example.test', name='Test',
                          phone='777123456', role='Test', password=secrets.token_urlsafe(24))
        self.uid = self.app.register(self.owner, bootstrap=True)['id']
        self.staff = dict(self.owner, username='staff', email='staff@example.test',
                          password=secrets.token_urlsafe(24))

    def owner_session(self):
        mail = self.app.login(self.owner)
        self.assertIsInstance(mail, auth.LoginMail)
        token, _ = self.app.finish_login(mail.challenge, mail.code)
        self.clock.return_value += auth.LOGIN_MAIL_WINDOW
        return token

    def enable_totp(self, uid, token, password):
        pending = self.app.security(uid, token, dict(action='begin', password=password))
        key = base64.b32decode(pending['secret'])
        first = auth._totp(key, self.clock.return_value // 30)
        result = self.app.security(uid, token, dict(action='confirm', otp=first, password=password))
        return key, result['codes']

    def reject(self, field, challenge, code, otp=None):
        with self.assertRaises(auth.FieldError) as error:
            self.app.finish_login(challenge, code, otp)
        self.assertEqual(error.exception.field, field)
        self.assertNotIsInstance(error.exception, auth.FactorRequested)

    def test_owner_gets_private_challenge_then_one_session(self):
        with patch.object(auth.secrets, 'randbelow', return_value=42):
            mail = self.app.begin_login(dict(self.owner, username=' OWNER ', admin=False,
                                             email='ignored@example.test'))
        self.assertIsInstance(mail, auth.LoginMail)
        self.assertEqual((mail.username, mail.email, mail.mfa, mail.code),
                         ('owner', self.owner['email'], False, '000042'))
        self.assertRegex(mail.challenge, r'^[A-Za-z0-9_-]{43}$')
        self.assertIsNone(self.app.user(mail.challenge))
        for value in (mail.code, mail.challenge, mail.email):
            self.assertNotIn(value, repr(mail))
        with self.app._connection() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM auth_sessions').fetchone()[0], 0)
            pending = db.execute('SELECT * FROM auth_login_mail').fetchone()
            self.assertEqual(pending['challenge_hash'], auth._token_digest(mail.challenge))
            self.assertEqual(len(pending['code_mac']), 32)
        for value in (mail.code, mail.challenge):
            self.assertNotIn(value.encode(), self.path.read_bytes())
        for bad in (None, {}, 'bad', secrets.token_urlsafe(32)):
            self.reject('challenge', bad, mail.code)
        token, user = self.app.finish_login(mail.challenge, mail.code)
        self.assertTrue(user['owner'] and user['admin'])
        self.assertEqual(self.app.user(token), user)
        self.reject('challenge', mail.challenge, mail.code)

    def test_bad_password_or_legacy_invalid_recipient_cannot_reserve_mail(self):
        with self.assertRaises(ValueError):
            self.app.begin_login(dict(self.owner, password='incorrect'))
        for bad in ('', 'no-at-sign', 'test@example.test\r\nBcc: other@example.test'):
            with self.app._connection(write=True) as db:
                db.execute('UPDATE auth_accounts SET email=?', (bad,))
            with self.assertRaises(ValueError):
                self.app.begin_login(self.owner)
        with self.app._connection() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM auth_login_sends').fetchone()[0], 0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM auth_sessions').fetchone()[0], 0)

    def test_employee_keeps_normal_login_and_optional_totp(self):
        uid = self.app.register(self.staff)['id']
        with self.assertRaises(ValueError):
            self.app.begin_login(self.staff)
        self.app.update(self.uid, dict(id=uid, status='active'))
        token, user = self.app.begin_login(dict(self.staff, admin=True))
        self.assertFalse(user['admin'])
        _, codes = self.enable_totp(uid, token, self.staff['password'])
        with self.assertRaises(auth.FactorRequested):
            self.app.begin_login(self.staff)
        token, user = self.app.begin_login(dict(self.staff, otp=codes[0]))
        self.assertEqual(self.app.user(token)['id'], uid)
        self.assertTrue(user['mfa'])

    def test_coadmin_has_own_recipient_limits_and_revocation(self):
        token = self.owner_session()
        uid = self.app.register(self.staff)['id']
        grant = dict(id=uid, username=self.staff['username'], grant=True, previous='pending',
                     password=self.owner['password'])
        self.app.coadmin(self.uid, token, grant)
        owner_mail = self.app.begin_login(self.owner)
        mail = self.app.begin_login(self.staff)
        self.assertEqual(mail.email, self.staff['email'])
        self.app.coadmin(self.uid, token, dict(grant, grant=False, previous='active'))
        with self.assertRaises(ValueError):
            self.app.begin_login(self.staff)
        self.app.update(self.uid, dict(id=uid, status='active'))
        self.app.coadmin(self.uid, token, dict(grant, previous='active'))
        self.reject('challenge', mail.challenge, mail.code)
        self.app.finish_login(owner_mail.challenge, owner_mail.code)
        self.clock.return_value += 60
        fresh = self.app.begin_login(self.staff)
        _, user = self.app.finish_login(fresh.challenge, fresh.code)
        self.assertTrue(user['admin'])
        self.assertFalse(user['owner'])

    def test_resends_check_password_and_respect_rolling_window_across_reopens(self):
        start = self.clock.return_value
        first = self.app.begin_login(self.owner)
        self.clock.return_value = start + 59
        with self.assertRaises(auth.RateLimited):
            auth.Auth(self.path).begin_login(self.owner)
        self.clock.return_value = start + 60
        with self.assertRaises(ValueError):
            self.app.begin_login(dict(self.owner, password='wrong'))
        second = self.app.begin_login(self.owner)
        self.reject('challenge', first.challenge, first.code)
        self.app.finish_login(second.challenge, second.code)
        for seconds in (130, 205, 275):
            self.clock.return_value = start + seconds
            auth.Auth(self.path).begin_login(self.owner)
        self.clock.return_value = start + 899
        with self.assertRaises(auth.RateLimited):
            auth.Auth(self.path).begin_login(self.owner)
        for seconds in (900, 960):
            self.clock.return_value = start + seconds
            self.app.begin_login(self.owner)
        self.clock.return_value = start + 1020
        with self.assertRaises(auth.RateLimited):
            self.app.begin_login(self.owner)

    def test_expiry_and_five_attempts_are_enforced_after_reopen(self):
        mail = self.app.begin_login(self.owner)
        self.clock.return_value += 300
        self.reject('challenge', mail.challenge, mail.code)
        mail = self.app.begin_login(self.owner)
        wrong = f'{(int(mail.code)+1) % 1_000_000:06d}'
        for bad in (wrong, 123456, None, '１２３４５６'):
            self.reject('code', mail.challenge, bad)
            self.app = auth.Auth(self.path)
        self.reject('challenge', mail.challenge, wrong)
        self.reject('challenge', mail.challenge, mail.code)
        self.clock.return_value += 60
        fresh = self.app.begin_login(self.owner)
        for _ in range(4):
            self.reject('code', fresh.challenge, 'wrong')
        self.app.finish_login(fresh.challenge, fresh.code)

    def test_totp_and_recovery_only_consumed_with_valid_mail_and_committed_session(self):
        token = self.owner_session()
        key, codes = self.enable_totp(self.uid, token, self.owner['password'])
        mail = self.app.begin_login(dict(self.owner, otp=codes[0]))
        self.assertTrue(mail.mfa)
        self.reject('code', mail.challenge, 'wrong', codes[0])
        self.reject('otp', mail.challenge, mail.code)
        with patch.object(self.app, '_session', side_effect=RuntimeError), self.assertRaises(RuntimeError):
            self.app.finish_login(mail.challenge, mail.code, codes[0])
        self.app.finish_login(mail.challenge, mail.code, codes[0])
        self.clock.return_value += 60
        mail = self.app.login(self.owner)
        self.reject('otp', mail.challenge, mail.code, codes[0])
        # Complete just as the next mail becomes available to test immediate TOTP replay.
        self.clock.return_value += 60
        current = auth._totp(key, self.clock.return_value // 30)
        self.app.finish_login(mail.challenge, mail.code, current)
        retry = self.app.login(dict(self.owner, otp=current))
        self.reject('otp', retry.challenge, retry.code, current)

    def test_wrong_email_and_app_factors_share_the_five_attempt_budget(self):
        token = self.owner_session()
        _, codes = self.enable_totp(self.uid, token, self.owner['password'])
        mail = self.app.begin_login(self.owner)
        self.reject('code', mail.challenge, 'wrong')
        for _ in range(3):
            self.app = auth.Auth(self.path)
            self.reject('otp', mail.challenge, mail.code, 'wrong')
        self.reject('challenge', mail.challenge, mail.code)
        self.reject('challenge', mail.challenge, mail.code, codes[0])

    def test_security_and_profile_changes_revoke_outstanding_challenges(self):
        token = self.owner_session()
        password = self.owner['password']
        mail = self.app.begin_login(self.owner)
        _, codes = self.enable_totp(self.uid, token, password)
        self.reject('challenge', mail.challenge, mail.code)
        self.clock.return_value += 60
        mail = self.app.begin_login(self.owner)
        self.app.security(self.uid, token, dict(action='disable', password=password, otp=codes[0]))
        self.reject('challenge', mail.challenge, mail.code)
        self.clock.return_value += 60
        mail = self.app.begin_login(self.owner)
        self.app.security(self.uid, token, dict(action='logout_others', password=password))
        self.reject('challenge', mail.challenge, mail.code)
        self.clock.return_value += 60
        mail = self.app.begin_login(self.owner)
        for email in ('changed@example.test', self.owner['email']):
            profile = self.app.profile(self.uid)
            previous = {k: profile[k] for k in ('phone', 'email')}
            self.app.update_profile(self.uid, token, dict(uid=self.uid, previous=previous, email=email,
                                                          phone=profile['phone'], password=password))
        self.reject('challenge', mail.challenge, mail.code)
        self.clock.return_value += 60
        mail = self.app.begin_login(self.owner)
        self.app.password(self.uid, password, secrets.token_urlsafe(24), token=token)
        self.reject('challenge', mail.challenge, mail.code)

    def test_concurrent_retries_can_reserve_and_redeem_only_once(self):
        def reserve(_):
            try:
                return self.app.begin_login(self.owner)
            except auth.RateLimited:
                return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            mail, = filter(None, pool.map(reserve, range(4)))

            def redeem(_):
                try:
                    return self.app.finish_login(mail.challenge, mail.code)
                except auth.FieldError as exc:
                    self.assertEqual(exc.field, 'challenge')
                    return None

            (token, user), = filter(None, pool.map(redeem, range(4)))
        self.assertEqual(self.app.user(token), user)
        with self.app._connection() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM auth_sessions').fetchone()[0], 1)
