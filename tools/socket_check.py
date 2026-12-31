import json
from pathlib import Path
import plistlib
import socket
import subprocess
import sys
import time
from uuid import UUID

from benchmark_macos import replace
import check_ios as ios
import check_macos as mac


def prepare():
    main = Path('mobile/app.py')
    replace(main, '_lock = Lock()', '''import traceback


def trace(step):
    with open(Path(os.environ["CHEYENNE_STATE"]) / "cheyenne-socket-check.txt", "a") as out:
        print(step, file=out)


def guard(event, args):
    if event == 'socket.bind' and isinstance(args[1], tuple):
        trace('TCP bind')
        raise RuntimeError('No TCP listener')


_lock = Lock()''')
    replace(main, '    import common', '''    sys.addaudithook(guard)
    trace('started')
    import common''')
    replace(main, '                await self.close_site()', '''                trace(traceback.format_exc())
                await self.close_site()''')
    path = Path('mobile/_apple_socket.py')
    replace(path, 'import asyncio', '''import asyncio
import traceback
from .app import trace''')
    replace(path, '        key = task.ptr.value', '''        trace("request")
        key = task.ptr.value''')
    replace(path, "            origin = handler.site.origin", '''            trace(str((str(view.URL), str(request.mainDocumentURL), headers.get("Origin"), headers.get("Sec-Fetch-Site"), type(request.HTTPBody).__name__)))
            origin = handler.site.origin''')
    replace(path, '        response = ObjCClass', '''        trace(str(status) + ' ' + str(request.URL.absoluteString)[:125])
        response = ObjCClass''')
    replace(path, '    except Exception:', '''    except Exception:
        trace(traceback.format_exc())''')
    path = Path('tools/mobile_server.py')
    replace(path, 'import common', '''import common
from cheyenne_phone.app import trace''')
    replace(path, '        self.origin = \'cheyenne://\' + self.host', '''        self.origin = 'cheyenne://' + self.host
        trace('filesystem' if self.server_address else 'socketpair')''')
    board = Path('web/js/main.js')
    with board.open('a') as output:
        output.write('\n' + Path('tools/socket_board.js').read_text())


def verify(root):
    path = None
    for _ in range(85):
        if not path:
            path = next(root.glob('**/cheyenne-socket-check.txt'), None)
        if path:
            data = path.read_text()
            if 'Traceback' in data or '?socketcheck=' in data:
                break
        time.sleep(1)
    if not path:
        raise RuntimeError('No application startup record.')
    data = path.read_text()
    print(data[:1600])
    print(data[-1700:])
    if 'TCP bind' in data or '200 cheyenne://localhost/api/status?socketcheck=ok' not in data:
        raise RuntimeError('Check the WebKit transport.')
    with socket.socket() as test:
        if test.connect_ex(('127.0.0.1', 8642)) == 0:
            raise RuntimeError('The loopback port must be closed.')
    print('The board passed all checks with the loopback port closed.')


def main(platform):
    prepare()
    cmd = [sys.executable, 'tools/build_phone.py', platform, '--unix-socket']
    if platform == 'macOS':
        subprocess.run(cmd, check=True)
        with mac.launch(mac.APP):
            verify(Path.home() / 'Library/Application Support')
        return
    kind, runtime = ios.select(json.loads(ios.simctl('list', 'devices', 'available', '-j'))['devices'])
    device = str(UUID(ios.simctl('create', 'Cheyenne socket', kind, runtime))).upper()
    try:
        subprocess.run(cmd + ['--simulator', device], check=True)
        ios.simctl('bootstatus', device, '-b')
        ios.simctl('install', device, ios.APP)
        bundle = plistlib.loads((ios.APP / 'Info.plist').read_bytes())['CFBundleIdentifier']
        root = Path(ios.simctl('get_app_container', device, bundle, 'data'))
        ios.simctl('launch', device, bundle)
        verify(root)
    finally:
        ios.simctl('delete', device)


if __name__ == '__main__':
    main(sys.argv[1])
