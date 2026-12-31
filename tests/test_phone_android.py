import asyncio
import sys
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import pytest

from mobile import _android, app
from tools.build_phone import protect_android


def test_private_storage_and_loopback(tmp_path):
    parent = tmp_path / 'app/src/main'
    (parent / 'res/xml').mkdir(parents=True)
    gradle = tmp_path / 'app/build.gradle'
    gradle.write_text('')
    with pytest.raises(ValueError, match='WebView'):
        protect_android(tmp_path)
    settings = ('androidx.webkit:webkit:1.15.0 androidx.activity:activity:1.10.1 com.google.android.material:material:1.12.0 '
                'staticProxy("toga_android.widgets.internal.webview")')
    gradle.write_text(settings)
    with pytest.raises(ValueError, match='WebView'):
        protect_android(tmp_path)
    gradle.write_text(settings + ' extractPackages("cheyenne_phone")')
    activity = parent / 'java/org/beeware/android/MainActivity.java'
    activity.parent.mkdir(parents=True)
    activity.write_text('String a = getIntent().getStringExtra("org.beeware.ENVIRON");'
                        'String b = getIntent().getStringExtra("org.beeware.ARGV");')
    manifest = parent / 'AndroidManifest.xml'
    manifest.write_text('<application android:allowBackup="true"/>')
    apk = tmp_path / 'app/build/outputs/apk/debug/app-debug.apk'
    apk.parent.mkdir(parents=True)
    apk.write_bytes(b'old package')
    protect_android(tmp_path)
    assert not apk.exists()
    protect_android(tmp_path)
    assert activity.read_text() == 'String a = null;String b = null;'
    assert 'android:allowBackup="false"' in manifest.read_text()
    policy = ET.parse(parent / 'res/xml/network_security_config.xml')
    assert policy.find('base-config').get('cleartextTrafficPermitted') == 'false'
    assert [node.text for node in policy.findall('domain-config/domain')] == ['127.0.0.1']
    manifest.write_text('<application/>')
    with pytest.raises(ValueError):
        protect_android(tmp_path)


@pytest.mark.parametrize('stored', [True, False])
def test_android_session(monkeypatch, stored):
    site = SimpleNamespace(origin='http://127.0.0.1:8642', cookie='test')
    states = []
    settings = SimpleNamespace(setAllowFileAccess=states.append, setAllowContentAccess=states.append)
    native = SimpleNamespace(getSettings=lambda: settings)
    view = SimpleNamespace(url=None, _impl=SimpleNamespace(native=native, SUPPORTS_ON_NAVIGATION_STARTING=True))

    def store(url, cookie, callback):
        assert view.url is None and url == site.origin + '/' and cookie == site.cookie
        asyncio.get_running_loop().call_soon(callback.onReceiveValue, stored)

    manager = SimpleNamespace(setCookie=store, setAcceptThirdPartyCookies=lambda _, value: states.append(value))
    module = SimpleNamespace(CookieManager=SimpleNamespace(getInstance=lambda: manager), ValueCallback=object)
    monkeypatch.setitem(sys.modules, 'android.webkit', module)
    monkeypatch.setitem(sys.modules, 'java', SimpleNamespace(dynamic_proxy=lambda base: base))
    if stored:
        asyncio.run(app.open_board(view, site, _android.authenticate))
        assert view.url == site.origin + '/'
    else:
        with pytest.raises(RuntimeError):
            asyncio.run(app.open_board(view, site, _android.authenticate))
        assert view.url is None
    assert states == [False, False, False]
