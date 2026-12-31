from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import secrets
from socketserver import TCPServer
import threading

import common
import server as board
from tools import mobile_regions, serve_world as world


class PhoneHandler(world.Reader, board.Handler):
    scheme = 'http'
    protocol_version = 'HTTP/1.0'
    script_nonce = ''

    def refused(self, write=False):
        headers = self.headers.get_all
        if headers('Host', []) != [self.server.host]:
            return 421, 'Wrong host.'
        origin = headers('Origin', [])
        if (write or origin) and origin != [self.server.origin]:
            return 403, 'Wrong origin.'
        if headers('Sec-Fetch-Site', []) not in ([], ['none'], ['same-origin']):
            return 403, 'Wrong site.'
        cookies = headers('Cookie', [])
        jar = SimpleCookie()
        if len(cookies) == 1:
            try:
                jar.load(cookies[0])
            except CookieError:
                return 403, 'Invalid session.'
        key = self.cookie_name()
        if key not in jar or not secrets.compare_digest(jar[key].value.encode(), self.server.secret.encode()):
            return 403, 'Invalid session.'

    def parse_request(self):
        if not BaseHTTPRequestHandler.parse_request(self):
            return False
        write = self.command == 'POST'
        denied = self.refused(write)
        if denied:
            self.reply(denied[0])
            return False
        if write:
            if (len(self.headers.get_all('Content-Length', [])) != 1
                    or self.headers.get_all('Content-Type') != ['application/json']
                    or 'Transfer-Encoding' in self.headers or 'Expect' in self.headers):
                self.reply(400)
                return False
            if self.path.startswith('/dynamic/') or self.path == '/api/phone':
                self.read_body()
        return True

    def can_edit(self, change):
        return 'user' not in change and 'password' not in change

    def end_headers(self):
        remote = ' https:' if self.server.online else ''
        nonce = " 'nonce-" + self.script_nonce + "'" if self.script_nonce else ""
        self.send_header('Content-Security-Policy',
                         "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; "
                         "form-action 'self'; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
                         "script-src 'self'" + nonce + "; media-src 'self' blob:" + remote +
                         "; img-src 'self' data: blob:" + remote + "; connect-src 'self' blob:" + remote)
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        BaseHTTPRequestHandler.end_headers(self)

    def reply(self, status, data=b'', kind='text/plain'):
        if kind == 'text/html':
            data = data.replace(b'<html ', b'<html data-phone ', 1).replace(
                b'</body>', b'<script type="module" src="/js/phone.js"></script></body>', 1)
        self.send_response_only(status)
        if status == 303:
            self.send_header('Location', world.WORLD)
        self.send_header('Cache-Control', 'private, no-store')
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(data)

    def do_GET(self):
        path = self.path.partition('?')[0]
        if path.startswith('/dynamic/'):
            return world.Reader.do_GET(self)
        if path == '/api/phone':
            return self.reply(200, world.encode({'online': self.server.online}).encode(), 'application/json')
        if path.startswith('/api/'):
            if self.command == 'HEAD':
                return self.reply(405)
            history = path in ('/api/ais/at', '/api/ais/areas', '/api/ais/ship')
            if not self.server.online and not history and path != '/api/status':
                return self.reply(503)
            if history:
                self.server.initialize()
            return board.Handler.do_GET(self)
        parts = path.lstrip('/').split('/') if path != '/' else ['index.html']
        if any(not item or item.startswith('.') or '\\' in item for item in parts):
            return self.reply(404)
        try:
            data = world.load(common.WEB, parts)
        except (OSError, ValueError):
            return self.reply(404)
        if parts == ['cam.html']:
            self.script_nonce = secrets.token_urlsafe(24)
            data = data.replace(b'<script type="module"', b'<script nonce="' + self.script_nonce.encode() + b'" type="module"')
        kind = world.TYPES.get(Path(parts[-1]).suffix) or mimetypes.guess_type(parts[-1])[0]
        self.reply(200, data, kind or 'application/octet-stream')

    do_HEAD = do_GET

    def do_POST(self):
        if self.path.startswith('/dynamic/'):
            return world.Reader.do_POST(self)
        if self.path != '/api/phone':
            if not self.server.online:
                return self.reply(503)
            return board.Handler.do_POST(self)
        if not self.body or len(self.body) > 256:
            return self.reply(400)
        if not self.server.updating.acquire(blocking=False):
            return self.reply(409)
        try:
            change = json.loads(self.body, object_pairs_hook=world.unique_fields)
            if not isinstance(change, dict):
                return self.reply(400)
            if change.keys() == {'online'} and isinstance(change['online'], bool):
                self.server.set_online(change['online'])
            elif change.keys() == {'region'} and self.server.online:
                slug = self.area(change)
                mobile_regions.refresh(Path(common.STATE), slug)
            else:
                return self.reply(400)
            self.send_json({'online': self.server.online})
        except (ValueError, KeyError, TypeError, FileNotFoundError):
            self.reply(400)
        except OSError:
            self.reply(503)
        finally:
            self.server.updating.release()


class PhoneServer(world.Server):
    def server_bind(self):
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def __init__(self, root, port=8642):
        super().__init__(('127.0.0.1', port), None, root, {}, flights=True)
        self.RequestHandlerClass = PhoneHandler
        self.host = '127.0.0.1:%d' % self.server_port
        self.origin = 'http://' + self.host
        self.secret = secrets.token_urlsafe(32)
        self.online = False
        self.updating = threading.Lock()
        self.starting = threading.Lock()
        self.closed = False

    @property
    def cookie(self):
        return 'cheyenne_%d=%s; Path=/; HttpOnly; SameSite=Strict' % (self.server_port, self.secret)

    def initialize(self):
        with self.starting:
            if board.AIS is None:
                board.initialize('127.0.0.1', 256, 0, False, mobile=True)

    def set_online(self, enabled):
        if enabled:
            self.initialize()
        with self.starting:
            self.online = enabled and not self.closed
            if board.AIS is not None:
                board.AIS.pause(not self.online)
                if not self.online:
                    board.ADSB.stop()
                    board.INTEL.client_seen = 0

    def process_request_thread(self, request, address):
        try:
            request.settimeout(12)
            ThreadingHTTPServer.process_request_thread(self, request, address)
        finally:
            self.slots.release()

    def start(self):
        self.thread = threading.Thread(target=self.serve_forever, args=(0.1,), daemon=True)
        self.thread.start()
        return self

    def stop(self):
        self.closed = True
        self.secret = secrets.token_urlsafe(32)
        self.set_online(False)
        self.shutdown()
        self.thread.join()
        self.server_close()
