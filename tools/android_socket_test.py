from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
from time import monotonic, sleep
from urllib.request import urlopen
from urllib.parse import urlsplit

from websockets.sync.client import connect


PACKAGE = 'org.cheyenne.cheyenne_phone'
ORIGIN = 'http://127.0.0.1:8642'
VIEWS = Path('views')


def adb(*args, check=True):
    return subprocess.run(['adb', *args], capture_output=True, text=True, timeout=20, check=check).stdout.strip()


def picture(name):
    sleep(0.7)
    (VIEWS / (name + '.png')).write_bytes(subprocess.check_output(['adb', 'exec-out', 'screencap', '-p'], timeout=20))


def wait(label, probe, seconds=55):
    end = monotonic() + seconds
    while monotonic() < end:
        if result := probe():
            print(label, result)
            return result
        sleep(0.4)
    raise RuntimeError(label)


def target(port):
    try:
        with urlopen(f'http://127.0.0.1:{port}/json/list', timeout=2) as response:
            for item in json.load(response):
                if item['type'] == 'page' and item['url'].startswith(ORIGIN + '/'):
                    return urlsplit(item['webSocketDebuggerUrl']).path
    except (OSError, ValueError):
        pass


def private_socket():
    listing = adb('shell', 'run-as', PACKAGE, 'find', 'cache', '-type', 's', '-name', 'app')
    for path in listing.splitlines():
        details = adb('shell', 'run-as', PACKAGE, 'ls', '-l', path)
        if details.startswith('srw------- '):
            print('Private socket', details.split()[0])
            break
    else:
        raise RuntimeError('No private socket')
    result = adb('shell', 'toybox nc -w 2 127.0.0.1 8642 </dev/null 2>&1', check=False)
    assert 'Connection refused' in result, result
    print('TCP port 8642 refused the connection')


class Page:
    def __init__(self, client):
        self.client = client
        self.seq = 0

    def evaluate(self, expression):
        self.seq += 1
        self.client.send(json.dumps(dict(id=self.seq, method='Runtime.evaluate', params=dict(
            expression=expression, returnByValue=True, awaitPromise=True))))
        while True:
            message = json.loads(self.client.recv(timeout=30))
            if message.get('id') == self.seq:
                break
        if 'error' in message:
            if 'context' in message['error']['message'].lower():
                return None
            raise RuntimeError(message['error'])
        reply = message['result']
        if 'exceptionDetails' in reply:
            raise RuntimeError(reply['exceptionDetails'].get('text'), reply['result'].get('description'))
        return reply['result'].get('value')

    def check(self, label, expression):
        return wait(label, lambda: self.evaluate(expression))

    def flights(self):
        self.evaluate("location.assign('/dynamic/flights/')")
        self.check('Flight log', "!!document.querySelector('#reports p') && !document.querySelector('#writer input')")

    def saved(self):
        self.check('Saved watch', "document.querySelector('#watches strong')?.textContent === 'ABC123 / flight / Active'")


@contextmanager
def launch():
    adb('shell', 'am', 'start', '-W', '-n', PACKAGE + '/org.beeware.android.MainActivity')
    pid = wait('App process', lambda: adb('shell', 'pidof', PACKAGE, check=False))
    port = adb('forward', 'tcp:0', 'localabstract:webview_devtools_remote_' + pid)
    try:
        path = wait('WebView', lambda: target(port))
        with connect(f'ws://127.0.0.1:{port}{path}', proxy=None) as client:
            page = Page(client)
            page.check('Offline board', """!!window.cheyenne?.map?.getSource('cy-sats') &&
                !document.querySelector('#boot') && !!document.querySelector('#phone-network input:enabled:not(:checked)')""")
            assert page.evaluate('location.origin') == ORIGIN
            page.check('WebGL map', """(() => {
                const canvas = window.cheyenne.map.getCanvas();
                const gl = canvas.getContext('webgl2') || canvas.getContext('webgl');
                return gl && !gl.isContextLost() && canvas.width && canvas.height && [canvas.width,canvas.height];
            })()""")
            private_socket()
            yield page
    finally:
        adb('forward', '--remove', 'tcp:' + port, check=False)


def test_board():
    with launch() as page:
        page.evaluate("localStorage.setItem('test-restart','saved')")
        page.evaluate("document.querySelector('#guide-box .primary')?.click()")
        picture('board')
        assert page.evaluate("""fetch('/api/phone', {method:'POST', headers:{'Content-Type':'application/json'},
             body:JSON.stringify({online:false})}).then(r => r.json()).then(data => data.online === false)""")
        print('Local settings saved')
        page.evaluate("location.assign('/dynamic/board/ops/')")
        page.check('Offline workspace', """!!document.querySelector('#region option') &&
                   !document.getElementById('login') && !document.getElementById('panel').innerText.includes('Collect reports')""")
        assert page.evaluate("""fetch('../ops.json').then(r => r.json()).then(data =>
            data.writable && data.actions.includes('verify') && !data.actions.includes('collect'))""")
        page.evaluate("location.assign('/dynamic/board/')")
        page.check('Analysis board', "!!window.cheyenne?.map && !document.querySelector('#boot')")
        page.evaluate("document.getElementById('btn-inv').click()")
        page.check('Investigation', "!!document.querySelector('#inv:not([hidden]) summary')")
        page.evaluate("location.assign('/dynamic/world/?simple')")
        page.check('World map', """location.pathname === '/dynamic/world/' && !!document.querySelector('#regions a')
                   && !!document.querySelector('#phone-network input:enabled:not(:checked)')""")
        region = page.evaluate("document.querySelector('#regions a').pathname")
        page.evaluate("document.querySelector('#regions a').click()")
        page.check('Region', f"""location.pathname === {json.dumps(region)} &&
                   !!document.querySelector('#phone-network input:enabled:not(:checked)')""")
        picture('region')
        page.flights()
        assert page.evaluate("localStorage.getItem('test-restart')") == 'saved'
        page.evaluate("document.getElementById('q').value='ABC123'; document.getElementById('add').click()")
        page.check('Watch dialog', "!!document.querySelector('#change[open] #writer button:not(#cancel)')")
        page.evaluate("document.querySelector('#writer button:not(#cancel)').click()")
        page.saved()
    adb('shell', 'input', 'keyevent', 'KEYCODE_HOME')
    sleep(2)
    adb('shell', 'am', 'force-stop', PACKAGE)
    assert not adb('shell', 'pidof', PACKAGE, check=False)
    with launch() as page:
        page.flights()
        page.saved()
        assert page.evaluate("localStorage.getItem('test-restart')") == 'saved'
        page.evaluate("document.getElementById('watches').scrollIntoView()")
        picture('restart')
        print('The browser and the local flight log kept the changes after restart.')


if __name__ == '__main__':
    VIEWS.mkdir(exist_ok=True)
    try:
        test_board()
    except Exception:
        picture('failure')
        print(adb('logcat', '-d', '-v', 'brief', 'python.stdout:I', 'python.stderr:I', 'AndroidRuntime:E',
                  'chromium:W', 'WebViewFactory:I', '*:S')[-4500:])
        raise
