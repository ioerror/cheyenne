import pytest

import test_world_explorer as fixtures

home = fixtures.home
phone = fixtures.phone
update = fixtures.update


@pytest.mark.browser
def test_find_craft(home, phone):
    folder, url = home
    update(folder / 'xx', ['aviation'], [dict(title='Test flight', flight='KL733', registration='PH-ABC',
        identity='ICAO abc123', category='aviation', source='aviation', metric='transport',
        geometry=dict(type='Point', coordinates=[3, 25]))])
    phone.goto(url + '?simple')
    phone.locator('#explore input').fill('ph-abc')
    phone.locator('#destinations .atlas-result').filter(has_text='KL733').tap()
    assert phone.locator('#atlas-pin').inner_text() == 'KL733'
    assert 'PH-ABC' in phone.locator('#atlas-panel').inner_text()
    phone.locator('#atlas-panel').get_by_text('Clear', exact=True).tap()
    assert phone.locator('#atlas-pin').count() == 0
    phone.locator('#world-actions .atlas-open').tap()
    phone.locator('#atlas-panel').get_by_text('Search', exact=True).tap()
    phone.get_by_role('searchbox', name='Search the map').fill('abc123')
    phone.locator('#atlas-panel .atlas-result').tap()
    assert phone.locator('#atlas-heading').inner_text() == 'KL733'


@pytest.mark.browser
def test_review_changes(home, phone):
    _, url = home
    phone.goto(url + '?simple')
    phone.locator('#pins .place').first.wait_for()
    assert not phone.evaluate('localStorage.length')

    def review():
        phone.locator('.atlas-open').tap()
        phone.locator('#atlas-panel').get_by_text('What changed?', exact=True).tap()

    review()
    phone.get_by_text('Comparison saved', exact=True).wait_for()
    assert phone.evaluate('localStorage.length') == 3
    phone.route('**/zz/data/latest.json', lambda route: route.fulfill(status=403))
    phone.reload()
    phone.wait_for_function("!localStorage.getItem('cheyenne:change:/zz')")
    review()
    phone.get_by_text('No significant changes', exact=True).wait_for()
    assert phone.evaluate('localStorage.length') == 2


@pytest.mark.browser
def test_globe_detail(home, phone):
    _, url = home
    phone.goto(url + '?simple')
    phone.locator('#pins .place[aria-label="North"]').tap()
    phone.get_by_role('button', name='Zoom to North').tap()
    phone.locator('#map.local-view').wait_for()
    assert phone.url == url + '?simple'
    phone.get_by_role('button', name='Reset view', exact=True).tap()
    phone.locator('#map.local-view').wait_for(state='detached')


@pytest.mark.browser
def test_saved_dashboard(home, phone):
    _, url = home
    phone.goto(url + '?simple')
    phone.locator('#pins .place').first.wait_for()
    panel = phone.locator('#atlas-panel')
    phone.locator('.atlas-open').tap()
    panel.get_by_text('Saved areas', exact=True).tap()
    panel.locator('input').fill('My view')
    panel.get_by_text('Save view', exact=True).tap()
    panel.get_by_text('Menu', exact=True).tap()
    panel.get_by_text('My dashboard', exact=True).tap()
    panel.locator('select').select_option('xx')
    panel.get_by_text('North', exact=True).wait_for()
    phone.reload()
    phone.locator('#pins .place').first.wait_for()
    phone.locator('.atlas-open').tap()
    panel.get_by_text('My dashboard', exact=True).tap()
    panel.get_by_text('North', exact=True).wait_for()
    panel.get_by_text('My view', exact=True).tap()
    phone.wait_for_url(url + '?simple#full')
    assert panel.is_hidden()


@pytest.mark.browser
def test_quiet_mode(home, phone):
    _, url = home
    phone.set_viewport_size(dict(width=320, height=670))
    phone.goto(url + '?simple')
    phone.locator('#pins .place').first.wait_for()
    phone.locator('#world-actions .atlas-open').tap()
    phone.locator('#atlas-panel').get_by_text('Quiet mode', exact=True).tap()
    assert phone.locator('#topbar').is_hidden()
    assert phone.locator('#map').bounding_box()['height'] == 670
    phone.touchscreen.tap(155, 310)
    phone.locator('#topbar').wait_for()
    phone.locator('#open-sky').tap()
    phone.locator('#sky-browse').tap()
    phone.locator('#sky-quiet').tap()
    assert phone.locator('#sky-tools').is_hidden()
    phone.keyboard.press('Escape')
    phone.locator('#sky-tools').wait_for()
