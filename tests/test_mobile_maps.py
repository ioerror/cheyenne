from hashlib import sha256
import json
from zipfile import ZipFile

import pytest

import common
from sitrep.regions import map_path
from tools import mobile_maps, mobile_regions, run_world


def stage(root):
    package = root / 'build/mobile/src/cheyenne_phone'
    profiles = package / 'regions'
    profiles.mkdir(parents=True)
    sample = dict(id='sample', name='Sample', country='XX', timezone='UTC',
                  languages=['en'], bbox=[-1, -1, 1, 1], layers=['aviation'], feeds=[])
    (profiles / 'sample.json').write_text(json.dumps(sample))
    return package


def test_require_pinned_land(tmp_path):
    package = stage(tmp_path)
    land = tmp_path / mobile_maps.LAND
    land.write_bytes(b'other data')
    with pytest.raises(ValueError, match='archive'):
        mobile_maps.build(land, tmp_path)
    assert not (package / 'maps').exists()


def test_repeat_build_and_open_without_network(tmp_path, monkeypatch):
    shapefile = pytest.importorskip('shapefile')
    pytest.importorskip('shapely', minversion='2')
    land = tmp_path / mobile_maps.LAND
    with shapefile.Writer(str(land.with_suffix(''))) as writer:
        writer.field('name', 'C')
        writer.poly([[[-2, -2], [-2, 1], [1, 1], [1, -2], [-2, -2]]])
        writer.record('Omit this metadata')
    with ZipFile(land, 'w') as archive:
        for ext in ('.shp', '.shx', '.dbf'):
            file = land.with_suffix(ext)
            archive.write(file, file.name)
    monkeypatch.setitem(run_world.GEOGRAPHY, land.name, sha256(land.read_bytes()).hexdigest())
    monkeypatch.setenv('SOURCE_DATE_EPOCH', '1700000000')
    monkeypatch.setattr('urllib.request.OpenerDirector.open', lambda *a, **k: pytest.fail('Network request'))
    builds = []
    for folder in (tmp_path / 'one', tmp_path / 'two'):
        package = stage(folder)
        maps = mobile_maps.build(land, folder)
        assert all(p.stat().st_mtime == 1700000000 for p in maps.iterdir())
        builds.append({p.name: p.read_bytes() for p in maps.iterdir()})
    assert builds[0] == builds[1]
    assert set(builds[0]) == {'world.geojson', 'sample.geojson'}
    assert all(b'Omit' not in body for body in builds[0].values())
    monkeypatch.setattr(run_world, 'ROOT', package)
    monkeypatch.setattr(common, 'STATE', str(tmp_path / 'phone'))
    monkeypatch.setattr(common, 'CACHE', str(tmp_path / 'cache'))
    world = mobile_regions.prepare(common.STATE)
    assert (world / 'world-assets/land.geojson').read_bytes() == builds[0]['world.geojson']
    latest = json.loads((world / 'sample/data/latest.json').read_bytes())
    assert (world / 'sample' / latest['assets'] / 'land.geojson').read_bytes() == builds[0]['sample.geojson']
    local = b'{"type":"FeatureCollection","features":[]}'
    map_path('sample').write_bytes(local)
    mobile_regions.prepare(common.STATE)
    assert map_path('sample').read_bytes() == local
