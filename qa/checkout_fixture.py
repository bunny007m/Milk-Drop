"""Run the web checkout with synthetic provider replies. No merchant/network access."""
from pathlib import Path
import os,sys,threading,tempfile,json,logging,hmac
from datetime import datetime
from unittest.mock import Mock
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
sys.path.insert(0,str(Path('backend').resolve()))
tmp=tempfile.TemporaryDirectory()
os.environ.update(DB=tmp.name+'/db',ACCOUNTS=json.dumps({k:[k,'testing-only'] for k in ('admin','farm','driver','a')}),SAMPLE_DATA='0')
for k in ['RAZORPAY_KEY_ID','RAZORPAY_KEY_SECRET']:os.environ.pop(k,None)
import app
app.now=lambda:datetime(2026,5,10,9)
app.demo=False
app.key='rzp_test_fixture'
app.secret='synthetic'
calls=[]
signature=hmac.digest(b'synthetic',b'order_example|pay_success','sha256').hex()
def request(method,url,**args):
 calls.append(method)
 r=Mock(ok=True)
 if method=='POST':
  assert url.endswith('/orders') and args['json']==dict(amount=4900,currency='INR')
  r.json.return_value=dict(id='order_example',currency='INR',amount=4900,status='created')
 else:
  assert url.endswith('/payments/pay_success')
  if calls.count('GET')==1:raise app.requests.Timeout()
  r.json.return_value=dict(id='pay_success',currency='INR',order_id='order_example',amount=4900,status='captured',captured=True,amount_refunded=0)
 return r
app.requests.request=request
logging.getLogger('werkzeug').setLevel(logging.ERROR)
srv=make_server('127.0.0.1',0,app.app,threaded=True)
threading.Thread(target=srv.serve_forever,daemon=True).start()
with sync_playwright() as driver:
 b=driver.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),args=['--disable-dev-shm-usage'])
 p=b.new_page(viewport={'width':375,'height':812},is_mobile=True)
 p.set_default_timeout(7000)
 p.on('pageerror',lambda error:print('JS error:',error))
 stub="""window.Razorpay=class {
    constructor(opts){this.opts=opts}
    on(name,fn){if(name==='payment.failed')this.fail=fn}
    open(){
      if(this.opts.order_id!=='order_example'||this.opts.amount!==4900||this.opts.currency!=='INR')throw Error('Wrong checkout')
      this.fail()
      setTimeout(()=>this.opts.handler({razorpay_payment_id:'pay_success',razorpay_order_id:this.opts.order_id,razorpay_signature:'SIG'}),800)
    }}""".replace('SIG',signature)
 p.route('https://checkout.razorpay.com/**',lambda r:r.fulfill(status=200,body=stub,content_type='application/javascript'))
 try:
  p.goto('http://127.0.0.1:'+str(srv.server_port))
  p.fill('#user','a');p.fill('#pw','testing-only');p.click('#authForm button')
  p.get_by_text('View plans',exact=True).click()
  p.locator('.planCard button').nth(1).click()
  p.get_by_text('Pay ₹49',exact=True).click()
  p.get_by_text('Payment failed. No booking was confirmed.',exact=True).wait_for()
  p.wait_for_selector('#checkReceipt')
  assert 'pay_success' in p.inner_text('dialog')
  assert calls==['POST','GET']
  p.reload()
  p.get_by_text('Check previous payment',exact=True).click()
  p.wait_for_selector('.planBar h2:has-text("₹49")')
  assert calls==['POST','GET','GET']
  assert p.get_by_text('Check previous payment',exact=True).count()==0
  print('PASS simulated Razorpay UI: failure notice, signed response, timeout, reload, retry, one order, one activation')
 finally:b.close();srv.shutdown()
