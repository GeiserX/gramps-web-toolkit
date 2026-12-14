#!/usr/bin/env python3
"""gwt-ventanas: a tighter birth window for a direct ancestor, from the ages the acts record.

An act often says how old someone was: a baptism gives the age of the father or mother
("hijo de Delmor Quarvan 37 ans", "Julen Dorvay, 39, tuilier"), a burial the age of the
deceased. An age N at an act of year Y means a birth between Y-N-1 and Y-N, and each new
mention closes the window a little more; when two names share one age the age belongs
to the nearest name. This reads a `gwt-check` dump, collects the age
mentions that name a direct ancestor, and prints the tightest window with the search range
to ask a book for (the window plus WIDEN years each side). Offline and read-only; it
writes nothing and never changes the tree. Possibly living people are skipped, and a
living child's act is never read at all.

  gwt-ventanas --dump dump.json[.gz] --root I0001 [--max-gen 30] [--json]

An age only counts when it can be attributed: in a birth act only the phrase after
"madre", "padre", "hijo de", "hija de", "fils de" or "fille de" is read, so the
declarant's age is never taken for the parent's. A name that follows a relation word or
an office (casado con, mujer, viuda de, nieto de, maire, testigo...) belongs to the
relative or the official, never to the aged one, so the mention is dropped. What is left
must carry the ancestor's surname as the last word, whole, and a given name before it
must be compatible with the ancestor's (an initial homonym - a brother, a cousin, the
mayor - is not the ancestor). A digit the act doubts ("5?") is not an age, and a parent
does not die under twelve. In a death or burial act the mention must name the
deceased, or use the explicit "edad N" / "age de N" phrasing with no other name before it.
Such a nameless age is dropped when the comma parts before it, read back to a ";", a full
stop, a "que" or a word for the death, reach a witness, godparent, declarant, executor,
"su hijo" or "ante" (or a part opened by "D." or "M." that names someone else) before a
part that carries the deceased's surname: the age is that party's.
A parent's age is read only up to the end of its clause: a ";" or a declarant, witness or
godparent who starts to speak. Estado ok or fuera compares the window with a Birth year; a
baptism year only bounds the birth from above, so a window before it is sin fecha, not fuera.
Every window is an indicio built on free text, not a fact.
Exit 0 when at least one window is printed, 1 when none, 2 on bad input."""
import argparse, bisect, json, re, sys, unicodedata
from gwt_siblings import Tree, own_refs, direct_ancestors, load_dump, surname_of, year_of, _s
from gwt_core.rules import load_locale  # gwt_siblings has put the checkout's core on the path when not installed

DEATHS = ('Death', 'Burial')
BIRTHS = ('Birth', 'Baptism', 'Christening')
ANCHORS = ('madre', 'padre', 'hijo de', 'hija de', 'fils de', 'fille de')
MIN_PARENT = 12  # a younger "parent" is a misread number, not a window
MAX_AGE = 110
WIDEN = 5  # the years each side of the strict window that a book search asks for

R_YEARS = re.compile(r"([a-z][a-z .'\-]{0,79}?)(?:[\s,]+de)?[\s,]*\(?(\d{1,3})\s*(?:anos|ans)\b")
R_COMMA = re.compile(r"([a-z][a-z .'\-]{0,79}?),\s*(\d{1,3})\s*,")
R_EDAD = re.compile(r"\bedad\s*(?:de\s*)?(\d{1,3})")
R_AGE = re.compile(r"\bage\s+de\s+(\d{1,3})")
BEFORE = re.compile(r"([a-z][a-z .'\-]{0,79}?)(?:\s+de)?\s*$")  # the words before an "edad N" or "age de N"
REL_WORDS = re.compile(
    r'\b(?:espos[ao](?:\s+de)?|mujer|marido|viud[ao](?:\s+de)?'
    r'|niet[oa](?:\s+de)?|abuel[oa]s?|natural|vecin[oa]|con'
    r'|maire|oficial|testigo|declarante)\b')  # a relation or office: the name after it is a relative's
SKIP_WORDS = frozenset(
    'hijo hija fils fille padre madre el la le de del don dona di dit a y su '
    'fallecio fallecido fallecida murio nacio presente declaro'.split())
ARTICLES = frozenset('el la los las le les'.split())
LANGS = ('es', 'fr')  # the languages of the acts this tool reads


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


def words_rx(pairs):
    """A whole-word regex of the locale words under each (section, key) in `pairs`, folded as the text is."""
    words = {fold_map(w)[0] for code in LANGS for sec, key in pairs for w in load_locale(code)[sec][key]}
    return re.compile(r"\b(?:" + "|".join(sorted(map(re.escape, words), key=len, reverse=True)) + r")\b")


# someone in a death act who is not its subject: a nameless age in the comma parts after it is theirs
PARTY = words_rx([('roles', 'witness'), ('roles', 'godparent'), ('acts', 'party')])
# the dead person or their death: what follows speaks of the deceased again
SUBJECT = words_rx([('events', 'death'), ('events', 'burial'), ('acts', 'deceased')])
CLAUSE_END = re.compile(  # where a parent's clause in a birth act ends
    r";|\b(?:declaro|declarante|compareci\w*|presente|testigos?|padrinos?|madrinas?)\b|"
    + words_rx([('roles', 'witness'), ('roles', 'godparent')]).pattern)
HONORIFICS = {fold_map(w)[0] for code in LANGS for w in load_locale(code)['acts']['honorifics']}
ABBREVIATIONS = HONORIFICS | {fold_map(w)[0] for code in LANGS for w in load_locale(code)['acts']['abbreviations']}
HONORIFIC = re.compile(r"\s*(?:" + "|".join(sorted(map(re.escape, HONORIFICS), key=len, reverse=True)) + r")"
                       r"(?:(?<=[a-z]{3})\.?|(?<=\u00aa)\.?|\.)\s")  # «D. Juan», «Don Juan», «Dª Rosa»: «D», «M» need the stop
FULL_STOP = re.compile(r"\b([a-z]+|\d+)\.(?=\s|$)")
# «hijo del difunto», «hijo del ya difunto»: the subject word is a third person's kin
OF_THE = re.compile(r"(?<![a-z])(?:del|de la|de los|al|du|au)\s+(?:[a-z]{1,3}\s+)?$")


def sentence_ends(flat):
    """Where a full stop ends a sentence: after a number, or a word that is no abbreviation ("D.", "Sra.") and not one
    letter (an initial)."""
    return [m.end() for m in FULL_STOP.finditer(flat)
            if m.group(1).isdigit() or (len(m.group(1)) > 1 and m.group(1) not in ABBREVIATIONS)]


def subject_ends(flat):
    """Where each word for the death or the dead ends, leaving out one after «del», «de la», «al», «du», «au»
    (with at most one short word between): «hijo del difunto» is a third person's kin."""
    return [m.end() for m in SUBJECT.finditer(flat) if not OF_THE.search(flat, max(0, m.start() - 16), m.start())]


def mentions(text):
    """[dict(name, age, quote, at)] of every age mention in a free-text description, no number twice."""
    flat, pos = fold_map(text or '')
    out, used = [], []
    ends = sorted(sentence_ends(flat) + subject_ends(flat))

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
            before = None if named else BEFORE.search(flat, 0, m.start(0))
            if named or before:
                raw, raw_at = (m.group(1), m.start(1)) if named else (before.group(1), before.start(1))
                keep = re.split(r'(?:^| )(?:y|et)(?: de)? ', raw)[-1]  # the age belongs to the nearest name
                keep_at = raw_at + len(raw) - len(keep)
                i = bisect.bisect_right(ends, keep_at + len(keep)) - 1
                cut = ends[i] - keep_at if i >= 0 and ends[i] > keep_at else 0
                keep = keep[cut:]  # the name starts after a full stop or a word for the death ("difunto Delmor Quarvan")
                rel = list(REL_WORDS.finditer(keep))
                if rel:
                    if keep[rel[-1].end():].strip():
                        continue  # a relation word or office introduces the nearest name
                    keep = keep[:rel[-1].start()]
                    if not keep.strip():
                        continue  # a bare "viudo, 70 anos" is the declarant, not a nameless age
                name = ' '.join(keep.split())
                if not named and all(w in SKIP_WORDS for w in name.split()):
                    name = ''  # "fallecio age de 66" names no one: the age of the deceased
                if name:
                    start = raw_at + (len(raw) - len(keep))  # the quote names no one else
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


def parent_clauses(text):
    """The parts of a birth act that speak of the parents: each from its kinship anchor to the end of its clause, a
    ';' or a declarant, witness or godparent who starts to speak. An age after that end is not a parent's."""
    flat, pos = fold_map(text or '')
    cuts = [0] + [m.start() for m in CLAUSE_END.finditer(flat)] + [len(flat)]
    out = []
    for a, b in zip(cuts, cuts[1:]):
        part = flat[a:b].lstrip('; ')
        at = tail_after_anchor(part)
        if at is not None:
            begin = b - len(part) + at
            out.append(text[pos[begin]:pos[b] if b < len(flat) else len(text)])
    return out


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


def clause_reader(text):
    """A function that tells, for a folded index of `text`, whether a nameless age there belongs to another party
    of the act rather than to `person`. It reads the comma parts before the index back to the start of the clause
    (a ";", a full stop, a "que" or a word for the death that is not after "del", "de la", "al", "du"...): a part
    with a party word (witness, godparent, declarant, executor, "su hijo", "ante") says another party, a part that
    carries the person's surname says the person, and a part opened by an honorific ("D.", "Sr.", "M.") with
    neither the person's surname nor given name says another party. Parts that say neither are read past."""
    flat, _ = fold_map(text or '')
    stops = sorted([i + 1 for i, ch in enumerate(flat) if ch == ';'] + sentence_ends(flat)
                   + [m.end() for m in re.finditer(r'\bque\b', flat)] + subject_ends(flat))
    commas = [i for i, ch in enumerate(flat) if ch == ',']
    parties = list(PARTY.finditer(flat))
    starts = [m.start() for m in parties]

    def speaks(m, a, b):
        """A party word speaks for the part when a name follows it in the part («testigo Juan Ruiz») or only an
        article comes before it («el declarante», «testigo»); «en presencia de su hijo» names no party."""
        return bool(flat[m.end():b].strip()) or not set(flat[a:m.start()].split()) - ARTICLES

    def another(at, person):
        begin = stops[bisect.bisect_right(stops, at) - 1] if stops and stops[0] <= at else 0
        surname = set(surname_of(person).split()) - SKIP_WORDS  # «de la Vega» is told by «vega», not «de»
        own = given_of(person)
        b = at
        for k in range(bisect.bisect_left(commas, at) - 1, -2, -1):
            a = max(begin, commas[k] + 1 if k >= 0 else 0)
            i = bisect.bisect_left(starts, a)  # a later party word in the part follows this one, so it speaks
            if i < len(starts) and starts[i] < b and speaks(parties[i], a, b):
                return True  # «testigo Juan Ruiz, labrador, edad 40»
            words = re.findall(r"[a-z]+", flat[a:b])
            if surname & set(words):
                return False  # «Delmor Quarvan, labrador, edad 70»
            if HONORIFIC.match(flat, a) and not (own and any(close_given(w, own) for w in words)):
                return True  # «Delmor Quarvan, D. Juan Ruiz, presbitero, edad 40»
            if a <= begin:
                return False
            b = commas[k]
        return False
    return another


def named_for(found, person):
    """The mentions whose name points at the person and no one else."""
    return [m for m in found if name_points_at(m['name'], person)]


def bare_name(name):
    """The mention's name without role words: 'hijo de pierre valnor' reads 'pierre valnor'."""
    bare = ' '.join(w for w in name.split() if w not in SKIP_WORDS)
    return bare or name


def windows_for(tree, pid):
    """[dict(edad, anio, quote, acto)] of the age mentions that point at the birth of one person."""
    person = tree.people[pid]
    out = []
    for ref in own_refs(person):
        event = tree.events.get(ref.get('ref'))
        if event and _s(event.get('type')) in DEATHS and year_of(event):
            found = mentions(event.get('description'))
            another = clause_reader(event.get('description'))
            own = named_for(found, person) or [m for m in found if not m['name'] and not another(m['at'], person)]
            for m in own:
                if m['age'] < MIN_PARENT and tree.spouse_families(person):
                    continue  # a parent does not die at 5: the number is a misread
                out.append(dict(edad=m['age'], anio=year_of(event), quote=m['quote'],
                                nombre=bare_name(m['name']), acto=_s(event.get('type'))))
    for family in tree.spouse_families(person):
        for child in family.get('child_ref_list', []):
            other = tree.people.get(tree.by_handle.get(child.get('ref') or ''))
            if not other:
                continue
            if tree.living(other):
                continue  # a living child's act never leaks its year
            for ref in own_refs(other):
                event = tree.events.get(ref.get('ref'))
                if not (event and _s(event.get('type')) in BIRTHS and year_of(event)):
                    continue
                for m in [m for clause in parent_clauses(event.get('description')) for m in mentions(clause)]:
                    if (m['age'] >= MIN_PARENT and m['name']
                            and name_points_at(m['name'], person)):
                        out.append(dict(edad=m['age'], anio=year_of(event), quote=m['quote'],
                                        nombre=bare_name(m['name']),
                                        acto=_s(event.get('type')) + ' de un hijo'))
    return out


def strict_range(edad, anio):
    """An age N at a year Y means a birth between Y-N-1 and Y-N."""
    return anio - edad - 1, anio - edad


def compare(lo, hi, exact, born):
    """ok or fuera against a Birth year; a baptism or christening year only bounds the birth from above, so a window
    that ends before it is no contradiction: sin fecha, as with no year at all."""
    if exact is not None:
        return 'ok' if lo <= exact <= hi else 'fuera'
    if born is None:
        return 'sin fecha'
    return 'fuera' if born < lo else ('ok' if born <= hi else 'sin fecha')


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
        exact = min((y for _, y in tree.event_years(person, ('Birth',)) if y), default=None)
        if lo > hi:
            estado = 'ambigua' if len({m['nombre'] for m in found if m['nombre']}) > 1 else 'contradiccion'
            implicado = ' vs '.join(f"{strict_range(m['edad'], m['anio'])[0]}-{strict_range(m['edad'], m['anio'])[1]}"
                                    for m in found[:3])
            buscar = ''
        else:
            implicado = f'{lo}-{hi}'
            buscar = f'{lo - WIDEN}-{hi + WIDEN}'
            estado = compare(lo, hi, exact, born)
        best = found[0]
        out.append(dict(person=pid, gen=gen, arbol=born or '', implicado=implicado, buscar=buscar,
                        fuentes=len(found), estado=estado,
                        ejemplo=f"{best['quote']} ({best['acto']} {best['anio']})"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-ventanas', description=__doc__.split('\n\n')[0])
    ap.add_argument('--dump', required=True)
    ap.add_argument('--root', required=True, help='the person whose direct ancestors are read')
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
