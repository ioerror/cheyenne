import re
from datetime import datetime


def _year(code):
    year = int(code)
    return 1900 + year if year >= 57 else 2000 + year


def _number(field):
    value = field.strip()
    if not value:
        return None
    if not re.fullmatch(r'[0-9]*\.?[0-9]+', value):
        raise ValueError
    return float(value)


def _flash(line):
    code = re.fullmatch(r'([0-9]{2})- *([0-9]{1,3}) *([A-Z]{1,2})', line[:8])
    if not code or not int(code[2]) or not re.fullmatch('[0-9]{2}-[0-9]{2}-[0-9]{2}', line[9:17]):
        return
    piece = f'{_year(code[1])}-{int(code[2]):03d}{code[3]}'
    stamp = str(_year(line[9:11])) + line[11:17] + 'T'
    clock = line[18:28].strip()
    if re.fullmatch(r'[0-9]{2}:[0-9]{2}\.[0-9]', clock):
        clock = clock[:5] + f':{6 * int(clock[6]):02d}'
    if not re.fullmatch(r'[0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9])?)?', clock):
        return
    utc = datetime.fromisoformat(stamp + clock.split('.')[0])
    if utc.year < _year(code[1]):
        return
    period = _number(line[47:53])
    duration = _number(line[33:38])
    error = _number(line[39:42])
    cycles = line[43:46].strip()
    if cycles and not re.fullmatch('[0-9]+', cycles):
        return
    cycles = int(cycles) if cycles else None
    if not period or cycles == 0 or duration == 0:
        return
    period_error = error
    if duration:
        period_error = round(error / cycles, 8) if error is not None and cycles else None
    return dict(piece=piece, utc=stamp + clock + 'Z', period=period, duration=duration, cycles=cycles,
                periodError=period_error, durationError=error if duration else None)


def parse(text):
    if not isinstance(text, (str, bytes)) or len(text) > 1024 * 1024:
        raise ValueError('Use at most 1 MiB of flash reports.')
    if isinstance(text, bytes):
        text = text.decode('utf-8', errors='replace')
    records = []
    for line in text.splitlines():
        if len(line) < 48:
            continue
        try:
            row = _flash(line[:53])
        except ValueError:
            continue
        if row:
            if len(records) >= 4096:
                raise ValueError('Use at most 4096 measurements per report.')
            records.append(row)
    return records
