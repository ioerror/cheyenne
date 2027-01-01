import json
from datetime import datetime, timezone
from http.client import IncompleteRead
from unittest.mock import patch

import pytest

from sitrep import airspace as air


REGION = dict(id='sample', country='XX', airspace=True)
URL = air.FAA + '/notice.pdf'
TITLE = 'KICZ NOTAM A0001/24 - Prohibition Against Certain Flights'
BODY = ('KICZ A0001/24 NOTAM...SECURITY PROHIBITION AGAINST CERTAIN FLIGHTS IN PORTIONS OF AN AREA. '
        'OPERATORS ARE PROHIBITED FROM OPERATING AT ALL ALTITUDES WITHIN AN AREA DEFINED AS '
        '010203S0100000E TO 010203S0110000E TO 000000N0110000E TO 000000N0100000E TO POINT OF ORIGIN '
        'DUE TO A HAZARD. SFC - UNL: 31 DEC 2355 UTC 2024 UNTIL 01 JAN 0100 UTC 2025. '
        'CREATED: 31 DEC 2357 UTC 2024')
START = int(datetime(2024, 12, 31, 23, 55, tzinfo=timezone.utc).timestamp())
END = int(datetime(2025, 1, 1, 1, tzinfo=timezone.utc).timestamp())


def notice():
    with patch.object(air, 'pdf_text', return_value=BODY):
        return air.security_notice(TITLE, URL, {URL: b'notice'}.__getitem__)


def test_area_and_clock():
    row = notice()
    assert row['starts'] == START and row['ends'] == END
    assert row['created'] == START + 120
    assert row['prohibition'] and 'whole_fir' not in row and 'fir' not in row
    assert row['geometry']['type'] == 'Polygon'
    ring, = row['geometry']['coordinates']
    south = -(1 + 2 / 60 + 3 / 3600)
    assert ring == [[10, south], [11, south], [11, 0], [10, 0], [10, south]]
    assert not row.get('summary')
    assert air.status(row, START - 1) == 'scheduled'
    assert air.status(row, START) == 'active'
    assert air.status(row, END) == 'expired'


@pytest.mark.parametrize('bad', [
    BODY.replace('010203S', '019903S'), BODY.replace('0100000E', '1810000E'),
    BODY.replace('010203S0100000E TO', '010203S0100000E ALONG AN ARC TO'),
    BODY.replace(' TO POINT OF ORIGIN', ''), BODY.replace('010203S', '910203S'),
    BODY.replace('010203S', '000000N'), BODY.replace('PROHIBITION', 'ADVISORY'),
    BODY.replace('A0001/24', 'A0002/24'), BODY + ' KICZ A0002/24',
    BODY.replace('01 JAN 0100 UTC 2025', '01 JAN 0100 UTC 2024'),
])
def test_bad_area(bad):
    assert 'geometry' not in air.security_period(bad, 'A0001/24')


def test_mismatched_title():
    with patch.object(air, 'pdf_text', return_value=BODY):
        for heading in (TITLE + ' KICZ A0002/24', TITLE.replace('A0001/24', 'A0002/24')):
            row = air.security_notice(heading, URL, {URL: b'notice'}.__getitem__)
            assert 'geometry' not in row and row['status'] == 'unknown'


def test_expired_history():
    row = notice()
    past = air.retain_notices([], [row], END)
    assert len(past) == 1 and past[0]['status'] == 'expired'
    assert past[0]['geometry'] == row['geometry']
    assert air.retain_notices([], past, END + air.HISTORY - 1) == past
    assert not air.retain_notices([], past, END + air.HISTORY)
    assert air.retain_notices([row], [row], START) == [row]


def test_withdrawal():
    row = notice()
    past = air.retain_notices([], [row], START + 330)
    assert past[0]['status'] == 'withdrawn'
    assert past[0]['ended_at'] == START + 330
    assert air.retain_notices([], past, END) == past
    assert not air.retain_notices([], past, START + 330 + air.HISTORY)


def test_cancellation_and_replacement():
    row = notice()
    for prefix, action in [('NOTAMR', 'replaced'), ('NOTAMC', 'cancelled')]:
        text = BODY.replace('A0001/24 NOTAM', 'A0002/24 ' + prefix + ' A0001/24 NOTAM')
        text = text.replace('31 DEC 2355', '31 DEC 2357')
        other = dict(air.security_period(text, 'A0002/24'), kind='notam', number='KICZ A0002/24')
        result = air.retain_notices([other], [row], START + 180)
        assert len(result) == 2 and result[1]['status'] == action
        assert result[1]['ended_at'] == START + 120
        assert result[1]['geometry'] == row['geometry']
    cancelled = dict(number=row['number'], kind='notam', status='cancelled')
    prior, = air.retain_notices([cancelled], [row], START + 30)
    assert prior['status'] == 'cancelled' and prior['geometry'] == row['geometry']
    assert prior['ended_at'] == START + 30
    assert air.retain_notices([], [prior], START + 60) == [prior]
    assert air.retain_notices([row], [prior], START + 60) == [prior]


def test_replacement_retains_new_shape():
    next_doc = BODY.replace('A0001/24 NOTAM', 'A0002/24 NOTAMR KICZ A0001/24 NOTAM')
    next_notice = air.security_period(next_doc, 'A0002/24')
    assert next_notice['replaces'] == 'KICZ A0001/24'
    assert next_notice['geometry'] == notice()['geometry']
    assert not air.security_period(next_doc, 'A0001/24')


def test_mutool_reads_seekable_input(monkeypatch):
    monkeypatch.setattr(air.shutil, 'which', lambda *args, **kwargs: None)
    def run(args, **kwargs):
        assert args[0] == 'mutool' and '/proc/self/fd/0' in args
        assert kwargs['stdin'].seekable() and kwargs['stdin'].read() == b'%PDF-example'
        assert kwargs['timeout'] == 6 and set(kwargs['env']) == {'PATH', 'LANG'}
        return air.subprocess.CompletedProcess(args, 0, stdout=BODY.encode())
    monkeypatch.setattr(air.subprocess, 'run', run)
    assert air.pdf_text(b'%PDF-example') == BODY


def test_cache_failures_and_recovery(monkeypatch, tmp_path):
    monkeypatch.setattr(air.common, 'CACHE', tmp_path)
    page = ('<h2 id="restrictXX">Test</h2><a href="' + URL + '">' + TITLE + '</a>'
            'Last updated: Tuesday, December 31, 2024')
    sample = {air.FAA: page.encode(), URL: b'notice'}
    with patch.object(air, 'pdf_text', return_value=BODY):
        air.refresh_airspace(REGION, START, sample.__getitem__)
        first = air.read_airspace(REGION, START)['notices'][0]
        assert first['status'] == 'active'
        del sample[URL]
        air.refresh_airspace(REGION, START + 3600, sample.__getitem__)
        broken = air.read_airspace(REGION, START + 3600)
        assert not broken['complete']
        assert broken['notices'][0]['status'] == 'unknown'
        assert broken['notices'][0]['geometry'] == first['geometry']
        sample[air.FAA] = page.replace(TITLE, 'Other information').replace(URL, air.FAA + '/index').encode()
        air.refresh_airspace(REGION, START + 7200, sample.__getitem__)
        saved = air.read_airspace(REGION, START + 7200)
        assert saved['notices'][1]['status'] == 'expired'
        assert saved['notices'][1]['geometry'] == first['geometry']
        def failed(url):
            raise IncompleteRead(b'{')
        air.refresh_airspace(REGION, START + 10800, failed)
        previous = air.read_airspace(REGION, START + 10800)
        assert previous['notices'][1]['status'] == 'expired'
        assert previous['sources'][0]['success'] == START + 7200
        assert len(air.read_airspace(REGION, END + air.HISTORY)['notices']) == 1
        assert not air.read_airspace(dict(REGION, country='XY'), START + 7200)['notices']
        assert len(json.loads((air.cache_dir(REGION) / 'faa-index.json').read_bytes())['notices']) == 2
