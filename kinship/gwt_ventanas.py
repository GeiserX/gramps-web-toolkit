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
an office (casado con, mujer, viuda de, nieto de, maire, oficial...) belongs to the
relative or the official, never to the aged one, so the mention is dropped. An age in the
two comma parts after a witness, godparent, declarant, executor or "su hijo" (or a priest or
judge after "el" / "ante el") is theirs and dropped, until a ";", a full stop, a "que" or a word for the death starts
the deceased's part (words from the es and fr locale tables). What is left
must carry the ancestor's surname as the last word, whole, and a given name before it
must be compatible with the ancestor's (an initial homonym - a brother, a cousin, the
mayor - is not the ancestor). A digit the act doubts ("5?") is not an age, and a parent
does not die under twelve. In a death or burial act the mention must name the
deceased, or use the explicit "edad N" / "age de N" phrasing with no other name before it;
a comma part before the age names someone when it carries a capitalised name word, and only
describes the person before it ("labrador", "natural de Teruel") otherwise.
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
BEFORE = re.compile(r"([a-z][a-z .'\-]{0,79}?)\s*(,?)(?:\s*\bde)?\s*$")  # the words before an "edad N" or "age de N"
REL_WORDS = re.compile(
    r'\b(?:espos[ao](?:\s+de)?|mujer|marido|viud[ao](?:\s+de)?'
    r'|niet[oa](?:\s+de)?|abuel[oa]s?|natural|vecin[oa]|con'
    r'|maire|oficial)\b')  # a relation or office: the name after it is a relative's
SKIP_WORDS = frozenset(
    'hijo hija fils fille padre madre el la le de del don dona di dit a y su '
    'fallecio fallecido fallecida murio nacio presente declaro'.split())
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


# someone in the act who is not its subject: an age in the next comma parts is theirs
PARTY = words_rx([('roles', 'witness'), ('roles', 'godparent'), ('acts', 'party')])
# a post: another person's after «el» or «ante el», the deceased's own trade when it opens a comma part
OFFICE = words_rx([('roles', 'priest'), ('acts', 'office')])
# the dead person or their death: what follows names the deceased
SUBJECT = words_rx([('events', 'death'), ('events', 'burial'), ('acts', 'deceased')])
# a part that opens with one of these describes the person named before it («Delmor Quarvan, natural de Teruel»)
ABOUT = re.compile(r"\s*" + words_rx([('acts', 'about')]).pattern)
CLAUSE_END = re.compile(  # where a parent's clause in a birth act ends
    r";|\b(?:declaro|declarante|compareci\w*|presente|testigos?|padrinos?|madrinas?)\b|"
    + words_rx([('roles', 'witness'), ('roles', 'godparent')]).pattern)
ABBREVIATIONS = {fold_map(w)[0] for code in LANGS for w in load_locale(code)['acts']['abbreviations']}
FULL_STOP = re.compile(r"\b([a-z]+)\.(?=\s|$)")
BOUNDARY = re.compile(r"\b(?:que|a)\b")  # the name starts after these: "declara que X", "sepultura a X"
# «hijo del difunto», «hijo del ya difunto»: the subject word is a third person's kin
OF_THE = re.compile(r"(?<![a-z])(?:del|de la|de los|al|du|au)\s+(?:[a-z]{1,3}\s+)?$")


def sentence_ends(flat):
    """Where a full stop ends a sentence: after a word that is no abbreviation ("D.", "Sra.") and not one letter."""
    return [m.end() for m in FULL_STOP.finditer(flat) if len(m.group(1)) > 1 and m.group(1) not in ABBREVIATIONS]


def subject_ends(flat):
    """Where each subject word ends, leaving out one after «del», «de la», «al», «du», «au»."""
    return [m.end() for m in SUBJECT.finditer(flat) if not OF_THE.search(flat, max(0, m.start() - 16), m.start())]


def party_words(flat):
    """The party words, and the offices that do not open their comma part ("ante el juez X", not "X, notario")."""
    found = list(PARTY.finditer(flat))
    for m in OFFICE.finditer(flat):
        if re.split(r"[,;]", flat[:m.start()])[-1].strip():
            found.append(m)
    return sorted(found, key=lambda m: m.start())


def party_spans(flat, subjects):
    """Sorted (start, end) spans an age in which belongs to a non-subject party: from the party word to the end of
    the second comma part after its own, cut short by a ";", a full stop, a "que" or a subject word."""
    stops = sorted([i for i, ch in enumerate(flat) if ch == ';'] + sentence_ends(flat) + subjects
                   + [m.start() for m in re.finditer(r'\bque\b', flat)])
    commas = [i for i, ch in enumerate(flat) if ch == ',']
    spans = []
    for m in party_words(flat):
        k = bisect.bisect_left(commas, m.end())
        end = commas[k + 2] if k + 2 < len(commas) else len(flat)
        s = bisect.bisect_left(stops, m.end())
        spans.append((m.start(), min(end, stops[s]) if s < len(stops) else end))
    return spans


def cut_at_boundary(keep, at, ends):
    """`keep` (found at `at` in the folded text) from after its last "que", "a", or an end in `ends` (full stops
    and subject words)."""
    cut = max([m.end() for m in BOUNDARY.finditer(keep)] + [e - at for e in ends if at < e <= at + len(keep)],
              default=0)
    return keep[cut:]


def from_capital(keep, at, text, pos):
    """Where the name in `keep` starts: at its first capitalised word when only lower-case words that are not
    particles come before it ("ayer en esta villa Delmor Quarvan" is "Delmor Quarvan"); else at 0."""
    for w in re.finditer(r"\S+", keep):
        if text[pos[at + w.start()]].isupper():
            return w.start()
        if w.group() in SKIP_WORDS:
            return 0
    return 0


def names_someone(part, at, text, pos, cased):
    """True when a comma part before an age names a person rather than describing the one before it: not opened
    by a description («natural de», «hijo de»), and with a capital on a name word when the text uses case at all;
    in text all of one case, two words or more ("labrador" is a trade, "tomas brenta" a person)."""
    if ABOUT.match(part):
        return False
    if not cased:
        return len(part.split()) > 1
    return any(text[pos[at + w.start()]].isupper() for w in re.finditer(r"\S+", part) if w.group() not in SKIP_WORDS)


def mentions(text, parties=True):
    """[dict(name, age, quote, at)] of every age mention in a free-text description, no number twice. With
    `parties`, an age that falls to a witness, declarant or official is dropped (a death act; a birth act's parent
    clause has already been cut where such a party starts to speak)."""
    text = text or ''
    flat, pos = fold_map(text)
    cased = any(c.isupper() for c in text) and any(c.islower() for c in text)
    out, used = [], []
    subjects = subject_ends(flat)
    ends = sorted(subjects + sentence_ends(flat))
    spans = party_spans(flat, subjects) if parties else []
    span_starts = [a for a, _ in spans]

    def for_party(at):
        i = bisect.bisect_right(span_starts, at)
        return i > 0 and at < spans[i - 1][1]  # a later party word never ends its span sooner than an earlier one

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
            if for_party(span[0]):
                used.append(span)
                continue  # a witness, godparent, declarant or official is speaking: not the deceased's age
            start = m.start(0)
            name = ''
            before = None if named else BEFORE.search(flat, 0, m.start(0))
            if before and before.group(2) and not names_someone(before.group(1), before.start(1), text, pos, cased):
                before = None  # "Delmor Quarvan, labrador, edad 70": the part before the comma names no one
            if named or before:
                raw, raw_at = (m.group(1), m.start(1)) if named else (before.group(1), before.start(1))
                keep = re.split(r'(?:^| )(?:y|et)(?: de)? ', raw)[-1]  # the age belongs to the nearest name
                keep = cut_at_boundary(keep, raw_at + len(raw) - len(keep), ends)
                keep_at = raw_at + len(raw) - len(keep)
                rel = list(REL_WORDS.finditer(keep))
                if rel:
                    if keep[rel[-1].end():].strip():
                        used.append(span)  # block later patterns from re-reading a dropped relative
                        continue  # a relation word or office introduces the nearest name
                    keep = keep[:rel[-1].start()]
                    if not keep.strip():
                        continue  # a bare "viudo, 70 anos" is the declarant, not a nameless age
                if cased:
                    off = from_capital(keep, keep_at, text, pos)
                    keep, keep_at = keep[off:], keep_at + off
                name = ' '.join(keep.split())
                if not named and all(w in SKIP_WORDS for w in name.split()):
                    name = ''  # "fallecio age de 66" names no one: the age of the deceased
                if name:
                    start = keep_at  # the quote names no one else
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
            own = named_for(found, person) or [m for m in found if not m['name']]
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
                for m in [m for clause in parent_clauses(event.get('description')) for m in mentions(clause, False)]:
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
