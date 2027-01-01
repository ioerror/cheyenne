import pytest

from sitrep import iod


PREFIX = '12345 20 001A   0012 G 20261001233040500 17 '


@pytest.mark.parametrize('code,coords,scale', [
    ('15', '1230000-303000', 1),
    ('25', '1230000-303000', 60),
    ('35', '1230000-305000', 3600),
    ('4 ', '1873000-303000', 1),
    ('5 ', '1873000-303000', 60),
    ('6 ', '1875000-305000', 3600),
    ('75', '1230000-305000', 3600),
])
def test_angular_coordinates(code, coords, scale):
    report = PREFIX + code + ' ' + coords + ' 37 S'
    row, = iod.parse(('unrelated text\n' + report + '\n').encode())
    local = code[1] == ' '
    assert row == dict(norad=12345, piece='2020-001A', utc='2026-10-01T23:30:40.500Z', station='0012',
                       frame='Az/El' if local else 'RA/Dec', epoch='local' if local else '2000',
                       x=187.5, y=-30.5, timeError=0.1, angleError=pytest.approx(0.3 * scale))


def test_optical_precision():
    line = PREFIX.replace('17 ', '   ').replace('20 001A', '98 001A') + '1  1230   +3030'
    row, = iod.parse(line)
    assert row['piece'] == '1998-001A'
    assert row['epoch'] == 'of date'
    assert row['angleError'] is row['timeError'] is None
    assert row['x'] == 187.5 and row['y'] == 30.5


@pytest.mark.parametrize('angles', ['15 2460000+000000', '15 1200600+030000', '15 1230000+910000',
                                    '4  3600000+300000', '15 1230000!000000', '42 0000000+111111'])
def test_invalid_optical_report(angles):
    assert not iod.parse(PREFIX + angles + ' 17')


def test_optical_limits():
    with pytest.raises(ValueError):
        iod.parse('x' * 1048577)
    with pytest.raises(ValueError):
        iod.parse((PREFIX + '15 1230000-303000 17\n') * 4097)
