from datetime import datetime, timezone

from . import series


class Observations(list):
    def __init__(self, events, measurements):
        super().__init__(events)
        self.measurements = measurements


def _date(stamp, precision):
    text = datetime.fromtimestamp(stamp, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    return text[:{'year': 4, 'month': 7, 'day': 10}.get(precision)]


def add_history(db, report, sources, now):
    indicators = []
    for source in sources:
        key = source['id']
        if source.get('_power_history'):
            from .electricity import compare
            rows = series.history(db, key, limit=730, as_of=now)
            if rows:
                values = compare(rows, now, report['region']['timezone'], 365)
                report['power_history'] = dict(source=key, rows=values['rows'])
        for field, label in source.get('_metrics', {}).items():
            rows = series.history(db, key, field, as_of=now, limit=365)
            if not rows:
                continue
            precision = rows[-1]['time_precision']
            points = []
            previous = None
            for row in rows:
                if row['time_precision'] != precision or row['time'] > now:
                    continue
                step = source.get('_step')
                if step and previous and row['time'] - previous > step:
                    points.append([_date(previous + step, precision), None, 0])
                points.append([_date(row['time'], precision), row['value'], row['revision']])
                previous = row['time']
            if points:
                indicators.append(dict(source=key, label=label, unit=rows[-1]['unit'],
                                       precision=precision, step=step, points=points))
    if indicators:
        report['indicators'] = indicators
