from contextlib import closing, contextmanager
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import socket
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import common
from tools import mobile_server as phone


pytestmark = pytest.mark.skipif(os.name != 'posix', reason='Local file handles require POSIX.')


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(common, 'STATE', str(tmp_path))
    world = tmp_path / 'world'
    (world / 'xx/data').mkdir(parents=True)
    (world / 'xx/data/latest.json').write_text('{}')
    for folder in (world, world / 'xx'):
        (folder / 'index.html').write_text('<html lang="en"><body>Local</body></html>')
    return world


@contextmanager
def serve(root, port=0):
    site = phone.PhoneServer(root, port).start()
    try:
        yield site
    finally:
        site.stop()


def request(site, path, body=None, headers=None, method=None):
    with closing(HTTPConnection(*site.server_address, timeout=5)) as client:
        fields = {'Cookie': site.cookie.split(';')[0]}
        if body is not None:
            fields.update({'Origin': site.origin, 'Content-Type': 'application/json'})
        fields.update(headers or {})
        client.request(method or ('POST' if body is not None else 'GET'), path,
                       body=json.dumps(body) if body is not None else None, headers=fields)
        response = client.getresponse()
        return response.status, response.read(), response.headers


def test_local_start_needs_no_name_lookup(root, monkeypatch):
    def reject(*args):
        pytest.fail('The local server tried to look up a host name.')

    monkeypatch.setattr(socket, 'getfqdn', reject)
    monkeypatch.setattr(socket, 'gethostbyaddr', reject)
    with serve(root) as site:
        assert site.server_name == '127.0.0.1'
        assert site.server_port == site.socket.getsockname()[1] != 0
        assert site.origin == f'http://127.0.0.1:{site.server_port}'
        assert request(site, '/api/status')[0] == 200
        assert request(site, '/', headers={'Cookie': ''})[:2] == (403, b'')


@pytest.fixture(params=['apple-file', 'apple-pair', 'android-file', 'android-pair'])
def unix_site(root, tmp_path, monkeypatch, request):
    android = request.param.startswith('android-')
    pair = request.param.endswith('-pair')
    if pair:
        folder = tmp_path / ('long' * 26)
        folder.mkdir()
        monkeypatch.setattr(phone.tempfile, 'tempdir', str(folder))
    else:
        monkeypatch.setattr(phone.tempfile, 'tempdir', '/tmp')

    def reject(*args):
        pytest.fail('A local request tried to use TCP.')

    monkeypatch.setattr(socket, 'create_connection', reject)
    monkeypatch.setattr(socket, 'getaddrinfo', reject)
    site = phone.UnixPhoneServer(root, android=android).start()
    folder = Path(site.directory.name)
    try:
        assert site.origin == ('http://127.0.0.1:8642' if android else 'cheyenne://localhost')
        assert site.socket.family == socket.AF_UNIX
        assert folder.stat().st_mode & 0o777 == 0o700
        if pair:
            assert site.server_address is None
        else:
            path = Path(site.server_address)
            assert path.parent == folder and path.is_socket() and path.stat().st_mode & 0o777 == 0o600
        yield site
    finally:
        site.stop()
    assert not folder.exists()
    assert site.request('GET', site.origin + '/', {}, None)[0] == 503


def test_unix_board(unix_site, monkeypatch):
    site = unix_site
    for path in ('/', '/api/status', '/js/main.js', '/dynamic/world/', '/dynamic/flights/'):
        status, headers, body = site.request('GET', site.origin + path, {}, None)
        assert status == 200 and body
        assert "default-src 'self'" in headers['Content-Security-Policy']
        assert 'Set-Cookie' not in headers and site.secret.encode() not in body
        if path == '/':
            assert (b'/js/android.js' in body) == site.origin.startswith('http://')
    assert site.request('HEAD', site.origin + '/', {}, None)[2] == b''
    assert site.request('GET', site.origin + '/api/tle', {}, None)[0] == 503
    with closing(HTTPConnection(site.host, timeout=5)) as client:
        site.connect(client)
        client.request('GET', '/')
        assert client.getresponse().status == 403
    monkeypatch.setattr(site, 'max_response', 8)
    assert site.request('GET', site.origin + '/', {}, None) == (413, {}, b'')


def test_cross_site_write_stops_before_socket(unix_site, monkeypatch):
    site = unix_site
    monkeypatch.setattr(site, 'connect', lambda _: pytest.fail('Unexpected socket'))
    url = site.origin + '/dynamic/board/ops.json'
    for value in ('cross-site', 'same-site', 'invalid'):
        headers = {'Origin': site.origin, 'Sec-Fetch-Site': value, 'Content-Type': 'application/json'}
        assert site.request('POST', url, headers, b'{}')[0] == 403


def test_unix_watch(unix_site):
    site = unix_site
    url = site.origin + '/dynamic/flights/change.json'
    body = b'{"action":"add","kind":"flight","value":"ABC123"}'
    headers = {'cOnTeNt-TyPe': 'application/json', 'ORIGIN': site.origin}
    for extra in ({'ORIGIN': 'null'}, {'ORIGIN': 'https://localhost'}, {'Sec-Fetch-Site': 'cross-site'}):
        assert site.request('POST', url, {**headers, **extra}, body)[0] == 403
    assert site.request('POST', url, {'Content-Type': 'application/json'}, body)[0] == 403
    assert site.request('POST', url, headers, body)[0] == 200
    result = site.request('GET', site.origin + '/dynamic/flights/data.json?op=list', {}, None)
    assert json.loads(result[2])['watches'][0]['value'] == 'ABC123'


def test_unix_bridge_rejects_bad_requests(unix_site):
    site = unix_site
    for suffix in ('@evil/', '.bad/', ':80/', '//host/', '/a/../b', '/%2e/', '/a\\b', '/a\n', '/#x'):
        assert site.request('GET', site.origin + suffix, {}, None)[0] >= 400
    url = site.origin + '/'
    for headers in ({'Host': 'bad'}, {'Content-Length': '1'}, {'X-Test': 'bad\r\nheader'},
                    {'Origin': site.origin, 'origin': site.origin}, {'Cookie': 'bad'},
                    {'Transfer-Encoding': 'chunked'}, {'Referer': 'https://localhost/'}, {'Foo': None},
                    {'Origin': 'null'}, {'Sec-Fetch-Site': 'cross-site'}, {'Origin': ' ' + site.origin}):
        assert site.request('GET', url, headers, None)[0] >= 400
    assert site.request('DELETE', url, {}, None)[0] == 405
    assert site.request('POST', url, {}, b'x' * 16384)[0] == 413
    assert site.request('GET', url, {}, b'x')[0] == 400


def test_private_origin_and_restart(root):
    with serve(root) as site:
        port = site.server_port
        with pytest.raises(OSError):
            phone.PhoneServer(root, port)
        cookie = site.cookie.split(';')[0]
        for path in ('/', '/api/status', '/js/main.js', '/dynamic/world/', '/dynamic/flights/'):
            for bad in ({'Cookie': ''}, {'Cookie': 'invalid=x'}, {'Origin': 'http://127.0.0.1:1'},
                        {'Sec-Fetch-Site': 'same-site'}, {'Host': 'localhost:%d' % port}):
                status, data, headers = request(site, path, headers=bad)
                assert status in (403, 421) and not data and 'Set-Cookie' not in headers
            status, data, headers = request(site, path)
            assert status == 200 and data
            assert 'Set-Cookie' not in headers and 'no-store' in headers['Cache-Control']
            if path.endswith('/'):
                assert b'data-phone' in data
        assert request(site, '/', method='HEAD')[:2] == (200, b'')
        assert request(site, '/dynamic/world/xx/')[0] == 200
        assert request(site, '/../common.py')[0] == 404
        assert request(site, '/api/tle')[0] == 503
    with serve(root, port) as site:
        assert request(site, '/', headers={'Cookie': cookie})[0] == 403
        assert request(site, '/')[0] == 200


def test_local_watch_is_durable(root):
    path = '/dynamic/flights/change.json'
    body = dict(action='add', kind='flight', value='ABC123')
    with serve(root) as site:
        for bad in ({'Origin': ''}, {'Content-Type': 'text/plain'}, {'Cookie': ''}):
            assert request(site, path, body, bad)[0] >= 400
        assert request(site, path, dict(body, user='writer'))[0] == 403
        assert request(site, path, body)[0] == 200
    with serve(root) as site:
        status, payload, _ = request(site, '/dynamic/flights/data.json?op=list')
        assert status == 200
        assert json.loads(payload)['watches'][0]['value'] == 'ABC123'


def test_explicit_refresh(root, monkeypatch):
    change = '/api/phone'
    refresh = Mock()
    monkeypatch.setattr(phone.mobile_regions, 'refresh', refresh)
    for name in ('AIS', 'ADSB', 'INTEL'):
        monkeypatch.setattr(phone.board, name, SimpleNamespace(stop=Mock(), pause=Mock()))
    with serve(root) as site:
        assert not json.loads(request(site, change)[1])['online']
        assert request(site, change, dict(region='xx'))[0] == 400
        assert request(site, change, dict(online=1))[0] == 400
        assert request(site, change, dict(online=True), {'Origin': 'null'})[0] == 403
        assert request(site, change, dict(online=True))[0] == 200
        assert request(site, change, dict(region='../private'))[0] == 400
        refresh.assert_not_called()
        assert request(site, change, dict(region='xx'))[0] == 200
        refresh.assert_called_once_with(root.parent, 'xx')
        assert request(site, change, dict(online=False))[0] == 200
        phone.board.AIS.pause.assert_called_with(True)
        assert request(site, '/api/adsb')[0] == 503


@pytest.mark.browser
def test_android_watch_after_restart(tmp_path, monkeypatch):
    from mobile import _android

    api = pytest.importorskip('playwright.sync_api')
    monkeypatch.setattr(common, 'STATE', str(tmp_path))
    monkeypatch.setattr(common, 'CACHE', str(tmp_path / 'cache'))
    monkeypatch.setattr('urllib.request.OpenerDirector.open', lambda *args: pytest.fail('External request'))
    world = phone.mobile_regions.prepare(tmp_path)
    writes, errors = [], []

    def read(route):
        req = route.request
        if req.method != 'GET' or not req.url.startswith(site.origin + '/'):
            errors.append((req.method, req.url))
            return route.abort()
        status, fields, body = _android.read(site, req.method, req.url, req.headers)
        route.fulfill(status=status, headers=fields, body=body)

    def write(raw):
        seq, path, body, watch = json.loads(raw)
        writes.append(path)
        return json.dumps([seq, *_android.write(site, path, body, watch)])

    with api.sync_playwright() as runtime, runtime.chromium.launch() as browser:
        for first in (True, False):
            page = browser.new_page(service_workers='block')
            site = phone.UnixPhoneServer(world, android=True).start()
            try:
                page.route('**/*', read)
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.expose_function('sendEdit', write)
                page.add_init_script('''window.cheyenneEdits = {
                    async postMessage(raw) { this.onmessage({data: await sendEdit(raw)}); }
                };''')
                if first:
                    page.goto(site.origin + '/')
                    page.wait_for_selector('#boot', state='detached', timeout=15000)
                    assert page.evaluate('!!window.cheyenne?.map')
                    page.goto(site.origin + '/dynamic/world/?simple')
                    page.wait_for_selector('#phone-network input:enabled', state='attached')
                    page.goto(page.locator('#regions a').first.evaluate('a => a.href'))
                    page.wait_for_selector('#phone-network input:enabled', state='attached')
                    assert page.evaluate('''async () => {
                        const reply = await fetch('/api/phone', {method:'POST',
                            headers:{'Content-Type':'application/json'},body:'{"online":false}'});
                        return await reply.json();
                    }''') == {'online': False}
                page.goto(site.origin + '/dynamic/flights/')
                page.wait_for_selector('#reports p')
                if first:
                    page.fill('#q', 'ABC123')
                    page.click('#add')
                    page.get_by_role('button', name='Apply').click()
                api.expect(page.locator('#watches strong')).to_have_text('ABC123 / flight / Active')
            finally:
                site.stop()
                page.close()
    assert writes == ['/api/phone', '/dynamic/flights/change.json']
    assert not errors


@pytest.mark.browser
def test_board_world_and_log_share_one_session(tmp_path, monkeypatch):
    api = pytest.importorskip('playwright.sync_api')
    monkeypatch.setattr(common, 'STATE', str(tmp_path))
    monkeypatch.setattr(common, 'CACHE', str(tmp_path / 'cache'))
    monkeypatch.setattr('urllib.request.OpenerDirector.open', lambda *args: pytest.fail('External request'))
    for name in ('AIS', 'ADSB', 'INTEL'):
        monkeypatch.setattr(phone.board, name, SimpleNamespace(stop=Mock(), pause=Mock()))
    world = phone.mobile_regions.prepare(tmp_path)
    with serve(world) as site, api.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        try:
            context = browser.new_context(viewport={'width': 390, 'height': 820})
            url = site.origin + '/'
            key, secret = site.cookie.split(';')[0].split('=')
            context.add_cookies([dict(url=url, name=key, value=secret, httpOnly=True, sameSite='Strict')])
            context.add_init_script("localStorage.setItem('cheyenne.guide','seen')")
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))

            def local(route):
                if route.request.url.startswith(url):
                    return route.continue_()
                errors.append('Unexpected remote request')
                route.abort()

            page.route('**/*', local)
            page.goto(url)
            page.wait_for_selector('#boot', state='detached', timeout=15000)
            assert page.evaluate('!!window.cheyenne?.map')
            assert page.evaluate('document.cookie') == ''
            assert page.locator('.brand a').get_attribute('href') == '/dynamic/world/'
            page.goto(url + 'dynamic/world/?simple')
            page.wait_for_selector('#phone-network input:enabled', state='attached')
            links = page.locator('#regions a')
            assert links.count() == len(list((tmp_path / 'profiles').glob('*.json')))
            page.goto(links.first.evaluate('a => a.href'))
            page.wait_for_selector('#phone-network input:enabled', state='attached')
            assert page.evaluate('''async () => {
                const r = await fetch('/api/phone', {method:'POST',
                    mode:'same-origin',cache:'no-store',redirect:'error',
                    headers:{'Content-Type':'application/json'},body:'{"online":true}'});
                return (await r.json()).online;
            }''')
            page.reload()
            page.wait_for_selector('#phone-network input:checked', state='attached')
            page.goto(url + 'dynamic/flights/')
            page.wait_for_selector('#reports p')
            assert not page.locator('#writer input').count()
            assert not errors
        finally:
            browser.close()


def test_unix_case_access(unix_site):
    from mobile import _android

    site = unix_site
    path = '/dynamic/flights/cases.json'
    body = json.dumps(dict(title='Parcel', point=[5, 6], note='First report'))
    assert _android.write(site, path, body, False)[0] == 403
    assert _android.write(site, path, json.dumps(dict(user='writer')), True)[0] == 403
    status, payload = _android.write(site, path, body, True)
    assert status == 200
    url = site.origin + path + '?case=' + json.loads(payload)['case']
    assert json.loads(site.request('GET', url, {}, None)[2])['items'][0]['entry'] == json.loads(body)


def test_native_workspace_switch(unix_site, monkeypatch):
    from mobile import _android
    from tools import board_gateway, workspace

    site = unix_site
    refresh = Mock()
    monkeypatch.setattr(phone.mobile_regions, 'refresh', refresh)
    for name in ('AIS', 'ADSB', 'INTEL'):
        monkeypatch.setattr(phone.board, name, SimpleNamespace(stop=Mock(), pause=Mock()))
    assert isinstance(site.gateway, board_gateway.BoardGateway)
    assert isinstance(site.workspace, workspace.Workspace)
    path = '/dynamic/board/ops.json'
    url = site.origin + path
    assert 'collect' not in json.loads(site.request('GET', url, {}, None)[2])['actions']
    task = json.dumps(dict(region='xx', task='collect', op='start'))
    assert _android.write(site, path, task, False)[0] == 403
    assert _android.write(site, path, task, True)[0] >= 400
    site.set_online(True)
    assert 'collect' in json.loads(site.request('GET', url, {}, None)[2])['actions']
    site.set_online(False)
    with pytest.raises(ValueError):
        site.collect('xx')
    refresh.assert_not_called()
    site.workspace.actions['publish']('xx')
    refresh.assert_called_once_with(site.root.parent, 'xx', collect=False)
    for path in ('/dynamic/board/', '/dynamic/board/ops/'):
        status, _, page = site.request('GET', site.origin + path, {}, None)
        assert status == 200 and page.count(b'data-phone') == 1 and b'data-hosted' not in page


def test_offline_board_uses_local_reports(unix_site, monkeypatch):
    from hashlib import sha256

    site = unix_site
    monkeypatch.setattr('urllib.request.OpenerDirector.open', lambda *args: pytest.fail('External request'))
    folder = site.root / 'xx/data'
    (folder / 'snapshots').mkdir()
    point = dict(type='Point', coordinates=[7, 11])
    event = dict(identity='ICAO 000111', time=100, category='aviation', metric='transport', geometry=point)
    data = json.dumps(dict(events=[event])).encode()
    file = 'snapshots/' + sha256(data).hexdigest()[:16] + '.json'
    (folder / file).write_bytes(data)
    (folder / 'latest.json').write_text(json.dumps(dict(snapshot='data/' + file)))
    status, _, body = site.request('GET', site.origin + '/api/adsb?online=1', {}, None)
    assert status == 200 and json.loads(body)['ac'][0]['lo'] == 7
    assert not site.online
    (folder / file).write_bytes(b'{}')
    assert site.request('GET', site.origin + '/api/nisar/search', {}, None)[0] >= 400
