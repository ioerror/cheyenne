from contextlib import closing
from datetime import datetime, timezone

import pytest

from sitrep import series, store


SAMPLE = dict(metric='demand', time='2024-02', unit='MW', value=0)


@pytest.fixture
def db(tmp_path):
    with closing(store.connect(tmp_path / 'region.db')) as connection:
        yield connection


def test_series_replay_and_restart(tmp_path):
    path = tmp_path / 'region.db'
    with closing(store.connect(path)) as db:
        assert series.history(db, 'test') == []
        items = [SAMPLE, dict(SAMPLE, time='2024-03', value=None)]
        assert series.record(db, 'test', items, 10) == 2
        assert series.record(db, 'test', items, 11) == 0
        assert series.record(db, 'test', [dict(SAMPLE, value=1.5)], 12) == 1
        assert series.record(db, 'test', items, 10) == 0
    with closing(store.connect(path)) as db:
        rows = series.history(db, 'test', 'demand')
        assert rows[0] == dict(SAMPLE, time=int(datetime(2024, 2, 1, tzinfo=timezone.utc).timestamp()),
                               source='test', location='', time_precision='month', value=1.5, revision=2, acquired=12)
        assert rows[1]['value'] is None and rows[1]['revision'] == 1
        assert series.history(db, 'test', limit=1) == rows[-1:]
        assert series.history(db, 'test', as_of=9) == []
        assert series.history(db, 'test', as_of=11)[0]['value'] == 0
        assert [r['value'] for r in series.history(db, 'test', revisions=True)] == [0, 1.5, None]


def test_distinct_series(db):
    pair = [dict(SAMPLE, time='2024'), dict(SAMPLE, time='2024-01-01', value=None)]
    series.record(db, 'a', pair + [dict(SAMPLE, time='2024-01-01', location='North', value=4)], 10)
    series.record(db, 'a', [dict(SAMPLE, metric='price', unit='USD', value=3)], 10)
    series.record(db, 'b', [dict(SAMPLE, time=0, unit='kW')], 10)
    demand = series.history(db, 'a', 'demand')
    assert len(demand) == 3 and len({row['time'] for row in demand}) == 1
    assert {row['time_precision'] for row in demand} == {'year', 'day'}
    assert next(row for row in demand if row['location'] == 'North')['value'] == 4
    assert series.history(db, 'a', 'price')[0]['unit'] == 'USD'
    assert series.history(db, 'b')[0]['time_precision'] == 'second'


def test_batch_rollback_and_hidden_observations(db):
    db.execute("INSERT INTO reviews VALUES('hidden-id', 1, 'hidden', NULL, 12)")
    series.record(db, 'test', [dict(SAMPLE, id='hidden-id')], 1)
    series.record(db, 'test', [dict(SAMPLE, id='hidden-id', value=4)], 2)
    assert series.history(db, 'test', revisions=True) == []
    with pytest.raises(ValueError, match='same unit'):
        series.record(db, 'test', [dict(SAMPLE, time='2024-04'), dict(SAMPLE, unit='kW')], 3)
    assert db.execute('SELECT count(*) FROM measurements').fetchone()[0] == 2
    db.rollback()
    assert series.history(db, 'test') == []


@pytest.mark.parametrize('bad', [
    {'time': '2024-02-30'}, {'time': '2024-5'}, {'time': 1.2}, {'time_precision': 'day'},
    {'value': True}, {'value': float('nan')}, {'value': float('inf')}, {'value': '5'},
    {'metric': 'bad/'}, {'unit': ''}, {'location': '\n'},
])
def test_bad_observation(db, bad):
    with pytest.raises(ValueError):
        series.record(db, 'test', [SAMPLE, dict(SAMPLE, **bad)], 10)
    assert series.history(db, 'test') == []


def test_ambiguous_values(db):
    with pytest.raises(ValueError):
        series.record(db, 'test', [SAMPLE, dict(SAMPLE, value=2)], 1)
    with pytest.raises(ValueError):
        series.record(db, 'test', [dict(time=0, metric='price', unit='EUR')], 1)
    assert not series.history(db, 'test')
