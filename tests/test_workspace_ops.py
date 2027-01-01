from pathlib import Path
import tempfile
from threading import Event
import time
import unittest

from sitrep.store import digest, encode
from tools.workspace import Workspace


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / 'world'
        self.state = self.root.parent / 'private'
        self.folder = self.root / 'sample'
        (self.folder / 'data/snapshots').mkdir(parents=True)
        self.data = dict(region=dict(id='sample', bbox=[0, 0, 8, 8], layers=['news']), sources=[], events=[])
        self.save()
        self.workspace = Workspace(self.root, self.state)

    def save(self):
        body = encode(self.data).encode()
        self.snapshot = 'data/snapshots/' + digest(body) + '.json'
        (self.folder / self.snapshot).write_bytes(body)
        (self.folder / 'data/latest.json').write_text(encode(dict(snapshot=self.snapshot, generated=100)))

    def start(self, task='verify'):
        return self.workspace.change(dict(region='sample', op='start', task=task))

    def finish(self):
        for _ in range(100):
            job = self.workspace.read({})['jobs'][0]
            if job['status'] != 'running':
                return job
            time.sleep(.01)
        self.fail('Task timeout')

    def test_check_files(self):
        self.assertEqual(self.workspace.read({})['regions'], ['sample'])
        self.start()
        self.assertEqual(self.finish()['checked'], 1)
        (self.folder / self.snapshot).write_bytes(b'{}')
        self.start()
        self.assertEqual(self.finish()['status'], 'failed')

    def test_limit_jobs(self):
        wait = Event()
        self.addCleanup(wait.set)
        self.workspace = Workspace(self.root, self.state, collect=lambda _: wait.wait(2))
        self.start('collect')
        with self.assertRaises(ValueError):
            self.start()
        wait.set()
        self.assertEqual(self.finish()['status'], 'done')

    def test_validation(self):
        for task in ('collect', 'publish', 'http://example.test', [], 'verify/../'):
            with self.assertRaises(ValueError):
                self.start(task)
        with self.assertRaises(PermissionError):
            Workspace(self.root).change(dict(op='start', region='sample', task='verify'))
        with self.assertRaises(ValueError):
            Workspace(self.root, self.root / 'private')
        with self.assertRaises(ValueError):
            self.workspace.change(dict(op='start', region='..', task='verify'))

    def test_cache(self):
        frame = self.snapshot
        self.data['history'] = [dict(time=10, snapshot=frame), dict(time=20, snapshot='../../private')]
        self.save()
        result = self.workspace.read(dict(op='cache', region='sample'))
        self.assertEqual(len(result['files']), 3)
        self.assertEqual(result['files'][0]['snapshot'], self.snapshot)
        self.assertEqual(result['files'][1], dict(time=20, size=None))
        self.assertEqual(result['files'][2]['size'], (self.folder / frame).stat().st_size)
        self.assertNotIn('private', str(result))
        with self.assertRaises(ValueError):
            self.workspace.read(dict(op='cache', region='../sample'))

    def test_no_linked_cache(self):
        alias = self.root / 'linked'
        try:
            alias.symlink_to(self.folder, target_is_directory=True)
        except OSError:
            self.skipTest('No link support')
        with self.assertRaises(ValueError):
            self.workspace.read(dict(op='cache', region='linked'))

    def test_area(self):
        area = dict(op='area', region='sample', name='Bay', bounds=[1, 2, 3, 4], active=['news'])
        self.workspace.change(area)
        self.workspace.change(dict(area, bounds=[2, 2, 3, 3]))
        query = dict(op='areas', region='sample')
        saved = Workspace(self.root, self.state).read(query)['saved']
        self.assertEqual(saved, [dict(name='Bay', bounds=[2, 2, 3, 3], active=['news'])])
        for bad in [dict(bounds=[1, 1, 10, 4]), dict(active=['unpublished']), dict(bounds=[0, 0, 0, 0]),
                    dict(bounds=[True, 1, 2, 2]), dict(name=''), dict(name='X\nY')]:
            with self.assertRaises(ValueError):
                self.workspace.change(dict(area, **bad))
        self.workspace.change(dict(op='remove', region='sample', name='Bay'))
        self.assertFalse(self.workspace.read(query)['saved'])

    def test_review(self):
        from contextlib import closing
        from sitrep import store
        folder = self.state / 'reports'
        self.data['region']['id'] = 'profile'
        report = dict(id='report-1', revision=1, title='First report', status='reported',
                      source='sample', category='news', time=100)
        self.data['events'] = [report, dict(report, category='aviation', id='air')]
        self.save()
        self.workspace = Workspace(self.root, self.state, database=folder)
        query = dict(op='reports', region='sample')
        self.assertFalse(self.workspace.read(query)['editable'])
        with closing(store.connect(folder / 'profile.db')) as db, db:
            db.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?)',
                       (report['id'], 'sample', 100, 100, 100, 1, encode(report)))
        change = dict(op='review', region='sample', id=report['id'], revision=1,
                      reviewed=0, status='corrected', title='New report')
        self.assertEqual(self.workspace.read(query)['count'], 1)
        self.workspace.change(change)
        saved = self.workspace.read(query)['reports'][0]
        self.assertEqual(saved['title'], 'New report')
        for bad in [change, dict(change, id='air'), dict(change, status='hidden'),
                    dict(change, revision=2), dict(change, title='')]:
            with self.assertRaises(ValueError):
                self.workspace.change(bad)
        with closing(store.connect(folder / 'profile.db')) as db, db:
            db.execute('UPDATE events SET revision=2')
        with self.assertRaises(ValueError):
            self.workspace.change(dict(change, reviewed=saved['reviewed']))

    def test_recording(self):
        now = int(time.time())
        ship = dict(source='sea', metric='transport', category='maritime', identity='MMSI 123456789',
                    geometry=dict(type='Point', coordinates=[3, 4]), time=now)
        plane = dict(ship, source='adsbfi', category='aviation', identity='ICAO 123ABC', registration='N123')
        self.data['events'] = [ship, plane, dict(plane, time=now-20, stale=True),
                               dict(ship, time=now-50, receiver='aishub'), dict(ship, time=now-200, status='hidden')]
        self.save()
        command = dict(op='record', region='sample', area='', minutes=15)
        self.workspace.change(command)
        self.addCleanup(self.workspace.change, dict(command, minutes=0))
        query = dict(op='traffic', region='sample')
        for _ in range(100):
            data = self.workspace.read(query)
            if data['session'].get('checked'):
                break
            time.sleep(.01)
        self.assertEqual(data['count'], 2)
        self.assertEqual(data['session']['status'], 'recording')
        self.assertEqual(self.workspace.read(dict(op='ais_areas'))['areas'][0]['shipsHour'], 1)
        at = dict(op='ais_at', bbox='1,2,5,6', t=str(now * 1000))
        self.assertEqual(self.workspace.read(at)['ships'][0]['mmsi'], 123456789)
        self.assertFalse(self.workspace.read(dict(at, bbox='0,0,1,1'))['ships'])
        with self.assertRaises(ValueError):
            self.workspace.change(command)
        self.workspace.change(dict(command, minutes=0))
        self.assertEqual(self.workspace.read(query)['session'], {})
        self.assertEqual(Workspace(self.root, self.state).read(query)['count'], 2)
        for changes in (dict(minutes=5), dict(area='missing'), dict(minutes=False)):
            with self.assertRaises(ValueError):
                self.workspace.change(dict(command, **changes))

    def test_select_sources(self):
        self.data['sources'] = [dict(id='bulletin', name='Reports', category='news', error='private')]
        self.data['events'] = [dict(id='report', revision=1, title='First report', status='reported',
                                    source='bulletin', category='news', time=100)]
        self.save()
        select = dict(op='select', region='sample', exclude=['bulletin'], previous=[])
        self.workspace.change(select)
        sources = Workspace(self.root, self.state).read(dict(op='sources', region='sample'))
        self.assertEqual(sources['exclude'], ['bulletin'])
        self.assertTrue(sources['sources'][0]['failed'])
        self.assertNotIn('private', str(sources))
        self.assertEqual(self.workspace.read(dict(op='reports', region='sample'))['count'], 0)
        self.assertEqual(self.workspace.read(dict(op='areas', region='sample'))['exclude'], ['bulletin'])
        with self.assertRaises(ValueError):
            self.workspace.change(select)
        with self.assertRaises(ValueError):
            self.workspace.change(dict(select, previous=['bulletin'], exclude=['https://example.test/']))
        self.workspace.change(dict(select, previous=['bulletin'], exclude=[]))
        self.assertEqual(self.workspace.read(dict(op='reports', region='sample'))['count'], 1)
