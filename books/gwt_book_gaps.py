"""gwt-book-gaps: which years of a parish no book covers, from the books sheet, offline.

The sheet is the one `gwt-book-queue` reads (book, place, first_year, last_year, total, tab-separated, with a header),
with an optional `kind` column (baptisms, marriages, burials). For each place and kind it merges the years the books
cover and lists the gaps between them, inside --from and --to when given; --map draws the coverage by decade
(# a year covered, . a year not, one character per year). Nothing is fetched and no tree is read.

    gwt-book-gaps --books books.tsv [--kind baptisms] [--place Beniel] [--from 1700] [--to 1900] [--map] [--json]

Standard library only. Exit 1 when it lists a gap, 0 when there is none, 2 on bad input.
"""
import argparse, json, sys

import gwt_book_queue as Q


def read_sheet(path):
    """The sheet's rows with a kind ('' when the sheet has none). The first five columns are the queue's."""
    with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        header = fh.readline().rstrip('\n').split('\t')
    books = Q.read_books(path)
    kinds = []
    if 'kind' in [h.strip().casefold() for h in header]:
        col = [h.strip().casefold() for h in header].index('kind')
        with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            for line in fh.read().splitlines()[1:]:
                if line.strip():
                    cells = line.split('\t')
                    kinds.append(cells[col].strip() if col < len(cells) else '')
    for book, kind in zip(books, kinds or [''] * len(books)):
        book['kind'] = kind
    return books


def merge(spans):
    """Overlapping or touching (first, last) year spans merged, in order."""
    out = []
    for first, last in sorted(spans):
        if out and first <= out[-1][1] + 1:
            out[-1][1] = max(out[-1][1], last)
        else:
            out.append([first, last])
    return [tuple(s) for s in out]


def gaps_between(covered, lo, hi):
    """The (first, last) year runs inside lo..hi that no covered span reaches."""
    out, year = [], lo
    for first, last in covered:
        if first > hi:
            break
        if first > year:
            out.append((year, first - 1))
        year = max(year, last + 1)
    if year <= hi:
        out.append((year, hi))
    return out


def groups(books, place=None, kind=None):
    """{(place, kind): [books]} for the books that match the filters, case and accents ignored."""
    out = {}
    for b in books:
        if place and Q.fold(b['place']) != Q.fold(place):
            continue
        if kind and Q.fold(b['kind']) != Q.fold(kind):
            continue
        out.setdefault((Q.fold(b['place']), Q.fold(b['kind'])), []).append(b)
    return out


def report(books, place=None, kind=None, lo=None, hi=None):
    out = []
    for _, group in sorted(groups(books, place, kind).items()):
        pl, kd = group[0]['place'], group[0]['kind']
        covered = merge([(b['first_year'], b['last_year']) for b in group])
        a = lo if lo is not None else covered[0][0]
        z = hi if hi is not None else covered[-1][1]
        out.append(dict(place=pl, kind=kd, books=[b['book'] for b in group], covered=[list(c) for c in covered],
                        gaps=[list(g) for g in gaps_between(covered, a, z)], range=[a, z]))
    return out


def draw(item):
    """One line per decade: a character per year, # covered, . not."""
    lo, hi = item['range']
    covered = {y for a, b in item['covered'] for y in range(a, b + 1)}
    lines = []
    for decade in range(lo - lo % 10, hi + 1, 10):
        cells = ''.join('#' if y in covered else '.' for y in range(decade, decade + 10) if lo <= y <= hi)
        lines.append(f'{decade}s {cells:<10}')
    return lines


def text(item):
    head = f"{item['place'] or '-'}\t{item['kind'] or '-'}\t{item['range'][0]}-{item['range'][1]}"
    gaps = ', '.join(f'{a}-{b}' if a != b else str(a) for a, b in item['gaps']) or 'none'
    return f"{head}\tcovered {', '.join(f'{a}-{b}' for a, b in item['covered'])}\tgaps {gaps}"


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-book-gaps', description=__doc__.split('\n\n')[0])
    ap.add_argument('--books', required=True)
    ap.add_argument('--kind')
    ap.add_argument('--place')
    ap.add_argument('--from', dest='lo', type=int)
    ap.add_argument('--to', dest='hi', type=int)
    ap.add_argument('--map', action='store_true')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    try:
        books = read_sheet(a.books)
    except (OSError, SystemExit) as e:
        print(f'gwt-book-gaps: {e}', file=sys.stderr)
        return 2
    got = report(books, a.place, a.kind, a.lo, a.hi)
    if a.json:
        print(json.dumps(got, ensure_ascii=False, indent=1))
    for item in ([] if a.json else got):
        print(text(item))
        if a.map:
            print('\n'.join('  ' + x for x in draw(item)))
    return 1 if any(i['gaps'] for i in got) else 0


if __name__ == '__main__':
    sys.exit(main())
