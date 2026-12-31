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


def test_staged_launcher_runs_in_isolation(tmp_path):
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
for _ in range(2):
    site = app.start(Path("state"), Path("cache"), 0)
    try:
        assert not site.online
        assert len(list(Path("state/profiles").glob("*.json"))) > 0
        client = HTTPConnection(*site.server_address, timeout=5)
        client.request("GET", "/dynamic/world/", headers={"Cookie": site.cookie.split(";")[0]})
        assert b"data-phone" in client.getresponse().read()
        client.close()
    finally:
        site.stop()
''', str(bundle.parent)], cwd=tmp_path, check=True, timeout=30)


def test_failed_session_closes_the_socket(monkeypatch):
    import sys
    from unittest.mock import Mock

    async def fail(*args):
        raise RuntimeError()

    site = SimpleNamespace(origin='http://127.0.0.1:8642', cookie='test', stop=Mock())
    toga = SimpleNamespace(App=object, WebView=lambda **kwargs: object(), Label=str)
    monkeypatch.setitem(sys.modules, 'toga', toga)
    monkeypatch.setitem(sys.modules, 'toga.platform', SimpleNamespace(current_platform='android'))
    monkeypatch.setattr(app, 'import_module', lambda *_: SimpleNamespace(authenticate=fail))
    monkeypatch.setattr(app, 'start', lambda *_: site)
    phone = app.main()
    phone.main_window = SimpleNamespace()
    phone.paths = SimpleNamespace(data=None, cache=None)
    phone.on_exit = lambda command: None
    asyncio.run(phone.on_running())
    assert phone.site is None
    site.stop.assert_called_once_with()
    assert 'Restart' in phone.main_window.content
