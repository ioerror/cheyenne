import pytest

from test_sitrep_saved_traffic_site import publish, saved_site


def compact_page(browser, directory, url, suffix, errors, snapshot=None):
    now, report = snapshot or saved_site(directory)
    report['region']['compact_controls'] = True
    publish(directory, report, now)
    page = browser.new_page(viewport=dict(width=390, height=750), is_mobile=True, has_touch=True)
    page.set_default_timeout(10000)
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.add_init_script('Date.now = () => %d' % (now * 1000))
    page.goto(url + suffix)
    page.wait_for_selector('.simple-map' if suffix else '.maplibregl-canvas')
    page.wait_for_selector('#map .vehicle')
    return page


@pytest.mark.browser
@pytest.mark.parametrize('suffix', ['?simple', ''])
def test_compact_map_controls(site, suffix):
    api = pytest.importorskip('playwright.sync_api')
    errors = []
    with api.sync_playwright() as pw:
        browser = pw.chromium.launch(args=['--enable-unsafe-swiftshader'])
        page = compact_page(browser, *site, suffix, errors)
        toggle = page.locator('#map-toggle')
        summary = page.locator('#scale #stats-toggle')
        craft = page.locator('#craft')
        period = page.locator('#periods [value="2"]')
        for selector in ('#facts', '#brief', '#legend'):
            api.expect(page.locator(selector)).to_be_hidden()
        api.expect(summary).to_be_visible()
        api.expect(summary.locator('#total-aviation')).to_have_text('3')
        api.expect(summary.locator('#total-maritime')).to_have_text('1')
        summary.tap()
        stats = page.locator('#panel .map-stats')
        api.expect(stats).to_be_visible()
        api.expect(stats.locator('.class-bar')).to_have_count(2)
        for label in ('Civilian', 'Military', 'Unknown'):
            api.expect(stats).to_contain_text(label)
        stats.locator('.aviation button.military').tap()
        api.expect(summary.locator('#total-aviation')).to_have_text('1')
        api.expect(summary.locator('#total-maritime')).to_have_text('0')
        api.expect(page.locator('#clear-stat')).to_contain_text('Military')
        page.locator('#clear-stat').tap()
        api.expect(summary.locator('#total-aviation')).to_have_text('3')
        api.expect(summary.locator('#total-maritime')).to_have_text('1')
        summary.tap()
        page.locator('#close').tap()
        api.expect(stats).to_be_hidden()
        craft.select_option('civilian')
        period.tap()
        api.expect(summary.locator('#total-aviation')).to_have_text('1')
        api.expect(summary.locator('#total-maritime')).to_have_text('1')
        page.locator('#layers').tap()
        api.expect(page.locator('#legend')).to_be_visible()
        toggle.tap()
        api.expect(toggle).to_have_attribute('aria-pressed', 'true')
        api.expect(toggle).to_be_visible()
        for selector in ('#tools', '#facts', '#legend', '#periods', '#stats-toggle'):
            api.expect(page.locator(selector)).to_be_hidden()
        api.expect(page.locator('#map .vehicle[data-kind=civilian]')).to_have_count(2)
        toggle.tap()
        api.expect(toggle).to_have_attribute('aria-pressed', 'false')
        api.expect(page.locator('#layers')).to_have_attribute('aria-expanded', 'false')
        api.expect(page.locator('#legend')).to_be_hidden()
        api.expect(craft).to_be_visible()
        api.expect(craft).to_have_value('civilian')
        api.expect(period).to_be_visible()
        api.expect(period).to_have_attribute('aria-pressed', 'true')
        api.expect(summary).to_be_visible()
        api.expect(summary.locator('#total-aviation')).to_have_text('1')
        page.keyboard.press('Escape')
        api.expect(page.locator('#events')).to_be_visible()
        toggle.tap()
        api.expect(page.locator('#events')).to_be_hidden()
        page.keyboard.press('Escape')
        api.expect(toggle).to_have_attribute('aria-pressed', 'false')
        api.expect(period).to_have_attribute('aria-pressed', 'true')
        assert not errors
        browser.close()


@pytest.mark.browser
def test_region_theme_keeps_camera(site):
    api = pytest.importorskip('playwright.sync_api')
    errors = []
    with api.sync_playwright() as pw, pw.chromium.launch(args=['--enable-unsafe-swiftshader']) as browser:
        page = compact_page(browser, *site, '', errors)
        page.evaluate("""() => {
            const proto = maplibregl.Map.prototype;
            const set = proto.setPaintProperty;
            proto.setPaintProperty = function(...args) {
                window.terrain = this;
                return set.apply(this, args);
            };
        }""")
        page.locator('#region-theme').tap()
        page.wait_for_function('window.terrain && !terrain.isMoving()')
        day = page.evaluate("terrain.getPaintProperty('land','fill-color')")
        camera = '() => [terrain.getCenter().toArray(),terrain.getZoom(),terrain.getPitch()]'
        before = page.evaluate(camera)
        page.locator('#region-theme').tap()
        assert page.evaluate("terrain.getPaintProperty('land','fill-color')") != day
        assert page.evaluate(camera) == before
        page.locator('#map-toggle').tap()
        page.locator('#region-theme').tap()
        page.locator('#map-toggle').tap()
        page.locator('.maplibregl-canvas').dispatch_event('webglcontextlost')
        page.locator('.simple-map').wait_for()
        assert page.locator('html').get_attribute('data-day') is not None
        assert not errors


@pytest.mark.browser
def test_compact_map_screen_sizes(site):
    api = pytest.importorskip('playwright.sync_api')
    errors = []
    with api.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = compact_page(browser, *site, '?simple', errors)
        assert page.locator('#map .vehicle').first.evaluate('''marker =>
            marker.offsetWidth >= 40 && marker.offsetHeight >= 40 &&
            marker.querySelector('svg').clientWidth <= 23''')
        api.expect(page.locator('#world')).to_be_hidden()
        toggle = page.locator('#map-toggle')
        for width, height in ((320, 568), (844, 390), (390, 750)):
            page.set_viewport_size(dict(width=width, height=height))
            for selector in ('#map-toggle', '#region-theme', '#layers', '#fit', '#craft', '#expand', '#stats-toggle', '#periods'):
                control = page.locator(selector)
                api.expect(control).to_be_visible()
                api.expect(control).to_be_in_viewport(ratio=1)
            api.expect(page.locator('#periods button')).to_have_count(7)
            assert page.locator('#periods').bounding_box()['height'] < 60
            assert page.locator('#periods button').evaluate_all('''buttons => buttons.every(button => {
                const box = button.getBoundingClientRect();
                return box.width > 0 && box.height > 0 && box.left >= 0 && box.right <= innerWidth &&
                    box.top >= 0 && box.bottom <= innerHeight &&
                    button.contains(document.elementFromPoint(box.x + box.width/2, box.y + box.height/2));
            })''')
            toggle.tap()
            api.expect(page.locator('#stats-toggle')).to_be_hidden()
            api.expect(toggle).to_be_in_viewport(ratio=1)
            api.expect(page.locator('#map .vehicle').first).to_be_visible()
            toggle.tap()
            api.expect(page.locator('#stats-toggle')).to_be_visible()
        assert not errors
        browser.close()


@pytest.mark.browser
@pytest.mark.parametrize('suffix', ['?simple', ''])
def test_statistics_keep_old_positions_separate(site, suffix):
    api = pytest.importorskip('playwright.sync_api')
    directory, url = site
    now, report = saved_site(directory)
    flight = next(row for row in report['events'] if row['classification'] == 'military')
    ship = next(row for row in report['events'] if row['category'] == 'maritime')
    flight['time'] = now - 150
    errors = []
    with api.sync_playwright() as pw:
        browser = pw.chromium.launch(args=['--enable-unsafe-swiftshader'])
        page = compact_page(browser, directory, url, suffix, errors, (now, report))
        summary = page.locator('#stats-toggle')
        stats = page.locator('.map-stats')
        layers = page.locator('#layers')
        layer_switch = page.locator('#hide-stale')
        stats_switch = stats.locator('#stats-hide-stale')

        def check_map(aircraft, ships, stale):
            for category, count in (('aviation', aircraft), ('maritime', ships)):
                api.expect(summary.locator('#total-' + category)).to_have_text(str(count))
                api.expect(page.locator('#map .vehicle[data-category=' + category + ']')).to_have_count(count)
            api.expect(page.locator('#map .vehicle.stale')).to_have_count(stale)

        def check_stats(category, current, stale):
            section = stats.locator('.' + category)
            api.expect(section.locator('.current-count')).to_have_text('Current ' + str(current))
            api.expect(section.locator('.stale-count')).to_have_text('Stale ' + str(stale))

        check_map(3, 1, 1)
        api.expect(page.locator('#saved-traffic')).to_be_hidden()
        summary.tap()
        check_stats('aviation', 2, 1)
        check_stats('maritime', 1, 0)
        api.expect(stats_switch).not_to_be_checked()
        stats_switch.tap()
        api.expect(stats_switch).to_be_checked()
        check_map(2, 1, 0)
        check_stats('aviation', 2, 1)
        api.expect(stats.locator('.aviation .hidden-count')).to_be_visible()
        api.expect(stats.locator('.maritime .hidden-count')).to_be_hidden()
        page.locator('#close').tap()
        page.locator('#craft').select_option('civilian')
        summary.tap()
        check_stats('aviation', 1, 0)
        api.expect(stats_switch).to_be_checked()
        page.locator('#close').tap()
        page.locator('#craft').select_option('all')
        layers.tap()
        api.expect(layer_switch).to_be_checked()
        layer_switch.tap()
        check_map(3, 1, 1)
        layer_switch.tap()
        layers.tap()
        summary.tap()
        api.expect(stats_switch).to_be_checked()
        flight['time'] = now
        ship['time'] = now - 300
        publish(directory, report, now)
        page.evaluate("window.dispatchEvent(new Event('online'))")
        check_stats('aviation', 3, 0)
        check_stats('maritime', 0, 1)
        check_map(3, 0, 0)
        stats_switch.tap()
        check_map(3, 1, 1)
        api.expect(page.locator('#map .vehicle.stale[data-category=maritime]')).to_have_count(1)
        page.locator('#close').tap()
        layers.tap()
        api.expect(layer_switch).not_to_be_checked()
        layer_switch.tap()
        layers.tap()
        page.locator('#fit').tap()
        check_map(3, 1, 1)
        summary.tap()
        api.expect(stats_switch).not_to_be_checked()
        assert not errors
        browser.close()


@pytest.mark.browser
def test_world_return(site, monkeypatch):
    from functools import partial
    from sitrep.publish import export

    api = pytest.importorskip('playwright.sync_api')
    directory, url = site
    monkeypatch.setattr('test_sitrep_site.export', partial(export, world=True))
    region = directory / 'xx'
    now, report = saved_site(region)
    report['region'].update(view_bbox=[-83, 22, -81.4, 23.9], name='A long region name')
    (directory / 'index.html').write_text('World')
    with api.sync_playwright() as pw, pw.chromium.launch() as browser:
        errors = []
        page = compact_page(browser, region, url + 'xx/', '?simple', errors, (now, report))
        world = page.locator('#world')
        for width in (390, 320, 366):
            page.set_viewport_size(dict(width=width, height=670))
            for label in ('World', 'Mundo'):
                api.expect(world).to_have_text(label)
                api.expect(world).to_be_in_viewport(ratio=1)
                assert world.locator('span').bounding_box()['width'] > 24
                assert world.bounding_box()['width'] >= 44
                api.expect(page.locator('#map-toggle')).to_be_in_viewport(ratio=1)
                theme = page.locator('#region-theme')
                api.expect(theme).to_be_in_viewport(ratio=1)
                api.expect(theme).to_have_accessible_name('Use day theme' if label == 'World' else 'Usar tema claro')
                assert page.locator('#region').bounding_box()['width'] >= 32
                assert page.locator('#area').evaluate('el => el.scrollWidth <= el.clientWidth')
                page.locator('#layers').tap()
                page.locator('#lang').tap()
                page.locator('#layers').tap()
        page.locator('#map-toggle').tap()
        api.expect(world).to_be_visible()
        world.tap()
        api.expect(page).to_have_url(url + '?simple')
        assert not errors
