import json
from unittest.mock import Mock

import pytest

from sitrep import discos
from tools import orbit_records


OBJECT = dict(type='object', id='41', attributes=dict(satno=43211, cosparId='2026-001A', name='Test object',
              objectClass='Payload', shape='Box', mass=42.5, width=2.3, height=None, depth=-3, token='omit'))
FILE = 'discos-43211.json'


def test_discos_fields():
    expected = dict(norad=43211, piece='2026-001A', discos='41', name='Test object',
                    objectClass='Payload', shape='Box', mass=42.5, width=2.3)
    for data in (OBJECT, [OBJECT]):
        assert discos.parse(json.dumps(dict(data=data))) == [expected]
    for data in [None, [], [dict(OBJECT, id='invalid')], [dict(OBJECT, type='launch')]]:
        with pytest.raises(ValueError):
            discos.parse(json.dumps(dict(data=data)))


def test_discos_token(tmp_path, monkeypatch):
    client = Mock()
    monkeypatch.setattr(orbit_records, 'HTTPSConnection', client)
    monkeypatch.delenv('DISCOS_TOKEN', raising=False)
    with pytest.raises(ValueError):
        orbit_records.fetch(tmp_path, FILE)
    assert not client.called
    monkeypatch.setenv('DISCOS_TOKEN', 'test-credential')
    reply = client.return_value.getresponse.return_value
    reply.status = 200
    reply.read.return_value = json.dumps(dict(data=[OBJECT])).encode()
    assert orbit_records.fetch(tmp_path, FILE) == 1
    args, kwargs = client.return_value.request.call_args
    assert args == ('GET', '/api/objects?filter=eq(satno,43211)')
    assert kwargs['headers']['DiscosWeb-Api-Version'] == '2'
    assert kwargs['headers']['Authorization'] == 'Bearer test-credential'
    with pytest.raises(ValueError):
        orbit_records.fetch(tmp_path, 'discos-43212.json')
    reply.status = 302
    with pytest.raises(ValueError):
        orbit_records.fetch(tmp_path, FILE, True)
    data = orbit_records.collect(tmp_path, tmp_path / 'site')
    assert b'test-credential' not in data and b'omit' not in data
    assert json.loads(data)[0]['rows'][0]['mass'] == 42.5
