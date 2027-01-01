from contextlib import contextmanager, closing
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sqlite3
import stat
import zlib

from .regions import identifier


FIELDS = ('id', 'identity', 'time', 'geometry', 'source', 'receiver', 'title', 'vessel_name', 'role',
          'flag', 'operator', 'classification', 'basis', 'speed_kt', 'heading', 'status', 'circling')
SCHEMA = """
CREATE TABLE IF NOT EXISTS ships (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, region TEXT NOT NULL, observed INTEGER NOT NULL,
  mmsi TEXT NOT NULL, name TEXT NOT NULL, flagged INTEGER NOT NULL,
  token BLOB NOT NULL, body BLOB NOT NULL, UNIQUE(region, observed, token)
);
CREATE INDEX IF NOT EXISTS ship_lookup ON ships(mmsi, observed);
CREATE INDEX IF NOT EXISTS ship_time ON ships(observed);
CREATE INDEX IF NOT EXISTS ship_region ON ships(region, observed);
"""
DAY = 86400
MAX_TIME = 253402300799


@contextmanager
def database(folder, name, size):
    root = Path(folder).absolute()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.resolve() != root:
        raise ValueError('Select a directory without links.')
    file = root / name
    for suffix in ('', '-journal', '-shm', '-wal'):
        p = root / (name + suffix)
        try:
            info = p.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
            raise ValueError('Use regular files without links.')
    if not file.exists():
        file.touch(mode=0o600, exist_ok=True)
    with closing(sqlite3.connect(file, timeout=3)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        pages = size // db.execute('PRAGMA page_size').fetchone()[0]
        db.execute('PRAGMA max_page_count=' + str(pages))
        with db:
            yield db


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('ascii')


def _rows(region, data, now):
    sources = {s['id']: s for s in data.get('sources', ()) if s.get('category') == 'maritime'}
    for event in data.get('events', ()):
        if (event.get('metric') != 'transport' or event.get('category') != 'maritime'
                or event.get('status') == 'hidden' or event.get('receiver') == 'aishub'
                or event.get('source') not in sources):
            continue
        match = re.fullmatch('MMSI ([1-9][0-9]{8})', event.get('identity', ''))
        stamp = event.get('time')
        point = event.get('geometry', {})
        xy = point.get('coordinates')
        if (not match or type(stamp) is not int or not max(0, now - 180 * DAY) <= stamp <= now
                or point.get('type') != 'Point' or not isinstance(xy, list) or len(xy) != 2
                or not all(type(v) in (float, int) and math.isfinite(v) for v in xy)
                or abs(xy[0]) > 180 or abs(xy[1]) > 90):
            continue
        entry = {k: event[k] for k in FIELDS if k in event}
        entry['geometry'] = dict(type='Point', coordinates=xy)
        entry.update(category='maritime', metric='transport', precision='point')
        source = sources[event['source']]
        entry['provider'] = {k: source[k] for k in ('name', 'license') if k in source}
        flags = []
        if event.get('classification') not in ('military', 'civilian'):
            flags.append('Unknown use')
        if event.get('circling'):
            flags.append('Loitering')
        entry['flags'] = flags
        body = encode(entry)
        if len(body) <= 4096:
            yield (region, stamp, match[1], str(entry.get('vessel_name', '')).upper(), bool(flags),
                   sha256(body).digest(), zlib.compress(body, 1))


def record(folder, region, data, now):
    region = identifier(region)
    rows = list(_rows(region, data, now))
    if not rows and not (Path(folder) / 'ships.db').exists():
        return
    with database(folder, 'ships.db', 1024**3) as db:
        db.executescript(SCHEMA)
        db.execute('DELETE FROM ships WHERE observed < ?', (now - 180 * DAY,))
        pages = db.execute('PRAGMA page_count').fetchone()[0] - db.execute('PRAGMA freelist_count').fetchone()[0]
        if pages > db.execute('PRAGMA max_page_count').fetchone()[0] * 0.9:
            db.execute('DELETE FROM ships WHERE seq IN (SELECT seq FROM ships ORDER BY observed LIMIT 50000)')
        db.executemany('INSERT OR IGNORE INTO ships(region,observed,mmsi,name,flagged,token,body) '
                       'VALUES (?,?,?,?,?,?,?)', rows)
        if db.execute('SELECT COUNT(*) FROM ships').fetchone()[0] > 750000:
            db.execute('DELETE FROM ships WHERE seq IN (SELECT seq FROM ships ORDER BY observed LIMIT 25000)')


def search(folder, args):
    if args.keys() - {'q', 'region', 'start', 'end', 'before', 'flags'} or args.get('flags', '0') not in ('0', '1'):
        raise ValueError('Check the ship query.')
    start, end = int(args.get('start', 0)), int(args.get('end', MAX_TIME))
    before = int(args.get('before', 2**63 - 1))
    q = args.get('q', '').strip().upper().removeprefix('MMSI ')
    if len(q) > 80 or not (0 <= start <= end <= MAX_TIME and 0 < before < 2**63):
        raise ValueError('Check the ship and times.')
    where = ['observed BETWEEN ? AND ?', 'seq < ?']
    values = [start, end, before]
    if q:
        if re.fullmatch(r'[1-9][0-9]{8}', q):
            where.append('mmsi = ?')
            values.append(q)
        else:
            where.append('(instr(name, ?) OR instr(mmsi, ?))')
            values.extend((q, q))
    if args.get('region'):
        where.append('region = ?')
        values.append(identifier(args['region']))
    if args.get('flags') == '1':
        where.append('flagged = 1')
    entries = []
    limit = 500
    with database(folder, 'ships.db', 1024**3) as db:
        db.executescript(SCHEMA)
        rows = db.execute('SELECT seq, region, body FROM ships WHERE ' + ' AND '.join(where) +
                          ' ORDER BY seq DESC LIMIT ?', (*values, limit + 1)).fetchall()
    for seq, region, body in rows[:limit]:
        entries.append(dict(json.loads(zlib.decompress(body)), region=region))
    return dict(records=entries, next=rows[limit - 1][0] if len(rows) > limit else None,
                sha256=sha256(encode(entries)).hexdigest())
