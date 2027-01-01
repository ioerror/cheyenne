import csv
from datetime import date, datetime, timedelta
from io import StringIO
import math
from statistics import fmean
from zoneinfo import ZoneInfo

from .store import digest


FORECAST = 'forecast_peak_mw'
REPORTED = 'max_outage_yesterday_mw'
ACTUAL = 'peak_outage_mw'


def observations(body, now, timezone):
    today = datetime.fromtimestamp(now, ZoneInfo(timezone)).date()
    start = today - timedelta(days=364)
    rows = csv.DictReader(StringIO(body.decode('utf-8-sig'), newline=''), strict=True)
    fields = rows.fieldnames or []
    if len(set(fields)) != len(fields) or 'date' not in fields or not {FORECAST, REPORTED}.intersection(fields):
        raise ValueError('Check the electricity columns.')
    points = {}
    for row in rows:
        issue = date.fromisoformat(row['date'])
        if issue < start or issue > today:
            continue
        for column, metric in ((FORECAST, FORECAST), (REPORTED, ACTUAL)):
            if row.get(column) is None:
                continue
            day = issue
            if column == REPORTED:
                stamp = (row.get('max_outage_yesterday_time') or '').strip()
                day = date.fromisoformat(stamp[:10]) if stamp[4:5] == '-' else issue - timedelta(days=1)
            if not start <= day <= today:
                continue
            raw = row[column].strip()
            value = float(raw) if raw else None
            if value is not None and (value < 0 or not math.isfinite(value)):
                raise ValueError('Check the power in MW.')
            key = day, metric
            prior = points.get(key)
            if prior and (value is None or prior[1]['value'] is not None and issue < prior[0]):
                continue
            event = f'CU-{issue}-{column}'
            points[key] = issue, dict(id='une-' + digest(event.encode()), event=event, time=day.isoformat(), time_precision='day',
                                      metric=metric, unit='MW', value=value)
    return [points[key][1] for key in sorted(points)]


def compare(rows, now, timezone, days=7):
    if days not in (7, 30, 365):
        raise ValueError('Select 7, 30, or 365 days.')
    today = datetime.fromtimestamp(now, ZoneInfo(timezone)).date()
    daily = {}
    for offset in reversed(range(days)):
        label = (today - timedelta(days=offset)).isoformat()
        daily[label] = dict(date=label, forecast=None, actual=None, difference=None)
    for row in rows:
        if row['metric'] not in (FORECAST, ACTUAL) or row.get('location'):
            continue
        if row['unit'] != 'MW' or row['time_precision'] != 'day':
            raise ValueError('Use daily values in MW.')
        label = row['time']
        if isinstance(label, int):
            label = (date(1970, 1, 1) + timedelta(days=label // 86400)).isoformat()
        if label in daily:
            daily[label]['forecast' if row['metric'] == FORECAST else 'actual'] = row['value']
    errors = []
    for row in daily.values():
        if row['forecast'] is not None and row['actual'] is not None:
            row['difference'] = row['actual'] - row['forecast']
            errors.append(row['difference'])
    return dict(days=days, paired=len(errors), mean_difference=fmean(errors) if errors else None,
                mean_absolute_error=fmean(map(abs, errors)) if errors else None, rows=list(daily.values()))


def collect(source, region, fetch, now):
    from .indicators import Observations

    points = observations(fetch(source['_csv']), now, region['timezone'])
    if not points:
        raise ValueError('No dates in the last year.')
    zone = ZoneInfo(region['timezone'])
    today = datetime.fromtimestamp(now, zone).date()
    events = []
    for item in points:
        day = date.fromisoformat(item['time'])
        if (today - day).days >= 7 or item['value'] is None:
            continue
        forecast = item['metric'] == FORECAST
        label = 'Peak outage forecast' if forecast else 'Reported peak outage'
        stamp = int(datetime(day.year, day.month, day.day, tzinfo=zone).timestamp())
        events.append(dict(item, id=item['event'], time=stamp,
                           status='forecast' if forecast else 'reported', precision='national',
                           title=f"{label} for {day}. {item['value']:g} MW.", location=region['country']))
    return Observations(events, points)
