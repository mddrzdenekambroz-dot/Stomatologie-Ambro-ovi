"""Verify the boundary between reusable assets and private pages, entirely offline."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'api'))
import index
import auth
import vercel_state


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, VERCEL_ENV='development',
                                     PORTAL_STATE_KEY=secrets.token_hex(32)))
        self.enterContext(patch.object(auth, 'ITERATIONS', 1000))
        self.store=self.enterContext(patch.object(vercel_state,'_Blob',autospec=True)).return_value
        self.store.read.return_value=None
        self.store.write.return_value='etag1'
        self.person=dict(username='owner',name='Synthetic Owner',email='test@example.test',
                         role='Test',phone='777123456',password=secrets.token_urlsafe(24))
        with vercel_state.State() as data:
            accounts=auth.Auth(data.folder/'ucty.db')
            self.session,self.owner=accounts.register(self.person,bootstrap=True,start_session=True)
            data.commit(bootstrap=True)
        raw=self.store.write.call_args.args[1]
        self.store.read.return_value=('etag1',raw)
        self.store.reset_mock()
        self.server=ThreadingHTTPServer(('127.0.0.1',0),index.handler)
        threading.Thread(target=self.server.serve_forever,args=(.01,),daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self,path,body=None,private=True,expected=200,public=False):
        headers={'Host':'clinic.example.test'}
        if private:headers['Cookie']='ambroz_sid='+self.session
        if body is not None:
            headers.update(Origin='https://clinic.example.test')
            headers['Content-Type']='application/json'
        conn=HTTPConnection(*self.server.server_address,timeout=5)
        try:
            conn.request('POST' if body is not None else 'GET',path,body,headers)
            r=conn.getresponse()
            payload=r.read()
            self.assertEqual(r.status,expected)
            self.assertIn('immutable' if public else 'no-store',r.headers['Cache-Control'])
            if public:
                self.assertNotIn('Set-Cookie',r.headers)
                self.assertNotIn(self.person['name'].encode(),payload)
                self.assertNotIn(self.session.encode(),payload)
            return r.headers,payload
        finally:
            conn.close()

    def test_only_content_addressed_assets_may_be_reused(self):
        headers,data=self.request('/')
        nonce=re.search(rb'<script nonce="([^"]+)"',data)[1]
        self.assertIn("'nonce-"+nonce.decode()+"'",headers['Content-Security-Policy'])
        self.assertNotIn(nonce,self.request('/registrace')[1])
        self.assertLess(len(data),20000)
        asset_urls=re.findall(rb'(?:src|href)="(/assets/[^"]+)" integrity="sha384-([^"]+)"',data)
        self.assertEqual(len(asset_urls),2)
        assets=index.portal.public_assets(index.ROOT)
        for url,digest in asset_urls:
            content=assets[url.decode()][0]
            self.assertEqual(base64.b64encode(hashlib.sha384(content).digest()),digest)
        for url,(body,mime) in assets.items():
            self.assertIn(hashlib.sha256(body).hexdigest(),url)
            headers,returned=self.request(url,public=True)
            self.assertEqual((headers['Content-Type'],returned),(mime,body))
            self.assertEqual(self.request(url,private=False,public=True)[1],returned)
        self.request('/assets/portal-unknown.js',expected=404)
        self.store.read.assert_not_called()

    def test_auth_only_reads_and_unauthenticated_requests(self):
        self.request('/api/history',private=False,expected=401)
        self.request('/vedeni',private=False)
        self.store.read.assert_not_called()
        with patch.object(index.portal,'Stored',side_effect=AssertionError):
            user=json.loads(self.request('/api/state')[1])['user']
            self.assertEqual(user['id'],self.owner['id'])
            self.assertIsNone(json.loads(self.request('/api/state',private=False)[1])['user'])
            self.assertTrue(self.request('/ceniky/vse.pdf')[1].startswith(b'%PDF'))
            self.request('/api/history')
        self.store.write.assert_not_called()

    def test_private_post_validation_and_update_lifecycle(self):
        self.request('/api/persist',b'{"uid":2}',expected=403)
        self.request('/api/persist',b'{"views":{}}',expected=409)
        for body in [b'{"uid":1,"uid":2}',b'{"q":NaN}',b'{"q":1e999}',b'[]']:
            self.request('/api/persist',body,expected=400)
        self.store.write.assert_not_called()
        body=json.dumps(dict(old=self.person['password'],password=secrets.token_urlsafe(24)))
        headers,raw=self.request('/api/password',body)
        self.assertIn('HttpOnly',headers['Set-Cookie'])
        self.assertIn('Max-Age=0',headers['Set-Cookie'])
        self.assertTrue(json.loads(raw)['ok'])
        self.store.write.assert_called_once()
        self.store.read.return_value=('etag2',self.store.write.call_args.args[1])
        self.assertIsNone(json.loads(self.request('/api/state')[1])['user'])

    def test_identical_drafts_do_not_change_database_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'drafts.db'
            db=index.portal.Stored(path)
            db.put(1,draft={'months':{}})
            before=path.read_bytes()
            db.put(1,draft={'months':{}})
            self.assertEqual(before,path.read_bytes())


if __name__=='__main__':
    unittest.main()
