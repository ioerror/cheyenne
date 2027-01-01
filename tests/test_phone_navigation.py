from pathlib import Path
from urllib.parse import urlsplit

import pytest

from test_board import browser as board_browser

browser = board_browser
pytestmark = pytest.mark.browser
ROOT = Path(__file__).resolve().parents[1]
ORIGIN = 'http://127.0.0.1:8642'


def test_phone_board_starts_offline(browser):
    context = browser.new_context(viewport={'width': 390, 'height': 850})
    page = context.new_page()
    unexpected = []
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def serve(route):
        url = urlsplit(route.request.url)
        path = url.path
        if not route.request.url.startswith(ORIGIN + '/'):
            unexpected.append(route.request.url)
            return route.abort()
        if path == '/':
            html = (ROOT / 'web/index.html').read_text().replace('<html ', '<html data-phone ')
            return route.fulfill(content_type='text/html', body=html)
        if path == '/api/phone':
            return route.fulfill(json={'online': False})
        if path.endswith('/land.geojson'):
            return route.fulfill(json={'type': 'MultiPolygon', 'coordinates': []})
        if path == '/api/ais/areas':
            return route.fulfill(json={'areas': []})
        if path.startswith('/api/'):
            unexpected.append(path)
            return route.fulfill(status=503, json={'error': 'Offline'})
        return route.fulfill(path=ROOT / 'web' / path.lstrip('/'))

    try:
        page.route('**/*', serve)
        page.add_init_script("localStorage.setItem('cheyenne.guide','seen')")
        page.goto(ORIGIN + '/#eq=day-4.5&air=on&cam=live')
        page.wait_for_function('window.cheyenne')
        assert page.locator('.brand a').get_attribute('href') == '/dynamic/world/'
        assert page.locator('#phone-network input').is_checked() is False
        assert page.evaluate("!!window.cheyenne.map.getSource('cy-sats')")
        assert not unexpected
        assert not errors
    finally:
        context.close()


@pytest.mark.parametrize('phone', [False, True])
def test_watch_credentials(browser, phone):
    page = browser.new_page()
    posts = []

    def serve(route):
        name = urlsplit(route.request.url).path.split('/')[-1]
        if name == 'change.json':
            posts.append(route.request.post_data_json)
            return route.fulfill(json={})
        if name == 'data.json':
            return route.fulfill(json={'watches': [], 'records': []})
        if not name:
            html = (ROOT / 'viewer/flights.html').read_text()
            if phone:
                html = html.replace('<html ', '<html data-phone ')
            return route.fulfill(body=html, content_type='text/html')
        return route.fulfill(path=ROOT / 'viewer' / name)

    try:
        page.route('**/*', serve)
        page.goto(ORIGIN + '/dynamic/flights/')
        page.wait_for_selector('#reports p')
        page.fill('#q', 'TEST123')
        page.click('#add')
        payload = {'action': 'add', 'kind': 'flight', 'value': 'TEST123'}
        if phone:
            assert not page.locator('#writer input').count()
        else:
            page.fill('#user', 'writer')
            page.fill('#password', 'example')
            payload.update(user='writer', password='example')
        page.click('#writer button:text("Apply")')
        page.wait_for_selector('#status:text("The watchlist changed.")')
        assert posts == [payload]
    finally:
        page.close()


def test_region_requires_explicit_collection(browser):
    page = browser.new_page()
    posts = []

    def serve(route):
        path = urlsplit(route.request.url).path
        if path == '/api/phone':
            if route.request.method == 'POST':
                posts.append(route.request.post_data_json)
            return route.fulfill(json={'online': bool(posts)})
        if path == '/js/phone.js':
            return route.fulfill(path=ROOT / 'web/js/phone.js')
        html = '<html data-phone><div id="legend"></div><script type="module" src="/js/phone.js"></script></html>'
        return route.fulfill(body=html, content_type='text/html')

    try:
        page.route('**/*', serve)
        page.goto(ORIGIN + '/dynamic/world/sample/')
        page.wait_for_selector('#phone-network input:enabled')
        update = page.get_by_role('button', name='Update region')
        assert not update.is_visible() and not posts
        page.check('#phone-network input')
        update.click()
        page.wait_for_selector('#phone-network input:enabled')
        assert posts == [{'online': True}, {'region': 'sample'}]
    finally:
        page.close()
