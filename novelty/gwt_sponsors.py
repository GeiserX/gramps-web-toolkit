"""gwt-sponsors: repeated sponsors and sibling groups across the acts of a book, read offline.

A transcription row holds one act: child, father, mother, godfather, godmother, date, book,
image. Read across a whole parish book, two patterns matter:

- a godparent pair that appears again and again (`sponsors`): kin or close neighbours of every
  family they sponsor, worth a search of their own;
- the same parents with several children (`siblings`): a family the tree can take from the
  rows alone, and the year gaps between the children, where a missing sibling or a register
  lacuna may hide.

Standard library only. Run it as `novelty/gwt-sponsors` or `python3 novelty/gwt_sponsors.py`.
It never touches the tree or the network.

    gwt-sponsors sponsors --rows acts.tsv [--min 2] [--json]
    gwt-sponsors siblings --rows acts.tsv [--gap 3] [--min 2] [--json]

The rows file is a TSV with a header. Columns are matched folded (no case, accents or extra
spaces): child/hijo/nombre, father/padre, mother/madre, godfather/padrino, godmother/madrina,
date/fecha, book/libro, image/imagen/vue, ark. Extra columns are fine; a file with no known
column is refused (exit 2). Both subcommands exit 1 when they report a group and 0 when they
report none, so a script can tell "nothing found" apart from "bad input".
"""
import argparse, csv, json, re, sys

from gwt_clues import fold

COLUMNS = {
    'child': ('child', 'hijo', 'hija', 'nombre'),
    'father': ('father', 'padre'),
    'mother': ('mother', 'madre'),
    'godfather': ('godfather', 'padrino'),
    'godmother': ('godmother', 'madrina'),
    'date': ('date', 'fecha'),
    'book': ('book', 'libro'),
    'image': ('image', 'imagen', 'vue'),
    'ark': ('ark',),
    'pgf': ('paternal_grandfather', 'abuelo paterno', 'abuelo_paterno'),
    'pgm': ('paternal_grandmother', 'abuela paterna', 'abuela_paterna'),
    'mgf': ('maternal_grandfather', 'abuelo materno', 'abuelo_materno'),
    'mgm': ('maternal_grandmother', 'abuela materna', 'abuela_materna'),
    'pgf_origin': ('paternal_grandfather_origin', 'origen abuelo paterno', 'origen_abuelo_paterno'),
    'pgm_origin': ('paternal_grandmother_origin', 'origen abuela paterna', 'origen_abuela_paterna'),
    'mgf_origin': ('maternal_grandfather_origin', 'origen abuelo materno', 'origen_abuelo_materno'),
    'mgm_origin': ('maternal_grandmother_origin', 'origen abuela materna', 'origen_abuela_materna'),
    'groom': ('groom', 'novio'),
    'bride': ('bride', 'novia'),
    'groom_father': ('groom_father', 'padre del novio', 'padre_novio'),
    'groom_mother': ('groom_mother', 'madre del novio', 'madre_novio'),
    'bride_father': ('bride_father', 'padre de la novia', 'padre_novia'),
    'bride_mother': ('bride_mother', 'madre de la novia', 'madre_novia'),
}
YEAR = re.compile(r'\b(1[5-9]\d\d|20\d\d)\b')
DOUBT_TAIL = re.compile(r'\s*(\([^)]*\)|\?)\s*$')


def split_doubt(name):
    """(clean, doubtful): a trailing (note) or ?, or an unreadable letter _, marks a doubtful
    reading. The mark is not part of the name for grouping; an unreadable letter stays in the
    key (T_var is not Zorvalo)."""
    doubtful = False
    n = (name or '').strip()
    while True:
        m = DOUBT_TAIL.search(n)
        if not m:
            break
        doubtful = True
        n = n[:m.start()].strip()
    if '_' in n:
        doubtful = True
    return n, doubtful


def _note_doubt(g, original, doubtful):
    if doubtful and original and original not in g['doubt']:
        g['doubt'].append(original)


def year_of(text):
    """The first plausible year (1500-2099) in a date text, or None."""
    m = YEAR.search(text or '')
    return int(m.group(1)) if m else None


def read_rows(path):
    """The rows file as canonical dicts. A header with no known column is refused."""
    with open(path, encoding='utf-8-sig', newline='') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
        rd = csv.DictReader(f, delimiter='\t', strict=True)
        if not rd.fieldnames:
            raise ValueError(f'{path}: empty file')
        mapping = {}
        for col in rd.fieldnames:
            fc = fold(col)
            for canon, aliases in COLUMNS.items():
                if fc in aliases:
                    mapping[col] = canon
                    break
        for col in rd.fieldnames:
            if col not in mapping:
                print(f'gwt-sponsors: {path}: column {col!r} is not recognised and is ignored', file=sys.stderr)
        if not mapping:
            raise ValueError(f'{path}: no known column (child/hijo, father/padre, mother/madre, '
                             'godfather/padrino, godmother/madrina, date/fecha, book/libro, image/imagen)')
        rows = []
        for raw in rd:
            row = {canon: '' for canon in COLUMNS}
            for col, canon in mapping.items():
                value = raw.get(col)
                if value:
                    row[canon] = (value if value.strip() else '') if canon.endswith('_origin') else value.strip()
            rows.append(row)
    if not rows:
        raise ValueError(f'{path}: a header but no rows')
    return rows


def appear(row):
    return {'child': row['child'], 'date': row['date'], 'year': year_of(row['date']),
            'book': row['book'], 'image': row['image'], 'ark': row['ark']}


def sponsors(rows):
    """Sponsor pairs (a single sponsor is a pair with an empty half), keyed folded on the clean
    name. `doubt` lists the marked originals the group absorbed."""
    groups = {}
    for r in rows:
        gf, gd = split_doubt(r['godfather'])
        gm, md = split_doubt(r['godmother'])
        if not gf and not gm:
            continue
        key = (fold(gf), fold(gm))
        g = groups.setdefault(key, {'godfather': '', 'godmother': '', 'acts': [], 'doubt': []})
        if gf and not g['godfather']:
            g['godfather'] = gf
        if gm and not g['godmother']:
            g['godmother'] = gm
        _note_doubt(g, r['godfather'], gd)
        _note_doubt(g, r['godmother'], md)
        g['acts'].append(appear(r))
    return groups


def siblings(rows):
    """Groups of children with the same two parents, keyed folded on the clean name, oldest
    first. `doubt` lists the marked originals the group absorbed."""
    groups = {}
    for r in rows:
        if not r['child']:
            continue
        fa, fd = split_doubt(r['father'])
        mo, md = split_doubt(r['mother'])
        f_, m_ = fold(fa), fold(mo)
        if not f_ and not m_:
            continue
        key = (f_, m_)
        g = groups.setdefault(key, {'father': '', 'mother': '', 'children': [], 'doubt': []})
        if fa and not g['father']:
            g['father'] = fa
        if mo and not g['mother']:
            g['mother'] = mo
        _note_doubt(g, r['father'], fd)
        _note_doubt(g, r['mother'], md)
        g['children'].append(appear(r))
    for g in groups.values():
        g['children'].sort(key=lambda a: (a['year'] is None, a['year'] or 0, a['child']))
    return groups


def year_gaps(children, gap):
    """(older, newer, years) for consecutive dated children at least `gap` years apart."""
    dated = [c for c in children if c['year']]
    out = []
    for a, b in zip(dated, dated[1:]):
        if b['year'] - a['year'] >= gap:
            out.append((a, b, b['year'] - a['year']))
    return out


def _names(*parts):
    return ' x '.join(p for p in parts if p)


def _fmt_act(a):
    where = ' '.join(x for x in (a['book'], a['image']) if x)
    tail = '; '.join(x for x in (a['date'], where) if x)
    return f"{a['child']} ({tail})" if a['child'] else f"({tail})"


def _cmd_sponsors(a, rows):
    got = [g for g in sponsors(rows).values() if len(g['acts']) >= a.min_count]
    got.sort(key=lambda g: (-len(g['acts']), fold(_names(g['godfather'], g['godmother']))))
    if a.json:
        print(json.dumps([dict(g, count=len(g['acts'])) for g in got], ensure_ascii=False, indent=1))
    else:
        for g in got:
            acts = '; '.join(_fmt_act(x) for x in g['acts'])
            print('\t'.join((str(len(g['acts'])), _names(g['godfather'], g['godmother']), acts,
                              '; '.join(g['doubt']))))
    return 1 if got else 0


def _cmd_siblings(a, rows):
    got = [g for g in siblings(rows).values() if len(g['children']) >= a.min_count]
    got.sort(key=lambda g: (-len(g['children']), fold(_names(g['father'], g['mother']))))
    if a.json:
        out = [dict(g, gaps=[{'between': (x['child'], y['child']), 'years': n}
                             for x, y, n in year_gaps(g['children'], a.gap)]) for g in got]
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        for g in got:
            children = '; '.join(_fmt_act(c) for c in g['children'])
            gaps = '; '.join(f"GAP {n} years between {x['child']} ({x['year']}) and {y['child']} ({y['year']})"
                             for x, y, n in year_gaps(g['children'], a.gap))
            print('\t'.join((str(len(g['children'])), _names(g['father'], g['mother']), children, gaps,
                              '; '.join(g['doubt']))))
    return 1 if got else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-sponsors', description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('sponsors')
    s.add_argument('--rows', required=True)
    s.add_argument('--min', dest='min_count', type=int, default=2)
    s.add_argument('--json', action='store_true')
    b = sub.add_parser('siblings')
    b.add_argument('--rows', required=True)
    b.add_argument('--gap', type=int, default=3)
    b.add_argument('--min', dest='min_count', type=int, default=2)
    b.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    try:
        rows = read_rows(a.rows)
    except (OSError, ValueError, csv.Error) as e:
        print(f'gwt-sponsors: {e}', file=sys.stderr)
        return 2
    return _cmd_siblings(a, rows) if a.cmd == 'siblings' else _cmd_sponsors(a, rows)


if __name__ == '__main__':
    sys.exit(main())
