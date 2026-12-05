"""Offline queue of images to open: for each act still missing (the JSON of `gwt report missing-acts`), which indexed
book covers its year and which image of it to open next. It reads three local files and writes nothing; it never
fetches an image and never touches the tree. The books sheet is the user's own: book, place, first_year,
last_year, total (tab-separated, with a header)."""
import argparse
import datetime
import json
import sys
import unicodedata
import gwt_books as B

COLUMNS = ('book', 'place', 'first_year', 'last_year', 'total')
SPAN = 5
ORDER = {'link-unproven': 0, 'dead-end': 1, 'other-act': 2}


def fold(text):
    text = unicodedata.normalize('NFD', (text or '').casefold())
    return ' '.join(''.join(c for c in text if not unicodedata.combining(c)).split())


def read_books(path):
    """The sheet's rows as dicts; a row with a non-numeric year or total is refused with its line number."""
    out = []
    with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        for n, line in enumerate(fh.read().splitlines()[1:], 2):
            if not line.strip():
                continue
            row = dict(zip(COLUMNS, line.split('\t') + [''] * len(COLUMNS)))
            try:
                row.update(first_year=int(row['first_year']), last_year=int(row['last_year']),
                           total=int(row['total'] or 0))
            except ValueError:
                raise SystemExit(f'{path} line {n}: first_year, last_year and total must be whole numbers') from None
            out.append(row)
    return out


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
    target = datetime.date(year, 1, 1)
    image, why = B.suggest(marks, target, book['total'] or None)
    return image, why


def queue_rows(missing, books, log):
    """One row per (missing person, covering book); people with no year hint come back separately."""
    rows, no_year, seen = [], [], set()
    for person in sorted(missing.get('people', []), key=lambda p: p.get('slot', 0)):
        if person['person'] in seen:
            continue
        seen.add(person['person'])
        year = person['hint']['year']
        if not year:
            no_year.append(person['person'])
            continue
        for book in candidates(books, person):
            image, why = next_image(log, book, year)
            rows.append(dict(person=person['person'], generation=person['generation'], missing='+'.join(person['missing']),
                             priority=person['priority'], year=year, book=book['book'], image=image, why=why))
    return rows, no_year


def run(args):
    with open(args.missing, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        missing = json.load(fh)
    books = read_books(args.books)
    rows, no_year = queue_rows(missing, books, B.read_log(args.log or 'libros.tsv'))
    rows.sort(key=lambda r: (ORDER.get(r['priority'], 9), r['generation'], r['person'], r['book']))
    if args.json:
        print(json.dumps(dict(rows=rows, people_without_year=no_year), ensure_ascii=False, indent=2))
        return 0
    print('person\tgeneration\tmissing\tyear\tbook\timage\twhy')
    for r in rows:
        print('\t'.join(str(r[k] if r[k] is not None else '-') for k in
                        ('person', 'generation', 'missing', 'year', 'book', 'image', 'why')))
    if no_year:
        print(f'# {len(no_year)} people have no year hint: {", ".join(no_year)}', file=sys.stderr)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog='gwt-book-queue', description=__doc__)
    p.add_argument('--missing', required=True, help='JSON from gwt report missing-acts')
    p.add_argument('--books', required=True, help='TSV: book, place, first_year, last_year, total')
    p.add_argument('--log', help='the gwt-books log (default ./libros.tsv)')
    p.add_argument('--json', action='store_true')
    return run(p.parse_args(argv))


if __name__ == '__main__':
    sys.exit(main())
