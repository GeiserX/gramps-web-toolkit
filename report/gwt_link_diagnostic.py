"""Aggregate reciprocal family-link diagnostic, adapted from GeiserX PR #298 (GPL-3.0)."""
import argparse
from collections import Counter, defaultdict
import json
import re
import sys
import zlib

import gwt_report as R


_ERROR = 'gwt-report: invalid link-diagnostic input'


class _PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, _ERROR + '\n')


def arguments(parser):
    parser.add_argument('dump')
    parser.add_argument('--root', required=True, help='exact Gramps person ID')


def _unique_pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate JSON key')
        obj[key] = value
    return obj


def _key(value):
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ValueError('invalid handle')
    return value


def _list(obj, field):
    value = obj.get(field, [])
    if not isinstance(value, list):
        raise ValueError('invalid relationship list')
    return value


def _records(rows):
    result = {}
    for row in rows:
        h = _key(row['handle'])
        if h in result:
            raise ValueError('duplicate handle')
        result[h] = row
    return result


def diagnose(people, families, root_id):
    if not isinstance(root_id, str) or re.fullmatch(r'[IP][0-9]{4,}', root_id) is None:
        raise ValueError('invalid root ID')
    roots = [h for h, p in people.items() if p.get('gramps_id') == root_id]
    if len(roots) != 1:
        raise ValueError('root must resolve uniquely by Gramps ID')
    root, = roots
    assertions = defaultdict(set)
    pointers = defaultdict(set)
    problems = Counter()
    for fh, family in families.items():
        for field in ('father_handle', 'mother_handle'):
            parent = family.get(field)
            if parent is not None and parent != '':
                assertions[fh].add((_key(parent), 'parent'))
        for row in _list(family, 'child_ref_list'):
            assertions[fh].add((_key(row['ref']), 'child'))
    for h, person in people.items():
        for field, role in (('family_list', 'parent'), ('parent_family_list', 'child')):
            for family_handle in _list(person, field):
                pointers[_key(family_handle)].add((h, role))
    any_edges, strict_edges = defaultdict(set), defaultdict(set)

    def connect(graph, members):
        # An internal family hub preserves reachability without a pairwise graph for large families.
        hub = object()
        for handle, _ in members:
            graph[handle].add(hub)
            graph[hub].add(handle)

    for fh in assertions.keys() | pointers.keys():
        recorded, pointed = assertions[fh], pointers[fh]
        if fh not in families:
            problems['missing_family'] += len(pointed)
            continue
        reciprocal = recorded & pointed
        members = []
        for h, role in recorded | pointed:
            if h not in people:
                problems['missing_person'] += 1
                continue
            member = (h, role)
            if member not in reciprocal:
                problems['family_only' if member in recorded else 'person_only'] += 1
            members.append(member)
        connect(any_edges, members)
        connect(strict_edges, (member for member in members if member in reciprocal))

    def reach(graph):
        seen, pending = {root}, [root]
        while pending:
            for other in graph.get(pending.pop(), ()):
                if other not in seen:
                    pending.append(other)
                    seen.add(other)
        return seen & people.keys()

    any_path, strict_path = reach(any_edges), reach(strict_edges)
    return {'people': len(people), 'reciprocal': len(strict_path), 'one_sided_only': len(any_path - strict_path),
            'outside': len(people) - len(any_path), 'problems': dict(sorted(problems.items())),
            'deletion_authorized': False, 'private_report': True}


def run(args):
    raw = R.read_json(R.local_path(args.dump), object_pairs_hook=_unique_pairs)
    rows = R.classes_of('input', raw)
    data = diagnose(_records(rows['people']), _records(rows['families']), args.root)
    print(json.dumps(data, sort_keys=True))
    return 0


def main(argv):
    parser = _PrivateParser(prog='gwt-report link-diagnostic', allow_abbrev=False)
    arguments(parser)
    args = parser.parse_args(argv)
    try:
        return run(args)
    except (R.BadInput, OSError, ValueError, TypeError, KeyError, EOFError, RecursionError, zlib.error):
        print(_ERROR, file=sys.stderr)
        return 2
