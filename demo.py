"""Connect a single Android device to the local Milk Drop demo and start Flask."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request

root = Path(__file__).resolve().parent
backend = root / 'backend'
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('-s', '--serial', help='Device id from adb devices')
args = parser.parse_args()
sdk = os.getenv('ANDROID_HOME') or os.getenv('ANDROID_SDK_ROOT')
props = root / 'local.properties'
if not sdk and props.exists():
    for line in props.read_text(encoding='utf-8').splitlines():
        if line.startswith('sdk.dir='):
            sdk = line.split('=', 1)[1].replace(r'\:', ':').replace('\\\\', '\\')
adb = shutil.which('adb')
if not adb and sdk:
    adb = str(Path(sdk) / 'platform-tools' / ('adb.exe' if os.name == 'nt' else 'adb'))
if not adb or not Path(adb).is_file():
    sys.exit('Open this project in Android Studio to configure local.properties or set ANDROID_HOME.')
device = [adb] + (['-s', args.serial] if args.serial else [])
if subprocess.call(device + ['reverse', 'tcp:5050', 'tcp:5050']):
    sys.exit('Start one emulator or connect a debugging device. Use -s SERIAL for multiple devices.')
try:
    with urllib.request.urlopen('http://127.0.0.1:5050/', timeout=3) as response:
        if b'Milk Drop' not in response.read(150000):
            sys.exit('Another application occupies port 5050. Stop it before starting Milk Drop.')
except (ConnectionError, urllib.error.URLError):
    pass
else:
    print('Milk Drop is already running. The device is connected. Press Run in Android Studio.')
    sys.exit(0)

env = dict(os.environ, SAMPLE_DATA='1', DB='android-demo.db', PORT='5050', MILKDROP_TEST_APP='true')
for name in ('ACCOUNTS', 'RAZORPAY_KEY_ID', 'RAZORPAY_KEY_SECRET', 'SESSION_SECRET'):
    env.pop(name, None)
if not (backend / 'accounts.json').exists():
    subprocess.run([sys.executable, 'setup_accounts.py'], cwd=backend, check=True, env=env)
print('Demo accounts are in backend/accounts.json. Keep that file private.', flush=True)
print('Leave this terminal open while using the app. Press Run in Android Studio.', flush=True)
try:
    sys.exit(subprocess.call([sys.executable, 'app.py'], cwd=backend, env=env))
except KeyboardInterrupt:
    pass
