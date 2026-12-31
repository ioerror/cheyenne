from android.webkit import RenderProcessGoneDetail, WebResourceRequest, WebView, WebViewClient
from java import Override, jboolean, static_proxy


class BoardClient(static_proxy(WebViewClient)):
    def __init__(self, client, recover):
        super().__init__()
        self.client = client
        self.recover = recover

    @Override(jboolean, [WebView, WebResourceRequest])
    def shouldOverrideUrlLoading(self, view, request):
        return self.client.shouldOverrideUrlLoading(view, request)

    @Override(jboolean, [WebView, RenderProcessGoneDetail])
    def onRenderProcessGone(self, view, detail):
        self.recover(view)
        parent = view.getParent()
        if parent is not None:
            parent.removeView(view)
        view.destroy()
        return True
