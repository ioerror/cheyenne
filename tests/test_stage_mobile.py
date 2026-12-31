import pytest

from tools import stage_mobile


@pytest.fixture
def sources(tmp_path, monkeypatch):
    tracked = {
        'mobile/__init__.py': '', 'mobile/app.py': 'start', 'mobile/__main__.py': 'main',
        'mobile/_apple_socket.py': 'bridge',
        'web/index.html': 'board', 'viewer/world.js': 'world', 'tools/mobile_server.py': 'run',
        'tools/mobile_regions.py': 'prepare', 'viewer/world.html': 'world',
        'sitrep/store.py': 'store', 'server.py': 'server', 'web/vendor/licenses/map.txt': 'terms',
        'regions/area.json': '{"id":"area","feeds":[]}', 'web/data/cache.js': 'secret',
        'tools/dev.sh': 'secret', 'web/js/.hidden.js': 'secret', 'mobile/keys.py': 'secret',
        'private/login.py': 'secret', 'web/accounts.json': 'secret', 'regions/local.geojson': 'secret',
    }
    for name, value in tracked.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)
    (tmp_path / 'viewer/untracked.js').write_text('secret')
    monkeypatch.setenv('SOURCE_DATE_EPOCH', '1000000000')
    monkeypatch.setattr(stage_mobile.subprocess, 'check_output', lambda cmd, cwd: '\0'.join(tracked).encode())
    return tmp_path


def test_stage_only_source_files(sources):
    folder = stage_mobile.stage(sources)
    assert folder == sources / 'build/mobile/src/cheyenne_phone'
    files = {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob('*') if path.is_file()}
    assert set(files) == {'__init__.py', '__main__.py', 'app.py', '_apple_socket.py', 'server.py', 'tools/__init__.py',
                          'web/index.html', 'viewer/world.js', 'web/vendor/licenses/map.txt',
                          'tools/mobile_regions.py', 'tools/mobile_server.py', 'viewer/world.html',
                          'sitrep/store.py', 'regions/area.json'}
    assert b'secret' not in files.values()
    (folder / 'stale').touch()
    stage_mobile.stage(sources)
    assert not (folder / 'stale').exists()
    for name, data in files.items():
        assert (folder / name).read_bytes() == data
        assert (folder / name).stat().st_mtime == 1000000000


def test_stage_rejects_private_profiles(sources):
    (sources / 'regions/area.json').write_text('{"id":"area","feeds":[],"key":"secret"}')
    with pytest.raises(ValueError, match='profiles'):
        stage_mobile.stage(sources)


def test_stage_rejects_links(sources):
    path = sources / 'server.py'
    path.unlink()
    path.symlink_to(sources / 'private/login.py')
    with pytest.raises(ValueError, match='regular'):
        stage_mobile.stage(sources)


def test_stage_rejects_output_links(sources):
    (sources / 'build').symlink_to(sources / 'private', target_is_directory=True)
    with pytest.raises(ValueError, match='inside the project'):
        stage_mobile.stage(sources)
    assert not (sources / 'private/mobile').exists()


def test_stage_needs_launcher(sources, monkeypatch):
    monkeypatch.setattr(stage_mobile.subprocess, 'check_output', lambda cmd, cwd: b'server.py')
    with pytest.raises(ValueError, match='tracked mobile source'):
        stage_mobile.stage(sources)
