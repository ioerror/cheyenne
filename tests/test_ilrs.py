import pytest

from sitrep import ilrs


SAMPLE = """H1 CRD 2 2026 9 2 1
H2 TEST 1234 1 1 4 ILRS
H3 TEST 2601527 123 76543 0 1 1
H4 1 2026 9 1 23 59 50 2026 9 2 0 0 10 1 0 0 0 1 0 2 0
11 86399.987654321012 0.02 sys 2 15.0 23 13.5 na na na 1 0 na
11 1.125 0.03 sys 1 15.0 25 na na na na 2 0 na
H8
H9
"""


def test_normal_point():
    first, second = ilrs.parse(SAMPLE)
    assert first == dict(norad=76543, piece='2026-015AC', station='1234', revision=1,
                         utc='2026-09-01T23:59:59.987654321012Z', epoch='transmit',
                         range_m=2997924.58, tof_s=0.02, rms_ps=13.5, shots=23, window_s=15.0)
    assert second['utc'] == '2026-09-02T00:00:01.125Z'
    assert second['epoch'] == 'bounce'
    assert second['rms_ps'] is None


@pytest.mark.parametrize('before, after', [
    ('CRD 2', 'CPF 2'), ('CRD 2', 'CRD 1'), ('H4 1', 'H4 0'), ('4 ILRS', '2 ILRS'),
    ('1 0 2 0', '1 0 1 0'), ('1 0 2 0', '1 0 2 1'), ('sys 2', 'sys 4'),
    ('H8', ''), ('H9', ''), ('2601527', '2601500'), ('76543', 'na'), ('1.125', '120.0'),
    ('0.02', 'inf'), ('13.5', 'nan'), ('15.0 23', '15.0 0'), ('1.125', '86400.0'),
])
def test_bad_normal_point(before, after):
    with pytest.raises(ValueError):
        ilrs.parse(SAMPLE.replace(before, after))
