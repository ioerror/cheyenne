import argparse
import csv
from io import StringIO
import json
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sitrep.collector import write_file
from sitrep.products import _read
from sitrep.store import encode

POINTS = ('airports', 'ports', 'power', 'radio')
LINES = ('railways', 'cables', 'transmission')
LIMIT = 5 * 1024 * 1024


def require(ok):
    if not ok:
        raise ValueError('Check the infrastructure data.')


def valid_point(xy):
    return (isinstance(xy, list) and len(xy) == 2 and
            all(type(v) in (float, int) and -b <= v <= b for v, b in zip(xy, (180, 90))))


def validate(data):
    require(isinstance(data, dict) and set(data) == {'type', 'features'} and data['type'] == 'FeatureCollection')
    require(isinstance(data['features'], list) and 0 < len(data['features']) <= 30000)
    count = 0
    for row in data['features']:
        require(isinstance(row, dict) and set(row) == {'type', 'properties', 'geometry'} and row['type'] == 'Feature')
        props = row['properties']
        require(isinstance(props, dict) and set(props) == {'kind', 'name', 'source'})
        require(all(isinstance(v, str) and v.isprintable() and 0 < len(v.strip()) <= 160 for v in props.values()))
        geometry = row['geometry']
        require(isinstance(geometry, dict) and set(geometry) == {'type', 'coordinates'})
        xy = geometry['coordinates']
        if props['kind'] in POINTS:
            require(geometry['type'] == 'Point' and valid_point(xy))
        else:
            require(props['kind'] in LINES and geometry['type'] == 'LineString')
            require(isinstance(xy, list) and 2 <= len(xy) <= 20000 and all(map(valid_point, xy)))
            count += len(xy)
            require(count <= 180000)
    return data


def feature(kind, name, source, coordinates):
    geometry = dict(type='Point' if kind in POINTS else 'LineString', coordinates=coordinates)
    return dict(type='Feature', geometry=geometry, properties=dict(kind=kind, name=name, source=source))


def stations(source, kind):
    for row in csv.DictReader(StringIO(_read(source, 48 * 1024 * 1024).decode('utf-8-sig'))):
        if kind == 'airports' and row.get('type') not in ('large_airport', 'medium_airport') and row.get('scheduled_service') != 'yes':
            continue
        if kind == 'power':
            fields, label, owner = ('longitude', 'latitude'), ['name', 'primary_fuel'], 'WRI Global Power Plant Database'
        else:
            fields, label, owner = ('longitude_deg', 'latitude_deg'), ['ident', 'name'], 'OurAirports'
            label.extend(['type', 'frequency_khz'] if kind == 'radio' else ['iata_code'])
        name = ' / '.join(row[f].strip() for f in label if row.get(f))
        if kind == 'radio' and row.get('frequency_khz'):
            name += ' kHz'
        if not name or not all(row.get(f) for f in fields):
            continue
        yield feature(kind, name[:160], owner, [round(float(row[k]), 5) for k in fields])


def natural(folder):
    import shapefile

    for kind in ('ports', 'railroads'):
        path = folder / ('ne_10m_' + kind + '.zip')
        if not path.is_file():
            continue
        with shapefile.Reader(str(path)) as reader:
            for record in reader.iterShapeRecords():
                props = {k.lower(): v for k, v in record.record.as_dict().items()}
                name = str(props.get('name') or props.get('type') or kind.title()).strip()
                geo = record.shape.__geo_interface__
                xy = geo['coordinates']
                if geo['type'] == 'Point' and kind == 'ports':
                    yield feature(kind, name, 'Natural Earth', [round(v, 5) for v in xy[:2]])
                if kind == 'railroads' and geo['type'] in ('LineString', 'MultiLineString'):
                    for segment in xy if geo['type'] == 'MultiLineString' else [xy]:
                        from shapely.geometry import LineString
                        line = LineString(segment).simplify(.025)
                        yield feature('railways', name, 'Natural Earth', [[round(x, 4), round(y, 4)] for x, y in line.coords])


def main():
    parser = argparse.ArgumentParser(description='Prepare local points and lines for the infrastructure layer.')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--airports', type=Path, help='Read an OurAirports airport CSV file.')
    parser.add_argument('--navaids', type=Path, help='Read an OurAirports navigation aids CSV file.')
    parser.add_argument('--plants', type=Path, help='Read a WRI power station CSV file.')
    parser.add_argument('--natural-earth', type=Path, help='Read local port and railroad files.')
    parser.add_argument('--geojson', type=Path, action='append', default=[])
    args = parser.parse_args()
    try:
        rows = []
        for source, kind in [(args.airports, 'airports'), (args.navaids, 'radio'), (args.plants, 'power')]:
            if source:
                rows.extend(stations(source, kind))
        if args.natural_earth:
            rows.extend(natural(args.natural_earth))
        for source in args.geojson:
            rows.extend(validate(json.loads(_read(source, LIMIT)))['features'])
        raw = encode(validate(dict(type='FeatureCollection', features=rows))).encode('ascii')
        require(len(raw) <= LIMIT)
        write_file(args.output, raw)
    except (OSError, ImportError, ValueError, csv.Error) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
