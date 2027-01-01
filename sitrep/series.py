from datetime import datetime, timezone
import math
import re

from .regions import identifier


LAST_SECOND = 253402300799


def _seconds(value):
    if type(value) is not int or not -62135596800 <= value <= LAST_SECOND:
        raise ValueError('Use a time in whole seconds.')
    return value


def _period(value, precision):
    if precision == 'date':
        precision = 'day'
    if isinstance(value, str):
        if not re.fullmatch(r'[0-9]{4}(?:-[0-9]{2}(?:-[0-9]{2})?)?', value):
            raise ValueError('Use a year, month, or day in ISO format.')
        parts = [int(n) for n in value.split('-')]
        actual = ('year', 'month', 'day')[len(parts) - 1]
        if precision is not None and precision != actual:
            raise ValueError('Match the date to its precision.')
        stamp = datetime(*(parts + [1] * (3 - len(parts))), tzinfo=timezone.utc)
        return int(stamp.timestamp()), actual
    if precision is None:
        precision = 'second'
    if precision not in ('year', 'month', 'day', 'hour', 'minute', 'second'):
        raise ValueError('Check the time precision.')
    return _seconds(value), precision


def record(db, source_id, items, now):
    identifier(source_id)
    _seconds(now)
    count = 0
    db.execute('SAVEPOINT series_batch')
    try:
        db.execute("""
            CREATE TABLE IF NOT EXISTS measurements (
                source TEXT, metric TEXT, time INTEGER, time_precision TEXT, location TEXT,
                revision INTEGER, acquired INTEGER NOT NULL, unit TEXT NOT NULL, value NUMERIC, event TEXT,
                PRIMARY KEY(source, metric, time, time_precision, location, revision)) WITHOUT ROWID
        """)
        db.execute('CREATE INDEX IF NOT EXISTS series_time ON measurements(source,time)')
        for item in items:
            metric = identifier(item.get('metric'))
            unit = item.get('unit')
            if not isinstance(unit, str) or not re.fullmatch(r'[A-Za-z0-9%$][A-Za-z0-9%$._ /-]{0,31}', unit):
                raise ValueError('Supply a unit for the series.')
            prior = db.execute('SELECT unit FROM measurements WHERE source=? AND metric=? LIMIT 1',
                               (source_id, metric)).fetchone()
            if prior and prior[0] != unit:
                raise ValueError('Use the same unit for each source and metric.')
            value = item.get('value')
            if 'value' not in item or (value is not None and (
                    type(value) not in (int, float) or abs(value) > 2**53 - 1 or not math.isfinite(value))):
                raise ValueError('Supply a finite number or null for a gap.')
            stamp, precision = _period(item.get('time'), item.get('time_precision'))
            location = item.get('location', '')
            if not isinstance(location, str) or len(location) > 120 or not location.isprintable():
                raise ValueError('Check the observation location.')
            key = source_id, metric, stamp, precision, location.strip()
            old = db.execute("""
                SELECT revision, acquired, value FROM measurements
                WHERE source=? AND metric=? AND time=? AND time_precision=? AND location=?
                ORDER BY revision DESC LIMIT 1
            """, key).fetchone()
            if old and (old[2] == value or old[1] > now):
                continue
            if old and old[1] == now:
                raise ValueError('Supply one value per observation in each update.')
            db.execute('INSERT INTO measurements VALUES(?,?,?,?,?,?,?,?,?,?)',
                       (*key, old[0] + 1 if old else 1, now, unit, value, item.get('id')))
            count += 1
    except BaseException:
        db.execute('ROLLBACK TO series_batch')
        raise
    finally:
        db.execute('RELEASE series_batch')
    return count


def history(db, source_id, metric=None, *, limit=365, as_of=None, revisions=False):
    if type(limit) is not int or not 1 <= limit <= 10000:
        raise ValueError('Select 1 to 10000 observations.')
    cutoff = LAST_SECOND if as_of is None else _seconds(as_of)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='measurements'").fetchone():
        return []
    rows = db.execute("""
        SELECT source, metric, time, time_precision, location, unit, value, acquired, revision
        FROM measurements m
        WHERE source=? AND (? IS NULL OR metric=?) AND acquired<=?
          AND NOT EXISTS (SELECT 1 FROM reviews WHERE id=m.event AND status='hidden')
          AND (? OR NOT EXISTS (
              SELECT 1 FROM measurements n WHERE n.source=m.source AND n.metric=m.metric AND n.time=m.time
              AND n.time_precision=m.time_precision AND n.location=m.location
              AND n.revision>m.revision AND n.acquired<=?))
        ORDER BY time DESC, metric DESC, time_precision DESC, location DESC, revision DESC LIMIT ?
    """, (identifier(source_id), metric, metric, cutoff, revisions, cutoff, limit))
    return [dict(row) for row in reversed(rows.fetchall())]
