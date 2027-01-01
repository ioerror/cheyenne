import re
from datetime import datetime, timedelta


def _piece(code):
    if not re.fullmatch(r'[0-9]{7}', code) or code[2:5] == '000' or code[5:] == '00':
        raise ValueError('Check the ILRS satellite number.')
    letters = 'ABCDEFGHJKLMNPQRSTUVWXYZ'
    ordinal, suffix = int(code[5:]), ''
    while ordinal:
        ordinal, digit = divmod(ordinal - 1, len(letters))
        suffix = letters[digit] + suffix
    return ('19' if code[:2] >= '57' else '20') + code[:2] + '-' + code[2:5] + suffix


def _utc(value, start, end):
    if not re.fullmatch(r'[0-9]{1,5}(?:\.[0-9]{1,12})?', value):
        raise ValueError('Check the normal point time.')
    whole, dot, fraction = value.partition('.')
    seconds = int(whole)
    if seconds >= 86400:
        raise ValueError('Use a regular UTC day.')
    instant = start.replace(hour=0, minute=0, second=0) + timedelta(seconds=seconds)
    if instant < start - timedelta(seconds=1):
        instant += timedelta(days=1)
    if instant > end:
        raise ValueError('Check the normal point date.')
    return instant.isoformat() + dot + fraction + 'Z'


def parse(text):
    if not isinstance(text, str) or not text.isascii() or len(text) > 4 * 1024 * 1024:
        raise ValueError('Use an ASCII CRD file of at most 4 MiB.')
    rows = []
    station = target = session = None
    opened = closed = False
    for line in text.splitlines():
        if len(line) > 1024:
            raise ValueError('Check the CRD line length.')
        fields = line.split()
        if not fields or fields[0] == '00':
            continue
        tag = fields[0].upper()
        if closed or (not opened and tag != 'H1'):
            raise ValueError('Check the CRD header.')
        if tag == 'H1':
            if opened or fields[1:3] != ['CRD', '2']:
                raise ValueError('Use ILRS CRD version 2.')
            opened = True
        elif tag == 'H2':
            if (session or len(fields) < 6 or not re.fullmatch('[0-9]{4}', fields[2])
                    or fields[5] not in ('3', '4', '7')):
                raise ValueError('Select a station that uses UTC.')
            station, target = fields[2], None
        elif tag == 'H3':
            if session or len(fields) < 8 or fields[6:8] != ['1', '1'] or not re.fullmatch('[0-9]{1,6}', fields[4]):
                raise ValueError('Select a passive reflector in Earth orbit.')
            if not 1 <= int(fields[4]) <= 339999:
                raise ValueError('Check the NORAD number.')
            target = dict(norad=int(fields[4]), piece=_piece(fields[2]))
        elif tag == 'H4':
            if (session or not station or not target or len(fields) != 22 or fields[1] != '1'
                    or any(not re.fullmatch('[0-9]{1,4}', part) for part in fields[2:14])
                    or fields[20:] != ['2', '0'] or not re.fullmatch('[0-9]{1,2}', fields[14])):
                raise ValueError('Use a valid two-way normal point session.')
            start = datetime(*map(int, fields[2:8]))
            end = datetime(*map(int, fields[8:14]))
            if not 1957 <= start.year <= 2056 or not 0 <= (end - start).total_seconds() < 86400:
                raise ValueError('Check the session dates.')
            session = dict(target, station=station, revision=int(fields[14]))
        elif tag == '11':
            if (not session or len(fields) != 14 or fields[4] not in ('0', '1', '2')
                    or not re.fullmatch('[0-9]{1,6}', fields[6]) or len(rows) >= 10000):
                raise ValueError('Check the normal point record.')
            tof, window, shots = float(fields[2]), float(fields[5]), int(fields[6])
            rms = None if fields[7].lower() == 'na' else float(fields[7])
            if not (0 < tof < 1 and 0 < window <= 86400 and shots and (rms is None or 0 <= rms < 1e9)):
                raise ValueError('Check the range and scatter.')
            epoch = ('receive', 'bounce', 'transmit')[int(fields[4])]
            rows.append(dict(session, utc=_utc(fields[1], start, end), epoch=epoch, tof_s=tof,
                             range_m=round(tof * 299792458 / 2, 6), rms_ps=rms, shots=shots, window_s=window))
        elif tag == 'H8':
            if not session:
                raise ValueError('Check the session end.')
            session = None
        elif tag == 'H9':
            closed = True
    if not rows or not closed or session:
        raise ValueError('Use a complete normal point file.')
    return rows
