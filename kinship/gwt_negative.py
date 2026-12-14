#!/usr/bin/env python3
"""gwt-negative: when a search found nothing, how firm is the "nothing"? A negative is `firme` only when the acts
were read (OCR alone is not reading; the method is one of a closed list), the surname variants are named, the images read without error are as many as the range
names, the date is a real one, the result is a not-found value and nothing is left uncovered. Placeholders such as
-, n/a, 0 or ninguno count as empty.
Anything else is `PARCIAL`, with what is missing. Offline and read-only: it reads one TSV and prints.

  gwt-negative --negatives negatives.tsv [--json]

negatives.tsv has a header and the columns registro, rango, metodo, variantes, actos_leidos (si or no),
sin_error (images or pages read without error), fecha, no_cubierto and resultado. `no_cubierto` lists what the
search did not cover; empty means nothing was left out. A margin-only or OCR-only search has actos_leidos no, so it is
never firme. Exit 0 when it printed, 2 on bad input."""
import argparse, csv, datetime, json, re, sys, unicodedata

COLUMNS = ('registro', 'rango', 'metodo', 'variantes', 'actos_leidos', 'sin_error', 'fecha', 'no_cubierto', 'resultado')
EMPTY = {'', '-', '--', 'n/a', 'na', '0', 'no', 'ninguno', 'ninguna', 'none', 'nada', '?', 'tbd'}
NOT_FOUND = {'not found', 'no aparece', 'no consta', 'no encontrado', 'sin hallazgo', 'nothing found'}
METHODS = {'lectura manual': 'read', 'manual reading': 'read', 'ocr': 'ocr', 'ocr + lectura manual': 'read',
           'ocr + manual reading': 'read'}
PREFIX = r'(?:ims?|imgs?|imagenes|imagen|images?|pags?|paginas?|pages?|p)\.?'
READ_RANGE = 'rango_leido'
EXACT_SPAN = re.compile(r'(' + PREFIX + r')\s*([0-9]+)(?:\s*(?:-|a|to)\s*([0-9]+))?')


def fold(text):
    text = unicodedata.normalize('NFD', str(text or '').casefold())
    return ' '.join(''.join(c for c in text if not unicodedata.combining(c)).split())


def read_rows(path):
    with open(path, newline='', encoding='utf-8-sig') as fh:  # skipcq: PTC-W6004 - the file the user named
        reader = csv.DictReader(fh, delimiter='\t', strict=True)
        missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f'{path}: missing columns {", ".join(missing)}')
        fields = reader.fieldnames or []
        if len(fields) != len(set(fields)):
            raise ValueError('duplicate negative-search columns')
        wanted = (*COLUMNS, READ_RANGE) if READ_RANGE in fields else COLUMNS
        rows = []
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f'malformed negative-search row at line {reader.line_num}')
            rows.append({c: row[c].strip() for c in wanted})
        return rows


def real(value):
    """A value somebody wrote, not a placeholder such as -, n/a, 0 or ninguno."""
    return fold(value) not in EMPTY


def image_count(rango):
    """How many images or pages the range names, or None when it cannot be read. Only a number that follows ims, im,
    p, pag (or their longer forms) counts, so 'ims 1-90; 120-130' leaves 120-130 unexplained and the range is not verified, and spans that overlap are merged:
    'ims 1-90; ims 50-100' is 100."""
    spans = []
    text = fold(rango)
    for m in re.finditer(r'\b' + PREFIX + r'\s*(\d+)(?:\s*(?:-|a|to)\s*(\d+))?', text):
        if re.match(r'\s*(?:-|\b(?:a|to)\b)', text[m.end():]):
            return None
        first, last = int(m.group(1)), int(m.group(2) or m.group(1))
        if last < first:
            return None
        spans.append((first, last))
    if not spans:
        return None
    if re.search(r'\d', re.sub(r'\b' + PREFIX + r'\s*(\d+)(?:\s*(?:-|a|to)\s*(\d+))?', ' ', text)):
        return -1  # numbers the prefixes did not explain: the range is not fully understood
    return sum(last - first + 1 for first, last in merge_spans(spans))


def merge_spans(spans):
    merged = []
    for first, last in sorted(spans):
        if merged and first <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], last)
        else:
            merged.append([first, last])
    return merged


def exact_range(text):
    """Normalize fully specified spans of one numbering unit, or return None."""
    unit, spans = None, []
    for part in re.split(r'[,;]', fold(text)):
        match = EXACT_SPAN.fullmatch(part.strip())
        if not match:
            return None
        prefix, first_text, last_text = match.groups()
        kind = 'page' if prefix.startswith('p') else 'image'
        first, last = int(first_text), int(last_text or first_text)
        if first <= 0 or last < first or unit not in (None, kind):
            return None
        unit = kind
        spans.append((first, last))
    return unit, merge_spans(spans)


def range_problem(row, require_read_range):
    if READ_RANGE not in row and not require_read_range:
        return None  # legacy rows retain the original count-only check
    if not real(row.get(READ_RANGE, '')):
        return 'no explicit range read'
    expected, observed = exact_range(row['rango']), exact_range(row[READ_RANGE])
    if expected is None or observed is None:
        return 'range read cannot be verified: give each span its prefix and use one numbering unit'
    if observed != expected:
        return 'range read does not match the planned range and numbering unit'
    return None


def judge(row, require_read_range=False):
    """('firme', []) or ('PARCIAL', [what is missing])."""
    why = []
    if fold(row['actos_leidos']) not in ('si', 'yes'):
        why.append('the acts were not read')
    why += [text for col, text in (('rango', 'no range of images or pages'), ('metodo', 'no method'),
                                   ('variantes', 'no surname variants named')) if not real(row[col])]
    if re.search(r'\bbasic(?:as?)?\b', fold(row['variantes'])):
        why.append('only the basic spelling variants were searched')
    kind = METHODS.get(' + '.join(p.strip() for p in fold(row['metodo']).split('+')))
    if real(row['metodo']) and kind is None:
        why.append('the method is not recognised (use: lectura manual, OCR, OCR + lectura manual)')
    elif kind == 'ocr':
        why.append('the method is OCR only')
    total = image_count(row['rango']) if real(row['rango']) else None
    if real(row['rango']) and total is None:
        why.append('range cannot be verified')
    if total == -1:
        why.append('range cannot be verified: range has unprefixed numbers')
        total = None
    problem = range_problem(row, require_read_range)
    if problem:
        why.append(problem)
    done = row['sin_error'].strip()
    if not done.isdecimal() or int(done) == 0:
        why.append('no count of images read without error')
    elif total is not None and int(done) != total:
        why.append(f'{int(done)} of {total} images read without error')
    try:
        if datetime.date.fromisoformat(row['fecha']).isoformat() != row['fecha']:
            raise ValueError
    except ValueError:
        why.append('the date of the search is not a real YYYY-MM-DD date')
    if real(row['no_cubierto']):
        why.append('not covered: ' + row['no_cubierto'])
    if fold(row['resultado']) not in NOT_FOUND:
        why.append('the result is not a recognised not-found value')
    return ('PARCIAL' if why else 'firme'), why


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-negative', description=__doc__.split('\n')[0])
    ap.add_argument('--negatives', required=True)
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--require-read-range', action='store_true',
                    help='require the optional rango_leido column to match rango exactly')
    args = ap.parse_args(argv)
    try:
        rows = read_rows(args.negatives)
    except (OSError, ValueError, csv.Error) as exc:
        print(f'gwt-negative: {exc}', file=sys.stderr)
        return 2
    try:
        out = [dict(registro=r['registro'], verdict=v, missing=m)
               for r in rows for v, m in (judge(r, require_read_range=args.require_read_range),)]
    except ValueError as exc:
        print(f'gwt-negative: {exc}', file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    for o in out:
        print(f'{o["registro"]}\t{o["verdict"]}' + ''.join(f'\n  - {m}' for m in o['missing']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
