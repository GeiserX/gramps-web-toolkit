"""gwt-deaths: bound the death year of parents from the marriages of their children, read offline.

A marriage act names the parents of the groom and of the bride and says "difunto" or "difunta" (in French "feu",
"feue", "d\u00e9funt", "d\u00e9c\u00e9d\u00e9") for those who were dead on the wedding day. So a parent marked dead died before that
date, and a parent named without the mark was most likely alive on it (a scribe can leave the mark out). Across the
weddings of one couple's children this gives each parent a window: named without the mark at the latest wedding,
dead by the earliest wedding where marked. No burial has to be read.
It never touches the tree or the network.

    gwt-deaths --rows weddings.tsv [--json]

The rows are a TSV with a header and the columns groom (novio), bride (novia), groom_father (padre del novio),
groom_mother, bride_father, bride_mother, date (fecha), and optionally book, image, ark. A parent written with
"difunto", "difunta", "finado", "finada", "feu", "feue", "defunt", "defunte", "d\u00e9c\u00e9d\u00e9", "d\u00e9c\u00e9d\u00e9e" (with or
without accents, plural too), a cross or "(+)" is marked dead; the mark is not part of the name.
Standard library only. Exit 1 when it lists a parent, 0 when none, 2 on bad input.
"""
import argparse, functools, json, os, re, sys, unicodedata

import gwt_sponsors as S
from gwt_novelty_common import fold

_core = os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', 'core')
if os.path.isdir(_core) and _core not in sys.path:
    sys.path.insert(0, _core)
from gwt_core.rules import load_locale


def _accent_rx(word):
    parts = []
    for ch in word:
        base = ''.join(c for c in unicodedata.normalize('NFKD', ch) if not unicodedata.combining(c))
        parts.append(f'[{re.escape(base)}{re.escape(ch)}]' if base != ch else re.escape(ch))
    return ''.join(parts)


def _build_dead(codes=('es', 'fr')):
    words = []
    for code in codes:
        got = load_locale(code)['novelty']['deceased']
        if not got:
            raise ValueError(f'locale {code!r} has empty novelty.deceased')
        words.extend(got)
    if not words:
        raise ValueError(f'empty novelty.deceased for locales {codes}')
    ordered = sorted(set(words), key=lambda w: (-len(w), w))
    return re.compile(r'\b(' + '|'.join(_accent_rx(w) for w in ordered) + r')\b|\(\+\)|\u2020', re.IGNORECASE)


@functools.lru_cache(maxsize=8)
def _cached_dead(_loader, codes=('es', 'fr')):
    return _build_dead(codes)


def _dead():
    return _cached_dead(load_locale)


_LAZY_ATTRS = ('DEAD',)


def __getattr__(name):
    if name == 'DEAD':
        return _dead()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(_LAZY_ATTRS))


SIDES = (('groom', 'groom_father', 'groom_mother'), ('bride', 'bride_father', 'bride_mother'))
ROLES = (('father', 0), ('mother', 1))


def split_dead(text):
    """(name without the mark, True when the text marks the person dead)."""
    DEAD = _dead()
    clean = DEAD.sub(' ', text or '')
    return ' '.join(S.split_doubt(clean)[0].split()), bool(DEAD.search(text or ''))


def parents(rows):
    """{(couple key, role): record}: the couple is the two parents folded, the role father or mother."""
    out = {}
    for r in rows:
        year = S.year_of(r['date'])
        for child_col, *cols in SIDES:
            people = [split_dead(r[c]) for c in cols]
            key = tuple(fold(n) for n, _ in people)
            for (role, i) in ROLES:
                name, dead = people[i]
                if not name or not year:
                    continue
                rec = out.setdefault((key, role), dict(name=name, couple=' x '.join(n for n, _ in people if n),
                                                       evidence=[]))
                rec['evidence'].append(dict(year=year, dead=dead, child=r[child_col], date=r['date'],
                                            book=r['book'], image=r['image']))
    return out


def bounds(rec):
    """(named_without_mark, dead_by) from the evidence: the latest year seen without the mark, the earliest year seen dead."""
    alive = [e['year'] for e in rec['evidence'] if not e['dead']]
    dead = [e['year'] for e in rec['evidence'] if e['dead']]
    return (max(alive) if alive else None, min(dead) if dead else None)


def listing(rows):
    out = []
    for rec in parents(rows).values():
        named_without_mark, dead_by = bounds(rec)
        out.append(dict(name=rec['name'], couple=rec['couple'], named_without_mark=named_without_mark, dead_by=dead_by,
                        conflict=bool(named_without_mark and dead_by and named_without_mark > dead_by), evidence=rec['evidence']))
    out.sort(key=lambda i: (not i['conflict'], i['dead_by'] is None, i['dead_by'] or 0, fold(i['name'])))
    return out


def line(item):
    span = f"named without mark {item['named_without_mark'] or '?'}, dead by {item['dead_by'] or '?'}"
    return '\t'.join((item['name'], item['couple'], span, 'CONFLICT' if item['conflict'] else '',
                      '; '.join(f"{e['child']} ({e['date']}{', dead' if e['dead'] else ''})" for e in item['evidence'])))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-deaths', description=__doc__.split('\n\n')[0])
    ap.add_argument('--rows', required=True)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    try:
        rows = S.read_rows(a.rows)
    except (OSError, ValueError) as e:
        print(f'gwt-deaths: {e}', file=sys.stderr)
        return 2
    got = listing(rows)
    if a.json:
        print(json.dumps(got, ensure_ascii=False, indent=1))
    else:
        for item in got:
            print(line(item))
    return 1 if got else 0


__all__ = sorted({k for k in globals() if not k.startswith('_')} | set(_LAZY_ATTRS))


if __name__ == '__main__':
    sys.exit(main())
