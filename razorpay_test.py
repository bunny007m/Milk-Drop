"""Run the isolated Milk Drop test app. Gateway fixtures are optional."""
from pathlib import Path
import os
import re
import secrets
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / 'backend'

def load_keys():
    names = ('RAZORPAY_KEY_ID', 'RAZORPAY_KEY_SECRET')
    values = {k: os.getenv(k, '').strip() for k in names}
    path = ROOT / '.env.razorpay-test'
    if path.is_file():
        if os.name == 'posix':
            path.chmod(0o600)
        values = {}
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            name, _, value = line.partition('=')
            if name.strip() in names:
                values[name.strip()] = value.strip().strip('"').strip("'")
    if not re.fullmatch(r'rzp_test_[A-Za-z0-9]+', values.get(names[0], '')) or not values.get(names[1]):
        raise SystemExit('Configure both Razorpay test keys in .env.razorpay-test. Live credentials are refused.')
    return values

def main(use_gateway=False):
    keys = load_keys() if use_gateway else {}
    if not use_gateway:
        for name in ('RAZORPAY_KEY_ID','RAZORPAY_KEY_SECRET'):
            os.environ.pop(name,None)
    if os.name == 'posix':
        os.umask(0o077)
    os.chdir(BACKEND)
    accounts = BACKEND / 'accounts.json'
    if not accounts.exists():
        subprocess.run([sys.executable, 'setup_accounts.py'], check=True)
    os.environ.update(keys, DB='android-razorpay-test.db', SAMPLE_DATA='0', MILKDROP_TEST_APP='false' if use_gateway else 'true',
                      SESSION_SECRET=secrets.token_hex(32), ACCOUNTS=accounts.read_text(encoding='utf-8'))
    sys.path.insert(0, str(BACKEND))
    from app import app, demo
    if use_gateway and demo:
        raise SystemExit('Razorpay Test Mode unavailable.')
    # Only this loopback-only test process uses HTTP. Hosted deployments stay HTTPS-only.
    app.config.update(SESSION_COOKIE_NAME='milkdrop_sandbox',SESSION_COOKIE_SECURE=False,
                      SESSION_COOKIE_SAMESITE='Lax',SESSION_COOKIE_HTTPONLY=True,
                      TRUSTED_HOSTS=['127.0.0.1','localhost'])
    print('Milk Drop • Test app • http://127.0.0.1:5051/', flush=True)
    app.run(host='127.0.0.1',port=5051,debug=False,use_reloader=False)

if __name__ == '__main__':
    main()
