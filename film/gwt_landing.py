"""Compare declared observations of initial viewer landings without opening any URLs."""
import argparse
import json
import re
import sys
from urllib.parse import urlsplit


SOURCES = ('direct-link', 'manual-jump', 'catalogue-only')
OPAQUE_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,191}')


def landing_objects(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('duplicate landing field')
        out[key] = value
    return out


def compare_landing(expected, observed, observation):
    """Profiles supply validated unit and view IDs. Do not normalize these IDs."""
    if observation != 'direct-link' or observed is None:
        return 'landing-unverified'
    if observed[0] != expected[0]:
        return 'different-register'
    if observed[1] != expected[1]:
        return 'different-view'
    return 'same-view'


def _absolute_id(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 1024 or not value.isprintable():
        return False
    if any(c.isspace() or c == '\\' for c in value):
        return False
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return False
    return (parsed.scheme in ('http', 'https') and bool(parsed.hostname)
            and parsed.username is None and parsed.password is None and (port is None or 1 <= port <= 65535))


def _iiif_locator(row):
    if not isinstance(row, dict) or set(row) != {'manifest_id', 'canvas_id'}:
        raise ValueError('invalid IIIF locator')
    unit, view = row['manifest_id'], row['canvas_id']
    if not _absolute_id(unit) or not isinstance(view, str) or not (OPAQUE_ID.fullmatch(view) or _absolute_id(view)):
        raise ValueError('invalid IIIF identifiers')
    return unit, view


def iiif_landing(document):
    if (not isinstance(document, dict) or set(document) != {'expected', 'observed', 'observation'}
            or document['observation'] not in SOURCES):
        raise ValueError('invalid IIIF observation')
    expected = _iiif_locator(document['expected'])
    actual = _iiif_locator(document['observed']) if document['observed'] is not None else None
    return compare_landing(expected, actual, document['observation'])


def report(profile, document):
    if profile == 'touraine':
        from gwt_ad37 import landing_report
        return landing_report(document)
    if profile == 'iiif':
        return iiif_landing(document)
    raise ValueError('unknown landing profile')


def main(argv=None):
    class LandingParser(argparse.ArgumentParser):
        def error(self, _message):
            self.exit(2, 'gwt-landing: invalid arguments\n')

    parser = LandingParser(prog='gwt-landing', allow_abbrev=False)
    parser.add_argument('profile', choices=('touraine', 'iiif'))
    parser.add_argument('observation', metavar='JSON')
    args = parser.parse_args(argv)
    try:
        with open(args.observation, 'rb') as source:
            raw = source.read(4097)
        if len(raw) > 4096:
            raise ValueError('observation too large')
        document = json.loads(raw.decode('utf-8'), object_pairs_hook=landing_objects)
        status = report(args.profile, document)
    except (OSError, ValueError, RecursionError):
        print('gwt-landing: invalid or unreadable observation', file=sys.stderr)
        return 2
    print(status)
    return 0 if status == 'same-view' else 1


if __name__ == '__main__':
    sys.exit(main())
