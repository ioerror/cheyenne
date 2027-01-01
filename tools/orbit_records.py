import argparse
from html import unescape
from http.client import HTTPSConnection
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import urlsplit

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sitrep import discos, flashes, ilrs, iod, satnogs
from sitrep.products import _read
from sitrep.store import encode


LIMIT = 8 * 1024 * 1024
PARSERS = {'iod': iod.parse, 'radio': satnogs.parse, 'flash': flashes.parse,
           'laser': ilrs.parse, 'discos': discos.parse}


def source(name):
    match = re.fullmatch(r'discos-([1-9][0-9]{0,5})\.json', name)
    if match and int(match[1]) <= 339999:
        return 'discos', f'https://discosweb.esoc.esa.int/api/objects?filter=eq(satno,{match[1]})'
    session = re.fullmatch(r'ilrs-([1-9][0-9]{0,9})\.crd', name)
    if session:
        return 'laser', f'https://edc.dgfi.tum.de/en/data/npt2/{session[1]}/'
    if name == 'transmitters.json':
        return 'radio', 'https://db.satnogs.org/api/transmitters/'
    match = re.fullmatch(r'(iod|flash)-([A-Z][a-z]{2}-[0-9]{4})-([0-9]{4})\.txt', name)
    if match:
        kind, month, message = match.groups()
        return kind, f'https://www.satobs.org/seesat/{month}/{message}.html'
    raise ValueError('Check the satellite file name.')


def decode(kind, raw):
    if kind in ('radio', 'discos'):
        return raw
    text = raw.decode('utf-8', errors='replace')
    if kind == 'laser':
        block = re.search(r'<p class=["\']code["\']>(.*?)</p>', text, re.S)
        if not block or '>Valid</td>' not in text:
            raise ValueError('Select a valid ILRS session.')
        lines = (unescape(line).replace('\xa0', ' ').strip() for line in block[1].split('<br>'))
        return ('\n'.join(line for line in lines if line) + '\n').encode('ascii')
    article = re.search(r'<pre\b[^>]*\bid=["\']body["\'][^>]*>(.*?)</pre>', text, re.S | re.I)
    if not article:
        raise ValueError('Select a SeeSat-L report.')
    lines = unescape(re.sub('<[^>]+>', '', article[1])).splitlines()

    def fields(line):
        return line[:64] if kind == 'iod' else line[:28] + '     ' + line[33:53]

    return ('\n'.join(fields(line) for line in lines if PARSERS[kind](line)) + '\n').encode()


def fetch(directory, name, refresh=False):
    kind, url = source(name)
    target = directory / name
    if target.exists() and not refresh:
        return len(read_file(target, kind))
    headers = {'User-Agent': 'Cheyenne/1'}
    if kind == 'discos':
        token = os.environ.get('DISCOS_TOKEN', '')
        if not re.fullmatch(r'[!-~]{1,4096}', token):
            raise ValueError('Set DISCOS_TOKEN for the ESA download.')
        headers.update({'Authorization': 'Bearer ' + token, 'DiscosWeb-Api-Version': '2'})
    parts = urlsplit(url)
    connection = HTTPSConnection(parts.hostname, timeout=30)
    try:
        connection.request('GET', parts.path + ('?' + parts.query if parts.query else ''), headers=headers)
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f'{parts.hostname} returned HTTP {response.status}.')
        raw = response.read(LIMIT + 1)
    finally:
        connection.close()
    if len(raw) > LIMIT:
        raise ValueError('Use a smaller satellite file.')
    body = decode(kind, raw)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(body)
        rows = read_file(temp, kind, name)
        os.replace(temp, target)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return len(rows)


def read_file(path, kind, name=None):
    rows = PARSERS[kind](_read(path, LIMIT).decode('utf-8'))
    if kind == 'discos' and (len(rows) != 1 or f"discos-{rows[0]['norad']}.json" != (name or path.name)):
        raise ValueError('Select the DISCOS record for the requested NORAD number.')
    if not rows:
        raise ValueError('No valid satellite records in ' + path.name)
    return rows


def collect(directory, output):
    directory = directory.absolute()
    if (directory.resolve(strict=True) != directory or not directory.is_dir()
            or directory.is_relative_to(output.resolve())):
        raise ValueError('Keep satellite inputs outside the site and remove links.')
    files = []
    size = 0
    for path in directory.iterdir():
        if path.name.startswith('.'):
            continue
        kind, url = source(path.name)
        size += path.lstat().st_size
        if size > 4 * LIMIT or len(files) >= 128:
            raise ValueError('Use at most 128 satellite files and 32 MiB.')
        files.append((kind, url, path))
    groups = []
    count = 0
    for kind, url, path in sorted(files):
        rows = read_file(path, kind)
        count += len(rows)
        if count > 25000:
            raise ValueError('Use at most 25000 satellite records.')
        groups.append(dict(kind=kind, source=url, rows=rows))
    data = encode(groups).encode('ascii')
    if not groups or len(data) > LIMIT:
        raise ValueError('Use a nonempty collection of at most 8 MiB.')
    return data


def main():
    parser = argparse.ArgumentParser(description='Cache satellite records for the world map.')
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--refresh', action='store_true')
    parser.add_argument('files', nargs='+')
    args = parser.parse_args()
    args.cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.cache.resolve() != args.cache.absolute():
        parser.error('Remove links from the cache path.')
    for name in dict.fromkeys(args.files):
        print(name, fetch(args.cache, name, args.refresh))


if __name__ == '__main__':
    main()
