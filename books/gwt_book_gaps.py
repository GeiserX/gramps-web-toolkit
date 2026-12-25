"""gwt-book-gaps: which years of a parish no book covers, from the books sheet, offline.

The sheet is the one `gwt-book-queue` reads (book, place, first_year, last_year, total, tab-separated, with a header),
with an optional `tipo` column (baptisms, marriages, burials; named so it never collides with the queue's
`kind` column of indice, transcripcion, imagen). For each place and kind it merges the years the books
cover and lists the gaps between them, inside --from and --to when given; --map draws the coverage by decade
(# a year covered, . a year not, one character per year). Nothing is fetched and no tree is read.

    gwt-book-gaps --books books.tsv [--kind baptisms] [--place Beniel] [--from 1700] [--to 1900] [--map] [--json]

Standard library only. Exit 1 when the annual report lists a gap, 0 when there is none, 2 on bad input.
Use --on with a named place, parish and kind for per-copy evidence, not an annual coverage claim.
"""
import argparse, json, sys
from datetime import date

import gwt_book_queue as Q


def tipo_column(header, lines):
    """The column of the register kind: `tipo`, or an old sheet's `kind` when its values are register kinds
    (baptisms, marriages, burials), not the queue's indice, transcripcion or imagen. -1 when there is none."""
    if 'tipo' in header:
        return header.index('tipo')
    if 'kind' not in header:
        return -1
    i = header.index('kind')
    values = [Q.fold(line.split('\t')[i]) for line in lines[1:] if line.strip() and i < len(line.split('\t'))]
    return i if values and not any(v in Q.KINDS for v in values) else -1


def sheet_row(header, cells, n, path):
    """One row of the sheet (book, place, first_year, last_year); a bad year names its line."""
    row = {name: cells[header.index(name)] if name in header and header.index(name) < len(cells) else ''
           for name in ('book', 'place', 'first_year', 'last_year', 'parish')}
    try:
        row.update(first_year=int(row['first_year']), last_year=int(row['last_year']))
    except ValueError:
        raise SystemExit(f'{path} line {n}: first_year and last_year must be whole numbers') from None
    if row['first_year'] > row['last_year']:
        # a backwards span merges into nonsense gaps: refuse it at the line that wrote it, like a bad year
        raise SystemExit(f"{path} line {n}: first_year {row['first_year']} is after last_year {row['last_year']}")
    return row


REQUIRED_HEADER = ('book', 'place', 'first_year', 'last_year')
COVERAGE_HEADER = REQUIRED_HEADER + ('tipo', 'kind', 'parish')


def validate_header(header, path):
    missing = [name for name in REQUIRED_HEADER if name not in header]
    if missing:
        raise SystemExit(f'{path} line 1: missing catalogue columns: {", ".join(missing)}')
    duplicate = [name for name in COVERAGE_HEADER if header.count(name) > 1]
    if duplicate:
        raise SystemExit(f'{path} line 1: duplicate catalogue columns: {", ".join(duplicate)}')


def read_sheet(path, require_header=False):
    """The sheet's rows (book, place, first_year, last_year, kind) by the header's column names."""
    encoding = 'utf-8-sig' if require_header else 'utf-8'
    with open(path, encoding=encoding) as fh:  # skipcq: PTC-W6004
        lines = fh.read().splitlines()
    header = [Q.fold(h).replace(' ', '_') for h in (lines[0].split('\t') if lines else [])]
    if require_header:
        validate_header(header, path)
    tipo = tipo_column(header, lines)
    out = []
    for n, line in enumerate(lines[1:], 2):
        if not line.strip():
            continue
        cells = line.split('\t')
        row = sheet_row(header, cells, n, path)
        row['kind'] = cells[tipo].strip() if 0 <= tipo < len(cells) else ''
        out.append(row)
    return out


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


REGISTER_ALIASES = {
    'bautismos': 'baptisms', 'entierros': 'burials', 'defunciones': 'deaths',
    'nacimientos': 'births', 'matrimonios': 'marriages',
}


def register_key(label):
    folded = Q.fold(label)
    return REGISTER_ALIASES.get(folded, folded)


def groups(books, place=None, kind=None):
    """{(place, kind): [books]} for matching books; group exact bilingual register aliases together."""
    out = {}
    wanted_kind = register_key(kind) if kind else ''
    for b in books:
        if place and Q.fold(b['place']) != Q.fold(place):
            continue
        row_kind = register_key(b['kind'])
        if kind and row_kind != wanted_kind:
            continue
        out.setdefault((Q.fold(b['place']), row_kind), []).append(b)
    return out


def report(books, place=None, kind=None, lo=None, hi=None):
    out = []
    for _, group in sorted(groups(books, place, kind).items()):
        pl, kd = group[0]['place'], group[0]['kind']
        covered = merge([(b['first_year'], b['last_year']) for b in group])
        a = lo if lo is not None else covered[0][0]
        z = hi if hi is not None else covered[-1][1]
        if a > z:  # one bound given, the other taken from the books: the range can still come out backwards
            raise ValueError(f'{pl or "-"} {kd or "-"}: the range {a}-{z} is backwards (--from after the last book, '
                             f'or --to before the first)')
        out.append(dict(place=pl, kind=kd, books=[b['book'] for b in group], covered=[list(c) for c in covered],
                        gaps=[list(g) for g in gaps_between(covered, a, z)], range=[a, z]))
    return out


def parish_report(books, place, kind, parish, lo, hi):
    """Return coverage for one named parish; unlabelled rows cannot fill its gaps."""
    selected = [b for b in books if Q.fold(b['parish']) == Q.fold(parish)]
    items = report(selected, place, kind, lo, hi)
    if not items:
        return dict(place=place, parish=parish, kind=kind, status='unknown', books=[],
                    covered=[], gaps=[], range=[lo, hi])
    item = items[0]
    item.update(parish=parish, status='gap' if item['gaps'] else 'covered')
    return item


def town_report(books, place, kind, lo, hi):
    """One explicitly scoped town result, even when the sheet has no matching books."""
    items = report(books, place, kind, lo, hi)
    if items:
        item = items[0]
        item['status'] = 'gap' if item['gaps'] else 'covered'
        return item
    return dict(place=place, kind=kind, status='unknown', books=[], covered=[], gaps=[], range=[lo, hi])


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


def exact_day(value):
    if not isinstance(value, str):
        raise ValueError('expected a YYYY-MM-DD date')
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise ValueError('expected a YYYY-MM-DD date') from None
    if day.isoformat() != value:
        raise ValueError('expected a YYYY-MM-DD date')
    return day


def named(value):
    return (isinstance(value, str) and value == value.strip() and 0 < len(value) <= 500
            and value.isprintable())


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('duplicate field in copy evidence')
    return result


def load_copy_evidence(path, books):
    """Read attested metadata only; never infer a missing page from two arbitrary dates."""
    if path is None:
        return {}
    with open(path, encoding='utf-8') as stream:  # skipcq: PTC-W6004
        data = json.load(stream, object_pairs_hook=unique_object)
    if not isinstance(data, list):
        raise ValueError('copy evidence must be a JSON list')
    counts, result = {}, {}
    for b in books:
        counts[b['book']] = counts.get(b['book'], 0) + 1
    for n, event in enumerate(data, 1):
        if not isinstance(event, dict) or event.keys() != {'book', 'type', 'from', 'to', 'left', 'right'}:
            raise ValueError(f'copy evidence row {n}: expected book, type, from, to, left, right')
        book, kind = event['book'], event['type']
        if not named(book) or counts.get(book, 0) != 1:
            raise ValueError(f'copy evidence row {n}: book must identify one catalogue row exactly')
        if not named(event['left']) or not named(event['right']):
            raise ValueError(f'copy evidence row {n}: both locators must be named')
        start, end = exact_day(event['from']), exact_day(event['to'])
        if kind == 'observed-jump':
            if start >= end or event['left'] == event['right']:
                raise ValueError(f'copy evidence row {n}: a jump needs ordered dates and distinct locators')
        elif kind != 'detail-rubric' or start > end:
            raise ValueError(f'copy evidence row {n}: invalid detail rubric or observed jump')
        result.setdefault(book, []).append((kind, start, end, event))
    return result


def day_report(books, evidence, day, place, parish, kind):
    scoped = [b for b in books if Q.fold(b['parish']) == Q.fold(parish)]
    rows = [b for group in groups(scoped, place, kind).values() for b in group]
    out = []
    seen = set()
    for b in rows:
        book = b['book']
        if not named(book) or book in seen:
            raise ValueError('each scoped copy needs a distinct, nonempty book identifier')
        seen.add(book)
        title = b['first_year'] <= day.year <= b['last_year']
        rubric, gaps = [], []
        for tag, start, end, raw in evidence.get(book, ()):
            if tag == 'detail-rubric' and start <= day <= end:
                rubric.append(raw)
            if tag == 'observed-jump' and start < day < end:
                gaps.append(raw)
        status = 'observed-gap' if gaps else 'rubric-candidate' if rubric else 'catalogued' if title else 'unknown'
        out.append(dict(book=book, status=status, title_years=[b['first_year'], b['last_year']],
                        title_lists_year=title, detail_rubrics=rubric, observed_jumps=gaps))
    if any(c['status'] == 'observed-gap' for c in out):
        for c in out:
            if c['status'] == 'rubric-candidate':
                c['status'] = 'candidate-other-copy'
    return dict(date=day.isoformat(), place=place, parish=parish, kind=kind, copies=out,
                proves_target_exists=False, proves_target_absent=False)


def run_day(a):
    try:
        day = exact_day(a.on)
        books = read_sheet(a.books, require_header=True)
        evidence = load_copy_evidence(a.copy_evidence, books)
        result = day_report(books, evidence, day, a.place, a.parish, a.kind)
    except (OSError, ValueError, SystemExit) as e:
        print(f'gwt-book-gaps: {e}', file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        print(f'{a.on}\t{a.place}\t{a.parish}\t{a.kind}\tnot proof of act presence or absence')
        for row in result['copies']:
            print(f"{row['book']}\t{row['status']}\ttitle lists year: {row['title_lists_year']}")
            for mark in row['detail_rubrics'] + row['observed_jumps']:
                print(f"  {mark['type']}\t{mark['from']} to {mark['to']}\t{mark['left']} -> {mark['right']}")
        if not result['copies']:
            print('No matching catalogue rows; evidence unknown')
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-book-gaps', description=__doc__.split('\n\n')[0])
    ap.add_argument('--books', required=True)
    ap.add_argument('--kind')
    ap.add_argument('--require-match', action='store_true',
                    help='report unknown for a scoped town with no matching books; requires place, kind and years')
    ap.add_argument('--place')
    ap.add_argument('--parish', help='named parish for an ordered annual range or an exact-day query')
    ap.add_argument('--on', help='classify evidence per physical copy at this YYYY-MM-DD (not act coverage)')
    ap.add_argument('--copy-evidence', help='local JSON of reviewed detail rubrics and observed jumps, with --on')
    ap.add_argument('--from', dest='lo', type=int)
    ap.add_argument('--to', dest='hi', type=int)
    ap.add_argument('--map', action='store_true')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    if a.on is not None:
        if not (Q.fold(a.place) and Q.fold(a.parish) and Q.fold(a.kind)) or any(
                x is not None for x in (a.lo, a.hi)) or a.map or a.require_match:
            ap.error('--on needs --place, --parish and --kind; cannot combine with annual options')
        return run_day(a)
    if a.copy_evidence is not None:
        ap.error('--copy-evidence needs --on')
    if a.parish is not None and (not a.parish.strip() or not a.place or not a.kind or
                                 a.lo is None or a.hi is None or a.lo > a.hi):
        ap.error('--parish needs a named parish, --place, --kind and an ordered --from/--to range')
    if a.require_match and not (Q.fold(a.place) and Q.fold(a.kind) and
                                a.lo is not None and a.hi is not None and a.lo <= a.hi):
        ap.error('--require-match needs --place, --kind and an ordered --from/--to range')
    try:
        books = read_sheet(a.books, require_header=a.require_match)
    except (OSError, UnicodeError, SystemExit) as e:
        print(f'gwt-book-gaps: {e}', file=sys.stderr)
        return 2
    if a.require_match:
        # a row with no book id only records a claim: it proves no coverage
        books = [b for b in books if Q.fold(b['book'])]
    try:
        if a.parish is not None:
            got = [parish_report(books, a.place, a.kind, a.parish, a.lo, a.hi)]
        elif a.require_match:
            got = [town_report(books, a.place, a.kind, a.lo, a.hi)]
        else:
            got = report(books, a.place, a.kind, a.lo, a.hi)
    except ValueError as e:
        print(f'gwt-book-gaps: {e}', file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(got, ensure_ascii=False, indent=1))
    for item in ([] if a.json else got):
        if item.get('status') == 'unknown':
            if 'parish' in item:
                print(f"{item['place']}\t{item['parish']}\t{item['kind']}\t{a.lo}-{a.hi}\tcoverage unknown (no named parish books)")
            else:
                print(f"{item['place']}\t{item['kind']}\t{a.lo}-{a.hi}\tcoverage unknown (no matching books)")
            continue
        prefix = f"{item['parish']}\t" if 'parish' in item else ''
        print(prefix + text(item))
        if a.map:
            print('\n'.join('  ' + x for x in draw(item)))
    return 1 if any(i['gaps'] or i.get('status') == 'unknown' for i in got) else 0


if __name__ == '__main__':
    sys.exit(main())
