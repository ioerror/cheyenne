import shutil
from pathlib import Path


def benchmark(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'tools'))
    import benchmark_macos
    return benchmark_macos


def test_mac_memory_counts_each_helper_once(monkeypatch):
    measure = benchmark(monkeypatch)
    rows = {10: (1, 1024, 'Cheyenne'), 11: (10, 1024, 'Server'), 12: (11, 1024, 'Child'),
            13: (1, 1024, 'com.apple.WebKit.GPU'), 14: (1, 1024, 'com.apple.WebKit.WebContent'),
            15: (10, 1024, 'com.apple.WebKit.Networking'), 16: (1, 1024, 'Other')}
    assert measure.memory(rows, 10, {14}, True) == (5, 5, 2)
    assert measure.memory(rows, 10, {14}, False) == (4, 4, 0)


def test_mac_workload_is_offline(monkeypatch, tmp_path):
    measure = benchmark(monkeypatch)
    for name in ('web/js/main.js', 'web/js/globe.js', 'desktop/main.js', 'server.py', 'mobile/app.py'):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(measure.ROOT / name, path)
    measure.instrument(tmp_path)
    assert 'updates.init(' not in (tmp_path / 'desktop/main.js').read_text(encoding='utf-8')
    script = (tmp_path / 'web/js/main.js').read_text(encoding='utf-8')
    assert 'const offline = true;' in script and 'measureBoard(map)' in script
    server = (tmp_path / 'server.py').read_text(encoding='utf-8')
    assert 'args.share_ais_logger, mobile=True)' in server
    compile(server, 'server.py', 'exec')
    compile((tmp_path / 'mobile/app.py').read_text(encoding='ascii'), 'app.py', 'exec')
