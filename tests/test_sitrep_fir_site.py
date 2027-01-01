import json

import pytest

from test_sitrep_airspace_site import airspace_site


@pytest.mark.browser
def test_region_notice_layer(site):
    api = pytest.importorskip('playwright.sync_api')
    directory, url = site
    now = airspace_site(directory, international=True)
    pointer = json.loads((directory / 'data/latest.json').read_bytes())
    path = directory / pointer['snapshot']
    report = json.loads(path.read_bytes())
    west, south, east, north = report['region']['bbox']
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    sector = dict(code='XXXX', name='Example', url='https://example.org/boundary', attribution='Example map',
                  geometry=dict(type='Polygon', coordinates=[ring]))
    report['airspace']['firs'] = [sector]
    report['airspace']['notices'][0].update(fir='XXXX', whole_fir='XXXX', ends=now+3600)
    path.write_text(json.dumps(report))
    with api.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport=dict(width=390, height=844), is_mobile=True, has_touch=True)
        page.add_init_script('Date.now = () => %d' % (now * 1000))
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(url + '?simple')
        label = page.locator('.fir-label[data-sector=XXXX]')
        api.expect(label).to_have_attribute('data-state', 'ban')
        api.expect(label).to_contain_text('US restriction')
        api.expect(label).to_contain_text('0/1001')
        label.tap()
        api.expect(page.locator('#detail')).to_contain_text('Example FIR / XXXX')
        api.expect(page.locator('#detail a')).to_have_count(2)
        page.locator('#close').tap()
        page.locator('#layers').tap()
        page.locator('#map-flight-ban').uncheck()
        api.expect(label).to_have_count(0)
        page.locator('#layers').tap()
        page.locator('#fit').tap()
        api.expect(label).to_be_visible()
        page.evaluate('Date.now = () => %d' % ((now+721)*1000))
        api.expect(label).to_have_attribute('data-state', 'unknownTime')
        api.expect(label).to_contain_text('Status unknown')
        api.expect(page.locator('#hud-notams b')).to_have_text('--')
        label.tap()
        key = page.locator('#detail .symbol-key')
        api.expect(key).to_contain_text('Area in the notice')
        api.expect(key.locator('.notice-line')).to_have_css('border-top-style', 'dashed')
        page.locator('#close').tap()
        page.evaluate('Date.now = () => %d' % ((now+3600)*1000))
        api.expect(label).to_have_attribute('data-state', 'expired')
        page.evaluate('Date.now = () => %d' % ((now+3600+86400)*1000))
        api.expect(label).to_have_count(0)
        boundary = page.locator('.airspace-shape[data-notice=fir-XXXX]')
        api.expect(boundary.locator('g').last).to_have_attribute('fill', 'none')
        boundary.press('Enter')
        api.expect(key).to_contain_text('Flight information region boundary')
        assert not errors
        browser.close()


@pytest.mark.browser
def test_restriction_history(site):
    api = pytest.importorskip('playwright.sync_api')
    directory, url = site
    now = airspace_site(directory, international=True)
    pointer = json.loads((directory / 'data/latest.json').read_bytes())
    path = directory / pointer['snapshot']
    report = json.loads(path.read_bytes())
    air = report['airspace']
    west, south, east, north = report['region']['bbox']
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    air['firs'] = [dict(code='XXXX', name='Example', url='https://example.org/boundary', attribution='Map',
                        geometry=dict(type='Polygon', coordinates=[ring]))]
    area = [[-81, 23], [-79, 24], [-78, 22], [-80, 21], [-81, 23]]
    current = dict(air['notices'][0], id='current', number='A0004/26', prohibition=True,
                   geometry=dict(type='Polygon', coordinates=[area]), starts=now-3600, ends=now+7200)
    old = dict(current, id='old', number='A0003/26', status='replaced', starts=now-7200,
               ended_at=now-3600, replaced_by=current['number'])
    previous = dict(air['notices'][0], id='previous', number='A0002/26', whole_fir='XXXX', fir='XXXX',
                    status='expired', starts=now-3*86400, ends=now-2*86400)
    early = dict(previous, id='early', number='A0001/26', starts=now-8*86400, ends=now-7*86400)
    air['notices'] = [early, previous, old, current]
    path.write_text(json.dumps(report))
    with api.sync_playwright() as pw, pw.chromium.launch() as browser:
        page = browser.new_page(viewport=dict(width=390, height=844), is_mobile=True, has_touch=True)
        page.add_init_script('Date.now = () => %d' % (now * 1000))
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(url + '?simple')
        shapes = page.locator('.airspace-shape')
        marker = page.locator('.fir-label[data-restriction=current]')
        api.expect(marker).to_contain_text(current['number'])
        api.expect(shapes.first).to_have_attribute('data-notice', 'fir-XXXX')
        api.expect(shapes.last).to_have_attribute('data-notice', 'current')
        page.locator('#week').tap()
        api.expect(shapes).to_have_count(2)
        api.expect(shapes.first).to_have_attribute('data-notice', 'previous')
        api.expect(shapes.last).to_have_attribute('data-notice', 'current')
        api.expect(page.locator('#hud-notams b')).to_have_text('1')
        api.expect(page.locator('.fir-label[data-sector=XXXX]')).to_contain_text('Expired')
        marker.tap()
        detail = page.locator('#detail')
        api.expect(detail).to_contain_text('Area in the notice')
        api.expect(detail).not_to_contain_text('Example FIR')
        detail.locator('[data-notice-id=old]').tap()
        api.expect(detail).to_contain_text('Replaced by / ' + current['number'])
        api.expect(detail).to_contain_text('Ended /')
        page.locator('#close').tap()
        page.locator('#periods [value="1"]').tap()
        api.expect(shapes.first).to_have_attribute('data-notice', 'fir-XXXX')
        marker.tap()
        api.expect(detail.locator('[data-notice-id=old]')).to_have_count(0)
        page.locator('#close').tap()
        page.locator('#week').tap()
        page.evaluate('Date.now = () => %d' % ((now+721)*1000))
        api.expect(marker).to_have_attribute('data-state', 'unknownTime')
        api.expect(page.locator('.fir-label[data-state=ban]')).to_have_count(0)
        page.evaluate('Date.now = () => %d' % ((now+7200)*1000))
        api.expect(marker).to_have_attribute('data-state', 'expired')
        page.evaluate('Date.now = () => %d' % ((now+7200+7*86400)*1000))
        api.expect(marker).to_have_count(0)
        assert not errors
