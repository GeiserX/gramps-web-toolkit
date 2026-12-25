"""gwt-dispensas: find the dispensations and kinship impediments written in a sheet of transcribed acts, offline.

A marriage act that says the couple were related ("dispensa de consanguinidad en tercer grado", "con dispensa de
segundo con tercero") names a shared ancestor the tree may not have yet: the degree says how far up to look. This
scans every text cell of a TSV (marriage sheet, transcription notes) for those words and lists the rows that
carry them, with the kind, the degree and the snippet. It reads the sheet and nothing else: no tree, no network.

    gwt-dispensas --rows acts.tsv [--json]

The TSV has a header. Any column can hold the text; the columns groom/novio, bride/novia, child/hijo, date/fecha,
book/libro, image/imagen and ark, when present, say which act it is. Kinds: consanguinity, affinity,
dispensation, impediment (spiritual kinship counts as affinity), banns (a dispensation from the banns, which is
not kinship). Degrees: first to fifth, written as words, as
"2o", "2.o" or "2\u00ba", alone or as a pair ("tercero con cuarto"). Standard library only. Exit 1 when it lists a
row, 0 when none, 2 on bad input.
"""
import argparse, csv, functools, json, os, re, sys, unicodedata

from gwt_novelty_common import fold

_core = os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', 'core')
if os.path.isdir(_core) and _core not in sys.path:
    sys.path.insert(0, _core)
from gwt_core.rules import load_locale

_LOCS = ('es', 'fr')
_BANNS_LOCS = ('es', 'fr', 'en')


def _req(code, key):
    words = load_locale(code)['novelty'][key]
    if not words:
        raise ValueError(f'locale {code!r} has empty novelty.{key}')
    return words


def _words(key, codes=_LOCS, *, required=None):
    req = set(codes if required is None else required)
    # Every caller names at least one required language, and _req raises on an empty one.
    return [fold(w) for code in codes for w in (_req(code, key) if code in req else load_locale(code)['novelty'][key])]


def _alt(words, whole=False):
    ordered = sorted(set(words), key=lambda w: (-len(w), w))
    if not ordered:
        raise ValueError('empty word list for regex alternation')
    return '|'.join((r'\b' + re.escape(w) + r'\b') if whole else re.escape(w) for w in ordered)


def _elided_alt(words):
    elided = sorted(set(words), key=lambda w: (-len(w), w))
    if not elided:
        raise ValueError('empty word list for regex alternation')
    return '|'.join(re.escape(w.replace('\u2019', "'")).replace("'", r"[’\x27]") for w in elided)


def _col_aliases(key, codes=('en', 'es', 'fr')):
    out = [fold(alias) for code in codes for col, alias in _req(code, 'columns') if col == key]
    if not out:
        raise ValueError(f'no column aliases for {key!r} in {codes}')
    return tuple(out)


ID_COLUMNS = ('groom', 'bride', 'child', 'date', 'book', 'image', 'ark')


@functools.lru_cache(maxsize=8)
def _build_tables(_loader):
    affinity_words = _words('affinity')
    consang_parts = []
    for w in _words('consanguinity'):
        ex = [p[len(w):] for p in affinity_words if p.startswith(w + ' ')]
        consang_parts.append(re.escape(w) + ('(?!' + '|'.join(re.escape(s) for s in ex) + ')' if ex else ''))
    for w in _words('consanguinity_exact', _LOCS, required=('fr',)):
        consang_parts.append(r'\b' + re.escape(w) + r'\b')

    KINDS = (('consanguinity', re.compile('|'.join(consang_parts))),
             ('affinity', re.compile(_alt(affinity_words))),
             ('dispensation', re.compile(_alt(_words('dispensation')))),
             ('impediment', re.compile(_alt(_words('impediment')))))
    BANNS = re.compile('|'.join([_alt(_words('banns', _BANNS_LOCS, required=('es', 'fr'))),
                                 _alt(_words('banns_exact', _BANNS_LOCS, required=('fr', 'en')), whole=True)]))
    ORDINALS = {fold(w): n for code in _LOCS for n, group in enumerate(_req(code, 'ordinals'), 1) for w in group}
    ORD = (r'\b(' + _alt(ORDINALS)
           + r'|(?<!\d)[1-5](?:\.?o\b|\u00ba|\.?e\b|\.?eme\b|er\b))(?!\w)')
    link_words = _alt(_words('link'))
    LINK = r'(?:\s+(?:' + link_words + r')\s+' + ORD + r')?'
    # A day or a month after the ordinal, or after the ordinal it is paired with, is no degree. The check sits right
    # after the first ordinal so that a rejected pair cannot fall back to its first ordinal alone.
    # Month names and their abbreviations (`ene.`, `sept.`, `7bre`) come from the Spanish and French locale tables.
    MONTH_WORDS = sorted({fold(w) for code in ('es', 'fr') for words in load_locale(code)['months'].values() for w in words})
    MONTH = '(?:' + '|'.join(re.escape(w) for w in MONTH_WORDS) + ')'
    DATE_PAIR = r'(?:\s+(?:' + link_words + r')\s+(?:' + ORD.replace('(', '(?:', 1) + r'|[0-9]{1,2}\b))?'
    elided_preps = _elided_alt(_words('date_preps_elided', _LOCS, required=('fr',)))
    DATE_SUFFIX = (r'\s+(?:' + _alt(_words('date_units')) + r'|(?:(?:' + _alt(_words('date_preps'))
                   + r')\s+|' + elided_preps + r')?' + MONTH + r')\b')
    NOT_DAY = '(?!' + DATE_PAIR + DATE_SUFFIX + ')'
    degree_words = _alt(_words('degree'))
    degree_context = _alt([fold(_req(code, 'degree')[0]) for code in _LOCS])
    AFTER = re.compile(ORD + LINK + r'\s+(?:' + degree_words + r')\b')
    LEAD = re.compile(r'(?:' + _alt(_words('lead_words')) + r')\s+(?:(?:' + _alt(_words('lead_preps')) + r')\s+)*' + ORD + NOT_DAY + LINK)
    CONTEXT = re.compile('|'.join([degree_context] + [rx.pattern for _, rx in KINDS] + [BANNS.pattern]))
    ALIASES = {k: _col_aliases(k) for k in ID_COLUMNS}
    return {
        'KINDS': KINDS, 'BANNS': BANNS, 'ORDINALS': ORDINALS, 'ORD': ORD, 'LINK': LINK,
        'MONTH_WORDS': MONTH_WORDS, 'MONTH': MONTH, 'DATE_PAIR': DATE_PAIR, 'DATE_SUFFIX': DATE_SUFFIX,
        'NOT_DAY': NOT_DAY, 'AFTER': AFTER, 'LEAD': LEAD, 'CONTEXT': CONTEXT, 'ALIASES': ALIASES,
    }


def _tables():
    return _build_tables(load_locale)


_LAZY_ATTRS = (
    'KINDS', 'BANNS', 'ORDINALS', 'ORD', 'LINK', 'MONTH_WORDS', 'MONTH',
    'DATE_PAIR', 'DATE_SUFFIX', 'NOT_DAY', 'AFTER', 'LEAD', 'CONTEXT', 'ALIASES',
)


def __getattr__(name):
    if name in _LAZY_ATTRS:
        return _tables()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(_LAZY_ATTRS))


def kinds_in(folded):
    """The kinds named in a folded cell. A dispensation from banns (amonestaciones, proclamas) is `banns`."""
    t = _tables()
    KINDS, BANNS = t['KINDS'], t['BANNS']
    found = [name for name, rx in KINDS if rx.search(folded)]
    if BANNS.search(folded):
        found = [k for k in found if k != 'dispensation'] + ['banns']
    return found


def number(word):
    ORDINALS = _tables()['ORDINALS']
    key = re.sub(r'[^0-9a-z]', '', word)
    return int(key[0]) if key[:1].isdigit() else ORDINALS.get(key)


def degrees_in(folded):
    """The degrees written as an ordinal (or a pair) next to "grado"/"degre", or right after a kinship word:
    a list of (a, b) pairs, b None when one degree is named. Other ordinals (a day, "primo segundo") are not read."""
    t = _tables()
    AFTER, LEAD = t['AFTER'], t['LEAD']
    out = []
    for rx in (AFTER, LEAD):
        for m in rx.finditer(folded):
            first = number(m.group(1))
            if first:
                out.append((first, number(m.group(2)) if m.group(2) else None))
    return sorted(set(out), key=lambda d: (d[0], d[1] or 0))


def snippet(text, width=80):
    """About `width` characters of the text as written, from a little before the first kinship word. The search
    runs on the folded text, and each folded character keeps the position it came from, so a decomposed accent
    or a ligature cannot shift the window."""
    CONTEXT = _tables()['CONTEXT']
    shown = ' '.join(text.split())
    folded, where = [], []
    for i, ch in enumerate(shown):
        part = ''.join(c for c in unicodedata.normalize('NFKD', ch) if not unicodedata.combining(c)).lower()
        folded.append(part)
        where += [i] * len(part)
    m = CONTEXT.search(''.join(folded))
    start = max(0, (where[m.start()] if m else 0) - 20)
    end = min(len(shown), start + width)
    # Keep an accent with its base letter without exceeding the excerpt width.
    while start < end and unicodedata.combining(shown[start]):
        start += 1
    while start < end < len(shown) and unicodedata.combining(shown[end]):
        end -= 1
    return shown[start:end]


def read_rows(path):
    """(header, rows) of the rows file. A table the csv module cannot read (a cell over its size limit) is
    refused like any other bad file."""
    try:
        return _read_rows(path)
    except csv.Error as e:
        raise ValueError(f'{path}: {e}') from None


def _read_rows(path):
    with open(path, encoding='utf-8', newline='') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
        rd = csv.DictReader(f, delimiter='\t')
        if not rd.fieldnames:
            raise ValueError(f'{path}: empty file')
        rows = list(rd)
    if not rows:
        raise ValueError(f'{path}: a header but no rows')
    return rd.fieldnames, rows


def identify(fields, row):
    ALIASES = _tables()['ALIASES']
    out = {}
    for col in fields:
        for canon, names in ALIASES.items():
            if fold(col) in names and row.get(col):
                out[canon] = row[col].strip()
    return out


def scan(fields, rows):
    """One entry per row whose text cells name a dispensation or a kinship impediment."""
    out = []
    for n, row in enumerate(rows, 2):
        found, degrees, texts = set(), [], []
        for col in fields:
            cell = row.get(col) or ''
            folded = fold(cell)
            hit = kinds_in(folded)
            if hit:
                found.update(hit)
                degrees += degrees_in(folded)
                texts.append(snippet(cell))
        if found:
            out.append(dict(line=n, kinds=sorted(found), degrees=sorted(set(degrees), key=lambda d: (d[0], d[1] or 0)),
                            snippet=' | '.join(texts), **identify(fields, row)))
    return out


def label(degree):
    return f'{degree[0]}-{degree[1]}' if degree[1] else str(degree[0])


def line(item):
    who = ' x '.join(x for x in (item.get('groom'), item.get('bride')) if x) or item.get('child', '')
    where = ' '.join(x for x in (item.get('book'), item.get('image')) if x)
    return '\t'.join((str(item['line']), who, item.get('date', ''), where, ','.join(item['kinds']),
                      ','.join(label(d) for d in item['degrees']), item['snippet']))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-dispensas', description=__doc__.split('\n\n')[0])
    ap.add_argument('--rows', required=True)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    try:
        fields, rows = read_rows(a.rows)
    except (OSError, ValueError) as e:
        print(f'gwt-dispensas: {e}', file=sys.stderr)
        return 2
    got = scan(fields, rows)
    if a.json:
        print(json.dumps(got, ensure_ascii=False, indent=1))
    else:
        for item in got:
            print(line(item))
    return 1 if got else 0


__all__ = sorted({k for k in globals() if not k.startswith('_')} | set(_LAZY_ATTRS))


if __name__ == '__main__':
    sys.exit(main())
