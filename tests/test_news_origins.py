from contextlib import closing

from sitrep import feeds, regional_analysis as ra, store


def article(origin, index):
    return f"""<rss><channel><item><title>A report</title>
<link>https://site.test/{index}</link><pubDate>1970-01-01T00:01:40Z</pubDate>
{origin}</item></channel></rss>""".encode()


def test_trace_copies(tmp_path):
    tags = ['<source url="https://wire.test/feed">Wire</source>',
            '<link rel="via" href="https://www.wire.test/item"/>',
            '<source><link href="https://other.test/"/></source>',
            '<source url="https://wire.test/?token=private">Private</source>']
    sources = []
    with closing(store.connect(tmp_path / 'events.db')) as db:
        for i, tag in enumerate(tags):
            source = dict(id='sample' + str(i), category='news', interval=300,
                          _feed='https://site.test/feed', _language='en')
            items = feeds._feed_events(source, {}, article(tag, i), 120)
            store.ingest(db, source, {}, items, 120)
            sources.append(source)
        rows = list(store.timeline(db, {}, sources, 120))
        assert len(rows) == 1
        result = {}
        ra._news(dict(events=rows), result)
        news = result['news']
        assert (news['reports'], news['origins'], news['unknown']) == (4, 2, 1)
        assert news['groups'][0]['origin'] == 'wire.test' and news['groups'][0]['count'] == 2
        assert 'private' not in str(news)
        store.review(db, rows[0]['id'], 'hidden', now=121)
        ra._news(dict(events=list(store.timeline(db, {}, sources, 122))), result)
        assert result['news']['reports'] == 3


def test_match_reasons_and_review_changes(tmp_path):
    source = dict(id='sample', category='news', interval=300)
    event = dict(id='first', time=86500, title='Caf\u00e9 opens', url='https://site.test/a')
    same_url = dict(event, id='link', time=86430, title='New title', url='https://site.test/a/?utm_source=b')
    same_title = dict(event, id='copy', time=86420, title='CAFE\u0301, opens!', url='https://other.test/b')
    old = dict(event, id='old', time=86390, url='https://third.test/c')
    with closing(store.connect(tmp_path / 'events.db')) as db:
        def rows():
            return list(store.timeline(db, {}, [source], 86520))

        store.ingest(db, source, {}, [old, same_title, same_url, event], 86500)
        first, prior = rows()
        assert prior['url'] == old['url']
        link, title = first['copies']
        assert link['match'] == 'url' and link['url'] == same_url['url']
        assert title['match'] == 'title' and title['url'] == same_title['url']
        store.review(db, title['id'], 'verified', now=86501)
        assert rows()[0]['copies'][1]['status'] == 'verified'
        assert rows()[0]['status'] == 'reported'
        store.review(db, link['id'], 'hidden', now=86502)
        assert same_url['url'] not in str(rows())
        store.ingest(db, source, {}, [dict(same_title, title='A different topic')], 86503)
        first, split, prior = rows()
        assert 'copies' not in first
        assert split['previous']['title'] == same_title['title'] and split['id'] == title['id']
        assert split['status'] == 'reported'


def test_group_limit_keeps_each_report(tmp_path):
    source = dict(id='sample', category='news', interval=300)
    items = [dict(id=str(n), time=150 - n, title='Update', url=f'https://site.test/{n}') for n in range(55)]
    with closing(store.connect(tmp_path / 'events.db')) as db:
        store.ingest(db, source, {}, items, 150)
        rows = list(store.timeline(db, {}, [source], 150))
        assert [len(row['copies']) for row in rows] == [24, 24, 4]
        assert [r['url'] for row in rows for r in [row, *row['copies']]] == [r['url'] for r in items]
        result = {}
        ra._news(dict(events=rows), result)
        assert result['news']['reports'] == 55 and result['news']['omitted'] == 0


def test_review_does_not_restore_private_headlines(tmp_path):
    path = tmp_path / 'events.db'
    source = dict(id='sample', category='news', interval=300)
    event = dict(id='report', time=100, title='Original', url='https://site.test/a')

    def publish(title):
        store.ingest(db, source, {}, [dict(event, title=title)], 110)

    def latest():
        return next(store.timeline(db, {}, [source], 120))

    with closing(store.connect(path)) as db:
        publish('Original')
        key = latest()['id']
        store.review(db, key, 'corrected', 'Replacement', now=111)
        publish('Second')
        assert 'previous' not in latest()
    with closing(store.connect(path)) as db:
        store.review(db, key, 'verified', now=112)
        assert 'previous' not in latest()
        assert 'Original' in db.execute('SELECT record FROM history').fetchone()[0]
        publish('Third')
        assert latest()['previous']['title'] == 'Second'
        store.review(db, key, 'hidden', now=113)
        publish('Fourth')
        publish('Fifth')
        store.review(db, key, 'verified', now=114)
        assert 'previous' not in latest()
        publish('Sixth')
        publish('Seventh')
        assert latest()['previous']['title'] == 'Sixth'
        db.execute('DROP TABLE headline_visibility')
        assert 'previous' not in latest()
    with closing(store.connect(path)) as db:
        assert 'previous' not in latest()
        publish('Eighth')
        assert 'previous' not in latest()
        publish('Ninth')
        assert latest()['previous']['title'] == 'Eighth'
