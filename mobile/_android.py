import asyncio


def watch(view, recover):
    from android.os import Build

    if Build.VERSION.SDK_INT >= 26:
        from ._renderer import BoardClient
        impl = view._impl
        impl.native.setWebViewClient(BoardClient(impl.client, recover))


async def authenticate(view, origin, cookie):
    from android.webkit import CookieManager, ValueCallback
    from java import dynamic_proxy

    impl = view._impl
    if not impl.SUPPORTS_ON_NAVIGATION_STARTING:
        raise RuntimeError('The navigation filter is missing.')
    settings = impl.native.getSettings()
    settings.setAllowFileAccess(False)
    settings.setAllowContentAccess(False)
    manager = CookieManager.getInstance()
    manager.setAcceptThirdPartyCookies(impl.native, False)
    loop = asyncio.get_running_loop()
    result = loop.create_future()

    class Stored(dynamic_proxy(ValueCallback)):
        def onReceiveValue(self, value):
            if not result.done():
                result.set_result(str(value).lower() == 'true')

    manager.setCookie(origin + '/', cookie, Stored())
    if not await result:
        raise RuntimeError('Cannot start a private session.')
