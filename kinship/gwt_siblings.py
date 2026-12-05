#!/usr/bin/env python3
"""gwt-siblings: the way round a blocked baptism. When the baptism of an ancestor cannot be read (a restricted book),
the parents can still be named by the acts of the brothers and sisters: their weddings and deaths name the parents,
and the baptisms of their children name the grandparents. Offline and read-only: it reads a `gwt-check` dump and
two small files, never the tree's server and never a site. Ids only, no names, no living people.

  gwt-siblings --dump dump.json[.gz] --person I0001 --books books.tsv [--candidates cand.tsv] [--place P] [--json]

Siblings known: the other children of the person's parent families in the dump, plus the people listed in
--candidates (a TSV with a header and the columns person, note: ids of people believed to be brothers or sisters
whom the tree does not link yet; the note is not printed). A person born in 1900 or later with no death is taken as
living and skipped.

books.tsv has a header and the columns book, first_year, last_year, tipo (bautismos, matrimonios or defunciones),
and optionally place, kind (indice, transcripcion, imagen) and acceso (abierto, restringido; anything else is
unknown and treated as not proven open). A restricted book is listed apart: it cannot be read.

For each sibling it lists what is still to look for: the wedding (window: 16 to 45 years after the birth or
baptism, or the whole span of the books when no year is known), the death (from the wedding or the birth, up to 90
years after the birth), and the baptism of each child of the sibling that the tree does not hold. Each need gets
the open books whose years overlap its window, narrowest window first, weddings before deaths before baptisms.
Every row is a place to look, not a finding: nothing here is a fact until the act is read.

Exit 0 when at least one open book is listed, 1 when there is nothing to read in an open book, 2 on bad input."""
import argparse, csv, gzip, json, sys, unicodedata

NEEDS = ('matrimonios', 'defunciones', 'bautismos')
LIVING_FROM = 1900


def fold(text):
    text = unicodedata.normalize('NFD', str(text or '').casefold())
    return ' '.join(''.join(c for c in text if not unicodedata.combining(c)).split())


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


def load_dump(path):
    with open(path, 'rb') as fh:  # skipcq: PTC-W6004 - the file the user named
        raw = fh.read()
    if raw[:2] == b'\x1f\x8b':
        raw = gzip.decompress(raw)
    try:
        objs = json.loads(raw.decode('utf-8')).get('objects')
        objs = by_plural(objs) if isinstance(objs, dict) else objs
    except (ValueError, AttributeError) as exc:
        raise ValueError(f'{path}: not a gwt-check dump ({exc})') from None
    if not isinstance(objs, dict) or not objs.get('people'):
        raise ValueError(f'{path}: not a gwt-check dump (no objects.people)')
    return objs


def year_of(event):
    date = (event or {}).get('date') or {}
    year = date.get('year') or (date.get('dateval') or [0, 0, 0, False])[2]
    return int(year) if year else None


class Tree:
    def __init__(self, objs):
        self.people = {p['gramps_id']: p for p in objs['people']}
        self.by_handle = {p['handle']: p['gramps_id'] for p in objs['people']}
        self.families = {f['handle']: f for f in objs.get('families', [])}
        self.events = {e['handle']: e for e in objs.get('events', [])}

    def event_years(self, person, kinds):
        found = []
        for ref in person.get('event_ref_list', []):
            event = self.events.get(ref.get('ref'))
            if event and str(event.get('type')) in kinds:
                found.append((str(event['type']), year_of(event)))
        return found

    def birth_year(self, person):
        years = [y for kind, y in self.event_years(person, ('Birth', 'Baptism', 'Christening')) if y]
        return min(years) if years else None

    def has(self, person, kind):
        return bool(self.event_years(person, (kind,)))

    def weddings(self, person):
        """[year or None] for every Marriage event of the person's families."""
        out = []
        for family in self.spouse_families(person):
            for ref in family.get('event_ref_list', []):
                event = self.events.get(ref.get('ref'))
                if event and str(event.get('type')) == 'Marriage':
                    out.append(year_of(event))
        return out

    def spouse_families(self, person):
        return [self.families[h] for h in person.get('family_list', []) if h in self.families]

    def living(self, person):
        """Possibly alive, so never listed, as a sibling or as a child: no events at all (a redacted
        person may be anyone, alive included); private with no Death or Burial and no birth before
        LIVING_FROM; or born LIVING_FROM or later with no Death or Burial."""
        if not person.get('event_ref_list'):
            return True
        deathless = not self.event_years(person, ('Death', 'Burial'))
        birth = self.birth_year(person)
        if person.get('private') and deathless and not (birth and birth < LIVING_FROM):
            return True
        return bool(birth and birth >= LIVING_FROM and deathless)

    def siblings(self, pid):
        out = []
        for handle in self.people[pid].get('parent_family_list', []):
            for child in (self.families.get(handle) or {}).get('child_ref_list', []):
                other = self.by_handle.get(child.get('ref'))
                if other and other != pid and other not in out:
                    out.append(other)
        return out


def read_books(path):
    with open(path, encoding='utf-8-sig', newline='') as fh:  # skipcq: PTC-W6004
        rows = list(csv.DictReader(fh, delimiter='\t'))
    out = []
    for n, row in enumerate(rows, 2):
        row = {fold(k).replace(' ', '_'): (v or '').strip() for k, v in row.items() if k}
        try:
            row['first_year'], row['last_year'] = int(row['first_year']), int(row['last_year'])
        except (KeyError, ValueError):
            raise ValueError(f'{path} line {n}: first_year and last_year must be whole numbers') from None
        tipo = fold(row.get('tipo'))
        if tipo not in NEEDS:
            raise ValueError(f'{path} line {n}: tipo must be bautismos, matrimonios or defunciones')
        row['tipo'] = tipo
        row['acceso'] = 'open' if fold(row.get('acceso')).startswith('abierto') else \
            'restricted' if fold(row.get('acceso')).startswith('restringido') else 'unknown'
        if not row.get('book'):
            raise ValueError(f'{path} line {n}: book is empty')
        out.append(row)
    return out


def read_candidates(path):
    with open(path, encoding='utf-8-sig', newline='') as fh:  # skipcq: PTC-W6004
        rows = list(csv.DictReader(fh, delimiter='\t'))
    ids = [(r.get('person') or '').strip() for r in rows]
    return [i for i in ids if i]


def windows(tree, pid, books):
    """[(need, first, last, subject)] for one sibling: what is still to look for, and between which years."""
    person = tree.people[pid]
    birth = tree.birth_year(person)
    span = (min(b['first_year'] for b in books), max(b['last_year'] for b in books)) if books else (0, 0)
    weddings = tree.weddings(person)
    wedding = min((y for y in weddings if y), default=None)
    out = []
    if not weddings:
        out.append(('matrimonios', birth + 16 if birth else span[0], birth + 45 if birth else span[1], pid))
    if not tree.has(person, 'Death') and not tree.has(person, 'Burial'):
        first = wedding or birth
        out.append(('defunciones', first if first else span[0], birth + 90 if birth else span[1], pid))
    return out + child_windows(tree, person, span)


def child_windows(tree, person, span):
    """The (need, first, last, subject) rows for the baptisms of the children the tree does not hold."""
    out = []
    for family in tree.spouse_families(person):
        for child in family.get('child_ref_list', []):
            cid = tree.by_handle.get(child.get('ref'))
            kid = tree.people.get(cid)
            if kid and not tree.living(kid) and not tree.has(kid, 'Baptism'):
                year = tree.birth_year(kid)
                out.append(('bautismos', year - 1 if year else span[0], year + 1 if year else span[1], cid))
    return out


def book_rows(sib, need, first, last, subject, wanted):
    """The (queue rows, blocked rows) one window of years makes against the books."""
    rows, blocked = [], []
    for book in wanted:
        if book['tipo'] != need or book['last_year'] < first or book['first_year'] > last:
            continue
        row = dict(sibling=sib, need=need, subject=subject, window=[first, last], book=book['book'],
                   kind=book.get('kind') or 'imagen', acceso=book['acceso'], width=last - first)
        (rows if book['acceso'] == 'open' else blocked).append(row)
    return rows, blocked


def row_key(row):
    """Weddings before deaths before baptisms; the narrowest window first."""
    return (NEEDS.index(row['need']), row['width'], row['sibling'], row['book'])


def queue(tree, pid, books, extra=(), place=''):
    """(rows, restricted_rows, siblings): the places to look, the books that cannot be read, who was considered."""
    siblings = list(tree.siblings(pid) + [c for c in extra if c in tree.people and c != pid])
    siblings = [s for i, s in enumerate(siblings) if s not in siblings[:i] and not tree.living(tree.people[s])]
    wanted = [b for b in books if not place or not b.get('place') or fold(b['place']) == fold(place)]
    rows, blocked = [], []
    for sib in siblings:
        for need, first, last, subject in windows(tree, sib, wanted):
            new_rows, new_blocked = book_rows(sib, need, first, last, subject, wanted)
            rows += new_rows
            blocked += new_blocked
    return sorted(rows, key=row_key), sorted(blocked, key=row_key), siblings


def line(row):
    return '\t'.join((row['sibling'], row['need'], row['subject'], f"{row['window'][0]}-{row['window'][1]}",
                      row['book'], row['kind'], row['acceso']))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-siblings', description=__doc__.split('\n\n')[0])
    ap.add_argument('--dump', required=True)
    ap.add_argument('--person', required=True, help='the person whose baptism cannot be read (a Gramps id)')
    ap.add_argument('--books', required=True)
    ap.add_argument('--candidates', help='a TSV (person, note) of people believed to be siblings')
    ap.add_argument('--place', default='', help='keep only the books of this place (and books with no place)')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    try:
        tree = Tree(load_dump(args.dump))
        if args.person not in tree.people:
            raise ValueError(f'{args.person} is not in the dump')
        books = read_books(args.books)
        extra = read_candidates(args.candidates) if args.candidates else []
    except (OSError, ValueError) as exc:
        print(f'gwt-siblings: {exc}', file=sys.stderr)
        return 2
    rows, blocked, siblings = queue(tree, args.person, books, extra, args.place)
    if args.json:
        print(json.dumps(dict(person=args.person, siblings=siblings, queue=rows, restricted=blocked), indent=1))
    else:
        print('sibling\tneed\tsubject\tyears\tbook\tkind\taccess')
        for row in rows:
            print(line(row))
        for row in blocked:
            tag = '# cannot be read: ' if row['acceso'] == 'restricted' else '# not proven open: '
            print(tag + line(row))
        print(f'# {len(siblings)} sibling(s) considered', file=sys.stderr)
    return 0 if rows else 1


if __name__ == '__main__':
    sys.exit(main())
