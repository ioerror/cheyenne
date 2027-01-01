from contextlib import closing

import pytest

from sitrep import collector, series, store
from sitrep.indicators import Observations
from sitrep.regions import load_region
from test_sitrep_feeds import NOW, read_ripe, ripe_data


def test_routing_history(tmp_path):
    region = dict(load_region('jamaica'), bgp=True, layers=['internet'])
    source = next(s for s, _ in collector.adapters(region) if s['id'] == 'ripestat')
    with closing(store.connect(tmp_path / 'db')) as db:
        for i in range(2):
            rows = read_ripe(ripe_data(((10, 0, 4 + i), [(-576, -12)])))
            store.ingest(db, source, region, rows, NOW + i)
        assert not store.snapshot(db, region, [], NOW + 1).get('indicators')
        old = store.snapshot(db, region, [source], NOW)
        current = store.snapshot(db, region, [source], NOW + 1)
        ipv4, ipv6, networks = current['indicators']
        assert ipv4['step'] == 1800
        assert len(ipv4['points']) == 95
        assert ipv6['points'][-1][1:] == [0, 1]
        assert networks['points'][-1][1:] == [5, 2]
        assert old['indicators'][2]['points'][-1][1:] == [4, 1]
        store.review(db, current['events'][0]['id'], 'hidden', now=NOW + 2)
        assert len(store.snapshot(db, region, [source], NOW + 2)['indicators'][0]['points']) == 94
        with pytest.raises(ValueError):
            store.ingest(db, source, region, Observations([], [dict(rows.measurements[0], unit='MW')]), NOW + 3)
        assert store.check(db, 'ripestat')['success'] == NOW + 1
        assert len(series.history(db, 'ripestat', 'asns_ris')) == 94


def test_local_power_history(tmp_path):
    region = dict(load_region('jamaica'), layers=['power'], country='CU', timezone='America/Havana')
    assert not collector.adapters(region)
    region['power_history'] = True
    (source, collect), = collector.adapters(region)
    with closing(store.connect(tmp_path / 'db')) as db:
        calls = []

        def fetch(url):
            calls.append(url)
            return (b'date,forecast_peak_mw,max_outage_yesterday_mw\n'
                    b'2026-07-11,110,\n2026-07-12,0,92\n')

        items = collect(source, region, fetch, NOW)
        store.ingest(db, source, region, items, NOW)
        data = store.snapshot(db, region, [source], NOW)
        assert len(calls) == 1
        days = data['power_history']['rows']
        assert len(days) == 365 and days[-2]['difference'] == -18
        assert days[-1]['forecast'] == 0 and days[-1]['actual'] is None
        row = next(r for r in data['events'] if r['metric'] == 'peak_outage_mw')
        store.review(db, row['id'], 'hidden', now=NOW + 1)
        current = store.snapshot(db, region, [source], NOW + 1)
        assert current['power_history']['rows'][-2]['actual'] is None
        assert 'power_history' not in store.snapshot(db, region, [], NOW + 1)
