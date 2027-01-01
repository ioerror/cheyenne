import json
import re
from datetime import datetime


def parse(text):
    if not isinstance(text, (str, bytes)) or len(text) > 8 * 1024 * 1024:
        raise ValueError('Use a SatNOGS transmitter file of at most 8 MiB.')
    rows = json.loads(text)
    if not isinstance(rows, list) or len(rows) > 10000:
        raise ValueError('Use a list of at most 10000 transmitters.')
    channels = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        norad, sat = row.get('norad_cat_id'), row.get('sat_id')
        if (type(norad) is not int or not 1 <= norad <= 339999 or 90000 <= norad <= 99999
                or row.get('norad_follow_id') not in (None, norad)
                or not isinstance(sat, str) or not re.fullmatch(r'[A-Z]{4}(-[0-9]{4}){4}', sat)):
            continue
        low, high = row.get('downlink_low'), row.get('downlink_high')
        if high is None:
            high = low
        if type(low) is not int or type(high) is not int or not 0 < low <= high <= 300000000000:
            continue
        mode, status = row.get('mode'), row.get('status')
        if mode is None:
            mode = 'Unknown'
        unconfirmed, updated = row.get('unconfirmed', True), row.get('updated')
        if (not isinstance(mode, str) or not re.fullmatch(r'[A-Za-z0-9 .+/()-]{1,40}', mode)
                or status not in ('active', 'inactive') or type(unconfirmed) is not bool
                or not isinstance(updated, str)
                or not re.fullmatch(r'[0-9-]{10}T[0-9:]{8}(?:\.[0-9]{1,6})?Z', updated)):
            continue
        try:
            day = datetime.fromisoformat(updated[:-1]).date().isoformat()
        except ValueError:
            continue
        key = norad, sat, low, high, mode, status, unconfirmed
        if key not in channels or day > channels[key]['updated']:
            channels[key] = dict(norad=norad, sat=sat, low=low, high=high, mode=mode,
                                 status=status, unconfirmed=unconfirmed, updated=day)
    return list(channels.values())
