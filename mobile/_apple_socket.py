import asyncio
from importlib import import_module

from rubicon.objc import CGRectMake, NSObject, ObjCClass, ObjCProtocol, objc_method, py_from_ns
import toga
from toga.platform import current_platform

from .app import permitted


platform = 'toga_iOS' if current_platform == 'iOS' else 'toga_cocoa'
webview = import_module(platform + '.widgets.webview')


class BoardRequests(NSObject, protocols=[ObjCProtocol('WKURLSchemeHandler')]):
    @objc_method
    def webView_startURLSchemeTask_(self, view, task) -> None:
        key = task.ptr.value
        self.pending[key] = self.loop.create_task(reply(self, view, task, key))

    @objc_method
    def webView_stopURLSchemeTask_(self, view, task) -> None:
        job = self.pending.pop(task.ptr.value, None)
        if job:
            job.cancel()


async def reply(handler, view, task, key):
    try:
        request = task.request
        headers = py_from_ns(request.allHTTPHeaderFields) or {}
        method = str(request.HTTPMethod)
        if method == 'POST':
            origin = handler.site.origin
            if not permitted(origin, str(view.URL)) or (
                    request.mainDocumentURL and not permitted(origin, str(request.mainDocumentURL))):
                raise ValueError('Check the page address.')
            if not any(key.lower() == 'origin' for key in headers):
                headers['Origin'] = origin
        body = request.HTTPBody
        if body is not None and body.length > 16383:
            raise ValueError('The request is too large.')
        url = str(request.URL.absoluteString).partition('#')[0]
        async with handler.slots:
            status, fields, data = await asyncio.to_thread(
                handler.site.request, method, url, headers, py_from_ns(body))
        response = ObjCClass('NSHTTPURLResponse').alloc().initWithURL_statusCode_HTTPVersion_headerFields_(
            request.URL, status, 'HTTP/1.1', fields)
        if key in handler.pending:
            task.didReceiveResponse_(response)
        if key in handler.pending and data:
            task.didReceiveData_(data)
        if key in handler.pending:
            task.didFinish()
    except Exception:
        if key in handler.pending:
            task.didFailWithError_(ObjCClass('NSError').errorWithDomain_code_userInfo_(
                'NSURLErrorDomain', -1011, None))
    finally:
        handler.pending.pop(key, None)


class BoardImpl(webview.WebView):
    def create(self):
        handler = BoardRequests.alloc().init()
        handler.loop = asyncio.get_running_loop()
        handler.site = self.interface.site
        handler.pending = {}
        handler.slots = asyncio.Semaphore(6)
        config = ObjCClass('WKWebViewConfiguration').alloc().init()
        config.setURLSchemeHandler_forURLScheme_(handler, 'cheyenne')
        self.handler = handler
        self.native = webview.TogaWebView.alloc().initWithFrame_configuration_(CGRectMake(0, 0, 1, 1), config)
        self.native.interface = self.interface
        self.native.impl = self
        self.native.navigationDelegate = self.native
        self.native.UIDelegate = self.native
        self.loaded_future = None
        self._allowed_url = None
        self.add_constraints()


class BoardView(toga.WebView):
    def __init__(self, site, navigate):
        self.site = site
        super().__init__(on_navigation_starting=navigate)
        self._impl.set_url(site.origin + '/')

    def _create(self):
        return BoardImpl(interface=self)
