from pathlib import Path
import tempfile
import unittest

from tools.board_gateway import BASE, OPS, BoardGateway, policy


class GatewayTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.gateway = BoardGateway(self.root)

    def test_assets_and_permissions(self):
        status, page, mime = self.gateway.get(BASE)
        self.assertEqual((status, mime), (200, 'text/html'))
        self.assertIn(b'data-hosted', page)
        self.assertIn(b'data-phone', BoardGateway(self.root, native=True).get(BASE)[1])
        for path in ('../server.py', 'js/../catalog.json', 'js/%2e%2e/a.js', 'js/.hidden.js',
                     '/index.html', 'js/a.py', 'js/a.js/..', 'ops.json', 'api/unknown'):
            self.assertIn(self.gateway.get(BASE + path)[0], (404, 503))
        self.assertNotIn('https:', policy(BASE))
        self.assertIn('https://gibs.earthdata.nasa.gov', policy(BASE + '?online'))
        self.assertIn('https://s3-eu-west-1.amazonaws.com/jamcams.tfl.gov.uk/', policy(BASE + 'cam.html?online=1'))
        self.assertNotIn('https:', policy(BASE + 'ops/?online=1'))

    def test_no_linked_assets(self):
        (self.root / 'js').mkdir()
        (self.root / 'private.js').write_bytes(b'private')
        try:
            (self.root / 'js/public.js').symlink_to(self.root / 'private.js')
        except OSError:
            self.skipTest('No link support')
        self.assertEqual(BoardGateway(self.root, assets=self.root).get(BASE + 'js/public.js')[0], 404)

    def test_commands(self):
        class Store:
            def read(self, args):
                return args

            def change(self, args):
                if args.get('op') != 'save':
                    raise PermissionError()
                return {'ok': True}

        gateway = BoardGateway(self.root, Store())
        self.assertEqual(gateway.get(OPS + '?region=one')[1], b'{"region":"one"}')
        for query in ('user=a', 'password=b', 'op=a&op=b'):
            self.assertEqual(gateway.get(OPS + '?' + query)[0], 400)
        self.assertEqual(gateway.post(OPS, {'password': 'x'})[0], 400)
        self.assertEqual(gateway.post(OPS, {})[0], 403)
        self.assertEqual(gateway.post(OPS, {'op': 'save'})[0], 200)
        self.assertEqual(gateway.post(BASE + 'api/adsb', {})[0], 404)
