#!/usr/bin/env python3
"""gwt-independent: how many independent acts stand behind a hypothesis. Two profiles of the same wedding (the
husband's index card and the wife's, or a parent's card that points at that wedding) are ONE clue, not two. A clue
from another relative's act, with another folio or act number, is another clue. Offline and read-only: it reads one
TSV and prints; it never touches a tree or a site.

  gwt-independent --clues clues.tsv [--json]

clues.tsv has a header and the columns hypothesis, ark, place, date, tipo, folio and nivel. `nivel` is acta (the act
was read) or indice (only the index card was seen). Clues of one hypothesis that share place, date (read as a
day, in ISO, "2 May 1805" or "2 mayo 1805", and 02/05/1805 as day first) and tipo are the same act, unless both
give a folio and the folios differ (f. 12 recto, 12r and 12 are one folio, 12r and 12v are two). Only a clue with nivel acta checks a group: a folio on an index card tells acts
apart, it proves nothing. A group with no act is printed as "independencia no comprobada" and does not count. A clue
with an empty place, date or tipo, or a date that cannot be read, is never grouped and never counted.

A hypothesis is `corroborada` with two or more independent, checked acts and `hipotesis` otherwise: duplicates
never lift a hypothesis to a certainty. Exit 0 when it printed, 2 on bad input."""
import argparse, csv, datetime, json, re, sys, unicodedata

COLUMNS = ('hypothesis', 'ark', 'place', 'date', 'tipo', 'folio', 'nivel')
NEED = 2


def fold(text):
    text = unicodedata.normalize('NFD', str(text or '').casefold())
    return ' '.join(''.join(c for c in text if not unicodedata.combining(c)).split())


def read_clues(path):
    with open(path, newline='', encoding='utf-8-sig') as fh:  # skipcq: PTC-W6004 - the file the user named
        reader = csv.DictReader(fh, delimiter='\t')
        missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f'{path}: missing columns {", ".join(missing)}')
        return [{c: (row.get(c) or '').strip() for c in COLUMNS} for row in reader]


MONTHS = {'january': 1, 'jan': 1, 'enero': 1, 'ene': 1, 'february': 2, 'feb': 2, 'febrero': 2, 'march': 3, 'mar': 3,
          'marzo': 3, 'april': 4, 'apr': 4, 'abril': 4, 'abr': 4, 'may': 5, 'mayo': 5, 'june': 6, 'jun': 6, 'junio': 6,
          'july': 7, 'jul': 7, 'julio': 7, 'august': 8, 'aug': 8, 'agosto': 8, 'ago': 8, 'september': 9, 'sep': 9,
          'sept': 9, 'septiembre': 9, 'setiembre': 9, 'october': 10, 'oct': 10, 'octubre': 10, 'november': 11,
          'nov': 11, 'noviembre': 11, 'december': 12, 'dec': 12, 'diciembre': 12, 'dic': 12}


def iso_date(text):
    """The date as YYYY-MM-DD, or None when it cannot be read with certainty. Day first for 02/05/1805."""
    value = fold(text)
    if match := re.fullmatch(r'([0-9]{4})-([0-9]{1,2})-([0-9]{1,2})', value):
        year, month, day = map(int, match.groups())
    elif match := re.fullmatch(r'([0-9]{1,2})/([0-9]{1,2})/([0-9]{4})', value):
        day, month, year = map(int, match.groups())
    elif match := re.fullmatch(r'([0-9]{1,2}) (?:de )?([a-z]+)\.? (?:de )?([0-9]{4})', value):
        day, month, year = int(match[1]), MONTHS.get(match[2], 0), int(match[3])
    else:
        return None
    try:
        return datetime.date(year, month, day).isoformat()
    except ValueError:  # 31 February, day 0, month 13: a date that never existed is not read
        return None


TIPOS = {'boda': 'matrimonio', 'casamiento': 'matrimonio', 'marriage': 'matrimonio', 'wedding': 'matrimonio',
         'bautizo': 'bautismo', 'baptism': 'bautismo', 'defuncion': 'defuncion', 'muerte': 'defuncion',
         'death': 'defuncion', 'burial': 'entierro'}


def plain(text):
    """Folded, with every hyphen, dot or other mark read as a space: Saint-Arnoult and Saint Arnoult are one place."""
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', fold(text)).split())


def act_key(row):
    """(place, ISO date, tipo), or None when one of them is empty or the date cannot be read: such a clue is never
    grouped with another and never counted."""
    date = iso_date(row['date'])
    place, tipo = plain(row['place']), plain(row['tipo'])
    tipo = TIPOS.get(tipo, tipo)
    return (place, date, tipo) if place and date and tipo else None


FOLIO = re.compile(r'(?:(?:f|fol|folio)\s*)?(\d+)\s*(r|ro|recto|v|vo|vto|vuelto|verso)?')


def folio_ref(text):
    """(number, side) of a folio written only as a number, with or without f./fol./folio before it and r/ro/recto or
    v/vo/vto/vuelto/verso after it ('f. 12 recto', 'fº 12 r', '12 rº', '12v'); side is 'r', 'v' or None. None when
    anything else is written (a book or act number before the folio included): that is never cut down to a number."""
    m = FOLIO.fullmatch(' '.join(re.sub(r'[.,\u00ba\u00b0\u00aa]', ' ', fold(text)).split()))
    return (int(m.group(1)), m.group(2)[0] if m.group(2) else None) if m else None


def same_folio(a, b):
    """The same folio: equal numbers whose sides do not differ (12 and 12r are one folio, 12r and 12v are two), or,
    when either is not a plain folio, the same words once folded."""
    ra, rb = folio_ref(a), folio_ref(b)
    if ra and rb:
        return ra[0] == rb[0] and (ra[1] == rb[1] or None in (ra[1], rb[1]))
    return fold(a) == fold(b)


def same_act(a, b):
    ka, kb = act_key(a), act_key(b)
    if ka is None or ka != kb:
        return False
    return not (fold(a['folio']) and fold(b['folio']) and not same_folio(a['folio'], b['folio']))


def group_acts(rows):
    """Group rows that can be the same act without merging conflicting explicit folios."""
    parent = list(range(len(rows)))
    members = {i: [i] for i in range(len(rows))}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, a in enumerate(rows):
        for j in range(i):
            ri, rj = find(i), find(j)
            if ri != rj and same_act(a, rows[j]) and all(same_act(rows[u], rows[v]) for u in members[ri] for v in members[rj]):
                parent[ri] = rj
                members[rj].extend(members.pop(ri))
    groups = {}
    for i, row in enumerate(rows):
        groups.setdefault(find(i), []).append(row)
    return list(groups.values())


def checked(group):
    """Only a read act (nivel acta) validates a group; a folio on an index card separates acts, it proves nothing."""
    return act_key(group[0]) is not None and any(fold(r['nivel']) == 'acta' for r in group)


def judge(rows):
    out = {}
    for name in dict.fromkeys(r['hypothesis'] for r in rows):
        groups = group_acts([r for r in rows if r['hypothesis'] == name])
        firm = sum(1 for g in groups if checked(g))
        out[name] = {'verdict': 'corroborada' if firm >= NEED else 'hipotesis', 'clues': sum(len(g) for g in groups),
                     'acts': len(groups), 'checked': firm,
                     'groups': [{'arks': [r['ark'] for r in g], 'checked': checked(g),
                                 'unreadable': act_key(g[0]) is None} for g in groups]}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-independent', description=__doc__.split('\n')[0])
    ap.add_argument('--clues', required=True)
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    try:
        result = judge(read_clues(args.clues))
    except (OSError, ValueError, csv.Error) as exc:
        print(f'gwt-independent: {exc}', file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    for name, info in result.items():
        print(f'{name}\t{info["verdict"]}\t{info["clues"]} clues, {info["acts"]} acts, {info["checked"]} checked')
        for g in info['groups']:
            note = ('  fecha no normalizada o datos vacios, revisar a mano' if g['unreadable']
                    else '' if g['checked'] else '  independencia no comprobada')
            print('  ' + ' + '.join(g['arks']) + note)
    return 0


if __name__ == '__main__':
    sys.exit(main())
