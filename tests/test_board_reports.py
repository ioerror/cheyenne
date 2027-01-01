from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.board_gateway import BASE, BoardGateway
from tools.board_reports import Reports


class ReportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        gateway = self.gateway = BoardGateway(self.root)
        gateway.reports = Reports(self.root, gateway.assets)

    def publish(self, slug, lon, stamp):
        folder = self.root / slug / 'data'
        (folder / 'snapshots').mkdir(parents=True, exist_ok=True)
        point = dict(type='Point', coordinates=[lon, 20])
        values = dict(time=stamp, geometry=point, metric='transport', track=[[stamp-1, 21, 20], [stamp, lon, 20]])
        events = [dict(values, category='aviation', identity='ICAO 000ABC', flight='TEST', altitude_ft=123),
                  dict(values, category='maritime', identity='MMSI 123456789', basis='Reported AIS type 70.'),
                  dict(geometry=point, time=stamp, metric='magnitude', value=3.1, id='quake')]
        data = json.dumps(dict(events=events)).encode()
        name = 'snapshots/' + sha256(data).hexdigest()[:16] + '.json'
        (folder / name).write_bytes(data)
        (folder / 'latest.json').write_text(json.dumps(dict(snapshot='data/' + name, generated=stamp)))
        return folder / name

    def query(self, path):
        status, body, _ = self.gateway.get(BASE + 'api/' + path)
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_alpha_five(self):
        import re
        folder = self.root / 'world-assets'
        folder.mkdir()
        catalog = [dict(norad='A0012', name='TEST', l1='1', l2='2', fetched=300)]
        (folder / 'active.txt').write_text(json.dumps(catalog))
        self.gateway.reports.rules = [('test', re.compile('TEST'))]
        for _ in range(2):
            assert self.query('tle')['sats'][0]['norad'] == 100012

    def test_overlap_history_and_selection(self):
        self.publish('one', 5, 1000)
        self.publish('two', 8, 2000)
        self.assertEqual(self.query('adsb?view=1,10,6,30')['ac'], [])
        self.assertEqual(self.query('adsb?trails=1')['trails'][0]['p'][-1], [8, 20])
        self.assertEqual(self.query('adsb/aircraft?hex=000abc')['trail'][-1][:3], [2000, 20, 8])
        self.assertEqual(self.query('adsb/find?q=test')['results'][0]['x'], '000abc')
        self.assertEqual(self.query('ais?meta=1')['ships'], 1)
        self.assertEqual(self.query('ais/ship?mmsi=123456789')['category'], 'cargo')
        self.assertEqual(self.query('ais/at?t=1999000')['ships'][0]['lon'], 21)
        self.assertEqual(self.query('ais/coverage')['cells'], 2)
        self.assertEqual(len(self.query('quakes')['features']), 1)
        self.assertEqual(self.gateway.get(BASE + 'api/adsb?view=0,0,nan,1')[0], 400)

    def test_cache_fields_and_filters(self):
        self.publish('one', 5, 1200)
        self.assertFalse(self.query('nisar/status')['token'])
        with patch('tools.board_reports.time.time', return_value=1250):
            quakes = self.query('quakes?feed=2.5_day')
            self.assertEqual(quakes['metadata']['generated'], 1200000)
            self.assertEqual(quakes['features'][0]['geometry']['coordinates'], [5, 20])
            self.assertEqual(self.query('quakes?feed=4.5_day')['features'], [])
        with patch('tools.board_reports.time.time', return_value=100000):
            self.assertEqual(self.query('quakes?feed=all_day')['features'], [])

    def test_reject_corruption_and_reload(self):
        self.publish('one', 5, 1000).write_bytes(b'{}')
        self.assertEqual(self.query('adsb')['ac'], [])
        self.publish('one', 7, 1010)
        self.assertEqual(self.query('adsb')['ac'][0]['lo'], 7)
        self.publish('one', 8, 1020)
        self.assertEqual(self.query('adsb')['ac'][0]['lo'], 8)
