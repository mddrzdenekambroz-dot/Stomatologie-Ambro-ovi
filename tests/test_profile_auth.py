"""Own contact editing with isolated, synthetic accounts."""
import base64
from pathlib import Path
import secrets
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api' / '_clinic'))
import auth


class ContactProfileTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.accounts = app = auth.Auth(Path(temp.name) / 'accounts.db')
        self.password = secrets.token_urlsafe(24)
        data = dict(username='owner', email='owner@example.test', name='Správce',
                    phone='777123456', role='Test', password=secrets.token_urlsafe(24))
        self.owner_token, owner = app.register(data, bootstrap=True, start_session=True)
        self.owner = owner['id']
        data.update(username='staff@example.test', email='staff@example.test', name='Zaměstnanec',
                    phone='777123457', role='Asistence', password=self.password)
        self.uid = app.register(data)['id']
        app.update(self.owner, dict(id=self.uid, status='active', permissions=['attendance']))
        self.token, self.before = app.login(data)
        self.change = dict(uid=self.uid, email='contact@EXAMPLE.TEST', phone='00420 777 123 458',
                           previous=dict(email=data['email'], phone=data['phone']), password=self.password)

    def test_edit_preserves_login_and_access(self):
        app = self.accounts
        owner = app.profile(self.owner)
        saved = app.update_profile(self.uid, self.token, self.change)
        self.assertEqual(saved, dict(id=self.uid, name='Zaměstnanec', role='Asistence',
                                     username='staff@example.test', email='contact@example.test',
                                     phone='+420777123458'))
        self.assertEqual(app.profile(self.uid), saved)
        self.assertEqual(app.profile(self.owner), owner)
        self.assertEqual(app.user(self.token), dict(self.before, email=saved['email']))
        self.assertEqual(app.login(dict(username=saved['username'], password=self.password))[1],
                         app.user(self.token))
        with self.assertRaises(auth.ProfileConflict):
            app.update_profile(self.uid, self.token, dict(self.change, phone='777123459'))
        self.assertEqual(app.profile(self.uid), saved)

    def test_only_own_active_session_and_contact_fields(self):
        app = self.accounts
        original = app.profile(self.uid)
        for token, changes in [(self.owner_token, {}), (self.token, {'uid':self.owner}),
                               (self.token, {'role':'Test'}), (self.token, {'admin':True}),
                               (self.token, {'username':'new'}), (self.token, {'password':'wrong'})]:
            with self.assertRaises(ValueError):
                app.update_profile(self.uid, token, dict(self.change, **changes))
        for k, value in [('phone',''), ('phone','123'), ('email',''), ('email','bad@')]:
            with self.assertRaises(auth.FieldError) as caught:
                app.update_profile(self.uid, self.token, {**self.change, k:value})
            self.assertEqual(caught.exception.field, k)
        self.assertEqual(app.profile(self.uid), original)
        app.update(self.owner, dict(id=self.uid, status='disabled'))
        with self.assertRaises(ValueError):
            app.profile(self.uid)
        with self.assertRaises(ValueError):
            app.update_profile(self.uid, self.token, self.change)

    def test_legacy_account_and_session_revocation_during_save(self):
        app = self.accounts
        with app._connection(write=True) as db:
            db.execute('DELETE FROM auth_phones WHERE account=?', (self.uid,))
        self.assertEqual(app.profile(self.uid)['phone'], '')
        self.change['previous']['phone'] = ''
        reauth = app._reauth
        def sign_out(*args):
            digest = reauth(*args)
            app.logout(self.token)
            return digest
        with patch.object(app, '_reauth', sign_out), self.assertRaises(ValueError):
            app.update_profile(self.uid, self.token, self.change)
        self.assertEqual(app.profile(self.uid)['phone'], '')
        token, _ = app.login(dict(username=self.before['username'], password=self.password))
        app.update_profile(self.uid, token, self.change)
        self.assertEqual(app.profile(self.uid)['phone'], '+420777123458')

    def test_enrolled_factor_required_and_recovery_code_is_single_use(self):
        app = self.accounts
        secret = app.security(self.uid, self.token, dict(action='begin', password=self.password))['secret']
        code = auth._totp(base64.b32decode(secret), int(time.time()) // 30)
        backup = app.security(self.uid, self.token, dict(action='confirm', password=self.password,
                                                        otp=code))['codes'][0]
        with self.assertRaises(auth.FieldError) as caught:
            app.update_profile(self.uid, self.token, self.change)
        self.assertEqual(caught.exception.field, 'otp')
        data = dict(self.change, otp=backup)
        saved = app.update_profile(self.uid, self.token, data)
        with self.assertRaises(auth.FieldError):
            app.update_profile(self.uid, self.token, dict(data, email='other@example.test',
                               previous={k:saved[k] for k in ('phone','email')}))
        self.assertEqual(app.profile(self.uid), saved)
