#!/usr/bin/env python3
"""gwt-owc: read the references a FamilySearch catalogue walk hands you, offline.

Agents pass three kinds of string around: an `owc` waypoint ("9ABC-123:111,222,333?cc=999"), a viewer URL that
carries one, and an image ark ("3:1:AAAA-BBB-CC"). Each is easy to mangle: the owc sits percent-encoded inside
a URL, its own "?cc=" is part of the value, the ids after the colon are a path from the catalogue root, and an
ark pasted from a URL still has its "?" tail. This tool takes them apart, checks their shape and prints them
back in one canonical form, so two agents compare the same text.

  gwt-owc parse STRING [STRING...]   kind, waypoint, path ids, collection and a canonical owc, one JSON line each
  gwt-owc chain STRING [STRING...]   the owc prefixes a path walks through, root first (waypoint codes are
                                     unknown for the prefixes: only the ids are)

It is offline and never fetches anything. It builds no archive URL and carries no cookie: a shape check is not
permission to open an image, and a locked film stays locked. Standard library only.
"""
import argparse, json, re, sys
from urllib.parse import parse_qs, unquote, urlsplit

from gwt_digits import ascii_digits

WAYPOINT = re.compile(r'^[0-9A-Z]{4}-[0-9A-Z]{3,4}$')
ARK = re.compile(r'(?:^|/)(3:1:[0-9A-Z]{4}-[0-9A-Z]{3,4}-[0-9A-Z]{2,4})(?=$|[?#/&])')
IDS = re.compile(r'^\d{3,}(,\d{3,})*$')


def _owc_value(text):
    """The raw owc value out of a bare owc, or a URL (query string, possibly encoded twice)."""
    text = unquote(text.strip())
    if '://' in text or text.startswith('/') or 'owc=' in text:
        query = urlsplit(text).query if '://' in text or text.startswith('/') else text
        q = parse_qs(query.replace('?cc=', '&cc=') if 'owc=' in query else query)
        if 'owc' in q:
            value = q['owc'][0]
            cc = q.get('cc', [None])[0]
            return value, cc
        return None, None
    return text, None


def parse_owc(text):
    value, outer_cc = _owc_value(text)
    if not value:
        raise ValueError('no owc in this string')
    head, _, tail = value.partition('?')
    cc = outer_cc
    if tail:
        cc = parse_qs(tail).get('cc', [outer_cc])[0]
    code, sep, ids = head.partition(':')
    if not sep or not WAYPOINT.match(code):
        raise ValueError('bad waypoint code: four and three or four letters or digits, like 9ABC-123')
    if not IDS.match(ids):
        raise ValueError('bad path ids: comma-separated numbers')
    if cc is not None and not ascii_digits(cc):
        raise ValueError('bad collection: digits')
    path = ids.split(',')
    canon = f'{code}:{ids}' + (f'?cc={cc}' if cc else '')
    return {'kind': 'owc', 'waypoint': code, 'path': path, 'depth': len(path), 'cc': cc, 'owc': canon}


def parse_ark(text):
    m = ARK.search(unquote(text.strip()))
    if not m:
        raise ValueError('no image ark (3:1:XXXX-XXX-XX) in this string')
    return {'kind': 'ark', 'ark': m.group(1)}


def parse(text):
    try:
        return parse_ark(text)
    except ValueError:
        return parse_owc(text)


def chain(text):
    """Path prefixes of an owc, root first, as id lists: the levels a walk went through."""
    info = parse_owc(text)
    return [info['path'][:i] for i in range(1, len(info['path']) + 1)]


def main(argv=None):
    p = argparse.ArgumentParser(prog='gwt-owc', description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest='cmd', required=True)
    for name in ('parse', 'chain'):
        s = sub.add_parser(name)
        s.add_argument('text', nargs='+')
    args = p.parse_args(argv)
    bad = 0
    for t in args.text:
        try:
            out = parse(t) if args.cmd == 'parse' else {'chain': [','.join(c) for c in chain(t)]}
        except ValueError as e:
            out, bad = {'error': str(e), 'input_length': len(t)}, 1
        print(json.dumps(out, ensure_ascii=False))
    return bad


if __name__ == '__main__':
    sys.exit(main())
