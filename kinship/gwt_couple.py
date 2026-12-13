#!/usr/bin/env python3
"""Kinship between two people, or between the spouses of every family, offline on a gwt-check dump.

For a couple it lists the common ancestors, the cousin degree and generations removed (from the closest
common ancestors) and the inbreeding coefficient a child of the two would have (the kinship coefficient, exact
fractions, recursive method over the birth parents). Command: `gwt-couple couple` and `gwt-couple couples`.
"""
import argparse
import csv
import sys
from fractions import Fraction

import gwt_collapse as C


def ranks(parents):
    """{id: generations above the person's oldest line}, founders 0. ValueError on a cycle.
    An explicit stack, not recursion, so a line thousands of generations long still works."""
    out, state = {}, {}
    for start in parents:
        stack = [start]
        while stack:
            gid = stack[-1]
            if gid in out:
                stack.pop()
                continue
            mine = [p for p in parents[gid] if p in parents]
            if state.get(gid) != 'open':
                # first visit: put the parents still to rank above the person, then come back to it
                state[gid] = 'open'
                for parent in mine:
                    if state.get(parent) == 'open' and parent not in out:
                        raise ValueError(f'{parent} is their own ancestor: fix the cycle first')
                    if parent not in out:
                        stack.append(parent)
                continue
            out[gid] = 1 + max(out[p] for p in mine) if mine else 0
            stack.pop()
    return out


def ancestor_depths(parents, gid):
    """{ancestor id: fewest generations up}, the person at 0."""
    depths, level = {gid: 0}, [gid]
    while level:
        step = []
        for person in level:
            for parent in parents.get(person, (None, None)):
                if parent and parent in parents and parent not in depths:
                    depths[parent] = depths[person] + 1
                    step.append(parent)
        level = step
    return depths


def lowest_common(parents, a_depths, b_depths):
    """The common ancestors that are not an ancestor of another common ancestor."""
    common = set(a_depths) & set(b_depths)
    above = set()
    for gid in common:
        above |= set(ancestor_depths(parents, gid)) - {gid}
    return sorted(common - above)


def kinship(parents, rank):
    """A function phi(x, y): the probability that one gene of each is the same one, as an exact fraction.
    Evaluated with an explicit stack and a memo, so a deep ancestry does not hit Python's recursion limit."""
    memo = {}

    def pair(x, y):
        """The memo key of x, y, or None when one of them is unknown (kinship 0)."""
        if x is None or y is None or x not in parents or y not in parents:
            return None
        return (x, y) if x <= y else (y, x)

    def needs(key):
        """(the pairs key's value is made of, the self term): phi(x, x) is (1 + phi(father, mother)) / 2 and
        phi(x, y) is (phi(father of x, y) + phi(mother of x, y)) / 2, x the one of higher rank."""
        x, y = key
        if x == y:
            father, mother = parents[x]
            return [pair(father, mother)], True
        if rank[x] < rank[y]:
            x, y = y, x
        father, mother = parents[x]
        return [pair(father, y), pair(mother, y)], False

    def value(key):
        return memo[key] if key is not None else Fraction(0)

    def phi(x, y):
        top = pair(x, y)
        stack = [top] if top is not None else []
        while stack:
            key = stack[-1]
            if key in memo:
                stack.pop()
                continue
            parts, self_term = needs(key)
            missing = [k for k in parts if k is not None and k not in memo]
            if missing:
                stack.extend(missing)
                continue
            if self_term:
                memo[key] = (1 + value(parts[0])) / 2
            else:
                memo[key] = (value(parts[0]) + value(parts[1])) / 2
            stack.pop()
        return value(top)

    return phi


def generations(n, lang):
    if lang == 'es':
        return f'{n} generación' if n == 1 else f'{n} generaciones'
    return f'{n} generation' if n == 1 else f'{n} generations'


def relation(a, b, half=False):
    """(cousin degree, generations removed, label es, label en) for the closest common ancestor at a and b generations.
    half is true when the pair shares one ancestor of that level where two (a couple) would be usual."""
    if a == 0 or b == 0:
        n = max(a, b)
        if n == 0:
            return None, 0, 'la misma persona', 'same person'
        return None, n, f"línea directa, {generations(n, 'es')}", f"direct line, {generations(n, 'en')}"
    if a == b == 1:
        return (None, 0, 'medio hermanos', 'half siblings') if half else (None, 0, 'hermanos', 'siblings')
    low, high = min(a, b), max(a, b)
    if low == 1:
        return None, high - low, f"tío/sobrino, {generations(high - 1, 'es')}", \
            f"uncle/niece line, {generations(high - 1, 'en')}"
    degree = low - 1
    es = f"primos de grado {degree}, {generations(high - low, 'es')} de diferencia"
    en = f"cousins of degree {degree}, {generations(high - low, 'en')} removed"
    if half:
        es, en = es.replace('primos', 'primos medios', 1) + ' (un solo ancestro común)', \
            en.replace('cousins', 'half cousins', 1) + ' (one common ancestor)'
    return degree, high - low, es, en


def couple_facts(parents, phi, a, b):
    """The facts about the pair a, b as a dict."""
    a_depths, b_depths = ancestor_depths(parents, a), ancestor_depths(parents, b)
    lowest = lowest_common(parents, a_depths, b_depths)
    facts = {'a': a, 'b': b, 'common': [(g, a_depths[g], b_depths[g]) for g in lowest],
             'phi': phi(a, b), 'kind': None}
    if lowest:
        best = min(lowest, key=lambda g: (a_depths[g] + b_depths[g], g))
        level = (a_depths[best], b_depths[best])
        # half or full is read from every shared ancestor at that level, before pruning: a parent who is also a
        # grandparent through the other parent is still one of the pair's two shared parents
        same_level = [g for g in set(a_depths) & set(b_depths) if (a_depths[g], b_depths[g]) == level]
        facts['kind'] = relation(*level, half=len(same_level) == 1)
    return facts


def fraction_text(value):
    return f'{value.numerator}/{value.denominator}' if value else '0'


def check_ids(people, *ids):
    for gid in ids:
        if gid not in people:
            raise ValueError(f'{gid}: no such person in the dump')


def couple_rows(objects, pairs):
    """Facts for each (family id or '', a, b) of pairs."""
    _, parents = C.tree(objects)
    rank = ranks(parents)
    phi = kinship(parents, rank)
    return [dict(couple_facts(parents, phi, a, b), family=fam) for fam, a, b in pairs]


def name_of(people, gid):
    return f"{gid} {people[gid]['name']}".strip()


TEXT = {'es': ('sin ancestro común en el volcado', 'ancestro común', 'desde el primero',
               'desde el segundo', 'coeficiente de consanguinidad de un hijo'),
        'en': ('no common ancestor in the dump', 'common ancestor', 'from the first',
               'from the second', 'child inbreeding coefficient')}


def print_text(rows, people, lang='es'):
    none, common, first, second, coefficient = TEXT[lang]
    for row in rows:
        head = f"{name_of(people, row['a'])} + {name_of(people, row['b'])}"
        if row.get('family'):
            head = f"{row['family']}  {head}"
        print(head)
        if not row['kind']:
            print(f'  {none}')
            continue
        print(f"  {row['kind'][2 if lang == 'es' else 3]}")
        for gid, up_a, up_b in row['common']:
            print(f'  {common} {name_of(people, gid)}: {generations(up_a, lang)} {first}, {up_b} {second}')
        print(f"  {coefficient} {fraction_text(row['phi'])} = {float(row['phi']) * 100:.4g}%")


def print_csv(rows, people):
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(['family', 'a', 'a_name', 'b', 'b_name', 'degree', 'removed', 'relation_en', 'relation_es',
                     'common_ancestors', 'coefficient', 'percent'])
    for row in rows:
        degree, removed, es, en = row['kind'] or ('', '', '', '')
        common = ' '.join(f'{g}:{u}/{v}' for g, u, v in row['common'])
        writer.writerow([row.get('family', ''), row['a'], people[row['a']]['name'], row['b'], people[row['b']]['name'],
                         '' if degree is None else degree, removed, en, es, common, fraction_text(row['phi']),
                         f"{float(row['phi']) * 100:.4g}"])


def family_pairs(objects):
    """[(family id, father id, mother id)] for each family with both spouses."""
    ids = {p['handle']: p['gramps_id'] for p in objects['people']}
    pairs = []
    for fam in objects['families']:
        father, mother = ids.get(fam.get('father_handle')), ids.get(fam.get('mother_handle'))
        if father and mother:
            pairs.append((fam.get('gramps_id', ''), father, mother))
    return pairs


def show(rows, people, args):
    if args.lang not in TEXT:
        raise ValueError(f'{args.lang}: the language is es or en')
    if args.csv:
        print_csv(rows, people)
    else:
        print_text(rows, people, args.lang)


def run_couple(args):
    objects = C.load(args.dump)
    people, _ = C.tree(objects)
    check_ids(people, args.a, args.b)
    if args.a == args.b:
        raise ValueError(f'{args.a}: the two people are the same, there is no couple to measure')
    rows = couple_rows(objects, [('', args.a, args.b)])
    show(rows, people, args)
    return 0


def run_couples(args):
    objects = C.load(args.dump)
    people, _ = C.tree(objects)
    rows = couple_rows(objects, family_pairs(objects))
    if not args.every:
        rows = [r for r in rows if r['kind']]
    rows.sort(key=lambda r: (-r['phi'], r['family']))
    show(rows, people, args)
    sys.stderr.write(f'couples listed: {len(rows)}\n')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog='gwt-couple', description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='cmd', required=True)
    cou = sub.add_parser('couple', help='kinship between two people')
    cou.add_argument('dump')
    cou.add_argument('a')
    cou.add_argument('b')
    cou.add_argument('--csv', action='store_true')
    cou.add_argument('--lang', default='es', help='language of the text, es or en (es)')
    cps = sub.add_parser('couples', help='kinship between the spouses of every family that has a common ancestor')
    cps.add_argument('dump')
    cps.add_argument('--every', action='store_true', help='also the couples with no common ancestor')
    cps.add_argument('--csv', action='store_true')
    cps.add_argument('--lang', default='es', help='language of the text, es or en (es)')
    args = parser.parse_args(argv)
    try:
        return run_couple(args) if args.cmd == 'couple' else run_couples(args)
    except (OSError, ValueError, KeyError) as exc:
        sys.stderr.write(f'gwt-couple: {exc}\n')
        return 2


if __name__ == '__main__':
    sys.exit(main())
