from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

from sitrep import shared_cases
from sitrep.vessel_archive import encode
import test_serve_world as fixtures
from tools import serve_world

auth = fixtures.auth
cert = fixtures.cert
reader = fixtures.reader


def evidence(root):
    row = dict(id='sample-1', title='Observation', time=120, source='sample', status='measured',
               url='private', geometry=dict(type='Point', coordinates=[3, 5]))
    body = encode(dict(events=[row], sources=[dict(id='sample', name='Test', license='Open')]))
    snapshot = sha256(body).hexdigest()[:16]
    path = root / 'xx/data/snapshots' / (snapshot + '.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return dict(title='Review', note='Record the time.',
                reference=dict(region='xx', snapshot=snapshot, id='sample-1')), path


def test_snapshot_is_immutable_and_idempotent(tmp_path):
    root, folder = tmp_path / 'world', tmp_path / 'data'
    change, path = evidence(root)
    result = shared_cases.save(folder, root, change)
    assert shared_cases.save(folder, root, change) == result
    assert shared_cases.read(folder, {})['items'][0]['count'] == 1
    entry = shared_cases.read(folder, dict(case=result['case']))['items'][0]
    assert sha256(encode(entry['entry'])).hexdigest() == result['sha256']
    report = entry['entry']['evidence']['report']
    assert report['point'] == [3, 5] and report['credits'][0]['license'] == 'Open'
    assert 'private' not in json.dumps(entry)
    path.write_bytes(b'{}')
    with pytest.raises(ValueError):
        shared_cases.save(folder, root, change)
    path.unlink()
    assert shared_cases.read(folder, dict(case=result['case']))['items'] == [entry]


def test_simultaneous_notes_are_independent(tmp_path):
    def save(i):
        return shared_cases.save(tmp_path, None, dict(title='A', note=str(i), point=[1, 2]))
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(save, range(55)))
    assert shared_cases.read(tmp_path, {})['items'][0]['count'] == 55
    first = shared_cases.read(tmp_path, dict(case=results[0]['case']))
    last = shared_cases.read(tmp_path, dict(case=results[0]['case'], before=first['next']))
    assert len(first['items']) == 50 and len(last['items']) == 5
    assert {r['sha256'] for r in results} == {r['sha256'] for r in first['items'] + last['items']}


def test_reject_unpublished_references(tmp_path):
    change, _ = evidence(tmp_path)
    for invalid in (dict(id='unknown'), dict(region='..'), dict(snapshot='bad'), dict(url='private')):
        item = dict(change, reference={**change['reference'], **invalid})
        with pytest.raises(ValueError):
            shared_cases.save(tmp_path / 'store', tmp_path, item)
    for point in (None, [True, 1], [1, 100], [float('nan'), 0]):
        with pytest.raises(ValueError):
            shared_cases.save(tmp_path, None, dict(title='A', note='B', point=point))


@pytest.mark.skipif(os.name != 'posix', reason='TLS server test')
def test_shared_cases_require_writer(reader):
    site, users, request, origin = reader
    url = serve_world.FLIGHTS + 'cases.json'
    body = json.dumps(dict(evidence(site.root)[0], user='writer', password=users['writer']))
    get = auth('reader', users['reader'])
    write = {**get, 'Origin': origin, 'X-Cheyenne-Watch': '1', 'Content-Type': 'application/json'}
    assert request(url)[0] == 401
    assert request(url, 'POST', {}, body)[0] == 401
    assert request(url, 'POST', get, body)[0] == 403
    assert request(url, 'POST', {**write, 'Origin': 'https://example.test'}, body)[0] == 403
    assert request(url, 'POST', write, body.replace(users['writer'], users['reader']))[0] == 403
    assert request(url, 'POST', write, body)[0] == 200
    assert b'Review' in request(url, headers=get)[1]
    assert users['writer'] not in str(shared_cases.read(site.archive, {}))


@pytest.mark.browser
def test_share_and_read_on_a_phone(reader):
    api = pytest.importorskip('playwright.sync_api')
    site, users, _, origin = reader
    js = Path(__file__).parents[1] / 'viewer/cases.js'
    with api.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport=dict(width=320, height=670), is_mobile=True, has_touch=True,
                                ignore_https_errors=True, http_credentials=dict(username='reader', password=users['reader']))
        page.set_default_timeout(5000)
        page.goto(origin + serve_world.WORLD)
        page.evaluate("document.head.insertAdjacentHTML('beforeend', '<meta name=referrer content=no-referrer>')")
        page.route('**/world-assets/world.js', lambda r: r.fulfill(
            content_type='text/javascript', body=js.read_text().replace('export function cases', 'window.cases = function')))
        page.add_script_tag(url=origin + serve_world.WORLD + 'world-assets/world.js')
        page.evaluate("""() => {
            const node = (tag,text) => Object.assign(document.createElement(tag),{textContent:text});
            const button = (text,onclick) => Object.assign(node('button',text),{onclick});
            const panel = () => {const div = node('div'); document.body.replaceChildren(div); return div;};
            cases({node, button, panel, selected:()=>null, map:()=>({center:()=>[3,5]}), valid:()=>true,
                denied:()=>{},read:async url => (await fetch(url)).json(),onDetails:()=>{},tool:(name,fn)=>fn()});
        }""")
        page.get_by_text('New case').tap()
        page.get_by_placeholder('Case name').fill('Ship review')
        page.get_by_placeholder('Map note').fill('Observed offshore.')
        page.get_by_placeholder('Writer name').fill('writer')
        page.get_by_placeholder('Writer password').fill(users['writer'])
        page.get_by_text('Share with readers').tap()
        page.get_by_text('Observed offshore.').wait_for()
        with page.expect_download() as save:
            page.get_by_text('Export JSON').tap()
        raw = save.value.path().read_bytes()
        assert b'Observed offshore.' in raw and users['writer'].encode() not in raw
        browser.close()
