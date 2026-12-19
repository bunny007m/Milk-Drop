import tempfile,os,unittest
from unittest.mock import patch
from datetime import datetime
import app
class Society(unittest.TestCase):
    def test_team(self):
        users={k:[k,'test'] for k in ['a','b','admin','farm','driver']}
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,DB=folder+'/test.db'),patch.object(app,'users',users),patch.object(app,'people',{'a':'A','b':'B'}),patch.object(app,'now') as clock:
            clock.return_value=datetime(2026,5,10,8)
            client={k:app.app.test_client() for k in users}
            def call(who,op,**kw):
                return client[who].post('/api',json=dict(op=op,**kw)).get_json()
            for uid in users:
                state=call(uid,'login',id=uid,password='test')
                self.assertEqual(bool(state.get('locked')),uid in ('farm','driver'))
            self.assertEqual(call('a','view')['plan']['tier'],'free')
            self.assertIn('error',call('a','order',kind='society'))
            self.assertIn('error',call('farm','yield',q=1))
            self.assertIn('error',call('driver','news'))
            order=call('driver','order',kind='society',amount=0)
            self.assertEqual(order['amount'],100)
            self.assertIn('error',call('a','confirm',oid=order['oid']))
            self.assertTrue(call('driver','confirm',oid=order['oid'])['report'])
            self.assertEqual(call('farm','view')['society']['expires'],'2026-06-09')
            self.assertIn('error',call('farm','order',kind='society'))
            post=call('driver','post',subject='Notice',body='Tomorrow',audience='Everyone',published=True)['items'][0]
            self.assertEqual(call('b','view')['news'][0]['subject'],'Notice')
            self.assertIn('error',call('farm','remove_post',postId=post['id'],revision=post['revision']))
            self.assertIn('error',call('a','post',subject='Q',body='Q',audience='Everyone'))
            call('a','send',peer='driver',text='Milk')
            self.assertEqual(call('driver','inbox')['peers'][0]['unread'],1)
            for uid in ('admin','b','farm'):self.assertIn('error',call(uid,'chat',peer='a'))
            self.assertEqual(call('b','chat',peer='driver')['messages'],[])
            self.assertEqual(call('driver','chat',peer='a')['messages'][0]['text'],'Milk')
            call('driver','send',peer='a',text='Ok')
            self.assertEqual(call('a','chat',peer='driver')['messages'][1]['text'],'Ok')
            clock.return_value=datetime(2026,6,10,8)
            self.assertTrue(call('driver','view')['locked'])
            self.assertIn('customers',call('admin','admin'))
