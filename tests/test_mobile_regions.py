import json
import time

import pytest

import common
from sitrep import collector, flight_archive
from sitrep.regions import map_path
from tools import mobile_regions, run_world


@pytest.fixture
def phone(tmp_path, monkeypatch):
    monkeypatch.setattr(common, 'STATE', str(tmp_path))
    monkeypatch.setattr(common, 'CACHE', str(tmp_path / 'cache'))
    monkeypatch.setattr(collector, 'CACHE', common.CACHE)
    monkeypatch.setattr(run_world, 'ROOT', tmp_path / 'bundle')
    regions = run_world.ROOT / 'regions'
    regions.mkdir(parents=True)
    region = dict(id='sample', name='Sample', country='XX', timezone='UTC',
                  languages=['en'], bbox=[-1, -1, 1, 1], layers=['aviation'], feeds=[])
    (regions / 'sample.json').write_text(json.dumps(region))
    monkeypatch.setattr('urllib.request.OpenerDirector.open', lambda *a, **k: pytest.fail('Network request'))
    return tmp_path


def snapshot(world):
    region = world / 'sample'
    latest = json.loads((region / 'data/latest.json').read_bytes())
    return json.loads((region / latest['snapshot']).read_bytes())


def test_offline_start(phone):
    world = mobile_regions.prepare(phone)
    assert world == phone / 'world'
    assert 'href="./sample/"' in (world / 'index.html').read_text()
    assert snapshot(world)['events'] == []
    land = world / 'world-assets/land.geojson'
    assert json.loads(land.read_bytes())['coordinates'] == []
    geometry = dict(type='MultiPolygon', coordinates=[[[[0, 0], [1, 0], [0, 1], [0, 0]]]])
    collector.write_file(map_path('world'), json.dumps(geometry).encode())
    mobile_regions.prepare(phone)
    assert json.loads(land.read_bytes()) == geometry
    with pytest.raises(ValueError):
        mobile_regions.prepare(phone / 'other')
    for slug in ('../outside', 'unknown'):
        with pytest.raises(ValueError):
            mobile_regions.refresh(phone, slug)


def test_recover_empty_files_after_interrupt(phone):
    maps = run_world.ROOT / 'maps'
    maps.mkdir()
    land = b'{"type":"FeatureCollection","features":[]}'
    (maps / 'sample.geojson').write_bytes(land)
    world = mobile_regions.prepare(phone)
    profile = phone / 'profiles/sample.json'
    settings = profile.read_bytes()
    latest = world / 'sample/data/latest.json'
    for path in (profile, latest, map_path('sample')):
        path.write_bytes(b'')
    with pytest.raises(ValueError):
        list(run_world.profiles(profile.parent))
    mobile_regions.prepare(phone)
    assert profile.read_bytes() == settings
    assert map_path('sample').read_bytes() == land
    assert snapshot(world)['events'] == []
    profile.write_bytes(b'{')
    with pytest.raises(ValueError):
        mobile_regions.prepare(phone)
    assert profile.read_bytes() == b'{'


def test_refresh_and_reopen(phone, monkeypatch):
    now = 1700000000
    monkeypatch.setattr(time, 'time', lambda: now)
    calls = []

    def download(source, key):
        def fetch(url):
            calls.append((key, source['id']))
            item = dict(hex='aaaa01', flight='TEST555', lat=0.3, lon=lon, seen_pos=3, r='N123AB')
            return json.dumps(dict(now=now * 1000, ac=[item])).encode()
        return fetch

    monkeypatch.setattr(collector, 'downloader', download)
    world = mobile_regions.prepare(phone)
    assert not calls
    lon = 0.2
    assert mobile_regions.refresh(phone, 'sample') == world
    mobile_regions.refresh(phone, 'sample')
    assert sorted(calls) == [('sample', 'adsbfi'), ('sample', 'adsblol')]
    now += 60
    lon = 0.25
    mobile_regions.refresh(phone, 'sample')
    mobile_regions.prepare(phone)
    assert len(calls) == 3
    report, = snapshot(world)['events']
    assert report['track'] == [[now - 63, 0.2, 0.3], [now - 3, 0.25, 0.3]]
    rows = flight_archive.search(flight_archive.directory(), 'N123AB')['records']
    assert [row['time'] for row in rows] == [now - 3, now - 63]
