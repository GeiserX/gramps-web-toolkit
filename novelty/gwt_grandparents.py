"""gwt-grandparents: from the baptisms of grandchildren, the marriages of the grandparents to look for, read offline.

A baptism row that names the parents also names, in many books, the grandparents: the paternal grandparents
(of the father) and the maternal grandparents (of the mother). Each grandparent couple married before their child
was born, so the earliest grandchild baptism gives the latest year to look for that marriage. This reads a TSV of
baptism rows and lists each couple of grandparents once, with the grandchildren that name them and a window of
years to search. It never touches the tree or the network; `gwt-novelty` says whether a couple is already known.

    gwt-grandparents --rows acts.tsv [--span 45] [--min-parent-age 15] [--json]

The rows are the same TSV as `gwt-sponsors` (child, father, mother, date, book, image, ark) with up to four more
columns: paternal_grandfather (abuelo paterno), paternal_grandmother (abuela paterna), maternal_grandfather
(abuelo materno), maternal_grandmother (abuela materna). Standard library only. Exit 1 when it lists a couple,
0 when none, 2 on bad input.
"""
import argparse, json, sys

import gwt_sponsors as S
from gwt_clues import fold

SIDES = (('paternal', 'pgf', 'pgm', 'father'), ('maternal', 'mgf', 'mgm', 'mother'))


def couples(rows):
    """Grandparent couples keyed folded on the clean names, each with the grandchildren that name it."""
    groups = {}
    for r in rows:
        for side, gf_col, gm_col, parent_col in SIDES:
            gf, _ = S.split_doubt(r[gf_col])
            gm, _ = S.split_doubt(r[gm_col])
            if not gf and not gm:
                continue
            g = groups.setdefault((fold(gf), fold(gm)), dict(grandfather=gf, grandmother=gm, grandchildren=[]))
            g['grandfather'] = g['grandfather'] or gf
            g['grandmother'] = g['grandmother'] or gm
            g['grandchildren'].append(dict(S.appear(r), side=side, parent=S.split_doubt(r[parent_col])[0]))
    return groups


def window(group, span, min_parent_age):
    """(first, last) years to search for the marriage: it is before the earliest grandchild minus the youngest age
    a parent can have, and `span` years before that. None when no grandchild has a year."""
    years = [c['year'] for c in group['grandchildren'] if c['year']]
    if not years:
        return None
    last = min(years) - min_parent_age
    return last - span, last


def rank(group):
    """Both names first, then the most grandchildren."""
    both = bool(group['grandfather'] and group['grandmother'])
    return (not both, -len(group['grandchildren']), fold(group['grandfather'] + group['grandmother']))


def listing(rows, span, min_parent_age):
    out = []
    for g in sorted(couples(rows).values(), key=rank):
        win = window(g, span, min_parent_age)
        out.append(dict(grandfather=g['grandfather'], grandmother=g['grandmother'],
                        partial=not (g['grandfather'] and g['grandmother']),
                        window=list(win) if win else None, grandchildren=g['grandchildren']))
    return out


def line(item):
    names = ' x '.join(n for n in (item['grandfather'], item['grandmother']) if n)
    win = f"{item['window'][0]}-{item['window'][1]}" if item['window'] else 'no year'
    kids = '; '.join(f"{c['child']} ({c['side']}, via {c['parent']}, {c['year'] or c['date']})" for c in item['grandchildren'])
    return '\t'.join((str(len(item['grandchildren'])), names, win, 'one name only' if item['partial'] else '', kids))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-grandparents', description=__doc__.split('\n\n')[0])
    ap.add_argument('--rows', required=True)
    ap.add_argument('--span', type=int, default=45, help='years before the latest year to start the window')
    ap.add_argument('--min-parent-age', type=int, default=15, help='youngest age a parent has a child')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    try:
        rows = S.read_rows(a.rows)
    except (OSError, ValueError) as e:
        print(f'gwt-grandparents: {e}', file=sys.stderr)
        return 2
    got = listing(rows, a.span, a.min_parent_age)
    if a.json:
        print(json.dumps(got, ensure_ascii=False, indent=1))
    else:
        for item in got:
            print(line(item))
    return 1 if got else 0


if __name__ == '__main__':
    sys.exit(main())
