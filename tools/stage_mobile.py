import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
MODULES = set('access adsb ais aisarchive aislog cachekeeper common feeds gazetteer ground '
              'h5lite intel meteo nisar opendata server telegram'.split())
TOOLS = set('collect_regions mobile_regions mobile_server prepare_imagery prepare_map prepare_world '
            'run_world serve_world sync_world world_borders world_clouds world_imagery'.split())
LAUNCHER = {'__init__.py', '__main__.py', 'app.py'}
REQUIRED = LAUNCHER | {'server.py', 'tools/mobile_server.py', 'tools/mobile_regions.py', 'web/index.html', 'viewer/world.html'}
ASSETS = {
    'web': {'.html'}, 'web/css': {'.css'}, 'web/js': {'.js'},
    'web/vendor': {'.js', '.css'}, 'web/vendor/fonts': {'.woff2', '.css'},
    'web/vendor/licenses': {'.txt'}, 'viewer': {'.js', '.css', '.html'},
}
PROFILE = set('id name country timezone languages bbox view_bbox maritime_bbox aviation_bbox '
              'center wide_traffic layers feeds'.split())


def destination(path):
    folder = path.parent.as_posix()
    if path.name.startswith('.'):
        return None
    if folder == 'mobile' and path.name in LAUNCHER | {'_android.py', '_apple.py', '_renderer.py'}:
        return Path(path.name)
    if path.suffix == '.py' and (folder == 'sitrep' or folder == '.' and path.stem in MODULES
                                 or folder == 'tools' and path.stem in TOOLS):
        return path
    if path.suffix in ASSETS.get(folder, ()) or path.as_posix() in ('LICENSE', 'web/catalog.json'):
        return path
    if folder == 'regions' and path.suffix == '.json':
        return path
    return None


def stage(root=ROOT, *, build_root=None, unix_socket=False):
    root = root.resolve()
    target = (build_root or root) / 'build/mobile/src/cheyenne_phone'
    if target.resolve() != target:
        raise ValueError('Keep the mobile build inside the project.')
    paths = subprocess.check_output(['git', 'ls-files', '-z'], cwd=root).decode().split('\0')
    epoch = int(os.environ.get('SOURCE_DATE_EPOCH', '315532800'))
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temp:
        package = Path(temp)
        for name in paths:
            relative = destination(Path(name))
            if unix_socket and name == 'mobile/_apple_socket.py':
                relative = Path('_apple_socket.py')
            if relative is None:
                continue
            path = root / name
            if path.resolve() != path or not path.is_file():
                raise ValueError('Use regular source files for the mobile app.')
            data = path.read_bytes()
            if relative.parent == Path('regions'):
                profile = json.loads(data)
                if set(profile) - PROFILE or profile.get('feeds') != [] or profile.get('id') != relative.stem:
                    raise ValueError('Use only public geographic profiles without feeds.')
            output = package / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(data)
        if unix_socket:
            (package / 'unix-socket').touch()
        for name in sorted(REQUIRED | ({'_apple_socket.py'} if unix_socket else set())):
            if not (package / name).is_file():
                raise ValueError(f'Check the tracked mobile source for {name}.')
        (package / 'tools/__init__.py').touch()
        for path in [package, *package.rglob('*')]:
            path.chmod(0o755 if path.is_dir() else 0o644)
            os.utime(path, (epoch, epoch))
        if target.exists():
            shutil.rmtree(target)
        package.replace(target)
    return target


if __name__ == '__main__':
    print(stage())
