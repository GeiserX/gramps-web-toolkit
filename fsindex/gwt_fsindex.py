#!/usr/bin/env python3
"""gwt-fsindex: query an exported index by the parents, offline, standard library only.

An index export (the open FamilySearch indexes, a parish index, a CSV passed round as TSV) lists one act per
row with the child and both parents. Searched by the parents it answers two things at once: which children of
the couple are already indexed, and where a child is probably missing, because siblings on a baptism index
tend to arrive every one to three years.

  gwt-fsindex INDEX.tsv --padre "Tibo Arnal" --madre "Rosa Miral" [--hueco-meses 36] [--variantes VARIANTES.json] [--json]

INDEX.tsv has a header and the columns given, surname, father, mother, date_iso (YYYY or YYYY-MM-DD), type,
place, ref; only given, father, mother and date_iso are required. Names match without case or accents, on the
first given name and the first surname, so a hit is a lead to verify against the act, never a match. A name can say
where its surnames start: "Pérez Cano, Juan Pedro" (surnames, a comma, given names) or "Juan Pedro /Pérez Cano/".
A name of two words is a given name and a surname. A longer name without a mark is ambiguous ("Juan Pedro Pérez" or
"Juan Pérez Cano"), so any of its words after the first can be the first surname: "Juan Pedro Pérez Cano" is found
by --padre "Juan Pérez", and so is a second surname. --padre and --madre take "given surname" or the marked forms.

With --variantes (a JSON object of surname: [spellings], the format of gwt-fulltext --table and gwt-fetch
variants --file) a parent also matches when the index spells the surname as one of its listed variants; the
given name still has to match. The table stays outside the repository.

The children found print ordered by date, every act of the couple. Only baptisms (and births) space the siblings:
a burial or a marriage in the index is listed but never closes a gap. A row whose type is empty, or an index
without a type column, counts as a baptism. Two baptisms more than --hueco-meses apart (default 36) leave a gap
worth a search ("hueco: posible hijo no indexado"), and two less than nine months apart merit a check
("revisar fechas"). Exit 0 with children found, 1 when the couple has none in the index, 2 on input it cannot
use. Offline: it reads the file and nothing else, and writes nothing.
"""
import argparse, csv, datetime, io, json, os, re, sys, unicodedata

COLUMNS = ('given', 'surname', 'father', 'mother', 'date_iso', 'type', 'place', 'ref')
REQUIRED = ('given', 'father', 'mother', 'date_iso')
GAP_MONTHS = 36
MIN_MONTHS = 9
BAPTISM = r'bauti[cz]|crism'
MARRIAGE = r'amonestacion|desposa|contraj|matrimonio'
DEATH = r'sepult|enterr|falleci'

def norm(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text or '') if unicodedata.category(c) != 'Mn').casefold()

def name_parts(text):
    """(given names, surnames, sure) as word lists. A comma ("Pérez Cano, Juan Pedro") or slashes
    ("Juan Pedro /Pérez Cano/") mark where the surnames are; two words are a given name and a surname. Any other
    name is (its first word, the rest) with sure False: the boundary is not known."""
    text = (text or '').strip()
    if ',' in text:
        surnames, given = text.split(',', 1)
        return given.split(), surnames.split(), True
    m = re.fullmatch(r'([^/]*)/([^/]*)/?\s*', text)
    if m:
        return m.group(1).split(), m.group(2).split(), True
    words = text.split()
    return words[:1], words[1:], len(words) == 2

def key_name(text):
    """(first given name, the words that can be the first surname), folded: the first surname when the name says
    where it is, else every word after the first given name."""
    given, surnames, sure = name_parts(norm(text))
    return (given[0] if given else ''), (surnames[:1] if sure else surnames)

def year_of(date_iso):
    try:
        return int((date_iso or '')[:4])
    except ValueError:
        return None

def months_of(date_iso):
    if re.fullmatch(r'[0-9]{4}', date_iso or ''):
        y = year_of(date_iso)
        return y * 12 + 6 if y else None
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', date_iso or ''):
        return None
    try:
        d = datetime.date.fromisoformat(date_iso)
        return d.year * 12 + d.month
    except ValueError:
        return None

def read_index(path):
    if not os.path.exists(path):
        print(f'gwt-fsindex: {path}: no such file', file=sys.stderr)
        return None
    try:
        with open(path, encoding='utf-8-sig', newline='') as fh:
            text = re.sub(r'\r(?!\n)', ' ', fh.read())
        rows = list(csv.DictReader(io.StringIO(text, newline=''), delimiter='\t', strict=True))
    except (OSError, UnicodeError, csv.Error) as exc:
        print(f'gwt-fsindex: {path}: {exc}', file=sys.stderr)
        return None
    if not rows:
        print(f'gwt-fsindex: {path}: a header with no rows', file=sys.stderr)
        return None
    missing = [c for c in REQUIRED if c not in rows[0]]
    if missing:
        print(f'gwt-fsindex: {path}: missing column(s): {", ".join(missing)}', file=sys.stderr)
        return None
    return rows

def read_variants(path):
    """The spellings table: {surname: [spellings]}, or None after printing why it cannot be used."""
    try:
        with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f'gwt-fsindex: {path}: {exc}', file=sys.stderr)
        return None
    if not isinstance(data, dict) or not all(isinstance(v, list) and all(isinstance(x, str) for x in v) for v in data.values()):
        print(f'gwt-fsindex: {path}: want a JSON object of surname: [spellings]', file=sys.stderr)
        return None
    return data

def same_person(row_name, query, variants):
    """The first given name is equal and the first surname is the query's or one of its listed variants."""
    rg, rs = key_name(row_name)
    qg, qc = key_name(query)
    if rg != qg:
        return False
    qs = qc[0] if qc else ''
    if not rs:
        return not qs
    spellings = {norm(v).strip() for k, vs in (variants or {}).items() if norm(k).strip() == qs for v in vs}
    return any(s == qs or s in spellings for s in rs)

def children_of(rows, padre, madre, variants=None):
    out = []
    for row in rows:
        if same_person(row.get('father'), padre, variants) and same_person(row.get('mother'), madre, variants):
            out.append(row)
    out.sort(key=lambda r: (months_of(r.get('date_iso')) or 0, r.get('date_iso') or '', r.get('given') or ''))
    return out

def spaces_siblings(row):
    """A baptism or a birth dates a sibling; a burial or a marriage does not. An empty type, or an index with no type
    column, is taken for a baptism: the tool is meant for a baptism index."""
    kind = norm(row.get('type')).strip()
    return not kind or bool(re.match(r'bauti|bapt|christ|crism|nacim|birth', kind))

def gaps(children, hueco_meses):
    notes = []
    prev = None
    for row in children:
        if not spaces_siblings(row):
            continue  # listed with the children, but a death or a marriage says nothing about the next birth
        m = months_of(row.get('date_iso'))
        if prev is not None and m is not None:
            diff = m - prev[0]
            if diff > hueco_meses:
                notes.append(('hueco', diff, prev[1], row))
            elif 0 <= diff < MIN_MONTHS:
                notes.append(('revisar', diff, prev[1], row))
        if m is not None:
            prev = (m, row)
    return notes

def line(row):
    name = f"{row.get('given') or ''} {row.get('surname') or ''}".strip()
    return '\t'.join((row.get('date_iso') or '', name, row.get('type') or '',
                      row.get('place') or '', row.get('ref') or '')).rstrip('\t')

# ---- --transcribir: free OCR text of an act, one TSV row per act, every row a lead -------------------------------
TSV_OUT = COLUMNS + ('pat_grandparents', 'mat_grandparents', 'confidence', 'ocr_snippet')
UNITS = {'un': 1, 'uno': 1, 'primero': 1, 'dos': 2, 'tres': 3, 'cuatro': 4, 'cinco': 5, 'seis': 6, 'siete': 7, 'ocho': 8,
         'nueve': 9, 'diez': 10, 'once': 11, 'doce': 12, 'trece': 13, 'catorce': 14, 'quince': 15, 'dieciseis': 16,
         'diecisiete': 17, 'dieciocho': 18, 'diecinueve': 19, 'veinte': 20, 'veintiuno': 21, 'veintiun': 21,
         'veintidos': 22, 'veintitres': 23, 'veinticuatro': 24, 'veinticinco': 25, 'veintiseis': 26,
         'veintisiete': 27, 'veintiocho': 28, 'veintinueve': 29, 'treinta': 30}
TENS = {'veinte': 20, 'treinta': 30, 'cuarenta': 40, 'cincuenta': 50, 'sesenta': 60, 'setenta': 70, 'ochenta': 80, 'noventa': 90}
HUNDREDS = {'setecientos': 700, 'ochocientos': 800, 'novecientos': 900}
MONTHS = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre')

def spanish_number(words):
    """A run of number words ('veinte y seis', 'ochenta y cinco', 'diez y ocho') as an int, or None when any word is unknown."""
    ws = [w for w in words if w != 'y']
    if not ws:
        return None
    if ws[0] in ('diez',) and len(ws) == 2 and UNITS.get(ws[1], 0) in range(6, 10):
        return 10 + UNITS[ws[1]]
    if ws[0] in TENS and ws[0] != 'veinte' and len(ws) <= 2:
        n = TENS[ws[0]]
        if len(ws) == 2:
            u = UNITS.get(ws[1])
            if u is None or u > 9:
                return None
            n += u
        return n
    if ws[0] == 'veinte' and len(ws) == 2:
        u = UNITS.get(ws[1])
        return 20 + u if u and u < 10 else None
    if len(ws) == 1:
        return UNITS.get(ws[0])
    return None

def parse_date(text):
    """(iso, complete): the first 'a <day> de <month> de[l año] mil <hundreds> <tens>' in text. A part the OCR broke stays out."""
    t = norm(text)
    m = re.search(r'\b(?:a|en)\s+((?:[a-z]+\s+){1,3}?)(?:de\s+)?([a-z]+)\s+(?:de|del)\s+(?:ano\s+)?mil\s+([a-z ]+?)(?:\s*[:;.,]|\s+yo\b|\s+y\s+yo\b|$)', t)
    if not m:
        return '', False
    day = spanish_number(m.group(1).split())
    month = next((i + 1 for i, name in enumerate(MONTHS) if name == m.group(2)), None)
    if month is None:  # OCR spelling of a month: accept one close match only
        import difflib
        close = difflib.get_close_matches(m.group(2), MONTHS, n=2, cutoff=0.75)
        month = MONTHS.index(close[0]) + 1 if len(close) == 1 else None
    words = m.group(3).split()
    year = None
    if words and words[0] in HUNDREDS:
        rest = spanish_number(words[1:]) if len(words) > 1 else 0
        year = HUNDREDS[words[0]] + rest + 1000 if rest is not None else None
    if year is None:
        return '', False
    if month and day:
        try:
            return datetime.date(year, month, day).isoformat(), True
        except ValueError:
            pass  # keep the year, without claiming an impossible date
    return '%04d' % year, False

def _title(name):
    return re.sub(r'^(?:D\.?|Do\xf1a|Dona|D\.?\xaa|Da)\s+', '', name.strip(' ,;.-'), flags=re.I).strip()

def _split_couple(text):
    m = re.match(r'(.+?)\s+y\s+(?:(?:D\.?\xaa?|Do\xf1a|Dona|Da)\s+)?(?:de\s+)?(.+)$', text.strip(), flags=re.I)
    return (_title(m.group(1)), _title(m.group(2))) if m else ('', '')

def parse_act(text, ark='', n=None, place=''):
    """One act's text as an output row (dict). Only what the text says; an empty field stays empty."""
    flat = ' '.join(text.split())
    kind = ''
    if re.search(BAPTISM, flat, re.I):
        kind = 'bautismo'
    elif re.search(MARRIAGE, flat, re.I):
        kind = 'matrimonio'
    elif re.search(DEATH, flat, re.I):
        kind = 'defuncion'
    iso, full = parse_date(flat)
    row = {c: '' for c in TSV_OUT}
    row['type'] = kind
    row['date_iso'] = iso
    row['place'] = place
    if ark:
        row['ref'] = ark + ('?i=%d' % (n - 1) if n else '')
    m = re.search(r'por nombre\s+([^,;.]+?)(?=\s*[,;.]|\s+y\s+fue|\s+hijo|$)', flat, re.I)
    if kind == 'bautismo':
        if m:
            row['given'] = m.group(1).strip()
        m = re.search(r'hij[oa]\s+leg[i\xed]tim[oa]\s+de\s+(.+?)(?=\s*[;,:]?\s*(?:abuelos|nieto|natural|vecin|siendo)|\s*[;:]|\s*\.\s|$)', flat, re.I)
        if m:
            row['father'], row['mother'] = _split_couple(m.group(1))
        gm = re.search(r'abuelos\s+paternos\s+(.+?)\s*[;,]?\s*(?:y\s+)?maternos\s+(.+?)(?=\s*[;.:]|\s*,\s*(?:todos|vecin|natural)|$)', flat, re.I)
        if gm:
            row['pat_grandparents'] = gm.group(1).strip(' ,;:')
            row['mat_grandparents'] = gm.group(2).strip(' ,;:')
        _, f, f_sure = name_parts(row['father'])
        _, mo, m_sure = name_parts(row['mother'])
        if f_sure and m_sure and f and mo:  # the first surname of each parent, only when the name shows where it is
            row['surname'] = f[0] + ' ' + mo[0]
        need = (row['given'], row['father'], row['mother'], full)
    else:
        need = (False,)
    row['confidence'] = 'completa' if all(need) else 'parcial'
    row['ocr_snippet'] = flat[:80]
    return row

def split_acts(text):
    """The acts in an OCR text: [(n or None, text)], cut at each 'En la Iglesia' and numbered by '--- trozo N ---' markers."""
    marker = re.compile(r'^\s*---\s*(?:trozo|imagen|image)\s+(\d+)\s*---\s*$', re.I | re.M)
    parts, last, cur = [], 0, None
    chunks = []
    for m in marker.finditer(text):
        chunks.append((cur, text[last:m.start()]))
        cur, last = int(m.group(1)), m.end()
    chunks.append((cur, text[last:]))
    for num, chunk in chunks:
        starts = [m.start() for m in re.finditer(r'(?<![A-Za-z])En\s+la\s+Iglesia\b', chunk)]
        for i, st in enumerate(starts):
            parts.append((num, chunk[st:(starts[i + 1] if i + 1 < len(starts) else len(chunk))]))
        if not starts and re.search('|'.join((BAPTISM, MARRIAGE, DEATH)), chunk, re.I):
            parts.append((num, chunk.strip()))  # a window cut by gwt-fulltext has no header: one act per window
    return parts

def transcribe(path, ark='', place='', out=None):
    out = out or sys.stdout
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:  # skipcq: PTC-W6004
            text = fh.read()
    except OSError as exc:
        print(f'gwt-fsindex: {path}: {exc}', file=sys.stderr)
        return 2
    acts = split_acts(text)
    if not acts:
        print(f'gwt-fsindex: {path}: no act starting "En la Iglesia" found', file=sys.stderr)
        return 1
    w = csv.writer(out, delimiter='\t', lineterminator='\n')
    w.writerow(TSV_OUT)
    for n, body in acts:
        row = parse_act(body, ark, n, place)
        w.writerow([row[c] for c in TSV_OUT])
    return 0

def main(argv=None):
    p = argparse.ArgumentParser(prog='gwt-fsindex', description=__doc__.splitlines()[0])
    p.add_argument('index', nargs='?', help='the index TSV (given, surname, father, mother, date_iso, type, place, ref)')
    p.add_argument('--padre', help='the father, as "given surname"')
    p.add_argument('--madre', help='the mother, as "given surname"')
    p.add_argument('--transcribir', metavar='TEXTO', help='turn the OCR text of acts into an index TSV on stdout (every row a lead)')
    p.add_argument('--ark', default='', help='with --transcribir: the ark that goes in ref, as ARK?i=N-1 for a "--- trozo N ---" block')
    p.add_argument('--lugar', default='', help='with --transcribir: the place to write in each row')
    p.add_argument('--hueco-meses', type=int, default=GAP_MONTHS, help='a sibling gap wider than this is a lead (default 36)')
    p.add_argument('--variantes', help='a JSON file of surname: [spellings]; a parent also matches under a listed spelling')
    p.add_argument('--json', action='store_true')
    args = p.parse_args(argv)
    if args.transcribir:
        if args.index or args.padre or args.madre:
            print('gwt-fsindex: --transcribir takes no INDEX, --padre or --madre', file=sys.stderr)
            return 2
        return transcribe(args.transcribir, args.ark, args.lugar)
    if not (args.index and (args.padre or '').strip() and (args.madre or '').strip()):
        print('gwt-fsindex: INDEX, --padre and --madre are required (or --transcribir TEXTO)', file=sys.stderr)
        return 2
    rows = read_index(args.index)
    if rows is None:
        return 2
    if args.hueco_meses < MIN_MONTHS:
        print(f'gwt-fsindex: --hueco-meses under {MIN_MONTHS} hides real gaps', file=sys.stderr)
        return 2
    variants = None
    if args.variantes:
        variants = read_variants(args.variantes)
        if variants is None:
            return 2
    children = children_of(rows, args.padre, args.madre, variants)
    if args.json:
        import json
        print(json.dumps({'hijos': [dict(r) for r in children],
                          'avisos': [{'tipo': t, 'meses': d, 'antes': a.get('date_iso'), 'despues': b.get('date_iso')}
                                     for t, d, a, b in gaps(children, args.hueco_meses)]}, ensure_ascii=False, indent=1))
        return 0 if children else 1
    for row in children:
        print(line(row))
    for tipo, diff, antes, despues in gaps(children, args.hueco_meses):
        if tipo == 'hueco':
            print(f"hueco {antes.get('date_iso')}..{despues.get('date_iso')} ({diff} meses): posible hijo no indexado")
        else:
            print(f"revisar fechas: {diff} meses entre {antes.get('date_iso')} y {despues.get('date_iso')}")
    return 0 if children else 1  # 1: the couple has no children in the index

if __name__ == '__main__':
    sys.exit(main())
