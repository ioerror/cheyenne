import json

import pytest

from sitrep.satnogs import parse


CHANNEL = dict(norad_cat_id=100001, sat_id='TEST-0123-4567-0000-0001', mode='FM',
               downlink_low=145800000, downlink_high=None, status='active',
               unconfirmed=False, updated='2026-03-04T12:34:56.123456Z')


def test_satnogs_channels():
    older = dict(CHANNEL, updated='2025-03-04T12:34:56Z')
    other = dict(CHANNEL, mode=None, downlink_high=145900000, status='inactive', unconfirmed=True)
    channels = parse(json.dumps([older, dict(CHANNEL, citation='private'), older, other]).encode())
    assert channels == [dict(norad=100001, sat=CHANNEL['sat_id'], low=145800000, high=145800000,
                             mode='FM', status='active', unconfirmed=False, updated='2026-03-04'),
                        dict(norad=100001, sat=CHANNEL['sat_id'], low=145800000, high=145900000,
                             mode='Unknown', status='inactive', unconfirmed=True, updated='2026-03-04')]


def test_satnogs_invalid_channels():
    changes = [dict(norad_cat_id=98500), dict(norad_cat_id=True), dict(norad_follow_id=11111),
               dict(sat_id='../private'), dict(downlink_low=False), dict(downlink_low=-1),
               dict(downlink_high=99), dict(downlink_low=None), dict(mode='<script>'),
               dict(status=[]), dict(unconfirmed='false'), dict(updated='2026-02-31T12:34:56Z')]
    assert parse(json.dumps([None] + [dict(CHANNEL, **change) for change in changes])) == []


def test_satnogs_limits():
    for value in ('{}', 'null', '[]' * 4200000, json.dumps([None] * 10001)):
        with pytest.raises(ValueError):
            parse(value)
