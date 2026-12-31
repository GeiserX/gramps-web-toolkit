"""gwt-book-gaps: which years of a parish no book covers, from the books sheet, offline.

The sheet is the one `gwt-book-queue` reads (book, place, first_year, last_year, total, tab-separated, with a header),
with an optional `tipo` column (baptisms, marriages, burials; named so it never collides with the queue's
`kind` column of indice, transcripcion, imagen). For each place and kind it merges the years the books
cover and lists the gaps between them, inside --from and --to when given; --map draws the coverage by decade
(# a year covered, . a year not, one character per year). Kinds match across languages (bautismos, baptisms). Years
that a `remarks` or `remarques` column declares missing (lacune 1812-1819) are not covered. Nothing is fetched and no
tree is read.

    gwt-book-gaps --books books.tsv [--kind baptisms] [--place Exampleville] [--from 1700] [--to 1900] [--map] [--json]

Standard library only. Exit 1 when it lists a gap, 0 when there is none, 2 on bad input or when no book of the
sheet matches the filters: a mistyped place is not a place without gaps.
"""
import argparse, functools, json, re, sys

import gwt_book_queue as Q  # in a checkout this also puts core/ on sys.path
from gwt_core.rules import LOCALES, load_locale


@functools.lru_cache(maxsize=1)
def kind_words():
    """{folded label: act} from the core locale tables. Only the first word of each act, its plain name, with an -s or
    -es plural: the words after it include banns and betrothals, and a book of banns does not cover marriages."""
    return {Q.fold(words[0]) + plural: act for code in LOCALES
            for act, words in load_locale(code)['events'].items() for plural in ('', 's', 'es')}


def vocabulary(key):
    """The words that every core locale table lists for `key` in [books], folded like the remarks."""
    return [Q.fold(w) for code in LOCALES for w in load_locale(code)['books'][key]]


def either(words):
    """One pattern for any of these words, a straight or a curly apostrophe alike."""
    return '(?:' + '|'.join(sorted({re.escape(w).replace("'", "['\u2019]") for w in words}, key=lambda w: (-len(w), w))) + ')'


YEAR = r'(?:1\d|20)\d\d'
DASH = r'[-\u2013\u2014/]'
# a year or a range (1842, 1812-1819, 1812-19, 1812 a 1819); an ISO date (1842-03-12) is neither
RANGE = rf'(?<!\d)({YEAR})\s*(?:{DASH}|{either(vocabulary("range_to"))})\s*({YEAR}|\d\d)(?!\d|[-/]\d)'
SPAN = re.compile(rf'(?<!\d)({YEAR})(?:\s*(?:{DASH}|{either(vocabulary("range_to"))})\s*({YEAR}|\d\d))?(?!\d|[-/]\d)')
# what may stand between the word for a gap and its years. An unknown word there («missing cover restored in 1840»)
# means that the years may date something else, so they stay covered; range_from opens only a two-year range
FILLER = rf'\b{either([*vocabulary("filler"), *kind_words()])}\b'
RANGE_FROM = rf'\b{either(vocabulary("range_from"))}\b'
ITEM = rf'(?:{RANGE_FROM}\s+(?:{FILLER}\s+)*{RANGE}|{SPAN.pattern})'
BETWEEN = re.compile('|'.join(
    rf'\b{either([Q.fold(a)])}\s+(?:{FILLER}\s+)*({YEAR})\s*(?:{DASH}|\b{either([Q.fold(b)])}\b)\s*(?:{FILLER}\s+)*({YEAR})\b'
    for code in LOCALES for a, b in load_locale(code)['books']['between']))
MISSING = rf'\b{either(vocabulary("missing"))}\b'
LACUNA = re.compile(rf'{MISSING}(?:[^\w.,;()]|{FILLER})*(?:[(]\s*)?(?P<years>{ITEM}'
                    rf'(?:\s*[,;&]?\s*(?:{either(vocabulary("range_join"))}\s+)?{ITEM})*)')
NOT_MISSING = re.compile(rf'\b{either(vocabulary("not_missing"))}\b')
REPAIRED = re.compile(rf'\b{either(vocabulary("repaired"))}\b')
AFTER_NOT_MISSING = re.compile(rf'\b{either(vocabulary("after_not_missing"))}\b')
ONLY_FILLER = re.compile(rf'^(?:[^\w]|{FILLER})*$')
TRAILING_OK = re.compile(rf'^(?:[^\w]|{FILLER}|{MISSING}|{NOT_MISSING.pattern}|{REPAIRED.pattern}|{AFTER_NOT_MISSING.pattern})*$')
CLAUSE_JOIN = re.compile(rf'\b{either([*vocabulary("range_join"), *vocabulary("clause_join")])}\b')
LOCALE_BEFORE = [
    (re.compile(rf'\b{either(Q.fold(w) for w in load_locale(code)["books"]["missing"])}\b'),
     re.compile(rf'\b{either(Q.fold(w) for w in [*load_locale(code)["books"]["not_missing"], *load_locale(code)["books"]["repaired"]])}\b'),
     re.compile(rf'\b{either(Q.fold(w) for w in load_locale(code)["books"]["clause_join"])}\b'))
    for code in LOCALES if load_locale(code)['books']['clause_join']
]
CLAUSE_END = re.compile(r'[\d.,;()]')  # another year ends the reach of a denial too


def tipo_column(header, lines):
    """The column of the register kind: `tipo`, or an old sheet's `kind` when its values are register kinds
    (baptisms, marriages, burials), not the queue's indice, transcripcion or imagen. -1 when there is none."""
    if 'tipo' in header:
        return header.index('tipo')
    if 'kind' not in header:
        return -1
    i = header.index('kind')
    values = [Q.fold(line.split('\t')[i]) for line in lines[1:] if line.strip() and i < len(line.split('\t'))]
    # a blank cell says nothing about the column: it is a register kind not yet written, not the queue's image
    return i if values and not any(v in Q.KINDS for v in values if v) else -1


def sheet_row(header, cells, n, path):
    """One row of the sheet (book, place, first_year, last_year); a bad year names its line."""
    row = {name: cells[header.index(name)] if name in header and header.index(name) < len(cells) else ''
           for name in ('book', 'place', 'first_year', 'last_year', 'parish', 'remarks', 'remarques')}
    try:
        row.update(first_year=int(row['first_year']), last_year=int(row['last_year']))
    except ValueError:
        raise SystemExit(f'{path} line {n}: first_year and last_year must be whole numbers') from None
    if row['first_year'] > row['last_year']:
        # a backwards span merges into nonsense gaps: refuse it at the line that wrote it, like a bad year
        raise SystemExit(f"{path} line {n}: first_year {row['first_year']} is after last_year {row['last_year']}")
    return row


def read_sheet(path):
    """The sheet's rows (book, place, first_year, last_year, kind) by the header's column names."""
    with open(path, encoding='utf-8-sig') as fh:  # skipcq: PTC-W6004
        lines = fh.read().splitlines()
    header = [Q.fold(h).replace(' ', '_') for h in (lines[0].split('\t') if lines else [])]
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


def before_denied(before, gap_head):
    """True when a denial or repair word in `before` is not followed by a contrastive connector of its own locale."""
    for is_repair, pattern in ((False, NOT_MISSING), (True, REPAIRED)):
        for match in pattern.finditer(before):
            word, rest = match.group(0), before[match.end():]
            locales = [(m, j) for m, d, j in LOCALE_BEFORE if d.fullmatch(word)]
            same_lang = [j for m, j in locales if m.match(gap_head)]
            joins = same_lang or [j for _, j in locales]
            if not any(is_repair or not ONLY_FILLER.match(rest[:jm.start()]) for j in joins for jm in j.finditer(rest)):
                return True
    return False


def after_denied(after):
    """True when `after` denies or recovers the gap; after a conjunction, a denial about another subject («but no index») does not."""
    head, *rest = CLAUSE_JOIN.split(after, 1)
    if NOT_MISSING.search(head) or REPAIRED.search(head) or AFTER_NOT_MISSING.search(head):
        return True
    if not rest:
        return False
    tail = rest[0]
    if REPAIRED.search(tail) or AFTER_NOT_MISSING.search(tail):
        return True
    if NOT_MISSING.search(tail) and re.search(MISSING, tail):
        return True
    return any(TRAILING_OK.match(tail[m.end():]) for m in NOT_MISSING.finditer(tail))


def denied(text, clause, prev_end=None):
    """True when a denial or repair word in the same clause says nothing is missing («no known gaps 1830-1840»,
    «restored missing pages 1840») or that it was recovered after the fact («missing pages 1840 found»). A conjunction
    between two declarations splits what belongs to the first from what belongs to the second."""
    before = CLAUSE_END.split(text[:clause.start()])[-1]
    if prev_end is not None and prev_end == clause.start() - len(before) and CLAUSE_JOIN.search(before):
        before = CLAUSE_JOIN.split(before, 1)[-1]
    after = CLAUSE_END.split(text[clause.end():])[0]
    other = LACUNA.search(text, clause.end())
    if other and other.start() < clause.end() + len(after):
        between = after[:other.start() - clause.end()]
        after = CLAUSE_JOIN.split(between, 1)[0] if CLAUSE_JOIN.search(between) else ''
    return bool(before_denied(before, clause.group(0)) or after_denied(after))


def declared_lacunae(book):
    """(spans, other): the years of the book that its remarks declare missing, and the years the remarks name for any
    other reason (a binding date, a year outside the book). Those stay covered and are shown to the user."""
    remarks = Q.fold(f"{book.get('remarks', '')} ; {book.get('remarques', '')}")
    spans = []
    text = BETWEEN.sub(lambda m: '-'.join(filter(None, m.groups())), remarks)
    prev_end = None
    for clause in LACUNA.finditer(text):
        skip = denied(text, clause, prev_end)
        prev_end = clause.end()
        if skip:
            continue
        for first, last in SPAN.findall(clause['years']):
            lo, hi = int(first), int(first[:4 - len(last)] + last)
            lo, hi = max(lo, book['first_year']), min(hi, book['last_year'])
            if lo <= hi:
                spans.append((lo, hi))
    spans = merge(spans)
    named = {int(y) for y in re.findall(rf'(?<!\d){YEAR}(?!\d)', remarks)}
    return spans, sorted(y for y in named if not any(lo <= y <= hi for lo, hi in spans))


def kind_key(label):
    """One key for a register kind in any language of the core tables; another label only equals itself."""
    return kind_words().get(Q.fold(label), Q.fold(label))


def groups(books, place=None, kind=None):
    """{(place, kind): [books]} for the books that match the filters: case, accents and the language of the kind are
    ignored."""
    out = {}
    for b in books:
        if place and Q.fold(b['place']) != Q.fold(place):
            continue
        if kind and kind_key(b['kind']) != kind_key(kind):
            continue
        out.setdefault((Q.fold(b['place']), kind_key(b['kind'])), []).append(b)
    return out


def report(books, place=None, kind=None, lo=None, hi=None):
    out = []
    for _, group in sorted(groups(books, place, kind).items()):
        pl, kd = group[0]['place'], group[0]['kind']
        covered, declared, warnings = [], [], []
        for b in group:
            lacunae, other = declared_lacunae(b)
            covered += gaps_between(lacunae, b['first_year'], b['last_year'])
            if lacunae:
                declared.append(dict(book=b['book'], years=[list(s) for s in lacunae]))
            if other:
                warnings.append(f"{b['book']}: its remarks name {', '.join(map(str, other))}, not read as missing years of "
                                f"{b['first_year']}-{b['last_year']}: check them")
        covered = merge(covered)
        # the years of the books, not of `covered`: remarks can declare the first years missing, or every year
        a = lo if lo is not None else min(b['first_year'] for b in group)
        z = hi if hi is not None else max(b['last_year'] for b in group)
        if a > z:  # one bound given, the other taken from the books: the range can still come out backwards
            raise ValueError(f'{pl or "-"} {kd or "-"}: the range {a}-{z} is backwards (--from after the last book, '
                             f'or --to before the first)')
        out.append(dict(place=pl, kind=kd, books=[b['book'] for b in group], covered=[list(c) for c in covered],
                        gaps=[list(g) for g in gaps_between(covered, a, z)], range=[a, z]))
        if declared:
            out[-1]['declared_lacunae'] = declared
        if warnings:
            out[-1]['warnings'] = warnings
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


def draw(item):
    """One line per decade: a character per year, # covered, . not."""
    lo, hi = item['range']
    covered = {y for a, b in item['covered'] for y in range(a, b + 1)}
    lines = []
    for decade in range(lo - lo % 10, hi + 1, 10):
        cells = ''.join('#' if y in covered else '.' for y in range(decade, decade + 10) if lo <= y <= hi)
        lines.append(f'{decade}s {cells:<10}')
    return lines


def years_text(spans):
    return ', '.join(Q.span_text(*s) for s in spans) or 'none'


def text(item):
    head = f"{item['place'] or '-'}\t{item['kind'] or '-'}\t{item['range'][0]}-{item['range'][1]}"
    covered = ', '.join(f'{a}-{b}' for a, b in item['covered']) or 'none'
    line = f"{head}\tcovered {covered}\tgaps {years_text(item['gaps'])}"
    if declared := item.get('declared_lacunae'):
        line += '\tdeclared missing by ' + '; '.join(f"{d['book']}: {years_text(d['years'])}" for d in declared)
    return line


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-book-gaps', description=__doc__.split('\n\n')[0])
    ap.add_argument('--books', required=True)
    ap.add_argument('--kind')
    ap.add_argument('--place')
    ap.add_argument('--parish', help='coverage for one named parish; needs --place, --kind, --from and --to')
    ap.add_argument('--from', dest='lo', type=int)
    ap.add_argument('--to', dest='hi', type=int)
    ap.add_argument('--map', action='store_true')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    if a.parish is not None and (not a.parish.strip() or not a.place or not a.kind or
                                 a.lo is None or a.hi is None):
        ap.error('--parish needs a named parish, --place, --kind and an ordered --from/--to range')
    if a.lo is not None and a.hi is not None and a.lo > a.hi:
        ap.error('--from must not be after --to')
    try:
        books = read_sheet(a.books)
    except (OSError, UnicodeError, SystemExit) as e:
        print(f'gwt-book-gaps: {e}', file=sys.stderr)
        return 2
    try:
        got = ([parish_report(books, a.place, a.kind, a.parish, a.lo, a.hi)] if a.parish is not None
               else report(books, a.place, a.kind, a.lo, a.hi))
    except ValueError as e:
        print(f'gwt-book-gaps: {e}', file=sys.stderr)
        return 2
    if not got:
        asked = ' '.join(f'{flag} {value!r}' for flag, value in (('--place', a.place), ('--kind', a.kind)) if value)
        print(f'gwt-book-gaps: no book in {a.books}' + (f' matches {asked}' if asked else '') + ': coverage unknown',
              file=sys.stderr)
        return 2
    for warning in (w for item in got for w in item.get('warnings', ())):
        print(f'gwt-book-gaps: {warning}', file=sys.stderr)
    if a.json:
        print(json.dumps(got, ensure_ascii=False, indent=1))
    for item in ([] if a.json else got):
        if item.get('status') == 'unknown':
            print(f"{item['place']}\t{item['parish']}\t{item['kind']}\t{a.lo}-{a.hi}\tcoverage unknown (no named parish books)")
            continue
        prefix = f"{item['parish']}\t" if 'parish' in item else ''
        print(prefix + text(item))
        if a.map:
            print('\n'.join('  ' + x for x in draw(item)))
    return 1 if any(i['gaps'] or i.get('status') == 'unknown' for i in got) else 0


if __name__ == '__main__':
    sys.exit(main())
