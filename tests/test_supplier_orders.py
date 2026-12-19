"""Transactional receipt scenarios with synthetic supplier and stock records."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'api'/'_clinic'))
import access
import portal
import prices
import staff
import supplier_orders as orders

A='7612412427493'
B='96385074'


class SupplierTest(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store=portal.Stored(Path(temp.name)/'stock.db')
        self.rows=[
            dict(id='sample-a',ean=A,qty=3,min=5,order=0,unit='ks',name='Materiál A'),
            dict(id='sample-b',ean=B,qty=5,min=5,order=0,unit='bal.',name='Materiál B')]
        self.base=dict(team=staff.initial(),ops={'stock':self.rows},purchaseCart=[
            dict(ean=code,shop='medplus',name='Pilotaž',qty=3,price=None,currency='',url='',checked='')
            for code in (A,B)])
        self.rev=access.persist(self.store,1,0,self.base,{})
        self.record=dict(action='record',shop='medplus',reference='PO-1',
                         lines=[dict(ean=A,packages=3,units=8),dict(ean=B,packages=3,units=1)])

    def send(self, change, rev=None, actor=1):
        normalized=orders.normalize(change,prices.SEARCH_LINKS)
        response=access.change_supplier_order(self.store,1,actor,self.rev if rev is None else rev,normalized)
        self.rev=response['revision']
        return response

    def test_receipt_replays_and_validates_entire_delivery_before_stock_update(self):
        start=self.send(self.record)
        self.assertEqual(start['cart'],[])
        self.assertEqual([x['qty'] for x in start['stock']],[3,5])
        okey=start['orders'][0]['id']
        r=dict(action='receive',order=okey,reference='DL-1',lines={A:2,B:4})
        with self.assertRaises(ValueError):
            self.send(r)
        self.assertEqual(access.manager(self.store,1)[0]['ops']['stock'],self.rows)
        shipped=self.send(dict(r,lines={A:2,B:1}),actor=2)
        self.assertEqual([x['qty'] for x in shipped['stock']],[19,6])
        self.assertEqual(shipped['stock'][0]['movements'][0]['actor'],2)
        self.assertEqual(orders.open_units(access.manager(self.store,1)[0]),{'sample-a':8,'sample-b':2})
        replay=self.send(dict(r,lines={B:1,A:2}),rev=0,actor=2)
        self.assertTrue(replay['duplicate'])
        self.assertEqual(replay,dict(shipped,duplicate=True))
        with self.assertRaises(ValueError):
            self.send(dict(r,reference='dl-1',lines={A:1}))
        with self.assertRaises(access.Conflict):
            self.send(dict(r,reference='DL-2',lines={A:1,B:2}),rev=0)
        final=self.send(dict(r,reference='DL-2',lines={A:1,B:2}))
        self.assertEqual([x['qty'] for x in final['stock']],[27,8])
        self.assertEqual(final['orders'][0]['status'],'received')

    def test_pending_order_cannot_be_deleted_or_forged_and_cancel_keeps_inventory(self):
        start=self.send(self.record)
        def model():return access.manager(self.store,1)[0]
        for edit in (
            lambda m:m.pop(orders.KEY),
            lambda m:m['ops']['stock'].pop(0),
            lambda m:m['ops']['stock'][0].update(unit='bal.'),
            lambda m:m['ops']['stock'][0].update(qty=9),
        ):
            changed=model()
            edit(changed)
            with self.assertRaises(ValueError):
                access.persist(self.store,1,self.rev,changed,{})
        stock=access.read(self.store,1,'stock',True)['data']['items']
        key=next(x['id'] for x in stock if x.get('ean')==A)
        with self.assertRaises(ValueError):
            access.edit_module(self.store,1,9,'stock',self.rev,dict(id=key,movement='in',amount=1))
        self.rev=access.edit_module(self.store,1,9,'stock',self.rev,dict(id=key,movement='out',amount=1))
        current=model()
        current['purchaseCart']=deepcopy(self.base['purchaseCart'])
        self.rev=access.persist(self.store,1,self.rev,current,{})
        with self.assertRaisesRegex(ValueError,'čeká na dodání'):
            self.send(dict(self.record,reference='PO-2'))
        closed=self.send(dict(action='close',order=start['orders'][0]['id'],reference='ST-1'))
        self.assertEqual(closed['orders'][0]['status'],'closed')
        self.assertEqual([x['qty'] for x in closed['stock']],[2,5])
        self.assertFalse(orders.open_units(model()))

    def test_conversion_and_input_boundaries(self):
        original=self.record['lines'][0]
        invalid=[dict(original,units=True),dict(original,packages=0),dict(original,units=999999),
                 dict(original,units=1.5),dict(original,qty=3)]
        for row in invalid:
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.send(dict(self.record,lines=[row]))
        with self.assertRaisesRegex(ValueError,'množství v košíku'):
            self.send(dict(self.record,lines=[dict(original,packages=2)]))
        with self.assertRaises(ValueError):
            self.send(dict(self.record,reference='ref\ninvalid'))
        self.assertEqual(access.manager(self.store,1)[0]['ops']['stock'],self.rows)
