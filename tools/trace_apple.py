from contextlib import contextmanager
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import time
from uuid import UUID

from benchmark_macos import replace
import check_ios as ios
import check_macos as mac


def patch():
    path = Path('mobile/app.py')
    replace(path, '_lock = Lock()', '''import time


def trace(step):
    with open(Path(os.environ["CHEYENNE_STATE"]) / "cheyenne-launch-test.txt", "a") as out:
        print(round(time.monotonic(), 3), step, file=out)


_lock = Lock()''')
    for line, step in [('import common', 'import'), ('world = mobile_regions.prepare(data)', 'regions'),
                       ('return mobile_server.PhoneServer(world, port).start()', 'construct'),
                       ('                view = toga.WebView(', 'webview'),
                       ('                await open_board(', 'session'), ('view.url = site.origin', 'navigate'),
                       ('                    self.main_window.content = view', 'show')]:
        space = ' ' * (len(line) - len(line.lstrip()))
        replace(path, line, space + f'trace("{step}")\n' + ('' if space else '    ') + line)
    path = Path('tools/mobile_server.py')
    replace(path, 'import common', '''import common
import os
from cheyenne_phone.app import trace''')
    replace(path, '        if path == \'/api/phone\':', '''        if self.path.startswith("/api/status?trace="):
            trace(self.path.split("=", 1)[1][:120])
        if path == '/api/phone':''')
    replace(path, '        super().__init__((\'127.0.0.1\', port)', '''        trace("before-init")
        super().__init__(('127.0.0.1', port)''')
    replace(path, '        self.thread.start()', '''        trace("listening-" + PhoneHandler.protocol_version)
        self.thread.start()''')
    replace(path, '        TCPServer.server_bind(self)', """        trace('bind')
        TCPServer.server_bind(self)
        trace('bound')""")
    line = '        self.server_name, self.server_port = self.server_address[:2]'
    replace(path, line, line + """
        if os.getenv('APPLE_TEST') == 'original':
            import socket
            trace('lookup')
            self.server_name = socket.getfqdn(self.server_name)
            trace('resolved')""")
    path = Path('web/js/main.js')
    replace(path, 'async function boot() {', '''async function boot() {
  const nav = performance.getEntriesByType('navigation')[0] || {};
  const ends = performance.getEntriesByType('resource').map(e => e.responseEnd);
  fetch('/api/status?trace=boot-' + [performance.now(), nav.responseEnd || 0, ends.length, Math.max(0, ...ends)].map(Math.round).join('-'));''')
    replace(path, 'boot().catch((e) => {', '''boot().then(async () => {
  const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
  while (document.getElementById('boot')) await frame();
  await frame();
  await frame();
  await fetch('/api/status?trace=ready');
}).catch((e) => {''')


def wait(root, start):
    path = None
    while time.monotonic() - start < 110:
        if path is None:
            path = next(root.glob('**/cheyenne-launch-test.txt'), None)
        if path and path.is_file():
            lines = path.read_text().splitlines()
            if any(line.endswith(' ready') for line in lines):
                break
        time.sleep(0.1)
    if not path or not path.is_file():
        raise RuntimeError('No launch trace.')
    lines = path.read_text().splitlines()
    for line in lines:
        stamp, action = line.split(' ', 1)
        print(f'{float(stamp) - start:.3f}', action)
    if not any(line.endswith(' ready') for line in lines):
        raise RuntimeError('The board did not open.')
    ios.verify(root)
    return path


@contextmanager
def phone(device, bundle, mode):
    os.environ['SIMCTL_CHILD_APPLE_TEST'] = mode
    ios.simctl('launch', device, bundle)
    try:
        yield
    finally:
        ios.simctl('terminate', device, bundle)


def main(platform):
    patch()
    cmd = [sys.executable, 'tools/build_phone.py', platform]
    device = None
    try:
        if platform == 'iOS':
            kind, runtime = ios.select(json.loads(ios.simctl('list', 'devices', 'available', '-j'))['devices'])
            print(kind, runtime)
            device = str(UUID(ios.simctl('create', 'Cheyenne trace', kind, runtime))).upper()
            cmd.extend(['--simulator', device])
            ios.simctl('boot', device)
        subprocess.run(cmd, check=True)
        if device:
            bundle = plistlib.loads((ios.APP / 'Info.plist').read_bytes())['CFBundleIdentifier']
            ios.simctl('bootstatus', device, '-b')
            ios.simctl('install', device, ios.APP)
            root = Path(ios.simctl('get_app_container', device, bundle, 'data'))
        else:
            root = Path.home() / 'Library/Application Support'
        if any(root.glob('**/cheyenne-launch-test.txt')):
            raise RuntimeError('Use a clean test Mac.')
        for mode in ('original', 'fixed', 'fixed', 'fixed'):
            print('START', mode)
            start = time.monotonic()
            with phone(device, bundle, mode) if device else mac.launch(mac.APP, APPLE_TEST=mode):
                marker = wait(root, start)
            events = {line.split()[1]: float(line.split()[0]) for line in marker.read_text().splitlines()}
            if ('lookup' in events) != (mode == 'original'):
                raise RuntimeError('Check the launch mode.')
            if mode == 'fixed' and events['listening-HTTP/1.0'] - events['bind'] >= 2:
                raise RuntimeError('Check the loopback startup time.')
            print('Seconds from bind to ready', round(events['ready'] - events['bind'], 3))
            marker.unlink()
            print('END', mode)
            time.sleep(2)
    finally:
        if device:
            ios.simctl('delete', device)


if __name__ == '__main__':
    main(sys.argv[1])
