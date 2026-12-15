"""gwt-grandparents: from the baptisms of grandchildren, the marriages of the grandparents to look for, read offline.

A baptism row that names the parents also names, in many books, the grandparents: the paternal grandparents
(of the father) and the maternal grandparents (of the mother). This reads a TSV of baptism rows and groups the
names as search leads, without asserting that identical names denote identical people. Each group gives the
appearances and a tentative window of
years to search. It never touches the tree or the network; `gwt-novelty` says whether a couple is already known.

    gwt-grandparents --rows acts.tsv [--span 45] [--min-parent-age 15] [--json | --with-origins]

The rows are the same TSV as `gwt-sponsors` (child, father, mother, date, book, image, ark) with up to four more
columns: paternal_grandfather (abuelo paterno), paternal_grandmother (abuela paterna), maternal_grandfather
(abuelo materno), maternal_grandmother (abuela materna). Four optional columns keep the literal origin of each
grandparent as the act states it (paternal_grandfather_origin and so on): the origin travels with each appearance,
different declared origins are flagged, and a missing one stays unknown, never filled from another act or from the
parish of the baptism. A name read as doubtful (`Juan Roda?`, `T_var`) groups under its clean form, and the
appearance keeps the doubt (grandfather_doubtful, grandmother_doubtful in --json and --with-origins). The search window is a heuristic to start looking, never a documentary bound. Standard
library only. Exit 1 when it lists a couple, 0 when none, 2 on bad input.
"""
import argparse, json, sys

import gwt_sponsors as S
from gwt_novelty_common import fold

SIDES = (('paternal', 'pgf', 'pgm', 'father'), ('maternal', 'mgf', 'mgm', 'mother'))


def couples(rows):
    """Grandparent couples keyed folded on the clean names, each with the grandchildren that name it."""
    groups = {}
    for r in rows:
        for side, gf_col, gm_col, parent_col in SIDES:
            gf, gf_doubt = S.split_doubt(r[gf_col])
            gm, gm_doubt = S.split_doubt(r[gm_col])
            if not gf and not gm:
                continue
            g = groups.setdefault((fold(gf), fold(gm)), dict(grandfather=gf, grandmother=gm, grandchildren=[]))
            g['grandfather'] = g['grandfather'] or gf
            g['grandmother'] = g['grandmother'] or gm
            g['grandchildren'].append(dict(S.appear(r), side=side, parent=S.split_doubt(r[parent_col])[0],
                                           grandfather_origin=r[gf_col + '_origin'], grandmother_origin=r[gm_col + '_origin'],
                                           grandfather_doubtful=gf_doubt, grandmother_doubtful=gm_doubt))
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


def origins(group):
    """The distinct literal origins declared for each grandparent across the appearances, in order."""
    out = {}
    for slot in ('grandfather', 'grandmother'):
        vals = []
        for c in group['grandchildren']:
            v = c.get(slot + '_origin') or ''
            if v and v not in vals:
                vals.append(v)
        out[slot] = vals
    return out


def listing(rows, span, min_parent_age):
    out = []
    for g in sorted(couples(rows).values(), key=rank):
        win = window(g, span, min_parent_age)
        org = origins(g)
        out.append(dict(grandfather=g['grandfather'], grandmother=g['grandmother'],
                        group_basis='names-only', partial=not (g['grandfather'] and g['grandmother']),
                        window=list(win) if win else None, window_heuristic=True,
                        origins=org, origins_differ=any(len(v) > 1 for v in org.values()),
                        grandchildren=g['grandchildren']))
    return out


def text_columns(item, heuristic=False):
    names = ' x '.join(n for n in (item['grandfather'], item['grandmother']) if n)
    win = f"{item['window'][0]}-{item['window'][1]}" if item['window'] else 'no year'
    if heuristic and item['window']:
        win = 'heuristic ' + win
    kids = '; '.join(f"{c['child']} ({c['side']}, via {c['parent']}, {c['year'] or c['date']})" for c in item['grandchildren'])
    return str(len(item['grandchildren'])), names, win, 'one name only' if item['partial'] else '', kids


def line(item):
    return '\t'.join(text_columns(item))


def origin_line(item):
    """One physical TSV line; the last field is JSON, and legacy fields escape separators in this mode."""
    def escape(value):
        return value.replace('\\', '\\\\').replace('\t', '\\t').replace('\r', '\\r').replace('\n', '\\n')
    evidence = dict(group_basis=item['group_basis'], origins_differ=item['origins_differ'], origins=item['origins'],
                    appearances=[{k: c[k] for k in ('child', 'side', 'parent', 'grandfather_origin', 'grandmother_origin',
                                                            'grandfather_doubtful', 'grandmother_doubtful')}
                                 for c in item['grandchildren']])
    return '\t'.join((*map(escape, text_columns(item, heuristic=True)), json.dumps(evidence, ensure_ascii=True)))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-grandparents', description=__doc__.split('\n\n')[0])
    ap.add_argument('--rows', required=True)
    ap.add_argument('--span', type=int, default=45, help='years before the latest year to start the window')
    ap.add_argument('--min-parent-age', type=int, default=15, help='youngest age a parent has a child')
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument('--json', action='store_true')
    mode.add_argument('--with-origins', action='store_true', help='extended TSV with origin evidence in a JSON column')
    a = ap.parse_args(argv)
    if a.span < 0:
        print('gwt-grandparents: --span is 0 or more', file=sys.stderr)
        return 2
    if a.min_parent_age < 0:
        print('gwt-grandparents: --min-parent-age is 0 or more', file=sys.stderr)
        return 2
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
            print(origin_line(item) if a.with_origins else line(item))
    return 1 if got else 0


if __name__ == '__main__':
    sys.exit(main())
