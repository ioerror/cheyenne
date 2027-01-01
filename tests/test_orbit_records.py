import json
from unittest.mock import Mock

import pytest

from tools import orbit_records, prepare_world
import test_world_explorer as fixtures

home = fixtures.home
phone = fixtures.phone
publish_orbits = fixtures.publish_orbits


SIGHTING = '43211 26 001A   0012 G 20261001233040500 17 25 1230000-303000 37'
NAME = 'iod-Oct-2026-0001.txt'


def reports(tmp_path):
    folder = tmp_path / 'reports'
    folder.mkdir()
    (folder / NAME).write_text(SIGHTING + '\n' + SIGHTING.replace('43211 26 001A', '43212 26 001B'))
    return folder


def test_cache_sightings(tmp_path, monkeypatch):
    client = Mock()
    monkeypatch.setattr(orbit_records, 'HTTPSConnection', client)
    reply = client.return_value.getresponse.return_value
    reply.status = 200
    reply.read.return_value = ('<pre id="body">private\n' + SIGHTING + ' private</pre>').encode()
    assert orbit_records.fetch(tmp_path, NAME) == orbit_records.fetch(tmp_path, NAME) == 1
    assert client.call_count == 1
    reply.status = 429
    with pytest.raises(ValueError):
        orbit_records.fetch(tmp_path, NAME, True)
    data = orbit_records.collect(tmp_path, tmp_path / 'world')
    assert b'private' not in data and json.loads(data)[0]['rows'][0]['station'] == '0012'
    for name in ('../' + NAME, 'https://invalid.example/', 'secret.json'):
        with pytest.raises(ValueError):
            orbit_records.fetch(tmp_path, name)
    with pytest.raises(ValueError):
        orbit_records.collect(tmp_path, tmp_path)


@pytest.mark.browser
def test_discos_and_provisional_ids(home, phone):
    from test_discos import FILE, OBJECT

    folder, url = home
    publish_orbits(folder, phone, ids=('43211', '90001'))
    inputs = reports(folder.parent)
    (inputs / NAME).write_text(SIGHTING.replace('43211', '90001'))
    (inputs / FILE).write_text(json.dumps(dict(data=[OBJECT])))
    prepare_world.build(folder, None, orbit_records=inputs)
    phone.goto(url + '?simple#satellites')
    phone.locator('#sky-browse').tap()
    phone.locator('#sky-records').tap()
    card = phone.locator('#space-list article')
    assert 'Reported ID 90001' in card.text_content()
    phone.locator('#space-controls select').select_option('discos')
    assert '42.5 kg' in card.text_content()
    assert card.locator('a').get_attribute('href') == 'https://discosweb.esoc.esa.int/objects/41'
    phone.locator('#space-controls select').select_option('inferred')
    assert card.count() == 1 and 'ESA DISCOS' in card.text_content()


@pytest.mark.browser
def test_laser_session(home, phone):
    from test_ilrs import SAMPLE

    folder, url = home
    inputs = reports(folder.parent)
    body = '<td>Valid</td><p class="code">' + SAMPLE.replace('\n', '<br>') + '</p>'
    with pytest.raises(ValueError):
        orbit_records.decode('laser', body.replace('Valid', 'Rejected').encode())
    (inputs / 'ilrs-123.crd').write_bytes(orbit_records.decode('laser', body.encode()))
    prepare_world.build(folder, None, orbit_records=inputs)
    phone.goto(url + '?simple#satellites')
    phone.locator('#sky-browse').tap()
    phone.locator('#sky-records').tap()
    phone.locator('#space-controls select').select_option('laser')
    cards = phone.locator('#space-list article')
    assert '2997924.580 m' in cards.last.text_content()
    assert '13.5 ps RMS' in cards.last.text_content()
    assert cards.first.locator('a').get_attribute('href') == 'https://edc.dgfi.tum.de/en/data/npt2/123/'


@pytest.mark.browser
def test_flash_changes(home, phone):
    from test_flashes import ROW

    folder, url = home
    inputs = reports(folder.parent)
    body = '<pre id="body">' + ROW + '\n' + ROW.replace('03-04', '03-05').replace('5.00', '2.50') + '</pre>'
    output = orbit_records.decode('flash', body.encode())
    assert b'ABC' not in output
    (inputs / 'flash-Mar-2026-0001.txt').write_bytes(output)
    prepare_world.build(folder, None, orbit_records=inputs)
    phone.goto(url + '?simple#satellites')
    phone.locator('#sky-browse').tap()
    phone.locator('#sky-records').tap()
    phone.locator('#space-controls select').select_option('flash')
    cards = phone.locator('#space-list article')
    assert 'Near 2:1' in cards.first.text_content() and '-50.0%' in cards.first.text_content()
    assert 'Review' not in cards.last.text_content()


@pytest.mark.browser
def test_radio_records(home, phone):
    from test_satnogs import CHANNEL

    folder, url = home
    inputs = reports(folder.parent)
    (inputs / 'transmitters.json').write_text(json.dumps([dict(CHANNEL, unconfirmed=True)]))
    prepare_world.build(folder, None, orbit_records=inputs)
    phone.goto(url + '?simple#satellites')
    phone.locator('#sky-browse').tap()
    phone.locator('#sky-records').tap()
    phone.locator('#space-controls select').select_option('radio')
    phone.locator('#space-controls input').fill('145.8')
    card = phone.locator('#space-list article')
    assert '145.8 MHz' in card.text_content() and 'unconfirmed' in card.text_content()
    assert card.locator('a').get_attribute('href') == 'https://db.satnogs.org/satellite/' + CHANNEL['sat_id'] + '/'
    assert 'CC BY-SA 4.0' in phone.locator('#space-credit').text_content()


@pytest.mark.browser
def test_observation_identity(home, phone):
    folder, url = home
    publish_orbits(folder, phone, ids=('43211', '43212'))
    prepare_world.build(folder, None, orbit_records=reports(folder.parent))
    downloads = []
    phone.on('request', lambda r: downloads.append(r.url) if r.url.endswith('/records.json') else None)
    phone.goto(url + '?simple#satellites')
    phone.locator('#sky-browse').tap()
    assert not downloads
    phone.locator('#sky-records').tap()
    phone.locator('#space-list article').first.wait_for()
    assert phone.locator('#space-list article').count() == 2
    assert 'RA/Dec' in phone.locator('#space-list').text_content()
    assert 'North test' not in phone.locator('#space-list').text_content()
    phone.locator('#space-controls select').select_option('inferred')
    assert phone.locator('#space-list article').count() == 1
    assert 'North test' in phone.locator('#space-list').text_content()
    phone.get_by_role('button', name='Predicted orbit').tap()
    assert phone.locator('#sky-follow').get_attribute('aria-pressed') == 'true'
    phone.locator('#sky-sources').tap()
    phone.locator('#sky-object-records').tap()
    assert phone.locator('#space-list article').count() == 1
    assert len(downloads) == 1
