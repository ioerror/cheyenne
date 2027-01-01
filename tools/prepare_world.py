import argparse
from datetime import date
from html import escape
from http.client import HTTPException
import json
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sitrep import orbits
from sitrep.products import _read
from sitrep.publish import check_output, install
from sitrep.regions import identifier, point
from sitrep.store import digest, encode


def report(folder):
    slug = identifier(folder.name)
    if any((folder / name).is_symlink() for name in
           ('index.html', 'data', 'data/latest.json', 'data/snapshots')):
        return
    if not (folder / 'index.html').is_file() or not (folder / 'data/latest.json').is_file():
        return
    latest = json.loads((folder / 'data/latest.json').read_bytes())
    path = latest['snapshot']
    if latest['version'] != 1 or not re.fullmatch(r'data/snapshots/[a-f0-9]{16}\.json', path):
        return
    if (folder / path).is_symlink() or not (folder / path).is_file():
        return
    body = (folder / path).read_bytes()
    if digest(body) != Path(path).stem:
        return
    data = json.loads(body)
    if data['version'] != 1 or not all(isinstance(data[k], list) for k in ('events', 'sources')):
        return
    region = data['region']
    name, country = region['name'], region['country']
    if not isinstance(name, str) or not name.strip() or not re.fullmatch('[A-Z]{2}', country):
        return
    lon, lat = point(region['center'])
    return name.strip(), slug, country, lon, lat


def reports(output):
    entries = []
    for folder in output.iterdir():
        if folder.is_symlink() or not folder.is_dir():
            continue
        try:
            entry = report(folder)
        except (KeyError, OSError, TypeError, ValueError, OverflowError):
            continue
        if entry:
            entries.append(entry)
    return sorted(entries, key=lambda row: (row[0].casefold(), row[1]))


def coastline(land):
    if land is None:
        return dict(type='MultiPolygon', coordinates=[])
    if land.suffix == '.geojson':
        from sitrep.products import _read
        from sitrep.regions import read_boundary
        return read_boundary(json.loads(_read(land, 16 * 1024 * 1024)))

    import shapefile
    from shapely import get_parts, union_all
    from shapely.geometry import shape

    if not land.is_file():
        raise ValueError('Select the local Natural Earth land file.')
    parts = []
    with shapefile.Reader(str(land)) as reader:
        for record in reader.iterShapes():
            parts.append(shape(record.__geo_interface__).simplify(0.25, preserve_topology=False))
    shapes = []
    for polygon in get_parts(union_all(parts)):
        if polygon.geom_type != 'Polygon' or polygon.area < 0.1:
            continue
        shape_rings = []
        for ring in (polygon.exterior, *polygon.interiors):
            shape_rings.append([[round(x, 4), round(y, 4)] for x, y in ring.coords])
        shapes.append(shape_rings)
    if not shapes:
        raise ValueError('The land file has no coastlines.')
    return dict(type='MultiPolygon', coordinates=shapes)


def render(entries):
    links = []
    for name, slug, country, lon, lat in entries:
        title = escape(name)
        links.append(f'<a href="./{slug}/" data-lon="{lon}" data-lat="{lat}" '
                     f'data-code="{country}"><span class="tag">{country}</span> {title}</a>')
    template = (ROOT / 'viewer/world.html').read_text(encoding='ascii')
    return template.format(links='\n'.join(links), count=len(entries))


def assets():
    board = ROOT / 'web'
    vendor = board / 'vendor'
    for name in ('globe', 'basemap', 'state', 'meteo', 'schedule', 'util', 'maritime-registration'):
        yield board / 'js' / (name + '.js')
    for name in ('world.css', 'theme.js', 'quiet.js', 'dashboard.js', 'infrastructure.js', 'cases.js', 'vessels.js', 'weather.js', 'density.js', 'compare-map.js', 'coverage-grid.js', 'areas.js', 'changes.js', 'timeline.js', 'atlas.js', 'theme.css', 'world.js', 'explore.css', 'explore.js', 'world-area.js', 'world-clouds.js', 'world-imagery.js', 'world-borders.js', 'perspective.js', 'traffic.js', 'i18n.js', 'track.js', 'inspect.js', 'inspect.css',
                 'nearby.js', 'nearby.css', 'orbits.js', 'orbits.css', 'sky.js', 'sky.css', 'space.js'):
        yield ROOT / 'viewer' / name
    yield board / 'css/board.css'
    for name in ('maplibre-gl.js', 'maplibre-gl.css', 'licenses/maplibre-gl-js.txt',
                 'satellite.min.js', 'licenses/satellite-js.txt',
                 'licenses/ibm-plex-mono-OFL.txt', 'licenses/share-tech-mono-OFL.txt'):
        yield vendor / name
    yield vendor / 'fonts/fonts.css'
    yield from (vendor / 'fonts').glob('*.woff2')


ACTIVE_BYTES = 8 * 1024 * 1024


def active_catalog(rows, fetched):
    if type(fetched) is not int or not 0 < fetched <= time.time() + 300:
        raise ValueError('Check the orbit file time.')
    catalog = {}
    for row in rows:
        code = row['norad']
        if code == '00000' or code in catalog or len(catalog) >= 25000:
            raise ValueError('Use at most 25000 different satellites.')
        catalog[code] = dict(row, catalog='active', fetched=fetched)
    data = encode(list(catalog.values())).encode('ascii')
    if not catalog or len(data) > ACTIVE_BYTES:
        raise ValueError('Use a nonempty satellite catalog of at most 8 MiB.')
    return data


def orbit_group(path, output):
    path = path.absolute()
    if path != path.resolve(strict=True) or path.is_relative_to(output.resolve()):
        raise ValueError('Keep the satellite list outside the site and remove links.')
    return group_attributes(json.loads(_read(path, 4096)))


def group_attributes(group):
    if not isinstance(group, dict) or set(group) != {'label', 'ids'}:
        raise ValueError('Supply a group label and satellite IDs.')
    label, ids = group['label'], group['ids']
    if not isinstance(label, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 .&()-]{0,29}', label):
        raise ValueError('Use a short group label.')
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 64
            or any(type(i) is not int or not 1 <= i <= 339999 for i in ids) or len(set(ids)) != len(ids)):
        raise ValueError('Use 1 to 64 different NORAD numbers.')
    return f'data-orbit-label="{escape(label)}" data-orbit-picks="{",".join(map(str, sorted(ids)))}"'


def orbit_states(directory, output):
    directory = directory.absolute()
    if directory.resolve(strict=True) != directory or directory.is_relative_to(output.resolve()):
        raise ValueError('Keep the GCAT files outside the site and remove links.')

    def table(name, fields):
        lines = iter(_read(directory / name, ACTIVE_BYTES).decode('utf-8').splitlines())
        columns = next(lines, '').split('\t')
        stamp = next(lines, '').split()
        if (len(stamp) < 5 or stamp[:2] != ['#', 'Updated'] or len(set(columns)) != len(columns)
                or not set(fields).issubset(columns)):
            raise ValueError('Check the GCAT table header.')
        month = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split().index(stamp[3]) + 1
        indices = [columns.index(key) for key in fields]

        def rows():
            for line in lines:
                parts = line.split('\t')
                if len(parts) != len(columns):
                    raise ValueError('Check the GCAT table columns.')
                yield [parts[i].strip() for i in indices]

        return date(int(stamp[2]), month, int(stamp[4])).isoformat(), rows()

    _, orgs = table('orgs.tsv', ['#Code', 'ShortEName', 'ShortName'])
    names = {}
    for code, short, local in orgs:
        if code in names:
            raise ValueError('Check the GCAT organization codes.')
        names[code] = local if short == '-' else short
    stamp, records = table('active.tsv', ['#JCAT', 'Piece', 'OwnState', 'Owner', 'Class'])
    groups, seen = {}, set()
    for code, piece, state, owner, sector in records:
        if not re.fullmatch(r'S[0-9]{5,6}', code) or not re.fullmatch(r'[0-9]{4}-[0-9]{3}[A-Z]{1,3}', piece):
            continue
        number = int(code[1:])
        if not 1 <= number <= 339999 or number in seen or len(seen) >= 25000:
            raise ValueError('Check the GCAT satellite numbers.')
        seen.add(number)
        if not 1957 <= int(piece[:4]) <= 2056:
            continue
        labels = (names.get(state), names.get(owner))
        if not all(name and name != '-' and name.isprintable() and len(name) <= 80 for name in labels):
            continue
        if not re.fullmatch(r'[ABCD]{1,2}', sector):
            sector = '-'
        key = orbits.ALPHA5[number // 10000] + code[-4:] + piece[2:4] + piece[5:]
        groups.setdefault((*labels, sector), []).append(key)
    if not groups:
        raise ValueError('Select a GCAT table with satellite owners.')
    return dict(date=stamp, groups=[[*group, ids] for group, ids in sorted(groups.items())])


def place_index(output, entries):
    names = set()
    for _, slug, *_ in entries:
        base = output / slug
        latest = json.loads((base / 'data/latest.json').read_bytes())
        folder = latest.get('assets', '')
        if not re.fullmatch('assets/[0-9a-f]{16}/', folder):
            continue
        path = base / folder / 'land.geojson'
        if not path.is_file() or path.absolute() != path.resolve():
            continue
        data = json.loads(_read(path, 64 * 1024 * 1024))
        for feature in data.get('features', []):
            geometry = feature.get('geometry') or {}
            name = (feature.get('properties') or {}).get('name')
            if geometry.get('type') == 'Point' and isinstance(name, str) and 0 < len(name) <= 120:
                names.add((name, tuple(point(geometry['coordinates']))))
    return sorted(names)


def atlas_data(kind, raw):
    if kind == 'weather':
        from tools.prepare_weather import validate
    elif kind == 'infrastructure':
        from tools.prepare_infrastructure import validate
    else:
        raise ValueError('Select a map layer.')
    data = validate(json.loads(raw))
    return encode(data).encode('ascii')


def add_layer(page, folder, kind, source):
    path = source.absolute()
    if path != path.resolve(strict=True) or path.is_relative_to(folder.parent.resolve()):
        raise ValueError('Keep the layer file outside the site and remove links.')
    raw = atlas_data(kind, _read(path, 5 * 1024 * 1024))
    install(folder / (kind + '.json'), raw)
    return page.replace('id="map"', f'id="map" data-{kind}="{digest(raw)}"')


def build(output, land, borders=False, satellite=False, infrared=False, active_orbits=None, orbit_picks=None,
          gcat=None, orbit_records=None, weather=None, infrastructure=None):
    check_output(output)
    index = output / 'index.html'
    if index.is_symlink() or (index.exists() and b'content="Cheyenne world"' not in index.read_bytes()):
        raise ValueError('Use a directory without an existing site.')
    entries = reports(output)
    if not entries:
        raise ValueError('Publish at least one region in the world directory.')
    folder = output / 'world-assets'
    if folder.is_symlink() or (folder / 'index.html').exists():
        raise ValueError('Use a separate directory for the world assets.')
    page = render(entries)
    if orbit_picks is not None:
        page = page.replace('id="map"', 'id="map" ' + orbit_group(orbit_picks, output))
    if gcat is not None:
        states = escape(encode(orbit_states(gcat, output)))
        page = page.replace('id="map"', f'id="map" data-orbit-states="{states}"')
    if orbit_records is not None:
        from tools.orbit_records import collect
        records = collect(orbit_records, output)
        install(folder / 'records.json', records)
        page = page.replace('id="map"', f'id="map" data-orbit-records="{digest(records)}"')
    if weather is not None:
        page = add_layer(page, folder, 'weather', weather)
    if infrastructure is not None:
        page = add_layer(page, folder, 'infrastructure', infrastructure)
    if infrared:
        import common
        from tools.world_clouds import FRAMES, current, refresh
        cache = Path(common.CACHE) / 'sitrep/earth'
        satellite = True
        try:
            refresh(cache, time.time())
        except (OSError, ValueError, HTTPException, LookupError) as error:
            print('Cannot update the infrared map.', type(error).__name__, file=sys.stderr)
        if current(cache, time.time()):
            for name in FRAMES:
                install(folder / name, (cache / name).read_bytes())
            page = page.replace('id="map"', 'id="map" data-infrared')
    if satellite:
        import common
        from tools.world_imagery import blue_marble
        for name, data in blue_marble(Path(common.CACHE) / 'sitrep/earth'):
            install(folder / name, data)
        page = page.replace('id="map"', 'id="map" data-satellite')
    if borders:
        from tools.world_borders import political_map
        install(folder / 'borders.geojson', encode(political_map(land.parent)).encode('ascii'))
        page = page.replace('id="map"', 'id="map" data-borders')
    if active_orbits is not None:
        path = active_orbits.absolute()
        if path != path.resolve(strict=True) or path.is_relative_to(output.resolve()):
            raise ValueError('Keep the GP file outside the site and remove links.')
        fetched = int(path.stat().st_mtime)
        data = active_catalog(orbits._csv(_read(path, ACTIVE_BYTES)), fetched)
        install(folder / 'active.txt', data)
        page = page.replace('id="map"', 'id="map" data-active-orbits')
    globe = coastline(land)
    places = place_index(output, entries)
    if places:
        globe['places'] = places
    install(folder / 'land.geojson', encode(globe).encode('ascii'))
    for path in assets():
        install(folder / path.name, path.read_bytes())
    install(index, page.encode('ascii', errors='xmlcharrefreplace'))
    return index


def main():
    parser = argparse.ArgumentParser(description='Show the published reports on the Cheyenne globe.')
    parser.add_argument('--output', type=Path, required=True, help='Use the parent of the regional sites.')
    parser.add_argument('--land', type=Path, required=True, help='Use the local ne_10m_land.zip file.')
    parser.add_argument('--borders', action='store_true')
    parser.add_argument('--satellite', action='store_true')
    parser.add_argument('--infrared', action='store_true')
    parser.add_argument('--active-orbits', type=Path, help='Use a local CelesTrak GP CSV file.')
    parser.add_argument('--orbit-picks', type=Path, help='Highlight a group of satellites by NORAD number.')
    parser.add_argument('--gcat', type=Path, help='Read active.tsv and orgs.tsv from a local GCAT directory.')
    parser.add_argument('--orbit-records', type=Path, help='Read the local satellite record directory.')
    parser.add_argument('--weather', type=Path, help='Add a local NOAA weather file.')
    parser.add_argument('--infrastructure', type=Path, help='Add a local infrastructure GeoJSON file.')
    args = parser.parse_args()
    try:
        print(build(args.output, args.land, args.borders, args.satellite, args.infrared,
                    args.active_orbits, args.orbit_picks, args.gcat, args.orbit_records, args.weather, args.infrastructure))
    except ImportError:
        parser.error('Install pyshp and Shapely. Install Pillow for images.')
    except (OSError, ValueError, HTTPException) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
