"""Administrator sign-in mail, with both SMTP transports replaced by mocks."""
from contextlib import redirect_stderr, redirect_stdout
from email.parser import BytesParser
from email.policy import SMTP
from io import StringIO
from pathlib import Path
import smtplib
import ssl
import sys
import unittest
from unittest.mock import ANY, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api' / '_clinic'))
import login_mail
import posta


class LoginMailTests(unittest.TestCase):
    def setUp(self):
        self.cfg = posta.gmail_config(dict(ATTENDANCE_FROM='test.clinic@gmail.com',
                                           GMAIL_APP_PASSWORD='abcd efgh ijkl mnop',
                                           ATTENDANCE_TO='payroll@example.test',
                                           ATTENDANCE_CC='office@example.test'))
        self.target = 'Owner+portal@example.test'
        self.code = '012345'
        self.tls = self.enterContext(patch.object(smtplib, 'SMTP'))
        self.secure = self.enterContext(patch.object(smtplib, 'SMTP_SSL'))
        for smtp in (self.tls.return_value, self.secure.return_value):
            smtp.ehlo.return_value = smtp.mail.return_value = (250, b'ok')
            smtp.rcpt.return_value = smtp.data.return_value = (250, b'ok')
            smtp.starttls.return_value = (220, b'go')
            smtp.login.return_value = (235, b'ok')

    def check_transport(self, factory, context):
        self.assertGreater(factory.call_args.kwargs['timeout'], 0)
        self.assertLessEqual(factory.call_args.kwargs['timeout'], 30)
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertGreaterEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)

    def test_gmail_private_multipart_message(self):
        cfg = dict(self.cfg, bcc='other@example.test')
        self.assertIsNone(login_mail.send(cfg, self.target, self.code))
        self.tls.assert_not_called()
        self.assertEqual(self.secure.call_args.args, ('smtp.gmail.com', 465))
        self.check_transport(self.secure, self.secure.call_args.kwargs['context'])
        smtp = self.secure.return_value
        self.assertEqual(smtp.method_calls, [
            call.ehlo(), call.login(cfg['login'], cfg['password']),
            call.mail(cfg['sender']), call.rcpt(self.target), call.data(ANY), call.close()])
        msg = BytesParser(policy=SMTP).parsebytes(smtp.data.call_args.args[0])
        self.assertEqual(msg['From'].addresses[0].addr_spec, cfg['sender'])
        self.assertEqual(msg.get_all('To'), [self.target])
        self.assertNotIn('Cc', msg)
        self.assertNotIn('Bcc', msg)
        self.assertTrue(msg['Date'] and msg['Message-ID'])
        self.assertNotIn(self.code, str(msg['Subject']))
        self.assertEqual(msg.get_content_type(), 'multipart/alternative')
        parts = list(msg.iter_parts())
        self.assertEqual([p.get_content_type() for p in parts], ['text/plain', 'text/html'])
        for part in parts:
            body = part.get_content()
            self.assertIn('Stomatologie Ambrožovi', body)
            self.assertIn('5 minut', body)
            self.assertEqual(body.count(self.code), 1)
            self.assertNotRegex(body.lower(), 'https?:|href=|src=|hesl')
            for key in ('to', 'cc', 'bcc', 'password'):
                self.assertNotIn(cfg[key], body)
        self.assertIn('letter-spacing', parts[1].get_content())

    def test_local_starttls_without_report_configuration(self):
        cfg = dict(security='starttls', smtp_host='mail.example.test', smtp_port='587',
                   login='mailer', password='synthetic', sender='portal@example.test')
        self.assertIsNone(login_mail.send(cfg, self.target, self.code))
        self.secure.assert_not_called()
        self.assertEqual(self.tls.call_args.args, ('mail.example.test', 587))
        smtp = self.tls.return_value
        self.check_transport(self.tls, smtp.starttls.call_args.kwargs['context'])
        self.assertEqual(smtp.method_calls, [
            call.ehlo(), call.starttls(context=ANY), call.ehlo(),
            call.login(cfg['login'], cfg['password']), call.mail(cfg['sender']),
            call.rcpt(self.target), call.data(ANY), call.close()])

    def test_invalid_inputs_do_not_connect(self):
        for address in (None, '', ['a@example.test'], 'a@example.test, b@example.test',
                        'user@example.test\r\nBcc: other@example.test', 'bad..mail@example.test'):
            with self.subTest(address=address), self.assertRaises(login_mail.Unavailable):
                login_mail.send(self.cfg, address, self.code)
        for code in (None, 123456, '12345', '1234567', '１２３４５６', '123 456', '123456\n', '<a>123'):
            with self.subTest(code=code), self.assertRaises(login_mail.Unavailable):
                login_mail.send(self.cfg, self.target, code)
        for cfg in (None, {}, dict(self.cfg, security='plain'), dict(self.cfg, password=''),
                    dict(self.cfg, login=None), dict(self.cfg, sender='invalid'),
                    dict(self.cfg, smtp_port=0), dict(self.cfg, smtp_port=65536),
                    dict(self.cfg, smtp_host=' ')):
            with self.assertRaises(login_mail.Unavailable):
                login_mail.send(cfg, self.target, self.code)
        self.tls.assert_not_called()
        self.secure.assert_not_called()

    def test_tls_failure_never_sends_credentials(self):
        smtp = self.tls.return_value
        smtp.starttls.return_value = (454, b'unavailable')
        with self.assertRaises(login_mail.Unavailable):
            login_mail.send(dict(self.cfg, security='starttls'), self.target, self.code)
        smtp.login.assert_not_called()
        smtp.data.assert_not_called()
        smtp.close.assert_called_once_with()
        self.secure.assert_not_called()

    def test_rejection_or_unknown_reply_aborts_delivery(self):
        smtp = self.secure.return_value
        for method, response in [('ehlo', (421, b'')), ('login', (503, b'')),
                                 ('mail', (550, b'')), ('rcpt', (550, b'')),
                                 ('data', (451, b'')), ('data', None)]:
            smtp.reset_mock()
            with self.subTest(method=method), patch.object(smtp, method, return_value=response) as step:
                with self.assertRaises(login_mail.Unavailable):
                    login_mail.send(self.cfg, self.target, self.code)
                step.assert_called_once()
                if method != 'data':
                    smtp.data.assert_not_called()
                smtp.close.assert_called_once_with()

    def test_lost_confirmation_no_retry_or_diagnostics(self):
        smtp = self.secure.return_value
        sensitive = ' '.join((self.code, self.cfg['password'], self.target, self.cfg['cc']))
        smtp.data.side_effect = smtplib.SMTPServerDisconnected(sensitive)
        output = StringIO()
        with self.assertNoLogs(), redirect_stdout(output), redirect_stderr(output):
            with self.assertRaises(login_mail.Unavailable) as error:
                login_mail.send(self.cfg, self.target, self.code)
        self.assertFalse(output.getvalue())
        self.assertIsNone(error.exception.__context__)
        self.assertIsNone(error.exception.__cause__)
        for value in sensitive.split():
            self.assertNotIn(value, str(error.exception))
        self.secure.assert_called_once()
        smtp.data.assert_called_once()
        smtp.close.assert_called_once_with()
