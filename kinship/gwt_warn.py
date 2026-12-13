#!/usr/bin/env python3
"""gwt-warn: incoherences in a tree, offline, on a gwt-check dump. It writes nothing to Gramps.

`check` lists, from the birth parents and the birth years: a person who is their own ancestor (cycle), a child born before
a parent, a parent who was too young or too old at the birth, a death before the birth, a birth after a parent died, a life
over 105 years, and probable duplicates (the same name and a birth year
within a few years, in different records). Each line is a lead for the researcher, never a merge.
"""
import argparse
import csv
import re
import sys
import unicodedata
from collections import defaultdict

import gwt_collapse as C
import gwt_warn_death as D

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
    index, low, on_stack, stack, bad = {}, {}, set(), [], set()
    next_idx = 0
    for start in parents:
        if start in index:
            continue
        call = [(start, iter(p for p in parents.get(start, (None, None)) if p in parents))]
        index[start] = low[start] = next_idx
        next_idx += 1
        stack.append(start)
        on_stack.add(start)
        while call:
            gid, children = call[-1]
            parent = next(children, None)
            if parent is not None:
                if parent == gid:
                    bad.add(gid)
                if parent not in index:
                    index[parent] = low[parent] = next_idx
                    next_idx += 1
                    stack.append(parent)
                    on_stack.add(parent)
                    call.append((parent, iter(p for p in parents.get(parent, (None, None)) if p in parents)))
                elif parent in on_stack:
                    low[gid] = min(low[gid], index[parent])
            else:
                call.pop()
                if call:
                    low[call[-1][0]] = min(low[call[-1][0]], low[gid])
                if low[gid] == index[gid]:
                    comp = []
                    while True:
                        node = stack.pop()
                        on_stack.remove(node)
                        comp.append(node)
                        if node == gid:
                            break
                    if len(comp) > 1:
                        bad.update(comp)
    return sorted(bad)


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
    lives = D.life_bounds(objects)
    out.extend(D.check_ages(people, parents, lives, limits, find))
    out.extend(D.check_deaths(people, parents, lives, args.max_age, find))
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
    chk.add_argument('--max-age', type=C.non_negative, default=105, help='oldest age at death before a warning (105)')
    args = parser.parse_args(argv)
    try:
        return run_check(args)
    except (OSError, ValueError, KeyError) as exc:
        sys.stderr.write(f'gwt-warn: {exc}\n')
        return 2


if __name__ == '__main__':
    sys.exit(main())
