import asyncio
from types import SimpleNamespace

import pytest

from mobile import app


def test_only_the_local_origin_can_open():
    origin = 'http://127.0.0.1:8642'
    assert app.permitted(origin, origin + '/dynamic/world/?simple')
    for url in ('https://example.org/', origin + '0/', origin + '@example.org/', 'file:///path',
                'http://localhost:8642/', origin + '/x\ry', origin + '/\\other'):
        assert not app.permitted(origin, url)


@pytest.mark.parametrize('success', [True, False])
def test_wait_for_private_session(success):
    site = SimpleNamespace(origin='http://127.0.0.1:8642', cookie='test')
    view = SimpleNamespace(url=None)

    async def authenticate(widget, origin, cookie):
        assert widget.url is None and (origin, cookie) == (site.origin, site.cookie)
        await asyncio.sleep(0)
        if not success:
            raise OSError()

    if success:
        asyncio.run(app.open_board(view, site, authenticate))
        assert view.url == site.origin + '/'
    else:
        with pytest.raises(OSError):
            asyncio.run(app.open_board(view, site, authenticate))
        assert view.url is None


@pytest.mark.parametrize('platform', ['loopback', 'apple', 'android'])
def test_staged_launcher_runs_in_isolation(tmp_path, platform):
    import os
    from pathlib import Path
    import subprocess
    import sys

    if os.name != 'posix':
        pytest.skip('Use POSIX file handles.')
    root = Path(__file__).resolve().parents[1]
    if not (root / '.git').exists():
        pytest.skip('Staging needs the tracked file list.')
    from tools import stage_mobile
    bundle = stage_mobile.stage(build_root=tmp_path)
    subprocess.run([sys.executable, '-I', '-B', '-c', '''
from http.client import HTTPConnection
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
from cheyenne_phone import app
platform = sys.argv[2]
for _ in range(2):
    site = app.start(Path("state"), Path("cache"), 0, platform=platform)
    try:
        assert not site.online
        assert len(list(Path("state/profiles").glob("*.json"))) > 0
        if platform != "loopback":
            assert site.origin == ("cheyenne://localhost" if platform == "apple" else "http://127.0.0.1:8642")
            assert site.socket.family.name == "AF_UNIX"
            assert b"data-phone" in site.request("GET", site.origin + "/dynamic/world/", {}, None)[2]
            continue
        client = HTTPConnection(*site.server_address, timeout=5)
        client.request("GET", "/dynamic/world/", headers={"Cookie": site.cookie.split(";")[0]})
        assert b"data-phone" in client.getresponse().read()
        client.close()
    finally:
        site.stop()
''', str(bundle.parent), platform], cwd=tmp_path, check=True, timeout=30)


@pytest.mark.parametrize('folder', ['world', 'profiles', 'data'])
def test_existing_profile_keeps_its_address(tmp_path, folder):
    (tmp_path / folder).mkdir()
    assert not app.use_socket(tmp_path)
    assert not (tmp_path / 'board-unix').exists()


def test_failed_session_closes_the_socket(monkeypatch):
    import sys
    from unittest.mock import Mock

    def fail(*args):
        raise RuntimeError()

    site = SimpleNamespace(origin='http://127.0.0.1:8642', cookie='test', stop=Mock())
    toga = SimpleNamespace(App=type("App", (), {}), WebView=lambda **kwargs: object(), Label=str)
    monkeypatch.setitem(sys.modules, 'toga', toga)
    monkeypatch.setitem(sys.modules, 'toga.platform', SimpleNamespace(current_platform='android'))
    monkeypatch.setattr(app, 'import_module', lambda *_: SimpleNamespace(connect=fail))
    monkeypatch.setattr(app, 'start', lambda *args, **kwargs: site)
    phone = app.main()
    toga.App.app = phone
    phone.main_window = SimpleNamespace()
    phone.paths = SimpleNamespace(data=None, cache=None)
    phone.on_exit = lambda command: None
    asyncio.run(phone.on_running())
    assert phone.site is None
    site.stop.assert_called_once_with()
    assert 'Restart' in phone.main_window.content


def test_recreate_during_startup(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from unittest.mock import Mock

    loading, ready = Event(), Event()
    site = Mock()

    def launch(data, cache, platform):
        loading.set()
        assert ready.wait(5)
        return site

    create = Mock(side_effect=launch)
    monkeypatch.setattr(app, 'start', create)
    monkeypatch.setattr(app, '_site', None)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(app.attach, 'data', 'cache')
        assert loading.wait(5)
        second = pool.submit(app.attach, 'data', 'cache')
        ready.set()
        assert first.result() is second.result() is site
    create.assert_called_once_with('data', 'cache', platform=None)
    app.stop(lambda: True)
    app.stop(lambda: True)
    site.stop.assert_called_once_with()
    assert app._site is None


def test_old_window_cannot_stop_a_new_window(monkeypatch):
    import sys
    from unittest.mock import Mock

    site = SimpleNamespace(origin='http://127.0.0.1:8642', cookie='test', stop=Mock())
    create = Mock(return_value=site)
    toga = SimpleNamespace(App=type('App', (), {}), WebView=SimpleNamespace)
    monkeypatch.setitem(sys.modules, 'toga', toga)
    monkeypatch.setitem(sys.modules, 'toga.platform', SimpleNamespace(current_platform='android'))
    monkeypatch.setattr(app, 'import_module', lambda *_: SimpleNamespace(connect=Mock()))
    monkeypatch.setattr(app, 'start', create)
    monkeypatch.setattr(app, '_site', None)

    def open_window():
        window = app.main()
        toga.App.app = window
        window.main_window = SimpleNamespace()
        window.paths = SimpleNamespace(data='data', cache='cache')
        asyncio.run(window.on_running())
        return window

    first = open_window()
    queued = []

    async def delay(function, *args):
        queued.append((function, args))

    with monkeypatch.context() as patch:
        patch.setattr(asyncio, 'to_thread', delay)
        asyncio.run(first.on_exit())
    second = open_window()
    function, args = queued.pop()
    function(*args)
    site.stop.assert_not_called()
    create.assert_called_once_with('data', 'cache', platform='android')
    assert not first.navigate(None, site.origin + '/')
    assert second.navigate(None, site.origin + '/')
    asyncio.run(second.on_exit())
    site.stop.assert_called_once_with()


def test_retry_opens_a_new_flat_map(monkeypatch):
    import sys
    from unittest.mock import Mock

    site = SimpleNamespace(origin='http://127.0.0.1:8642', cookie='test', stop=Mock())
    toga = SimpleNamespace(App=type('App', (), {}), Label=str, Button=lambda text, on_press: on_press,
                           WebView=lambda **kwargs: SimpleNamespace(_impl=SimpleNamespace(native=object())))
    monkeypatch.setitem(sys.modules, 'toga', toga)
    monkeypatch.setitem(sys.modules, 'toga.platform', SimpleNamespace(current_platform='android'))
    monkeypatch.setattr(app, 'import_module', lambda *_: SimpleNamespace(connect=Mock()))
    monkeypatch.setattr(app, '_site', site)
    phone = app.main()
    toga.App.app = phone
    phone.paths = SimpleNamespace(data='data', cache='cache')
    phone.main_window = SimpleNamespace()
    asyncio.run(phone.on_running())
    first = phone.main_window.content
    assert first.url == site.origin + '/'
    phone.recover(first._impl.native)
    asyncio.run(phone.main_window.content(None))
    retry = phone.main_window.content
    assert retry is not first and retry.url == site.origin + '/dynamic/world/?simple'
    phone.recover(first._impl.native)
    assert phone.main_window.content is retry
    asyncio.run(phone.on_exit())
