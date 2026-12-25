#!/usr/bin/env python3
"""gwt-collapse: which ancestors appear more than once in a person's ancestry (pedigree collapse), with their
Sosa-Stradonitz numbers and generations. Read-only over a `gwt-check dump` file; it never touches the tree.

  gwt-collapse ancestors DUMP.json[.gz] ROOT_ID [--max-gen N] [--span N] [--csv] [--all]

Sosa numbers: the root is 1, the father of n is 2n, the mother is 2n+1, and the generation of n is floor(log2 n).
A person who stands at several numbers is a collapse, not an error. A collapse is an `origin` when at least one of
its positions has a child who is not repeated too; the others repeat only because the child above them does.
`--span N` flags a repeated ancestor whose generations differ by more than N (default 2): the same person as a
great-grandfather and as a 5th-great-grandfather is possible but worth a second look.
Parents count only through a birth relation (frel/mrel Birth), the birth father and the birth mother each from
whichever parent family records them. A person who is their own ancestor is a CYCLE: printed in the text report,
and on stderr with --csv so the CSV stays one table. An ancestry of more than 1,000,000 positions within --max-gen
(dense collapse) stops with exit 2 instead of filling memory. Python standard library only."""
import argparse
import collections
import csv
import datetime
import gzip
import io
import json
import sys
import zlib

MALE, FEMALE = 1, 0


# a gwt-apply snapshot (and the dump a server filter writes from one) keeps its objects by Gramps class
APPLY_CLASSES = {'Person': 'people', 'Family': 'families', 'Event': 'events', 'Place': 'places', 'Citation': 'citations',
                 'Source': 'sources', 'Media': 'media', 'Note': 'notes', 'Repository': 'repositories', 'Tag': 'tags'}


def by_plural(objects):
    """The objects under the keys a gwt-check dump uses (people, families...), whichever the file used."""
    out = dict(objects)
    for cls, plural in APPLY_CLASSES.items():
        if cls in objects and plural not in objects:
            out[plural] = objects[cls]
    return out


def load(path):
    """The `objects` of a dump file (people, families), plain or gzip. A file that is not UTF-8 text or not
    JSON is named as such, instead of the codec or parser jargon."""
    opener = gzip.open if str(path).endswith('.gz') else open
    try:
        with opener(path, 'rt', encoding='utf-8') as stream:  # skipcq: PTC-W6004 - a file the user named
            data = json.load(stream)
    except UnicodeDecodeError:
        raise ValueError(f'{path}: not UTF-8 text, so not a gwt-check dump') from None
    except json.JSONDecodeError as exc:
        raise ValueError(f'{path}: not JSON ({exc})') from None
    except (EOFError, zlib.error) as exc:  # a dump cut short (a full disk, a broken copy), or damaged inside
        raise ValueError(f'{path}: the gzip data is cut short or damaged ({exc})') from None
    objects = data.get('objects', data) if isinstance(data, dict) else None
    if not isinstance(objects, dict):
        raise ValueError(f'{path}: not a gwt-check dump (no objects)')
    objects = by_plural(objects)
    if 'people' not in objects or 'families' not in objects:
        raise ValueError('the file has no people and families: is it a gwt-check dump?')
    wrong = shape_problem(objects)
    if wrong:
        raise ValueError(f'{path}: not a gwt-check dump ({wrong})')
    return objects


# what a dump must hold for the tools here to read it: (kind, keys that are text, keys that are lists when present,
# keys that are objects when present, keys that are lists of objects when present)
SHAPES = (('people', ('handle', 'gramps_id'), ('parent_family_list', 'family_list'), ('primary_name',),
           ('event_ref_list',)),
          ('families', ('handle',), (), (), ('child_ref_list',)),
          ('events', ('handle',), (), ('date',), ()))


def shape_problem(objects):
    """What in the dump is not shaped as a Gramps export shapes it, as a few words, or ''. A null where a list
    belongs would otherwise end a tool in a traceback, far from the file that caused it."""
    for kind, texts, lists, dicts, rows_of in SHAPES:
        rows = objects.get(kind, [])
        if not isinstance(rows, list):
            return f'{kind} is not a list'
        for row in rows:
            if not isinstance(row, dict):
                return f'{kind} holds something that is not an object'
            for key in texts:
                if not isinstance(row.get(key), str):
                    return f'one of the {kind} has no {key}'
            for key in lists + rows_of:
                if key in row and not isinstance(row[key], list):
                    return f'the {key} of one of the {kind} is not a list'
            for key in dicts:
                if key in row and not isinstance(row[key], dict):
                    return f'the {key} of one of the {kind} is not an object'
            for key in rows_of:
                if not all(isinstance(item, dict) and isinstance(item.get('ref'), str) for item in row.get(key, [])):
                    return f'the {key} of one of the {kind} holds something that is not a reference'
    for person in objects.get('people', []):
        parts = person.get('primary_name', {}).get('surname_list') or []  # a name with no surnames is read as one
        if not isinstance(parts, list) or not all(isinstance(part, dict) for part in parts):
            return 'the surname_list of one of the people is not a list of objects'
    for event in objects.get('events', []):
        written = event.get('date', {}).get('dateval') or []  # an undated event may have none
        if not isinstance(written, list) or 0 < len(written) < 3:
            return 'the dateval of one of the events is not a day, a month and a year'
    return ''


def text_of(value):
    """A Gramps type as text: the API gives a string, some exports a {"string": ...} object."""
    return (value.get('string') or '') if isinstance(value, dict) else (value or '')


JULIAN = 1               # Gramps' calendar number; 0 is Gregorian, 3 French Republican
DAY_ONE = 1721425        # the serial day (Gramps `sortval`) before 1 January of year 1


def gregorian_year(date, year):
    """`year`, the year a Gramps date is written with, as a Gregorian year; None when there is none.
    A date in another calendar carries that calendar's own year number: 5 Brumaire year 8 is 1799, not the
    year 8. Its Gregorian year comes from `sortval`, the serial day Gramps stores with every date. Without
    one, a Julian year stands (the two calendars differ by days) and any other calendar gives no year."""
    if not year or not (date or {}).get('calendar'):
        return year or None
    serial = date.get('sortval')
    if isinstance(serial, int) and serial > DAY_ONE:
        try:
            return datetime.date.fromordinal(serial - DAY_ONE).year
        except (ValueError, OverflowError):
            return None
    return year if date.get('calendar') == JULIAN else None


def year_of(person, events):
    """The birth year of a person, or None."""
    index = person.get('birth_ref_index', -1)
    refs = person.get('event_ref_list', [])
    if index is None or not 0 <= index < len(refs):
        return None
    date = events.get(refs[index]['ref'], {}).get('date', {})
    return gregorian_year(date, (date.get('dateval') or [0, 0, 0, False])[2])


def birth_parents(person, families, ids):
    """(father id, mother id) of a person: the first birth father and the first birth mother over all their parent
    families, each found on its own, so a birth mother recorded in a later family than the birth father still counts.
    A step or adoptive link names nobody."""
    father = mother = None
    for handle in person.get('parent_family_list', []):
        family = families.get(handle)
        if not family:
            continue
        for ref in family.get('child_ref_list', []):
            if ref['ref'] == person['handle']:
                if not father and text_of(ref.get('frel')) == 'Birth':
                    father = ids.get(family.get('father_handle'))
                if not mother and text_of(ref.get('mrel')) == 'Birth':
                    mother = ids.get(family.get('mother_handle'))
    return father, mother


def tree(objects):
    """(people, parents): people {id: {name, gender, birth}}, parents {id: (father id, mother id)}."""
    ids = {p['handle']: p['gramps_id'] for p in objects['people']}
    families = {f['handle']: f for f in objects['families']}
    events = {e['handle']: e for e in objects.get('events', [])}
    people, parents = {}, {}
    for person in objects['people']:
        name = person.get('primary_name', {})
        surnames = name.get('surname_list') or [{}]
        gid = person['gramps_id']
        people[gid] = {'name': f"{name.get('first_name', '')} {surnames[0].get('surname', '')}".strip(),
                       'gender': person.get('gender'), 'birth': year_of(person, events)}
        parents[gid] = birth_parents(person, families, ids)
    return people, parents


MAX_POSITIONS = 1_000_000  # a dense pedigree collapse can reach 2^max_gen positions; stop with an error first


def positions(parents, root, max_gen=25):
    """([(sosa, id)], cycles): every position of the ancestry, father 2n and mother 2n+1, to max_gen generations.
    A person met again inside their own line is a cycle: it is reported and not followed. More than MAX_POSITIONS
    positions is a ValueError, never a silent cut."""
    found, cycles = [], []
    stack = [(root, 1, frozenset())]
    while stack:
        gid, number, line = stack.pop()
        if gid in line:
            cycles.append((number, gid))
            continue
        if len(found) >= MAX_POSITIONS:
            raise ValueError(f'{root}: more than {MAX_POSITIONS} ancestry positions within {max_gen} generations; '
                             'give a smaller --max-gen')
        found.append((number, gid))
        if number.bit_length() > max_gen:
            continue
        father, mother = parents.get(gid, (None, None))
        # the mother goes on the stack first so the father's line is walked first, as a recursive walk would
        for parent, child_number in ((mother, 2 * number + 1), (father, 2 * number)):
            if parent:
                stack.append((parent, child_number, line | {gid}))
    return sorted(found), cycles


def generation(number):
    """floor(log2 n): the root is generation 0, the parents 1, the grandparents 2."""
    return number.bit_length() - 1


def collapses(found, span=2):
    """The repeated ancestors: [{id, sosas, generations, origin, span_warning}], origins first, by first number."""
    by_person = collections.defaultdict(list)
    for number, gid in found:
        by_person[gid].append(number)
    repeated = {gid for gid, numbers in by_person.items() if len(numbers) > 1}
    at = dict(found)
    rows = []
    for gid in repeated:
        numbers = by_person[gid]
        origin = any(at.get(n // 2) not in repeated for n in numbers)
        gens = sorted({generation(n) for n in numbers})
        rows.append({'id': gid, 'sosas': numbers, 'generations': gens, 'origin': origin,
                     'span_warning': gens[-1] - gens[0] > span})
    return sorted(rows, key=lambda r: (not r['origin'], r['sosas'][0]))


def per_generation(found):
    """[(generation, possible positions, filled positions, distinct people)] from the root down."""
    filled, distinct = collections.Counter(), collections.defaultdict(set)
    for number, gid in found:
        filled[generation(number)] += 1
        distinct[generation(number)].add(gid)
    return [(g, 2 ** g, filled[g], len(distinct[g])) for g in sorted(filled)]


def label(people, gid):
    return f"{gid} {people.get(gid, {}).get('name', '')}".strip()


def text_report(people, root, found, rows, cycles, span):
    distinct = len({gid for _, gid in found})
    out = [f'root {label(people, root)}',
           f'positions {len(found)}, distinct people {distinct}, repeated people {len(rows)} '
           f'({sum(r["origin"] for r in rows)} origins)', 'generation  possible  filled  distinct']
    out += [f'{g:>10}  {possible:>8}  {filled:>6}  {dist:>8}' for g, possible, filled, dist in per_generation(found)]
    for row in rows:
        kind = 'origin' if row['origin'] else 'inherited'
        warn = f'  WARNING: generations {row["generations"][0]} to {row["generations"][-1]} differ by more than {span}' \
            if row['span_warning'] else ''
        out.append(f'{kind}  {label(people, row["id"])}  sosa {",".join(map(str, row["sosas"]))}'
                   f'  generations {",".join(map(str, row["generations"]))}{warn}')
    out += [f'CYCLE: {label(people, gid)} is its own ancestor at sosa {number}' for number, gid in cycles]
    return '\n'.join(out) + '\n'


def csv_report(people, found, rows, every):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\n')
    if every:
        repeated = {r['id'] for r in rows}
        writer.writerow(['sosa', 'generation', 'id', 'name', 'repeated'])
        for number, gid in found:
            writer.writerow([number, generation(number), gid, people.get(gid, {}).get('name', ''),
                             'yes' if gid in repeated else ''])
    else:
        writer.writerow(['id', 'name', 'sosas', 'generations', 'kind', 'warning'])
        for row in rows:
            writer.writerow([row['id'], people.get(row['id'], {}).get('name', ''),
                             ' '.join(map(str, row['sosas'])), ' '.join(map(str, row['generations'])),
                             'origin' if row['origin'] else 'inherited',
                             'generations far apart' if row['span_warning'] else ''])
    return out.getvalue()


def run_ancestors(args):
    people, parents = tree(load(args.dump))
    if args.root not in people:
        raise ValueError(f'{args.root} is not in the dump')
    found, cycles = positions(parents, args.root, args.max_gen)
    rows = collapses(found, args.span)
    if args.csv:
        sys.stdout.write(csv_report(people, found, rows, args.all))
        # CSV keeps its one table; a cycle the walk left out still has to be seen, so it goes to stderr
        for number, gid in cycles:
            sys.stderr.write(f'gwt-collapse: CYCLE: {label(people, gid)} is its own ancestor at sosa {number}\n')
    else:
        sys.stdout.write(text_report(people, args.root, found, rows, cycles, args.span))
    return 0


def non_negative(value):
    if not value.isdigit():
        raise argparse.ArgumentTypeError(f'{value!r} is not a whole number')
    return int(value)


def main(argv=None):
    parser = argparse.ArgumentParser(prog='gwt-collapse', description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='cmd', required=True)
    anc = sub.add_parser('ancestors', help='ancestors that appear more than once, with Sosa numbers')
    anc.add_argument('dump')
    anc.add_argument('root')
    anc.add_argument('--max-gen', type=non_negative, default=25, help='generations to follow (default 25)')
    anc.add_argument('--span', type=non_negative, default=2, help='flag generations further apart than this (2)')
    anc.add_argument('--csv', action='store_true', help='CSV: the repeated ancestors, or every position with --all')
    anc.add_argument('--all', action='store_true', help='with --csv, one row per position')
    args = parser.parse_args(argv)
    try:
        return run_ancestors(args)
    except (OSError, ValueError, KeyError) as exc:
        sys.stderr.write(f'gwt-collapse: {exc}\n')
        return 2


if __name__ == '__main__':
    sys.exit(main())
