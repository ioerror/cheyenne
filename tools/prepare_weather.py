import argparse
import array
import base64
from datetime import datetime, timezone
from http.client import HTTPException, HTTPSConnection
import json
from pathlib import Path
import re
import sys
import time
from xml.etree import ElementTree

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meteo import CYCLE, READY_AFTER, STEP, Meteo, MeteoError, decode_grib2
from sitrep.collector import write_file
from sitrep.products import _read

LIMIT = 5 * 1024 * 1024
CELLS = 360 * 181
FIELDS = {
    'u': ('UGRD:10 m above ground', 10, 0),
    'v': ('VGRD:10 m above ground', 10, 0),
    'temperature': ('TMP:2 m above ground', 10, -273.15),
    'rain': ('PRATE:surface', 36000, 0),
    'clouds': ('TCDC:entire atmosphere', 10, 0)
}
GFS = 'noaa-gfs-bdp-pds.s3.amazonaws.com'
GLM = 'noaa-goes19.s3.amazonaws.com'


def require(valid):
    if not valid:
        raise ValueError('Check the weather data.')


def request(host, path, start=None, end=None):
    require(host in (GFS, GLM))
    headers = {'User-Agent': 'Cheyenne weather', 'Accept-Encoding': 'identity'}
    limit = 1024 * 1024
    if start is not None:
        require(0 <= start < end and end - start <= limit)
        headers['Range'] = f'bytes={start}-{end - 1}'
        limit = end - start
    conn = HTTPSConnection(host, timeout=12)
    try:
        conn.request('GET', '/' + path, headers=headers)
        with conn.getresponse() as response:
            if response.status != (200 if start is None else 206):
                raise OSError('NOAA status ' + str(response.status))
            if start is not None:
                require(response.getheader('Content-Range', '').startswith(f'bytes {start}-{end - 1}/'))
            result = response.read(limit + 1)
            require(0 < len(result) <= limit and (start is None or len(result) == limit))
            return result
    finally:
        conn.close()


def model(now, fetch=request, wind_only=False):
    cycle = int((now - READY_AFTER) // CYCLE) * CYCLE
    step = round((now - cycle) / STEP) * 3
    path = Meteo._path(cycle, step)
    index = fetch(GFS, path + '.idx').decode('ascii').splitlines()
    result = dict(valid=cycle + step * 3600, run=cycle)
    for name, (field, scale, offset) in FIELDS.items():
        if wind_only and name not in ('u', 'v'):
            continue
        for line, following in zip(index, index[1:]):
            if ':' + field + ':' not in line and ':' + field + ' (' not in line:
                continue
            start, end = int(line.split(':')[1]), int(following.split(':')[1])
            raw = fetch(GFS, path, start, end)
            require(raw[:4] == b'GRIB' and raw[-4:] == b'7777' and int.from_bytes(raw[8:16], 'big') == len(raw))
            pos = 16
            while pos < len(raw) - 4:
                length = int.from_bytes(raw[pos:pos + 4], 'big')
                require(5 <= length <= len(raw) - 4 - pos)
                pos += length
            x, y, lat, lon, values = decode_grib2(raw)
            require((x, y, lat, lon) == (360, 181, 90, 0) and len(values) == CELLS)
            data = array.array('h', (round((v + offset) * scale) for v in values))
            if sys.byteorder != 'little':
                data.byteswap()
            result[name] = base64.b64encode(data).decode('ascii')
            break
    require('u' in result and 'v' in result)
    return result


def flashes(raw):
    from h5lite import H5, _decode_simple

    dataset = H5(lambda offset, n: raw[offset:offset + n])

    def column(name):
        ds = dataset.get('/flash_' + name)
        require(len(ds.shape) == 1 and 0 <= ds.shape[0] <= 20000)
        n = ds.shape[0]
        if not n:
            return []
        require(ds.dtype.size in (1, 2, 4, 8))
        data = _decode_simple(ds.dtype, ds.read_all(), n)
        return [data] if n == 1 else data

    lat, lon, quality = column('lat'), column('lon'), column('quality_flag')
    require(len(lat) == len(lon) == len(quality))
    return [[round(x, 3), round(y, 3)] for x, y, flag in zip(lon, lat, quality)
            if flag == 0 and -180 <= x <= 180 and -90 <= y <= 90][:2000]


def lightning(now, fetch=request):
    stamp = datetime.fromtimestamp(now - 300, timezone.utc)
    prefix = stamp.strftime('GLM-L2-LCFA/%Y/%j/%H/')
    listing = fetch(GLM, '?list-type=2&prefix=' + prefix)
    require(b'<!' not in listing)
    root = ElementTree.fromstring(listing)
    keys = [k.text for k in root.findall('.//{*}Key')
            if re.fullmatch(prefix + r'OR_GLM-L2-LCFA_G19_s[0-9]{14}_e[0-9]{14}_c[0-9]{14}\.nc', k.text or '')]
    require(keys)
    key = max(keys)
    date = key.split('_s')[1][:13]
    start = int(datetime.strptime(date, '%Y%j%H%M%S').replace(tzinfo=timezone.utc).timestamp())
    require(0 <= now - start <= 5400)
    return dict(time=start, points=flashes(fetch(GLM, key)))


def validate(data):
    require(isinstance(data, dict) and set(data) == {'version', 'frames', 'lightning'} and data['version'] == 1)
    frames = data['frames']
    require(isinstance(frames, list) and 0 < len(frames) <= 4)
    previous = 0
    for frame in frames:
        require(isinstance(frame, dict) and {'run', 'valid', 'u', 'v'} <= set(frame) <= {'run', 'valid', *FIELDS})
        require(all(type(frame[k]) is int and 0 < frame[k] < 253402300800 for k in ('run', 'valid')))
        require(frame['run'] <= frame['valid'] and previous < frame['valid'])
        previous = frame['valid']
        for field in set(frame).intersection(FIELDS):
            value = frame[field]
            require(isinstance(value, str) and len(base64.b64decode(value, validate=True)) == CELLS * 2)
    sample = data['lightning']
    if sample is not None:
        require(isinstance(sample, dict) and set(sample) == {'time', 'points'})
        require(type(sample['time']) is int and 0 < sample['time'] < 253402300800)
        require(isinstance(sample['points'], list) and len(sample['points']) <= 2000)
        for xy in sample['points']:
            require(isinstance(xy, list) and len(xy) == 2 and
                    all(type(v) in (float, int) and -b <= v <= b for v, b in zip(xy, (180, 90))))
    return data


def refresh(path, now, glm=False, fetch=request, wind_only=False):
    require(not (glm and wind_only))
    data = validate(json.loads(_read(path, LIMIT))) if path.exists() else dict(version=1, frames=[], lightning=None)
    frames = data['frames']
    if wind_only:
        for old in frames:
            for field in ('temperature', 'rain', 'clouds'):
                old.pop(field, None)
    if not frames or abs(frames[-1]['valid'] - now) > STEP / 2 or not wind_only and 'temperature' not in frames[-1]:
        frame = model(now, fetch, wind_only)
        data['frames'] = [old for old in frames if frame['valid'] - 4 * STEP < old['valid'] < frame['valid']][-3:] + [frame]
    if glm:
        from h5lite import H5Error
        try:
            data['lightning'] = lightning(now, fetch)
        except (OSError, ValueError, HTTPException, ElementTree.ParseError, KeyError, H5Error) as error:
            print('No new GOES sample.', type(error).__name__, file=sys.stderr)
    else:
        data['lightning'] = None
    body = json.dumps(validate(data), separators=(',', ':'), allow_nan=False).encode('ascii')
    require(len(body) <= LIMIT)
    write_file(path, body)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Cache surface weather from NOAA.')
    parser.add_argument('--output', type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--wind-only', action='store_true', help='Request only the surface wind components.')
    mode.add_argument('--lightning', action='store_true', help='Include a 20 second GOES-19 sample.')
    args = parser.parse_args()
    try:
        refresh(args.output, int(time.time()), args.lightning, wind_only=args.wind_only)
    except (OSError, ValueError, HTTPException, MeteoError) as error:
        parser.error(str(error))
