#!/usr/bin/env python3
"""gwt-coverage: the shared "already seen" log, one TSV row per book image range, written before moving on.

  gwt-coverage add --file F --branch B --book "Villazul baptisms 1793-1803" --ark ... --images 69 --years 1794
                   --place Villazul --result finding|empty|blocked|partial --agent A
  gwt-coverage seen --file F --book "Villazul" [--ark ...] [--images 60-80]   read it BEFORE opening a book

Appends under a file lock, so parallel agents do not lose rows. An exact repeat (same book, ark, images, result)
is not written twice. `seen` lists every row for the book whose image range overlaps the one asked for, and every
row of the book that names no image range: an unknown range may cover the images asked for.
"""
import argparse, csv, datetime, fcntl, functools, io, os, re, sys

_core = os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', 'core')
if os.path.isdir(_core) and _core not in sys.path:
    sys.path.insert(0, _core)
from gwt_core.rules import load_locale


def _req(code, key):
    words = load_locale(code)['novelty'][key]
    if not words:
        raise ValueError(f'locale {code!r} has empty novelty.{key}')
    return words


# The columns of the shared coverage log: branch, book, ark or item, image or vue, years, commune, finding or empty,
# date, agent. English names on the command line; the file carries the log's own column names.
COLS = ['branch', 'book', 'ark', 'images', 'years', 'place', 'result', 'date', 'agent']


@functools.lru_cache(maxsize=8)
def _build_head(_loader):
    return list(_req('es', 'coverage_header'))


@functools.lru_cache(maxsize=8)
def _build_results(_loader):
    return tuple(_req('es', 'coverage_results'))


@functools.lru_cache(maxsize=8)
def _build_alias(_loader):
    return {a: b for code in ('en', 'es') for a, b in _req(code, 'coverage_result_aliases')}


def _head():
    return _build_head(load_locale)


def _results():
    return _build_results(load_locale)


def _alias():
    return _build_alias(load_locale)


_LAZY_PUBLIC = ('HEAD', 'RESULTS')
_LAZY_ATTRS = _LAZY_PUBLIC + ('_ALIAS',)


def __getattr__(name):
    if name == 'HEAD':
        return _head()
    if name == 'RESULTS':
        return _results()
    if name == '_ALIAS':
        return _alias()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(_LAZY_ATTRS))


def span(s):
    """'69' -> (69, 69); '60-80' -> (60, 80); '' -> None (unknown range)."""
    m = re.fullmatch(r'\s*(\d+)\s*(?:[-\u2013]\s*(\d+))?\s*', str(s or ''))
    if not m:
        return None
    a = int(m.group(1))
    b = int(m.group(2) or a)
    return (min(a, b), max(a, b))


def overlap(x, y):
    return bool(x and y and x[0] <= y[1] and y[0] <= x[1])


def _rows(f):
    """The log's rows as dicts: comment lines and the header left out, short rows padded."""
    HEAD = _head()
    rows = [r for r in csv.reader(f, delimiter='\t') if r and not r[0].startswith('#')]
    if rows and rows[0][:2] == HEAD[:2]:
        rows = rows[1:]
    return [dict(zip(COLS, (r + [''] * len(COLS))[:len(COLS)])) for r in rows]


def read(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8', newline='') as f:
        return _rows(f)


def add(path, row):
    HEAD, RESULTS, _ALIAS = _head(), _results(), _alias()
    res = _ALIAS.get(str(row.get('result', '')).lower(), str(row.get('result', '')).lower())
    if res not in RESULTS:
        raise ValueError(f"result must be one of {RESULTS} (or {tuple(_ALIAS)})")
    row = {c: str(row.get(c, '')).replace('\t', ' ').replace('\n', ' ').replace('\r', ' ') for c in COLS}
    row['result'] = res
    row['date'] = row['date'] or datetime.date.today().isoformat()
    with open(path, 'a+', encoding='utf-8', newline='') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.seek(0)
            data = f.read()
            rows = _rows(io.StringIO(data, newline=''))
            key = lambda r: (r['book'].lower(), r['ark'], r['images'], r['result'])
            if any(key(r) == key(row) for r in rows):
                return False
            w = csv.writer(f, delimiter='\t', lineterminator='\n')
            if not data:
                w.writerow(HEAD)
            elif not data.endswith(('\n', '\r')):
                f.write('\n')
            w.writerow([row[c] for c in COLS])
            f.flush()
            return True
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def seen(path, book='', ark='', images=''):
    want = span(images)
    out = []
    for r in read(path):
        if book and book.lower() not in r['book'].lower():
            continue
        if ark and r['ark'] != ark:
            continue
        if want and not overlap(span(r['images']), want) and span(r['images']):
            continue
        out.append(r)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-coverage', description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    a = sub.add_parser('add')
    a.add_argument('--file', required=True)
    for c in COLS:
        a.add_argument('--' + c, default='')
    cv = sub.add_parser('convert', help='rewrite a log from the first column order (date, agent, branch, ...) to the shared one')
    cv.add_argument('--from-file', required=True)
    cv.add_argument('--to-file', required=True)
    s = sub.add_parser('seen')
    s.add_argument('--file', required=True)
    s.add_argument('--book', default='')
    s.add_argument('--ark', default='')
    s.add_argument('--images', default='')
    a2 = ap.parse_args(argv)
    if a2.cmd == 'convert':
        old = ['date', 'agent', 'branch', 'book', 'ark', 'images', 'years', 'place', 'result', 'note']
        n = 0
        try:
            if os.path.exists(a2.to_file) and os.path.samefile(a2.from_file, a2.to_file):
                print('gwt-coverage: --from-file and --to-file are the same file; write to a new file', file=sys.stderr)
                return 2
            with open(a2.from_file, encoding='utf-8', newline='') as f:
                for r in csv.DictReader(f, delimiter='\t'):
                    if all(k in r for k in old[:9]):
                        n += add(a2.to_file, {k: r[k] for k in COLS})
        except (OSError, ValueError, csv.Error) as err:
            print(f'gwt-coverage: {err}', file=sys.stderr)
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
        except (OSError, csv.Error) as stop:  # a log that cannot be read: nothing was compared and nothing added
            print(f'gwt-coverage: {a2.file}: {stop}', file=sys.stderr)
            return 2
        print('added' if wrote else 'already logged')
        return 0
    try:
        rows = seen(a2.file, a2.book, a2.ark, a2.images)
    except (OSError, ValueError, csv.Error) as e:  # exit 1 means "not covered": a log that cannot be read is not that
        print(f'gwt-coverage: {e}', file=sys.stderr)
        return 2
    for r in rows:
        print('\t'.join(r[c] for c in COLS))
    return 0 if rows else 1


__all__ = sorted({k for k in globals() if not k.startswith('_')} | set(_LAZY_PUBLIC))


if __name__ == '__main__':
    sys.exit(main())
