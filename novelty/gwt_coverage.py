#!/usr/bin/env python3
"""gwt-coverage: the shared "already seen" log, one TSV row per book image range, written before moving on.

  gwt-coverage add --file F --branch B --book "Villazul baptisms 1793-1803" --ark ... --images 69 --years 1794
                   --place Villazul --result finding|empty|blocked|partial --agent A
  gwt-coverage seen --file F --book "Villazul" [--ark ...] [--images 60-80]   read it BEFORE opening a book

Appends under a file lock, so parallel agents do not lose rows. An exact repeat (same book, ark, images, result)
is not written twice. `seen` lists every row for the book whose image range overlaps the one asked for.
"""
import argparse, csv, datetime, fcntl, os, re, sys

# The columns of the shared coverage log: branch, book, ark or item, image or vue, years, commune, finding or empty,
# date, agent. English names on the command line; the file carries the log's own column names.
COLS = ['branch', 'book', 'ark', 'images', 'years', 'place', 'result', 'date', 'agent', 'served_px']  # served_px is written only when given
HEAD = ['rama', 'libro', 'ark_o_item', 'vue_imagen', 'a\u00f1os', 'comuna', 'hallazgo_o_vacio', 'fecha', 'agente']
# ilegible-tinta: the ink cannot be read; not the same as vacio (read, and nothing there)
RESULTS = ('hallazgo', 'vacio', 'bloqueado', 'parcial', 'ilegible-tinta')
_ALIAS = {'finding': 'hallazgo', 'empty': 'vacio', 'blocked': 'bloqueado', 'partial': 'parcial', 'unreadable-ink': 'ilegible-tinta', 'vac\u00edo': 'vacio'}


def span(s):
    """'69' -> (69, 69); '60-80' -> (60, 80); '' -> None (unknown range)."""
    m = re.fullmatch(r'\s*(\d+)\s*(?:[-\u2013]\s*(\d+))?\s*', str(s or ''))
    if not m:
        return None
    a = int(m.group(1))
    b = int(m.group(2) or a)
    return (min(a, b), max(a, b))


def ordered_span(value):
    """For reading-only queries, do not turn unknown or inverted views into evidence."""
    match = re.fullmatch(r'\s*([0-9]+)\s*(?:[-\u2013]\s*([0-9]+))?\s*', value)
    if not match:
        return None
    try:
        lo = int(match[1])
        hi = int(match[2] or match[1])
    except ValueError:
        return None
    return (lo, hi) if 1 <= lo <= hi else None


def overlap(x, y):
    return bool(x and y and x[0] <= y[1] and y[0] <= x[1])


def read(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8-sig', newline='') as f:
        rd = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE)
        rows = [r for r in rd if r and not r[0].startswith('#')]
    if rows and rows[0][:2] == HEAD[:2]:
        rows = rows[1:]
    return [dict(zip(COLS, (r + [''] * len(COLS))[:len(COLS)])) for r in rows]


def add(path, row, check=True):
    res = _ALIAS.get(str(row.get('result', '')).lower(), str(row.get('result', '')).lower())
    if res not in RESULTS:
        raise ValueError(f"result must be one of {RESULTS} (or {tuple(_ALIAS)})")
    if check and res == 'ilegible-tinta' and not re.fullmatch(r'[1-9][0-9]*', str(row.get('served_px', ''))):
        raise ValueError('ilegible-tinta needs --served-px, the width in pixels of the image read: ask for the face at 1:1 '
                         '(gwt-fetch iiif --image-base ... --native, or gwt-ad41 image --recorte) before calling it unreadable')
    if check and not (str(row.get('book', '')).strip() or str(row.get('ark', '')).strip()):
        raise ValueError('say what was read: --book or --ark')
    row = {c: ' '.join(str(row.get(c, '')).replace('\t', ' ').splitlines()) for c in COLS}
    row['result'] = res
    row['date'] = row['date'] or datetime.date.today().isoformat()
    with open(path, 'a+', encoding='utf-8', newline='') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.seek(0)
            rows = [dict(zip(COLS, r + [''] * len(COLS))) for r in csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE) if r and r[0] != HEAD[0]]
            key = lambda r: (r['book'].lower(), r['ark'], r['images'], r['result'])
            if any(key(r) == key(row) for r in rows):
                return False
            f.seek(0, 2)
            if f.tell() == 0:
                f.write('\t'.join(HEAD) + '\n')
            f.write('\t'.join(row[c] for c in COLS if c != 'served_px' or row[c]) + '\n')
            f.flush()
            return True
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def seen(path, book='', ark='', images='', *, readings_only=False):
    want = ordered_span(images) if readings_only else span(images)
    if readings_only and (not ark.strip() or not want):
        raise ValueError('--readings-only requires --ark and an ordered positive image range in --images')
    out = []
    for r in read(path):
        # whole words: DEMO-1 is not DEMO-10
        if book and not re.search(rf'(?<!\w){re.escape(book.lower())}(?!\w)', r['book'].lower()):
            continue
        if ark and r['ark'] != ark:
            continue
        if readings_only:
            if r['result'] not in ('hallazgo', 'vacio'):
                continue
            if not overlap(ordered_span(r['images']), want):
                continue
        elif want and not overlap(span(r['images']), want) and span(r['images']):
            continue
        out.append(r)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-coverage', description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    a = sub.add_parser('add')
    a.add_argument('--file', required=True)
    for c in COLS:
        a.add_argument('--' + c.replace('_', '-'), default='')
    cv = sub.add_parser('convert', help='rewrite a log from the first column order (date, agent, branch, ...) to the shared one')
    cv.add_argument('--from-file', required=True)
    cv.add_argument('--to-file', required=True)
    s = sub.add_parser('seen')
    s.add_argument('--file', required=True)
    s.add_argument('--book', default='')
    s.add_argument('--ark', default='')
    s.add_argument('--images', default='')
    s.add_argument('--readings-only', action='store_true', help='list declared readings with a known overlap; check Ledger full-page coverage before skipping images')
    a2 = ap.parse_args(argv)
    if a2.cmd == 'convert':
        old = ['date', 'agent', 'branch', 'book', 'ark', 'images', 'years', 'place', 'result', 'note']
        n = 0
        try:
            with open(a2.from_file, encoding='utf-8-sig', newline='') as f:
                for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
                    if all(k in r for k in old[:9]):
                        n += add(a2.to_file, {k: r.get(k, '') for k in COLS}, check=False)
        except OSError as e:
            print(f'gwt-coverage: {e}', file=sys.stderr)
            return 2
        print(f'{n} rows written')
        return 0
    if a2.cmd == 'add':
        row = {c: getattr(a2, c, '') for c in COLS}
        try:
            wrote = add(a2.file, row)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 2
        print('added' if wrote else 'already logged')
        return 0
    try:
        rows = seen(a2.file, a2.book, a2.ark, a2.images, readings_only=a2.readings_only)
    except ValueError as e:
        print(f'gwt-coverage: {e}', file=sys.stderr)
        return 2
    for r in rows:
        print('\t'.join(r[c] for c in COLS))
    return 0 if rows else 1


if __name__ == '__main__':
    sys.exit(main())
