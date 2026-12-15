"""gwt-contradict: where two baptism readings disagree about the same grandparent, and the images to read again.

Brothers and sisters are baptised in different books, by different priests, read by different people. Each act
names the grandparents of the child: the father's parents and the mother's parents. When the acts of the same
father (or mother) name a grandfather or grandmother with names that differ, one reading is wrong, or there are
two people. This reads the same TSV as `gwt-grandparents` (child, father, mother, date, book, image, ark and the
four grandparent columns) and, for each parent that appears in more than one act, compares what every act says
about each grandparent. A pair of readings that differ in one word is the likely misreading (Zorvalo / Zorbalo, a
different second given name); a pair that differs in more words may be another person. For each disagreement it
prints the readings, the words that differ and the images to read again, once each.

    gwt-contradict --rows acts.tsv [--json]

Offline, standard library only, it touches neither the tree nor the network. Names are compared without accents,
case or doubt marks (a trailing ? or note); a doubtful reading is listed as doubtful. Exit 1 when it lists a
disagreement, 0 when none, 2 on bad input.
"""
import argparse, json, sys

import gwt_sponsors as S
from gwt_novelty_common import fold

# (side, the parent whose parents these are, the grandfather column, the grandmother column)
SIDES = (('paternal', 'father', 'pgf', 'pgm'), ('maternal', 'mother', 'mgf', 'mgm'))


def readings(rows):
    """{(side, folded parent, field): {folded reading: {'name', 'doubtful', 'acts'}}} for every parent named in
    an act, with the acts (child, book, image, ark) that carry each reading."""
    groups = {}
    for row in rows:
        for side, parent_col, gf_col, gm_col in SIDES:
            parent, _ = S.split_doubt(row[parent_col])
            if not parent:
                continue
            for field, col in (('grandfather', gf_col), ('grandmother', gm_col)):
                name, doubtful = S.split_doubt(row[col])
                if not name:
                    continue
                slot = groups.setdefault((side, fold(parent), field), {})
                got = slot.setdefault(fold(name), {'name': name, 'doubtful': True, 'acts': []})
                got['doubtful'] = got['doubtful'] and doubtful
                got['acts'].append(S.appear(row))
    return groups


def differing_words(one, two):
    """The words that differ between two folded names: None when they have another number of words
    (no word-to-word comparison), else the list of (word in one, word in two)."""
    a, b = one.split(), two.split()
    if len(a) != len(b):
        return None
    return [(x, y) for x, y in zip(a, b) if x != y]


def images_of(*readings_):
    seen, out = set(), []
    for reading in readings_:
        for act in reading['acts']:
            key = (act['book'], act['image'], act['ark'])
            if key not in seen:
                seen.add(key)
                out.append({'book': act['book'], 'image': act['image'], 'ark': act['ark']})
    return out


def disagreements(rows):
    """One item per pair of different readings of the same grandparent of the same parent."""
    out = []
    for (side, parent, field), slot in sorted(readings(rows).items()):
        keys = list(slot)
        for i, one in enumerate(keys):
            for two in keys[i + 1:]:
                words = differing_words(one, two)
                kind = 'one word' if words is not None and len(words) == 1 else 'several words'
                out.append({'side': side, 'parent': parent, 'field': field, 'kind': kind,
                            'readings': [{'name': slot[k]['name'], 'doubtful': slot[k]['doubtful'],
                                          'acts': slot[k]['acts']} for k in (one, two)],
                            'words': [list(w) for w in words] if kind == 'one word' else [],
                            'reread': images_of(slot[one], slot[two])})
    out.sort(key=lambda d: (d['kind'] != 'one word', d['side'], d['parent'], d['field']))
    return out


def line(item):
    names = ' / '.join(r['name'] + (' (doubtful)' if r['doubtful'] else '') for r in item['readings'])
    words = ' vs '.join(f'{x}/{y}' for x, y in item['words'])
    images = '; '.join(f"{i['book']} #{i['image']}" for i in item['reread'])
    return '\t'.join((item['kind'], item['side'], item['parent'], item['field'], names, words, images))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-contradict', description=__doc__.split('\n\n')[0])
    ap.add_argument('--rows', required=True)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    try:
        rows = S.read_rows(a.rows)
    except (OSError, ValueError) as e:
        print(f'gwt-contradict: {e}', file=sys.stderr)
        return 2
    got = disagreements(rows)
    if a.json:
        print(json.dumps(got, ensure_ascii=False, indent=1))
    else:
        for item in got:
            print(line(item))
    return 1 if got else 0


if __name__ == '__main__':
    sys.exit(main())
