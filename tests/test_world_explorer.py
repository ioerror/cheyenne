import json
import time

import pytest

from sitrep.store import digest
from test_prepare_world import publish
from tools import prepare_world


def update(folder, categories, events=(), age=0, **extra):
    latest = folder / 'data/latest.json'
    data = json.loads((folder / json.loads(latest.read_text())['snapshot']).read_bytes())
    now = int(time.time())
    data.update(sources=[dict(category=k, id=k, name=k, success=now - age, interval=60) for k in categories],
                events=events, **extra)
    body = json.dumps(data).encode()
    path = 'data/snapshots/' + digest(body) + '.json'
    (folder / path).write_bytes(body)
    latest.write_text(json.dumps(dict(version=1, snapshot=path, generated=now)))


@pytest.fixture
def home(site, monkeypatch):
    folder, url = site
    monkeypatch.setattr('common.CACHE', str(folder.parent / 'cache'))
    monkeypatch.setattr(prepare_world, 'coastline', lambda path: dict(type='MultiPolygon', coordinates=[]))
    for code, name, x, layers in [('xx', 'North', 0, ['aviation', 'power']),
                                  ('yy', 'Caf\u00e9', -65, ['aviation', 'maritime']),
                                  ('zz', 'West', -90, [])]:
        publish(folder / code, name, code.upper(), (x, 20))
        update(folder / code, layers)
    prepare_world.build(folder, folder / 'land.zip')
    return folder, url


@pytest.fixture
def phone():
    api = pytest.importorskip('playwright.sync_api')
    with api.sync_playwright() as pw:
        browser = pw.chromium.launch(args=['--enable-unsafe-swiftshader'])
        page = browser.new_page(viewport=dict(width=390, height=844), is_mobile=True, has_touch=True)
        page.set_default_timeout(15000)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        yield page
        browser.close()
        assert not errors


@pytest.mark.browser
@pytest.mark.parametrize('suffix', ['?simple', ''])
def test_explore_world(home, phone, suffix):
    _, url = home
    phone.goto(url + suffix)
    if not suffix:
        phone.locator('#globe canvas').wait_for()
        phone.locator('#flat').wait_for(state='detached')
    phone.locator('#pins .place[aria-label="North"]').tap()
    assert phone.locator('#open-region').get_attribute('href') == url + 'xx/' + suffix
    phone.locator('#explore-tools button').tap()
    search = phone.locator('#explore input')
    search.fill('cafe')
    assert phone.locator('.destination b').all_text_contents() == ['Caf\u00e9']
    phone.locator('.destination').tap()
    assert phone.locator('#open-region').get_attribute('href') == url + 'yy/' + suffix
    phone.locator('#explore button[aria-label="Layers"]').tap()
    phone.locator('.destination').filter(has_text='Power').tap()
    assert phone.locator('#open-region').inner_text() == 'Open North map'
    phone.locator('#explore button[aria-label="Layers"]').tap()
    phone.locator('.destination').filter(has_text='Aircraft').tap()
    assert phone.locator('.destination').count() == 2
    phone.locator('#switch-view').tap()
    phone.locator('#world-menu').wait_for()
    phone.locator('#switch-view').tap()
    phone.locator('#explore').wait_for()
    for w, height in ((320, 568), (844, 390), (1366, 768)):
        phone.set_viewport_size(dict(width=w, height=height))
        assert phone.locator('#switch-view').bounding_box()['x'] > 0
        assert phone.locator('#explore').evaluate('el => el.scrollWidth <= el.clientWidth')


@pytest.mark.browser
def test_notices_without_boundaries(home, phone):
    folder, url = home
    update(folder / 'zz', [], airspace=dict(firs=[], notices=[dict(id='notice')], sources=[]))
    phone.goto(url + '?simple')
    phone.get_by_role('button', name='Layers', exact=True).tap()
    phone.locator('.destination').filter(has_text='Flight notices').tap()
    assert phone.locator('#open-region').get_attribute('href') == url + 'zz/?simple'


@pytest.mark.browser
@pytest.mark.parametrize('status', [401, 403])
def test_access_change_removes_history(home, phone, status):
    _, url = home
    phone.goto(url + '?simple')
    phone.locator('#explore input').fill('zz')
    phone.locator('#explore input').press('Enter')
    phone.locator('#open-region').tap()
    phone.wait_for_url(url + 'zz/?simple')
    assert phone.evaluate('localStorage.length') == 1
    phone.route('**/zz/data/latest.json', lambda route: route.fulfill(status=status))
    phone.goto(url + '?simple')
    phone.wait_for_function('localStorage.length === 0')
    assert not phone.locator('.recent').count()


@pytest.mark.browser
def test_denial_hides_history_when_storage_is_read_only(home, phone):
    _, url = home
    phone.add_init_script('''
        localStorage.setItem('cheyenne:visits:/', JSON.stringify([{id:'zz'}]));
        Storage.prototype.removeItem = () => { window.removeAttempt = true; throw Error(); };
    ''')
    phone.route('**/zz/data/latest.json', lambda route: route.fulfill(status=403))
    phone.goto(url + '?simple')
    phone.wait_for_function('window.removeAttempt')
    assert phone.evaluate('localStorage.length') == 1
    assert not phone.locator('.recent').count()


@pytest.mark.browser
def test_recent_regions(home, phone):
    _, url = home
    phone.goto(url + '?simple')
    phone.locator('#explore input').fill('zz')
    phone.locator('.destination').tap()
    assert not phone.evaluate('localStorage.length')
    phone.locator('#open-region').tap()
    phone.wait_for_url(url + 'zz/?simple')
    phone.goto(url + '?simple')
    phone.locator('.recent').wait_for()
    assert phone.locator('.destination b').all_text_contents()[0] == 'West'
    assert phone.locator('.destination').count() == 3
    phone.get_by_role('button', name='Clear recent regions').tap()
    assert not phone.evaluate('localStorage.length')
    phone.add_init_script("Object.defineProperty(window,'localStorage',{get(){throw Error()}})")
    phone.reload()
    phone.locator('.destination').first.tap()
    phone.locator('#open-region').tap()
    phone.get_by_text('Regional report').wait_for()


@pytest.mark.browser
def test_surprise_respects_filter(home, phone):
    _, url = home
    phone.goto(url + '?simple')
    phone.get_by_role('button', name='Layers', exact=True).tap()
    phone.locator('.destination').filter(has_text='Aircraft').tap()
    random = phone.get_by_role('button', name='Surprise me')
    random.tap()
    first = phone.locator('#open-region').get_attribute('href')
    phone.locator('#destinations > button').first.tap()
    random.tap()
    second = phone.locator('#open-region').get_attribute('href')
    assert {first, second} == {url + code + '/?simple' for code in ('xx', 'yy')}
    phone.locator('#explore button[aria-label="Regions"]').tap()
    phone.locator('#explore input').fill('absent')
    assert not random.count()


@pytest.mark.browser
def test_changes_use_current_unique_reports(home, phone):
    folder, url = home
    now = int(time.time())

    def reports(count):
        return [dict(id=str(n), identity='ICAO %06X' % n, category='aviation', metric='transport',
                     time=now, precision='point', source='aviation', geometry=dict(type='Point', coordinates=[0, 20]))
                for n in range(count)]

    update(folder / 'xx', ['aviation'], reports(24))
    phone.goto(url + '?simple')
    phone.locator('#explore .destination').filter(has_text='Follow flights').tap()
    phone.locator('#open-region').tap()
    phone.wait_for_url(url + 'xx/?simple')
    assert 'ICAO' not in phone.evaluate('JSON.stringify(localStorage)')
    extra = dict(reports(1)[0], id='extra', identity='ICAO FFFFFF', precision='area')
    for n, age, status, changed in [(29, 0, 'ok', False), (30, 0, 'partial', False),
                                    (18, 0, 'ok', True), (33, 3600, 'ok', False), (30, 0, 'ok', True)]:
        update(folder / 'xx', ['aviation'], reports(n) + reports(5) + [extra], age,
               coverage=[dict(source='aviation', status=status)])
        phone.goto(url + '?simple')
        phone.locator('#explore .choices button:nth-child(2) span').filter(has_text='2').wait_for()
        if changed:
            phone.locator('.destination .delta').filter(has_text='Aircraft %+d' % (n - 24)).wait_for()
        else:
            assert not phone.locator('.delta').count()
    phone.evaluate('''() => {
        const later = Date.now() + 300000;
        Date.now = () => later;
        document.dispatchEvent(new Event('visibilitychange'));
    }''')
    phone.locator('.delta').wait_for(state='detached')


@pytest.mark.browser
def test_feed_health_is_independent_of_clock(home, phone):
    folder, url = home
    update(folder / 'xx', ['aviation', 'power'], age=3600)
    phone.goto(url + '?simple')
    phone.locator('#feed-health').filter(has_text='Feeds current 2/4').wait_for()
    phone.locator('#clock-time').wait_for()
    phone.locator('.destination').filter(has_text='North').tap()
    assert phone.locator('#feed-health').text_content() == 'Feeds current 0/2'
    assert phone.locator('#source-times').get_by_text('Stale / 1 h ago').count() == 2
    phone.locator('#switch-view').tap()
    phone.locator('#board-health').filter(has_text='Feeds current 2/4').wait_for()
