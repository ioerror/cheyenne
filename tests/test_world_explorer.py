import json
import re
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
        context = browser.new_context(viewport=dict(width=390, height=844), is_mobile=True, has_touch=True)
        page = context.new_page()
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
    phone.get_by_role('button', name='Reset view', exact=True).tap()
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
    phone.locator('#explore').wait_for(state='hidden')
    phone.get_by_role('link', name='Explore', exact=True).tap()
    phone.locator('#explore').wait_for()
    assert phone.locator('.destination').count() == 2
    phone.locator('#explore button[aria-label="Layers"]').tap()
    phone.get_by_text('Tracking board', exact=True).tap()
    phone.locator('#world-menu').wait_for()
    phone.locator('#switch-view').tap()
    phone.locator('#explore').wait_for()
    for w, height in ((320, 568), (844, 390), (1366, 768)):
        phone.set_viewport_size(dict(width=w, height=height))
        assert phone.locator('#switch-view').bounding_box()['x'] > 0
        assert phone.locator('#explore').evaluate('el => el.scrollWidth <= el.clientWidth')


@pytest.mark.browser
def test_full_map_keeps_globe(home, phone):
    _, url = home
    phone.emulate_media(reduced_motion='reduce')
    phone.goto(url)
    phone.get_by_role('button', name='Start rotation').wait_for()
    phone.evaluate("""async () => {
        const {map} = await import('./world-assets/globe.js');
        map.jumpTo({center:[4,17], zoom:2.2});
        window.globeCanvas = map.getCanvas();
        window.globeState = () => [
            map.getCanvas() === globeCanvas, map.getCenter().toArray(), map.getZoom(),
            getComputedStyle(globeCanvas).filter, getComputedStyle(document.querySelector('#globe')).backgroundImage,
            getComputedStyle(document.querySelector('#topbar')).backgroundImage
        ];
    }""")
    pin = phone.locator('#pins .place[aria-label="North"]')
    pin.wait_for()
    state = phone.evaluate('globeState()')
    phone.get_by_role('link', name='Full map').tap()
    phone.locator('#explore').wait_for(state='hidden')
    assert phone.evaluate('globeState()') == state
    assert not phone.locator('#reports:visible,#controls:visible,.traffic:visible,.view-camera:visible').count()
    phone.get_by_role('button', name='Start rotation').wait_for()
    for w, height in ((320, 568), (844, 390), (1366, 768)):
        phone.set_viewport_size(dict(width=w, height=height))
        assert phone.locator('#map').evaluate('''el => {
            const r = el.getBoundingClientRect();
            return r.width === innerWidth && r.bottom === innerHeight;
        }''')
    pin.tap()
    phone.locator('#open-region').wait_for()
    assert phone.locator('#open-region').inner_text() == 'Open North map'
    phone.go_back()
    phone.locator('#explore').wait_for(state='hidden')
    phone.go_back()
    phone.locator('#explore').wait_for()


@pytest.mark.browser
def test_world_themes(home, phone):
    from test_sitrep_site import build

    folder, url = home
    db, _ = build(folder / 'region')
    db.close()
    phone.goto(url + '?simple')
    compact = '''button => button.offsetWidth >= 44 && button.offsetHeight >= 44 &&
        button.querySelector('svg').clientWidth === 16'''
    assert phone.locator('#world-theme').evaluate(compact)
    phone.get_by_role('button', name='Use day theme').tap()
    phone.get_by_role('link', name='Full map').tap()
    phone.wait_for_url(url + '?simple#map')
    phone.reload()
    phone.get_by_role('button', name='Use night theme').wait_for()
    assert not phone.locator('#explore').is_visible()
    assert phone.get_by_role('link', name='Globe').get_attribute('href') == './#map'
    assert phone.locator('html').get_attribute('data-day') is not None
    phone.locator('#open-sky').tap()
    phone.set_viewport_size(dict(width=320, height=568))
    assert phone.locator('#sky-theme').evaluate(compact)
    for selector in ('#sky-viewer header', '#sky-tools'):
        assert phone.locator(selector).evaluate('el => el.scrollWidth <= el.clientWidth && el.clientWidth <= innerWidth')
    phone.locator('#sky-viewer header #sky-theme').tap()
    assert phone.locator('html').get_attribute('data-day') is None
    phone.locator('#sky-close').tap()
    phone.get_by_role('button', name='Use day theme').wait_for()
    phone.wait_for_url(url + '?simple#map')
    other = phone.context.new_page()
    other.goto(url + 'region/?simple')
    land = other.locator('.simple-map>g:first-child')
    land.wait_for(state='attached')
    night = land.evaluate('el => getComputedStyle(el).fill')
    other.get_by_role('button', name='Use day theme').click()
    assert land.evaluate('el => getComputedStyle(el).fill') != night
    phone.get_by_role('button', name='Use night theme').wait_for()
    phone.get_by_role('link', name='Explore', exact=True).tap()
    phone.locator('#explore').wait_for()
    assert phone.locator('html').get_attribute('data-day') is not None
    phone.goto(url + '?simple#full')
    phone.locator('#world-toggle').tap()
    phone.locator('#night').tap()
    phone.get_by_role('button', name='Use night theme').tap()
    assert phone.locator('#night').get_attribute('aria-pressed') == 'false'
    assert phone.locator('#world-options').is_hidden()
    other.get_by_role('button', name='Use day theme').wait_for()
    assert land.evaluate('el => getComputedStyle(el).fill') == night
    other.close()


@pytest.mark.browser
def test_theme_without_storage(home, phone):
    _, url = home
    phone.add_init_script("Object.defineProperty(window,'localStorage',{get(){throw Error()}})")
    phone.goto(url + '?simple')
    phone.locator('#world-theme').tap()
    phone.locator('#open-sky').tap()
    phone.get_by_role('dialog').get_by_role('button', name='Use night theme').tap()
    phone.locator('#sky-close').tap()
    phone.get_by_role('button', name='Use day theme').wait_for()


@pytest.mark.browser
def test_globe_rotation(home, phone):
    _, url = home
    phone.emulate_media(reduced_motion='reduce')
    phone.goto(url)
    play = phone.get_by_role('button', name='Start rotation')
    play.wait_for()
    pin = phone.locator('#pins .place[aria-label="North"]')
    pin.wait_for()
    start = pin.bounding_box()['x']
    play.tap()
    phone.get_by_role('link', name='Full map').tap()
    phone.locator('#explore').wait_for(state='hidden')
    phone.get_by_role('button', name='Use day theme').tap()
    phone.wait_for_function("""x => Math.abs(document.querySelector('#pins [aria-label="North"]')
        .getBoundingClientRect().x-x) > 0.3""", arg=start)
    phone.get_by_role('button', name='Pause rotation').tap()
    play.wait_for()
    play.tap()
    pin.tap()
    play.wait_for()
    phone.locator('#open-region').wait_for()


@pytest.mark.browser
def test_explorer_location(home, phone):
    _, url = home
    phone.context.set_geolocation(dict(latitude=52.52, longitude=13.405))
    phone.context.grant_permissions(['geolocation'])
    phone.goto(url + '?simple')
    expect = pytest.importorskip('playwright.sync_api').expect
    expect(phone.locator('#flat .land')).to_have_attribute('transform', re.compile(r'scale\((?:[2-9]|1\.[6-9])'))
    phone.locator('#open-sky').tap()
    phone.locator('#sky-coordinates').filter(has_text='52.52 N').wait_for()
    phone.locator('#sky-close').tap()
    phone.context.set_geolocation(dict(latitude=47.61, longitude=-122.33))
    phone.get_by_role('button', name='Center on my location').tap()
    phone.locator('#world-actions [aria-busy]').wait_for(state='detached')
    phone.locator('#open-sky').tap()
    phone.locator('#sky-coordinates').filter(has_text='47.61 N').wait_for()


@pytest.mark.browser
def test_notices_without_boundaries(home, phone):
    folder, url = home
    update(folder / 'zz', [], airspace=dict(firs=[], notices=[dict(id='notice')], sources=[]))
    phone.goto(url + '?simple')
    phone.get_by_role('button', name='Layers', exact=True).tap()
    phone.locator('.destination').filter(has_text='Flight notices').tap()
    assert phone.locator('#open-region').get_attribute('href') == url + 'zz/?simple'


@pytest.mark.browser
def test_restriction_without_fir(home, phone):
    folder, url = home
    now = int(time.time())
    source = dict(id='faa-index', success=now, interval=3600)
    geometry = dict(type='Polygon', coordinates=[[[-8, 8], [8, 8], [8, 24], [-8, 24], [-8, 8]]])
    area = dict(number='A0001/24', title='Test area', source=source['id'], status='active',
                prohibition=True, geometry=geometry, starts=now-120, ends=now+3600)
    old = dict(area, number='A0002/24', status='withdrawn', ended_at=now-60)
    update(folder / 'xx', [], airspace=dict(firs=[], notices=[old, area], sources=[source]))
    phone.goto(url + '?simple#full')
    shape = phone.locator('#world-limits svg.in-force')
    shape.wait_for()
    assert shape.get_attribute('data-notice') == area['number']
    assert phone.locator('#world-limits path').count() == 1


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
    phone.locator('#explore button[aria-label="Layers"]').tap()
    phone.get_by_text('Tracking board', exact=True).tap()
    phone.locator('#board-health').filter(has_text='Feeds current 2/4').wait_for()


def publish_orbits(folder, phone, days=0, ids=('99999', '99998')):
    from sitrep import orbits
    from test_sitrep_orbits import FIRST, SECOND, checksum

    def satellite(name, number, node):
        first = checksum(FIRST.replace('99999', number))
        second = SECOND.replace('99999', number).replace('170.0000', node).replace('320.0000', '346.0000')
        row = orbits._read(dict(name=name, l1=first, l2=checksum(second)))
        return dict(row, catalog='visual', fetched=row['epoch'])

    north = satellite('North test', ids[0], '  2.0000')
    east = satellite('East test', ids[1], ' 55.0000')
    update(folder / 'xx', [], orbits=[north])
    update(folder / 'yy', [], orbits=[north, east])
    phone.add_init_script('Date.now = () => %d' % ((north['epoch'] + days * 86400) * 1000))


@pytest.mark.browser
def test_satellites_in_explorer(home, phone):
    folder, url = home
    publish_orbits(folder, phone)
    phone.goto(url + '?simple')
    phone.locator('#explore input').fill('orbit')
    phone.locator('.destination').filter(has_text='Orbital objects').tap()
    phone.locator('#sky-close').tap()
    phone.locator('#explore button[aria-label="Layers"]').tap()
    phone.locator('#destinations').get_by_text('Satellites', exact=True).tap()
    phone.wait_for_url(url + '?simple#full')
    assert phone.locator('#visible-satellites').get_attribute('aria-pressed') == 'true'
    phone.locator('#sky-layer').wait_for(state='attached')


@pytest.mark.browser
def test_watch_world_satellite(home, phone):
    folder, url = home
    publish_orbits(folder, phone)
    phone.goto(url + '?simple')
    phone.locator('#open-sky').tap()
    viewer = phone.locator('#sky-viewer')
    viewer.wait_for()
    marker = phone.locator('#sky-map button[data-norad]').first
    marker.tap()
    follow = phone.locator('#sky-follow')
    previous = follow.get_attribute('aria-pressed')
    follow.tap()
    assert {previous, follow.get_attribute('aria-pressed')} == {'true', 'false'}
    assert viewer.evaluate('el => el.scrollWidth <= el.clientWidth')
    phone.locator('#sky-close').tap()
    viewer.wait_for(state='hidden')
    phone.locator('#explore').wait_for()


@pytest.mark.browser
def test_world_orbit_catalog(home, phone):
    expect = pytest.importorskip('playwright.sync_api').expect
    folder, url = home
    publish_orbits(folder, phone)
    phone.set_viewport_size(dict(width=1200, height=775))
    phone.goto(url + '?simple#satellites')
    catalog = phone.locator('#sky-catalog button[data-norad]')
    expect(catalog).to_have_count(2)
    query = phone.locator('#sky-search')
    for text in ['99998', 'east']:
        query.fill(text)
        expect(catalog).to_have_count(1)
        expect(catalog).to_have_attribute('data-norad', '99998')
    catalog.tap()
    phone.locator('#sky-name').filter(has_text='East test').wait_for()
    link = phone.locator('#sky-record a')
    assert link.get_attribute('href') == 'https://celestrak.org/NORAD/elements/table.php?CATNR=99998'
    assert link.get_attribute('rel') == 'noopener noreferrer'
    query.clear()
    site = phone.locator('#sky-site')
    site.select_option(site.locator('option').filter(has_text='North').get_attribute('value'))
    phone.locator('#sky-horizon').tap()
    expect(catalog).to_have_count(1)
    expect(catalog).to_have_attribute('data-norad', '99999')


@pytest.mark.browser
def test_satellite_sources(home, phone):
    folder, url = home
    publish_orbits(folder, phone)
    phone.set_viewport_size(dict(width=320, height=600))
    phone.goto(url + '?simple#satellites')
    phone.locator('#sky-browse').tap()
    phone.locator('#sky-search').fill('2026-001a')
    phone.locator('#sky-catalog button[data-norad="99998"]').tap()
    phone.locator('#sky-sources').tap()
    refs = phone.locator('#sky-references')
    assert refs.is_visible()
    assert refs.locator('#sky-codes').text_content() == 'NORAD 99998 / COSPAR 2026-001A'
    links = refs.locator('a').evaluate_all('links => links.map(a => [a.href,a.rel,a.target])')
    assert all((rel, target) == ('noopener noreferrer', '_blank') for _, rel, target in links)
    assert links[1][0] == 'https://www.heavens-above.com/SatInfo.aspx?satid=99998'
    assert links[3][0] == 'https://sattrackcam.blogspot.com/search?q=2026-001A'
    assert refs.evaluate('e => e.scrollWidth <= e.clientWidth')
    phone.locator('#sky-done').tap()
    assert not refs.is_visible()
    assert phone.locator('#sky-name').text_content() == 'East test'


@pytest.mark.browser
def test_satellite_owner_filters(home, phone):
    from test_prepare_world import sample_gcat
    from test_sitrep_omm import SAMPLE, table

    folder, url = home
    publish_orbits(folder, phone)
    gcat = sample_gcat(folder.parent / 'gcat')
    source = folder.parent / 'active.csv'
    source.write_bytes(table(dict(SAMPLE, NORAD_CAT_ID='100001')))
    prepare_world.build(folder, None, gcat=gcat, active_orbits=source)
    phone.goto(url + '?simple#satellites')
    phone.locator('#sky-browse').tap()
    country = phone.locator('#sky-country')
    sector = phone.locator('#sky-sector')
    country.select_option('East')
    assert phone.locator('#sky-total').text_content() == '1'
    for role in ['B', 'D']:
        sector.select_option(role)
        assert phone.locator('#sky-catalog button').get_attribute('data-norad') == '99999'
    phone.locator('#sky-catalog button').tap()
    phone.locator('#sky-sources').tap()
    values = phone.locator('#sky-references dd').all_text_contents()
    assert values == ['A & B', 'East', 'Commercial + Defense']
    phone.locator('#sky-done').tap()
    phone.locator('#sky-browse').tap()
    country.select_option('')
    sector.select_option('?')
    assert phone.locator('#sky-total').text_content() == '0'
    sector.select_option('!')
    assert phone.locator('#sky-catalog button').get_attribute('data-norad') == '99998'
    phone.locator('#sky-catalog button').tap()
    phone.locator('#sky-sources').tap()
    refs = phone.locator('#sky-references')
    assert 'ID conflict / GCAT 2026-002B' in refs.text_content()
    assert not refs.locator('dd').count()
    phone.locator('#sky-done').tap()
    phone.locator('#sky-browse').tap()
    sector.select_option('C')
    phone.locator('#sky-all').tap()
    phone.locator('#sky-catalog button[data-norad="A0001"]').wait_for()
    phone.locator('#sky-search').fill('A & B')
    assert phone.locator('#sky-total').text_content() == '1'


@pytest.mark.browser
def test_world_orbit_access_change(home, phone):
    folder, url = home
    publish_orbits(folder, phone)
    phone.goto(url + '?simple#satellites')
    phone.locator('#sky-map button[data-norad]').first.wait_for()
    phone.route('**/data/latest.json', lambda route: route.fulfill(status=403))
    phone.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    phone.locator('#sky-message').filter(has_text='No orbit data').wait_for()
    assert not phone.locator('#sky-viewer button[data-norad]').count()
    text = phone.locator('#sky-viewer').text_content()
    assert 'North test' not in text and 'East test' not in text
    assert not phone.locator('#sky-record a').count()


@pytest.mark.browser
@pytest.mark.parametrize('days', [None, 8, 31])
def test_world_orbit_age(home, phone, days):
    folder, url = home
    if days:
        publish_orbits(folder, phone, days)
    phone.goto(url + '?simple#satellites')
    markers = phone.locator('#sky-map button[data-norad]')
    if days == 8:
        phone.locator('#sky-source').filter(has_text='Stale').wait_for()
        markers.first.wait_for()
    else:
        message = 'Orbit data expired' if days else 'No orbit data'
        phone.locator('#sky-message').filter(has_text=message).wait_for()
        assert not markers.count()


@pytest.mark.browser
def test_world_orbit_picks(home, phone):
    from test_sitrep_omm import SAMPLE, table

    folder, url = home
    publish_orbits(folder, phone)
    group = folder.parent / 'picks.json'
    group.write_text(json.dumps(dict(label='Test group', ids=[99999, 100000])))
    source = folder.parent / 'active.csv'
    source.write_bytes(table(*(dict(SAMPLE, NORAD_CAT_ID=str(100000+i)) for i in range(401))))
    prepare_world.build(folder, None, active_orbits=source, orbit_picks=group)
    phone.goto(url + '?simple#satellites')
    picks = phone.locator('#sky-picks')
    picks.filter(has_text='Test group1').wait_for()
    marker = phone.locator('#sky-markers .pick')
    assert 'Test group' in marker.get_attribute('aria-label')
    picks.tap()
    assert phone.locator('#sky-markers button').count() == 1
    picks.tap()
    phone.locator('#sky-browse').tap()
    phone.locator('#sky-all').tap()
    phone.locator('#sky-total').filter(has_text='401').wait_for()
    assert marker.get_attribute('data-norad') == 'A0000'
    assert 'Test group' in phone.locator('#sky-catalog .pick').text_content()
    phone.locator('#sky-dismiss').tap()
    picks.tap()
    assert phone.locator('#sky-total').text_content() == '1'
    assert '100000' in phone.locator('#sky-id').text_content()


@pytest.mark.browser
def test_world_orbit_full_catalog(home, phone):
    from test_sitrep_omm import SAMPLE, table

    folder, url = home
    publish_orbits(folder, phone)
    source = folder.parent / 'active.csv'
    source.write_bytes(table(*(dict(SAMPLE, NORAD_CAT_ID=str(100000+i), OBJECT_NAME='Object '+str(i))
                               for i in range(410))))
    prepare_world.build(folder, None, active_orbits=source)
    downloads = []
    phone.on('request', lambda request: downloads.append(request.url) if request.url.endswith('/active.txt') else None)
    phone.goto(url + '?simple#satellites')
    phone.locator('#sky-browse').tap()
    phone.locator('#sky-total').filter(has_text='2').wait_for()
    assert not downloads
    phone.locator('#sky-all').tap()
    phone.locator('#sky-total').filter(has_text='410').wait_for()
    assert phone.locator('#sky-catalog button').count() == 80
    assert phone.locator('#sky-map button').count() < 30
    phone.locator('#sky-more').tap()
    phone.locator('#sky-pages span').filter(has_text='2 / 6').wait_for()
    phone.locator('#sky-search').fill('100409')
    phone.locator('#sky-catalog button[data-norad="A0409"]').tap()
    phone.locator('#sky-name').filter(has_text='Object 409').wait_for()
    assert phone.locator('#sky-record a').get_attribute('href').endswith('?CATNR=100409')
    assert phone.locator('#sky-follow').get_attribute('aria-pressed') == 'true'
    phone.locator('#sky-locate').tap()
    box = phone.locator('#sky-map').bounding_box()
    phone.touchscreen.tap(box['x'] + box['width']/2, box['y'] + box['height']/2)
    assert phone.locator('#sky-site').input_value() == 'point'
    phone.locator('#sky-site').select_option('0')
    phone.locator('#sky-site').select_option('point')
    phone.route('**/data/latest.json', lambda route: route.fulfill(status=403))
    phone.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    phone.locator('#sky-message').filter(has_text='No orbit data').wait_for()
    assert 'Object 409' not in phone.locator('#sky-viewer').text_content()
    assert downloads == [url + 'world-assets/active.txt']


@pytest.mark.browser
def test_world_orbit_catalog_error(home, phone):
    folder, url = home
    publish_orbits(folder, phone)
    page = folder / 'index.html'
    page.write_text(page.read_text().replace('id="map"', 'id="map" data-active-orbits'))
    phone.route('**/active.txt', lambda route: route.fulfill(body='[{}]'))
    phone.goto(url + '?simple#satellites')
    phone.locator('#sky-browse').tap()
    phone.locator('#sky-all').tap()
    phone.locator('#sky-load').filter(has_text='Catalog unavailable').wait_for()
    phone.locator('#sky-total').filter(has_text='2').wait_for()
    assert phone.locator('#sky-all').get_attribute('aria-pressed') == 'false'


@pytest.mark.browser
def test_world_orbit_refresh(home, phone):
    from test_sitrep_omm import SAMPLE, table

    folder, url = home
    publish_orbits(folder, phone)
    source = folder.parent / 'active.csv'

    def publish_catalog(name):
        source.write_bytes(table(dict(SAMPLE, NORAD_CAT_ID='100409', OBJECT_NAME=name)))
        prepare_world.build(folder, None, active_orbits=source)

    publish_catalog('Original')
    phone.set_viewport_size(dict(width=1200, height=775))
    phone.goto(url + '?simple#satellites')
    phone.locator('#sky-all').tap()
    phone.locator('#sky-catalog button[data-norad="A0409"]').tap()
    phone.locator('#sky-name').filter(has_text='Original').wait_for()
    publish_catalog('Updated')
    phone.evaluate('''() => {
        const first = Date.now();
        Date.now = () => first + 183*60000;
        document.dispatchEvent(new Event('visibilitychange'));
    }''')
    phone.locator('#sky-name').filter(has_text='Updated').wait_for()
    assert phone.locator('#sky-follow').get_attribute('aria-pressed') == 'true'
    phone.route('**/active.txt', lambda route: route.fulfill(status=403))
    phone.evaluate('''() => {
        const second = Date.now();
        Date.now = () => second + 183*60000;
        document.dispatchEvent(new Event('visibilitychange'));
    }''')
    phone.locator('#sky-load').filter(has_text='Catalog unavailable').wait_for()
    assert 'Updated' not in phone.locator('#sky-viewer').text_content()
