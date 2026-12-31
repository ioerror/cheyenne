import json
from pathlib import Path
import re

from benchmark_macos import replace

version = json.loads(Path('desktop/package.json').read_text())['version']
assert re.fullmatch(r'[0-9]+\.[0-9]{1,2}\.[0-9]{1,2}', version)
path = Path('pyproject.toml')
text = re.sub(r'^version = ".*"$', f'version = "{version}"', path.read_text(), count=1, flags=re.M)
path.write_text(re.sub(r'^version_code = [0-9]+\n', '', text, flags=re.M))
path = Path('mobile/app.py')
replace(path, '_lock = Lock()', '''import traceback


def trace(step):
    with open(Path.home() / "cheyenne-trace.txt", "a") as out:
        print(step, file=out)


_lock = Lock()''')
replace(path, '    import common', '''    trace("common")
    import common''')
replace(path, '                await self.close_site()', '''                trace(traceback.format_exc())
                await self.close_site()''')
replace(path, '    if unix_socket:', '''    trace("profiles")
    if unix_socket:''')
path = Path('mobile/_apple_socket.py')
replace(path, 'import asyncio', '''import asyncio
import traceback
from .app import trace''')
replace(path, '        response = ObjCClass', '''        trace(str(status) + ' ' + str(request.URL.absoluteString)[:450])
        response = ObjCClass''')
replace(path, '    except Exception:', '''    except Exception:
        trace(traceback.format_exc())''')
path = Path('web/js/main.js')
replace(path, 'boot().catch((e) => {', '''setTimeout(() => {
  const box = document.getElementById('boot');
  fetch('/api/status?board=' + encodeURIComponent(box ? box.innerText.slice(-250) : 'started'));
}, 15000);
boot().catch((e) => {
  fetch('/api/status?error=' + encodeURIComponent(String(e).slice(0,200)));''')
path = Path('web/js/globe.js')
replace(path, '    map = new maplibregl.Map({', '''    const trace = value => fetch('/api/status?intel=' + encodeURIComponent(String(value).slice(0,300)));
    window.addEventListener('error', event => trace(event.message + ' ' + event.error?.stack));
    window.addEventListener('unhandledrejection', event => trace(event.reason));
    trace(document.visibilityState + ' ' + document.hasFocus());
    requestAnimationFrame(() => trace('frame'));
    map = new maplibregl.Map({''')
replace(path, "    if (fullBoard) map.setPadding(boardPadding());", """    if (fullBoard) map.setPadding(boardPadding());
    trace('map');
    map.once('render', () => trace('render'));
    map.once('styledata', () => trace('styledata'));
    map.once('sourcedata', () => trace('sourcedata'));
    map.once('load', () => trace('load'));
    map.once('webglcontextlost', () => trace('context lost'));
    map.once('error', e => trace('map error ' + e.error));
    setTimeout(() => {
      trace([document.visibilityState,document.hasFocus(),map.loaded(),map.isStyleLoaded(),map.isSourceLoaded('land'),map.getCanvas().width,map.getCanvas().height]);
      map.resize();
      map.triggerRepaint();
    }, 7500);
    setTimeout(() => {
      trace('redraw');
      map.redraw();
    }, 18000);""")
