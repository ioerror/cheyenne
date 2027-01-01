from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from threading import Lock
import time

import adsb
import ais
from tools.board_gateway import read_file


def iso(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat().replace('+00:00', 'Z')


def box(args):
    bounds = args.get('bbox') or args.get('view')
    if not bounds:
        return [-180, -90, 180, 90]
    w, s, e, n = map(float, bounds.split(','))
    if not all(map(math.isfinite, (w, s, e, n))) or not -90 <= s < n <= 90:
        raise ValueError()
    return [-180, s, 180, n] if e - w >= 360 else [adsb.wrap(w), s, adsb.wrap(e), n]


def collection(features, **meta):
    return dict(type='FeatureCollection', features=features, **meta)


def feature(row, **properties):
    return dict(type='Feature', geometry=row['geometry'], properties=properties)


def aircraft(row, now):
    lon, lat = row['geometry']['coordinates']
    record = dict(hex=row['identity'].split()[-1].lower(), lat=lat, lon=lon, t=row['time'],
                  flight=row.get('flight'), reg=row.get('registration'), type=row.get('model'),
                  op=row.get('operator'), cat=row.get('emitter'), trk=row.get('heading'),
                  alt=row.get('altitude_ft'), vr=row.get('vertical_fpm'), gs=row.get('speed_kt'),
                  flags=int(row.get('classification') == 'military'), ground=bool(row.get('ground')),
                  src=row.get('position_source'), desc=row.get('description'), feed=row.get('source'))
    heights = row.get('track_altitudes_ft', [])
    trail = [[t, y, x, heights[i] if i < len(heights) else None]
             for i, (t, x, y) in enumerate(row.get('track', []))]
    return dict(record, klass=adsb.klass(record), alert=adsb.alert(record), age=max(0, now-record['t']),
                trail=trail, now=now)


def aircraft_query(route, rows, args, now):
    if route == 'adsb/aircraft':
        return aircraft(rows['ICAO ' + args['hex'].upper()], now)
    if route == 'adsb/find':
        q = args['q'].strip().upper()
        if not 1 <= len(q) <= 64:
            raise ValueError()
        exact, near = [], []
        for row in rows.values():
            terms = [row['identity'].split()[-1], row.get('registration') or '', row.get('flight') or '']
            if any(q in field.upper() for field in terms):
                r = aircraft(row, now)
                (exact if q in terms else near).append(dict(adsb.compact(r), reg=r['reg'], op=r['op'], age=r['age']))
        return dict(query=q, tried=[q], results=exact[:50], similar=near[:20], noPosition=[], error=None)
    bounds = box(args)
    planes, lines = [], []
    for row in rows.values():
        if not adsb.in_box(*row['geometry']['coordinates'], bounds):
            continue
        r = aircraft(row, now)
        planes.append(adsb.compact(r))
        if args.get('trails') == '1' and len(r['trail']) > 1:
            lines.append(dict(x=r['hex'], k=r['klass'], p=[[p[2], p[1]] for p in r['trail']]))
    fresh = any(now-r['time'] < 300 for r in rows.values())
    meta = dict(status='RECEIVING' if fresh else 'STANDBY', mode='regional', feeds=[], tracked=len(rows),
                inView=len(planes), mil=sum(p['k'] == 0 for p in planes), alerts=sum(bool(p['e']) for p in planes),
                attribution=[dict(text=host, href='https://' + host + '/') for host in ('adsb.fi', 'adsb.lol')])
    return dict(meta=meta, ac=planes, trails=lines, now=now)


def ship(row, now):
    lon, lat = row['geometry']['coordinates']
    match = re.search(r'AIS type (\d+)', row.get('basis', ''))
    code = int(match[1]) if match else None
    age = max(0, now-row['time'])
    return dict(mmsi=int(row['identity'].split()[-1]), name=row.get('vessel_name'), lat=lat, lon=lon,
                t=row['time']*1000, age=age, type=code, category=ais.CATEGORIES[ais.category(code, None)],
                cog=row.get('heading'), sog=row.get('speed_kt'), sources=[dict(source=row.get('source'), ago=age)],
                track=[[t*1000, y, x, None] for t, x, y in row.get('track', [])])


def ship_query(route, rows, args, now):
    if route == 'ais/ship':
        return ship(rows['MMSI ' + args['mmsi']], now)
    if route == 'ais/areas':
        return dict(areas=[], points=0)
    if route == 'ais/coverage':
        cells = {}
        for r in rows.values():
            for t, x, y in r.get('track') or [[r['time'], *r['geometry']['coordinates']]]:
                key = math.floor(x*2)/2, math.floor(y*2)/2
                count, last = cells.get(key, (0, 0))
                cells[key] = count+1, max(t, last)
        features = []
        start = min((p[0] for r in rows.values() for p in r.get('track', [])), default=now)
        hours = max(1, (now-start)/3600)
        for (x, y), (count, last) in cells.items():
            ring = [[x,y], [x+.5,y], [x+.5,y+.5], [x,y+.5], [x,y]]
            features.append(feature({'geometry': dict(type='Polygon', coordinates=[ring])},
                                    r=round(count/hours, 1), ago=round((now-last)/3600, 1)))
        return collection(features, cell=.5, cells=len(cells), hours=hours)
    bounds = box(args)
    if route == 'ais/at':
        stamp = int(args['t'])
        win = min(3600, max(300, int(args.get('win', 1800))))
        ships = []
        for row in rows.values():
            points = [*row.get('track', []), [row['time'], *row['geometry']['coordinates']]]
            t, x, y = min(points, key=lambda p: abs(p[0]*1000-stamp))
            dt = abs(t-stamp/1000)
            if dt <= win and adsb.in_box(x, y, bounds):
                ships.append(dict(ship(row, now), lat=y, lon=x, t=t*1000, dt=dt, track=[], sog=None, cog=None))
        return dict(t=stamp, ships=ships, window=win, areas=[], recorded=False, live=False,
                    areaShips=0, heard=sum(s['dt'] <= 900 for s in ships))
    view = [r for r in rows.values() if adsb.in_box(*r['geometry']['coordinates'], bounds)]
    if args.get('meta'):
        fresh = any(now-r['time'] < 3600 for r in rows.values())
        return dict(status='RECEIVING' if fresh else 'STANDBY', ships=len(rows), inView=len(view), sources=[],
                    attribution=['Open Waters AIS', 'AISHub contributors'], rate=0, coverageHours=0, showMinutes=60)
    features = []
    for r in view:
        s = ship(r, now)
        speed = s['sog'] or 0
        features.append(feature(r, m=s['mmsi'], n=s['name'], k=ais.category(s['type'], None),
                                h=s['cog'] or 0, s=speed, mv=speed >= .8, a=s['age']//60))
    return collection(features)


class Reports:
    def __init__(self, root, assets):
        self.root, self.assets = root, assets
        self.lock = Lock()
        self.cache = {}
        self.catalog = (None, None)
        catalog = json.loads(read_file(assets, 'catalog.json'))
        self.rules = [(c['id'], re.compile('|'.join(c['match']))) for c in catalog['constellations']]

    def rows(self, root):
        with self.lock:
            cache = {}
            for folder in root.iterdir():
                if not re.fullmatch('[a-z][a-z0-9_-]{0,47}', folder.name) or folder.is_symlink():
                    continue
                try:
                    latest = json.loads(read_file(folder, 'data/latest.json', 16384))
                    name = latest['snapshot']
                    if not re.fullmatch(r'data/snapshots/[a-f0-9]{16}\.json', name):
                        continue
                    key = (folder.name, name)
                    if key in self.cache:
                        cache[key] = self.cache[key]
                        continue
                    data = read_file(folder, name)
                    if sha256(data).hexdigest()[:16] != Path(name).stem:
                        continue
                    doc = json.loads(data)
                    cache[key] = [r for r in doc['events'] + doc.get('ground', [])
                                  if r.get('metric') in ('transport', 'magnitude', 'fire_power')
                                  or r.get('category') == 'news']
                    for row in cache[key]:
                        if row.get('metric') == 'magnitude' and type(latest.get('generated')) is int:
                            row['snapshot_time'] = latest['generated'] * 1000
                except (KeyError, OSError, ValueError):
                    continue
            self.cache = cache
            return [r for items in cache.values() for r in items]

    def orbits(self, root):
        try:
            path = root / 'world-assets/active.txt'
            key = path.stat().st_ino, path.stat().st_mtime_ns
            if key == self.catalog[0]:
                stamp, result = self.catalog[1]
                return dict(result, stale=time.time()-stamp > 10800)
            rows = json.loads(read_file(root, 'world-assets/active.txt'))
        except FileNotFoundError:
            rows = []
        sats = []
        for row in rows:
            group = next((name for name, pattern in self.rules if pattern.search(row['name'])), None)
            if group:
                code = str(row['norad']).zfill(5)
                number = '0123456789ABCDEFGHJKLMNPQRSTUVWXYZ'.index(code[0])*10000 + int(code[1:])
                sats.append(dict(c=group, norad=number, name=row['name'], l1=row['l1'], l2=row['l2']))
        stamp = max((r.get('fetched', 0) for r in rows), default=0)
        result = dict(sats=sats, stale=time.time()-stamp > 10800, fetchedAt=iso(stamp) if stamp else None,
                      source='CelesTrak GP (active)')
        if rows:
            self.catalog = key, (stamp, result)
        return result

    def get(self, route, args):
        root = self.root() if callable(self.root) else self.root
        now = int(time.time())
        if route == 'status':
            return dict(ok=True, time=iso(now), cacheMB=None, tleAgeSec=None)
        if route == 'tle':
            return self.orbits(root)
        if route == 'nisar/status':
            return dict(configured=False, enabled=False, token=False)
        if route not in ('adsb', 'adsb/aircraft', 'adsb/find', 'ais', 'ais/areas', 'ais/ship', 'ais/at',
                         'ais/coverage', 'intel', 'quakes', 'firms'):
            raise FileNotFoundError()
        rows = self.rows(root)
        if route == 'intel':
            posts, channels = {}, {}
            for row in rows:
                if row.get('category') != 'news' or row['time'] < now-86400:
                    continue
                source = row['source']
                channels[source] = dict(name=source, title=source, group='Region')
                places = []
                if (row.get('geometry') or {}).get('type') == 'Point':
                    lon, lat = row['geometry']['coordinates']
                    places.append(dict(lon=lon, lat=lat, name=row.get('location') or row['title'],
                                       prec=row.get('precision')))
                k = source + '/' + str(row['id'])
                posts[k] = dict(k=k, cat='other', fresh=True, t=row['time']*1000, ch=source, id=row['id'], places=places,
                                title=row['title'], summary=row['title'], text=row['title'], url=row.get('url'))
            return dict(enabled=True, status=dict(extract='OK', pending=0), seq=now, posts=list(posts.values()),
                        channels=list(channels.values()), cutoff=(now-86400)*1000)
        if route in ('firms', 'quakes'):
            bounds = box(args)
            metric = 'fire_power' if route == 'firms' else 'magnitude'
            items = {r['id']: r for r in rows if r.get('metric') == metric
                     and adsb.in_box(*r['geometry']['coordinates'], bounds)}
            if route == 'quakes':
                generated = max((r['snapshot_time'] for r in items.values() if 'snapshot_time' in r), default=None)
                if 'feed' in args:
                    minimum, window = args['feed'].split('_')
                    hours = {'hour': 1, 'day': 24, 'week': 168, 'month': 720}[window]
                    threshold = {'all': -math.inf, '2.5': 2.5, '4.5': 4.5}[minimum]
                    items = {k: r for k, r in items.items() if r['time'] >= now - hours * 3600 and r['value'] >= threshold}
                return collection([dict(feature(r, mag=r['value'], place=r.get('location'), time=r['time']*1000,
                                                url=r.get('url'), type='earthquake'), id=r['id']) for r in items.values()],
                                  metadata=dict(generated=generated))
            window = args.get('win', '24h')
            hours = {'24h': 24, '48h': 48, '7d': 168}[window]
            items = {k: r for k, r in items.items() if r['time'] >= now - hours * 3600 and args.get('src') != 'modis'}
            if args.get('meta'):
                return dict(window=window, family='VIIRS', total=len(items), count=len(items), feeds=[],
                            truncated=False, newest=max((iso(r['time']) for r in items.values()), default=None))
            return collection([feature(r, f=r['value'], t=r['time']//60, sensor='VIIRS') for r in items.values()])
        air = route.startswith('adsb')
        category = 'aviation' if air else 'maritime'
        positions = {}
        for row in rows:
            if row.get('category') != category:
                continue
            key = row['identity']
            if key not in positions or row['time'] > positions[key]['time']:
                positions[key] = row
        return (aircraft_query if air else ship_query)(route, positions, args, now)
