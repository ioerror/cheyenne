import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from check_macos import APP, ROOT, launch


def replace(path, before, after):
    text = path.read_text(encoding='utf-8')
    if text.count(before) != 1:
        raise ValueError(f'Check the Mac test against {path.name}.')
    path.write_text(text.replace(before, after), encoding='utf-8')


def instrument(tree):
    launcher = tree / 'mobile/app.py'
    for line, step in [('world = mobile_regions.prepare(data)', 'regions'),
                       ('return mobile_server.PhoneServer(world, port).start()', 'server')]:
        marker = f"""with open(os.environ['CHEYENNE_BENCH'], 'a') as output:
        print('{{"phase":"{step}"}}', file=output)
    """
        replace(launcher, line, marker + line)
    board = tree / 'web/js/main.js'
    replace(board, 'async function boot() {', 'async function boot() {\n  report({phase: "board"});')
    replace(board, 'const offline = phone && !(await phone.online);', '''const offline = true;
  Object.assign(document.getElementById('globe').style, {width: '960px', height: '600px'});''')
    replace(board, "land = await getJSON('/dynamic/world/world-assets/land.geojson').catch(() => "
            "({type: 'MultiPolygon', coordinates: []}));", "land = {type: 'MultiPolygon', coordinates: []};")
    replace(tree / 'web/js/globe.js', "container: 'globe',", "container: 'globe', pixelRatio: 1,")
    script = (ROOT / 'tools/macos_board.js').read_text(encoding='ascii')
    replace(board, 'boot().catch((e) => {', script + '''
boot().then(() => measureBoard(map)).catch((e) => {
  report({error: String(e.message).slice(0, 180)});''')
    shell = tree / 'desktop/main.js'
    replace(shell, 'updates.init(config, () => mainWindow);', '')
    replace(shell, '...startBounds(),', 'width: 1100, height: 720, useContentSize: true,')
    server = tree / 'server.py'
    replace(server, 'args.share_ais_logger)', 'args.share_ais_logger, mobile=True)')
    route = '            if url.path == "/api/status":'
    replace(server, route, route + '''
                if "macbench" in q:
                    with open(os.environ["CHEYENNE_BENCH"], "a", encoding="ascii") as output:
                        print(json.dumps(json.loads(q["macbench"])), file=output)
                    return self.send_json({})''')


def processes():
    rows = subprocess.check_output(['ps', '-axo', 'pid=,ppid=,rss=,comm='], text=True)
    return {int(pid): (int(parent), int(rss), name)
            for pid, parent, rss, name in (line.split(None, 3) for line in rows.splitlines())}


def memory(rows, root, baseline, native):
    children = {root}
    while True:
        found = {pid for pid, (parent, _, _) in rows.items() if parent in children}
        if found <= children:
            break
        children.update(found)
    helpers = {pid for pid, (_, _, name) in rows.items()
               if native and pid not in baseline and 'com.apple.WebKit.' in name}
    group = children | helpers
    return sum(rows[pid][1] for pid in group if pid in rows) / 1024, len(group), len(helpers)


def trial(bundle, name, profile, marker):
    (profile / 'window.json').unlink(missing_ok=True)
    marker.write_text('')
    baseline = processes()
    start = time.monotonic()
    ready = last = 0
    peak = 0
    settled = []
    phase = None
    with launch(bundle, CHEYENNE_USER_DATA=str(profile), CHEYENNE_KEY_STORE='file',
                CHEYENNE_BENCH=str(marker)) as app:
        while time.monotonic() - start < 90:
            if app.poll() is not None:
                raise RuntimeError(f'{name} closed during the test.')
            now = time.monotonic()
            if now - last >= 0.25:
                rss, count, helpers = memory(processes(), app.pid, baseline, name == 'Native')
                last = now
                peak = max(peak, rss)
                if ready and 2 <= now - ready < 4.9:
                    settled.append((rss, count, helpers))
            lines = marker.read_text().split('\n')[:-1]
            if lines:
                event = json.loads(lines[-1])
                if event.get('phase') and phase != event['phase']:
                    phase = event['phase']
                    print(f'{name} {phase}: {now - start:.2f} s', flush=True)
                if 'error' in event:
                    raise RuntimeError(f'{name}: {event["error"]}')
                if 'ready' in event and not ready:
                    if event['ready'] != [960, 600]:
                        raise RuntimeError(f'Check the {name} map size: {event}')
                    ready = time.monotonic()
                if 'elapsed' in event:
                    if not settled or event['visible'] < 1000 or len(event['elapsed']) != 60:
                        raise RuntimeError(f'Check {name} samples: {len(settled)} idle, {event["visible"]} points.')
                    rss, count, helpers = map(median, zip(*settled))
                    if count < 3 or (name == 'Native' and helpers < 2):
                        raise RuntimeError(f'Check {name}: {count} processes and {helpers} WebKit helpers.')
                    return dict(ready_ms=round((ready - start) * 1000), idle_mib=round(rss, 1),
                                peak_mib=round(peak, 1), processes=count, webkit_helpers=helpers,
                                move_ms=round(median(event['elapsed']), 2),
                                p95_ms=round(sorted(event['elapsed'])[56], 2), visible=event['visible'])
            time.sleep(0.02)
    raise RuntimeError(f'{name} timed out after {"startup" if ready else "launch"}.')


def electron(tree):
    app, = (tree / 'desktop/dist').glob('mac*/Cheyenne.app')
    return app


def measure(tree, folder):
    sizes = {name: int(subprocess.check_output(['du', '-sk', path]).split()[0]) / 1024
             for name, path in [('Native', APP), ('Electron', electron(tree))]}
    instrument(tree)
    subprocess.run([sys.executable, 'tools/build_phone.py', 'macOS'], cwd=tree, check=True)
    subprocess.run(['npm', 'run', 'pack'], cwd=tree / 'desktop', check=True)
    apps = {'Native': tree / APP.relative_to(ROOT), 'Electron': electron(tree)}
    profile = folder / 'profile'
    profile.mkdir()
    names = json.loads(subprocess.check_output(['node', '-p', "JSON.stringify(require('./lib/keys').NAMES)"],
                                               cwd=tree / 'desktop'))
    (profile / 'keys.json').write_text(json.dumps(dict(version=1, setupDone=True,
                                                       keys={key: {'plain': ''} for key in names})))
    samples = {name: [] for name in apps}
    for index in range(5):
        for name in (reversed(apps) if index % 2 else apps):
            print(f'Run {index}: {name}', flush=True)
            result = trial(apps[name], name, profile, folder / 'events')
            print(result, flush=True)
            if index:
                samples[name].append(result)
            time.sleep(2)
    summary = {}
    for name, rows in samples.items():
        summary[name] = {key: round(median(row[key] for row in rows), 2) for key in rows[0]}
        summary[name]['installed_mib'] = round(sizes[name], 2)
    return dict(macOS=platform.mac_ver()[0], architecture=platform.machine(), summary=summary, trials=samples)


if __name__ == '__main__':
    tree = Path(os.environ['RUNNER_TEMP']).resolve() / 'mac-test'
    if os.environ.get('GITHUB_ACTIONS') != 'true' or tree == ROOT or not (tree / '.git').is_file():
        raise RuntimeError('Use the Mac desktop workflow in a temporary worktree.')
    with TemporaryDirectory() as temp:
        result = measure(tree, Path(temp))
    report = json.dumps(result, indent=2)
    (ROOT / 'comparison.json').write_text(report + '\n')
    print(report)
    with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as output:
        print('Medians of four alternating runs after one warm-up per app.', file=output)
        print('Summed RSS includes new WebKit helpers and can count shared pages twice.', file=output)
        print('Startup includes the boot screen. Each move ends at the next map render event.', file=output)
        print('Map moves use 1,000 offline points on a 960 by 600 canvas.', file=output)
        print('\n| Metric | Native | Electron |\n|---|---:|---:|', file=output)
        for key, value in result['summary']['Native'].items():
            print(f'| {key} | {value} | {result["summary"]["Electron"][key]} |', file=output)
