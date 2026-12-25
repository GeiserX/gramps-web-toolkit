#!/usr/bin/env python3
"""Read saved gravestone pages (Find a Grave, BillionGraves) as a table, offline.

  gwt-graves parse PAGE.html [PAGE.html ...] > tumbas.csv
  gwt-graves cemetery TUMBAS.csv
  gwt-graves match TUMBAS.csv --name "Ana Zorvalo" [--table FILE]
  gwt-graves gaps TUMBAS.csv [--cemetery NAME]
  gwt-graves export TUMBAS.csv --evento Death > candidatos.csv

Nothing here touches the network: `parse` reads local HTML files and turns each
one into a row (nombre, nac, def, cementerio, lugar, fuente, ref). A date is an ISO day (1815-01-18) when the stone
gives day, month and year, else the four-digit year, else empty. The other commands read that table: the graves of
each cemetery, the rows whose name matches, the rows missing a date or duplicated, and a candidates CSV for
`gwt-fulltext nuevo` to cross with the ya-constan file (leaving candidate `lugar` empty, since the table's `lugar` is
the cemetery locality rather than the birth or death place).
"""
import argparse, csv, datetime, html, json, re, sys
from html.parser import HTMLParser
from pathlib import Path

try:
    from gwt_folding import lower_plain as plain
except ModuleNotFoundError:  # Running from a checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
    from gwt_folding import lower_plain as plain

GRAVES_COLUMNS = ('nombre', 'nac', 'def', 'cementerio', 'lugar', 'fuente', 'ref')
CANDIDATES_OUT = ('persona', 'evento', 'anio', 'fecha', 'lugar', 'evento_id')
WORD = re.compile(r'\w+')
MONTHS = {'jan': 1, 'ene': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'abr': 4, 'may': 5, 'jun': 6,
          'jul': 7, 'aug': 8, 'ago': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12, 'dic': 12}


def person_words(text):
    return frozenset(WORD.findall(plain(text)))


class _Text(HTMLParser):
    """The visible text of a fragment, tags stripped."""

    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def strip_tags(fragment):
    parser = _Text()
    parser.feed(fragment or '')
    return html.unescape(re.sub(r'\s+', ' ', ' '.join(parser.parts))).strip()


def span_by_id(doc, element_id):
    m = re.search(r'<span[^>]*\bid="' + element_id + r'"[^>]*>(.*?)</span>', doc, re.S)
    return strip_tags(m.group(1)) if m else ''


def lone_year(text):
    """The year of a date written another way ('c. 1815', 'Jan 18, 1815', '18 de enero de 1815'): the only
    four-digit number of a text that has words and no other number than a day. '' for anything else, so the
    numbers of '45/13/1773' and the two years of '1815-1820' or 'between 1815 and 1820' stay out."""
    numbers = re.findall(r'\d+', text)
    years = [n for n in numbers if len(n) == 4]
    if len(years) != 1 or any(len(n) > 2 for n in numbers if len(n) != 4):
        return ''
    if re.search(r'[/\\\u2013\u2014-]', text) or not re.search(r'[^\W\d_]', text):
        return ''
    return years[0]


def parse_date(text):
    """A stone date as an ISO day when it gives day, month and year, else the four-digit year, else ''.
    Accepts '18 Jan 1815' and '18 ene 1815', 'Jan 1815', '1815', and the BillionGraves '1920-8-4'. A date with a
    qualifier or written out in words ('c. 1815', '18 février 1815') gives its year."""
    text = re.sub(r'\s+', ' ', (text or '')).strip()
    text = re.sub(r'\s*\(aged[^)]*\)\s*$', '', text)
    if not text:
        return ''
    m = re.fullmatch(r'(\d{4})-(\d{1,2})-(\d{1,2})', text)
    if m:  # the BillionGraves JSON-LD writes 1920-8-4
        year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return datetime.date(year, month, day).isoformat()
        except ValueError:
            return m.group(1)
    m = re.fullmatch(r'(\d{1,2})\s+([^\W\d_]+)\.?\s+(\d{4})', text)
    if not m:
        m = re.fullmatch(r'([^\W\d_]+)\.?\s+(\d{4})', text)
        if m and MONTHS.get(plain(m.group(1))[:3]):
            return m.group(2)
        return text if re.fullmatch(r'\d{4}', text) else lone_year(text)
    month = MONTHS.get(plain(m.group(2))[:3])
    if not month:
        return m.group(3)
    try:
        datetime.date(int(m.group(3)), month, int(m.group(1)))
    except ValueError:
        return m.group(3)  # 31 Feb 1815 is not a day: keep the year
    return '%04d-%02d-%02d' % (int(m.group(3)), month, int(m.group(1)))


def year_of(value):
    m = re.match(r'(\d{4})', value or '')
    return m.group(1) if m else ''


def parse_findagrave(doc):
    row = dict.fromkeys(GRAVES_COLUMNS, '')
    row['fuente'] = 'findagrave'
    m = re.search(r'<h1[^>]*\bid="bio-name"[^>]*>(.*?)</h1>', doc, re.S)
    badges = re.sub(r'<(?:b|span)\b.*?</(?:b|span)>', '', m.group(1), flags=re.S) if m else ''
    row['nombre'] = strip_tags(badges)
    row['nac'] = parse_date(span_by_id(doc, 'birthDateLabel'))
    row['def'] = parse_date(span_by_id(doc, 'deathDateLabel'))
    row['cementerio'] = span_by_id(doc, 'cemeteryNameLabel')
    row['lugar'] = ', '.join(x for x in (span_by_id(doc, 'cemeteryCityName'), span_by_id(doc, 'cemeteryCountyName'),
                                         span_by_id(doc, 'cemeteryStateName'), span_by_id(doc, 'cemeteryCountryName')) if x)
    m = re.search(r'<link rel="canonical" href="https?://[a-z.]*findagrave\.com/memorial/(\d+)', doc)
    row['ref'] = m.group(1) if m else ''
    return row


def _ld_person(doc):
    for m in re.finditer(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', doc, re.S):
        try:
            data = json.loads(html.unescape(m.group(1)))
        except ValueError:
            continue
        graph = data.get('@graph') if isinstance(data, dict) else None
        for node in graph or []:
            if isinstance(node, dict) and node.get('@type') == 'Person':
                return node
    return None


def parse_billiongraves(doc):
    row = dict.fromkeys(GRAVES_COLUMNS, '')
    row['fuente'] = 'billiongraves'
    person = _ld_person(doc)
    if person:
        row['nombre'] = (person.get('name') or '').strip()
        row['nac'] = parse_date(str(person.get('birthDate') or ''))
        row['def'] = parse_date(str(person.get('deathDate') or ''))
        place = person.get('deathPlace')
        if isinstance(place, dict):
            row['cementerio'] = (place.get('name') or '').strip()
        image = person.get('image')
        caption = image.get('caption') if isinstance(image, dict) else ''
        m = re.search(r' buried at .*? in (.*)$', caption or '')
        row['lugar'] = m.group(1).strip() if m else ''
        m = re.search(r'/grave/[^/]+/(\d+)', person.get('url') or '')
        row['ref'] = m.group(1) if m else ''
        return row
    m = re.search(r'<h1[^>]*>(.*?)</h1>', doc, re.S)
    row['nombre'] = strip_tags(m.group(1)) if m else ''
    text = strip_tags(doc)
    m = re.search(r'Born:\s*([^:]+?)(?:\s+(?:Died:|(?:See|Explore|Age|Cemetery)\b)|$)', text)
    if m:
        row['nac'] = parse_date(m.group(1))
    m = re.search(r'Died:\s*([^:]+?)(?:\s+(?:Born:|(?:See|Explore|Age|Cemetery)\b)|$)', text)
    if m:
        row['def'] = parse_date(m.group(1))
    m = re.search(r'<a [^>]*href="/cemetery/[^"]*"[^>]*>\s*<h3[^>]*>(.*?)</h3>', doc, re.S)
    row['cementerio'] = strip_tags(m.group(1)) if m else ''
    m = re.search(r'<link rel="canonical" href="https?://billiongraves\.com/grave/[^/]+/(\d+)', doc)
    row['ref'] = m.group(1) if m else ''
    return row


def _is_findagrave(text):
    return bool(
        'id="bio-name"' in text
        or re.search(r'<link[^>]*\brel="canonical"[^>]*\bhref="https?://[a-z.]*findagrave\.com/', text)
    )


def parse_page(text, path):
    """One saved page as a graves row. Raises ValueError when the page is neither site."""
    if _is_findagrave(text):
        return parse_findagrave(text)
    if 'billiongraves.com' in text or 'BillionGraves' in text:
        return parse_billiongraves(text)
    raise ValueError(path + ': not a Find a Grave or BillionGraves page; skipped')


def cmd_parse(args):
    parsed, skipped, no_ref = [], 0, 0
    for path in args.pages:
        with open(path, encoding='utf-8', errors='replace') as fh:  # skipcq: PTC-W6004
            text = fh.read()
        try:
            row = parse_page(text, path)
        except ValueError as exc:
            print('gwt-graves:', exc, file=sys.stderr)
            skipped += 1
            continue
        if not person_words(row['nombre']):
            print('gwt-graves: ' + path + ': no name on the page; skipped', file=sys.stderr)
            skipped += 1
            continue
        if not row['ref']:  # kept, but it has no way back to its page
            print('gwt-graves: ' + path + ': no memorial or grave number on the page; the row is kept with an empty ref',
                  file=sys.stderr)
            no_ref += 1
        parsed.append(row)
    if not parsed:
        raise ValueError('no graves parsed from ' + str(len(args.pages)) + ' page(s)')
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(GRAVES_COLUMNS)
    for row in parsed:
        writer.writerow(tuple(row[c] for c in GRAVES_COLUMNS))
    print('gwt-graves: ' + str(len(parsed)) + ' graves' + (', ' + str(skipped) + ' skipped' if skipped else '')
          + (', ' + str(no_ref) + ' without a ref' if no_ref else ''), file=sys.stderr)
    return 0


def read_graves(path):
    with open(path, encoding='utf-8-sig', newline='') as fh:  # skipcq: PTC-W6004
        reader = csv.DictReader(fh, strict=True)
        if len(set(reader.fieldnames or [])) != len(reader.fieldnames or []):
            raise ValueError('duplicate graves columns')
        lacking = [c for c in GRAVES_COLUMNS if c not in (reader.fieldnames or [])]
        if lacking:
            raise ValueError('not a graves table, missing columns: ' + ', '.join(lacking))
        rows = list(reader)
        if any(None in row or None in row.values() for row in rows):
            raise ValueError('a graves row does not match the header')
        return rows


def cmd_cemetery(args):
    groups = {}
    for row in read_graves(args.graves):
        key = (row['cementerio'].strip() or '(sin cementerio)', row['lugar'].strip())
        count, no_nac, no_def = groups.get(key, (0, 0, 0))
        groups[key] = (count + 1, no_nac + (not row['nac'].strip()), no_def + (not row['def'].strip()))
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(('cementerio', 'lugar', 'tumbas', 'sin_nacimiento', 'sin_fallecimiento'))
    for (cem, lugar), (count, no_nac, no_def) in sorted(groups.items(), key=lambda kv: (-kv[1][0], plain(kv[0][0]))):
        writer.writerow((cem, lugar, count, no_nac, no_def))
    return 0


def load_variants(path, name):
    if not path:
        return []
    with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        table = json.load(fh)
    if not isinstance(table, dict):
        raise ValueError('a variants table is a JSON object of name: [spellings]')
    variants = []
    for key, values in table.items():
        if plain(key).strip() == plain(name).strip():
            if not isinstance(values, list) or not all(isinstance(s, str) for s in values):
                raise ValueError('a name must have a list of spellings')
            variants.extend(s for s in values if s.strip())
    return variants


def cmd_match(args):
    queries = [args.name] + load_variants(args.table, args.name)
    wanted = [(q, person_words(q)) for q in queries]
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(('grado',) + GRAVES_COLUMNS)
    hits = 0
    for row in read_graves(args.graves):
        words = person_words(row['nombre'])
        grado = ''
        for query, qwords in wanted:
            if not qwords or not words:
                continue
            if words == qwords:
                grado = 'mismo'
                break
            if min(len(words), len(qwords)) >= 2 and (words < qwords or qwords < words):
                grado = grado or 'parcial'
        if grado:
            writer.writerow((grado,) + tuple(row[c] for c in GRAVES_COLUMNS))
            hits += 1
    print('gwt-graves: ' + str(hits) + ' graves match', file=sys.stderr)
    return 0


def cmd_gaps(args):
    cemetery = plain(args.cemetery).strip() if args.cemetery else ''
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(('tipo',) + GRAVES_COLUMNS)
    rows = read_graves(args.graves)
    if cemetery:
        rows = [r for r in rows if plain(r['cementerio']).strip() == cemetery]
    gaps = 0
    for row in rows:
        for col, kind in (('nac', 'sin_nacimiento'), ('def', 'sin_fallecimiento')):
            if not row[col].strip():
                writer.writerow((kind,) + tuple(row[c] for c in GRAVES_COLUMNS))
                gaps += 1
    seen = {}
    for row in rows:
        key = (person_words(row['nombre']), year_of(row['def']))
        if key[0] and key[1]:
            seen.setdefault(key, []).append(row)
    for key, group in seen.items():
        if len(group) > 1:
            for row in group:
                writer.writerow(('duplicada',) + tuple(row[c] for c in GRAVES_COLUMNS))
                gaps += 1
    print('gwt-graves: ' + str(gaps) + ' gaps', file=sys.stderr)
    return 0


def cmd_export(args):
    evento = plain(args.evento).strip().capitalize()
    if evento not in ('Birth', 'Death'):
        raise ValueError('--evento must be Birth or Death: ' + args.evento)
    col = 'nac' if evento == 'Birth' else 'def'
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(CANDIDATES_OUT)
    rows, skipped = 0, 0
    for row in read_graves(args.graves):
        value = parse_date(row[col])
        year = year_of(value)
        if not person_words(row['nombre']) or not year:
            skipped += 1
            continue
        fecha = value if re.fullmatch(r'\d{4}-\d{2}-\d{2}', value) else ''
        writer.writerow((row['nombre'].strip(), evento, year, fecha, '', ''))
        rows += 1
    if not rows:
        raise ValueError('no grave has a usable ' + evento + ' year')
    print('gwt-graves: ' + str(rows) + ' candidates as ' + evento + (', ' + str(skipped) + ' skipped' if skipped else ''),
          file=sys.stderr)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-graves', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('parse', help='read saved Find a Grave or BillionGraves pages as a graves table')
    p.add_argument('pages', nargs='+', help='locally saved HTML pages')
    p.set_defaults(fn=cmd_parse)
    c = sub.add_parser('cemetery', help='how many graves of each cemetery the table holds')
    c.add_argument('graves', help='the graves CSV of parse')
    c.set_defaults(fn=cmd_cemetery)
    m = sub.add_parser('match', help='the graves whose name matches a person (same words, or a part of them)')
    m.add_argument('graves', help='the graves CSV of parse')
    m.add_argument('--name', required=True, help='the name to look for')
    m.add_argument('--table', help='a JSON file of name: [spellings] whose entry for --name is added')
    m.set_defaults(fn=cmd_match)
    g = sub.add_parser('gaps', help='graves missing a birth or death date, and stones that look duplicated')
    g.add_argument('graves', help='the graves CSV of parse')
    g.add_argument('--cemetery', help='only the graves of this cemetery (accents and case ignored)')
    g.set_defaults(fn=cmd_gaps)
    e = sub.add_parser('export', help='a candidates CSV (Birth or Death) for gwt-fulltext nuevo')
    e.add_argument('graves', help='the graves CSV of parse')
    e.add_argument('--evento', required=True, help='Birth or Death')
    e.set_defaults(fn=cmd_export)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except (ValueError, OSError, csv.Error) as exc:
        print('gwt-graves:', exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
