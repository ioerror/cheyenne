import pytest

from test_sitrep_tracks_site import track_site
import test_world_explorer as fixtures

phone = fixtures.phone
update = fixtures.update


@pytest.mark.browser
@pytest.mark.parametrize('region', [False, True])
def test_archived_ship_survives_refresh(site, monkeypatch, phone, region):
    folder, url = site
    track_site(folder, monkeypatch)
    phone.goto(url + ('xx/?simple' if region else '?simple'))
    phone.locator('.vehicle[data-category=maritime]' if region else '#pins .place').wait_for()
    if region:
        phone.locator('#layers').tap()
    phone.locator('.atlas-open').tap()
    panel = phone.locator('#atlas-panel')
    panel.get_by_text('Ship archive', exact=True).tap()
    panel.get_by_text('9 fixes', exact=False).tap()
    panel.get_by_text('Track', exact=True).tap()
    card = phone.locator('#track-card')
    card.wait_for()
    update(folder / 'xx', [])
    with phone.expect_response('**/xx/data/snapshots/*.json') as loaded:
        phone.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    assert loaded.value.json()['events'] == []
    card.locator('.track-details').tap()
    assert 'MMSI 339000001' in panel.inner_text()
