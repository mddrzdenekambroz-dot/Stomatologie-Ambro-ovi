"""Handovers and equipment faults are scoped, transactional and linked to shared tasks."""
import base64
from io import BytesIO
from pathlib import Path
import secrets
import sqlite3
import sys
import unittest

from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'api'/'_clinic'))
import access
from collaboration import Rejected
import ops_incidents as incidents
import ops_photos
from workday import Context


class IncidentsTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('CREATE TABLE state(owner INTEGER, kind TEXT, value TEXT, PRIMARY KEY(owner,kind))')
        self.people = {i:dict(id=i, name=f'Test {i}', admin=i==1, permissions=[],role='Test',status='active',
                              email='internal@example.test') for i in range(1,5)}
        self.now = 1800000000
        self.sent = []

    def ctx(self, uid, data=None, screen='predavky'):
        emit = lambda db,*args: self.sent.append(args)
        return Context(self.db,self.people[uid],1,self.people,self.now,screen,data,emit)

    def send(self, uid, data=None, screen='predavky'):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            return incidents.handle(self.ctx(uid,data,screen))

    def create(self, **fields):
        return dict(dict(action='create',title='Převzít balík',place='Recepce',body='Uložit do skříně.',
                         audience='person',to=[3],nonce=secrets.token_hex(16)),**fields)

    def test_visibility_own_assignment_and_replay(self):
        post = self.create()
        row = self.send(2,post)['items'][0]
        self.assertEqual(self.send(2,post)['items'],[row])
        with self.assertRaises(Rejected):
            self.send(2,dict(post,title='Jiné zadání'))
        self.assertEqual(self.send(1)['items'],[])  # admin was not addressed
        data = self.send(3)
        self.assertNotIn('internal@example.test',str(data))
        self.assertTrue(data['items'][0]['mine'])
        self.assertEqual(incidents.summary(self.ctx(3)),{'predavky':1,'zavady':0})
        take = dict(action='take',id=row['id'],version=1)
        for uid in (1,2,4):
            with self.assertRaises(Rejected):
                self.send(uid,take)
        with self.assertRaises(Rejected):
            self.send(3,take,'zavady')
        self.assertEqual(self.send(3,take)['items'][0]['status'],'accepted')
        with self.assertRaises(Rejected) as stale:
            self.send(2,dict(take,action='close'))
        self.assertEqual(stale.exception.status,409)
        self.send(3,dict(take,action='work',version=2))
        self.send(2,dict(take,action='note',note='Děkuji',version=3))
        row = self.send(3,dict(take,action='close',version=4))['items'][0]
        self.assertEqual(row['status'],'done')
        self.assertEqual(row['history'][1]['note'],'Děkuji')
        self.assertEqual(incidents.summary(self.ctx(3))['predavky'],0)

    def test_group_ownership_and_disabled_worker(self):
        self.send(2,self.create(audience='group',to=[3,4]))
        self.assertEqual(incidents.overdue(self.ctx(2)),set())
        self.now+=86400
        self.assertEqual(incidents.overdue(self.ctx(2)),{3,4})
        self.assertEqual(incidents.overdue_screens(self.ctx(4)),{'predavky'})
        self.send(3,dict(action='take',id=1,version=1))
        self.assertEqual(incidents.overdue(self.ctx(2)),{3})
        with self.assertRaises(Rejected):
            self.send(4,dict(action='take',id=1,version=2))
        self.people[3]['permissions']=['no_incidents']
        self.assertEqual(incidents.overdue(self.ctx(2)),{4})
        self.assertEqual(self.send(4,dict(action='take',id=1,version=2))['items'][0]['worker'],4)

    def test_recipient_checks_and_urgent_team_notice(self):
        for changes in (dict(to=[False]),dict(audience='team'),dict(to=[2]),dict(to=[2,4]),dict(to=[99]),
                        dict(author=4),dict(audience='group',to=[]),dict(urgent='false')):
            with self.assertRaises(Rejected):
                self.send(2,self.create(**changes))
        self.send(2,self.create(audience='team',to=[1,3,4],urgent=True),'zavady')
        self.assertEqual(incidents.overdue(self.ctx(2)),{1,3,4})
        self.assertEqual(incidents.overdue_screens(self.ctx(3)),{'zavady'})

    def test_one_private_task_and_one_notification(self):
        self.send(2,self.create(audience='group',to=[3,4]))
        task = dict(action='task',assignee=3,id=1,version=1)
        with self.assertRaises(Rejected):
            self.send(2,dict(task,assignee=1))
        self.people[3]['permissions']=['no_assignments']
        with self.assertRaises(Rejected):
            self.send(2,task)
        self.people[3]['permissions']=[]
        row = self.send(2,task)['items'][0]
        self.assertEqual(row['job'],1)
        self.assertEqual(self.send(3)['items'][0]['job'],1)
        self.assertIsNone(self.send(4)['items'][0]['job'])
        self.assertNotIn('take',self.send(4)['items'][0]['actions'])
        for version in (1,2):
            with self.assertRaises(Rejected):
                self.send(2,dict(task,version=version))
        self.assertEqual(self.sent,[([3],'task',1)])
        self.assertEqual([tuple(r) for r in self.db.execute('SELECT creator,assignee FROM team_job')],[(2,3)])

    def test_scoped_device_and_photo(self):
        with self.db:
            access._put(self.db,1,'manager',{'ops':{'devices':[dict(id='unit', name='Křeslo', room='Ordinace')]}})
        key = next(iter(self.send(1,None,'zavady')['devices']))
        with self.assertRaises(Rejected):
            self.send(2,self.create(device=key),'zavady')
        with self.assertRaises(Rejected):
            self.send(1,self.create(photo='invalid'),'zavady')
        self.assertFalse(self.send(1,None,'zavady')['items'])
        img = BytesIO()
        Image.new('RGB',(4,4)).save(img,format='JPEG')
        data = ops_photos.PREFIX+base64.b64encode(img.getvalue()).decode()
        row = self.send(1,self.create(device=key,photo=data),'zavady')['items'][0]
        self.assertEqual(row['device'],'Křeslo · Ordinace')
        self.assertIsNone(self.send(3,None,'zavady')['items'][0]['device'])
        self.assertTrue(incidents.photo_allowed(self.ctx(3),row['id']))
        self.assertFalse(incidents.photo_allowed(self.ctx(2),row['id']))
        self.db.commit()
        self.send(1,dict(action='removePhoto',version=1,id=row['id']),'zavady')
        self.assertFalse(incidents.photo_allowed(self.ctx(3),row['id']))
