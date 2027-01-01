from android.webkit import WebResourceRequest, WebResourceResponse, WebView, WebViewClient
from java import Override, jboolean, static_proxy

from ._android import intercept


class BoardClient(static_proxy(WebViewClient)):
    def __init__(self, client, recover, site):
        super().__init__()
        self.client = client
        self.recover = recover
        self.site = site

    @Override(jboolean, [WebView, WebResourceRequest])
    def shouldOverrideUrlLoading(self, view, request):
        return self.client.shouldOverrideUrlLoading(view, request)

    @Override(WebResourceResponse, [WebView, WebResourceRequest])
    def shouldInterceptRequest(self, view, request):
        return intercept(self.site, request)

    @Override(jboolean, [WebView, 'android.webkit.RenderProcessGoneDetail'])
    def onRenderProcessGone(self, view, detail):
        self.recover(view)
        parent = view.getParent()
        if parent is not None:
            parent.removeView(view)
        view.destroy()
        return True
