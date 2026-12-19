"""Loopback-only web preview for the same Supabase API as the packaged app."""
from pathlib import Path
import re, secrets, time
from flask import Flask, request, jsonify, Response
import requests

root = Path(__file__).resolve().parent
settings = root / 'milkdrop.properties'
if not settings.is_file():
    raise SystemExit('Copy milkdrop.properties.example to milkdrop.properties and configure your project.')
values = dict(line.split('=',1) for line in settings.read_text().splitlines() if '=' in line and not line.startswith('#'))
ref = values.get('projectRef','').strip()
key = values.get('publishableKey','').strip()
if not re.fullmatch(r'[a-z0-9]+',ref) or not re.fullmatch(r'sb_publishable_[A-Za-z0-9_-]+',key):
    raise SystemExit('Check projectRef and publishableKey in milkdrop.properties.')
url = f'https://{ref}.supabase.co/functions/v1/milkdrop'
app = Flask(__name__,static_folder=None)
app.config.update(MAX_CONTENT_LENGTH=32768, TRUSTED_HOSTS=['127.0.0.1'])
sessions = {}

@app.after_request
def privacy(r):
    r.headers['Cache-Control']='no-store'
    r.headers['X-Content-Type-Options']='nosniff'
    return r

@app.get('/')
def home():
    html=(root/'backend/index.html').read_text()
    return Response(html.replace("bundledApp||id.startsWith('home_')","true").replace("bundledApp||uid.startsWith('home_')","true"),mimetype="text/html")

@app.post('/api')
def proxy():
    if request.headers.get('Origin',request.host_url.rstrip('/')) != request.host_url.rstrip('/'):
        return jsonify(error="Access denied"),403
    payload=request.get_json()
    if not isinstance(payload,dict):return jsonify(error="Invalid request"),400
    now=time.time()
    for k,(_,expiry) in list(sessions.items()):
        if expiry<now:sessions.pop(k,None)
    sid=request.cookies.get('milkdrop_preview')
    token=sessions.get(sid,('',0))[0]
    op=payload.get("op")
    if not token and op=='view':return jsonify(login=True)
    if op=='logout':sessions.pop(sid,None)
    try:
        r=requests.post(url,headers={'apikey':key,'x-milkdrop-session':token},json=payload,
                        timeout=(8,30),allow_redirects=False)
        body=r.json()
        if r.status_code>=400 and 'error' not in body:raise ValueError()
    except (requests.RequestException,ValueError):
        if op=='logout':return jsonify(login=True)
        return jsonify(error="Could not connect. Check your internet connection and try again."),502
    issued=body.pop('session',None)
    out=jsonify(body)
    if issued and op=='login':
        sessions.pop(sid,None)
        sid=secrets.token_urlsafe(32)
        sessions[sid]=(issued,now+7*86400)
        out.set_cookie('milkdrop_preview',sid,httponly=True,samesite='Strict',path='/api')
    elif body.get('login') and sid:
        sessions.pop(sid,None)
        out.delete_cookie('milkdrop_preview',path='/api')
    return out,r.status_code

if __name__=='__main__':
    app.run(host='127.0.0.1',port=5050,debug=False,use_reloader=False)
