from hashlib import sha256
import json
import math
from pathlib import Path
import re
import time

from .regions import identifier
from .vessel_archive import database, encode


SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
  seq INTEGER PRIMARY KEY, created INTEGER NOT NULL, title TEXT NOT NULL, thread TEXT NOT NULL,
  digest TEXT NOT NULL UNIQUE, body BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS thread_order ON notes(thread, seq);
"""
FIELDS = ('id', 'status', 'source', 'time', 'title', 'metric', 'category', 'value', 'unit', 'identity',
          'registration', 'flight', 'vessel_name', 'classification', 'operator', 'role', 'flag', 'speed_kt',
          'altitude_ft', 'heading', 'missing_feed', 'precision')


def point(xy):
    if (not isinstance(xy, list) or len(xy) != 2 or
            not all(type(v) in (float, int) and math.isfinite(v) for v in xy) or
            abs(xy[0]) > 180 or abs(xy[1]) > 90):
        raise ValueError('Check the map point.')
    return xy


def evidence(root, ref):
    if not isinstance(ref, dict) or set(ref) != {'region', 'snapshot', 'id'}:
        raise ValueError('Select one published report.')
    region = identifier(ref['region'])
    snap = ref['snapshot']
    if (not isinstance(snap, str) or not re.fullmatch('[a-f0-9]{16}', snap)
            or not isinstance(ref['id'], str) or not 1 <= len(ref['id']) <= 160):
        raise ValueError('Check the snapshot and report.')
    path = Path(root).absolute() / region / 'data/snapshots' / (snap + '.json')
    if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 32 * 1024**2:
        raise ValueError('Check the published snapshot.')
    raw = path.read_bytes()
    if sha256(raw).hexdigest()[:16] != snap:
        raise ValueError('The snapshot changed.')
    data = json.loads(raw)
    for row in data['events']:
        if row.get('id') != ref['id'] or row.get('status') == 'hidden':
            continue
        result = {k: row[k] for k in FIELDS if k in row}
        coordinates = row.get('geometry') or {}
        if coordinates.get('type') == 'Point':
            result['point'] = point(coordinates['coordinates'])
        result['credits'] = [{k: s[k] for k in ('id', 'name', 'license') if k in s}
                             for s in data['sources'] if s['id'] in [row['source'], *row.get('feeds', [])]]
        return dict(ref, sha256=sha256(raw).hexdigest(), report=result)
    raise ValueError('Select a report in this snapshot.')


def _line(text, limit):
    if not isinstance(text, str) or not text.strip() or len(text) > limit or not text.isprintable():
        raise ValueError('Use a short line of text.')
    return text.strip()


def save(folder, root, change):
    if set(change) not in ({'title', 'note', 'point'}, {'title', 'note', 'reference'}):
        raise ValueError('Select one point or report.')
    title = _line(change['title'], 80)
    body = dict(title=title, note=_line(change['note'], 480))
    if 'reference' in change:
        body['evidence'] = evidence(root, change['reference'])
    else:
        body['point'] = point(change['point'])
    raw = encode(body)
    if len(raw) > 16384:
        raise ValueError('Select a smaller report.')
    token = sha256(raw).hexdigest()
    thread = sha256(title.encode()).hexdigest()
    with database(folder, 'cases.db', 128 * 1024**2) as db:
        db.executescript(SCHEMA)
        db.execute('INSERT OR IGNORE INTO notes(created,title,thread,digest,body) VALUES(?,?,?,?,?)',
                   (int(time.time()), title, thread, token, raw))
    return dict(case=thread, sha256=token)


def read(folder, args):
    if args.keys() - {'case', 'before'}:
        raise ValueError('Select a case.')
    cursor = int(args.get('before', 2**63 - 1))
    thread = args.get('case')
    if not 0 < cursor < 2**63 or (thread is not None and not re.fullmatch('[a-f0-9]{64}', thread)):
        raise ValueError('Check the case and page.')
    with database(folder, 'cases.db', 128 * 1024**2) as db:
        db.executescript(SCHEMA)
        if thread:
            rows = db.execute('SELECT seq,created,digest,body FROM notes WHERE thread=? AND seq<? '
                              'ORDER BY seq DESC LIMIT 51', (thread, cursor)).fetchall()
            items = [dict(created=when, sha256=token, entry=json.loads(body))
                     for _, when, token, body in rows[:50]]
        else:
            rows = db.execute('SELECT max(seq) AS newest,thread,title,count(*) FROM notes '
                              'GROUP BY thread,title HAVING newest<? ORDER BY newest DESC LIMIT 51',
                              (cursor,)).fetchall()
            items = [dict(case=key, title=title, count=count) for _, key, title, count in rows[:50]]
    return dict(items=items, next=rows[49][0] if len(rows) > 50 else None)
