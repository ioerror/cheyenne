import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import parse_qsl


BASE = '/dynamic/board/'
OPS = BASE + 'ops.json'
MIME = {'.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript',
        '.json': 'application/json', '.woff2': 'font/woff2', '.png': 'image/png',
        '.svg': 'image/svg+xml', '.woff': 'font/woff', '.pbf': 'application/octet-stream'}
PROVIDERS = ' '.join('https://' + host for host in (
    'planetarycomputer.microsoft.com', 'api.daac.asf.alaska.edu', 'api.open-meteo.com',
    'archive-api.open-meteo.com', 'gibs.earthdata.nasa.gov', 'nominatim.openstreetmap.org',
    'server.arcgisonline.com', 'view.eumetsat.int', 'tiles.openfreemap.org',
    'cwwp2.dot.ca.gov', 'wzmedia.dot.ca.gov', 's3-eu-west-1.amazonaws.com/jamcams.tfl.gov.uk/',
    'tdcctv.data.one.gov.hk', 'images.data.gov.sg', 'weathercam.digitraffic.fi'))


def policy(path):
    hosts = ' ' + PROVIDERS if path in (BASE + '?online', BASE + '?online=1', BASE + 'cam.html?online=1') else ''
    return ("default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; "
            "form-action 'self'; style-src 'self' 'unsafe-inline'; worker-src 'self' blob:; "
            "media-src 'self' blob:" + hosts + "; img-src 'self' data: blob:" + hosts + "; connect-src 'self' blob:" + hosts)


def read_file(root, name, limit=64 << 20):
    path = Path(root) / name
    if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_nlink != 1:
        raise FileNotFoundError()
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError()
    return data


def response(data, status=200):
    return status, json.dumps(data, allow_nan=False, separators=(',', ':')).encode('ascii'), MIME['.json']


def arguments(query):
    if len(query) > 4096:
        raise ValueError()
    pairs = parse_qsl(query, keep_blank_values=True, strict_parsing=True, max_num_fields=24) if query else []
    if len(dict(pairs)) != len(pairs) or any(k.lower() in ('user', 'password') for k, _ in pairs):
        raise ValueError()
    return dict(pairs)


class BoardGateway:
    def __init__(self, root, workspace=None, native=False, assets=None, reports=None, providers=None):
        self.root = root
        self.workspace = workspace
        self.assets = Path(assets or Path(__file__).resolve().parents[1] / 'web').resolve()
        self.native = native
        self.reports = reports
        self.providers = providers

    def asset(self, name):
        if name in ('', 'ops/'):
            name += 'index.html'
        if name not in ('index.html', 'catalog.json', 'cam.html') and not re.fullmatch(
                r'(?:js|css|vendor|ops)/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*', name):
            raise FileNotFoundError()
        kind = MIME[Path(name).suffix]
        data = read_file(self.assets, name)
        if kind == 'text/html':
            mode = b'data-phone' if self.native else b'data-hosted'
            data = data.replace(b'<html', b'<html ' + mode, 1)
        return 200, data, kind

    def get(self, url):
        path, _, query = url.partition('?')
        try:
            if path == OPS and self.workspace:
                return response(self.workspace.read(arguments(query)))
            if path.startswith(BASE + 'api/') and not self.native:
                route = path[len(BASE + 'api/'):]
                args = arguments(query)
                if args.pop('online', '') == '1' and self.providers and route in self.providers.routes:
                    return self.providers.get(route, args)
                if self.workspace and route in ('ais/areas', 'ais/at'):
                    result = self.workspace.read(dict(args, op=route.replace('/', '_')))
                    if route == 'ais/areas' or result.get('ships') or result.get('recorded'):
                        return response(result)
                if self.reports:
                    return response(self.reports.get(route, args))
                return response({}, 503)
            if path.startswith(BASE):
                return self.asset(path[len(BASE):])
            raise FileNotFoundError()
        except PermissionError:
            return response({}, 403)
        except (KeyError, FileNotFoundError, NotADirectoryError):
            return response({}, 404)
        except (TypeError, ValueError, OverflowError, RecursionError):
            return response({}, 400)
        except (OSError, sqlite3.Error):
            return response({}, 503)

    def post(self, url, body):
        if url != OPS or not self.workspace:
            return response({}, 404)
        if not isinstance(body, dict) or {'password', 'user'}.intersection(body):
            return response({}, 400)
        try:
            return response(self.workspace.change(body))
        except PermissionError:
            return response({}, 403)
        except (FileNotFoundError, NotADirectoryError):
            return response({}, 404)
        except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
            return response({}, 400)
        except (OSError, sqlite3.Error):
            return response({}, 503)
