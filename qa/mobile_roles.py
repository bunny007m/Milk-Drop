import os,sys,tempfile,threading,logging,json
from pathlib import Path
from datetime import datetime
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
sys.path.insert(0,str(Path('backend').resolve()))
tmp=tempfile.TemporaryDirectory()
os.environ['MILKDROP_TEST_APP']='true'
os.environ.update(DB=tmp.name+'/db',ACCOUNTS=json.dumps({k:[k,'testing-only'] for k in ('admin','farm','driver')}),SAMPLE_DATA='0')
for k in ['RAZORPAY_KEY_ID','RAZORPAY_KEY_SECRET']:os.environ.pop(k,None)
import app
clock=datetime(2026,5,10,9)
app.now=lambda:clock
logging.getLogger('werkzeug').setLevel(logging.ERROR)
server=make_server('127.0.0.1',0,app.app,threaded=True)
threading.Thread(target=server.serve_forever,daemon=True).start()
url='http://127.0.0.1:'+str(server.server_port)
errors=[]
def click(p,s):p.get_by_text(s,exact=True).first.click()
def wait(p,s):p.get_by_text(s,exact=True).first.wait_for(timeout=7500)
def register(i,name,supplier=False):
 p=b.new_page(viewport={'width':375,'height':812},is_mobile=True,has_touch=True)
 p.set_default_timeout(9000)
 p.on("pageerror",lambda e:errors.append(str(e)))
 p.on('request',lambda req:errors.append('Unexpected gateway') if 'razorpay' in req.url else None)
 p.on("dialog",lambda d:d.accept())
 p.goto(url)
 if i:
  click(p,'Sign up')
  if supplier:click(p,'Milk supplier')
  assert not p.locator('#groupCode').count()
  p.fill('#signupName',name);p.fill('#signupEmail',f'user{i}@example.org');p.fill('#signupPhone',f'900000000{i}');p.fill('#pw','testing-only')
  click(p,'Create account')
 p.fill('#user',name if i!=2 else '9000000002');p.fill('#pw','testing-only');p.click('#authForm button')
 p.wait_for_selector('header')
 assert bool(p.get_by_text('Admin panel',exact=True).count())==(not i)
 return p
def pay(p,amount):
 with p.expect_response(lambda r:r.url.endswith('/api') and r.request.post_data_json['op']=='order') as resp:
  click(p,'Pay ₹'+str(amount)+' · Test')
 r=resp.value.json()
 assert 'error' not in r and not r.get('oid'),r.get('error')
 if r.get('testPayment'):
  assert r['testPayment']['amount']==amount and r['testPayment']['collected']==0
 else:assert r['testActivated']
 p.wait_for_selector('dialog[open]',state='hidden')
 print('One tap ₹'+str(amount),'OK')
 return r
def stage(p,s):
 p.wait_for_timeout(670)
 print(s)
 p.screenshot(path=str(Path(tmp.name)/(s+'.png')))
def run():
 global b,clock
 d=register(1,'Test Dairy',True)
 pay(d,100)
 click(d,'+ Create delivery group');d.fill('#placeName','QA North');click(d,'Create group & code')
 d.wait_for_selector('#inviteCode');code=d.inner_text('#inviteCode');assert len(code)==10
 d.keyboard.press('Escape')
 assert not d.locator('#groupCode').count()
 stage(d,'supplier')
 c=register(2,'Meera')
 click(c,'മലയാളം');click(c,'English')
 click(c,'View plans')
 assert c.locator('.planCard').count()==4
 assert pay(c,149)['plan']['tier']=='plus'
 def join(p):
  p.fill('#groupCode',code);click(p,'Join group');wait(p,'Delivery chat')
 join(c)
 click(c,'Delivery chat');c.fill('#draft','Hello supplier');click(c,'Send');c.wait_for_selector('.mine')
 d.reload();click(d,'Chat');d.click('.chatname');wait(d,'Hello supplier')
 d.fill('#draft','Good morning');click(d,'Send');c.wait_for_selector('.bubble:not(.mine)',timeout=7000)
 for p in (c,d):p.keyboard.press('Escape')
 print('Private chat OK')
 click(d,'News');click(d,'+ Add news');d.fill('#subject','Morning delivery');d.fill('#bodyText','Test notice');click(d,'Publish')
 d.wait_for_selector('text=Published');d.keyboard.press('Escape')
 c.reload();wait(c,'Morning delivery')
 click(c,'Bookings');click(c,'One day');c.fill('#qtyInput','2');pay(c,5)
 e=register(3,'Sara');join(e)
 click(e,'Bookings');click(e,'Monthly milk booking');pay(e,2015)
 clock=datetime(2026,5,11,7)
 d.reload();click(d,'+ Log yield');d.fill('#qtyInput','2');click(d,'Save & allocate')
 d.wait_for_selector('p.warn');stage(d,'shortage')
 assert '1 / 2 L' in d.inner_text('body')
 d.locator('.line').filter(has_text='Meera').get_by_label('Manage delivery').click()
 click(d,'Record delivered litres');wait(d,'1 / 2 delivered')
 c.reload();click(c,'Billing');assert pay(c,60)['bill']['due']==0
 with c.expect_download() as dl:c.locator('button[onclick="downloadBill()"]').click()
 assert 'Balance due (INR),,0' in dl.value.path().read_text()
 stage(c,'customer')
 a=register(0,'admin')
 click(a,'Admin panel');a.locator('dialog').get_by_text('Delivery groups').click()
 a.locator('dialog .line').filter(has_text='QA North').get_by_text('Switch').click()
 a.wait_for_selector('dialog',state='hidden');click(a,'Admin panel');a.wait_for_selector('dialog .line')
 assert 'user2@example.org' in a.inner_text('dialog')
 stage(a,'admin')
 a.keyboard.press('Escape')
 click(a,'Admin panel')
 a.locator('dialog').get_by_text('News & updates').click()
 click(a,'+ New update');a.fill('#subject','Admin bulletin');a.fill('#bodyText','QA announcement')
 click(a,'Save draft');wait(a,'Draft');click(a,'Publish');a.wait_for_selector('dialog >> text=Unpublish')
 a.keyboard.press('Escape')
 e.reload();wait(e,'Admin bulletin')
 click(e,'No delivery / Opt out');assert 'Late cancellation' in e.inner_text('dialog')
 click(e,'Confirm opt-out');wait(e,'Late cancellation')
 click(e,'Bookings');e.get_by_text('View',exact=True).first.click()
 click(e,'No delivery / Opt out');assert 'No charge' in e.inner_text('dialog')
 click(e,'Confirm opt-out');wait(e,'Skipped')
 print('Admin publication and early/late opt-out OK')
 click(c,'Leave delivery group');c.wait_for_selector('#groupCode')
 join(c);d.reload();click(d,'Contacts')
 d.locator('section').filter(has_text='Meera').get_by_text('Remove customer').click()
 d.get_by_text('Customer removed from the group.',exact=True).wait_for()
 c.reload();c.wait_for_selector('#user, #groupCode')
 assert not errors,errors
 print('All UI flows passed')
with sync_playwright() as driver:
 b=driver.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),args=['--disable-dev-shm-usage'])
 try:run()
 except:
  import traceback;traceback.print_exc()
  print('JS errors:',errors)
  for context in b.contexts:
   for p in context.pages:print(p.inner_text('body')[-530:])
  raise
 finally:b.close();server.shutdown()
