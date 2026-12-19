"""Verify team workflows across independent invocations using in-memory Blob storage."""
from collections import defaultdict, deque
import json
import time
import unittest
from unittest.mock import patch

if __package__:
    from . import test_delivery
else:
    import test_delivery
import auth
import index
import vercel_state
import workday


class WorkdayCloudTest(unittest.TestCase):
    request = test_delivery.DeliveryTest.request

    def setUp(self):
        test_delivery.DeliveryTest.setUp(self)
        self.enterContext(patch.object(index, 'recent', defaultdict(deque)))
        self.store.write.side_effect = self.save
        self.owner_token = self.session
        self.uid = self.owner['id']
        with vercel_state.State() as data:
            accounts = auth.Auth(data.folder / 'ucty.db')
            person = dict(self.person, username='staff', name='Staff', email='staff@example.test')
            self.staff = accounts.register(person)['id']
            accounts.update(self.uid, dict(id=self.staff, status='active'))
            self.staff_token, _ = accounts.login(person)
            data.commit()
        self.store.reset_mock()
        self.post = dict(user=self.uid, screen='nastenka', action='publish',
                         title='Porada', body='V deset hodin', required=True, urgent=False, nonce='a'*32)

    def save(self, name, payload, expected):
        self.assertEqual(expected, self.store.read.return_value[0])
        tag = expected + 'x'
        self.store.read.return_value = (tag, payload)
        return tag

    def counts(self):
        return json.loads(self.request(f'/api/inbox?user={self.staff}')[1])['workday']['counts']

    def test_receipt_survives_reload_and_updates_personal_badge(self):
        self.request('/api/workday', json.dumps(self.post))
        self.session = self.staff_token
        self.assertEqual(self.counts()['nastenka'], 1)
        notice, = json.loads(self.request(f'/api/workday?user={self.staff}&screen=nastenka')[1])['items']
        self.assertTrue(notice['pending'])
        self.assertNotIn('receipts', notice)
        with patch.object(workday, 'time') as clock:
            clock.time.return_value = time.time() + 86401
            alerts = json.loads(self.request(f'/api/inbox?user={self.staff}')[1])['workday']['alerts']
            self.assertIn('board', alerts)
        self.request('/api/workday', json.dumps(dict(user=self.staff, screen='nastenka',
                                                     action='confirm', id=notice['id'])))
        self.assertEqual(self.counts()['nastenka'], 0)
        self.session = self.owner_token
        item, = json.loads(self.request(f'/api/workday?user={self.uid}&screen=nastenka')[1])['items']
        self.assertIsNotNone(item['receipts'][0]['confirmed'])
        self.assertEqual(self.store.write.call_count, 2)

    def test_unsigned_mismatched_and_employee_publications_never_write(self):
        self.request('/api/workday', json.dumps(self.post), private=False, expected=401)
        self.request('/api/room-qr?room=1', private=False, expected=401)
        self.store.read.assert_not_called()
        self.request('/api/workday', json.dumps(dict(self.post, user=self.staff)), expected=403)
        self.request(f'/api/workday?user={self.staff}&screen=nastenka', expected=403)
        self.session = self.staff_token
        self.request('/api/workday', json.dumps(self.post), expected=403)
        self.request('/api/workday', json.dumps(dict(self.post, user=self.staff)), expected=403)
        self.store.write.assert_not_called()

    def test_conflict_does_not_confirm_or_duplicate_publication(self):
        self.store.write.side_effect = vercel_state.Conflict()
        self.request('/api/workday', json.dumps(self.post), expected=409)
        self.store.write.side_effect = self.save
        self.session = self.staff_token
        self.assertEqual(self.counts()['nastenka'], 0)
        self.session = self.owner_token
        for _ in range(2):
            payload = self.request('/api/workday', json.dumps(self.post))[1]
            self.assertEqual(len(json.loads(payload)['items']), 1)

    def test_live_permissions_and_room_label(self):
        self.session = self.staff_token
        headers, body = self.request('/api/room-qr?room=1')
        self.assertEqual(headers['Content-Type'], 'image/png')
        self.assertTrue(body.startswith(b'\x89PNG\r\n\x1a\n'))
        with vercel_state.State() as data:
            auth.Auth(data.folder / 'ucty.db').update(self.uid, dict(id=self.staff,
                permissions=['no_board', 'no_checks', 'no_incidents', 'no_leave_requests']))
            data.commit()
        self.store.reset_mock()
        self.request('/api/room-qr?room=1', expected=403)
        for screen in ('nastenka', 'kontroly', 'volno', 'predavky', 'zavady'):
            self.request(f'/api/workday?user={self.staff}&screen={screen}', expected=403)
        self.assertEqual(self.counts(), {})
        self.store.write.assert_not_called()
