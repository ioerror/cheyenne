from pathlib import Path
from urllib.parse import urlsplit

import pytest

from test_board import browser as board_browser

browser = board_browser
pytestmark = pytest.mark.browser
WEB = Path(__file__).resolve().parents[1] / 'web'
ORIGIN = 'http://127.0.0.1:8642'
BASE = '/dynamic/board/'


@pytest.fixture
def workspace(browser):
    context = browser.new_context(viewport={'width': 390, 'height': 820}, has_touch=True)
    page = context.new_page()
    page.set_default_timeout(10000)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.add_init_script("localStorage.setItem('cheyenne:world-theme','day')")

    def serve(route):
        path = urlsplit(route.request.url).path
        if not route.request.url.startswith(ORIGIN + '/') or route.request.method != 'GET':
            errors.append(route.request.url)
            return route.abort()
        if path == BASE + 'cam.html':
            html = (WEB / 'cam.html').read_text().replace('<html ', '<html data-hosted ')
            return route.fulfill(content_type='text/html', body=html, headers={
                'Content-Security-Policy': "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:"})
        if path == BASE:
            html = (WEB / 'index.html').read_text().replace('<html ', '<html data-hosted ')
            return route.fulfill(content_type='text/html', body=html)
        if path.endswith('/land.geojson'):
            return route.fulfill(json={'type': 'MultiPolygon', 'coordinates': []})
        if path == BASE + 'api/ais/areas':
            return route.fulfill(json={'areas': []})
        if path == BASE + 'api/quakes':
            return route.fulfill(json={'type': 'FeatureCollection', 'features': []})
        if path == BASE + 'api/tle':
            return route.fulfill(json={'sats': [], 'fetchedAt': '2026-03-05T00:00:00Z'})
        if not path.startswith(BASE) or path.startswith(BASE + 'api/'):
            errors.append(path)
            return route.fulfill(status=404, json={'error': 'Unknown path'})
        return route.fulfill(path=WEB / path[len(BASE):])

    page.route('**/*', serve)
    page.goto(ORIGIN + BASE + '#ll=22,-80&z=6&tgt=-80,22&item=Example&back=%2Fdynamic%2Fworld%2Fdemo%2F%3Fx%3D1%23report')
    page.wait_for_function('window.cheyenne')
    page.wait_for_selector('#boot', state='detached')
    try:
        yield page
    finally:
        context.close()
    assert not errors


def test_board_keeps_the_region_and_focus(workspace):
    page = workspace
    assert page.locator('.brand a').get_attribute('href') == '/dynamic/world/demo/?x=1#report'
    assert page.locator('html').get_attribute('data-day') is not None
    assert page.evaluate('window.cheyenne.S.target') == [-80, 22]
    assert not page.locator('#tab-intel').is_visible()
    page.click('#mnav [data-analysis]')
    assert 'Example' in page.text_content('#analysis')
    assert 'null' not in page.text_content('#analysis').lower()
    page.keyboard.press('Escape')
    assert not page.is_visible('#analysis')
    assert page.evaluate("document.activeElement.matches('#mnav [data-analysis]')")
    page.click('#mnav [data-analysis]')
    page.click('#analysis button:text("Clear focus")')
    page.wait_for_function("!location.hash.includes('tgt=')")
    assert 'back=' in page.url
    assert page.evaluate("""async () => {
      const { boardContext } = await import('./js/workspace.js');
      return ['//test.invalid/', '/dynamic/world/../ops/', 'https://test.invalid/']
        .every(url => boardContext('#back=' + encodeURIComponent(url)).back === null);
    }""")


def choose(page, section, label):
    page.click('#mnav [data-analysis]')
    page.locator('#analysis summary', has_text=section).click()
    page.locator('#analysis button', has_text=label).click()


def test_imagery_search_uses_the_focus(workspace):
    page = workspace
    queries = []

    def archive(route):
        queries.append(urlsplit(route.request.url).query)
        route.fulfill(json={'events': [], 'scenes': [], 'sources': []})

    page.route('**/api/opendata?*', archive)
    choose(page, 'Imagery', 'Find scenes')
    page.wait_for_function('window.cheyenne.S.resultMeta.aoi')
    assert len(queries) == 1
    assert 'bbox=-80.005' in queries[0]
    assert page.evaluate('window.cheyenne.S.resultMeta.aoi') == {'type': 'point', 'lat': 22, 'lon': -80}
    assert page.is_visible('#sect-scan')


def test_compare_archived_images(workspace):
    page = workspace
    ring = [[-81, 21], [-79, 21], [-79, 23], [-81, 23], [-81, 21]]
    scenes = [{'id': str(day), 'plat': 'Sensor', 't': 1700000000000 + day * 86400000,
               'src': 'maxar', 'geom': {'type': 'Polygon', 'coordinates': [ring]},
               'bbox': [-81, 21, -79, 23]} for day in range(2)]
    page.route('**/api/opendata?*', lambda route: route.fulfill(json={
        'events': [], 'scenes': scenes, 'sources': []}))
    choose(page, 'Imagery', 'Find scenes')
    page.wait_for_function('window.cheyenne.S.results.length === 2')
    choose(page, 'Images (2)', 'Compare dates')
    assert page.input_value('#sect-compare [aria-label="before scene"]') == '0'
    assert page.input_value('#sect-compare [aria-label="after scene"]') == '1'


def test_radar_tools_use_the_focus_and_token_status(workspace):
    page = workspace
    page.route('**/api/nisar/status', lambda route: route.fulfill(json={'token': False}))
    page.evaluate('''async () => {
      const {setTargetArea} = await import('./js/mission.js');
      setTargetArea([[-80,22],[-79.99,22],[-80,22.01],[-80,22]]);
    }''')
    choose(page, 'Radar', 'NISAR change')
    page.wait_for_selector('#sect-ccd')
    assert page.evaluate('window.cheyenne.S.active') == 'nisar'
    page.wait_for_function("!document.querySelector('#sect-ccd').textContent.includes('CHECKING EARTHDATA')")
    assert page.evaluate("async () => (await import('./js/ccd.js')).ccd.half") == 'focus'
    assert page.evaluate("async () => (await import('./js/ccd.js')).ccd.status.token") is False


def test_environment_uses_complete_intervals_across_new_year(workspace):
    page = workspace
    choose(page, 'Environment', 'Vegetation')
    assert page.is_visible('#sect-ndvi')
    assert page.evaluate('''async () => {
      const {ndviPlan} = await import('./js/trends.js');
      return [2024, 2025, 2027].every(year => {
        const at = Date.UTC(year, 0, 1, 21);
        const plan = ndviPlan('terra', 1, 5, at, at);
        const jan = plan.shown.filter(c => c.date.slice(5, 7) === '01');
        return jan.length === 2 && jan[0].date.endsWith('-01-01') && jan[1].date.endsWith('-01-17')
          && plan.shown.every(c => c.t + 16 * 86400000 <= at)
          && plan.base.length === plan.shown.length * 5;
      });
    }''')
    choose(page, 'Environment', 'Night lights')
    assert page.is_visible('#sect-lights')


def test_reports_use_the_source_link_without_monitor_commands(workspace):
    page = workspace
    report = {'title': 'Source report', 'url': 'https://example.test/article', 'k': 'a', 'ch': 'Sample',
              't': 1700000000000, 'places': [], 'cat': 'other'}
    requests = []

    def reports(route):
        requests.append(route.request.method)
        route.fulfill(json={'enabled': True, 'posts': [report], 'seq': 1,
                            'channels': [{'name': 'Sample', 'title': 'Test', 'group': 'Region'}],
                            'status': {'extract': 'OK'}})

    page.route('**/api/intel?*', reports)
    choose(page, 'Sources', 'Reports')
    page.click('#intel-body .irow')
    assert page.locator('#picker a').get_attribute('href') == report['url']
    assert page.text_content('#picker .i-sum') == report['title']
    assert not page.locator('#picker a[href*="t.me/"]').count()
    page.click('#picker .x')
    page.click('#intel-head button')
    assert requests == ['GET']


def test_missions_show_planned_passes_separately(workspace):
    page = workspace
    page.route('**/api/plans?*', lambda route: route.fulfill(json={'features': [{
        'properties': {'id': 'S2', 'platform': 'sentinel-2a', 'datetime': '2030-01-02T00:00:00Z',
                       'end': '2030-01-02T00:01:00Z'},
        'geometry': {'type': 'Polygon', 'coordinates': [[[-81, 21], [-79, 21], [-80, 23], [-81, 21]]]},
    }]}))
    page.evaluate('window.cheyenne.clock.set(Date.UTC(2030, 0, 1))')
    choose(page, 'Missions', 'Find passes')
    page.wait_for_selector('#sect-passes .res')
    assert page.evaluate('window.cheyenne.S.results[0].kind') == 'planned'
    choose(page, 'Missions', 'Next planned pass')
    assert page.evaluate('window.cheyenne.S.selected').startswith('plan:')
    assert page.evaluate('Math.abs(window.cheyenne.clock.now() - Date.UTC(2030, 0, 2) + 45000)') < 10000


def test_analyze_event_sets_the_focus_and_utc_interval(workspace):
    page = workspace
    page.evaluate('''async () => {
      const {openQuake} = await import('./js/quakes.js');
      openQuake('event', 100, 100, {
        m: 4, lat: 10, lon: 12, type: 'earthquake', place: 'Test',
        url: 'https://example.test/event', t: Date.UTC(2024, 1, 29, 23, 58),
      });
    }''')
    assert 'DEPTH' not in page.text_content('#picker .facts')
    page.click('#picker button:text-is("ANALYZE")')
    assert page.is_visible('#analysis')
    assert page.evaluate('window.cheyenne.S.target') == [12, 10]
    assert page.evaluate('window.cheyenne.S.from') == '2024-02-28'
    assert page.evaluate('window.cheyenne.S.to') == '2024-03-01'
    assert page.evaluate('window.cheyenne.clock.live') is False
    assert 'Test' in page.text_content('#analysis p')


def test_alerts_skip_old_and_duplicate_aircraft(workspace):
    page = workspace
    now = page.evaluate('Date.now() / 1000')
    ac = [{'n': 'Test ' + str(age), 'x': str(age), 't': now - age, 'lo': -80, 'la': 22,
           'k': 1, 'e': 'Emergency', 'g': False} for age in [0, 3600]]
    page.route('**/api/adsb?*', lambda route: route.fulfill(json={
        'now': now, 'ac': ac, 'meta': {'status': 'RECEIVING', 'inView': 2, 'tracked': 2,
                                      'feeds': [], 'attribution': []}}))
    page.click('#mnav [data-analysis]')
    page.click('#analysis summary:text("Alerts")')
    page.get_by_label('Earthquake threshold').select_option('6')
    assert page.get_by_label('Squawks').count() == 0
    page.evaluate("async () => (await import('./js/adsb.js')).aircraftAlerts(true)")
    page.wait_for_selector('#alerts .air')
    page.evaluate('''async () => {
      const {aircraftAlerts} = await import('./js/adsb.js');
      aircraftAlerts(false);
      aircraftAlerts(true);
    }''')
    assert page.locator('#alerts .air').count() == 0
    assert page.evaluate("JSON.parse(localStorage.getItem('cy-quake-alerts')).th") == 6
    assert page.evaluate("localStorage.getItem('cheyenne:air-alerts')") == 'on'


def test_touch_tools_share_the_original_timeline(workspace):
    page = workspace
    page.set_viewport_size({'width': 320, 'height': 568})
    page.click('#mnav [data-analysis]')
    page.click('#analysis summary:text("Map tools")')
    assert page.is_visible('#analysis #timeline-canvas')
    assert page.evaluate('''() => {
      const dialog = document.querySelector('#analysis');
      return dialog.scrollWidth <= dialog.clientWidth;
    }''')
    page.get_by_label('Board time in UTC').fill('2025-11-12T13:14')
    page.click('#analysis button:text("Set UTC")')
    page.wait_for_selector('#bottombar #timeline', state='attached')
    assert page.evaluate('Math.abs(window.cheyenne.clock.now() - Date.UTC(2025, 10, 12, 13, 14))') < 10000
    choose(page, 'Map tools', 'Start here')
    page.wait_for_selector('#picker textarea')
    assert page.evaluate("async () => (await import('./js/annotations.js')).notes.items[0].coords") == [[-80, 22]]


def test_desktop_tools_leave_the_footer_in_place(workspace):
    page = workspace
    page.set_viewport_size({'width': 1440, 'height': 900})
    page.click('#btn-options')
    page.click('#options-menu [data-analysis]')
    assert page.is_visible('#bottombar #timeline')
    page.click('#analysis summary:text("Sources")')
    assert page.locator('#analysis a').get_attribute('href') == BASE + 'ops/?region=demo'
    page.click('#analysis summary:text("Map tools")')
    page.click('#analysis button:text("Day / night")')
    assert page.evaluate("localStorage.getItem('cheyenne:world-theme')") == 'night'


def test_polygon_without_a_target_and_operations_link(workspace):
    page = workspace
    page.goto(ORIGIN + BASE + '?region=demo#ll=11,11&z=18&area=10,10;12,10;12,12;10,12&back=/dynamic/world/demo/')
    page.wait_for_function('window.cheyenne')
    assert page.evaluate('window.cheyenne.S.target') == [11, 11]
    ring = page.evaluate('window.cheyenne.S.targetArea')
    assert len(ring) == 5 and ring[0] == ring[-1]
    assert page.evaluate('window.cheyenne.map.getZoom()') == 17
    page.click('#mnav [data-analysis]')
    page.click('#analysis summary:text("Sources")')
    assert page.locator('#analysis a').get_attribute('href') == BASE + 'ops/?region=demo'


def test_camera_respects_consent_and_the_script_policy(workspace):
    page = workspace
    page.goto(ORIGIN + BASE + 'cam.html#demo')
    assert page.is_visible('#media button')
    page.route('**/api/cams/cam?*', lambda route: route.fulfill(status=503, json={'error': 'No camera'}))
    page.click('#media button')
    page.wait_for_selector('#media :text("CAMERA UNAVAILABLE")')
    assert 'online=1#demo' in page.url
