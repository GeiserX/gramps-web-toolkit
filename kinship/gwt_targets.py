#!/usr/bin/env python3
"""gwt-targets: which people in a list still need their marriage act searched. Reads a `gwt-check` dump, offline and
read-only; it writes nothing and never changes the tree. For each id given it looks at the families the person
heads or belongs to as a spouse and prints a row per family, with the state of the marriage:

  sin-familia   the person has no family at all: the spouse and the marriage are both unknown
  sin-acta      a family with no Marriage event: the marriage act is still to be found
  completo      a family that already has a Marriage event (printed only with --all)
  inconsistente the person lists a family that does not name them as a spouse: a broken link to repair (gwt-check
                calls it family-backlink), so no spouse is named

  gwt-targets --dump dump.json[.gz] (--ids I1,I2 | --ids-file FILE) [--all] [--json]

TSV with the header `id objetivo conyuge_id estado`. `objetivo` is the person whose marriage is wanted and
`conyuge_id` the other spouse of that family, empty when there is none or when that spouse may be alive. Possibly
living people are never listed (only their number goes to stderr). Ids only, no names.
Exit 0 when a row is printed, 1 when none, 2 on bad input (an unreadable dump, an unknown id, no ids)."""
import argparse, json, sys
from gwt_siblings import Tree, load_dump, _s

STATES = ('sin-familia', 'sin-acta', 'completo', 'inconsistente')


def has_marriage(tree, family):
    """True when the family holds a Marriage event."""
    for ref in family.get('event_ref_list', []):
        event = tree.events.get(ref.get('ref'))
        if event and _s(event.get('type')) == 'Marriage':
            return True
    return False


def spouse_of(tree, family, pid):
    """The id of the other spouse of the family, or '' when there is none or that person may be alive."""
    for key in ('father_handle', 'mother_handle'):
        other = tree.by_handle.get(family.get(key) or '')
        if other and other != pid and not tree.living(tree.people[other]):
            return other
    return ''


def rows_for(tree, ids, show_all):
    """([dict(id, objetivo, conyuge_id, estado)], number of living people left out)."""
    out, living = [], 0
    for pid in ids:
        person = tree.people[pid]
        if tree.living(person):
            living += 1
            continue
        families = tree.spouse_families(person)
        if not families:
            out.append(dict(id=pid, objetivo=pid, conyuge_id='', estado='sin-familia'))
        for family in families:
            if person.get('handle') not in (family.get('father_handle'), family.get('mother_handle')):
                out.append(dict(id=pid, objetivo=pid, conyuge_id='', estado='inconsistente'))
                continue  # the family does not name the person: its spouses are not the person's
            state = 'completo' if has_marriage(tree, family) else 'sin-acta'
            if state == 'completo' and not show_all:
                continue
            out.append(dict(id=pid, objetivo=pid, conyuge_id=spouse_of(tree, family, pid), estado=state))
    return out, living


def read_ids(args):
    """The ids asked for, in order and without repeats."""
    raw = [p for p in (args.ids or '').split(',')]
    if args.ids_file:
        with open(args.ids_file, encoding='utf-8') as f:
            raw += f.read().splitlines()
    ids = []
    for item in raw:
        item = item.strip()
        if item and item not in ids:
            ids.append(item)
    return ids


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-targets', description=__doc__.split('\n\n')[0])
    ap.add_argument('--dump', required=True)
    ap.add_argument('--ids', help='ids separated by commas')
    ap.add_argument('--ids-file', help='a file with one id per line')
    ap.add_argument('--all', action='store_true', help='also print the families that already have a Marriage')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    try:
        tree = Tree(load_dump(args.dump))
        ids = read_ids(args)
        if not ids:
            raise ValueError('no ids: give --ids or --ids-file')
        missing = [i for i in ids if i not in tree.people]
        if missing:
            raise ValueError('not in the dump: ' + ', '.join(missing))
    except (OSError, ValueError) as exc:
        print(f'gwt-targets: {exc}', file=sys.stderr)
        return 2
    rows, living = rows_for(tree, ids, args.all)
    if args.json:
        print(json.dumps(dict(indicio=True, rows=rows, vivos_omitidos=living), indent=1))
    else:
        print('id\tobjetivo\tconyuge_id\testado')
        for row in rows:
            print(f"{row['id']}\t{row['objetivo']}\t{row['conyuge_id']}\t{row['estado']}")
        print(f'# {len(rows)} row(s), {living} possibly living left out', file=sys.stderr)
    return 0 if rows else 1


if __name__ == '__main__':
    sys.exit(main())
