#!/usr/bin/env python3
"""gwt-clues: a running register of clues about a person or a couple, summed over every book.

  gwt-clues add --file F --person "A x B" --kind godfather --book "Sample baptisms 1790-1800" --ark ... --image 69
                --year 1794 --state clue|fact --note "..." --agent NAME
  gwt-clues tally --file F [--threshold 3] [--json]    one line per person: appearances, kinds, alerts
  gwt-clues list  --file F [--person TEXT]             the rows, as the file holds them

A clue is something that points at a person but does not prove who they are (a godfather, a witness). A fact is
read in the act itself. The tally counts each (book, image) once, so reading the same page twice adds nothing, and
alerts when a person reaches the threshold, or when a marriage or a child of the couple turns up.
"""
import argparse, csv, datetime, fcntl, functools, io, json, os, sys

from gwt_novelty_common import fold

_core = os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', 'core')
if os.path.isdir(_core) and _core not in sys.path:
    sys.path.insert(0, _core)
from gwt_core.rules import load_locale

COLS = ['person', 'kind', 'book', 'ark', 'image', 'year', 'state', 'note', 'date', 'agent']
STATES = ('clue', 'fact')


def _req(code, key):
    words = load_locale(code)['novelty'][key]
    if not words:
        raise ValueError(f'locale {code!r} has empty novelty.{key}')
    return words


@functools.lru_cache(maxsize=8)
def _build_alias(_loader):
    return {fold(a): b for code in ('es',) for a, b in _req(code, 'clue_states')}


@functools.lru_cache(maxsize=8)
def _build_marriage(_loader):
    # kinds that mean the couple was found as a couple: worth an alert on their own
    return tuple(fold(w) for code in ('en', 'es') for w in _req(code, 'clue_marriage'))


@functools.lru_cache(maxsize=8)
def _build_child(_loader):
    # kinds that mean the couple has a child; 'baptism-of-child' is an internal key, not a language word
    return tuple(fold(w) for code in ('en', 'es') for w in _req(code, 'clue_child')) + ('baptism-of-child',)


def _alias():
    return _build_alias(load_locale)


def _marriage():
    return _build_marriage(load_locale)


def _child():
    return _build_child(load_locale)


_LAZY_PUBLIC = ('MARRIAGE', 'CHILD')
_LAZY_ATTRS = ('_ALIAS',) + _LAZY_PUBLIC


def __getattr__(name):
    if name == '_ALIAS':
        return _alias()
    if name == 'MARRIAGE':
        return _marriage()
    if name == 'CHILD':
        return _child()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(_LAZY_ATTRS))


def clean(v):
    return str(v or '').replace('\t', ' ').replace('\n', ' ').replace('\r', ' ')


def _rows(f):
    """The log's rows as dicts: comment lines and the header left out, short rows padded."""
    rows = [r for r in csv.reader(f, delimiter='\t') if r and not r[0].startswith('#')]
    if rows and rows[0][0] == COLS[0]:
        rows = rows[1:]
    return [dict(zip(COLS, (r + [''] * len(COLS))[:len(COLS)])) for r in rows]


def read(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8', newline='') as f:
        return _rows(f)


def _key(r):
    return (fold(r['person']), fold(r['kind']), fold(r['book']), r['ark'], r['image'], r['state'])


def add(path, row):
    _ALIAS = _alias()
    state = _ALIAS.get(str(row.get('state', '')).lower(), str(row.get('state', '')).lower())
    if state not in STATES:
        raise ValueError(f'state must be one of {STATES} (or {tuple(_ALIAS)})')
    row = {c: clean(row.get(c)) for c in COLS}
    if not fold(row['person']):
        raise ValueError('a clue needs a person')
    if not row['book'] or not row['image']:
        raise ValueError('a clue needs the book and the image it was read on')
    row['state'] = state
    row['date'] = row['date'] or datetime.date.today().isoformat()
    with open(path, 'a+', encoding='utf-8', newline='') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.seek(0)
            data = f.read()
            if any(_key(r) == _key(row) for r in _rows(io.StringIO(data, newline=''))):
                return False
            w = csv.writer(f, delimiter='\t', lineterminator='\n')
            if not data:
                w.writerow(COLS)
            elif not data.endswith(('\n', '\r')):
                f.write('\n')
            w.writerow([row[c] for c in COLS])
            f.flush()
            return True
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def tally(rows, threshold=3):
    """One entry per person (folded name), in the order first seen."""
    MARRIAGE, CHILD = _marriage(), _child()
    people = {}
    for r in rows:
        p = people.setdefault(fold(r['person']), {'person': r['person'], 'pages': set(), 'kinds': set(),
                                                  'facts': 0, 'books': set()})
        p['pages'].add((fold(r['book']), r['image']))
        p['books'].add(fold(r['book']))
        p['kinds'].add(fold(r['kind']))
        p['facts'] += r['state'] == 'fact'
    out = []
    for p in people.values():
        alerts = []
        if len(p['pages']) >= threshold:
            alerts.append(f'{len(p["pages"])} appearances, threshold {threshold}')
        if p['kinds'] & set(MARRIAGE):
            alerts.append('a marriage turned up')
        if p['kinds'] & set(CHILD):
            alerts.append('a child turned up')
        out.append({'person': p['person'], 'appearances': len(p['pages']), 'books': len(p['books']),
                    'kinds': sorted(k for k in p['kinds'] if k), 'facts': p['facts'], 'alerts': alerts})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-clues', description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    a = sub.add_parser('add')
    a.add_argument('--file', required=True)
    for c in COLS:
        if c != 'date':
            a.add_argument('--' + c, default='')
    a.add_argument('--date', default='')
    t = sub.add_parser('tally')
    t.add_argument('--file', required=True)
    t.add_argument('--threshold', type=int, default=3)
    t.add_argument('--json', action='store_true')
    ls = sub.add_parser('list')
    ls.add_argument('--file', required=True)
    ls.add_argument('--person', default='')
    args = ap.parse_args(argv)
    return {'add': _cmd_add, 'list': _cmd_list, 'tally': _cmd_tally}[args.cmd](args)


def _cmd_add(args):
    try:
        wrote = add(args.file, {c: getattr(args, c, '') for c in COLS})
    except ValueError as e:
        print(f'gwt-clues: {e}', file=sys.stderr)
        return 2
    print('added' if wrote else 'already logged')
    return 0


def _cmd_list(args):
    want = fold(args.person)
    for r in read(args.file):
        if want in fold(r['person']):
            print('\t'.join(r[c] for c in COLS))
    return 0


def _cmd_tally(args):
    if args.threshold < 1:
        print('gwt-clues: the threshold is at least 1', file=sys.stderr)
        return 2
    res = tally(read(args.file), args.threshold)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0
    for p in res:
        print(f'{p["person"]}: {p["appearances"]} appearances in {p["books"]} book(s), {p["facts"]} fact(s); '
              f'{", ".join(p["kinds"]) or "no kind"}' + (f'  ALERT: {"; ".join(p["alerts"])}' if p['alerts'] else ''))
    return 0


__all__ = sorted({k for k in globals() if not k.startswith('_')} | set(_LAZY_PUBLIC))


if __name__ == '__main__':
    sys.exit(main())
