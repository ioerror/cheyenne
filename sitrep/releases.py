import argparse
from contextlib import closing
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
import time

from . import series, store
from .products import _read
from .regions import identifier


def save(db, mapping, release, body, acquired):
    fields = {'source', 'metric', 'publisher', 'area', 'scale', 'basis', 'unit', 'period', 'value',
              'frequency', 'currency', 'columns'}
    if set(mapping) != fields or not isinstance(release, dict):
        raise ValueError('Check the mapping and the local release receipt.')
    source, metric = identifier(mapping['source']), identifier(mapping['metric'])
    columns, count = release['columnas'], release['filas']
    if (columns != mapping['columns'] or not isinstance(columns, list) or not 2 <= len(columns) <= 64
            or not all(isinstance(k, str) and k.strip() for k in columns) or len(set(columns)) != len(columns)
            or not {mapping['period'], mapping['value']} <= set(columns) or mapping['period'] == mapping['value']
            or type(count) is not int or not 1 <= count <= 10000 or len(body) > 4 * 1024 * 1024):
        raise ValueError('Check the column names and the number of rows.')
    for field in ('publisher', 'area', 'scale', 'basis', 'unit'):
        if not isinstance(mapping[field], str) or not mapping[field].strip() or len(mapping[field]) > 200:
            raise ValueError('Check the series description.')
    if mapping['frequency'] not in ('year', 'month', 'day') or not re.fullmatch('[A-Z]{3}', mapping['currency']):
        raise ValueError('Specify the period and currency. Use XXX if there is no currency.')
    credit = release['como_citar']
    issued = release['issued']
    if not isinstance(credit, str) or not credit.strip() or len(credit) > 2048:
        raise ValueError('Supply the source citation.')
    if type(issued) is not int or not 0 <= issued <= acquired or sha256(body).hexdigest() != release['sha256']:
        raise ValueError('Check the issue time and the file digest.')
    reader = csv.DictReader(StringIO(body.decode('utf-8-sig'), newline=''), strict=True)
    if reader.fieldnames != columns:
        raise ValueError('The CSV header does not match the catalog.')
    observations = {}
    for row in reader:
        if None in row or None in row.values() or row[mapping['period']] in observations or len(observations) >= count:
            raise ValueError('Check the CSV fields and periods.')
        for column in ('moneda', 'currency'):
            if column in row and row[column] != mapping['currency']:
                raise ValueError('The CSV currency does not match the series.')
        period, value = row[mapping['period']], row[mapping['value']].strip()
        observations[period] = dict(time=period, time_precision=mapping['frequency'], metric=metric,
                                    location=mapping['area'], unit=mapping['unit'], value=float(value) if value else None)
    if len(observations) != count:
        raise ValueError('The number of rows does not match the catalog.')
    signature = store.encode(mapping)
    record = store.encode({k: release[k] for k in ('columnas', 'filas', 'como_citar', 'issued', 'sha256')})
    db.execute('SAVEPOINT import_release')
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS indicator_releases (
            source TEXT, metric TEXT, issued INTEGER, acquired INTEGER, mapping TEXT, receipt TEXT,
            PRIMARY KEY(source, metric, issued)) WITHOUT ROWID""")
        latest = db.execute("""SELECT * FROM indicator_releases WHERE source=? AND metric=?
                               ORDER BY issued DESC LIMIT 1""", (source, metric)).fetchone()
        if latest:
            if latest['mapping'] != signature:
                raise ValueError('Use a new series for a different mapping.')
            if latest['receipt'] == record:
                return 0
            if issued <= latest['issued'] or acquired <= latest['acquired']:
                raise ValueError('Select a later release.')
        elif series.history(db, source, metric, limit=1):
            raise ValueError('Use a separate series for the imported data.')
        db.execute('INSERT INTO indicator_releases VALUES(?,?,?,?,?,?)',
                   (source, metric, issued, acquired, signature, record))
        return series.record(db, source, observations.values(), acquired)
    except BaseException:
        db.execute('ROLLBACK TO import_release')
        raise
    finally:
        db.execute('RELEASE import_release')


def main():
    parser = argparse.ArgumentParser(description='Read a checked CSV release without a network connection.')
    parser.add_argument('database', type=Path)
    parser.add_argument('mapping', type=Path)
    parser.add_argument('receipt', type=Path)
    parser.add_argument('csv', type=Path)
    args = parser.parse_args()
    try:
        mapping = json.loads(_read(args.mapping, 16384))
        release = json.loads(_read(args.receipt, 16384))
        with closing(store.connect(args.database)) as db:
            save(db, mapping, release, _read(args.csv, 4 * 1024 * 1024), int(time.time()))
            rows = series.history(db, mapping['source'], mapping['metric'], revisions=True, limit=10000)
            receipts = db.execute('SELECT acquired, receipt FROM indicator_releases WHERE source=? AND metric=? '
                                  'ORDER BY acquired', (mapping['source'], mapping['metric']))
            print(store.encode(dict(mapping=mapping, releases=[dict(json.loads(r), acquired=t) for t, r in receipts],
                                    observations=rows)))
    except (OSError, KeyError, ValueError, TypeError, csv.Error) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
