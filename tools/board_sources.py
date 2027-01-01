import json
import math
from pathlib import Path
import re
from threading import BoundedSemaphore, Lock
import time
from urllib.parse import urlsplit

import common
import feeds
import ground
import meteo
import opendata
from tools.board_gateway import response
from tools.board_reports import box


class Sources:
    routes = frozenset(('plans', 'geo', 'meteo', 'cams', 'cams/cam', 'opendata', 'quakes', 'export', 'download'))

    def __init__(self):
        Path(common.CACHE).mkdir(parents=True, exist_ok=True)
        self.weather = meteo.Meteo(common.CACHE, common.log, ssl_context=common.SSL_CTX)
        self.cameras = ground.Cams(common.CACHE, common.log, ssl_context=common.SSL_CTX)
        self.images = opendata.OpenData(common.CACHE, common.http_get, common.log)
        self.slots = BoundedSemaphore(3)
        self.lock = Lock()
        self.quakes = {}

    def earthquakes(self, name):
        if not re.fullmatch(r'(?:all|significant|1\.0|2\.5|4\.5)_(?:hour|day|week|month)', name):
            raise ValueError()
        with self.lock:
            now = time.monotonic()
            stamp, data = self.quakes.get(name, (-600, None))
            if now - stamp >= 300:
                url = 'https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/' + name + '.geojson'
                with common.http_open(url, timeout=20) as stream:
                    data = stream.read((12 << 20) + 1)
                if len(data) > 12 << 20 or json.loads(data)['type'] != 'FeatureCollection':
                    raise ValueError()
                if len(self.quakes) >= 4:
                    self.quakes.pop(next(iter(self.quakes)))
                self.quakes[name] = (now, data)
        return 200, data, 'application/geo+json'

    def image(self, route, args):
        collection, item = args['collection'], args['item']
        if collection not in feeds.PC_COLLECTIONS or not feeds.SAFE_ID.fullmatch(item) or item in ('.', '..'):
            raise ValueError()
        if route == 'download':
            asset = args['asset']
            if not feeds.SAFE_ID.fullmatch(asset) or asset in ('.', '..'):
                raise ValueError()
            url, _ = feeds.signed_asset(collection, item, asset)
            parts = urlsplit(url)
            if parts.scheme != 'https' or not (parts.hostname or '').endswith('.blob.core.windows.net'):
                raise ValueError()
            kind = 'application/octet-stream'
        else:
            viz = args.get('viz', '')
            if not re.fullmatch(r'[A-Za-z0-9_=&%+.,;:()*/|\-]{0,600}', viz):
                raise ValueError()
            size = max(256, min(4096, int(args.get('size', 2048))))
            url = f'{feeds.PC}/data/v1/item/preview.png?collection={collection}&item={item}&{viz}&max_size={size}'
            kind = 'image/png'
        with common.http_open(url, timeout=60) as stream:
            data = stream.read((32 << 20) + 1)
        if len(data) > 32 << 20:
            return response({'error': 'Select a smaller image.'}, 413)
        return 200, data, kind

    def get(self, route, args):
        if route not in self.routes:
            return response({}, 404)
        if not self.slots.acquire(False):
            return response({}, 503)
        try:
            if route == 'quakes':
                return self.earthquakes(args.get('feed', 'all_day'))
            if route == 'geo':
                return response(feeds.geo_times())
            if route == 'cams':
                data = self.cameras.catalogue()
            elif route == 'cams/cam':
                data = self.cameras.camera(args['id'])
            elif route == 'meteo':
                when = float(args['t']) / 1000 if args.get('t') else None
                if when is not None and not math.isfinite(when):
                    raise ValueError()
                data = self.weather.field(args['field'], when)
            elif route == 'opendata':
                sources = list(dict.fromkeys(args['src'].split(',')))
                if set(sources) - opendata.SOURCES.keys():
                    raise ValueError()
                return response(self.images.query(sources, box(args)))
            elif route == 'plans':
                now = time.time()
                start, end = float(args.get('start', now)), float(args.get('end', now + 604800))
                if not 0 <= start < end <= 4102444800:
                    raise ValueError()
                bounds = box(args)
                if 'lon' in args and 'lat' in args and 'bbox' not in args:
                    x, y = float(args['lon']), float(args['lat'])
                    if not -180 <= x <= 180 or not -90 <= y <= 90:
                        raise ValueError()
                    bounds = [x-.01, y-.01, x+.01, y+.01]
                return response(feeds.plans_geojson(args['mission'], start, end, bounds))
            else:
                return self.image(route, args)
            return 200, data, 'application/json'
        except (ValueError, KeyError, TypeError, OverflowError):
            return response({'error': 'Check the source and area.'}, 400)
        except (OSError, RuntimeError, meteo.MeteoError, ground.CamError):
            return response({'error': 'The source did not respond.'}, 503)
        finally:
            self.slots.release()
