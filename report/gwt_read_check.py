"""Is this act already read? A list of (person, act type, parish) set beside the citations of the tree, offline.

`leida` means an event of that kind on the person carries a visible citation at that place; `posible`, that the
event is cited but its place is missing or different from the one asked; `falta`, that no cited event of the kind
exists. A citation is not a read original. Only explicitly deceased people are looked at; ids only, never names."""
import collections
import csv
import sys

import gwt_report as R
import gwt_missing_acts as M
import gwt_pedigree_reports as P

KINDS = {'birth': M.BIRTH, 'baptism': M.BIRTH, 'death': M.DEATH, 'burial': M.DEATH, 'marriage': ('Marriage',)}
MAX_ROWS = 20000


def cited_places(T, person, kind, include_private):
    """The place names of every cited event of this kind: the person's own, or for a marriage the families'."""
    if kind == 'marriage':
        holders = [T['families'].get(h) for h in person.get('family_list') or []]
        refs = [ref for fam in holders if M.visible_link(fam, include_private)
                for ref in fam.get('event_ref_list') or []]
    else:
        refs = [ref for ref in person.get('event_ref_list') or []
                if isinstance(ref, dict) and ref.get('role', 'Primary') == 'Primary']
    out = []
    for ref in refs:
        if not M.cited_ref(T, ref, KINDS[kind], include_private):
            continue
        place = T['places'].get(T['events'][ref['ref']].get('place'))
        if not M.visible_link(place, include_private):
            out.append('')
            continue
        name = place.get('name')
        out.append((name.get('value') if isinstance(name, dict) else name) or place.get('title') or '')
    return out


def status(T, ref, kind, place, include_private=False):
    """(status, why) of one row."""
    try:
        handle = R.person_handle(T, ref)
    except R.BadInput:
        return 'sin-persona', 'not in the file'
    person = T['people'][handle]
    if (not include_private and person.get('private')) or not P.deceased(T, person, include_private):
        return 'excluida', 'private or not shown as deceased'
    places = cited_places(T, person, kind, include_private)
    if not places:
        return 'falta', ''
    wanted = R.fold(place).strip()
    if not wanted:
        return 'leida', ''
    if any(f' {wanted} ' in f' {R.fold(p).replace(",", " ")} ' for p in places):
        return 'leida', ''
    return 'posible', 'cited, but at another place or with none'


def read_rows(path):
    with open(path, encoding='utf-8-sig', newline='') as fh:
        rows = list(csv.DictReader(fh, delimiter='\t', quoting=csv.QUOTE_NONE))
    if not rows or not {'person', 'type'} <= set(rows[0]) or len(rows) > MAX_ROWS:
        raise R.BadInput(f'rows: a TSV with a person and a type column (place optional), 1 to {MAX_ROWS} rows')
    for n, row in enumerate(rows, 2):
        kind = (row.get('type') or '').strip().lower()
        if kind not in KINDS or not (row.get('person') or '').strip():
            raise R.BadInput(f'rows line {n}: person required, type one of {", ".join(KINDS)}')
        yield row['person'].strip(), kind, (row.get('place') or '').strip()


def run(args):
    T = R.load(R.local_path(args.dump))
    rows = list(read_rows(R.local_path(args.rows)))
    tally = collections.Counter()
    print('person\ttype\tplace\tstatus\twhy')
    for ref, kind, place in rows:
        state, why = status(T, ref, kind, place, args.include_private_deceased)
        tally[state] += 1
        cells = [ref, kind, place, state, why]
        print('\t'.join("'" + c if c[:1] in ('=', '+', '-', '@') else c for c in cells))
    print('gwt-report read-check: ' + ', '.join(f'{k} {v}' for k, v in sorted(tally.items())), file=sys.stderr)
    return 0
