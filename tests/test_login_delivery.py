"""Verify the administrator login boundary across independent HTTP invocations."""
from collections import defaultdict, deque
from contextlib import closing
from email.parser import BytesParser
from email.policy import SMTP
from http.cookies import SimpleCookie
import json
import smtplib
import sqlite3
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __package__:
    from . import test_delivery
else:
    import test_delivery
import auth
import index
import vercel_state


class LoginDeliveryTests(unittest.TestCase):
    request = test_delivery.DeliveryTest.request

    def setUp(self):
        test_delivery.DeliveryTest.setUp(self)
        self.enterContext(patch.object(index, 'recent', defaultdict(deque)))
        # Only the handler sees a synthetic Gmail environment. The snapshot stays
        # in the development scope with the fixture's in-memory Blob replacement.
        env = dict(VERCEL_ENV='production', ATTENDANCE_FROM='test.clinic@gmail.com',
                   GMAIL_APP_PASSWORD='abcd efgh ijkl mnop', ATTENDANCE_TO='payroll@example.test',
                   ATTENDANCE_CC='office@example.test')
        self.enterContext(patch.object(index, 'os', SimpleNamespace(environ=env)))
        self.store.write.side_effect = self.save
        self.enterContext(patch.object(smtplib, 'SMTP', side_effect=AssertionError))
        self.factory = self.enterContext(patch.object(smtplib, 'SMTP_SSL'))
        self.smtp = self.factory.return_value
        self.smtp.ehlo.return_value = self.smtp.mail.return_value = (250, b'ok')
        self.smtp.login.return_value = (235, b'ok')
        self.smtp.rcpt.return_value = (250, b'ok')
        self.smtp.data.side_effect = self.deliver
        self.credentials = dict(username=self.person['username'], password=self.person['password'])
        self.clock = self.enterContext(patch.object(auth, 'time'))
        self.clock.time.return_value = time.time()
        self.code = '012345'
        self.enterContext(patch.object(auth.secrets, 'randbelow', return_value=int(self.code)))

    def save(self, name, payload, expected):
        if expected != self.store.read.return_value[0]:
            raise vercel_state.Conflict()
        tag = f'update-{self.store.write.call_count}'
        self.store.read.return_value = (tag, payload)
        return tag

    def persisted(self):
        with vercel_state.State(auth_only=True) as snapshot:
            with closing(sqlite3.connect(snapshot.folder / 'ucty.db')) as db:
                pending = db.execute('SELECT challenge_hash, attempts, expires FROM auth_login_mail').fetchone()
                sessions = db.execute('SELECT COUNT(*) FROM auth_sessions').fetchone()[0]
                return pending, sessions

    def deliver(self, wire):
        self.at_delivery = self.persisted()
        self.message = BytesParser(policy=SMTP).parsebytes(wire)
        return 250, b'ok'

    def unsigned(self, data, status):
        headers, body = self.request('/api/login', json.dumps(data), private=False, expected=status)
        self.assertNotIn('Set-Cookie', headers)
        self.assertNotIn(self.person['email'].encode(), body)
        self.assertNotIn(self.code.encode(), body)
        result = json.loads(body)
        self.assertNotIn('user', result)
        if status != 200:
            self.assertNotIn('challenge', result)
        return result

    def begin(self):
        response = self.unsigned(dict(self.credentials, email='other@example.test'), 200)
        self.assertTrue(response['emailRequired'])
        self.assertIn('***', response['maskedEmail'])
        self.assertEqual(response['expiresIn'], 300)
        self.smtp.rcpt.assert_called_once_with(self.person['email'])
        self.assertIn(self.code, self.message.get_body(('plain',)).get_content())
        expected = (auth._token_digest(response['challenge']), 5, self.clock.time.return_value + 300)
        # The fixture already owns one session. A pending code must not add another.
        self.assertEqual(self.at_delivery, (expected, 1))
        return dict(challenge=response['challenge'], code=self.code)

    def test_login_is_independent_of_report_recipients(self):
        index.os.environ.pop('ATTENDANCE_TO')
        index.os.environ.pop('ATTENDANCE_CC')
        self.assertEqual(index.portal.posta.gmail_config(index.os.environ), {})
        self.begin()

    def test_only_a_committed_verified_session_receives_a_cookie(self):
        challenge = self.begin()
        headers, body = self.request('/api/login', json.dumps(challenge), private=False)
        self.assertEqual(json.loads(body)['user']['id'], self.owner['id'])
        cookie = SimpleCookie(headers['Set-Cookie'])['ambroz_sid']
        self.assertTrue(cookie['secure'] and cookie['httponly'])
        self.assertNotEqual(cookie.value, self.session)
        self.session = cookie.value
        self.assertEqual(self.persisted(), (None, 2))
        self.assertEqual(json.loads(self.request('/api/state')[1])['user']['id'], self.owner['id'])
        self.assertEqual(self.unsigned(challenge, 400)['field'], 'challenge')
        self.smtp.data.assert_called_once()

    def test_failed_attempts_survive_new_requests(self):
        challenge = self.begin()
        for remaining in (4, 3, 2, 1, 0):
            result = self.unsigned(dict(challenge, code='789123'), 400)
            self.assertEqual(result['field'], 'code' if remaining else 'challenge')
            pending, sessions = self.persisted()
            self.assertEqual(pending[1] if pending else 0, remaining)
            self.assertEqual(sessions, 1)
        self.assertEqual(self.unsigned(challenge, 400)['field'], 'challenge')

    def test_expiry(self):
        challenge = self.begin()
        self.clock.time.return_value += 300
        self.assertEqual(self.unsigned(challenge, 400)['field'], 'challenge')
        self.assertEqual(self.persisted()[1], 1)

    def test_invalid_password_sends_nothing(self):
        self.unsigned(dict(self.credentials, password='not-the-password'), 400)
        self.factory.assert_not_called()
        self.assertEqual(self.persisted(), (None, 1))

    def test_conflict_before_delivery_suppresses_mail(self):
        self.store.write.side_effect = vercel_state.Conflict()
        self.unsigned(self.credentials, 409)
        self.factory.assert_not_called()
        self.assertEqual(self.persisted(), (None, 1))

    def test_session_save_failure_withholds_cookie(self):
        challenge = self.begin()
        self.store.write.side_effect = vercel_state.Unavailable()
        self.unsigned(challenge, 503)
        self.assertEqual(self.persisted(), self.at_delivery)
        self.smtp.data.assert_called_once()

    def test_uncertain_smtp_does_not_authorize_or_resend(self):
        self.smtp.data.side_effect = smtplib.SMTPServerDisconnected(self.code)
        self.unsigned(self.credentials, 503)
        self.unsigned(dict(self.credentials, code=self.code), 429)
        self.smtp.data.assert_called_once()
        self.assertEqual(self.persisted()[1], 1)

    def test_attendance_copy_is_private_and_sent_once(self):
        html = self.request('/dochazka.html')[1]
        self.assertIn(b'"employeeEmail":"test@example.test"', html)
        data = dict(name=self.person['name'], month='2026-12', reportId='202612-0123456789ABCDEF',
                    body='Test', csv='Test')
        path = '/dochazka.html'
        self.request(path, json.dumps(dict(data, employeeEmail='other@example.test')).encode(), expected=400)
        self.factory.assert_not_called()
        posta = index.portal.posta
        with patch.object(posta, 'validate'), patch.object(posta.attendance_pdf, 'render', return_value=b'%PDF-1.4\n%%EOF'):
            for _ in range(2):
                self.request(path, json.dumps(data).encode())
        self.assertEqual([c.args[0] for c in self.smtp.rcpt.call_args_list],
                         ['payroll@example.test', 'office@example.test', self.person['email']])
        self.smtp.data.assert_called_once()
        self.assertNotIn(self.person['email'].encode(), self.smtp.data.call_args.args[0])
        self.assertIsNone(self.message['Bcc'])
        self.assertEqual(next(self.message.iter_attachments()).get_content_type(), 'application/pdf')

    def test_attendance_duplicate_or_refused_recipient(self):
        posta = index.portal.posta
        cfg = posta.gmail_config(index.os.environ)
        for key in ('to', 'cc'):
            self.smtp.reset_mock()
            with posta.envelope(cfg, employee_email=cfg[key].upper()):
                pass
            self.assertEqual(self.smtp.rcpt.call_count, 2)
        self.smtp.rcpt.side_effect = [(250, b'ok'), (250, b'ok'), (550, b'no')]
        with self.assertRaises(posta.Problem):
            with posta.envelope(cfg, employee_email=self.person['email']):
                self.fail('Employee address was refused')
        self.smtp.rset.assert_called_once()
        self.smtp.data.assert_not_called()
