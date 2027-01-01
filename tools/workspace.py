from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import stat
from threading import Event, Lock, Thread
import time
from typing import Callable, Optional, Union

from sitrep.products import _read
from sitrep.regions import identifier
from sitrep.store import TRANSPORT, digest, encode, review


Action = Callable[[str], object]
Root = Union[Path, Callable[[], Path]]


def _file(folder, name):
    if not isinstance(name, str) or not re.fullmatch(r'data/snapshots/[a-f0-9]{16}\.json', name):
        raise ValueError('Check the map file name.')
    path = folder / name
    if path.resolve(strict=True) != path:
        raise ValueError('Remove links from the map folder.')
    return path


def _snapshot(folder, name):
    path = _file(folder, name)
    body = _read(path, 64 * 1024 * 1024)
    if digest(body) != path.stem:
        raise ValueError('Check the map file contents.')
    return json.loads(body), len(body)


class Workspace:
    def __init__(self, root: Root, state: Optional[Path] = None, *, database: Optional[Path] = None,
                 publish: Optional[Action] = None, collect: Optional[Action] = None):
        self.root = root
        self.state = Path(state).absolute() if state is not None else None
        self.database = database
        self.actions = {'verify': self._verify}
        if publish:
            self.actions['publish'] = publish
        if collect:
            self.actions['collect'] = collect
        self.lock = Lock()
        self.jobs = []
        self.recordings = {}
        if self.state:
            if self.state.resolve() != self.state or self.state.is_relative_to(self._root()):
                raise ValueError('Use a private folder outside the map export.')
            self.state.mkdir(mode=0o700, parents=True, exist_ok=True)

            with closing(self._connect()) as db:
                db.execute('CREATE TABLE IF NOT EXISTS areas (region TEXT, name TEXT, bounds TEXT, '
                           'layers TEXT, PRIMARY KEY(region, name))')

                db.execute('CREATE TABLE IF NOT EXISTS exclusions (region TEXT PRIMARY KEY, ids TEXT)')
                db.execute('CREATE TABLE IF NOT EXISTS traffic (region TEXT, observed INTEGER, identity TEXT, '
                           'source TEXT, name TEXT, lon REAL, lat REAL, speed REAL, heading INTEGER, '
                           'PRIMARY KEY(region, observed, identity, source))')
                db.execute('CREATE INDEX IF NOT EXISTS by_observed ON traffic(observed)')
                with db:
                    db.execute('DELETE FROM traffic WHERE observed < ?', (int(time.time()) - 7 * 86400,))

    def _connect(self):
        path = self.state / 'workspace.db'
        for suffix in ('', '-journal', '-wal', '-shm'):
            file = path.with_name(path.name + suffix)
            if file.resolve() != file or (file.exists() and (not file.is_file() or file.stat().st_nlink != 1)):
                raise ValueError('Use a private workspace database.')
        if not path.exists():
            path.touch(mode=0o600, exist_ok=False)
        db = sqlite3.connect(path, timeout=3)
        db.execute('PRAGMA trusted_schema=OFF')
        return db

    def _root(self):
        path = self.root() if callable(self.root) else self.root
        return Path(path).resolve()

    def _regions(self):
        root = self._root()
        if not root.is_dir():
            return []
        return sorted(folder.name for folder in root.iterdir()
                      if re.fullmatch('[a-z0-9][a-z0-9_-]{0,62}', folder.name)
                      and not folder.is_symlink() and (folder / 'data/latest.json').is_file())[:256]

    def _latest(self, region):
        folder = self._root() / identifier(region)
        path = folder / 'data/latest.json'
        if path.resolve(strict=True) != path:
            raise ValueError('Remove links from the map folder.')
        return folder, json.loads(_read(path, 4096))

    def _data(self, region):
        folder, latest = self._latest(region)
        return _snapshot(folder, latest['snapshot'])[0]

    def _verify(self, region):
        folder, latest = self._latest(region)
        data, _ = _snapshot(folder, latest['snapshot'])
        frames = data.get('history', [])
        if len(frames) > 73:
            raise ValueError('Check the number of saved maps.')
        for frame in frames:
            _snapshot(folder, frame['snapshot'])
        return len(frames) + 1

    def _run(self, job):
        result = {}
        try:
            count = self.actions[job['task']](job['region'])
            if job['task'] == 'verify':
                result['checked'] = count
            status = 'done'
        except Exception:
            status = 'failed'
        with self.lock:
            job.update(status=status, finished=int(time.time()), **result)

    def _start(self, region, task):
        if not isinstance(task, str) or task not in self.actions:
            raise ValueError('Select an available task.')
        with self.lock:
            if self.jobs and self.jobs[0]['status'] == 'running':
                raise ValueError('Wait for the current task.')
            job = dict(task=task, region=region, started=int(time.time()), status='running')
            self.jobs.insert(0, job)
            del self.jobs[20:]
            Thread(target=self._run, args=(job,), daemon=True).start()
            return dict(job)

    def _cache(self, region):
        folder, latest = self._latest(region)
        data, size = _snapshot(folder, latest['snapshot'])
        files = [dict(snapshot=latest['snapshot'], time=latest['generated'], size=size)]
        for frame in reversed(data.get('history', [])[-73:]):
            try:
                info = _file(folder, frame['snapshot']).stat()
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError('Check the saved file.')
                files.append(dict(snapshot=frame['snapshot'], time=frame['time'], size=info.st_size))
            except (OSError, ValueError):
                files.append(dict(time=frame['time'], size=None))
        return dict(files=files, reports=len(data['events']), sources=len(data['sources']))

    def _areas(self, region):
        profile = self._data(region)['region']
        saved = []
        if self.state:
            with closing(self._connect()) as db:
                for name, bounds, layers in db.execute(
                        'SELECT name, bounds, layers FROM areas WHERE region=? ORDER BY name', (region,)):
                    saved.append(dict(name=name, bounds=json.loads(bounds), active=json.loads(layers)))
        return dict(bounds=profile['bbox'], active=profile['layers'], saved=saved, exclude=self._exclude(region))

    def _area(self, region, body):
        name = body['name']
        if not isinstance(name, str) or not name.strip() or len(name) > 60 or not name.isprintable():
            raise ValueError('Use a short name.')
        with closing(self._connect()) as db, db:
            if body['op'] == 'remove':
                db.execute('DELETE FROM areas WHERE region=? AND name=?', (region, name))
                return dict(removed=name)
            profile = self._data(region)['region']
            bounds, layers = body['bounds'], body['active']
            if (not isinstance(bounds, list) or len(bounds) != 4 or
                    any(type(v) not in (int, float) for v in bounds)):
                raise ValueError('Set four limits.')
            w, s, e, n = bounds
            west, south, east, north = profile['bbox']
            if not (west <= w < e <= east and max(-85, south) <= s < n <= min(85, north)
                    and e - w >= 0.00001 and n - s >= 0.00001):
                raise ValueError('Keep the area inside the region.')
            if (not isinstance(layers, list) or not layers or any(v not in profile['layers'] for v in layers)
                    or len(set(layers)) != len(layers)):
                raise ValueError('Select map layers.')
            db.execute('BEGIN IMMEDIATE')
            count, = db.execute('SELECT count(*) FROM areas WHERE region=? AND name<>?', (region, name)).fetchone()
            if count >= 48:
                raise ValueError('Keep up to 48 areas per region.')
            db.execute('REPLACE INTO areas VALUES(?,?,?,?)', (region, name, encode(bounds), encode(layers)))
            return dict(saved=name)

    def _reports_db(self, data):
        if not self.database or not self.state:
            return None
        name = identifier(data['region']['id'])
        path = Path(self.database).absolute() / (name + '.db')
        if path.resolve() == path and path.is_file() and path.stat().st_nlink == 1:
            db = sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, timeout=3)
            db.row_factory = sqlite3.Row
            return db
        return None

    def _reports(self, region, page):
        if not isinstance(page, str) or not re.fullmatch('[0-9]{1,4}', page):
            raise ValueError('Select a report page.')
        data = self._data(region)
        excluded = self._exclude(region)
        events = [r for r in data['events'] if r['category'] not in TRANSPORT and r.get('revision')
                  and r['source'] not in excluded]
        offset = 40 * int(page)
        keys = ('id', 'revision', 'time', 'title', 'source', 'status')
        reports = [{k: row[k] for k in keys} for row in events[offset:offset + 40]]
        db = self._reports_db(data)
        if db is not None:
            with closing(db):
                for row in reports:
                    saved = db.execute('SELECT status, title, reviewed FROM reviews WHERE id=? AND revision=?',
                                       (row['id'], row['revision'])).fetchone()
                    row['reviewed'] = saved['reviewed'] if saved else 0
                    if saved:
                        row['status'] = saved['status']
                        if saved['title']:
                            row['title'] = saved['title']
        return dict(reports=reports, editable=db is not None, page=int(page), count=len(events))

    def _review(self, region, body):
        data = self._data(region)
        key, version, status, title = (body[k] for k in ('id', 'revision', 'status', 'title'))
        if (type(version) is not int or type(body['reviewed']) is not int or
                not isinstance(title, str) or len(title) > 512 or not title.isprintable()
                or (title and status != 'corrected') or not any(
                    r['id'] == key and r.get('revision') == version and r['category'] not in TRANSPORT
                    for r in data['events'])):
            raise ValueError('Select a current report.')
        db = self._reports_db(data)
        if db is None:
            raise PermissionError('The reports are read-only.')
        with closing(db), db:
            db.execute('BEGIN IMMEDIATE')
            item = db.execute('SELECT e.revision, e.record, coalesce(r.reviewed, 0) AS reviewed FROM events e '
                              'LEFT JOIN reviews r ON e.id=r.id AND e.revision=r.revision WHERE e.id=?',
                              (key,)).fetchone()
            if (not item or item['revision'] != version or item['reviewed'] != body['reviewed']
                    or json.loads(item['record'])['category'] in TRANSPORT):
                raise ValueError('Refresh the reports before you edit.')
            review(db, key, status, title or None, now=max(int(time.time()), item['reviewed'] + 1))
        return dict(id=key, revision=version, status=status)

    def _sample(self, session, stop):
        data = self._data(session['region'])
        now = int(time.time())
        west, south, east, north = session['bounds']
        rows = []
        excluded = self._exclude(session['region'])
        for item in data['events']:
            if (item.get('metric') != 'transport' or item.get('category') not in TRANSPORT
                    or item.get('source') in excluded
                    or item.get('status') == 'hidden' or item.get('receiver') == 'aishub'
                    or item.get('stale') or not now - 7 * 86400 <= item['time'] <= now):
                continue
            identity = item.get('identity', '')
            if not re.fullmatch('ICAO [A-F0-9]{6}|MMSI [1-9][0-9]{8}', identity):
                continue
            lon, lat = item['geometry']['coordinates']
            if west <= lon <= east and south <= lat <= north:
                name = item.get('vessel_name') or item.get('registration') or item.get('flight') or ''
                rows.append((session['region'], item['time'], identity, item['source'], name[:80],
                             lon, lat, item.get('speed_kt'), item.get('heading')))
        if stop.is_set():
            return
        with closing(self._connect()) as db, db:
            db.execute('DELETE FROM traffic WHERE observed < ?', (now - 7 * 86400,))
            db.executemany('INSERT OR IGNORE INTO traffic VALUES(?,?,?,?,?,?,?,?,?)', rows[:10000])
            db.execute('DELETE FROM traffic WHERE rowid IN (SELECT rowid FROM traffic '
                       'ORDER BY observed DESC LIMIT -1 OFFSET 100000)')
        with self.lock:
            session.update(checked=now, status='recording')

    def _record(self, session, stop):
        while not stop.is_set() and time.time() < session['until']:
            try:
                self._sample(session, stop)
            except (OSError, sqlite3.Error, KeyError, ValueError, TypeError):
                with self.lock:
                    session['status'] = 'unavailable'
            stop.wait(min(60, max(0, session['until'] - time.time())))
        with self.lock:
            key = session['region']
            if self.recordings.get(key, (None,))[0] is session:
                self.recordings.pop(key)

    def _recording(self, region, body):
        minutes = body['minutes']
        if type(minutes) is not int or minutes not in (0, 15, 60):
            raise ValueError('Select a recording period.')
        if minutes:
            areas = self._areas(region)
            bounds = areas['bounds']
            if body['area'] != '':
                bounds = next((a['bounds'] for a in areas['saved'] if a['name'] == body['area']), None)
                if bounds is None:
                    raise ValueError('Select a saved area.')
        with self.lock:
            if not minutes:
                current = self.recordings.pop(region, None)
                if current:
                    current[1].set()
                return dict(stopped=region)
            if region in self.recordings or len(self.recordings) >= 3:
                raise ValueError('Stop an active recording first.')
            now = int(time.time())
            session = dict(region=region, bounds=bounds, name=body['area'] or region, started=now,
                           until=now + minutes * 60, status='starting')
            stop = Event()
            self.recordings[region] = (session, stop)
            Thread(target=self._record, args=(session, stop), daemon=True).start()
            return dict(session)

    def _traffic(self, region, page):
        if not isinstance(page, str) or not re.fullmatch('[0-9]{1,4}', page):
            raise ValueError('Select a report page.')
        areas = self._areas(region)
        with self.lock:
            session = dict(self.recordings.get(region, ({},))[0])
        if not self.state:
            return dict(session=session, saved=[], reports=[], count=0, page=0)
        with closing(self._connect()) as db:
            db.row_factory = sqlite3.Row
            sql = ' FROM traffic WHERE region=? AND observed>=?'
            args = (region, int(time.time()) - 7 * 86400)
            count, = db.execute('SELECT count(*)' + sql, args).fetchone()
            rows = db.execute('SELECT *' + sql + ' ORDER BY observed DESC, rowid DESC LIMIT 40 OFFSET ?',
                              (*args, int(page) * 40))
            return dict(session=session, saved=areas['saved'], reports=[dict(r) for r in rows],
                        count=count, page=int(page))

    def _ais_areas(self):
        with self.lock:
            sessions = [dict(s) for s, _ in self.recordings.values()]
        areas = []
        count = size = 0
        if self.state:
            with closing(self._connect()) as db:
                now = int(time.time())
                size = (self.state / 'workspace.db').stat().st_size
                count, = db.execute("SELECT count(*) FROM traffic WHERE identity LIKE 'MMSI %' AND observed>=?",
                                    (now - 7 * 86400,)).fetchone()
                for s in sessions:
                    w, south, e, n = s['bounds']
                    ships, = db.execute("SELECT count(DISTINCT identity) FROM traffic WHERE identity LIKE 'MMSI %' "
                                        "AND region=? AND observed>=? AND lon BETWEEN ? AND ? AND lat BETWEEN ? AND ?",
                                        (s['region'], now - 3600, w, e, south, n)).fetchone()
                    areas.append(dict(id=s['region'], name=s['name'], w=w, s=south, e=e, n=n,
                                      created=s['started'] * 1000, shipsHour=ships))
        return dict(areas=areas, points=count, bytes=size, retainDays=7, receiving=any(a['shipsHour'] for a in areas))

    def _ais_at(self, params):
        w, s, e, n = map(float, params['bbox'].split(','))
        stamp = int(params['t']) / 1000
        win = min(3600, max(300, int(params.get('win', 1800))))
        if not (-180 <= w < e <= 180 and -90 <= s < n <= 90 and 0 <= stamp <= 253402300799):
            raise ValueError('Check the area and time.')
        ships = {}
        if self.state:
            with closing(self._connect()) as db:
                rows = db.execute("SELECT identity, observed, name, lat, lon, speed, heading FROM traffic "
                                  "WHERE identity LIKE 'MMSI %' AND observed BETWEEN ? AND ? "
                                  "AND lon BETWEEN ? AND ? AND lat BETWEEN ? AND ? ORDER BY abs(observed-?) LIMIT 10000",
                                  (max(time.time() - 7 * 86400, stamp - win), stamp + win, w, e, s, n, stamp))
                for identity, at, name, lat, lon, speed, heading in rows:
                    if identity not in ships:
                        ships[identity] = dict(mmsi=int(identity[5:]), lat=lat, lon=lon, dt=round(abs(at - stamp)),
                                               name=name, sog=speed, cog=heading, how='nearest report', category='Other')
                        if len(ships) == 2000:
                            break
        return dict(t=round(stamp * 1000), ships=list(ships.values()), areas=[], recorded=bool(ships),
                    live=False, areaShips=len(ships), heard=sum(r['dt'] <= 900 for r in ships.values()), window=win)

    def _exclude(self, region):
        if not self.state:
            return []
        with closing(self._connect()) as db:
            row = db.execute('SELECT ids FROM exclusions WHERE region=?', (region,)).fetchone()
        return json.loads(row[0]) if row else []

    def _sources(self, region):
        data = self._data(region)
        keys = ('id', 'name', 'category', 'interval', 'checked', 'count', 'success', 'license')
        rows = []
        for source in data['sources']:
            row = {k: source[k] for k in keys if k in source}
            row['failed'] = bool(source.get('error'))
            rows.append(row)
        profile = data['region']
        return dict(bounds=profile['bbox'], active=profile['layers'], exclude=self._exclude(region), sources=rows)

    def _select(self, region, body):
        available = {s['id'] for s in self._data(region)['sources']}
        exclude = body['exclude']
        if (not isinstance(exclude, list) or not all(identifier(key) in available for key in exclude)
                or len(exclude) != len(set(exclude)) or len(encode(exclude)) > 1100):
            raise ValueError('Select sources in this region.')
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            saved = db.execute('SELECT ids FROM exclusions WHERE region=?', (region,)).fetchone()
            if body['previous'] != (json.loads(saved[0]) if saved else []):
                raise ValueError('Refresh the source list.')
            db.execute('REPLACE INTO exclusions VALUES(?,?)', (region, encode(sorted(exclude))))
        return dict(exclude=exclude)

    def read(self, params: dict) -> dict:
        if set(params) == {'op', 'region'} and params['op'] == 'sources':
            return self._sources(params['region'])
        if params == {'op': 'ais_areas'}:
            return self._ais_areas()
        if params.get('op') == 'ais_at' and set(params) in ({'op', 't', 'bbox'}, {'op', 't', 'bbox', 'win'}):
            return self._ais_at(params)
        if params.get('op') == 'traffic' and set(params) in ({'op', 'region'}, {'op', 'region', 'page'}):
            return self._traffic(params['region'], params.get('page', '0'))
        if params.get('op') == 'reports' and set(params) in ({'op', 'region'}, {'op', 'region', 'page'}):
            return self._reports(params['region'], params.get('page', '0'))
        if set(params) == {'op', 'region'} and params['op'] == 'areas':
            return self._areas(params['region'])
        if set(params) == {'op', 'region'} and params['op'] == 'cache':
            return self._cache(params['region'])
        if params.get('op', 'summary') != 'summary' or set(params) - {'op', 'region'}:
            raise ValueError('Select a workspace view.')
        regions = self._regions()
        with self.lock:
            return dict(regions=regions, writable=self.state is not None, actions=list(self.actions),
                        jobs=[dict(job) for job in self.jobs])

    def change(self, body: dict) -> dict:
        if self.state is None:
            raise PermissionError('This workspace is read-only.')
        region = identifier(body.get('region'))
        if region not in self._regions():
            raise ValueError('Select a published region.')
        if body.get('op') == 'start' and set(body) == {'op', 'region', 'task'}:
            return self._start(region, body['task'])
        if (body.get('op') == 'area' and set(body) == {'op', 'region', 'name', 'bounds', 'active'}
                or body.get('op') == 'remove' and set(body) == {'op', 'region', 'name'}):
            return self._area(region, body)
        if body.get('op') == 'review' and set(body) == {
                'op', 'region', 'id', 'revision', 'reviewed', 'status', 'title'}:
            return self._review(region, body)
        if body.get('op') == 'record' and set(body) == {'op', 'region', 'minutes', 'area'}:
            return self._recording(region, body)
        if body.get('op') == 'select' and set(body) == {'op', 'region', 'exclude', 'previous'}:
            return self._select(region, body)
        raise ValueError('Select a workspace action.')
