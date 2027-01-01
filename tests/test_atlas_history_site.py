import json
from time import time

import pytest

from sitrep.store import digest, encode
from test_sitrep_saved_traffic_site import publish
from test_sitrep_tracks_site import track_site
import test_world_explorer as fixtures

phone = fixtures.phone


def samples(folder, monkeypatch):
    stamp = int(time())
    track_site(folder, monkeypatch, replay_at=stamp)
    region = folder / 'xx'
    latest = json.loads((region / 'data/latest.json').read_bytes())
    data = json.loads((region / latest['snapshot']).read_bytes())
    first = data['history'][0]
    older = dict(json.loads((region / first['snapshot']).read_bytes()), received=stamp-3600, events=[])
    for source in older['sources']:
        source['success'] = stamp-3600
    body = encode(older).encode()
    file = 'data/snapshots/' + digest(body) + '.json'
    (region / file).write_bytes(body)
    data['history'].insert(0, dict(time=stamp-3600, snapshot=file))
    publish(region, data, stamp)
    return stamp


@pytest.mark.browser
@pytest.mark.parametrize('world', [False, True])
def test_atlas_history_tools(site, monkeypatch, phone, world):
    folder, url = site
    stamp = samples(folder, monkeypatch)
    phone.set_viewport_size(dict(width=320, height=670))
    phone.add_init_script('Date.now = () => %d' % (stamp*1000))
    phone.goto(url + ('?simple' if world else 'xx/?simple'))
    if world:
        phone.locator('#pins .place').first.wait_for()
        phone.locator('#world-actions .atlas-open').tap()
    else:
        phone.locator('#map .vehicle').first.wait_for()
        phone.locator('#layers').tap()
        phone.locator('#layer-list .atlas-open').tap()
        assert phone.locator('#legend').is_hidden()
    panel = phone.locator('#atlas-panel')

    def tap(name):
        panel.get_by_role('button', name=name, exact=True).tap()
        assert panel.evaluate('p => p.scrollWidth <= p.clientWidth + 1')

    tap('Observation coverage')
    panel.get_by_text('Hide coverage', exact=True).wait_for()
    panel.get_by_label('Traffic type').select_option('maritime')
    tap('Hide coverage')
    tap('Menu')
    tap('Compare dates')
    panel.locator('.atlas-summary').wait_for()
    slider = panel.get_by_label('Comparison divider')
    slider.fill('35')
    assert slider.input_value() == '35'
    tap('Menu')
    tap('Traffic density')
    panel.get_by_text('Peak ', exact=False).first.wait_for()
    panel.get_by_label('Hours').select_option('3')
    tap('Show density')
    panel.get_by_text('2 of 3 h', exact=False).wait_for()
    tap('Menu')
    tap('Timeline')
    phone.wait_for_function('t => Number(document.documentElement.dataset.replayTime) === t', arg=stamp)
    tap('Prev')
    phone.wait_for_function('t => Number(document.documentElement.dataset.replayTime) === t', arg=stamp-3600)
    tap('Live')
    phone.wait_for_function('() => !Number(document.documentElement.dataset.replayTime)')
    assert panel.is_hidden()
    assert not phone.locator('#map.atlas-history').count()
