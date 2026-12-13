#!/usr/bin/env python3
"""gwt-sheet: check a marriage transcription sheet offline, before it is used.

A reader of a marriage book fills one row per act. This checks the rows and finds the repeats. It reads a
CSV, TSV or semicolon-separated file; it never writes a tree and never fetches anything.

  gwt-sheet check SHEET [--json]

Columns (matched without case or accents): imagen, acta, fecha, novio, padres_novio, novia, padres_novia,
difunto, dispensa, notas, confianza, and the optional tipo and origen. Required in every row: imagen, novio,
novia, fecha. `confianza` is alta, media or baja when filled. `fecha` needs a year from 1500 to 2099. `tipo`
names the kind of act; only `velacion` is read, anything else is ignored. `origen` names where the row comes
from; only `original` (a reading of the original act) is read.

Findings, one line each, by row number (the header is row 1):
  missing      a required cell is empty
  year         the date has no plausible year
  confianza    the value is not alta, media or baja
  repeat-act   two rows with the same image and act number
  repeat-pair  two rows with the same groom, bride and year (a repeat of the same act, a homonym couple or a
               velacion with no type marked; without a `tipo` the kind of act is not assumed)
  velacion     a row whose tipo is velacion with the same groom, bride and year as another row: the match
               is only a lead, and both act/image references are kept in the detail for checking
  parents-sides two rows of the same seat (image and act) that give the same parents to different sides;
               every pair of rows of the seat is checked, rows marked origen=original are named only when
               they agree, and when they disagree or none is marked the side is not declared
  act-order    an act number is lower than the one before it on a later image, in the same year
               (numbering restarts each year, so a row with another or no year is not compared)

Exit 0 when there is nothing to report, 1 when there are findings, 2 when the file cannot be read or has
none of the required columns.
"""
import argparse, csv, json, re, sys, unicodedata

REQUIRED = ('imagen', 'novio', 'novia', 'fecha')
KNOWN = REQUIRED + ('acta', 'padres_novio', 'padres_novia', 'difunto', 'dispensa', 'notas', 'confianza',
                    'tipo', 'origen')
LEVELS = ('alta', 'media', 'baja')
YEAR = re.compile(r'(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)')


def fold(text):
    text = unicodedata.normalize('NFD', str(text or ''))
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return ' '.join(text.lower().split())


def read_rows(path):
    """[(sheet row number, row)] of the non-blank rows; the header is row 1, and blank rows keep their number."""
    with open(path, encoding='utf-8-sig', newline='') as fh:  # skipcq: PTC-W6004
        head = fh.readline()
        fh.seek(0)
        delim = max('\t;,', key=head.count)
        reader = csv.reader(fh, delimiter=delim)
        names = [fold(h).replace(' ', '_') for h in next(reader, [])]
        if not set(REQUIRED) & set(names):
            raise ValueError('no required column (imagen, novio, novia, fecha) in the header')
        return [(n, dict(zip(names, (c.strip() for c in row))))
                for n, row in enumerate(reader, start=2) if any(c.strip() for c in row)]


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


def cite_of(row):
    return f"act {row.get('acta') or '?'}, image {row.get('imagen') or '?'}"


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
                first_n, first = pairs[key]
                if fold(row.get('tipo')) == 'velacion' or fold(first.get('tipo')) == 'velacion':
                    out.append((n, 'velacion',
                                f'possible link to row {first_n} ({cite_of(first)}); own {cite_of(row)}: '
                                'names and year alone do not prove identity or link; keep both citations'))
                else:
                    out.append((n, 'repeat-pair', f'same as row {first_n}'))
            else:
                pairs[key] = (n, row)
    return out


def parents_sides(rows):
    """Rows of one seat (image and act) that give the same parents to different sides. Every pair of
    rows of the seat is checked. Rows marked origen=original are named only while they agree; when they
    disagree, or no row is marked, the side is not declared."""
    out, seats = [], {}
    for n, row in rows:
        if not (row.get('acta') and row.get('imagen')):
            continue
        key = (fold(row['imagen']), fold(row['acta']))
        seats.setdefault(key, []).append((n, row))
    for items in seats.values():
        originals = {}
        for n, row in items:
            if fold(row.get('origen')) != 'original':
                continue
            for side, field in (('groom', 'padres_novio'), ('bride', 'padres_novia')):
                value = fold(row.get(field))
                if value:
                    originals.setdefault(value, {}).setdefault(side, []).append(n)
        for pos, (first_n, first_row) in enumerate(items):
            for n, row in items[pos + 1:]:
                for later_field, first_field, later_side, first_side in (
                        ('padres_novio', 'padres_novia', 'groom', 'bride'),
                        ('padres_novia', 'padres_novio', 'bride', 'groom')):
                    later = fold(row.get(later_field))
                    first = fold(first_row.get(first_field))
                    if not later or later != first:
                        continue
                    sides = originals.get(later) or {}
                    if len(sides) > 1:
                        tail = '; rows marked as read from the original disagree: the side is not declared'
                    elif sides:
                        marked = sorted({mark for marks in sides.values() for mark in marks})
                        label = 'row' if len(marked) == 1 else 'rows'
                        tail = f'; {label} {", ".join(str(mark) for mark in marked)} '
                        tail += 'is marked as read from the original' if len(marked) == 1 else \
                                'are marked as read from the original'
                    else:
                        tail = '; no row is marked as read from the original: the side is not declared'
                    out.append((n, 'parents-sides',
                                f'gives to the {later_side} the parents row {first_n} gives to the '
                                f'{first_side} ({cite_of(row)})' + tail))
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


def check(numbered):
    """Findings for [(sheet row number, row)] as read_rows gives them."""
    numbered = list(numbered)
    found = []
    for n, row in numbered:
        found += row_findings(n, row)
    found += repeats(numbered) + parents_sides(numbered) + order_findings(numbered)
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
    except (OSError, ValueError, csv.Error) as e:  # UnicodeDecodeError is a ValueError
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
