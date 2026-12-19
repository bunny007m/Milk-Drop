import os,tempfile,unittest
from unittest.mock import patch
from datetime import datetime
import app

class Rules(unittest.TestCase):
    def test_shortage_and_payments(self):
        with patch.object(app,'users',{}),patch.object(app,'people',dict(zip('abcdef','ABCDEF'))),tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,DB=folder+'/test.db'),patch.object(app,'now',return_value=datetime(2026,1,12,20)):
            client=app.app.test_client()
            def call(op,role='farm',**kw):
                result=client.post('/api',json=dict(op=op,role=role,**kw)).get_json()
                self.assertNotIn('error',result)
                return result
            s=call('yield',q=11)
            self.assertEqual(s['rows']['e']['a'],0)
            self.assertEqual(s['rows']['d']['a'],4)
            self.assertEqual(s['first'],'2026-01-14')
            call('adjust',u='a',q=2)
            self.assertEqual(call('view','e')['rows']['e']['a'],1)
            self.assertEqual(call('Delivered',u='a',q=2)['bill']['due'],-60)
            self.assertEqual(call('No-show',u='e')['bill']['due'],180)
            self.assertEqual(call('skip','f')['bill']['due'],360)
            order=call('order','e',kind='single',q=2,d='2026-01-14')
            for i in range(2):call('confirm','e',oid=order['oid'])
            self.assertEqual(call('skip','e',d='2026-01-14')['bill']['due'],175)
            order=call('order','e',kind='bill')
            self.assertEqual(call('confirm','e',oid=order['oid'])['bill']['due'],0)
