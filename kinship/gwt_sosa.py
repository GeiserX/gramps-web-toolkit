#!/usr/bin/env python3
"""gwt-sosa: checks that the Sosa numbers of a tree make sense, offline, on a gwt-check dump.

The computed numbering is the rule: the person is 1, the father of n is 2n, the mother is 2n+1, the
generation is floor(log2 n), even numbers are men and odd numbers are women. `check` finds positions
whose person has the wrong sex or none, and, when numbers assigned elsewhere are given (a CSV or a
person attribute), every deviation of those numbers from the rule. A person with several numbers is a
pedigree collapse, never an error. An ancestor down to --max-gen generations with no number, or with an empty
cell, is a missing number. Nothing is written to Gramps.
"""
import argparse
import csv
import re
import sys
from collections import defaultdict

import gwt_collapse as C

MAX_READ = 25  # numbers deeper than --max-gen are still judged against the ancestry this deep
SEPARATORS = re.compile(r'[\s,;]+')


def parse_numbers(text):
    """The Sosa numbers written in one cell, '6', '6 12' or '6, 12'. ValueError on anything else."""
    numbers = []
    for part in SEPARATORS.split(str(text).strip()):
        if not part:
            continue
        if not part.isdigit() or int(part) < 1:
            raise ValueError(f'not a Sosa number: {part!r}')
        numbers.append(int(part))
    return numbers


def read_csv(path):
    """{id: [numbers]} from a CSV with the columns id and sosa."""
    assigned = defaultdict(list)
    with open(path, newline='', encoding='utf-8-sig') as handle:  # skipcq: PTC-W6004 - a file the user named
        reader = csv.DictReader(handle)
        try:
            if not reader.fieldnames or not {'id', 'sosa'} <= set(reader.fieldnames):
                raise ValueError(f'{path}: the CSV needs the columns id and sosa')
            rows = list(reader)
        except UnicodeDecodeError:
            raise ValueError(f'{path}: not UTF-8 text, so not a Sosa CSV') from None
        except csv.Error as exc:
            raise ValueError(f'{path}: unreadable CSV ({exc})') from None
        for n, row in enumerate(rows, 2):
            gid = (row.get('id') or '').strip()
            if gid:
                try:
                    assigned[gid].extend(parse_numbers(row.get('sosa') or ''))
                except ValueError as exc:
                    raise ValueError(f'{path} line {n}: {exc}') from None
    return dict(assigned)


def read_attribute(objects, name):
    """{id: [numbers]} from the person attribute called name."""
    assigned = {}
    for person in objects['people']:
        for attr in person.get('attribute_list', []):
            kind = attr.get('type')
            kind = kind.get('string') if isinstance(kind, dict) else kind
            if kind == name:
                assigned.setdefault(person['gramps_id'], []).extend(parse_numbers(attr.get('value', '')))
    return assigned


def find(severity, code, number, gid, people, detail):
    return {'severity': severity, 'code': code, 'sosa': number, 'id': gid,
            'name': people.get(gid, {}).get('name', ''), 'detail': detail}


def check_positions(found, people):
    """Sex against parity on the computed numbering."""
    out = []
    for number, gid in found:
        if number == 1:
            continue
        gender = people[gid]['gender']
        want = C.MALE if number % 2 == 0 else C.FEMALE
        if gender == want:
            continue
        if gender in (C.MALE, C.FEMALE):
            out.append(find('error', 'sex-parity', number, gid, people,
                            f"{'even' if number % 2 == 0 else 'odd'} number but the person is "
                            f"{'a man' if gender == C.MALE else 'a woman'}"))
        else:
            out.append(find('warn', 'sex-unknown', number, gid, people, 'sex not recorded at this position'))
    return out


def check_assigned(found, people, assigned, max_gen):
    """Deviations of the assigned numbers from the computed ones."""
    out = []
    computed = defaultdict(set)
    for number, gid in found:
        computed[gid].add(number)
    holders = defaultdict(set)
    for gid, numbers in assigned.items():
        for number in numbers:
            holders[number].add(gid)
    for number, gids in sorted(holders.items()):
        if len(gids) > 1:
            out.append(find('error', 'duplicate-number', number, sorted(gids)[0], people,
                            f"number given to {len(gids)} people: {' '.join(sorted(gids))}"))
    for gid, numbers in sorted(assigned.items()):
        if gid not in people:
            out.append(find('error', 'unknown-person', numbers[0] if numbers else None, gid, people,
                            'the id is not in the dump'))
            continue
        if gid not in computed:
            out.append(find('error', 'not-an-ancestor', numbers[0] if numbers else None, gid, people,
                            'has a number but is not in the ancestry of the root'))
            continue
        out.extend(check_person(gid, sorted(set(numbers)), sorted(computed[gid]), people))
    for number, gid in found:
        # an empty cell or attribute is no number; the boundary is the same --max-gen generations as the walk
        if not assigned.get(gid) and C.generation(number) <= max_gen:
            out.append(find('error', 'missing-number', number, gid, people, 'an ancestor with no number'))
    return out


def check_person(gid, given, wanted, people):
    out = []
    wrong = [n for n in given if n not in wanted]
    for number in wrong:
        out.append(find('error', 'wrong-number', number, gid, people,
                        f"computed {' '.join(map(str, wanted))}, assigned {number}"))
    gender = people[gid]['gender']
    for number in given:
        if number > 1 and gender in (C.MALE, C.FEMALE) and gender != (C.MALE if number % 2 == 0 else C.FEMALE):
            out.append(find('error', 'sex-parity', number, gid, people, 'assigned number against the sex'))
    right = [n for n in given if n in wanted]
    if right and len(right) < len(wanted):
        out.append(find('info', 'partial-collapse', right[0], gid, people,
                        f"repeated ancestor: computed {' '.join(map(str, wanted))}, assigned {' '.join(map(str, right))}"))
    return out


def run_check(args):
    objects = C.load(args.dump)
    people, parents = C.tree(objects)
    if args.root not in people:
        raise ValueError(f'{args.root}: no such person in the dump')
    found, cycles = C.positions(parents, args.root, args.max_gen)
    out = check_positions(found, people)
    out.extend(find('error', 'cycle', number, gid, people, 'a person is their own ancestor') for number, gid in cycles)
    if args.sosa and args.sosa_attribute:
        raise ValueError('use --sosa or --sosa-attribute, not both')
    if args.sosa or args.sosa_attribute:
        assigned = read_csv(args.sosa) if args.sosa else read_attribute(objects, args.sosa_attribute)
        whole, _ = C.positions(parents, args.root, max(args.max_gen, MAX_READ))
        out.extend(check_assigned(whole, people, assigned, args.max_gen))
    out.sort(key=lambda f: ({'error': 0, 'warn': 1, 'info': 2}[f['severity']], f['sosa'] or 0, f['id']))
    return report(out, args)


def report(findings, args):
    if args.csv:
        writer = csv.writer(sys.stdout, lineterminator='\n')
        writer.writerow(['severity', 'code', 'sosa', 'generation', 'id', 'name', 'detail'])
        for f in findings:
            writer.writerow([f['severity'], f['code'], f['sosa'] or '', C.generation(f['sosa']) if f['sosa'] else '',
                             f['id'], f['name'], f['detail']])
    else:
        for f in findings:
            gen = f" gen {C.generation(f['sosa'])}" if f['sosa'] else ''
            print(f"{f['severity']:5} {f['code']}  {f['id']} {f['name']}  sosa {f['sosa'] or '-'}{gen}  {f['detail']}")
    errors = sum(f['severity'] == 'error' for f in findings)
    sys.stderr.write(f'findings: {len(findings)}, errors: {errors}\n')
    return 1 if errors else 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog='gwt-sosa', description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='cmd', required=True)
    chk = sub.add_parser('check', help='check the computed numbering and any assigned numbers')
    chk.add_argument('dump')
    chk.add_argument('root')
    chk.add_argument('--sosa', help='CSV (columns id, sosa) of the numbers assigned elsewhere')
    chk.add_argument('--sosa-attribute', help='name of the person attribute that holds the assigned numbers')
    chk.add_argument('--max-gen', type=C.non_negative, default=25, help='generations to follow (default 25)')
    chk.add_argument('--csv', action='store_true')
    args = parser.parse_args(argv)
    try:
        return run_check(args)
    except (OSError, ValueError, KeyError) as exc:
        sys.stderr.write(f'gwt-sosa: {exc}\n')
        return 2


if __name__ == '__main__':
    sys.exit(main())
