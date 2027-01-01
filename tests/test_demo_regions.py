import pytest

from sitrep.regions import load_region, map_area
from sitrep.rotation import searches


@pytest.mark.parametrize('name', [
    'amsterdam', 'area51', 'baltics', 'beijing', 'berlin', 'caracas', 'caribbean', 'cuba',
    'curacao', 'dc', 'erbil', 'greatlakes', 'gulf', 'hamburg', 'israel', 'myanmar', 'nyc',
    'redsea', 'sahel', 'seattle', 'sudan', 'taiwan', 'ukraine'
])
def test_demo_region(name):
    profile = load_region(name)
    assert profile['id'] == name and profile['feeds'] == []
    assert not {'locations', 'news', 'sources'}.intersection(profile)
    assert 'news' not in profile['layers']
    assert 1 <= len(searches(profile)) <= 21
    west, south, east, north = map_area(profile)
    x, y = profile['center']
    assert west < x < east and south < y < north
