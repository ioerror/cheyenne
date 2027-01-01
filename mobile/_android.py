import asyncio
from http import HTTPStatus
import json


WRITES = frozenset(('/api/phone', '/api/adsb', '/api/ais', '/api/intel',
                    '/dynamic/flights/change.json', '/dynamic/flights/areas.json',
                    '/dynamic/flights/cases.json', '/dynamic/board/ops.json'))


def read(site, method, url, headers):
    if not url.startswith(site.origin + '/'):
        if site.online and url.startswith('https://'):
            return None
        return 403, {}, b''
    if method not in ('GET', 'HEAD'):
        return 405, {}, b''
    if url in (site.origin + '/dynamic', site.origin + '/dynamic/', site.origin + '/dynamic/world'):
        url = site.origin + '/dynamic/world/'
    return site.request(method, url, headers, None)


def intercept(site, request):
    from android.webkit import WebResourceResponse
    from java.io import ByteArrayInputStream
    from java.util import HashMap

    try:
        headers = {str(entry.getKey()): str(entry.getValue())
                   for entry in request.getRequestHeaders().entrySet().toArray()
                   if str(entry.getKey()).lower() != 'cookie'}
        response = read(site, str(request.getMethod()), str(request.getUrl()).partition('#')[0], headers)
        if response is None:
            return None
        status, fields, body = response
        if not 200 <= status < 600 or 300 <= status < 400:
            status, fields, body = 502, {}, b''
        reason = HTTPStatus(status).phrase
    except Exception:
        status, fields, body, reason = 503, {}, b'', 'Service Unavailable'
    mime = fields.get('Content-Type', 'text/plain').partition(';')[0]
    values = HashMap()
    for name, value in fields.items():
        values.put(name, value)
    encoding = 'utf-8' if mime.startswith('text/') or mime.endswith(('json', 'javascript')) else None
    return WebResourceResponse(mime, encoding, status, reason, values, ByteArrayInputStream(body))


def write(site, path, body, watch):
    if not isinstance(path, str) or path not in WRITES or not isinstance(body, str) or type(watch) is not bool:
        return 400, ''
    headers = {'Origin': site.origin, 'Content-Type': 'application/json'}
    if watch:
        headers['X-Cheyenne-Watch'] = '1'
    status, _, data = site.request('POST', site.origin + path, headers, body.encode('utf-8'))
    return status, data.decode('utf-8')


def connect(view, site, recover):
    from android.webkit import CookieManager, ServiceWorkerController
    from androidx.webkit import WebMessageCompat, WebViewCompat, WebViewFeature
    from java import dynamic_proxy
    from java.util import Collections
    from ._renderer import BoardClient

    impl = view._impl
    if not impl.SUPPORTS_ON_NAVIGATION_STARTING or not WebViewFeature.isFeatureSupported(
            WebViewFeature.WEB_MESSAGE_LISTENER):
        raise NotImplementedError('Update Android System WebView.')
    native = impl.native
    settings = native.getSettings()
    settings.setAllowFileAccess(False)
    settings.setAllowContentAccess(False)
    CookieManager.getInstance().setAcceptThirdPartyCookies(native, False)
    ServiceWorkerController.getInstance().getServiceWorkerWebSettings().setBlockNetworkLoads(True)
    loop = asyncio.get_running_loop()
    jobs = set()

    class Edits(dynamic_proxy(WebViewCompat.WebMessageListener)):
        def onPostMessage(self, sender, message, source, main, reply):
            if not main or site.closed or str(source) not in (site.origin, site.origin + '/'):
                return
            if message.getType() != WebMessageCompat.TYPE_STRING:
                return
            raw = message.getData()
            if not raw or len(raw) > 65536:
                return
            try:
                payload = json.loads(raw)
            except (ValueError, RecursionError):
                return
            if not isinstance(payload, list) or len(payload) != 4 or type(payload[0]) is not int:
                return
            seq, path, body, watch = payload
            if len(jobs) >= 8:
                reply.postMessage(json.dumps([seq, 429, '']))
                return

            async def submit():
                try:
                    status, data = await asyncio.to_thread(write, site, path, body, watch)
                except (OSError, ValueError):
                    status, data = 503, ''
                if not site.closed:
                    reply.postMessage(json.dumps([seq, status, data]))

            job = loop.create_task(submit())
            jobs.add(job)
            job.add_done_callback(jobs.discard)

    native.setWebViewClient(BoardClient(impl.client, recover, site))
    WebViewCompat.addWebMessageListener(native, 'cheyenneEdits', Collections.singleton(site.origin), Edits())
