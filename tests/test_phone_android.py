import asyncio
import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock
import xml.etree.ElementTree as ET

import pytest

from mobile import _android
from tools.build_phone import protect_android


def test_private_storage_and_no_cleartext(tmp_path):
    parent = tmp_path / 'app/src/main'
    (parent / 'res/xml').mkdir(parents=True)
    gradle = tmp_path / 'app/build.gradle'
    gradle.write_text('')
    with pytest.raises(ValueError, match='WebView'):
        protect_android(tmp_path)
    settings = ('androidx.webkit:webkit:1.15.0 androidx.activity:activity:1.10.1 com.google.android.material:material:1.12.0 '
                'staticProxy("toga_android.widgets.internal.webview") staticProxy("cheyenne_phone._renderer")')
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
    assert not policy.findall('domain-config')
    manifest.write_text('<application/>')
    with pytest.raises(ValueError):
        protect_android(tmp_path)


def test_android_bridge(monkeypatch):
    native = Mock()
    impl = SimpleNamespace(native=native, client=Mock(), SUPPORTS_ON_NAVIGATION_STARTING=True)
    view = SimpleNamespace(_impl=impl)
    recover = Mock()
    site = SimpleNamespace(origin='http://127.0.0.1:8642', closed=False, online=False, request=Mock())
    site.request.return_value = (200, {}, b'{"ok":true}')
    webkit = SimpleNamespace(WebViewClient=object, WebView=object, WebResourceResponse=object,
                             WebResourceRequest=object, CookieManager=Mock(), ServiceWorkerController=Mock())
    compat = SimpleNamespace(WebMessageListener=object, addWebMessageListener=Mock())
    features = SimpleNamespace(WEB_MESSAGE_LISTENER='listener', isFeatureSupported=Mock(return_value=True))
    java = SimpleNamespace(Override=lambda *_: lambda f: f, jboolean=bool, static_proxy=lambda cls: cls,
                           dynamic_proxy=lambda cls: cls)
    monkeypatch.setitem(sys.modules, 'java', java)
    monkeypatch.setitem(sys.modules, 'java.util', SimpleNamespace(Collections=SimpleNamespace(singleton=lambda s: {s})))
    monkeypatch.setitem(sys.modules, 'android.webkit', webkit)
    monkeypatch.setitem(sys.modules, 'androidx.webkit', SimpleNamespace(
        WebViewCompat=compat, WebViewFeature=features, WebMessageCompat=SimpleNamespace(TYPE_STRING=0)))

    async def run():
        _android.connect(view, site, recover)
        client, = native.setWebViewClient.call_args.args
        sender, name, origins, listener = compat.addWebMessageListener.call_args.args
        assert sender is native and name == 'cheyenneEdits' and origins == {site.origin}
        native.getSettings().setAllowFileAccess.assert_called_once_with(False)
        native.getSettings().setAllowContentAccess.assert_called_once_with(False)
        impl.client.shouldOverrideUrlLoading.return_value = True
        assert client.shouldOverrideUrlLoading(native, 'request')
        impl.client.shouldOverrideUrlLoading.assert_called_once_with(native, 'request')
        message = Mock()
        message.getType.return_value = 0
        message.getData.return_value = json.dumps([1, '/api/phone', '{"online":false}', False])
        reply = Mock()
        for source, main in ((site.origin, False), (site.origin + '.bad', True), ('null', True)):
            listener.onPostMessage(native, message, source, main, reply)
        await asyncio.sleep(0)
        site.request.assert_not_called()
        ready = asyncio.Event()
        reply.postMessage.side_effect = lambda _: ready.set()
        listener.onPostMessage(native, message, site.origin, True, reply)
        await asyncio.wait_for(ready.wait(), timeout=3)
        assert json.loads(reply.postMessage.call_args.args[0]) == [1, 200, '{"ok":true}']
        site.request.assert_called_once_with('POST', site.origin + '/api/phone',
                                             {'Content-Type': 'application/json', 'Origin': site.origin},
                                             b'{"online":false}')
        assert client.onRenderProcessGone(native, None)
        recover.assert_called_once_with(native)
        native.getParent().removeView.assert_called_once_with(native)
        native.destroy.assert_called_once_with()
        features.isFeatureSupported.return_value = False
        with pytest.raises(RuntimeError, match='WebView'):
            _android.connect(view, site, recover)

    try:
        asyncio.run(run())
    finally:
        sys.modules.pop('mobile._renderer', None)


def test_android_rejects_foreign_requests():
    site = SimpleNamespace(origin='http://127.0.0.1:8642', online=False, request=Mock())
    for url in ('https://example.org/', site.origin + '@example.org/', 'file:///path', 'http://localhost/'):
        assert _android.read(site, 'GET', url, {})[0] == 403
    assert _android.read(site, 'POST', site.origin + '/api/phone', {})[0] == 405
    site.online = True
    assert _android.read(site, 'GET', 'https://example.org/', {}) is None
    for target in ('/', '/api/phone?extra', 'https://example.org/api/phone', [], '//api/phone'):
        assert _android.write(site, target, '{}', False)[0] == 400
    site.request.assert_not_called()
