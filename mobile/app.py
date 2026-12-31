import asyncio
from importlib import import_module
import os
from pathlib import Path
import sys


def start(data, cache, port=8642):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    data = Path(data).resolve()
    cache = Path(cache).resolve()
    for path in (data, cache):
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.environ.update(CHEYENNE_STATE=str(data), CHEYENNE_CACHE=str(cache))
    import common
    from tools import mobile_regions, mobile_server

    if Path(common.STATE) != data or Path(common.CACHE) != cache:
        raise RuntimeError('Restart the app to change storage.')
    world = mobile_regions.prepare(data)
    return mobile_server.PhoneServer(world, port).start()


def permitted(origin, url):
    return url.startswith(origin + '/') and '\\' not in url and not any(ord(c) < 32 for c in url)


async def open_board(view, site, authenticate):
    await asyncio.wait_for(authenticate(view, site.origin, site.cookie), timeout=10)
    view.url = site.origin + '/'


def main():
    import toga
    from toga.platform import current_platform

    class Cheyenne(toga.App):
        site = None

        def startup(self):
            self.main_window = toga.MainWindow(title=self.formal_name)
            self.main_window.content = toga.Label('Opening local maps...')
            self.main_window.show()

        async def on_running(self):
            try:
                platform = import_module('._' + current_platform.lower(), __package__)
                self.site = await asyncio.to_thread(start, self.paths.data, self.paths.cache)
                view = toga.WebView(on_navigation_starting=self.navigate)
                await open_board(view, self.site, platform.authenticate)
                self.main_window.content = view
            except Exception:
                await self.close_site()
                self.main_window.content = toga.Label('Cannot open the local maps. Restart the app.')

        def navigate(self, widget, url, **kwargs):
            return self.site is not None and permitted(self.site.origin, url)

        async def close_site(self):
            site, self.site = self.site, None
            if site is not None:
                await asyncio.to_thread(site.stop)

        async def on_exit(self):
            await self.close_site()
            return True

    return Cheyenne()
