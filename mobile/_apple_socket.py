import asyncio
from importlib import import_module

from rubicon.objc import CGRectMake, NSObject, ObjCClass, ObjCProtocol, objc_method, py_from_ns
import toga
from toga.platform import current_platform


platform = 'toga_iOS' if current_platform == 'iOS' else 'toga_cocoa'
webview = import_module(platform + '.widgets.webview')


class BoardRequests(NSObject, protocols=[ObjCProtocol('WKURLSchemeHandler')]):
    @objc_method
    def webView_startURLSchemeTask_(self, view, task) -> None:
        key = task.ptr.value
        self.pending[key] = self.loop.create_task(self.reply(task, key))

    @objc_method
    def webView_stopURLSchemeTask_(self, view, task) -> None:
        job = self.pending.pop(task.ptr.value, None)
        if job:
            job.cancel()

    async def reply(self, task, key):
        try:
            request = task.request
            headers = py_from_ns(request.allHTTPHeaderFields) or {}
            body = py_from_ns(request.HTTPBody) or b''
            status, fields, data = await asyncio.to_thread(
                self.site.request, str(request.HTTPMethod), str(request.URL.absoluteString), headers, body)
            response = ObjCClass('NSHTTPURLResponse').alloc().initWithURL_statusCode_HTTPVersion_headerFields_(
                request.URL, status, 'HTTP/1.1', fields)
            if key in self.pending:
                task.didReceiveResponse_(response)
            if key in self.pending and data:
                task.didReceiveData_(data)
            if key in self.pending:
                task.didFinish()
        except Exception:
            if key in self.pending:
                task.didFailWithError_(ObjCClass('NSError').errorWithDomain_code_userInfo_(
                    'NSURLErrorDomain', -1011, None))
        finally:
            self.pending.pop(key, None)


class BoardImpl(webview.WebView):
    def create(self):
        handler = BoardRequests.alloc().init()
        handler.loop = asyncio.get_running_loop()
        handler.site = self.interface.site
        handler.pending = {}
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
