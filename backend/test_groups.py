import os,unittest,tempfile,base64
from unittest.mock import patch
import app
class Groups(unittest.TestCase):
    def test_groups(self):
        users={k:[k,'test'] for k in ['a','admin','farm','driver']}
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,DB=folder+'/test.db'),patch.object(app,'users',users),patch.object(app,'people',{'a':'A'}):
            def client():
                c=app.app.test_client()
                return lambda op,**kw:c.post('/api',json=dict(op=op,**kw)).get_json()
            def create(n,role='customer'):
                c=client()
                phone='90000000'+str(n)
                details=dict(name='Name '+str(n),email=str(n)+'@example.org',phone=phone,password='demo-pass',accountType=role)
                self.assertTrue(c('signup',**details)['registered'])
                state=c('login',id=phone,password='demo-pass')
                if role=='driver':
                    self.assertTrue(state['locked'])
                    self.assertIn('error',c('invite'))
                    oid=c('order',kind='society')['oid']
                    self.assertTrue(c('confirm',oid=oid)['solo'])
                else:
                    self.assertTrue(state['unlinked'])
                    self.assertEqual(state['peers'],[])
                    self.assertIn('error',c('order',kind='month'))
                return c
            a,b=create(10,'driver'),create(11,'driver')
            first=a('view')['areaId']
            invite=a('invite')
            self.assertTrue(base64.b64decode(invite['qr']).startswith(b'\x89PNG'))
            second=a('create_group',areaName='South')['areaId']
            x,y,z=create(12),create(13),create(14)
            self.assertIn('error',x('join',code='invalid'))
            oid=x('order',kind='membership',tier='family')['oid']
            x('confirm',oid=oid)
            self.assertEqual(x('join',code=invite['code'])['plan']['tier'],'family')
            y('join',code=invite['code'])
            z('join',code=a('invite')['code'])
            self.assertNotIn(x('view')['u'],a('view')['people'])
            self.assertIn('error',b('switch_area',target=first))
            self.assertIn('error',b('chat',peer=x('view')['u']))
            self.assertEqual(a('switch_area',target=first)['role'],'driver')
            self.assertEqual(len(a('view')['peers']),2)
            self.assertIn('error',a('view',areaId=second))
            x('send',peer='driver',text='house A')
            self.assertEqual(y('chat',peer='driver')['messages'],[])
            self.assertEqual(a('inbox')['peers'][0]['label'],'Name 12')
            self.assertIn('error',x('create_group',areaName='blocked'))
            self.assertNotEqual(a('rotate_code')['code'],invite['code'])
            self.assertIn('error',create(15)('join',code=invite['code']))
            self.assertEqual(len(a('chat',peer=x('view')['u'])['messages']),1)
            admin=client()
            admin('login',id='admin',password='test')
            self.assertIn('error',admin('invite'))
            self.assertIn('error',admin('create_group',areaName='blocked'))
            self.assertIn('error',x('invite'))
            x('logout')
            self.assertEqual(x('login',id='Name 12',password='demo-pass')['areaId'],first)
            latest = a('invite')['code']
            self.assertTrue(y('leave_group', areaId=first)['left'])
            self.assertTrue(y('view', areaId=0)['unlinked'])
            self.assertEqual(y('join', code=latest)['areaId'], first)
            customer = x('view')['u']
            self.assertIn('error', b('remove_customer', customer=customer))
            self.assertTrue(a('remove_customer', customer=customer)['removed'])
            self.assertNotIn(customer, a('view')['people'])
            self.assertIn('error', a('chat', peer=customer))
            x('logout')
            self.assertTrue(x('login', id='Name 12', password='demo-pass')['unlinked'])
            self.assertIn('error', x('join', code=latest))
