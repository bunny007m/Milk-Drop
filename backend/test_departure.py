"""A completed delivery must stay in the supplier stock ledger when a member leaves."""
from datetime import datetime
import os,tempfile,unittest
from unittest.mock import patch
import app

class Departure(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.dict(os.environ,DB=tmp.name+'/db',SAMPLE_DATA='0'))
        self.enterContext(patch.multiple(app,users={k:[k,'fixture'] for k in ('admin','farm','driver')},
            people={},key=None,secret=None,demo=True))
        self.now=self.enterContext(patch.object(app,'now',return_value=datetime(2026,6,10,9)))
        self.c=app.app.test_client()
        self.d=app.app.test_client()
        def register(client,role,phone):
            self.call(client,'signup',name=role+' Person',accountType=role,password='sample-pass',
                email=role+'@example.org',phone=phone)
            return self.call(client,'login',id=phone,password='sample-pass')
        register(self.d,'driver','9000000001')
        self.buy(self.d,'society')
        self.code=self.call(self.d,'invite')['code']
        register(self.c,'customer','9000000002')
        self.uid=self.call(self.c,'join',code=self.code)['u']
    def call(self,client,op,**fields):
        response=client.post('/api',json=dict(op=op,**fields))
        self.assertEqual(response.status_code,200)
        body=response.get_json()
        self.assertNotIn('error',body)
        return body
    def buy(self,client,kind,**fields):
        oid=self.call(client,'order',kind=kind,**fields)['oid']
        return self.call(client,'confirm',oid=oid)
    def test_leave_after_delivery(self):
        self.buy(self.c,'single',d='2026-06-11',q=2)
        self.now.return_value=datetime(2026,6,11,8)
        self.call(self.d,'yield',q=4)
        self.call(self.d,'Delivered',u=self.uid,q=2)
        self.buy(self.c,'bill')
        self.call(self.c,'leave_group')
        archive=self.call(self.c,'view',areaId=0)
        self.assertEqual(archive['bill']['due'],0)
        self.assertEqual(archive['bill']['lines'][0][2],2)
        staff=self.call(self.d,'view')
        self.assertEqual(staff['left'],2)
        self.assertEqual(staff['report']['week'][-1][1],2)
        for field in ('profiles','people','rows'):self.assertNotIn(self.uid,staff[field])
        rejoined=self.call(self.c,'join',code=self.code)
        self.assertEqual(rejoined['bill'],archive['bill'])
        self.assertEqual(self.call(self.d,'view')['left'],2)
    def test_supplier_removal_cancels_future_without_charge(self):
        self.buy(self.c,'single',d='2026-06-11',q=2)
        self.now.return_value=datetime(2026,6,10,21)
        self.call(self.d,'remove_customer',customer=self.uid)
        self.call(self.c,'logout')
        archive=self.call(self.c,'login',id='customer@example.org',password='sample-pass')
        self.assertEqual(archive['bill']['due'],-5)
        self.assertEqual(archive['upcoming'],[])
    def test_voluntary_late_departure(self):
        self.buy(self.c,'single',d='2026-06-11',q=2)
        self.now.return_value=datetime(2026,6,10,20)
        self.call(self.c,'leave_group')
        archive=self.call(self.c,'view',areaId=0)
        self.assertEqual(archive['bill']['due'],120)
        self.assertEqual(archive['bill']['lines'][0][1],'Late cancellation')
    def test_milk_group_permissions(self):
        self.assertEqual(self.call(self.c,'view')['offered'],['cow'])
        for client,op,data in [(self.c,'offer_milk',dict(offered=['goat'])),
             (self.d,'offer_milk',dict(offered=[])),(self.d,'offer_milk',dict(offered=['invalid'])),
             (self.c,'order',dict(kind='single',milk='buffalo',q=1,d='2026-06-11'))]:
            self.assertIn('error',client.post('/api',json={'op':op,**data}).get_json())
        self.call(self.d,'offer_milk',offered=['goat','buffalo'])
        self.assertEqual(self.call(self.c,'view')['milk'],'goat')
        self.assertEqual(self.call(self.d,'create_group',areaName='West')['offered'],['cow'])
        self.assertEqual(self.call(self.c,'view')['offered'],['goat','buffalo'])
    def test_three_types_and_confirmation_binding(self):
        self.call(self.d,'offer_milk',offered=list(app.MILKS))
        for q,k in enumerate(app.MILKS,1):
            order=self.call(self.c,'order',kind='single',q=q,milk=k,d='2026-06-11')
            result=self.call(self.c,'confirm',oid=order['oid'],milk='cow')
            self.assertEqual(result['milk'],k)
            self.assertEqual(result['upcoming'],[['2026-06-11',q,False]])
            self.assertIn('error',self.c.post('/api',json=dict(op='order',kind='single',q=1,milk=k,d='2026-06-11')).get_json())
        self.now.return_value=datetime(2026,6,11,8)
        for k,litres in zip(app.MILKS,[2,1,0.5]):
            self.call(self.d,'yield',milk=k,q=litres)
        for k,litres in zip(app.MILKS,[1,1,0.5]):
            self.assertEqual(self.call(self.c,'view',milk=k)['rows'][self.uid]['a'],litres)
            self.call(self.d,'Delivered',milk=k,u=self.uid,q=litres)
        bill=self.call(self.c,'view')['bill']
        self.assertEqual(bill['due'],150)
        self.assertEqual(bill['milks'],list(app.MILKS))
        self.assertEqual(self.buy(self.c,'bill')['bill']['due'],0)
        self.call(self.c,'leave_group')
        self.assertEqual(self.call(self.c,'view')['bill']['lines'],bill['lines'])
        self.assertEqual(self.call(self.d,'view')['report']['week'][-1][1],2.5)
    def test_disabled_type_honors_bookings(self):
        self.call(self.d,'offer_milk',offered=['cow','goat','buffalo'])
        self.buy(self.c,'month',q=1,milk='goat',d='2026-06-11')
        order=self.call(self.c,'order',kind='single',q=1,milk='buffalo',d='2026-06-11')
        self.call(self.d,'offer_milk',offered=['cow'])
        self.assertIn('credit',self.c.post('/api',json=dict(op='confirm',oid=order['oid'])).get_json()['error'])
        self.assertEqual(len(self.call(self.c,'view',milk='goat')['upcoming']),30)
        self.assertIn('error',self.c.post('/api',json=dict(op='order',kind='single',q=1,milk='goat',d='2026-08-01')).get_json())
        self.call(self.c,'skip',d='2026-06-11',milk='goat')
        self.assertEqual(self.call(self.c,'view')['bill']['due'],-70)
