#!/usr/bin/env python3
"""gwt-sheet: check a marriage transcription sheet offline, before it is used.

A reader of a marriage book fills one row per act. This checks the rows and finds the repeats. It reads a
CSV, TSV or semicolon-separated file; it never writes a tree and never fetches anything.

  gwt-sheet check SHEET [--json]

Columns (matched without case or accents): imagen, acta, fecha, novio, padres_novio, novia, padres_novia,
difunto, dispensa, notas, confianza. Required in every row: imagen, novio, novia, fecha. `confianza` is
alta, media or baja when filled. `fecha` needs a year from 1500 to 2099.

Findings, one line each, by row number (the header is row 1):
  missing      a required cell is empty
  year         the date has no plausible year
  confianza    the value is not alta, media or baja
  repeat-act   two rows with the same image and act number
  repeat-pair  two rows with the same groom, bride and year (a repeat of the same act, or a homonym couple)
  act-order    an act number is lower than the one before it on a later image, in the same year
               (numbering restarts each year, so a row with another or no year is not compared)

Exit 0 when there is nothing to report, 1 when there are findings, 2 when the file cannot be read or has
none of the required columns.
"""
import argparse, csv, json, re, sys, unicodedata

REQUIRED = ('imagen', 'novio', 'novia', 'fecha')
KNOWN = REQUIRED + ('acta', 'padres_novio', 'padres_novia', 'difunto', 'dispensa', 'notas', 'confianza')
LEVELS = ('alta', 'media', 'baja')
YEAR = re.compile(r'(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)')


def fold(text):
    text = unicodedata.normalize('NFD', str(text or ''))
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return ' '.join(text.lower().split())


def read_rows(path):
    with open(path, encoding='utf-8-sig', newline='') as fh:  # skipcq: PTC-W6004
        head = fh.readline()
        fh.seek(0)
        delim = max('\t;,', key=head.count)
        reader = csv.reader(fh, delimiter=delim)
        names = [fold(h).replace(' ', '_') for h in next(reader, [])]
        if not set(REQUIRED) & set(names):
            raise ValueError('no required column (imagen, novio, novia, fecha) in the header')
        return [dict(zip(names, (c.strip() for c in row))) for row in reader if any(c.strip() for c in row)]


def year_of(text):
    m = YEAR.search(text or '')
    return int(m.group(1)) if m else None


def number_of(text):
    m = re.search(r'\d+', text or '')
    return int(m.group()) if m else None


def row_findings(n, row):
    out = []
    for col in REQUIRED:
        if not row.get(col):
            out.append((n, 'missing', col))
    if row.get('fecha') and year_of(row['fecha']) is None:
        out.append((n, 'year', row['fecha']))
    conf = fold(row.get('confianza'))
    if conf and conf not in LEVELS:
        out.append((n, 'confianza', row['confianza']))
    return out


def repeats(rows):
    out, acts, pairs = [], {}, {}
    for n, row in rows:
        if row.get('acta') and row.get('imagen'):
            key = (fold(row['imagen']), fold(row['acta']))
            if key in acts:
                out.append((n, 'repeat-act', f'same as row {acts[key]}'))
            else:
                acts[key] = n
        year = year_of(row.get('fecha'))
        if row.get('novio') and row.get('novia') and year:
            key = (fold(row['novio']), fold(row['novia']), year)
            if key in pairs:
                out.append((n, 'repeat-pair', f'same as row {pairs[key]}'))
            else:
                pairs[key] = n
    return out


def order_findings(rows):
    out, last = [], None
    for n, row in rows:
        img, act, year = number_of(row.get('imagen')), number_of(row.get('acta')), year_of(row.get('fecha'))
        if img is None or act is None or year is None:
            last = None
            continue
        if last and year == last[2] and img > last[0] and act < last[1]:
            out.append((n, 'act-order', f'act {act} after act {last[1]} on an earlier image'))
        last = (img, act, year)
    return out


def check(rows):
    numbered = list(enumerate(rows, start=2))
    found = []
    for n, row in numbered:
        found += row_findings(n, row)
    found += repeats(numbered) + order_findings(numbered)
    return sorted(found, key=lambda f: (f[0], f[1]))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-sheet', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('check')
    c.add_argument('sheet')
    c.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    try:
        rows = read_rows(args.sheet)
    except (OSError, ValueError) as e:  # UnicodeDecodeError is a ValueError
        print(f'gwt-sheet: {e}', file=sys.stderr)
        return 2
    found = check(rows)
    if args.json:
        print(json.dumps([{'row': n, 'kind': k, 'detail': d} for n, k, d in found], ensure_ascii=False))
    else:
        for n, k, d in found:
            print(f'row {n}\t{k}\t{d}')
        print(f'{len(rows)} rows, {len(found)} findings', file=sys.stderr)
    return 1 if found else 0


if __name__ == '__main__':
    sys.exit(main())
