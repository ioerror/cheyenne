import argparse
from hashlib import sha256
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

import common
from sitrep.products import _read
from sitrep.regions import load_region, map_area
from sitrep.store import encode
from tools import prepare_map, prepare_world, run_world


LAND = 'ne_10m_land.zip'


def _region(land, region):
    from shapely.geometry import box

    limits = zip(prepare_map.map_bounds(region['bbox']), map_area(region))
    bounds = [min(pair) if i < 2 else max(pair) for i, pair in enumerate(limits)]
    w, s, e, n = bounds
    clip = box(*bounds)
    tolerance = max(e - w, n - s) / 8000
    features = [feature for shape in land.iterShapes(bbox=bounds)
                for feature in prepare_map.clipped_features(shape, clip, tolerance)]
    return dict(type='FeatureCollection', bbox=bounds, features=features)


def build(land, root=ROOT):
    package = root.resolve() / 'build/mobile/src/cheyenne_phone'
    profiles = package / 'regions'
    target = package / 'maps'
    if profiles.resolve() != profiles or not profiles.is_dir() or target.exists() or target.is_symlink():
        raise ValueError('Stage the mobile app before adding maps.')
    data = _read(land, 16 * 1024 * 1024)
    if sha256(data).hexdigest() != run_world.GEOGRAPHY[LAND]:
        raise ValueError('Check the Natural Earth land archive.')
    import shapefile

    epoch = int(os.environ.get('SOURCE_DATE_EPOCH', '315532800'))
    with TemporaryDirectory(dir=package.parent) as temp:
        archive = Path(temp) / LAND
        archive.write_bytes(data)
        maps = Path(temp) / 'maps'
        maps.mkdir()
        (maps / 'world.geojson').write_bytes(encode(prepare_world.coastline(archive)).encode('ascii'))
        with shapefile.Reader(str(archive)) as reader:
            for path in sorted(profiles.glob('*.json')):
                if path.stem == 'jamaica':
                    continue
                if path.is_symlink():
                    raise ValueError('Use regular region files.')
                region = load_region(path)
                slug = run_world.SLUGS.get(region['id'], region['id'])
                output = maps / (slug + '.geojson')
                if output.exists():
                    raise ValueError('Use a different name for each map.')
                output.write_bytes(encode(_region(reader, region)).encode('ascii'))
        for path in [maps, *maps.iterdir()]:
            path.chmod(0o755 if path.is_dir() else 0o644)
            os.utime(path, (epoch, epoch))
        maps.replace(target)
        os.utime(package, (epoch, epoch))
    return target


def main():
    parser = argparse.ArgumentParser(description='Add local coastlines to a staged mobile app.')
    parser.add_argument('--land', type=Path, default=Path(common.CACHE) / 'sitrep' / LAND)
    args = parser.parse_args()
    try:
        print(build(args.land))
    except ImportError:
        parser.error('Install pyshp and Shapely for the map build.')
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
