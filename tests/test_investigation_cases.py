from pathlib import Path
from urllib.parse import urlsplit

import pytest

from test_board import browser as board_browser


browser = board_browser
pytestmark = pytest.mark.browser
WEB = Path(__file__).resolve().parents[1] / 'web'
ORIGIN = 'http://127.0.0.1:8642'
REFERENCE = dict(region='example', snapshot='2' * 16, id='report')
ROW = dict(title='Report <source>', point=[3, 5], time=1000, source='Sample')
ITEM = dict(created=1100, sha256='3' * 64, entry=dict(title='One', note='Original note',
            evidence=dict(REFERENCE, report=ROW, sha256='2' * 64)))


def page_for(browser, phone, posts):
    page = browser.new_page(viewport=dict(width=390, height=820), accept_downloads=True)
    page.set_default_timeout(6000)

    def serve(route):
        path = urlsplit(route.request.url)
        if path.path == '/':
            mode = 'phone' if phone else 'hosted'
            return route.fulfill(content_type='text/html', body=f'''<html data-{mode}>
                <link rel="stylesheet" href="/css/board.css">
                <body><div id="modal" hidden></div><div id="toasts"></div></body></html>''')
        if path.path == '/dynamic/flights/cases.json':
            if route.request.method == 'POST':
                assert route.request.headers['x-cheyenne-watch'] == '1'
                posts.append(route.request.post_data_json)
                return route.fulfill(json={'case': '1' * 64})
            if 'case=' in path.query:
                return route.fulfill(json={'items': [ITEM]})
            return route.fulfill(json={'items': [dict(title='One', case='1' * 64, count=1)]})
        if path.path.startswith(('/js/', '/css/', '/vendor/')):
            return route.fulfill(path=WEB / path.path.lstrip('/'))
        return route.abort()

    page.route('**/*', serve)
    page.goto(ORIGIN)
    page.evaluate("""async () => {
        window.cheyenne = { S: { target: [4, 6] } };
        await (await import('/js/investigations.js')).openInvestigations();
    }""")
    return page


@pytest.mark.parametrize('phone', [True, False])
def test_share_selected_record_and_point(browser, phone):
    posts = []
    page = page_for(browser, phone, posts)
    try:
        page.fill('#inv-question', 'Private question')
        page.fill('#inv-conclusions', 'Private conclusion')
        page.fill('.inv-handle', 'Private name')
        page.click('#inv summary')
        page.get_by_text('One (1)').click()
        page.get_by_text('Pin to investigation').click()
        page.get_by_text('Pinned', exact=True).wait_for()
        assert page.locator('.inv-tray-card b').text_content() == ROW['title']
        pin = page.evaluate("""async () => {
            const store = await import('/js/invstore.js');
            return (await store.tracesOf(store.activeId()))[0].record;
        }""")
        assert pin == ITEM and not posts
        page.get_by_text('Annotate', exact=True).click()
        for index in range(2):
            if index:
                page.get_by_text('Open case', exact=True).click()
                page.get_by_text('Add note', exact=True).click()
            page.get_by_placeholder('New case note').fill('Review')
            expected = dict(title='One', note='Review')
            if index:
                expected['point'] = [4, 6]
            else:
                expected['reference'] = REFERENCE
            if phone:
                assert not page.locator('input[type=password]').count()
            else:
                page.get_by_placeholder('Writer name').fill('writer')
                page.get_by_placeholder('Writer password').fill('temporary')
                expected.update(user='writer', password='temporary')
            page.get_by_text('Save case note' if phone else 'Share case note', exact=True).click()
            page.get_by_text('Saved', exact=True).wait_for()
            assert len(posts) == index + 1 and posts[index] == expected
        assert 'temporary' not in page.evaluate('JSON.stringify(localStorage)')
    finally:
        page.close()


def test_verify_evidence_zip_without_upload(browser):
    from io import BytesIO
    from zipfile import ZipFile

    from sitrep.flight_package import package, verify_package
    from test_flight_package import sample_case

    posts = []
    page = page_for(browser, True, posts)
    try:
        page.click('#inv summary')
        page.get_by_text('One (1)').click()
        page.get_by_text('Pin to investigation').click()
        page.get_by_text('Pinned', exact=True).wait_for()
        page.get_by_text('PLACE', exact=True).click()
        page.get_by_text('EXPORT', exact=True).click()
        with page.expect_download() as downloaded:
            page.get_by_text('Save evidence JSON', exact=True).click()
        assert downloaded.value.path().read_bytes() == page.evaluate(
            'item => JSON.stringify({version: 1, items: [item]}, null, 2)', ITEM).encode()
        raw = package(sample_case())
        upload = page.locator('#modal input[type=file]')

        def check(data, expected):
            upload.set_input_files(dict(name='case.zip', mimeType='application/zip', buffer=data))
            page.locator('#modal output').filter(has_text=expected).wait_for()

        check(raw, str(len(verify_package(raw))) + ' files match the manifest.')
        changed = BytesIO()
        with ZipFile(BytesIO(raw)) as z, ZipFile(changed, 'w') as archive:
            for name in z.namelist():
                archive.writestr(name, z.read(name) if name != 'reports.json' else b'{}')
        check(changed.getvalue(), 'Digest mismatch for reports.json')
        check(raw[:-1], 'Cannot verify this ZIP.')
        assert not posts
    finally:
        page.close()
