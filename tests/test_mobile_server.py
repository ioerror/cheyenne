from contextlib import closing, contextmanager
from http.client import HTTPConnection
import json
import os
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
