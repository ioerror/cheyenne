from hashlib import sha256
import json
import os

import pytest

from sitrep import vessel_archive as ships
import test_serve_world as fixtures
from tools import serve_world

auth = fixtures.auth
cert = fixtures.cert
reader = fixtures.reader


def report(stamp, **changes):
    row = dict(id='test-one', category='maritime', source='sample', identity='MMSI 123456789',
               metric='transport', time=stamp, geometry=dict(type='Point', coordinates=[3, 5]),
               vessel_name='NORTH SEA', classification='unknown', status='measured')
    return dict(events=[dict(row, **changes)], sources=[dict(id='sample', category='maritime', name='Test AIS')])


def test_archive_keeps_versions_and_only_permitted_reports(tmp_path):
    folder = tmp_path / 'private'
    for fields in ({}, {}, dict(status='hidden'), dict(receiver='aishub'), dict(time=-1),
                   dict(identity='unknown'), dict(classification='civilian'), dict(vessel_name='WEST')):
        ships.record(folder, 'aa', report(101, **fields), 102)
    rows = ships.search(folder, dict(q='123456789'))['records']
    assert len(rows) == 3
    assert len(ships.search(folder, dict(q='north'))['records']) == 2
    assert len(ships.search(folder, dict(flags='1'))['records']) == 2
    assert ships.search(folder, dict(region='bb'))['records'] == []
    assert not ships.search(folder, dict(start='102'))['records']
    ships.record(folder, 'aa', report(101), 102 + 180 * ships.DAY)
    assert not ships.search(folder, {})['records']


def test_ship_pages(tmp_path):
    states = report(1)
    states['events'] = [dict(states['events'][0], time=i) for i in range(501)]
    ships.record(tmp_path, 'aa', states, 501)
    first = ships.search(tmp_path, dict(q='123456789'))
    second = ships.search(tmp_path, dict(q='123456789', before=first['next']))
    assert len(first['records']) == 500 and len(second['records']) == 1
    assert second['next'] is None
    assert sha256(ships.encode(first['records'])).hexdigest() == first['sha256']
    assert set(row['time'] for row in first['records'] + second['records']) == set(range(501))
    for bad in (dict(before=0), dict(start=-1), dict(op='write'), dict(region='..'), dict(q='x'*81)):
        with pytest.raises(ValueError):
            ships.search(tmp_path, bad)


@pytest.mark.skipif(os.name != 'posix', reason='TLS server test')
def test_ship_reader(reader):
    site, users, request, _ = reader
    ships.record(site.archive, 'xx', report(101), 101)
    path = serve_world.FLIGHTS + 'vessels.json?q=NORTH'
    assert request(path)[0] == 401
    headers = auth('reader', users['reader'])
    assert request(path + '&q=a', headers=headers)[0] == 400
    result = request(path, headers=headers)
    assert result[0] == 200 and json.loads(result[1])['records'][0]['identity'] == 'MMSI 123456789'


@pytest.mark.browser
def test_ship_history_on_a_phone():
    api = pytest.importorskip('playwright.sync_api')
    from pathlib import Path

    js = Path(__file__).parents[1] / 'viewer/vessels.js'
    with api.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport=dict(width=320, height=670), is_mobile=True, has_touch=True)
        page.route('https://example.test/**', lambda route: route.fulfill(content_type='text/html', body='<main></main>'))
        page.goto('https://example.test/')
        page.add_script_tag(content=js.read_text().replace('export function vessels', 'window.vessels = function'))
        page.evaluate("""data => {
            const node = (tag,text) => Object.assign(document.createElement(tag),{textContent:text});
            const button = (text,onclick) => Object.assign(node('button',text),{onclick});
            const panel = () => document.querySelector('main');
            const region = {id:'xx',url:'https://example.test/xx/',name:'Sample',data};
            data.region = {id:'xx'};
            data.history = [{time:100,snapshot:'data/snapshots/aaaaaaaaaaaaaaaa.json'}];
            vessels({node, button, panel, root:new URL('./',location.href), selected:()=>null, time:()=>102, loadRegion:async r=>r, onDetails:()=>{},
                read:async () => ({...data,received:100,events:[{...data.events[0],time:100}]}),
                regions:()=>[region],inspect:r=>window.report=r,close:()=>{},tool:(name,fn)=>fn()});
        }""", report(101))
        page.get_by_role('button', name='Watch', exact=True).tap()
        assert page.evaluate('JSON.parse(localStorage.getItem("cheyenne:vessel-watch:/"))') == ['123456789']
        page.get_by_role('button', name='Load samples').tap()
        page.get_by_text('2 fixes').tap()
        assert page.evaluate('report.track') == [[100, 3, 5], [101, 3, 5]]
        with page.expect_download() as save:
            page.get_by_text('Export JSON').tap()
        assert len(json.loads(save.value.path().read_bytes())['records']) == 2
        browser.close()
