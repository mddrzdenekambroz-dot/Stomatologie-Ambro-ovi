"""Cloud adapter with throwaway accounts, a local snapshot and no real push service."""
from contextlib import contextmanager
from datetime import datetime, timezone
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api'))
import index


class ScheduledTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.exists = True
        self.actions = []
        self.conflicts = 0

        @contextmanager
        def state():
            self.actions.append('load')
            yield self

        self.key = secrets.token_hex(32)
        for setting in (patch.dict(os.environ, {'VERCEL_ENV': 'production', 'CRON_SECRET': self.key}),
                        patch.object(index, 'State', state)):
            setting.start()
            self.addCleanup(setting.stop)
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), index.handler)
        threading.Thread(target=self.server.serve_forever,args=(.02,),daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def commit(self, **kw):
        self.actions.append('commit')
        if self.conflicts:
            self.conflicts -= 1
            raise index.Conflict()

    def request(self, path='/api/reminders/morning', method='GET', key=None, token=None, data=None):
        headers = {'Host':'clinic.example.test'}
        if key:
            headers['Authorization'] = 'Bearer ' + key
        if token:
            headers.update(Cookie='ambroz_sid='+token,Origin='https://clinic.example.test')
        if data:
            headers['Content-Type'] = 'application/json'
            headers['Sec-Fetch-Site'] = 'same-origin'
        conn = HTTPConnection(*self.server.server_address, timeout=6)
        try:
            conn.request(method, path, body=json.dumps(data) if data else None, headers=headers)
            response = conn.getresponse()
            self.assertIn('no-store', response.getheader('Cache-Control'))
            content = response.read()
            return response.status, json.loads(content) if content else None
        finally:
            conn.close()

    def test_external_requests_are_rejected_before_loading_accounts(self):
        for method, key in [('GET', None), ('GET','invalid'), ('HEAD',self.key), ('POST',self.key)]:
            self.assertEqual(self.request(method=method,key=key)[0],403)
        with patch.dict(os.environ, {'VERCEL_ENV':'preview'}):
            self.assertEqual(self.request(key=self.key)[0],403)
        with patch.dict(os.environ, {'CRON_SECRET':''}):
            self.assertEqual(self.request(key=self.key)[0],403)
        self.assertEqual(self.actions, [])

    def test_retry_uses_the_new_snapshot_and_sends_only_after_commit(self):
        self.conflicts = 1
        def deliver(app,pending):
            self.actions.append(('send',pending))
            return False
        with patch.object(index.portal.reminders,'reserve',side_effect=[['old'],['current'],[],[1],[2],[3]]), \
                patch.object(index.portal.notices,'deliver',side_effect=deliver):
            self.assertEqual(self.request(key=self.key),(200,{'ok':True}))
            self.assertEqual(self.actions,['load','commit','load','commit',('send',['current'])])
            self.actions.clear()
            self.assertEqual(self.request(key=self.key)[0],200)
            self.assertEqual(self.actions,['load'])
            self.actions.clear()
            self.conflicts = 3
            self.assertEqual(self.request(key=self.key)[0],503)
            self.assertEqual(self.actions,['load','commit']*3)

    def test_personal_profile_and_private_device_on_live_adapter(self):
        auth = index.portal.Auth(self.folder/'ucty.db')
        owner = dict(username='owner',name='Test',password=secrets.token_urlsafe(24),
                     email='owner@example.test',role='Test',phone='777123456')
        _, admin = auth.register(owner,bootstrap=True,start_session=True)
        other = dict(owner,username='test',email='test@example.test')
        uid = auth.register(other)['id']
        auth.update(admin['id'],dict(id=uid,status='active',permissions=[]))
        token, _ = auth.login(other)
        path = '/api/profile'
        self.assertEqual(self.request(path+'?uid='+str(uid))[0],401)
        self.assertEqual(self.request(path+'?uid=1',token=token)[0],403)
        def post(data,endpoint=path):
            return self.request(endpoint,'POST',token=token,data=data)
        self.assertEqual(post(dict(uid=1,action='settings'))[0],403)
        code, profile = self.request(path+'?uid='+str(uid),token=token)
        self.assertEqual((code,profile['canAttendance'],profile['devices']),(200,False,0))
        previous = {k:profile[k] for k in ('phone','email')}
        contacts = dict(uid=uid,action='contacts',previous=previous,password=other['password'],
                        phone='777123457',email='new@example.test')
        self.assertEqual(post(contacts)[0],200)
        self.assertEqual(post(contacts)[0],409)
        self.assertEqual(auth.profile(uid)['email'],contacts['email'])
        self.assertEqual(auth.profile(admin['id'])['email'],owner['email'])
        self.assertEqual(post(dict(user=uid, action='prepare'),'/api/notices')[0],200)
        subscription = dict(endpoint='https://example.test/synthetic')
        with patch.object(index.portal.notices.MobilePush,'validate',return_value=subscription):
            result,device = post(dict(user=uid,action='subscribeReminders',subscription=subscription),'/api/notices')
        self.assertEqual(result,200)
        self.assertFalse(device['prefs']['pushChat'] or device['prefs']['pushTask'])
        trial = dict(user=uid,action='testLunch')
        self.assertEqual(post(dict(trial,user=admin['id']),'/api/notices')[0],403)
        second = dict(endpoint='https://example.test/phone')
        with patch.object(index.portal.notices.MobilePush,'validate',return_value=second):
            self.assertEqual(post(dict(user=uid,action='subscribeReminders',subscription=second),'/api/notices')[0],200)
        with patch.object(index.portal.notices,'send',side_effect=['ok','gone']) as sent:
            code, result = post(trial,'/api/notices')
            self.assertEqual(code,200)
            self.assertEqual(result['lunchTest'],dict(total=2,accepted=1,expired=1))
            self.assertEqual(len(result['devices']),1)
            self.assertEqual([c.args[2]['tag'] for c in sent.call_args_list],['team-lunch-test']*2)
        prefs = profile['prefs']
        updated = dict(prefs,lunch=dict(enabled=True,push=True,days=[1],slot='morning'))
        clock = datetime(2026,3,2,7,10,tzinfo=timezone.utc)
        with patch.object(index.portal.reminders,'datetime',wraps=datetime) as now, \
                patch.object(index.portal.notices, 'send', return_value='ok') as sent:
            now.now.return_value = clock
            self.assertEqual(post(dict(uid=uid,action='settings',previous=prefs,prefs=updated))[0],200)
            self.assertEqual(self.request(key=self.key)[0],200)
            self.assertEqual(self.request(key=self.key)[0],200)
            sent.assert_called_once()
            self.assertEqual(sent.call_args.args[2]['tag'],'team-lunch')
