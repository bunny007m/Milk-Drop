import tempfile,os,unittest
from unittest.mock import patch
import app
class Contacts(unittest.TestCase):
    def test_private(self):
        users={k:[k,'test'] for k in ['a','b','admin','farm','driver']}
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,DB=folder+'/check.db'),patch.object(app,'users',users),patch.object(app,'people',{'a':'A','b':'B'}):
            c=app.app.test_client()
            def api(op,**data):
                return c.post('/api',json=dict(op=op,**data)).get_json()
            def login(uid):
                api('logout')
                return api('login',id=uid,password='test')
            self.assertTrue(api('view',role='admin')['login'])
            login('a')
            data=dict(phone='9000000000',email='a@example.org',pin=[10,76],address='Example')
            self.assertIn('a',api('profile',**data)['profiles'])
            self.assertIn('error',api('profile',link='https://example.org/'))
            self.assertIn('error',api('profile',pin=[99,23]))
            self.assertEqual(login('b')['profiles'],{})
            self.assertEqual(api('view',u='a',role='admin')['profiles'],{})
            self.assertIn('error',api('profile',**data))
            self.assertEqual(login('9000000000')['role'],'a')
            for role in ['farm','driver']:
                view=login(role)
                if role=='farm':
                    self.assertTrue(view['locked'])
                    order=api('order',kind='society')
                    view=api('confirm',oid=order['oid'])
                self.assertNotIn('email',view['profiles']['a'])
                self.assertEqual(view['profiles']['a']['phone'],'+919000000000')
            self.assertIn('error',api('profile',u='a',**data))
            self.assertEqual(login('admin')['profiles']['a']['email'],data['email'])

    def test_signup(self):
        users={k:[k,'test'] for k in ['a','admin','farm','driver']}
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,DB=folder+'/test.db'),patch.object(app,'users',users),patch.object(app,'people',{'a':'A'}):
            c=app.app.test_client()
            def post(op,**data):return c.post('/api',json=dict(op=op,**data))
            details=dict(name='Sample',phone='9000000000',email='user@example.org',password='sample-test',role='admin')
            self.assertEqual(post('admin').status_code,403)
            self.assertTrue(post('signup',**details).get_json()['registered'])
            self.assertIn('error',post('signup',**details).get_json())
            for identifier in ['USER@example.org','+919000000000']:
                result=post('login',id=identifier,password=details['password']).get_json()
                self.assertFalse(result['staff'])
                self.assertEqual(len(result['people']),1)
                self.assertEqual(post('admin',role='admin').status_code,403)
                post('logout')
            for role in ['farm','driver','admin']:
                post('login',id=role,password='test')
                if role=='admin':post('switch_area',target=0)
                panel=post('admin')
                if role=='admin':
                    self.assertEqual(panel.get_json()['customers'][0]['email'],details['email'])
                    self.assertNotIn(b'password',panel.data)
                else:self.assertEqual(panel.status_code,403)
                post('logout')

    def test_news(self):
        users={k:[k,'test'] for k in ['a','admin','farm','driver']}
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,DB=folder+'/test.db'),patch.object(app,'users',users),patch.object(app,'people',{'a':'A'}):
            def client(role):
                c=app.app.test_client()
                c.post('/api',json=dict(op='login',id=role,password='test'))
                return c
            admin=client('admin')
            customer=client('a')
            owner=client('farm')
            def visible(c):return c.post('/api',json={'op':'view'}).get_json()['news']
            def put(**args):return admin.post('/api',json={'op':'post',**args}).get_json()
            draft=dict(subject='Notice',body='Hello',audience='Customers')
            for c in [customer,owner,client('driver')]:
                for op in ['news','post','remove_post']:
                    self.assertEqual(c.post('/api',json=dict(op=op,role='admin',**draft)).status_code,403)
            order=owner.post('/api',json=dict(op='order',kind='society')).get_json()
            owner.post('/api',json=dict(op='confirm',oid=order['oid']))
            item=put(**draft)['items'][0]
            self.assertFalse(visible(customer))
            live=dict(**draft,postId=item['id'],revision=item['revision'],published=True)
            post=put(**live)['items'][0]
            self.assertEqual(len(visible(customer)),1)
            self.assertFalse(visible(owner))
            self.assertIn('error',put(**live))
            self.assertIn('error',put(**draft,published=True,expiry='2000-01-01'))
            new=put(**dict(live,revision=post['revision'],published=False))['items'][0]
            self.assertFalse(visible(customer))
            result=admin.post('/api',json=dict(op='remove_post',postId=new['id'],revision=new['revision']))
            self.assertEqual(result.get_json()['items'],[])
