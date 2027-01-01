import asyncio
from importlib import import_module
import os
from pathlib import Path
import sys
from threading import Lock


_lock = Lock()
_site = None


def use_socket(data):
    marker = data / 'board-unix'
    if marker.is_file():
        return True
    if any((data / name).exists() for name in ('world', 'profiles', 'data')):
        return False
    marker.touch(mode=0o600, exist_ok=False)
    return True


def start(data, cache, port=8642, *, platform=None):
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
    unix_socket = platform == 'android' or (platform == 'apple' and use_socket(data))
    world = mobile_regions.prepare(data)
    if unix_socket:
        return mobile_server.UnixPhoneServer(world, android=platform == 'android').start()
    return mobile_server.PhoneServer(world, port).start()


def attach(data, cache, platform=None):
    global _site
    with _lock:
        if _site is None:
            _site = start(data, cache, platform=platform)
        return _site


def stop(is_current):
    global _site
    with _lock:
        if _site is not None and is_current():
            _site.stop()
            _site = None


def permitted(origin, url):
    return url.startswith(origin + '/') and '\\' not in url and not any(ord(c) < 32 for c in url)


async def open_board(view, site, authenticate, flat=False):
    await asyncio.wait_for(authenticate(view, site.origin, site.cookie), timeout=10)
    view.url = site.origin + ('/dynamic/world/?simple' if flat else '/')


def main():
    import toga
    from toga.platform import current_platform

    class Cheyenne(toga.App):
        site = None

        def startup(self):
            options = {'size': (1100, 720)} if current_platform == 'macOS' else {}
            self.main_window = toga.MainWindow(title=self.formal_name, **options)
            self.main_window.content = toga.Label('Opening local maps...')
            self.main_window.show()

        async def on_running(self):
            await self.show_maps()

        def recover(self, native):
            if self is toga.App.app and self.main_window.content._impl.native == native:
                self.main_window.content = toga.Button('Open the flat map', on_press=self.retry)

        async def retry(self, widget):
            self.main_window.content = toga.Label('Opening local maps...')
            await self.show_maps(flat=True)

        async def show_maps(self, flat=False):
            try:
                adapter = 'apple' if current_platform in ('iOS', 'macOS') else current_platform.lower()
                platform = import_module('._' + adapter, __package__)
                self.site = await asyncio.to_thread(attach, self.paths.data, self.paths.cache, adapter)
                if self is not toga.App.app:
                    return
                if self.site.origin.startswith('cheyenne://'):
                    from ._apple_socket import BoardView
                    self.main_window.content = BoardView(self.site, self.navigate)
                    return
                view = toga.WebView(on_navigation_starting=self.navigate)
                if adapter == 'android':
                    platform.connect(view, self.site, self.recover)
                    view.url = self.site.origin + ('/dynamic/world/?simple' if flat else '/')
                else:
                    await open_board(view, self.site, platform.authenticate, flat)
                if self is toga.App.app:
                    self.main_window.content = view
            except Exception as error:
                await self.close_site()
                if self is toga.App.app:
                    message = f'Cannot open local maps.\n{type(error).__name__}\nRestart the app.'
                    if current_platform.lower() == 'android' and isinstance(error, NotImplementedError):
                        message = 'Update Android System WebView and restart the app.'
                    self.main_window.content = toga.Label(message)

        def navigate(self, widget, url, **kwargs):
            return self is toga.App.app and self.site is not None and permitted(self.site.origin, url)

        async def close_site(self):
            self.site = None
            await asyncio.to_thread(stop, lambda: self is toga.App.app)

        async def on_exit(self):
            await self.close_site()
            return True

    return Cheyenne()
