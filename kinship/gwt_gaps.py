#!/usr/bin/env python3
"""Read-only ancestry gap map. Print counts, never person records or identifiers."""
import argparse
from collections import defaultdict
import gzip
import json
import sys
import zlib


class InvalidDump(ValueError):
    pass


class MissingRoot(ValueError):
    pass


def by_handle(rows):
    if not isinstance(rows, list):
        raise InvalidDump
    indexed = {}
    for row in rows:
        handle = row['handle']
        if not isinstance(handle, str) or not handle or handle in indexed:
            raise InvalidDump
        indexed[handle] = row
    return indexed


def generation_rows(snapshot, gid, max_gen=12):
    """Counts are per pedigree position. The map only reads linkage, not personal fields."""
    objects = snapshot['objects']
    people = by_handle(objects['people'])
    families = by_handle(objects['families'])
    roots = [h for h, p in people.items() if p.get('gramps_id') == gid]
    if len(roots) != 1:
        raise MissingRoot
    stats = defaultdict(lambda: [0, 0])
    stack = [(roots[0], 0, frozenset())]
    while stack:
        handle, generation, path = stack.pop()
        if handle not in people or generation > max_gen or handle in path:
            continue
        person = people[handle]
        refs = person.get('parent_family_list') or []
        family = families.get(refs[0], {}) if refs else {}
        parents = [p for p in (family.get('father_handle'), family.get('mother_handle')) if p in people]
        row = stats[generation]
        row[0] += 1
        row[1] += not parents
        stack.extend((parent, generation + 1, path | {handle}) for parent in parents)
    return [dict(gen=g, teoricos=2 ** g, identificados=found,
                 pct=round(100 * found / 2 ** g, 1), extremos=terminal)
            for g, (found, terminal) in sorted(stats.items())]


class Parser(argparse.ArgumentParser):
    def error(self, _message):
        self.exit(2, 'gwt-gaps: invalid arguments; see --help\n')


def main(argv=None):
    parser = Parser(prog='gwt-gaps', description=__doc__)
    parser.add_argument('dump')
    parser.add_argument('gramps_id')
    parser.add_argument('--max-gen', type=int, default=12)
    args = parser.parse_args(argv)
    if not 0 <= args.max_gen <= 16:
        parser.error('invalid generation limit')
    try:
        with open(args.dump, 'rb') as stream:
            raw = stream.read()
        if raw.startswith(b'\x1f\x8b'):
            raw = gzip.decompress(raw)
        rows = generation_rows(json.loads(raw), args.gramps_id, args.max_gen)
    except MissingRoot:
        print('gwt-gaps: no unique starting person in the dump', file=sys.stderr)
        return 2
    except (AttributeError, EOFError, KeyError, OSError, TypeError, ValueError, zlib.error):
        print('gwt-gaps: could not read a valid tree dump', file=sys.stderr)
        return 2
    for row in rows:
        print(json.dumps(row))
    return 0


if __name__ == '__main__':
    sys.exit(main())
