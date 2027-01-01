import ipaddress
import re
from urllib.parse import urlsplit

from .regions import identifier
from .store import public_url


def endpoint(url):
    target = urlsplit(public_url(url))
    host = target.hostname.encode('idna').decode('ascii').lower().rstrip('.')
    if target.port not in (443, None) or '%' in host or len(url) > 2048:
        raise ValueError('Use a public HTTPS source.')
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if ('.' not in host or host.endswith(('.internal', '.local', '.localhost', '.home.arpa', '.lan'))
                or not re.fullmatch(r'[a-z0-9.-]+', host) or not re.search(r'\.[a-z][a-z0-9-]*$', host)):
            raise ValueError('Use a public source name.')
    else:
        if not address.is_global or address.is_multicast:
            raise ValueError('Use a public source address.')
    return url


def register(pairs):
    seen = set()
    for source, _ in pairs:
        key = identifier(source['id'])
        if key in seen:
            raise ValueError('Use a different identifier for each source.')
        seen.add(key)
        endpoint(source['url'])
        if '_csv' in source:
            endpoint(source['_csv'])
        if '_feed' in source:
            endpoint(source['_feed'])
        for field in ('name', 'license'):
            if not isinstance(source[field], str) or not source[field].strip() or len(source[field]) > 512:
                raise ValueError('Check the source name and license.')
        if type(source['interval']) is not int or source['interval'] < 1:
            raise ValueError('Use a positive update interval in seconds.')
        source.setdefault('attribution', source['name'])
        source.setdefault('fresh_for', source.get('max_age', 2 * source['interval'] + 120))
        source.setdefault('redistribution', 'unknown')
        if (not isinstance(source['attribution'], str) or not source['attribution'].strip()
                or len(source['attribution']) > 512 or type(source['fresh_for']) is not int
                or source['fresh_for'] < 1 or source['redistribution'] not in ('unknown', 'restricted', 'permitted')):
            raise ValueError('Check the credit, freshness, and rights for each source.')
    return pairs
