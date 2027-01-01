from contextlib import closing
from datetime import datetime

import pytest

from sitrep import electricity, series, store


ZONE = 'America/Havana'
NOW = int(datetime.fromisoformat('2025-01-04T03:00:00+00:00').timestamp())
HEADER = b'date,forecast_peak_mw,max_outage_yesterday_mw,max_outage_yesterday_time\n'
DATA = HEADER + b'2025-01-01,10,,\n2025-01-02,0,8,18:00\n2025-01-03,,5,17:00\n2025-01-04,7,9,19:15\n'


def test_local_dates_zero_and_gaps():
    points = electricity.observations(DATA, NOW, ZONE)
    result = electricity.compare(points, NOW, ZONE)
    assert result['rows'][-3:] == [
        dict(date='2025-01-01', forecast=10, actual=8, difference=-2),
        dict(date='2025-01-02', forecast=0, actual=5, difference=5),
        dict(date='2025-01-03', forecast=None, actual=None, difference=None),
    ]
    assert len(result['rows']) == 7 and result['paired'] == 2
    assert result['mean_difference'] == 1.5 and result['mean_absolute_error'] == 3.5
    assert any(p['value'] is None for p in points)
    assert all(p['time'] < '2025-01-04' for p in points)


def test_partial_history_and_duplicates():
    body = HEADER + (b'2025-01-03,10,17,2025-01-01 08:15\n2025-01-02,8,19,10:30\n'
                     b'2025-01-03,10,,\n2024-01-04,50,45,\n2024-01-05,0,26,\n')
    points = electricity.observations(body, NOW, ZONE)
    assert len(points) == len({(p['time'], p['metric']) for p in points}) == 5
    year = electricity.compare(points, NOW, ZONE, 365)
    assert len(year['rows']) == 365 and year['rows'][0]['date'] == '2024-01-05'
    assert year['rows'][0]['forecast'] == 0 and year['rows'][-3]['actual'] == 17
    assert not year['paired'] and year['mean_difference'] is None and year['mean_absolute_error'] is None
    subset = electricity.observations(b'date,forecast_peak_mw\n2025-01-01,0\n', NOW, ZONE)
    assert len(subset) == 1 and subset[0]['value'] == 0


def test_revisions_and_hidden_events(tmp_path):
    with closing(store.connect(tmp_path / 'series.db')) as db:
        points = electricity.observations(DATA, NOW, ZONE)
        assert series.record(db, 'une', points, NOW) == len(points)
        assert series.record(db, 'une', points, NOW + 1) == 0
        before = electricity.compare(series.history(db, 'une'), NOW, ZONE, 30)
        assert before == electricity.compare(points, NOW, ZONE, 30)
        assert len(before['rows']) == 30
        updated = electricity.observations(DATA.replace(b',8,18:', b',11,18:'), NOW, ZONE)
        assert series.record(db, 'une', updated, NOW + 2) == 1
        assert electricity.compare(series.history(db, 'une', as_of=NOW), NOW, ZONE, 30) == before
        assert electricity.compare(series.history(db, 'une'), NOW, ZONE)['rows'][-3]['actual'] == 11
        key = 'une-' + store.digest(b'CU-2025-01-02-max_outage_yesterday_mw')
        db.execute("INSERT INTO reviews VALUES(?,1,'hidden',NULL,?)", (key, NOW + 3))
        assert electricity.compare(series.history(db, 'une'), NOW, ZONE)['rows'][-3]['actual'] is None


@pytest.mark.parametrize('bad', [
    b'date,unexpected\n', b'date,forecast_peak_mw,forecast_peak_mw\n',
    HEADER + b'2025-01-02,-1,2,\n', HEADER + b'2025-01-01,2,nan,\n',
])
def test_bad_input(bad):
    with pytest.raises(ValueError):
        electricity.observations(bad, NOW, ZONE)


def test_comparison_requires_matching_units_and_window():
    with pytest.raises(ValueError):
        electricity.compare([], NOW, ZONE, 90)
    with pytest.raises(ValueError):
        electricity.compare([dict(metric='peak_outage_mw', unit='kW')], NOW, ZONE)
