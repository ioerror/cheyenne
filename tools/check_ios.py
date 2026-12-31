from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import plistlib
import subprocess
import sys
import time
from uuid import UUID


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'build/cheyenne_phone/ios/xcode/build/Debug-iphonesimulator/Cheyenne.app'


def simctl(*args):
    return subprocess.check_output(['xcrun', 'simctl', *args], text=True, timeout=180).strip()


def select(devices):
    prefix = 'com.apple.CoreSimulator.SimRuntime.iOS-'
    options = []
    for runtime, entries in devices.items():
        if not runtime.startswith(prefix):
            continue
        version = tuple(map(int, runtime[len(prefix):].split('-')))
        for device in entries:
            kind = device.get('deviceTypeIdentifier', '')
            if version >= (17,) and device.get('isAvailable') and '.iPhone-' in kind:
                options.append((version, kind, runtime))
    if not options:
        raise RuntimeError('Install an iPhone simulator with iOS 17 or later.')
    return max(options)[1:]


def verify(data):
    for _ in range(90):
        if any(data.glob('**/data/ais-archive.db')):
            with closing(HTTPConnection('127.0.0.1', 8642, timeout=5)) as client:
                client.request('GET', '/')
                response = client.getresponse()
                if response.status != 403 or response.read(1):
                    raise RuntimeError('The board must refuse requests without a session.')
            return
        time.sleep(1)
    raise RuntimeError('The board did not open the local archive.')


def main():
    kind, runtime = select(json.loads(simctl('list', 'devices', 'available', '-j'))['devices'])
    device = str(UUID(simctl('create', 'Cheyenne test', kind, runtime))).upper()
    try:
        subprocess.run([sys.executable, ROOT / 'tools/build_phone.py', 'iOS', '--simulator', device],
                       cwd=ROOT, check=True)
        bundle = plistlib.loads((APP / 'Info.plist').read_bytes())['CFBundleIdentifier']
        simctl('bootstatus', device, '-b')
        simctl('install', device, APP)
        data = Path(simctl('get_app_container', device, bundle, 'data'))
        if not data.is_absolute() or not data.is_dir() or any(data.glob('**/data/ais-archive.db')):
            raise RuntimeError('Use a new simulator for this test.')
        simctl('launch', device, bundle)
        verify(data)
        print('The board opened the archive and refused a request without a session.')
    finally:
        simctl('delete', device)


if __name__ == '__main__':
    main()
