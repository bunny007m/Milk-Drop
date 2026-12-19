import os,tempfile,unittest
from datetime import datetime
from unittest.mock import patch
import app
class Plans(unittest.TestCase):
    def test_plans(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,DB=folder+'/trial.db',SAMPLE_DATA='1'),patch.object(app,'users',{}),patch.object(app,'people',dict(zip('abcdef','ABCDEF'))),patch.object(app,'now') as clock:
            clock.return_value=datetime(2026,1,31,10)
            client=app.app.test_client()
            for uid,tier,price in [('a','daily',49),('b','family',99),('c','plus',149)]:
                def call(op,**kw):return client.post('/api',json=dict(role=uid,op=op,**kw)).get_json()
                before=call('view')
                self.assertEqual(before['plan']['tier'],'free')
                self.assertIn('error',call('order',kind='membership',tier='other'))
                order=call('order',kind='membership',tier=tier,amount=1)
                self.assertEqual(order['amount'],price)
                self.assertEqual(call('view')['plan']['tier'],'free')
                for _ in range(2):after=call('confirm',oid=order['oid'])
                self.assertEqual(len(after['plan']['history']),1)
                self.assertEqual(after['plan']['tier'],tier)
                self.assertEqual(after['bill'],before['bill'])
                self.assertEqual(after['plan']['expires'],'2026-02-28')
                self.assertEqual(len(after['plan']['week']),7)
                self.assertEqual('months' in after['plan'],price>=99)
                self.assertIn('error',call('order',kind='membership',tier='plus'))
            clock.return_value=datetime(2026,3,1)
            self.assertEqual(call('view')['plan']['tier'],'free')
