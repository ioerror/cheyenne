import json
import math
import re


def parse(text):
    if not isinstance(text, (str, bytes)) or len(text) > 8 * 1024 * 1024:
        raise ValueError('Use a DISCOS response of at most 8 MiB.')
    page = json.loads(text)
    if not isinstance(page, dict) or 'errors' in page:
        raise ValueError('Check the DISCOS response.')
    rows = page.get('data')
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
        raise ValueError('Select a page with 1 to 1000 objects.')
    objects = []
    for row in rows:
        if not isinstance(row, dict) or row.get('type') not in ('object', 'objects'):
            raise ValueError('Check the DISCOS resource type.')
        code = str(row.get('id'))
        info = row.get('attributes')
        if not re.fullmatch('[1-9][0-9]{0,11}', code) or not isinstance(info, dict):
            raise ValueError('Check the DISCOS object.')
        number, piece = info.get('satno'), info.get('cosparId')
        if (type(number) is not int or not 1 <= number <= 339999 or not isinstance(piece, str)
                or not re.fullmatch(r'[0-9]{4}-[0-9]{3}[A-Z]{1,3}', piece)):
            continue
        result = dict(norad=number, piece=piece, discos=code)
        for key in ('name', 'objectClass', 'shape', 'mission'):
            value = info.get(key)
            if isinstance(value, str) and 0 < len(value) <= 100 and value.isprintable():
                result[key] = value
        for key in ('mass', 'height', 'width', 'depth', 'diameter', 'span'):
            value = info.get(key)
            if type(value) in (float, int) and 0 < value <= 1e9 and math.isfinite(value):
                result[key] = value
        objects.append(result)
    return objects
