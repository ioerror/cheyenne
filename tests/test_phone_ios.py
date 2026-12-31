import asyncio
import plistlib
import sys
from types import SimpleNamespace

import pytest

from mobile import _apple, app
from tools.build_phone import protect_ios


@pytest.mark.parametrize('name', ['Info.plist', 'Cheyenne-Info.plist'])
def test_ios_transport(tmp_path, name):
    pytest.importorskip('tomllib')
    paths = tmp_path / 'briefcase.toml'
    for bad in ('../Info.plist', 'Cheyenne/Other-Info.plist', 'Cheyenne/extra/Info.plist'):
        paths.write_text(f'[paths]\ninfo_plist_path = "{bad}"')
        with pytest.raises(ValueError):
            protect_ios(tmp_path)
    paths.write_text(f'[paths]\ninfo_plist_path = "Cheyenne/{name}"')
    folder = tmp_path / 'Cheyenne'
    folder.mkdir()
    manifest = folder / name
    manifest.write_bytes(plistlib.dumps({'CFBundlePackageType': 'APPL', 'CFBundleName': 'Sample'}))
    protect_ios(tmp_path)
    settings = plistlib.loads(manifest.read_bytes())
    assert settings['CFBundleName'] == 'Sample'
    assert settings['NSAppTransportSecurity'] == {
        'NSExceptionDomains': {'127.0.0.1': {'NSExceptionAllowsInsecureHTTPLoads': True}}
    }
    protect_ios(tmp_path, unix_socket=True)
    assert plistlib.loads(manifest.read_bytes())['NSAppTransportSecurity'] == {}


@pytest.mark.parametrize('private', [True, False])
def test_apple_session(monkeypatch, private):
    site = SimpleNamespace(origin='http://127.0.0.1:8642', cookie='test')
    cookie = SimpleNamespace(isHTTPOnly=lambda: private)

    def store(value, callback):
        assert value is cookie and view.url is None
        asyncio.get_running_loop().call_soon(callback)

    def parse(fields, url):
        assert fields == {'Set-Cookie': site.cookie} and url == site.origin + '/'
        return [cookie]

    classes = {'NSURL': SimpleNamespace(URLWithString_=str),
               'NSHTTPCookie': SimpleNamespace(cookiesWithResponseHeaderFields_forURL_=parse)}
    monkeypatch.setitem(sys.modules, 'rubicon.objc', SimpleNamespace(ObjCClass=classes.__getitem__))
    config = SimpleNamespace(websiteDataStore=SimpleNamespace(httpCookieStore=SimpleNamespace(
        setCookie_completionHandler_=store)))
    view = SimpleNamespace(url=None, _impl=SimpleNamespace(native=SimpleNamespace(configuration=config)))
    if private:
        asyncio.run(app.open_board(view, site, _apple.authenticate))
        assert view.url == site.origin + '/'
    else:
        with pytest.raises(RuntimeError):
            asyncio.run(app.open_board(view, site, _apple.authenticate))
        assert view.url is None


@pytest.mark.parametrize('update', [True, False])
def test_macos_bundle(tmp_path, monkeypatch, update):
    from tools import build_phone

    project = tmp_path / 'build/cheyenne_phone/macos/app'
    path = project / 'Cheyenne.app/Contents/Info.plist'
    if update:
        project.mkdir(parents=True)
    calls = []

    def run(command, cwd, check):
        calls.append(command[3:])
        if command[3] != 'build':
            path.parent.mkdir(parents=True)
            path.write_bytes(plistlib.dumps({'CFBundleName': 'Cheyenne'}))
        else:
            info = plistlib.loads(path.read_bytes())
            assert info['CFBundleName'] == 'Cheyenne'
            assert list(info['NSAppTransportSecurity']['NSExceptionDomains']) == ['127.0.0.1']

    monkeypatch.setattr(build_phone, 'ROOT', tmp_path)
    monkeypatch.setattr(build_phone.stage_mobile, 'stage', lambda **kwargs: None)
    monkeypatch.setattr(build_phone.subprocess, 'run', run)
    monkeypatch.setattr(sys, 'argv', ['build_phone.py', 'macOS'])
    build_phone.main()
    assert calls == [['update', 'macOS', '-r', '--no-input'] if update else ['create', 'macOS', '--no-input'],
                     ['build', 'macOS', '--no-input']]
