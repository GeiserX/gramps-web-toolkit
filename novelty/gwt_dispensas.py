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
import argparse, csv, json, os, re, sys, unicodedata

from gwt_clues import fold

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', 'core'))
from gwt_core.rules import load_locale

KINDS = (('consanguinity', re.compile(r'consanguinidad|consanguineo|consanguinite|parentesco(?! espiritual)|\bparente\b')),
         ('affinity', re.compile(r'afinidad|affinite|parentesco espiritual')),
         ('dispensation', re.compile(r'dispensa|dispense')),
         ('impediment', re.compile(r'impedimento|empechement')))
BANNS = re.compile(r'amonestacion|proclama|\bbanns?\b|\bbans\b|publications?')
ORDINALS = {'primer': 1, 'primero': 1, 'segundo': 2, 'tercer': 3, 'tercero': 3, 'cuarto': 4, 'quinto': 5,
            'premier': 1, 'premiere': 1, 'second': 2, 'seconde': 2, 'deuxieme': 2, 'troisieme': 3, 'quatrieme': 4,
            'cinquieme': 5}
ORD = (r'\b(primer[o]?|segundo|tercer[o]?|cuarto|quinto|premier|premiere|seconde?|deuxieme|troisieme|quatrieme|cinquieme'
       r'|(?<!\d)[1-5](?:\.?o\b|\u00ba|\.?e\b|\.?eme\b|er\b))(?!\w)')
LINK = r'(?:\s+(?:con|y|et|avec)\s+' + ORD + r')?'
# A day or a month after the ordinal, or after the ordinal it is paired with, is no degree. The check sits right
# after the first ordinal so that a rejected pair cannot fall back to its first ordinal alone.
# Month names and their abbreviations (`ene.`, `sept.`, `7bre`) come from the Spanish and French locale tables.
MONTH_WORDS = sorted({fold(w) for code in ('es', 'fr') for words in load_locale(code)['months'].values() for w in words})
MONTH = '(?:' + '|'.join(re.escape(w) for w in MONTH_WORDS) + ')'
DATE_PAIR = r'(?:\s+(?:con|y|et|avec)\s+(?:' + ORD.replace('(', '(?:', 1) + r'|[0-9]{1,2}\b))?'
DATE_SUFFIX = r'\s+(?:dia|jour|mes|mois|(?:(?:de|del|du)\s+|d[’\x27])?' + MONTH + r')\b'
NOT_DAY = '(?!' + DATE_PAIR + DATE_SUFFIX + ')'
AFTER = re.compile(ORD + LINK + r'\s+(?:grados?|degres?)\b')
LEAD = re.compile(r'(?:dispensa|dispense|consanguinidad|consanguinite|afinidad|affinite|parentesco|parente|impedimento|empechement)'
                  r'\s+(?:(?:de|en|del|au|du|de la)\s+)*' + ORD + NOT_DAY + LINK)
CONTEXT = re.compile('|'.join([r'grado|degre'] + [rx.pattern for _, rx in KINDS] + [BANNS.pattern]))
ID_COLUMNS = ('groom', 'bride', 'child', 'date', 'book', 'image', 'ark')
ALIASES = {'groom': ('groom', 'novio'), 'bride': ('bride', 'novia'), 'child': ('child', 'hijo', 'hija', 'nombre'),
           'date': ('date', 'fecha'), 'book': ('book', 'libro'), 'image': ('image', 'imagen', 'vue'), 'ark': ('ark',)}


def kinds_in(folded):
    """The kinds named in a folded cell. A dispensation from banns (amonestaciones, proclamas) is `banns`."""
    found = [name for name, rx in KINDS if rx.search(folded)]
    if BANNS.search(folded):
        found = [k for k in found if k != 'dispensation'] + ['banns']
    return found


def number(word):
    key = re.sub(r'[^0-9a-z]', '', word)
    return int(key[0]) if key[:1].isdigit() else ORDINALS.get(key)


def degrees_in(folded):
    """The degrees written as an ordinal (or a pair) next to "grado"/"degre", or right after a kinship word:
    a list of (a, b) pairs, b None when one degree is named. Other ordinals (a day, "primo segundo") are not read."""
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
    with open(path, encoding='utf-8', newline='') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
        rd = csv.DictReader(f, delimiter='\t')
        if not rd.fieldnames:
            raise ValueError(f'{path}: empty file')
        rows = list(rd)
    if not rows:
        raise ValueError(f'{path}: a header but no rows')
    return rd.fieldnames, rows


def identify(fields, row):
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


if __name__ == '__main__':
    sys.exit(main())
