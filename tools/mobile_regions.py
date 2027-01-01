from pathlib import Path
from threading import Lock

import common
from sitrep.collector import write_file
from sitrep.products import _read
from sitrep.regions import identifier, map_path
from tools import collect_regions, prepare_world, run_world


_lock = Lock()


def _map(slug):
    path = map_path(slug)
    if path.is_symlink() or path.parent.resolve() != Path(common.CACHE).resolve() / 'sitrep/maps':
        raise ValueError('Remove links from the map cache.')
    bundled = run_world.ROOT / 'maps' / path.name
    if bundled.is_file() and (not path.exists() or not path.stat().st_size):
        write_file(path, _read(bundled, 16 * 1024 * 1024))
    return path if path.is_file() else None


def _world(folder):
    root = Path(folder).resolve()
    if root != Path(common.STATE).resolve():
        raise ValueError('Use the private application directory.')
    for path in ('profiles', 'world', 'data', 'data/sitrep'):
        if (root / path).is_symlink():
            raise ValueError('Remove links from the application directory.')
    return root / 'world'


def prepare(folder):
    with _lock:
        world = _world(folder)
        for _, region in run_world.profiles(world.parent / 'profiles', recover_empty=True):
            _map(region['id'])
            run_world.export(region, world)
        prepare_world.build(world, _map('world'))
        return world


def refresh(folder, slug, *, collect=True):
    identifier(slug)
    with _lock:
        world = _world(folder)
        profiles = run_world.profiles(world.parent / 'profiles')
        region = next((region for _, region in profiles if region['id'] == slug), None)
        if not region:
            raise ValueError('Select a region on the map.')
        if collect:
            data = world.parent / 'data/sitrep'
            collect_regions.update(data, region, collect_regions.schedule(data), None)
        _map(region['id'])
        run_world.export(region, world)
        return world
