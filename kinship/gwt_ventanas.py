#!/usr/bin/env python3
"""gwt-ventanas: a tighter birth window for a direct ancestor, from the ages the acts record.

An act often says how old someone was: a baptism gives the age of the father or mother
("hijo de Francois Moreau 37 ans", "Jean Bellanger, 39, tuilier"), a burial the age of the
deceased. An age N at an act of year Y means a birth between Y-N-1 and Y-N, and each new
mention closes the window a little more; when two names share one age the age belongs
to the nearest name. This reads a `gwt-check` dump, collects the age
mentions that name a direct ancestor, and prints the tightest window with the search range
to ask a book for (the window plus WIDEN years each side). Offline and read-only; it
writes nothing and never changes the tree. Possibly living people are skipped, and a
living child's act is never read at all.

  gwt-ventanas --dump dump.json[.gz] [--root P000001] [--max-gen 30] [--json]

An age only counts when it can be attributed: in a birth act only the phrase after
"madre", "padre", "hijo de", "hija de", "fils de" or "fille de" is read, so the
declarant's age is never taken for the parent's. A name that follows a relation word or
an office (casado con, mujer, viuda de, nieto de, maire, testigo...) belongs to the
relative or the official, never to the aged one, so the mention is dropped. What is left
must carry the ancestor's surname as the last word, whole, and a given name before it
must be compatible with the ancestor's (an initial homonym - a brother, a cousin, the
mayor - is not the ancestor). A digit the act doubts ("5?") is not an age, and a parent
does not die under twelve. In a death or burial act the mention must name the
deceased, or use the explicit "edad N" / "age de N" phrasing. Every window is an indicio
built on free text, not a fact.
Exit 0 when at least one window is printed, 1 when none, 2 on bad input."""
import argparse, json, re, sys, unicodedata
from gwt_siblings import Tree, direct_ancestors, load_dump, surname_of, year_of

DEATHS = ('Death', 'Burial')
BIRTHS = ('Birth', 'Baptism', 'Christening')
ANCHORS = ('madre', 'padre', 'hijo de', 'hija de', 'fils de', 'fille de')
MIN_PARENT = 12  # a younger "parent" is a misread number, not a window
MAX_AGE = 110
WIDEN = 5  # the years each side of the strict window that a book search asks for

R_YEARS = re.compile(r"([a-z][a-z .'\-]{0,79}?)[\s,]*\(?(\d{1,3})\s*(?:anos|ans)\b")
R_COMMA = re.compile(r"([a-z][a-z .'\-]{0,79}?),\s*(\d{1,3})\s*,")
R_EDAD = re.compile(r"\bedad\s*(?:de\s*)?(\d{1,3})")
R_AGE = re.compile(r"\bage\s+de\s+(\d{1,3})")
REL_WORDS = re.compile(
    r'\b(?:espos[ao](?:\s+de)?|mujer|marido|viud[ao](?:\s+de)?'
    r'|niet[oa](?:\s+de)?|abuel[oa]s?|natural|vecin[oa]|con'
    r'|maire|oficial|testigo|declarante)\b')  # a relation or office: the name after it is a relative's
SKIP_WORDS = frozenset(
    'hijo hija fils fille padre madre el la le de del don dona di dit a y su '
    'fallecio fallecido fallecida murio nacio presente declaro'.split())


def fold_map(text):
    """fold(text) plus, for every folded character, its index in the original."""
    out, pos = [], []
    pending = None
    for i, ch in enumerate(text):
        for part in unicodedata.normalize('NFD', ch.lower()):
            if unicodedata.category(part) == 'Mn':
                continue
            if part.isspace():
                pending = i
                continue
            if pending is not None and out:
                out.append(' ')
                pos.append(pending)
            pending = None
            out.append(part)
            pos.append(i)
    return ''.join(out), pos


def mentions(text):
    """[dict(name, age, quote, at)] of every age mention in a free-text description, no number twice."""
    flat, pos = fold_map(text or '')
    out, used = [], []

    def add(rx, named):
        for m in rx.finditer(flat):
            age = int(m.group(2) if named else m.group(1))
            if age > MAX_AGE:
                continue
            num_end = m.end(2) if named else m.end(1)
            if flat[num_end:num_end + 1] == '?':
                continue  # "5?" is a doubtful digit, not an age
            span = (m.start(2) if named else m.start(1), m.end(2) if named else m.end(1))
            if any(span[0] < u[1] and u[0] < span[1] for u in used):
                continue  # one number, one mention ("edad de 37 anos" is a single age)
            start = m.start(0)
            name = ''
            if named:
                raw = m.group(1)
                keep = re.split(r'(?:^| )(?:y|et)(?: de)? ', raw)[-1]  # the age belongs to the nearest name
                rel = list(REL_WORDS.finditer(keep))
                if rel:
                    if keep[rel[-1].end():].strip():
                        continue  # a relation word or office introduces the nearest name
                    keep = keep[:rel[-1].start()]
                    if not keep.strip():
                        continue  # a bare "viudo, 70 anos" is the declarant, not a nameless age
                name = ' '.join(keep.split())
                start = m.start(1) + (len(raw) - len(keep))  # the quote names no one else
            used.append(span)
            quote = text[pos[start]:pos[m.end(0) - 1] + 1].strip()
            out.append({'name': name, 'age': age, 'quote': quote, 'at': start})
    add(R_EDAD, False)
    add(R_AGE, False)
    add(R_YEARS, True)
    add(R_COMMA, True)
    return sorted(out, key=lambda m: m['at'])


def tail_after_anchor(text):
    """The folded index where the first kinship anchor starts, or None when there is none."""
    flat, _ = fold_map(text or '')
    at = [flat.find(' ' + a) + 1 for a in ANCHORS if flat.find(' ' + a) >= 0]
    at += [0] if any(flat.startswith(a) for a in ANCHORS) else []
    return min(at) if at else None


def given_of(person):
    """The folded first given name of a person, or '' when the tree holds none."""
    first = str((person.get('primary_name') or {}).get('first_name') or '')
    words = fold_map(first)[0].split()
    return words[0] if words else ''


def lev(a, b, cap):
    """Levenshtein distance, capped: anything over cap comes back as cap + 1."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        if min(cur) > cap:
            return cap + 1
        prev = cur
    return prev[-1]


def close_given(a, b):
    """Two given names match exactly, off by one letter, or off by two in a long name."""
    if a == b:
        return True
    dist = lev(a, b, 2)
    return dist <= 1 or (dist <= 2 and min(len(a), len(b)) >= 5)


def name_points_at(name, person):
    """True when a mention's name can only be the person: the surname is the last word,
    whole, and a given name before it is compatible with the person's."""
    surname = surname_of(person)
    words = name.split()
    if not surname or not words:
        return False
    parts = surname.split()
    if words[-len(parts):] == parts:
        cut = len(words) - len(parts)  # the full compound surname closes the name
    elif words[-1] in parts:
        cut = len(words) - 1  # one word of a compound surname, as the acts often keep
    else:
        return False
    given = next((w for w in words[:cut] if w not in SKIP_WORDS), '')
    if not given:
        return True  # the surname alone contradicts no one
    own = given_of(person)
    return not own or close_given(given, own)


def named_for(found, person):
    """The mentions whose name points at the person and no one else."""
    return [m for m in found if name_points_at(m['name'], person)]


def bare_name(name):
    """The mention's name without role words: 'hijo de pierre lechat' reads 'pierre lechat'."""
    bare = ' '.join(w for w in name.split() if w not in SKIP_WORDS)
    return bare or name


def windows_for(tree, pid):
    """[dict(edad, anio, quote, acto)] of the age mentions that point at the birth of one person."""
    person = tree.people[pid]
    out = []
    for ref in person.get('event_ref_list', []):
        event = tree.events.get(ref.get('ref'))
        if event and str(event.get('type')) in DEATHS and year_of(event):
            found = mentions(event.get('description'))
            own = named_for(found, person) or [m for m in found if not m['name']]
            for m in own:
                if m['age'] < MIN_PARENT and tree.spouse_families(person):
                    continue  # a parent does not die at 5: the number is a misread
                out.append(dict(edad=m['age'], anio=year_of(event), quote=m['quote'],
                                nombre=bare_name(m['name']), acto=str(event.get('type'))))
    for family in tree.spouse_families(person):
        for child in family.get('child_ref_list', []):
            other = tree.people.get(tree.by_handle.get(child.get('ref') or ''))
            if not other:
                continue
            if tree.living(other):
                continue  # a living child's act never leaks its year
            for ref in other.get('event_ref_list', []):
                event = tree.events.get(ref.get('ref'))
                if not (event and str(event.get('type')) in BIRTHS and year_of(event)):
                    continue
                start = tail_after_anchor(event.get('description'))
                if start is None:
                    continue
                for m in mentions(event.get('description')):
                    if (m['at'] >= start and m['age'] >= MIN_PARENT and m['name']
                            and name_points_at(m['name'], person)):
                        out.append(dict(edad=m['age'], anio=year_of(event), quote=m['quote'],
                                        nombre=bare_name(m['name']),
                                        acto=str(event.get('type')) + ' de un hijo'))
    return out


def strict_range(edad, anio):
    """An age N at a year Y means a birth between Y-N-1 and Y-N."""
    return anio - edad - 1, anio - edad


def rows_for(tree, root, max_gen):
    """[dict(...)] one per direct ancestor with at least one age mention."""
    out = []
    for pid, gen in sorted(direct_ancestors(tree, root, max_gen).items(), key=lambda kv: (kv[1], kv[0])):
        person = tree.people[pid]
        if tree.living(person):
            continue
        found = windows_for(tree, pid)
        if not found:
            continue
        lo = max(strict_range(m['edad'], m['anio'])[0] for m in found)
        hi = min(strict_range(m['edad'], m['anio'])[1] for m in found)
        born = tree.birth_year(person)
        if lo > hi:
            estado = 'ambigua' if len({m['nombre'] for m in found}) > 1 else 'contradiccion'
            implicado = ' vs '.join(f"{strict_range(m['edad'], m['anio'])[0]}-{strict_range(m['edad'], m['anio'])[1]}"
                                    for m in found[:3])
            buscar = ''
        else:
            implicado = f'{lo}-{hi}'
            buscar = f'{lo - WIDEN}-{hi + WIDEN}'
            estado = 'sin fecha' if born is None else ('ok' if lo <= born <= hi else 'fuera')
        best = found[0]
        out.append(dict(person=pid, gen=gen, arbol=born or '', implicado=implicado, buscar=buscar,
                        fuentes=len(found), estado=estado,
                        ejemplo=f"{best['quote']} ({best['acto']} {best['anio']})"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-ventanas', description=__doc__.split('\n\n')[0])
    ap.add_argument('--dump', required=True)
    ap.add_argument('--root', default='P000001', help='the person whose direct ancestors are read (default P000001)')
    ap.add_argument('--max-gen', type=int, default=30, help='how many generations to walk (default 30)')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    try:
        objs = load_dump(args.dump)
        tree = Tree(objs)
        if args.root not in tree.people:
            raise ValueError(f'{args.root} is not in the dump')
        if args.max_gen < 1:
            raise ValueError('--max-gen must be 1 or more')
    except (OSError, ValueError) as exc:
        print(f'gwt-ventanas: {exc}', file=sys.stderr)
        return 2
    rows = rows_for(tree, args.root, args.max_gen)
    if args.json:
        print(json.dumps(dict(indicio=True, rows=rows), indent=1))
    else:
        print('person\tgen\tnacimiento_arbol\timplicado\tbuscar\tfuentes\testado\tejemplo\tindicio')
        for row in rows:
            print(f"{row['person']}\t{row['gen']}\t{row['arbol']}\t{row['implicado']}\t{row['buscar']}\t"
                  f"{row['fuentes']}\t{row['estado']}\t{row['ejemplo']}\tindicio")
        print(f'# {len(rows)} ancestor(s) with an age window', file=sys.stderr)
    return 0 if rows else 1


if __name__ == '__main__':
    sys.exit(main())
