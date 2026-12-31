import asyncio


async def authenticate(view, origin, cookie):
    from rubicon.objc import ObjCClass

    url = ObjCClass('NSURL').URLWithString_(origin + '/')
    cookies = ObjCClass('NSHTTPCookie').cookiesWithResponseHeaderFields_forURL_({'Set-Cookie': cookie}, url)
    if len(cookies) != 1 or not cookies[0].isHTTPOnly():
        raise RuntimeError('Cannot start a private session.')
    loop = asyncio.get_running_loop()
    result = loop.create_future()

    def stored() -> None:
        if not result.done():
            result.set_result(None)

    store = view._impl.native.configuration.websiteDataStore.httpCookieStore
    store.setCookie_completionHandler_(cookies[0], stored)
    await result
