import base64
import json
import re
import struct
import time

import pytest

import test_sync_world as fixtures
from tools import prepare_weather as weather, prepare_world, sync_world

world = fixtures.world


def test_surface_grid(monkeypatch, world, tmp_path):
    path = tmp_path / 'weather.json'
    values = (2, -3, 280.15, 0.0005, 85)
    rows = [field[0] for field in weather.FIELDS.values()]
    requests = []

    def fetch(host, name, start=None, end=None):
        requests.append((host, name, start, end))
        if name.endswith('.idx'):
            return '\n'.join(f'{i}:{i * 20}:run:{field}:step' for i, field in enumerate(rows + ['end'])).encode()
        assert end - start == 20
        return b'GRIB' + bytes([start // 20]) + bytes(3) + struct.pack('>Q', 20) + b'7777'

    monkeypatch.setattr(weather, 'decode_grib2', lambda raw: (360, 181, 90, 0, [values[raw[4]]] * weather.CELLS))
    now = int(time.time())
    weather.refresh(path, now, fetch=fetch)
    weather.refresh(path, now, fetch=fetch)
    assert len(requests) == 6
    wind = tmp_path / 'wind.json'
    weather.refresh(wind, now, fetch=fetch, wind_only=True)
    assert len(requests) == 9
    assert set(json.loads(wind.read_bytes())['frames'][0]) == {'valid', 'run', 'u', 'v'}
    frame = json.loads(path.read_bytes())['frames'][0]
    assert [struct.unpack('<h', base64.b64decode(frame[k])[:2])[0] for k in weather.FIELDS] == [20, -30, 70, 18, 850]
    prepare_world.build(world, None, weather=path)
    staged = tmp_path / 'copy'
    sync_world.stage(world, staged)
    name = 'world-assets/weather.json'
    assert json.loads((staged / name).read_bytes())['frames'] == [frame]
    (world / name).write_bytes(b'{}')
    with pytest.raises(ValueError):
        sync_world.stage(world, tmp_path / 'tampered')
    frame['secret'] = 'x'
    path.write_text(json.dumps(dict(version=1, frames=[frame], lightning=None)))
    with pytest.raises(ValueError):
        prepare_world.build(world, None, weather=path)


def test_lightning_sample(monkeypatch):
    stamp = 1775822400
    key = 'GLM-L2-LCFA/2026/100/12/OR_GLM-L2-LCFA_G19_s20261001200000_e20261001200200_c20261001200250.nc'
    raw = f'<List><Key>{key}</Key></List>'.encode()
    calls = []

    def fetch(host, path):
        calls.append((host, path))
        return raw if path.startswith('?') else b'flashes'

    monkeypatch.setattr(weather, 'flashes', lambda b: [[1.1, 2.2]] if b == b'flashes' else [])
    assert weather.lightning(stamp + 360, fetch) == dict(time=stamp, points=[[1.1, 2.2]])
    assert calls[-1] == (weather.GLM, key)
    with pytest.raises(ValueError):
        weather.lightning(stamp + 360, lambda *args: raw.replace(b'OR_GLM', b'../OR_GLM'))


@pytest.mark.browser
def test_map_weather():
    api = pytest.importorskip('playwright.sync_api')
    with api.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport=dict(width=320, height=670))
        page.set_content('<main style="position:relative;width:300px;height:370px"></main><section id="atlas-panel"></section>')
        source = (prepare_world.ROOT / 'viewer/weather.js').read_text('ascii')
        page.evaluate('''async source => {
          const {weather} = await import('data:text/javascript,'+encodeURIComponent(source));
          const node=(tag,text,cls) => Object.assign(document.createElement(tag),{textContent:text,className:cls || ''});
          const field=btoa(String.fromCharCode(10,0).repeat(360*181));
          const frame={valid:12345,u:field,v:field,rain:field,temperature:field,clouds:field};
          weather({node,time:()=>12345,valid:()=>true,host:document.querySelector('main'),
            button:(text,onclick) => Object.assign(node('button',text),{onclick}),
            tool:(name,fn)=>window.load=fn,panel:()=>document.querySelector('section'),
            onDraw:()=>{},onUpdate:()=>{},style:text=>document.head.append(node('style',text)),
            resource:async()=>({version:1,frames:[frame],lightning:{time:12345,points:[[3,3]]}}),
            map:()=>({center:()=>[0,0],unproject:([x,y])=>[x/10,y/10],project:([x,y])=>[10*x,10*y]})});
          await window.load();
        }''', source)
        assert '1.4 m/s' in page.locator('.weather-fields').inner_text()
        for field in ('Wind', 'Precipitation', 'Temperature', 'Clouds', 'Lightning'):
            page.get_by_role('button', name=re.compile(field)).click()
        page.wait_for_function('''() => [...document.querySelectorAll('canvas')].length===2 &&
            [...document.querySelectorAll('canvas')].every(c => c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(Boolean))''')
        page.get_by_role('button', name='Clear weather').click()
        assert not page.locator('canvas').count()
        browser.close()
