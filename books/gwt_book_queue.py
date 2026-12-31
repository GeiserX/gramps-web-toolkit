"""Offline queue of images to open: for each act still missing (the JSON of `gwt report missing-acts`), which indexed
book covers its year and which image of it to open next. It reads three local files and writes nothing; it never
fetches an image and never touches the tree. The books sheet is the user's own: book, place, first_year,
last_year, total (tab-separated, with a header) and, optionally, kind: indice, transcripcion or imagen (the default).
A name index or a transcription is listed before the images of the same person: look up the name first, open an image
only when the index does not answer.

Only birth or baptism acts are queued: the year hint of `missing-acts` is a birth estimate, so it cannot pick the book
of a death, and a couple's marriage has no year hint at all. The people missing a death act and the couples missing a
marriage act are named on stderr (and in the JSON), never dropped in silence.

A book whose log shows a year outside the years of its sheet row is named on stderr and in the JSON. It is queued for
every year from the earliest to the latest of the two. When several rows share the book, only the row next to that year
is extended."""
import argparse
import datetime
import json
import sys
from pathlib import Path

import gwt_books as B

try:
    from gwt_folding import casefold_spaces as fold
except ModuleNotFoundError:  # Running from a checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
    from gwt_folding import casefold_spaces as fold

COLUMNS = ('book', 'place', 'first_year', 'last_year', 'total', 'kind')
KINDS = {'': 'image', 'imagen': 'image', 'image': 'image', 'indice': 'index', 'index': 'index',
         'transcripcion': 'transcription', 'transcription': 'transcription'}
KIND_ORDER = {'index': 0, 'transcription': 1, 'image': 2}
SPAN = 5
ORDER = {'link-unproven': 0, 'dead-end': 1, 'other-act': 2}


def read_books(path):
    """The sheet's rows as dicts, by the header's column names: a column the header does not name is ignored
    (an old sheet's 6th column of notes is not a kind) and without a kind column every book is an image.
    A row with a non-numeric year or total is refused with its line number."""
    out = []
    with open(path, encoding='utf-8-sig') as fh:  # skipcq: PTC-W6004
        lines = fh.read().splitlines()
    header = [fold(c).replace(' ', '_') for c in lines[0].split('\t')] if lines else []
    pos = {name: header.index(name) for name in COLUMNS if name in header}
    for n, line in enumerate(lines[1:], 2):
        if not line.strip():
            continue
        cells = line.split('\t')
        row = {name: '' for name in COLUMNS}
        row.update({name: cells[i] for name, i in pos.items() if i < len(cells)})
        try:
            row.update(first_year=int(row['first_year']), last_year=int(row['last_year']),
                       total=int(row['total'] or 0))
        except ValueError:
            raise SystemExit(f'{path} line {n}: first_year, last_year and total must be whole numbers') from None
        if row['first_year'] > row['last_year']:
            # a backwards span never covers a year, so the book would silently match nothing
            raise SystemExit(f'{path} line {n}: first_year must not be after last_year')
        if row['total'] < 0:
            raise SystemExit(f'{path} line {n}: total cannot be negative')
        kind = KINDS.get(fold(row['kind']))
        if kind is None:
            raise SystemExit(f'{path} line {n}: kind must be indice, transcripcion or imagen')
        row['kind'] = kind
        out.append(row)
    return out


def span_text(first, last):
    return str(first) if first == last else f'{first}-{last}'


def stretch(row, years, declared):
    """The (first, last) years of one sheet row, extended to each logged year that no row of the book declares and that
    this row is next to: the row that ends last before that year, and the row that begins first after it. The other
    rows of a split book keep their years, because the year says nothing about their places."""
    first, last = lo, hi = row['first_year'], row['last_year']
    for y in years:
        if any(a <= y <= z for a, z in declared):
            continue
        if last == max((z for _, z in declared if z < y), default=None):
            hi = max(hi, y)
        if first == min((a for a, _ in declared if a > y), default=None):
            lo = min(lo, y)
    return lo, hi


def widen(books, log):
    """(books, contradicted): when the log of a book shows a year that none of its rows declares, the row next to that
    year covers it too, and is listed apart with its own years and the logged years it now covers, so a person can
    check the sheet."""
    declared = {}
    for b in books:
        declared.setdefault(b['book'], []).append((b['first_year'], b['last_year']))
    out, contradicted = [], []
    for b in books:
        years = [day.year for _, day, _ in B.landmarks(log, b['book'])]
        first, last = stretch(b, years, declared[b['book']])
        if (first, last) != (b['first_year'], b['last_year']):
            near = [y for y in years if first <= y <= last]
            contradicted.append(dict(book=b['book'], sheet_years=[b['first_year'], b['last_year']],
                                     log_years=[min(near), max(near)]))
            b = {**b, 'first_year': first, 'last_year': last}
        out.append(b)
    return out, contradicted


def covers(book, year, span=SPAN):
    return book['first_year'] - span <= year <= book['last_year'] + span


def same_place(book, place):
    """True when either side names no place, or the two names match without accents and case."""
    return not book['place'] or not place or fold(book['place']) == fold(place)


def candidates(books, row):
    year, place = row['hint']['year'], row['hint']['place']
    return [b for b in books if covers(b, year) and same_place(b, place)]


def next_image(log, book, year):
    marks = B.landmarks(log, book['book'])
    B.check_total(marks, book['total'])
    target = datetime.date(year, 1, 1)
    image, why = B.suggest(marks, target, book['total'] or None)
    return image, why


def queue_rows(missing, books, log):
    """One row per (person missing a birth act, covering book); people with no year hint come back separately."""
    rows, no_year, seen = [], [], set()
    for person in sorted(missing.get('people', []), key=lambda p: p.get('slot', 0)):
        if person['person'] in seen:
            continue
        seen.add(person['person'])
        if 'birth' not in person['missing']:
            continue  # the hint dates the birth, not the death: not_queued() names this person
        year = person['hint']['year']
        if not year:
            no_year.append(person['person'])
            continue
        for book in candidates(books, person):
            if book['kind'] == 'image':
                image, why = next_image(log, book, year)
            else:  # an index or a transcription is searched by name: no image to open
                image, why = None, 'search the name here first'
            rows.append(dict(kind=book['kind'], person=person['person'], generation=person['generation'], missing='birth',
                             priority=person['priority'], year=year, book=book['book'], image=image, why=why))
    return rows, no_year


def not_queued(missing):
    """The acts this queue cannot date: (people missing a death act, couples missing a marriage act)."""
    deaths = sorted({p['person'] for p in missing.get('people', []) if 'death' in p['missing']})
    couples = ['+'.join(c['couple']) for c in missing.get('couples', [])]
    return deaths, couples


def run(args):
    with open(args.missing, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        missing = json.load(fh)
    log = B.read_log(args.log or 'libros.tsv')
    books, contradicted = widen(read_books(args.books), log)
    for c in contradicted:
        print(f"# {c['book']}: unreliable coverage, the sheet says {span_text(*c['sheet_years'])} and the log shows "
              f"{span_text(*c['log_years'])}. It is queued for both: check the sheet and the log", file=sys.stderr)
    rows, no_year = queue_rows(missing, books, log)
    deaths, couples = not_queued(missing)
    rows.sort(key=lambda r: (ORDER.get(r['priority'], 9), r['generation'], r['person'], KIND_ORDER[r['kind']], r['book']))
    if args.json:
        print(json.dumps(dict(rows=rows, people_without_year=no_year, deaths_not_queued=deaths,
                              marriages_not_queued=couples, unreliable_coverage=contradicted),
                         ensure_ascii=False, indent=2))
        return 0
    print('person\tgeneration\tmissing\tyear\tbook\tkind\timage\twhy')
    for r in rows:
        print('\t'.join(str(r[k] if r[k] is not None else '-') for k in
                        ('person', 'generation', 'missing', 'year', 'book', 'kind', 'image', 'why')))
    if no_year:
        print(f'# {len(no_year)} people have no year hint: {", ".join(no_year)}', file=sys.stderr)
    if deaths:
        print(f'# {len(deaths)} death acts not queued (no death year hint): {", ".join(deaths)}', file=sys.stderr)
    if couples:
        print(f'# {len(couples)} marriage acts not queued (no year hint): {", ".join(couples)}', file=sys.stderr)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog='gwt-book-queue', description=__doc__)
    p.add_argument('--missing', required=True, help='JSON from gwt report missing-acts')
    p.add_argument('--books', required=True, help='TSV: book, place, first_year, last_year, total, kind (optional)')
    p.add_argument('--log', help='the gwt-books log (default ./libros.tsv)')
    p.add_argument('--json', action='store_true')
    try:
        return run(p.parse_args(argv))
    except B.LogError as e:
        print(f'gwt-book-queue: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
