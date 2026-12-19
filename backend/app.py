from contextlib import closing
from werkzeug.security import generate_password_hash,check_password_hash
import io,base64,qrcode
import os,json,sqlite3,calendar,hmac,requests,secrets,re
from datetime import datetime,date,timedelta
from zoneinfo import ZoneInfo
from flask import Flask,request,session,jsonify,send_file
app=Flask(__name__)
app.secret_key=os.getenv('SESSION_SECRET') or secrets.token_hex(32)
key=os.getenv('RAZORPAY_KEY_ID')
secret=os.getenv('RAZORPAY_KEY_SECRET')
demo=not key
test_app=os.getenv('MILKDROP_TEST_APP')=='true' and (demo or key.startswith('rzp_test_'))
instant_test=test_app or bool(key and key.startswith('rzp_test_') and os.getenv('MILKDROP_SUPPLIER_QUICK_TEST')=='true')
if key:
    assert secret and os.getenv('ACCOUNTS') and os.getenv('SESSION_SECRET')
    app.config['SESSION_COOKIE_SECURE']=True
if not os.getenv('ACCOUNTS') and os.path.isfile('accounts.json'):
    with open('accounts.json') as credentials:os.environ['ACCOUNTS']=credentials.read()
users=json.loads(os.getenv('ACCOUNTS','{}'))
staff={'farm','admin','driver'}
people={k:v[0] for k,v in users.items() if k not in staff} if users else {}
if not users:
    people=dict(zip('abcdef', ['Meera Shah · 12 Oak Lane','Arjun Patel · 8 Park Road','Kavya Rao · 6 Lake View','Dev Singh · 2 Hill Lane','Nisha Das · 31 Park Road','Ravi Kumar · 9 Oak Lane']))
rate,fee,cut=[int(os.getenv(k,v)) for k,v in [('RATE',60),('FEE',5),('CUTOFF',20)]]
if key and ("farm" not in users or len(users)<2 or not secret or not os.getenv("SESSION_SECRET")):raise RuntimeError("Configure accounts and credentials")
def now():return datetime.now(ZoneInfo('Asia/Kolkata'))
def check(ok,msg='Invalid request'):
    if not ok:raise ValueError(msg)
def price(q):return q*rate+fee
def seed(t):
    s=dict(stock={},rows={},paid=[],orders={})
    if not users or os.getenv('SAMPLE_DATA')=='1':
        s['stock'][str(t)]=18
        for i,u in enumerate(people):
            q=[3,2,2,4,1,2][i]
            for n in range(-2,15 if i<4 else 1):
                d=str(t+timedelta(n))
                s['rows'].setdefault(d,{})[u]=dict(q=q,sub=i<4,status='Delivered' if n<0 else 'Pending',a=q)
                s['paid'].append([u,d,price(q) if i<4 else fee,'Sample advance'])
    return s
MILKS=('cow','goat','buffalo')

def products(s):
    # Existing cow records stay in place, including historical prepayments.
    return {'cow': s, **s.get('otherMilk',{})}

def inventory(s,milk):
    if milk=='cow':return s
    return s.setdefault('otherMilk',{}).setdefault(milk,dict(rows={},stock={}))

def allocate(s,d):
    left=s['stock'].get(d,0)
    rows=s['rows'].get(d,{})
    pending=[]
    for r in rows.values():
        if r['status']=='Pending' and 'fixed' not in r:pending.append(r)
        else:
            r['a']=r.get('fixed',r['a'])
            left-=r['a']
    check(left>=0,'Reduce manual allocations first. Completed deliveries are locked.')
    for r in sorted(pending,key=lambda r:not r['sub']):
        r['a']=min(left,r['q'])
        left-=r['a']
    return left
def charge(r):
    if r['status']=='Skipped':return 0
    if r['status'] in ['Late cancellation','No-show']:return price(r['q'])
    if r['status']=='Delivered':return price(r['a']) if r['a'] else 0
    return price(r['q']) if r['sub'] else fee
def ledger(s,u,m):
    entries=[]
    for milk,product in products(s).items():
        for d,rows in product['rows'].items():
            if d.startswith(m) and u in rows:
                r=rows[u]
                entries.append((d,milk,[d,r['status'],r['a'] if r['status']=='Delivered' else 0,charge(r)]))
    entries.sort(key=lambda e:e[0])
    lines=[e[2] for e in entries]
    receipts=[p for p in s['paid'] if p[0]==u and p[1].startswith(m)]
    paid=[p[1:4] for p in receipts]
    return dict(lines=lines,milks=[e[1] for e in entries],paid=paid,
                paidMilks=[p[4] if len(p)>4 else None if p[3].endswith('Settlement') else 'cow' for p in receipts],
                due=sum(l[-1] for l in lines)-sum(l[1] for l in paid))
PLAN_FEES={'daily':49,'family':99,'plus':149}
def plan_until(t):
    following=t.replace(day=28)+timedelta(days=4)
    days=calendar.monthrange(following.year,following.month)[1]
    return str(following.replace(day=min(t.day,days))-timedelta(days=1) if t.day<=days else following.replace(day=days))

def membership(s,u,t,m):
    history=s.get('memberships',{}).get(u,[])
    choice=next((r for r in history if r.get('customerTest') and r['start']<=str(t)<=r['end']),None) if test_app else None
    history=[r for r in history if not r.get('customerTest')]
    if not instant_test:history=[r for r in history if not r.get('simulatedTest')]
    active=next((r for r in history if r['start']<=str(t)<=r['end']),None)
    active=choice or active
    tier=active['tier'] if active else 'free'
    out=dict(tier=tier,expires=active['end'] if tier!='free' else '',history=history,until=plan_until(t))
    if choice:out['simulatedTest']=True
    if tier!='free':
        week=[]
        for i in range(6,-1,-1):
            day=str(t-timedelta(days=i))
            rows=[product['rows'].get(day,{}).get(u,{}) for product in products(s).values()]
            week.append([day,sum(row['a'] for row in rows if row.get('status')=='Delivered')])
        out['week']=week
    if tier in ('family','plus'):
        previous=str(date.fromisoformat(m+'-01')-timedelta(days=1))[:7]
        out['months']=[]
        for month in [previous,m]:
            lines=ledger(s,u,month)['lines']
            out['months'].append([month,sum(l[2] for l in lines),sum(l[3] for l in lines)])
    return out

def gateway(path,data=None):
    r=requests.request('POST' if data else 'GET','https://api.razorpay.com/v1/'+path,json=data,auth=(key,secret),timeout=10)
    check(r.ok,'Payment provider unavailable. Verify account activity before retrying.')
    result=r.json()
    check(isinstance(result,dict),'Unexpected response from payment provider')
    return result

def create_order(amount):
    if demo:return secrets.token_hex(12)
    paise=round(amount*100)
    result=gateway('orders',dict(amount=paise,currency='INR'))
    check(re.fullmatch(r'order_[A-Za-z0-9]+',str(result.get('id',''))) and
          result.get('currency')=='INR' and result.get('amount')==paise and result.get('status')=='created',
          'Payment provider returned an invalid order. No checkout started.')
    return result['id']

class PaymentRejected(Exception):
    pass

def verify_payment(oid,amount,pid,signature):
    check(isinstance(pid,str) and re.fullmatch(r'pay_[a-zA-Z0-9]+',pid) and
          isinstance(signature,str) and re.fullmatch(r'[0-9a-f]{64}',signature),'Invalid payment confirmation')
    expected=hmac.digest(secret.encode(),(oid+'|'+pid).encode(),'sha256').hex()
    check(hmac.compare_digest(expected,signature),'Invalid payment signature')
    payment=gateway('payments/'+pid)
    check(payment.get('id')==pid and payment.get('order_id')==oid and
          payment.get('amount')==round(amount*100) and payment.get('currency')=='INR',
          'Payment details do not match this order. Contact support before retrying.')
    if payment.get('status') in ('failed','refunded') or payment.get('refund_status') or payment.get('amount_refunded',0)>0:
        raise PaymentRejected('Payment failed or refunded. Check with your provider before paying again.')
    check(payment.get('amount_refunded')==0,'Refund status unavailable. Check payment status before paying again.')
    check(payment.get('status')=='captured' and payment.get('captured') is True,
          'Payment not captured. Check payment status before paying again.')
def phone_number(value):
    number=re.sub(r'[ ()-]','',str(value))
    if re.fullmatch(r'\d{10}',number):number='+91'+number
    if re.fullmatch(r'91\d{10}',number):number='+'+number
    return number

def profile(x):
    phone=phone_number(x.get('phone',''))
    check(not phone or re.fullmatch(r'\+[1-9]\d{7,14}',phone),'Enter a valid phone number')
    address=str(x.get('address','')).strip()
    link=str(x.get('link','')).strip()
    check(len(address)<=300 and len(link)<=2048)
    check(not link or re.fullmatch(r'https://(?:(?:www\.)?google\.(?:com|co\.in)/maps(?:/|\?)(?:\S+)|maps\.google\.(?:com|co\.in)/\S+|maps\.app\.goo\.gl/[\w-]+/?(?:\?\S*)?|goo\.gl/maps/\S+)',link),'Paste a Google Maps link')
    pin=x.get('pin')
    if pin is not None:
        check(isinstance(pin,list) and len(pin)==2 and not link)
        pin=list(map(float,pin))
        check(-90<=pin[0]<=90 and -180<=pin[1]<=180)
    email=str(x.get('email','')).strip()
    check(not email or (len(email)<=254 and re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',email)),'Enter a valid email')
    return dict(email=email,phone=phone,address=address,link=link,pin=pin)

@app.get('/')
def home():return send_file('index.html')
@app.post('/api')
def api():
    users=dict(globals()['users'])
    people=dict(globals()['people'])
    try:
        x=request.get_json()
        op=x.get('op','view')
        if op=='logout':session.clear()
        with closing(sqlite3.connect(os.getenv('DB','sample.db' if not users else 'dairy.db'),timeout=20)) as db, db:
            db.execute('create table if not exists state(id integer primary key,data text)')
            db.execute('begin immediate')
            clock=now()
            t=clock.date()
            first=t+timedelta(1 if clock.hour<cut else 2)
            D=date.fromisoformat(x.get('d') or str(t))
            d=str(D)
            m=x.get('m') or d[:7]
            date.fromisoformat(m+'-01')
            db.execute('create table if not exists areas(id integer primary key,name text,code text unique,workers text)')
            if 'parent' not in [c[1] for c in db.execute('pragma table_info(areas)')]:
                db.execute('alter table areas add column parent integer')
            def new_code():
                return ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(10))
            db.execute('insert or ignore into areas values(1,?,?,?,1)',('Main area',None,'{}'))
            areas={n:dict(name=label,code=code,workers=json.loads(workers),parent=parent or n) for n,label,code,workers,parent in db.execute('select * from areas')}
            areas[0]=dict(name='Not connected',code=None,workers={},parent=0)
            active=session.get('area',1)
            if active not in areas:session.clear();active=1
            is_admin=bool(users) and session.get('id')=='admin' and 'admin' in users
            parent=areas[active]['parent']
            def read_area(n):
                record=db.execute('select data from state where id=?',(n,)).fetchone()
                return json.loads(record[0]) if record else (seed(t) if n==1 else dict(stock={},rows={},paid=[],orders={}))
            if op in ('create_area','create_group','switch_area','rename_area'):
                manager=(bool(users) and session.get('id') in ('farm','driver') and
                         session.get('home',1)==parent and membership(read_area(parent),'farm',t,m)['tier']=='society')
                if op=='create_area':return jsonify(error='Access denied'),403
                if op=='switch_area':
                    if not (manager or is_admin):return jsonify(error='Access denied'),403
                elif not manager or session.get('id')!='driver':return jsonify(error='Access denied'),403
                if x.get('areaId',active)!=active:return jsonify(error='Reload the app'),409
                if op!='switch_area':
                    label=x['areaName'].strip()
                    check(0<len(label)<=70 and not any(a['name'].casefold()==label.casefold() and a['parent']==parent for a in areas.values()),'Choose a unique area name')
                if op in ('create_area','create_group'):
                    active=max(areas)+1
                    workers={}
                    code=new_code()
                    areas[active]=dict(name=label,workers=workers,code=code,parent=parent)
                    db.execute('insert into areas values(?,?,?,?,?)',(active,label,code,json.dumps(workers),parent))
                elif op=='rename_area':
                    db.execute('update areas set name=? where id=?',(label,active))
                    areas[active]['name']=label
                else:
                    active=int(x['target'])
                    if active not in areas or (not is_admin and areas[active]['parent']!=parent):return jsonify(error='Access denied'),403
                session['area']=active
                x.pop('u',None)
            elif op not in ('login','logout','signup') and session.get('id') and x.get('areaId',active)!=active:
                return jsonify(error='Reload the app'),409
            registering_driver=op=='signup' and x.get('accountType')=='driver'
            if op=='signup':
                check(users and not session.get('id') and x.get('accountType','customer') in ('customer','driver'))
            if op=='signup':
                active=0
            if op=='join':
                uid=session.get('id')
                source=read_area(0)
                if active!=0 or uid not in source.get('registrations',{}):return jsonify(error='Access denied'),403
                code=x.get('code','').strip().upper()
                active=next((n for n,a in areas.items() if code and a['code']==code),None)
                check(active,'Invalid area code')
                target=read_area(active)
                check(uid not in target.get('blocked',[]),'You cannot rejoin this group. Contact the supplier.')
                for field in ('profiles','registrations','memberships'):
                    if uid in source.get(field,{}):
                        target.setdefault(field,{})[uid]=source[field].pop(uid)
                for oid,order in list(source['orders'].items()):
                    if order['u']==uid and order['kind']=='membership':target['orders'][oid]=source['orders'].pop(oid)
                for n,state in [(0,source),(active,target)]:
                    db.execute('replace into state values(?,?)',(n,json.dumps(state)))
                session.update(area=active,home=areas[active]['parent'])
            # Existing customers sign in without re-entering the invitation code.
            contacts={}
            aliases={}
            if op in ('signup','profile','login'):
                for n,raw in db.execute('select id,data from state'):
                    data=json.loads(raw)
                    for uid,rec in data.get('registrations',{}).items():
                        if 'username' in rec:aliases[rec['username'].casefold()]=(n,uid)
                    for uid,p in data.get('profiles',{}).items():
                        contacts[uid]=(n,p)
            for n,a in areas.items():
                for label,acct in a['workers'].items():
                    if 'username' in acct:aliases[acct['username'].casefold()]=(n,label)
                    if 'phone' in acct:contacts['worker_'+str(n)+label]=(n,acct)
            worker=None
            if op=='login':
                identifier=x['id'].strip()
                active=1
                alias=aliases.get(identifier.casefold())
                if alias:
                    active,alias_id=alias
                    if alias_id=='driver':worker=('driver',areas[active]['workers']['driver'])
                elif identifier not in users:
                    for n,a in areas.items():
                        for role,account in a['workers'].items():
                            if identifier and (identifier==account['login'] or phone_number(identifier)==account.get('phone') or identifier.casefold()==account.get('email','').casefold()):
                                active=n
                                worker=(role,account)
                    if not worker:
                        number=phone_number(identifier)
                        active=next((n for n,p in contacts.values() if identifier and (p['phone']==number or p.get('email','').casefold()==identifier.casefold())),1)
            current=areas[active]
            parent=current['parent']
            if active!=1:
                people={}
                if parent in (0,1):users={k:v for k,v in users.items() if k in staff}
                else:users={k:[v['login'],None] for k,v in areas[parent]['workers'].items()} | {k:v for k,v in users.items() if k=='admin'}
            s=read_area(active)
            billing=s if parent==active else read_area(parent)
            def save_state():
                db.execute('replace into state values(?,?)',(active,json.dumps(s)))
                if billing is not s and (op=='confirm' or instant_test and op=='order'):
                    db.execute('replace into state values(?,?)',(parent,json.dumps(billing)))
            profiles=s.setdefault('profiles',{})
            if not users:check(not profiles,'Configure accounts to open this database')
            accounts=s.setdefault('registrations',{})
            people.update({uid:rec['name'] for uid,rec in accounts.items()})
            def validate_contact(uid,entry):
                phone,email=entry['phone'],entry['email'].casefold()
                if uid in accounts or op=='signup':check(phone and email,'Email and phone are required')
                if phone:
                    check(all(other==uid or p['phone']!=phone for other,(_,p) in contacts.items()) and all(other==uid or phone_number(other)!=phone for other in globals()['users']),'Phone number already registered')
                if email:
                    check(all(other==uid or p.get('email','').casefold()!=email for other,(_,p) in contacts.items()) and all(other==uid or other.casefold()!=email for other in globals()['users']),'Email already registered')
            if op=='signup':
                check(users and not session.get('id'))
                entry=profile(dict(phone=x.get('phone',''),email=x.get('email','')))
                validate_contact(None,entry)
                password=x['password']
                check(isinstance(password,str) and 8<=len(password)<=128,'Use 8 to 128 characters')
                uid='home_'+secrets.token_hex(10)
                name=x.get('name','').strip()
                check(0<len(name)<=70,'Enter your name')
                check('@' not in name and any(ch.isalpha() for ch in name) and not re.fullmatch(r'md[0-9]+-driver',name,re.I),'Use a name with letters and no @')
                check(name.casefold() not in aliases and name.casefold() not in {k.casefold() for k in globals()['users']}|staff,'Username already taken')
                if registering_driver:
                    label=name
                    number=max(areas)+1
                    workers={'driver':dict(login='md'+str(number)+'-driver',name=name,username=name,email=entry['email'],phone=entry['phone'],password=generate_password_hash(password))}
                    db.execute('insert into areas values(?,?,?,?,?)',(number,label,None,json.dumps(workers),number))
                    return jsonify(login=True,registered=True)
                accounts[uid]=dict(name=name,username=name,created=str(t),password=generate_password_hash(password))
                profiles[uid]=entry
                save_state()
                return jsonify(login=True,registered=True)
            if op=='login':
                identifier=x['id'].strip()
                k=alias_id if alias else identifier
                if not alias and k not in users:
                    number=phone_number(identifier)
                    k=next((uid for uid,p in profiles.items() if uid in people and identifier and (p['phone']==number or p.get('email','').casefold()==identifier.casefold())),None)
                password=x['password']
                check(isinstance(password,str) and len(password)<=128)
                if worker:
                    k=worker[0]
                    valid=check_password_hash(worker[1]['password'],password)
                else:valid=check_password_hash(accounts[k]['password'],password) if k in accounts else k in users and hmac.compare_digest(str(users[k][1]).encode(),password.encode())
                check(valid,'Incorrect login')
                session.clear()
                session['home']=parent
                session['id']=k
                session['area']=active
            who=session.get('id') if users else x.get('role','farm')
            if not users:check(who=='farm' or who in people)
            if active==0 and who!='admin':
                if who not in accounts:return jsonify(login=True)
                if op not in ('view','login','profile','order','confirm'):return jsonify(error='Join a group first'),403
                if op=='order':check(x.get('kind')=='membership','Join a group first')
            team=bool(users) and who in ('farm','driver') and who in users
            society=membership(billing,'farm',t,m) if team or who=='admin' else None
            if team and society['tier']!='society':
                if op in ('login','view'):
                    return jsonify(solo='farm' not in users,areaId=active,locked=True,staff=True,role=who,plan=society,today=str(t),demo=demo,supplierTestMode=instant_test or bool(key and key.startswith('rzp_test_')),instantSupplierTest=instant_test)
                if op not in ('order','confirm'):return jsonify(error='Society plan required'),403
            if op in ('invite','rotate_code'):
                if not team or who!='driver':return jsonify(error='Access denied'),403
                if op=='rotate_code' or not current['code']:
                    current['code']=new_code()
                    db.execute('update areas set code=? where id=?',(current['code'],active))
                buf=io.BytesIO()
                qrcode.make(current['code']).save(buf,format='PNG')
                return jsonify(code=current['code'],qr=base64.b64encode(buf.getvalue()).decode())
            news=s.setdefault('news',[])
            if op in ('news','post','remove_post'):
                if not team and (who!='admin' or 'admin' not in users):return jsonify(error='Access denied'),403
                def editable():
                    return [n for n in news if who=='admin' or n.get('author')==who]
                if op=='news':return jsonify(items=editable())
                uid=x.get('postId')
                old=next((item for item in news if item['id']==uid),None)
                if uid or op=='remove_post':
                    check(old and x.get('revision')==old['revision'],'Reload updates and try again')
                    if old not in editable():return jsonify(error='Access denied'),403
                    news.remove(old)
                if op=='post':
                    subject=x['subject'].strip()
                    body=x['body'].strip()
                    audience=x['audience']
                    expiry=x.get('expiry','')
                    check(0<len(subject)<=120 and 0<len(body)<=4000,'Enter a title and message')
                    check(audience in ('Everyone','Customers','Staff'))
                    if expiry:
                        expiry=str(date.fromisoformat(expiry))
                        check(not x.get('published') or expiry>=str(t),'Choose today or a future date')
                    news.insert(0,dict(author=old.get('author','admin') if old else who,id=uid or secrets.token_hex(10),revision=secrets.token_hex(8),
                        subject=subject,body=body,audience=audience,expiry=expiry,published=x.get('published') is True,
                        pinned=x.get('pinned') is True,updated=clock.strftime('%d %b %Y · %H:%M IST')))
                save_state()
                return jsonify(items=editable())
            if op=='admin':
                if who!='admin' or not users:return jsonify(error='Access denied'),403
                return jsonify(customers=[dict(id=uid,name=name,tier=membership(s,uid,t,m)['tier'],created=accounts.get(uid,{}).get('created'),email=profiles.get(uid,{}).get('email',''),phone=profiles.get(uid,{}).get('phone','')) for uid,name in reversed(list(people.items()))])
            if users and who not in users and who not in accounts:
                session.clear()
                return jsonify(login=True)
            farm=who in staff
            driver=who=='driver' and 'farm' in users
            if driver:check(op in ('view','login','Delivered','No-show','order','confirm','chat','send','inbox','create_group','switch_area','rename_area','remove_customer','offer_milk'))
            peers={}
            courier='driver' if 'driver' in users else 'farm'
            if not active:peers={}
            elif team and who==courier:peers=people
            elif courier in users and not farm:peers={courier:areas[parent]['workers'].get(courier,{}).get('name',users[courier][0])}
            threads=s.setdefault('threads',{})
            def channel(peer):
                owner,customer=(who,peer) if team else (peer,who)
                return owner,customer,threads.get(owner,{}).get(customer,[])
            def inbox():
                result=[]
                for peer,name in peers.items():
                    msgs=channel(peer)[2]
                    result.append(dict(id=peer,label=name,unread=sum(not r['read'] and r['sender']!=who for r in msgs),last=msgs[-1]['time'] if msgs else ''))
                return sorted(result,key=lambda row:(bool(row['unread']),row['last']),reverse=True)
            if op in ('leave_group','remove_customer'):
                if op=='leave_group':
                    check(who in accounts and who in people and active!=0,'Only a group customer can leave')
                    target=who
                    display=people.get(target,target)
                    ban=False
                else:
                    check(team and who=='driver' and society['tier']=='society','Access denied')
                    target=x.get('customer')
                    check(target in accounts and target in people,'Customer is not in this group')
                    display=people.get(target,target)
                    ban=True
                source=s
                archive=read_area(0)
                if ban:
                    source.setdefault('blocked',[])
                    if target not in source['blocked']:source['blocked'].append(target)
                # Keep completed deliveries in the original stock and reporting ledger.
                # The detached account gets a snapshot, never an independent milk allocation.
                for field in ('profiles','registrations','memberships'):
                    if target in source.get(field,{}):
                        archive.setdefault(field,{})[target]=source[field].pop(target)
                for product in products(archive).values():
                    for records in product['rows'].values():records.pop(target,None)
                archive['paid']=[p for p in archive['paid'] if p[0]!=target]
                archive['paid'].extend(p for p in source['paid'] if p[0]==target)
                for milk,product in products(source).items():
                    detached=inventory(archive,milk)
                    for day,deliveries in product['rows'].items():
                        row=deliveries.get(target)
                        if not row:continue
                        if row['status']=='Pending':
                            row.pop('fixed',None)
                            row.update(a=0,status='Late cancellation' if not ban and str(t)<=day<str(first) else 'Skipped')
                        detached['rows'].setdefault(day,{})[target]=row
                        if day>=str(t):allocate(product,day)
                for oid,order in list(source['orders'].items()):
                    if order.get('u')==target and order['kind']=='membership':
                        archive['orders'][oid]=source['orders'].pop(oid)
                for day,deliveries in source.get('threads',{}).items():deliveries.pop(target,None)
                source.get('threads',{}).pop(target,None)
                archive.setdefault('threads',{}).pop(target,None)
                db.execute('replace into state values(0,?)',(json.dumps(archive),))
                db.execute('replace into state values(?,?)',(active,json.dumps(source)))
                if op=='leave_group':
                    session['area']=0
                    session['home']=0
                    return jsonify(left=True,login=False,registered=True,role='customer',areaId=0,areaName='Not connected',unlinked=True,people={target:display},u=target,today=str(t),demo=demo,staff=False,peers=[])
                result_people={k:v for k,v in people.items() if k!=target}
                result_peers=[]
                return jsonify(removed=True,customer=target,customerName=display,people=result_people,peers=result_peers)
            if op in ('chat','send','inbox'):
                if not peers or x.get('role',who)!=who:return jsonify(error='Access denied'),403
                if op=='inbox':return jsonify(peers=inbox())
                peer=x.get('peer')
                if peer not in peers:return jsonify(error='Access denied'),403
                owner,customer,msgs=channel(peer)
                if op=='send':
                    text=x['text'].strip()
                    check(0<len(text)<=1200)
                    msgs.append(dict(sender=who,text=text,time=clock.strftime('%Y-%m-%d %H:%M'),read=False))
                    threads.setdefault(owner,{})[customer]=msgs
                changed=op=='send'
                for msg in msgs:
                    if msg['sender']!=who and not msg['read']:
                        msg['read']=True
                        changed=True
                if changed:save_state()
                return jsonify(messages=msgs,peers=inbox())
            if op in ('login','switch_area','create_group'):x.pop('u',None)
            u=x.get('u',next(iter(people),None)) if farm else who
            if not people and farm:
                u=None
                check(op not in ('profile','adjust','Delivered','No-show','skip'))
            else:check(u in people)
            if op=='profile':
                check(users,'Sign in to save personal details')
                if who in ('farm','driver'):x['email']=profiles.get(u,{}).get('email','')
                entry=profile(x)
                validate_contact(u,entry)
                if u in accounts and 'name' in x:
                    name=x['name'].strip()
                    check(0<len(name)<=70,'Enter your name')
                    accounts[u]['name']=people[u]=name
                profiles[u]=entry
            if op=='offer_milk':
                check(active and (team or (not users and who=='farm')),'Access denied')
                selected=x.get('offered')
                check(isinstance(selected,list) and selected and all(k in MILKS for k in selected),
                      'Select at least one milk type')
                s['offered']=[k for k in MILKS if k in selected]
                for kind in s['offered']:inventory(s,kind)
            offered=s.get('offered',['cow'])
            kinds=products(s)
            # Retired types remain visible only to fulfil existing orders or view history.
            available=[k for k in MILKS if k in offered or (k in kinds and any(
                (day==d or (day>=str(t) and row['status']=='Pending')) and
                (uid in people if farm else uid==u)
                for day,booked in kinds[k]['rows'].items() for uid,row in booked.items()))]
            requested=x.get('milk')
            if op in ('join','login','switch_area','create_group','offer_milk'):requested=None
            if op in ('yield','adjust','Delivered','No-show','skip') or (op=='order' and x.get('kind') in ('month','single')):
                check(requested is None or requested in available,'Milk type unavailable')
            milk=requested if requested in available else offered[0]
            product=inventory(s,milk)
            if active:allocate(product,d)
            rows={k:v for k,v in product['rows'].get(d,{}).items() if k in people}
            q=float(x.get('q',0))
            check(0<=q<=10000 and q*2==int(q*2),'Use half-litre increments')
            if op=='yield':
                check(farm and D<=t)
                product['stock'][d]=q
            if op in ('adjust','Delivered','No-show','skip'):
                r=rows[u]
                check(r['status']=='Pending','Already processed')
                if op=='skip':
                    check(D>=t)
                    r.pop('fixed',None)
                    r.update(status='Skipped' if D>=first else 'Late cancellation',a=0)
                else:
                    check(farm and D<=t and d in product['stock'])
                    r.pop('fixed',None)
                    if op=='adjust':
                        if not x.get('auto'):
                            check(q<=r['q'])
                            r['fixed']=q
                    elif op=='Delivered':
                        check(q<=r['a'],'Exceeds allocation')
                        r.update(status=op,a=q)
                    else:
                        check(r['a']>0)
                        r.update(status=op,a=0)
            instant=instant_test and team and op=='order' and x.get('kind')=='society'
            customer_test=test_app and not farm
            test_plan=customer_test and op=='order' and x.get('kind')=='membership'
            test_milk=customer_test and op=='order' and x.get('kind') in ('month','single','bill')
            if x.get('quickPlan'):check(test_plan,'Reload the app')
            if x.get('testOnly'):check(test_milk or instant,'Reload the app')
            if test_plan:
                tier=x.get('tier')
                check(tier=='free' or tier in PLAN_FEES,'Invalid plan')
                if membership(s,u,t,m)['tier']!=tier:
                    history=s.setdefault('memberships',{}).setdefault(u,[])
                    history[:]=[r for r in history if not r.get('customerTest')]
                    history.append(dict(tier=tier,start=str(t),end=plan_until(t),paid=0,customerTest=True,testAmount=PLAN_FEES.get(tier,0)))
            elif instant:
                if society['tier']=='free':
                    history=billing.setdefault('memberships',{}).setdefault('farm',[])
                    history.append(dict(tier='society',start=str(t),end=plan_until(t),date=str(t),
                                        paid=0,simulatedTest=True,testAmount=100))
            elif op=='order':
                kind=x['kind']
                if team:
                    check(kind=='society' and society['tier']=='free','A plan is already active')
                    amount=100
                    dates,payments=[],[]
                elif farm:check(False)
                elif kind=='membership':
                    tier=x.get('tier')
                    check(tier in PLAN_FEES)
                    check(membership(s,u,t,m)['tier']=='free','A plan is already active')
                    amount=PLAN_FEES[tier]
                    dates,payments=[],[]
                elif kind=='bill':
                    amount=ledger(s,u,m)['due']
                    payments=[[u,m+'-01',amount,'Settlement']]
                    dates=[]
                else:
                    check(milk in offered,'Milk type unavailable')
                    sub=kind=='month'
                    check(kind in ('month','single') and D>=first and 0<q<=50,'Check start date and quantity')
                    dates=[str(D+timedelta(i)) for i in range(calendar.monthrange(D.year,D.month)[1] if sub else 1)]
                    check(all(u not in product['rows'].get(day,{}) for day in dates),'Dates overlap an existing booking')
                    payments=[[u,day,price(q) if sub else fee,'Monthly advance' if sub else 'Booking fee',milk] for day in dates]
                    amount=sum(p[2] for p in payments)
                check(amount>0,'Nothing due')
                oid='test_'+secrets.token_hex(12) if test_milk else create_order(amount)
                check(oid not in s['orders'],'Duplicate payment order. Please retry.')
                s['orders'][oid]=dict(u=who,milk=milk,provider=key or 'demo',dates=dates,payments=payments,q=q,kind=kind,amount=amount,tier=tier if kind=='membership' else None)
            if test_milk:
                s['orders'][oid].update(provider='milkdrop_test',simulatedTest=True,collected=0)
                for payment in payments:payment[3]='Test · '+payment[3]
            if op=='confirm' or test_milk:
                if not test_milk:oid=x['oid']
                o=s['orders'][oid]
                check(o['u']==who and team==(o['kind']=='society'))
                if not o.get('done'):
                    if not test_milk:
                        check(o.get('provider')==(key or 'demo'),'Checkout settings changed. Please contact support.')
                        if not demo:verify_payment(oid,o['amount'],x.get('pid'),x.get('sig'))
                    if o['kind'] in ('membership','society'):
                        history=(billing if team else s).setdefault('memberships',{}).setdefault('farm' if team else u,[])
                        valid=[r for r in history if not r.get('customerTest') and not r.get('simulatedTest')]
                        start=t if not valid else max(t,date.fromisoformat(valid[-1]['end'])+timedelta(days=1))
                        history.append(dict(tier='society' if team else o['tier'],start=str(start),end=plan_until(start),paid=o['amount'],date=str(t)))
                    booked_milk=o.get('milk','cow')
                    booked_product=inventory(s,booked_milk)
                    conflict=any(booked_milk not in offered or day<str(first) or u in booked_product['rows'].get(day,{}) for day in o['dates'])
                    if not conflict:
                        for day in o['dates']:
                            booked_product['rows'].setdefault(day,{})[u]=dict(q=o['q'],a=0,status='Pending',sub=o['kind']=='month')
                            allocate(booked_product,day)
                    s['paid']+=o['payments']
                    o.update(done=True,pid=oid if test_milk else x.get('pid'),conflict=conflict)
                if o['dates'] and o.get('milk','cow') in offered:
                    milk=o.get('milk','cow')
                    product=inventory(s,milk)
            left=allocate(product,d) if active else 0
            rows={k:v for k,v in product['rows'].get(d,{}).items() if k in people}
            save_state()
            if op=='order' and not (instant or test_plan or test_milk):return jsonify(oid=oid,key=key,amount=amount)
            if op=='confirm' and o['conflict']:return jsonify(credited=True,error='Slot unavailable. Payment recorded as credit. Contact farmer for refund.')
            visible=[item for item in news if item['published'] and (not item['expiry'] or item['expiry']>=str(t))
                     and item['audience'] in ('Everyone','Staff' if farm else 'Customers')]
            visible.sort(key=lambda item:not item['pinned'])
            report=None
            if team or who=='admin':
                society=membership(billing,'farm',t,m)
                report={'tier':'plus'}
                for field in ('week','months'):
                    report[field]=[]
                previous=str(date.fromisoformat(m+'-01')-timedelta(days=1))[:7]
                daily={}
                by_type=[]
                for kind,item in products(s).items():
                    for day,deliveries in item['rows'].items():
                        litres=sum(r['a'] for r in deliveries.values() if r['status']=='Delivered')
                        daily[day]=daily.get(day,0)+litres
                        if day.startswith(m):by_type.append([day,kind,litres])
                report['breakdown']=sorted(by_type)
                for i in range(6,-1,-1):
                    day=str(t-timedelta(days=i))
                    report['week'].append([day,daily.get(day,0)])
                for month in [previous,m]:
                    entries=[v for d,v in daily.items() if d.startswith(month)]
                    report['months'].append([month,sum(entries),sum(v>0 for v in entries)])
                report['export']=[[day,litres] for day,litres in sorted(daily.items()) if day.startswith(m)]
            totals={k:sum(row['q'] for uid,row in item['rows'].get(d,{}).items()
                       if row['status']=='Pending' and (uid in people if farm else uid==u))
                    for k,item in products(s).items()}
            instant=instant or test_plan
            return jsonify(instantSupplierTest=instant_test, supplierTestMode=instant_test or bool(key and key.startswith('rzp_test_')),
                           instantCustomerTest=customer_test,testPayment=dict(kind=kind,amount=amount,collected=0) if test_milk else None,
                           testActivated=instant, pendingMilk={k:v for k,v in totals.items() if k in available and v},milk=milk,offered=offered,available=available,unlinked=active==0 and not farm,solo=team and 'farm' not in users,groupOwner=areas[parent]['name'],areaId=active,areaName=current['name'],areas=[dict(id=n,name=a['name'],logins=[w.get('name',w['login']) for w in areas[a['parent']]['workers'].values()] if who=='admin' else []) for n,a in areas.items() if who=='admin' or a['parent']==parent] if who=='admin' or team else [],peers=inbox(),society=society,report=report,plan=None if farm else membership(s,u,t,m),news=visible,staff=farm,profiles={uid:{k:v for k,v in p.items() if k!='email' or who=='admin' or uid==who} for uid,p in profiles.items() if uid in people and (farm or uid==u)},role=who,u=u,people=people if farm else {u:people[u]},switch=not users,demo=demo,today=str(t),first=str(first),d=d,m=m,stock=product['stock'].get(d),left=left if farm else None,rows=rows if farm else {u:rows[u]} if u in rows else {},bill={} if driver else ledger(s,u,m),rate=rate,fee=fee,cut=cut,upcoming=[[day,rs[u]['q'],rs[u]['sub']] for day,rs in sorted(product['rows'].items()) if day>=str(t) and u in rs and rs[u]['status']=='Pending'])
    except PaymentRejected as exc:
        return jsonify(error=str(exc),rejected=True),409
    except requests.RequestException:
        return jsonify(error='Payment provider unavailable. Check payment status before paying again.'),502
    except (KeyError,TypeError,ValueError,OverflowError,AttributeError) as e:return jsonify(error=str(e) if type(e)==ValueError else 'Unable to process. Check your records before retrying.')
if __name__=='__main__':app.run(port=int(os.getenv('PORT',5050)))
