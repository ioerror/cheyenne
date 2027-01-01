import re
from pathlib import Path
from shutil import copytree
from urllib.parse import parse_qsl, urlsplit

import pytest

from test_sitrep_site import transport_site
from tools.workspace import Workspace


@pytest.mark.browser
@pytest.mark.parametrize('phone,width', [(False, 1120), (True, 320)])
def test_workspace(site, phone, width):
    api = pytest.importorskip('playwright.sync_api')
    directory, url = site
    world = directory / 'dynamic/world'
    transport_site(world / 'sample')
    workspace = Workspace(world, directory.parent / 'private')
    assets = directory / 'dynamic/board/ops'
    copytree(Path(__file__).resolve().parents[1] / 'web/ops', assets)
    if phone:
        index = assets / 'index.html'
        index.write_text(index.read_text().replace('<html ', '<html data-phone '))

    def handle(route):
        req = route.request
        if req.method == 'POST':
            args = req.post_data_json
            assert req.headers['x-cheyenne-watch'] == '1'
            if not phone:
                assert args.pop('user') == 'writer'
                assert args.pop('password') == 'test'
            route.fulfill(json=workspace.change(args))
        else:
            route.fulfill(json=workspace.read(dict(parse_qsl(urlsplit(req.url).query))))

    with api.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport=dict(width=width, height=800), is_mobile=phone, has_touch=phone)
        page.set_default_timeout(5000)
        page.route('**/board/ops.json*', handle)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(url + 'dynamic/board/ops/?region=sample')
        api.expect(page.get_by_text('Check files')).to_be_visible()

        def apply():
            if not phone:
                page.locator('#user').fill('writer')
                page.locator('#password').fill('test')
            page.get_by_text('Apply', exact=True).click()

        view = page.locator('#view')
        view.select_option('cache')
        api.expect(page.locator('#panel a')).to_have_count(1)
        view.select_option('areas')
        page.get_by_label('Area name').fill('Port')
        page.get_by_text('Save area', exact=True).click()
        apply()
        api.expect(page.locator('#panel article')).to_contain_text('Port')
        view.select_option('reports')
        api.expect(page.locator('#panel')).to_contain_text('0 reports')
        view.select_option('traffic')
        api.expect(page.get_by_text('15 min', exact=True)).to_be_visible()
        view.select_option('sources')
        page.get_by_label('Example ADS-B').uncheck()
        page.get_by_text('Save selection', exact=True).click()
        apply()
        api.expect(page.locator('#panel a')).to_have_attribute('href', re.compile('sample-air'))
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        link = page.locator('#panel a').get_attribute('href')
        page.goto(url + 'dynamic/world/sample/?simple#' + link.split('#')[1])
        api.expect(page.locator('#map .vehicle[data-category=maritime]')).to_have_count(1)
        api.expect(page.locator('#map .vehicle[data-category=aviation]')).to_have_count(0)
        assert not errors
        browser.close()
