import re
from datetime import datetime


EPOCHS = ('of date', '1855', '1875', '1900', '1950', '2000', '2050')
FORMATS = {1: (1, 1, 1), 2: (2, 2, 60), 3: (2, 3, 3600), 4: (1, 1, 1),
           5: (2, 2, 60), 6: (3, 3, 3600), 7: (1, 3, 3600)}


def _angle(field, width, mode):
    if len(field.rstrip()) < width or not re.fullmatch('[0-9]+ *', field):
        raise ValueError
    digits = field.replace(' ', '0')
    degrees = int(digits[:width])
    if mode == 3:
        return degrees + int(digits[width:]) / 10000
    minutes = int(digits[width:width + 2])
    if minutes >= 60:
        raise ValueError
    rest = digits[width + 2:]
    if mode == 2:
        return degrees + (minutes + int(rest) / 10 ** len(rest)) / 60
    seconds = int(rest) / 10 ** (len(rest) - 2)
    if seconds >= 60:
        raise ValueError
    return degrees + minutes / 60 + seconds / 3600


def _error(code):
    if not code.strip():
        return None
    if not re.fullmatch('[0-9]{2}', code):
        raise ValueError
    return float(code[0] + 'e' + str(int(code[1]) - 8))


def _position(line):
    if not re.fullmatch(r'[0-9]{5} [0-9]{2} [0-9]{3}[A-Z]{1,3} *', line[:15]):
        return
    if (not re.fullmatch(r'[0-9]{4} [EGFPBT ] [0-9]{12,17} *', line[16:40])
            or line[44] not in '1234567' or line[54] not in '+-'):
        return
    year = int(line[6:8])
    piece = str((1900 if year >= 57 else 2000) + year) + '-' + line[9:15].strip()
    stamp = line[23:40].replace(' ', '0')
    utc = datetime.strptime(stamp, '%Y%m%d%H%M%S%f')
    if utc.year < 1957 or not int(line[9:12]):
        return
    mode = int(line[44])
    local = mode in (4, 5, 6)
    if line[45] not in (' ' if local else ' 0123456'):
        return
    epoch = 'local' if local else EPOCHS[int(line[45].strip() or 0)]
    first, second, factor = FORMATS[mode]
    x = _angle(line[47:54], 3 if local else 2, first)
    y = _angle(line[55:61], 2, second)
    if not local:
        x *= 15
    if x >= 360 or y > 90 or int(line[:5]) == 0:
        return
    angle = _error(line[62:64])
    if angle is not None:
        angle = round(angle * factor, 10)
    return dict(norad=int(line[:5]), piece=piece, station=line[16:20], frame='Az/El' if local else 'RA/Dec',
                utc=utc.isoformat(timespec='milliseconds') + 'Z', epoch=epoch, x=round(x, 8),
                y=round(-y if line[54] == '-' else y, 8), timeError=_error(line[41:43]), angleError=angle)


def parse(text):
    if not isinstance(text, (str, bytes)) or len(text) > 1024 * 1024:
        raise ValueError('Use at most 1 MiB of optical reports.')
    if isinstance(text, bytes):
        text = text.decode('utf-8', errors='replace')
    records = []
    for line in text.splitlines():
        if len(line) < 56:
            continue
        try:
            row = _position(line[:64].ljust(64))
        except ValueError:
            continue
        if row:
            if len(records) >= 4096:
                raise ValueError('Use at most 4096 measurements per report.')
            records.append(row)
    return records
