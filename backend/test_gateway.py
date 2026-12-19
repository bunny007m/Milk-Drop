"""No network or merchant credentials. Exercise the Razorpay path using HTTP fixtures."""
from datetime import datetime
import os, tempfile, unittest, hmac
from unittest.mock import patch, Mock
import app

class Gateway(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(patch.dict(os.environ, DB=folder.name+'/test.db', SAMPLE_DATA='0'))
        self.enterContext(patch.multiple(app, demo=False, key='rzp_test_fixture', secret='for-tests',
            users={k:[k,'fixture'] for k in ('admin','farm','driver','a','b')}, people={'a':'One','b':'Two'}))
        self.clock=self.enterContext(patch.object(app,'now',return_value=datetime(2026,5,10,8)))
        self.http=self.enterContext(patch.object(app.requests,'request'))
        self.clients={u:app.app.test_client() for u in app.users}
        for uid in self.clients:self.call(uid,'login',id=uid,password='fixture')
        self.payment=dict(id='pay_A1',order_id='order_A1',currency='INR',status='captured',captured=True,amount=4900,amount_refunded=0)
    def call(self,uid,op,**data):
        r=self.clients[uid].post('/api',json=dict(op=op,**data))
        self.assertIn(r.status_code,(200,403,409,502))
        return r.get_json()
    def order(self,uid='a',amount=4900,order='order_A1',**details):
        self.http.return_value=Mock(ok=True)
        self.http.return_value.json.return_value=dict(id=order,amount=amount,currency='INR',status='created')
        result=self.call(uid,'order',amount=1,**(details or dict(kind='membership',tier='daily')))
        self.assertEqual(result['amount']*100,amount)
        self.assertEqual(self.http.call_args.kwargs['json'],dict(amount=amount,currency='INR'))
        self.assertEqual(self.http.call_args.args,('POST','https://api.razorpay.com/v1/orders'))
        return result['oid']
    def confirm(self,uid='a',sig=None,**overrides):
        self.http.return_value.json.return_value={**self.payment,**overrides}
        return self.call(uid,'confirm',oid='order_A1',pid='pay_A1',
            sig=sig or hmac.digest(b'for-tests',b'order_A1|pay_A1','sha256').hex())
    def test_verified_capture_once(self):
        self.order()
        self.assertIn('error',self.confirm(uid='b'))
        self.assertIn('error',self.confirm(sig='invalid'))
        self.assertEqual(self.http.call_count,1)
        self.assertEqual(self.confirm()['plan']['tier'],'daily')
        self.assertEqual(self.http.call_args.args,('GET','https://api.razorpay.com/v1/payments/pay_A1'))
        self.assertEqual(len(self.confirm()['plan']['history']),1)
        self.assertEqual(self.http.call_count,2)
    def test_mismatches_rejected(self):
        self.order()
        for data in [dict(status='authorized'),dict(status='failed'),dict(amount=1),dict(currency='USD'),
                     dict(order_id='order_XX'),dict(id='pay_other'),dict(captured=False),dict(amount_refunded=500)]:
            with self.subTest(data=data):
                self.assertIn('error',self.confirm(**data))
                self.assertEqual(self.call('a','view')['plan']['tier'],'free')
    def test_network_failure_and_retry(self):
        self.order()
        self.http.side_effect=app.requests.Timeout()
        self.assertIn('error',self.confirm())
        self.assertEqual(self.call('a','view')['plan']['tier'],'free')
        self.http.side_effect=None
        self.assertEqual(self.confirm()['plan']['tier'],'daily')
    def test_supplier_payment(self):
        self.order('driver',10000,kind='society')
        self.assertIn('error',self.confirm(uid='farm',amount=10000))
        self.assertEqual(self.confirm(uid='driver',amount=10000)['society']['tier'],'society')
        self.assertEqual(self.call('farm','view')['society']['tier'],'society')
        self.assertIn('error',self.call('admin','order',kind='society'))
    def test_supplier_quick_test_is_local_to_test_mode(self):
        with patch.object(app,'instant_test',True):
            self.assertTrue(self.call('driver','view')['instantSupplierTest'])
            for _ in range(2):
                state=self.call('driver','order',kind='society')
                self.assertTrue(state['testActivated'])
                self.assertNotIn('oid',state)
                record,=state['society']['history']
                self.assertEqual((record['paid'],record['testAmount']),(0,100))
                self.assertTrue(record['simulatedTest'])
            self.assertIn('qr',self.call('driver','invite'))
            self.assertIn('error',self.call('a','order',kind='society'))
            self.assertIn('error',self.call('admin','order',kind='society'))
            self.http.assert_not_called()
        self.assertTrue(self.call('driver','view')['locked'])
    def test_late_confirmation_credit(self):
        self.order('a',500,kind='single',q=2,d='2026-05-11')
        self.clock.return_value=datetime(2026,5,10,20)
        for _ in range(2):self.assertIn('credit',self.confirm(amount=500)['error'])
        state=self.call('a','view')
        self.assertEqual(state['bill']['due'],-5)
        self.assertFalse(state['upcoming'])

    def test_invalid_gateway_order(self):
        self.http.return_value.json.return_value=dict(id='order_ABC',amount=1,currency='INR',status='created')
        self.assertIn('error',self.call('a','order',kind='membership',tier='daily'))
        self.assertEqual(self.call('a','view')['plan']['tier'],'free')
    def test_refund_never_activates_plan(self):
        self.order()
        self.assertTrue(self.confirm(refund_status='partial',amount_refunded=100)['rejected'])
        self.assertEqual(self.call('a','view')['plan']['tier'],'free')
