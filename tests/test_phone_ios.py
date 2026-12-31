import asyncio
import plistlib
import sys
from types import SimpleNamespace

import pytest

from mobile import _ios, app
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


@pytest.mark.parametrize('private', [True, False])
def test_ios_session(monkeypatch, private):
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
        asyncio.run(app.open_board(view, site, _ios.authenticate))
        assert view.url == site.origin + '/'
    else:
        with pytest.raises(RuntimeError):
            asyncio.run(app.open_board(view, site, _ios.authenticate))
        assert view.url is None
