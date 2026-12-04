#!/usr/bin/env python3
"""gwt-warn: incoherences in a tree, offline, on a gwt-check dump. It writes nothing to Gramps.

`check` lists, from the birth parents and the birth years: a person who is their own ancestor (cycle), a child born before
a parent, a parent who was too young or too old at the birth, and probable duplicates (the same name and a birth year
within a few years, in different records). Each line is a lead for the researcher, never a merge.
"""
import argparse
import csv
import re
import sys
import unicodedata
from collections import defaultdict

import gwt_collapse as C

SEVERITY = {'error': 0, 'warn': 1, 'info': 2}


def normal(text):
    """A name without accents, case, punctuation or repeated spaces."""
    plain = unicodedata.normalize('NFKD', text or '')
    plain = ''.join(ch for ch in plain if not unicodedata.combining(ch)).lower()
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', plain).split())


def find(severity, code, gid, people, detail):
    return {'severity': severity, 'code': code, 'id': gid, 'name': people[gid]['name'], 'detail': detail}


def cycles(parents):
    """The ids that are their own ancestor."""
    state, bad = {}, set()

    def visit(gid):
        if state.get(gid) == 'done':
            return
        if state.get(gid) == 'open':
            bad.add(gid)
            return
        state[gid] = 'open'
        for parent in parents.get(gid, (None, None)):
            if parent in parents:
                visit(parent)
        state[gid] = 'done'

    for gid in parents:
        visit(gid)
    return sorted(bad)


def check_ages(people, parents, limits):
    """Child born before a parent, parent too young or too old."""
    out = []
    for gid, (father, mother) in sorted(parents.items()):
        born = people[gid]['birth']
        for parent, role in ((father, 'father'), (mother, 'mother')):
            if not parent or parent not in people or not born or not people[parent]['birth']:
                continue
            age = born - people[parent]['birth']
            low, high = limits[role]
            if age < 0:
                out.append(find('error', 'born-before-parent', gid, people,
                                f"born {born}, {role} {parent} born {people[parent]['birth']}"))
            elif age < low:
                out.append(find('warn', 'parent-too-young', gid, people, f'{role} {parent} was {age} at the birth'))
            elif age > high:
                out.append(find('warn', 'parent-too-old', gid, people, f'{role} {parent} was {age} at the birth'))
    return out


def related_directly(parents, a, b):
    return a in parents.get(b, ()) or b in parents.get(a, ())


def check_duplicates(people, parents, years):
    """Pairs of records with the same name and birth years within `years`, who are not parent and child."""
    groups = defaultdict(list)
    for gid, person in people.items():
        key = normal(person['name'])
        if len(key.split()) >= 2 and person['birth']:
            groups[key].append(gid)
    out = []
    for key, ids in sorted(groups.items()):
        ids.sort()
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                if abs(people[a]['birth'] - people[b]['birth']) <= years and not related_directly(parents, a, b):
                    out.append(find('warn', 'probable-duplicate', a, people,
                                    f"same name as {b} ({people[a]['birth']} and {people[b]['birth']})"))
    return out


def run_check(args):
    objects = C.load(args.dump)
    people, parents = C.tree(objects)
    limits = {'father': (args.min_father, args.max_father), 'mother': (args.min_mother, args.max_mother)}
    out = [find('error', 'cycle', gid, people, 'a person is their own ancestor') for gid in cycles(parents)]
    out.extend(check_ages(people, parents, limits))
    out.extend(check_duplicates(people, parents, args.years))
    out.sort(key=lambda f: (SEVERITY[f['severity']], f['code'], f['id']))
    return report(out, args)


def report(findings, args):
    if args.csv:
        writer = csv.writer(sys.stdout, lineterminator='\n')
        writer.writerow(['severity', 'code', 'id', 'name', 'detail'])
        for f in findings:
            writer.writerow([f['severity'], f['code'], f['id'], f['name'], f['detail']])
    else:
        for f in findings:
            print(f"{f['severity']:5} {f['code']}  {f['id']} {f['name']}  {f['detail']}")
    errors = sum(f['severity'] == 'error' for f in findings)
    sys.stderr.write(f'findings: {len(findings)}, errors: {errors}\n')
    return 1 if errors else 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog='gwt-warn', description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='cmd', required=True)
    chk = sub.add_parser('check', help='list the incoherences of a tree')
    chk.add_argument('dump')
    chk.add_argument('--csv', action='store_true')
    chk.add_argument('--years', type=C.non_negative, default=2, help='birth years apart for a probable duplicate (2)')
    chk.add_argument('--min-mother', type=C.non_negative, default=14, help='youngest mother at a birth (14)')
    chk.add_argument('--max-mother', type=C.non_negative, default=50, help='oldest mother at a birth (50)')
    chk.add_argument('--min-father', type=C.non_negative, default=14, help='youngest father at a birth (14)')
    chk.add_argument('--max-father', type=C.non_negative, default=80, help='oldest father at a birth (80)')
    args = parser.parse_args(argv)
    try:
        return run_check(args)
    except (OSError, ValueError, KeyError) as exc:
        sys.stderr.write(f'gwt-warn: {exc}\n')
        return 2


if __name__ == '__main__':
    sys.exit(main())
