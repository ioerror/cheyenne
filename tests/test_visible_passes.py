import re

import pytest

import test_world_explorer as fixtures

home = fixtures.home
phone = fixtures.phone
publish_orbits = fixtures.publish_orbits


@pytest.mark.browser
def test_observation_plan(home, phone):
    folder, url = home
    publish_orbits(folder, phone)
    index = folder / 'index.html'
    index.write_text(re.sub(r'data-lat="[^"]+"', 'data-lat="50"', index.read_text()))
    phone.set_viewport_size(dict(width=320, height=670))
    phone.goto(url + '?simple#satellites')
    phone.locator('#sky-browse').tap()
    phone.locator('#sky-catalog button').filter(has_text='East test').tap()
    phone.locator('#sky-site').select_option(phone.locator('#sky-site option').filter(has_text='North').get_attribute('value'))
    phone.get_by_role('button', name='Plan a sunlit pass').tap()
    sheet = phone.locator('#sky-references')
    assert sheet.evaluate('e => e.scrollWidth <= e.clientWidth')
    assert 'Next 24 h' in sheet.text_content()
    assert sheet.locator('dl').count() == 2
    assert 'Peak 20:00:00' in sheet.inner_text()
    for entry in sheet.locator('dl').all():
        assert entry.locator('dt').count() == 3
        assert 'Peak' in entry.inner_text()
        assert all(re.match(r'^[NEWS]{1,2} [0-9]+', cell) for cell in entry.locator('dd').all_text_contents())
    phone.get_by_role('button', name='Close pass planner').tap()
    assert not sheet.is_visible()
