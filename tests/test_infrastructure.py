import json
import sys

import pytest

import test_sync_world as fixtures
from tools import prepare_infrastructure as infra, prepare_world, sync_world

world = fixtures.world


def collection():
    rows = [infra.feature('airports', 'South', 'A', [8, 3]),
            infra.feature('radio', 'Radio 1', 'B', [8, 3]),
            infra.feature('ports', 'West', 'A', [7, 4]),
            infra.feature('power', 'East', 'B', [2, 8])]
    for k in infra.LINES:
        rows.append(infra.feature(k, k, 'C', [[1, 2], [6, 8], [9, 8]]))
    return dict(type='FeatureCollection', features=rows)


def test_infrastructure_export(world, tmp_path, monkeypatch):
    airport = tmp_path / 'airports.csv'
    airport.write_text('ident,type,name,latitude_deg,longitude_deg\nXP1,large_airport,New port,2,4\n')
    stations = tmp_path / 'navaids.csv'
    stations.write_text('ident,type,name,frequency_khz,latitude_deg,longitude_deg\nAB,VOR,Headland,350,2.1,4.2\n')
    supplied = tmp_path / 'input.json'
    supplied.write_text(json.dumps(collection()))
    out = tmp_path / 'output.geojson'
    monkeypatch.setattr(sys, 'argv', ['prepare_infrastructure.py', '--geojson', str(supplied), '--output', str(out),
                                     '--airports', str(airport), '--navaids', str(stations)])
    infra.main()
    rows = json.loads(out.read_bytes())['features']
    assert len(rows) == 9
    assert rows[0]['geometry']['coordinates'] == [4, 2]
    assert '350 kHz' in rows[1]['properties']['name']
    prepare_world.build(world, None, infrastructure=out)
    sync_world.stage(world, tmp_path / 'staged')
    assert (tmp_path / 'staged/world-assets/infrastructure.json').read_bytes() == out.read_bytes()
    for field in ('api_key', 'token', 'secret', 'notes'):
        bad = collection()
        bad['features'][0]['properties'][field] = 'private'
        supplied.write_text(json.dumps(bad))
        with pytest.raises(ValueError):
            prepare_world.build(world, None, infrastructure=supplied)
    rows[-1]['geometry']['coordinates'] = [[0, 0], [1, 93]]
    with pytest.raises(ValueError):
        infra.validate(dict(type='FeatureCollection', features=rows))


@pytest.mark.browser
def test_infrastructure_map():
    api = pytest.importorskip('playwright.sync_api')
    with api.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport=dict(width=320, height=670))
        page.set_default_timeout(5000)
        page.set_content('<main id="map" style="position:relative;width:300px;height:370px"></main><section id="atlas-panel"></section>')
        source = (prepare_world.ROOT / 'viewer/infrastructure.js').read_text('ascii')
        page.evaluate('''async ([source,data]) => {
          const {infrastructure} = await import('data:text/javascript,'+encodeURIComponent(source));
          const node=(tag,text,cls) => Object.assign(document.createElement(tag),{textContent:text,className:cls || ''});
          infrastructure({node,world:true,valid:()=>true,host:document.querySelector('main'),regions:()=>[],
            button:(text,onclick) => Object.assign(node('button',text),{onclick}),
            tool:(name,fn)=>window.load=fn,panel:()=>document.querySelector('section'),
            onDraw:()=>{},onUpdate:()=>{},style:text=>document.head.append(node('style',text)),
            resource:async()=>data,inspect:row=>window.selected=row.title,
            map:()=>({center:()=>[0,0],project:([x,y])=>[30*x,30*y]})});
          await window.load();
        }''', [source, collection()])
        page.locator('.infra-types button').filter(has_text='Airports').click()
        page.get_by_role('button', name='South').click()
        assert page.evaluate('window.selected') == 'South'
        page.locator('.infra-types button').filter(has_text='Railways').click()
        page.wait_for_function('''() => {
          const c = document.querySelector('canvas');
          return c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(Boolean);
        }''')
        page.get_by_role('searchbox').fill('radio')
        assert page.locator('.atlas-result').inner_text().startswith('Radio 1')
        browser.close()
