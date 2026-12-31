from pathlib import Path
from threading import Lock

import common
from sitrep.regions import identifier, map_path
from tools import collect_regions, prepare_world, run_world


_lock = Lock()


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
        for _, region in run_world.profiles(world.parent / 'profiles'):
            run_world.export(region, world)
        land = map_path('world')
        prepare_world.build(world, land if land.is_file() else None)
        return world


def refresh(folder, slug):
    identifier(slug)
    with _lock:
        world = _world(folder)
        profiles = run_world.profiles(world.parent / 'profiles')
        region = next((region for _, region in profiles if region['id'] == slug), None)
        if not region:
            raise ValueError('Select a region on the map.')
        data = world.parent / 'data/sitrep'
        collect_regions.update(data, region, collect_regions.schedule(data), None)
        run_world.export(region, world)
        return world
