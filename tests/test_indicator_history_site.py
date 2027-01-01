from contextlib import closing
from datetime import date, timedelta

import pytest

from sitrep import publish, store
from test_regions import sample_region


@pytest.mark.browser
def test_indicator_history(site, monkeypatch):
    api = pytest.importorskip('playwright.sync_api')
    directory, url = site
    monkeypatch.setattr('common.CACHE', str(directory.parent / 'cache'))
    region = dict(sample_region(), compact_controls=True)
    source = dict(id='sample', name='Test source', category='power', interval=300,
                  url='https://example.org/', license='Example credit')
    now = 1767225600
    additions = {}
    monkeypatch.setattr(publish, 'snapshot', lambda *args: dict(store.snapshot(*args), **additions))
    with closing(store.connect(directory.parent / 'events.db')) as db:
        def save(when):
            publish.export(db, region, [source], directory, when, history=True)
        save(now - 3600)
        data = dict(source='sample', label='Internet reachability', unit='%', precision='month',
                    points=[['2025-01', 10, 1], ['2025-02', 0, 2], ['2025-03', None, 2],
                            ['2025-04', 20, 1], ['2025-06', 5, 1]])
        additions['indicators'] = [dict(data, label='Earlier report', points=data['points'][:2])]
        save(now)
        rows = [dict(date=str(date(2025, 1, 1) + timedelta(days=i)), forecast=None, actual=None, difference=None)
                for i in range(365)]
        for day, forecast, actual in [(-1, 0, 2), (-2, 6, 0), (-9, 1, 2), (-60, 2, 1)]:
            rows[day].update(forecast=forecast, actual=actual, difference=actual-forecast)
        rows[-3]['forecast'] = 1
        additions.update(indicators=[data], power_history=dict(source='sample', rows=rows))
        store.ingest(db, source, region, [
            dict(id='peak', time=now - 600, metric='peak_outage_mw', title='Peak outage', value=10,
                 unit='MW', status='reported')], now)
        store.failure(db, source, now + 5, 'HTTP 503')
        save(now + 5)
    with api.sync_playwright() as runtime, runtime.chromium.launch() as browser:
        page = browser.new_page(viewport=dict(width=320, height=680), is_mobile=True, has_touch=True)
        page.set_default_timeout(7000)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(url + '?simple')
        page.wait_for_selector('.simple-map')
        api.expect(page.locator('#facts [data-layer=power]')).to_contain_text('Peak')
        api.expect(page.locator('#facts [data-layer=power]')).to_contain_text('10 MW')
        page.locator('#layers').tap()
        page.locator('#legend .indicator-open').tap()
        panel = page.locator('#indicator-history')
        api.expect(panel).to_contain_text('Test source')
        api.expect(panel).to_contain_text('Example credit')
        api.expect(panel).to_contain_text('The check failed.')
        assert panel.locator('svg path').get_attribute('d').count('M') == 3
        api.expect(panel.locator('circle')).to_have_count(4)
        panel.locator('summary').tap()
        values = panel.locator('tbody tr')
        api.expect(values.nth(2).locator('td').first).to_have_text('Gap')
        api.expect(values.nth(3).locator('td')).to_have_text(['0', '2'])
        panel.locator('select').select_option('1')
        api.expect(panel).to_contain_text('2/7 paired days')
        api.expect(panel).to_contain_text('Mean absolute error / 4 MW')
        api.expect(panel.locator('rect')).to_have_count(3)
        api.expect(panel.locator('circle')).to_have_count(2)
        for days, pairs in [(30, 3), (365, 4), (7, 2)]:
            panel.get_by_role('button', name=f'{days} days').tap()
            api.expect(panel).to_contain_text(f'{pairs}/{days} paired days')
            api.expect(values).to_have_count(days)
        panel.locator('summary').tap()
        api.expect(values.first.locator('td')).to_have_text(['0', '2', '2'])
        api.expect(values.nth(2).locator('td')).to_have_text(['1', 'Gap', 'Gap'])
        assert page.locator('#panel').evaluate('el => el.scrollWidth <= el.clientWidth')
        page.locator('#close').tap()
        page.locator('#stats-toggle').tap()
        page.locator('.map-stats .indicator-open').tap()
        api.expect(panel).to_be_visible()
        page.locator('#close').tap()
        page.locator('#layers').tap()
        page.locator('#open-replay').tap()
        page.locator('#replay output').filter(has_text='Replay').wait_for()
        page.locator('#layers').tap()
        page.locator('#legend .indicator-open').tap()
        api.expect(panel.locator('option')).to_have_text(['Earlier report / %'])
        page.locator('#close').tap()
        page.locator('#replay').get_by_role('button', name='Prev').tap()
        page.wait_for_function("() => !document.querySelector('.indicator-open')")
        assert not errors
