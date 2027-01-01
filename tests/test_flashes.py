import pytest

from sitrep import flashes


ROW = '01- 42 A 26-03-04 11:22:33.4 ABC 100.0 0.4 020  5.00 '


def test_flash_period():
    row, = flashes.parse(('ignore\n' + ROW + 'private notes').encode())
    assert row == dict(piece='2001-042A', utc='2026-03-04T11:22:33.4Z', period=5.0,
                       duration=100, cycles=20, periodError=0.02, durationError=0.4)


def test_partial_flash_time():
    report = ROW.replace('11:22:33.4', '11:22.3   ').replace('100.0 0.4 020', '      .03    ')
    row, = flashes.parse(report)
    assert row['utc'] == '2026-03-04T11:22:18Z'
    assert row['periodError'] == 0.03
    assert row['duration'] is row['cycles'] is row['durationError'] is None


@pytest.mark.parametrize('before,after', [('11:22', '11:60'), ('26-03', '26-13'), ('020', '000'),
                                         ('100.0', '  inf'), (' 5.00 ', '      '), (' 5.00 ', ' 0.00 ')])
def test_invalid_flash_report(before, after):
    assert not flashes.parse(ROW.replace(before, after))


def test_flash_limits():
    with pytest.raises(ValueError):
        flashes.parse(b'x' * 1048577)
    with pytest.raises(ValueError):
        flashes.parse((ROW + '\n') * 4097)
