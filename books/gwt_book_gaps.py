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
import argparse, csv, json, re, sys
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
           for name in ('book', 'place', 'first_year', 'last_year', 'parish', 'remarques', 'remarks')}
    row['remarques'] = row['remarques'] or row['remarks']
    try:
        row.update(first_year=int(row['first_year']), last_year=int(row['last_year']))
    except ValueError:
        raise SystemExit(f'{path} line {n}: first_year and last_year must be whole numbers') from None
    if row['first_year'] > row['last_year']:
        # a backwards span merges into nonsense gaps: refuse it at the line that wrote it, like a bad year
        raise SystemExit(f"{path} line {n}: first_year {row['first_year']} is after last_year {row['last_year']}")
    return row


REQUIRED_HEADER = ('book', 'place', 'first_year', 'last_year')
COVERAGE_HEADER = REQUIRED_HEADER + ('tipo', 'kind', 'parish', 'remarques', 'remarks')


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


# A unit's own remark may declare that part of its years is missing. Only what follows one of these words
# counts: the same field also dates bindings, restorations and marginal notes, and those years are not lacunae.
LACUNA_WORDS = ('lacune', 'lacuna', 'manque', 'manquant', 'falta', 'faltan', 'hueco', 'missing')
LACUNA_YEAR = re.compile(r'(?<!\d)(\d{4})\s*(?:[-\u2013\u2014]|a|\u00e0|au)\s*(\d{2,4})(?!\d)|(?<!\d)(\d{4})(?!\d)')


def declared_lacunae(remark, first_year, last_year):
    """The years one unit's remark declares missing, as spans inside that unit's own years: the spans, whether the
    remark mentioned years at all, and the declared years that fell outside the unit and were left out.

    A remark is free text, so this reads only the part after a lacuna word and stops at a sentence end, and it reads
    an abbreviated end year (`1681-98`) as the same century. Years outside the unit's own span are not its lacunae."""
    folded = Q.fold(remark or '')
    start = len(folded)
    for word in LACUNA_WORDS:
        at = folded.find(word)
        if at != -1:
            start = min(start, at)
    mentioned = bool(LACUNA_YEAR.search(folded))
    tail = folded[start:]  # empty when the remark declares nothing: no lacuna word, no years to read
    for stop in ('. ', '\n', '('):
        at = tail.find(stop)
        if at != -1:
            tail = tail[:at]
    spans, outside = [], []
    for m in LACUNA_YEAR.finditer(tail):
        if m.group(1):
            lo, end = int(m.group(1)), m.group(2)
            hi = int(end) if len(end) == 4 else int(str(lo)[:4 - len(end)] + end)
        else:
            lo = hi = int(m.group(3))
        if hi < lo:
            lo, hi = hi, lo
        inside = (max(lo, first_year), min(hi, last_year))
        if inside[0] <= inside[1]:
            spans.append(inside)
        else:
            outside.append((lo, hi))
    return merge(spans), mentioned, outside


def unit_coverage(book):
    """The years one unit covers: its own span, less the years its remark declares missing. The years a remark
    declares are not coverage, so the annual report shows them as a gap instead of claiming the unit has them."""
    lacunae, _, _ = declared_lacunae(book.get('remarques', ''), book['first_year'], book['last_year'])
    return gaps_between(lacunae, book['first_year'], book['last_year'])


RESTRICTION_LEVELS = ("access", "index", "inventory", "restriction", "facsimile-forbidden",
                      "facsimile-unavailable")


def read_restrictions(path):
    """Shelfmark -> level, from a two-column TSV (shelfmark, level) as gwt-access reports a copy: whether its images
    are there to read, only indexed, restricted, or refused by the viewer."""
    if path is None:
        return None
    out = {}
    with open(path, encoding="utf-8", newline="") as stream:  # skipcq: PTC-W6004
        reader = csv.DictReader(stream, delimiter="\t", strict=True)
        if reader.fieldnames is None or sorted(reader.fieldnames) != ["level", "shelfmark"]:
            raise ValueError("restrictions TSV needs exactly these columns: shelfmark and level")
        for row in reader:
            if None in row or any(not row[c] or row[c] != row[c].strip() for c in ("shelfmark", "level")):
                raise ValueError(f"restrictions TSV line {reader.line_num}: incomplete or malformed row")
            if row["level"] not in RESTRICTION_LEVELS:
                raise ValueError(f"restrictions TSV line {reader.line_num}: unknown level {row['level']!r}")
            if out.get(row["shelfmark"], row["level"]) != row["level"]:
                raise ValueError(f"restrictions TSV line {reader.line_num}: {row['shelfmark']} has two levels")
            out[row["shelfmark"]] = row["level"]
    return out


def per_book(books, restrictions=None):
    """One row per unit: its years, the years it covers, the years its remark declares missing, and whether its
    images can be seen. A year no unit covers is not put on a unit's row; that is what the group report says."""
    rows = []
    for b in sorted(books, key=lambda b: (Q.fold(b['place']), register_key(b['kind']), b['first_year'], b['book'])):
        lacunae, _, _ = declared_lacunae(b.get('remarques', ''), b['first_year'], b['last_year'])
        rows.append(dict(book=b['book'], place=b['place'], kind=b['kind'],
                         years=[b['first_year'], b['last_year']],
                         covered=[list(s) for s in unit_coverage(b)],
                         declared=[list(s) for s in lacunae],
                         restriction=None if restrictions is None else restrictions.get(b['book'], "unknown")))
    return rows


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
        covered = merge([span for b in group for span in unit_coverage(b)])
        a = lo if lo is not None else covered[0][0]
        z = hi if hi is not None else covered[-1][1]
        if a > z:  # one bound given, the other taken from the books: the range can still come out backwards
            raise ValueError(f'{pl or "-"} {kd or "-"}: the range {a}-{z} is backwards (--from after the last book, '
                             f'or --to before the first)')
        item = dict(place=pl, kind=kd, books=[b['book'] for b in group], covered=[list(c) for c in covered],
                    gaps=[list(g) for g in gaps_between(covered, a, z)], range=[a, z])
        declared, warnings = [], []
        for b in group:
            lacunae, mentioned, outside = declared_lacunae(b.get('remarques', ''), b['first_year'], b['last_year'])
            if lacunae:
                declared.append(dict(book=b['book'], years=[list(s) for s in lacunae]))
            elif mentioned and not outside:
                warnings.append(f"{b['book']}: the remark mentions years but declares no lacuna; coverage unchanged")
            if outside:
                warnings.append(f"{b['book']}: the remark declares "
                                + ', '.join(f'{x}-{y}' if x != y else str(x) for x, y in outside)
                                + f' outside {b["first_year"]}-{b["last_year"]}; ignored')
        if declared:
            item['declared_lacunae'] = declared
        if warnings:
            item['warnings'] = warnings
        out.append(item)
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
    line = f"{head}\tcovered {', '.join(f'{a}-{b}' for a, b in item['covered'])}\tgaps {gaps}"
    declared = item.get('declared_lacunae') or []
    if declared:  # a gap the unit itself declares is named after the copy that declares it
        line += '\tdeclared missing by ' + '; '.join(
            f"{d['book']}: " + ', '.join(f'{a}-{b}' if a != b else str(a) for a, b in d['years']) for d in declared)
    return line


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
    ap.add_argument('--per-book', action='store_true',
                    help='one row per unit: its years, what it covers, what it declares missing, its image level')
    ap.add_argument('--restrictions', help='with --per-book: TSV of shelfmark and level, as gwt-access reports a copy')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    if a.on is not None:
        if not (Q.fold(a.place) and Q.fold(a.parish) and Q.fold(a.kind)) or any(
                x is not None for x in (a.lo, a.hi)) or a.map or a.require_match:
            ap.error('--on needs --place, --parish and --kind; cannot combine with annual options')
        return run_day(a)
    if a.copy_evidence is not None:
        ap.error('--copy-evidence needs --on')
    if a.restrictions is not None and not a.per_book:
        ap.error('--restrictions needs --per-book')
    if a.per_book and (a.on is not None or a.map or a.parish is not None or a.require_match
                       or a.lo is not None or a.hi is not None):
        ap.error('--per-book cannot be combined with --on, --map, --parish, --require-match, --from or --to: '
                 'the table always shows each unit whole')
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
    if a.per_book:
        try:
            rows = per_book(books, read_restrictions(a.restrictions))
        except (OSError, ValueError, csv.Error) as e:
            print(f'gwt-book-gaps: {e}', file=sys.stderr)
            return 2
        if a.json:
            print(json.dumps(rows, ensure_ascii=False, indent=1))
        else:
            print('book\tplace\tkind\tyears\tcovered\tdeclared missing\timages')
            for r in rows:
                covered = ', '.join(f'{x}-{y}' for x, y in r['covered'])
                declared = ', '.join(f'{x}-{y}' if x != y else str(x) for x, y in r['declared']) or 'none'
                print(f"{r['book']}\t{r['place']}\t{r['kind']}\t{r['years'][0]}-{r['years'][1]}\t{covered}\t"
                      f"{declared}\t{r['restriction'] if r['restriction'] is not None else 'not checked'}")
        return 1 if any(r['declared'] for r in rows) else 0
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
    for item in got:
        for warning in item.get('warnings', ()):
            print(f'gwt-book-gaps: {warning}', file=sys.stderr)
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
