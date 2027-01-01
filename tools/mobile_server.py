from contextlib import closing
from http.client import HTTPConnection, HTTPException
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import socket
from socketserver import TCPServer
import tempfile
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
            if b'<html data-phone' not in data:
                data = data.replace(b'<html ', b'<html data-phone ', 1)
            data = data.replace(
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
            if history:
                self.server.initialize()
            logger = path != '/api/ais/areas' and getattr(board.AIS, 'logger', None)
            if not self.server.online and (not history or logger) and path != '/api/status':
                return self.reply(*self.server.saved_reports(self.path))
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
        self._gateway = None
        self._saved = None

    def saved_reports(self, path):
        from tools.board_gateway import BASE, BoardGateway
        from tools.board_reports import Reports

        with self.starting:
            if self._saved is None:
                reports = Reports(self.root, Path(common.WEB))
                self._saved = BoardGateway(self.root, reports=reports)
        status, data, kind = self._saved.get(BASE + path[1:])
        if status == 200:
            if path.partition('?')[0] == '/api/tle':
                if not json.loads(data)['sats']:
                    return 503, b'', 'text/plain'
            elif not self._saved.reports.cache:
                return 503, b'', 'text/plain'
        return status, data, kind

    @property
    def gateway(self):
        with self.starting:
            if self._gateway is None:
                from tools.board_gateway import BoardGateway
                from tools.workspace import Workspace

                state = Path(common.STATE).resolve()
                self.workspace = Workspace(self.root, state=state / 'workspace', database=state / 'data/sitrep',
                                           publish=lambda slug: mobile_regions.refresh(state, slug, collect=False),
                                           collect=self.collect if self.online else None)
                self._gateway = BoardGateway(self.root, workspace=self.workspace, native=True, assets=Path(common.WEB))
            return self._gateway

    def collect(self, slug):
        with self.updating:
            if not self.online or self.closed:
                raise ValueError('Enable live data first.')
            return mobile_regions.refresh(Path(common.STATE), slug)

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
            if self._gateway:
                with self.workspace.lock:
                    if self.online:
                        self.workspace.actions['collect'] = self.collect
                    else:
                        self.workspace.actions.pop('collect', None)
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
        if hasattr(self, 'thread'):
            self.shutdown()
            self.thread.join()
        self.server_close()


class UnixPhoneHandler(PhoneHandler):
    scheme = 'cheyenne'

    def cookie_name(self):
        return 'cheyenne_0'


class AndroidPhoneHandler(UnixPhoneHandler):
    scheme = 'http'

    def reply(self, status, data=b'', kind='text/plain'):
        if kind == 'text/html':
            data = data.replace(b'</head>', b'<script src="/js/android.js"></script></head>', 1)
        super().reply(status, data, kind)


class UnixPhoneServer(PhoneServer):
    address_family = getattr(socket, 'AF_UNIX', None)
    request_queue_size = 16
    max_response = 64 * 1024 * 1024

    def __init__(self, root, *, android=False):
        self.directory = tempfile.TemporaryDirectory(prefix='cy-')
        try:
            super().__init__(root)
        except Exception:
            self.directory.cleanup()
            raise
        self.RequestHandlerClass = AndroidPhoneHandler if android else UnixPhoneHandler
        self.host = '127.0.0.1:8642' if android else 'localhost'
        self.origin = self.RequestHandlerClass.scheme + '://' + self.host

    def server_bind(self):
        path = os.path.join(self.directory.name, 'app')
        self.server_name, self.server_port = 'localhost', 0
        self.server_address = path if len(os.fsencode(path)) < 104 else None
        if self.server_address:
            self.socket.bind(path)
            os.chmod(path, 0o600)

    def server_activate(self):
        if self.server_address:
            super().server_activate()

    def start(self):
        return super().start() if self.server_address else self

    def server_close(self):
        try:
            super().server_close()
        finally:
            self.directory.cleanup()

    def connect(self, client):
        client.auto_open = False
        if self.server_address:
            client.sock = socket.socket(socket.AF_UNIX)
            client.sock.settimeout(client.timeout)
            client.sock.connect(self.server_address)
        else:
            client.sock, peer = socket.socketpair(socket.AF_UNIX)
            client.sock.settimeout(client.timeout)
            self.process_request(peer, self.server_name)

    def request(self, method, url, headers, body):
        if self.closed:
            return 503, {}, b''
        if method not in ('GET', 'HEAD', 'POST'):
            return 405, {}, b''
        if not isinstance(url, str) or not url.startswith(self.origin + '/') or not re.fullmatch(r'[!-~]{1,16384}', url):
            return 403, {}, b''
        target = url[len(self.origin):]
        path = target.partition('?')[0]
        if ('\\' in target or '#' in target or '%' in path or '//' in path
                or any(part in ('.', '..') for part in path.split('/'))):
            return 400, {}, b''
        if body is None:
            body = b''
        if not isinstance(body, bytes) or (method != 'POST' and body) or not hasattr(headers, 'items'):
            return 400, {}, b''
        if len(body) >= 16384:
            return 413, {}, b''
        fields = {}
        for key, value in headers.items():
            if (not isinstance(key, str) or not isinstance(value, str) or key.lower() in fields
                    or not re.fullmatch('[a-zA-Z0-9-]{1,128}', key) or not re.fullmatch('[ -~]{0,8192}', value)):
                return 400, {}, b''
            fields[key.lower()] = value
        if (fields.keys() & {'transfer-encoding', 'expect', 'cookie', 'authorization', 'proxy-authorization'}
                or fields.get('content-length', str(len(body))) != str(len(body))):
            return 400, {}, b''
        if fields.get('host', self.host) != self.host:
            return 421, {}, b''
        if (fields.get('sec-fetch-site', 'none') not in ('none', 'same-origin')
                or fields.get('origin', '' if method == 'POST' else self.origin) != self.origin
                or 'referer' in fields and not fields['referer'].startswith(self.origin + '/')):
            return 403, {}, b''
        allowed = {'origin', 'sec-fetch-site', 'content-type', 'x-cheyenne-watch'}
        forwarded = {name: fields[name] for name in allowed if name in fields}
        forwarded['Cookie'] = self.cookie.partition(';')[0]
        try:
            with closing(HTTPConnection(self.host, timeout=90)) as client:
                self.connect(client)
                client.request(method, target, body if method == 'POST' else None, forwarded)
                with client.getresponse() as response:
                    if response.length is not None and response.length > self.max_response:
                        return 413, {}, b''
                    data = response.read(self.max_response + 1)
                    if len(data) > self.max_response:
                        return 413, {}, b''
                    return response.status, {key: value for key, value in response.getheaders()
                                             if key.lower() != 'set-cookie'}, data
        except (HTTPException, OSError):
            return 503, {}, b''
