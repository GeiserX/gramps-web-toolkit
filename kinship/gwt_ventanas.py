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
deceased, or use the explicit "edad N" / "age de N" phrasing with no other name before it.
Such a nameless age is dropped when a witness, godparent or declarant word followed by a
name opens it ("testigo Juan Ruiz, edad 40", "temoin Jean Valnor, labrador, age de 40")
within two comma parts, with none of the deceased's names, no ";", full stop, new line,
slash, bar, dash or bracket, no word for the death between, and no word about the deceased
after the name (party_age has the full shape). The rule only removes ages: a lost age is
no window, a wrong one misleads, so docs/ventanas.md lists the shapes where it drops the
deceased's own.
A parent's age is read only up to the end of its clause: a ";" or a declarant, witness or
godparent who starts to speak. Estado ok or fuera compares the window with a Birth year; a
baptism year only bounds the birth from above, so a window before it is sin fecha, not fuera.
Every window is an indicio built on free text, not a fact.
Exit 0 when at least one window is printed, 1 when none, 2 on bad input."""
import argparse, json, re, sys, unicodedata
from pathlib import Path
from gwt_siblings import Tree as _SiblingTree, LIVING_FROM, direct_ancestors, load_dump, surname_of, year_of

try:
    from gwt_core.rules import _s, latest_year, load_locale
except ModuleNotFoundError:  # Running from a checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'core'))
    from gwt_core.rules import _s, latest_year, load_locale


def own_refs(person):
    return (ref for ref in person.get('event_ref_list') or [] if _s(ref.get('role')) in ('', 'Primary'))


def _upper_year(event):
    date = event.get('date') or {}
    if not date.get('dateval') and date.get('year'):
        date = dict(date, dateval=[0, 0, year_of(event), False])
    try:
        return int(latest_year(date) or 0)
    except (TypeError, ValueError, OverflowError):
        return 0


class Tree(_SiblingTree):
    """Use the subject's own events for this report, without changing other local tools."""

    def own_events(self, person):
        for ref in own_refs(person):
            event = self.events.get(ref.get('ref'))
            if event:
                yield event

    def event_years(self, person, kinds):
        return [(_s(event.get('type')), year_of(event)) for event in self.own_events(person)
                if _s(event.get('type')) in kinds]

    def living(self, person):
        if self.event_years(person, DEATHS):
            return False
        birth = min((year for event in self.own_events(person)
                     if _s(event.get('type')) in BIRTHS and (year := _upper_year(event))), default=None)
        if birth:
            return birth >= LIVING_FROM
        if person.get('private'):
            return True
        return not any(0 < _upper_year(event) < LIVING_FROM for event in self.own_events(person))


DEATHS = ('Death', 'Burial')
BIRTHS = ('Birth', 'Baptism', 'Christening')
ANCHORS = ('madre', 'padre', 'hijo de', 'hija de', 'fils de', 'fille de')
MIN_PARENT = 12  # a younger "parent" is a misread number, not a window
MAX_AGE = 110
WIDEN = 5  # the years each side of the strict window that a book search asks for

R_YEARS = re.compile(r"([a-z][a-z .'\-]{0,79}?)[\s,]*\(?(\d{1,3})\s*(?:anos|ans)\b")
R_COMMA = re.compile(r"([a-z][a-z .'\-]{0,79}?),\s*(\d{1,3})\s*,")
R_EDAD = re.compile(r"\bedad\s*(?:de\s*)?(\d{1,3})(?!\d)")
R_AGE = re.compile(r"\bage\s+de\s+(\d{1,3})(?!\d)")
BEFORE = re.compile(r"([a-z][a-z .'\-]{0,79}?)(?:\s+de)?\s*$")  # the words before an "edad N" or "age de N"
SENTENCE_PERIOD = re.compile(r"\.(?=\s|$)")
NAME_TITLES = frozenset({'d.', 'm.', 'sr.', 'sra.', 'dna.', 'dr.', 'dra.', 'pbro.', 'mme.', 'mlle.', 'rev.'})
DOTTED_WORD = re.compile(r"\b[a-z]+$")
ABBREVIATED_QUALIFIER = re.compile(r"\b(?:labr|vec|cultiv|domic|empl)$")
CLAUSE_END = re.compile(r";|\b(?:declaro|declarante|compareci\w*|presente|testigos?|padrinos?|madrinas?)\b")
REL_WORDS = re.compile(
    r'\b(?:espos[ao](?:\s+de)?|mujer|marido|viud[ao](?:\s+de)?'
    r'|niet[oa](?:\s+de)?|abuel[oa]s?|natural|vecin[oa]|con'
    r'|maire|oficial|testigo|declarante)\b')  # a relation or office: the name after it is a relative's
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


def explicit_age_prefix(flat, at):
    """Find a possible name before an explicit age without crossing a sentence period."""
    begin = 0
    for stop in SENTENCE_PERIOD.finditer(flat, begin, at):
        word = DOTTED_WORD.search(flat, begin, stop.start())
        if word and (len(word[0]) == 1 or word[0] + '.' in NAME_TITLES) and flat[stop.end():at].strip():
            continue  # an initial or abbreviated title inside a name is not a sentence break
        if ABBREVIATED_QUALIFIER.search(flat, begin, stop.start()):
            continue  # an abbreviated occupation or residence is not proof of a new sentence
        begin = stop.end()
    return BEFORE.search(flat, begin, at)


def folded(*pairs):
    """The folded locale words under each (section, key) of the acts' languages."""
    return {fold_map(w)[0] for code in LANGS for sec, key in pairs for w in load_locale(code)[sec][key]}


def words_of(*pairs):
    """The folded locale words under each (section, key), longest first, as one regex alternation."""
    return '|'.join(sorted(map(re.escape, folded(*pairs)), key=len, reverse=True))


# Mixed text can use an English unit after a Spanish/French age label. A whole
# unit after the number leaves an occupation such as «mesonero» alone.
SUBYEAR_WORDS = {fold_map(w)[0] for code in (*LANGS, 'en')
                 for w in load_locale(code)['age_units']['subyear']}
SHORT_UNIT = re.compile(r"\s*(?:" + '|'.join(sorted(map(re.escape, SUBYEAR_WORDS), key=lambda w: (-len(w), w))) + r")\b")


PARTY = re.compile(r"\b(?:" + words_of(('roles', 'witness'), ('roles', 'godparent'), ('acts', 'party')) + r")\b")
LEAD = re.compile(r" (?:el|la|los|las|le|les|" + words_of(('acts', 'honorifics')) + r")\.?(?= )")  # «testigo el D. Juan»
STEMS = {w[:max(4, min(5, len(w) - 1))] for w in folded(('events', 'death'), ('events', 'burial'))}  # «sepultado»
BODY = 'cadaver cuerpo restos obito deceso exequias funera corps obseques trepas'.split()  # the dead, not in [events]
DEATH = re.compile(r"\b(?:" + '|'.join(sorted(map(re.escape, STEMS | set(BODY)), key=len, reverse=True)) + r")\w*")
WORD = re.compile(r"[^\W\d_]+")
LINKS = frozenset('y e et i de del la las los le les du des da das do dos van von'.split())  # «Pedro de la Vega»
CLAUSE_WORD = re.compile(r"\b(?:el|la|los|las|lo|al|del|le|les|l|du|des|au|aux"
                         r"|que|quien|quienes|cual|cuyo|cuya|qui|lequel|laquelle|dont)\b")  # «que vio el cuerpo»
BREAK = re.compile(r"\n|[()\[\]/|\u2013\u2014]|\s-\s")  # a new line, bracket, slash, bar or dash ends the party's reach
FACTS = re.compile(r"\b(?:" + words_of(('acts', 'deceased_facts')) + r")(?!\w*dora?s?\b)\w*")  # «sacramentado», «testó»: the deceased; «amortajador» is a trade


def own_words(person):
    """The folded words of every name the tree holds for a person, but the particles («de», «la»)."""
    names = [person.get('primary_name') or {}] + list(person.get('alternate_names') or [])
    raw = ' '.join(str(n.get(k) or '') for n in names for k in ('first_name', 'call', 'nick'))
    raw += ' ' + ' '.join(str(s.get('surname') or '') for n in names for s in n.get('surname_list') or [])
    return frozenset(w for w in WORD.findall(fold_map(raw)[0]) if len(w) > 1 and w not in SKIP_WORDS)


def a_name(words):
    """Whether original-text words read as a person's name: capitalised words in mixed case, joined by particles."""
    return bool(words) and all(w[0].isupper() and any(c.islower() for c in w) or w in LINKS for w in words) \
        and words[0] not in LINKS


def party_age(text, flat, pos, at, own=frozenset()):
    """Whether a nameless age at folded index `at` is a party's: a witness, godparent or declarant word followed by a
    name («testigo Juan Ruiz, edad 40»), in the age's comma part or one of the two before it. The role word is in
    lower case or opens the text or a sentence («alias el Padrino Viejo» is a name); its comma part holds only
    the name, capitalised words in mixed case and particles («testigo Juan Ruiz declaró que...» speaks of someone
    else); a part between opens in lower case with no article, pronoun or relative word («labrador», not «que vio
    el cuerpo»); from the role word to the age there is no word of the deceased's names (`own`), no ';', full
    stop, new line, slash, bar, dash or bracket, and no word for the death or the dead («sepultado», «cadáver»); and
    after the name's comma part no word about the deceased («sacramentado», «testó»)."""
    commas = [i for i in range(at) if flat[i] == ',']
    begin = commas[-3] + 1 if len(commas) >= 3 else 0
    for role in PARTY.finditer(flat, begin, at):
        if own & set(WORD.findall(flat[role.start():at])):
            continue  # «el declarante Juan Ruiz declaró que Delmor Quarvan, edad 70»: the deceased is named
        before = text[:pos[role.start()]].rstrip(' \t')
        if text[pos[role.start()]].isupper() and before and before[-1] not in '.;\n':
            continue  # «alias el Padrino Viejo», «Delmor Testigo Quarvan»: a capitalised role word inside is a name
        name = role.end()
        while (lead := LEAD.match(flat, name)):
            name = lead.end()
        cuts = [i for i in commas if i >= name]
        end = cuts[0] if cuts else at
        if not (flat[name:name + 1] == ' ' and a_name(WORD.findall(text[pos[name + 1]:pos[end]]))):
            continue  # «testigos de esta villa», «TESTIGOS DE ESTA VILLA», «testigo Juan Ruiz vio el cadaver»
        between = flat[name:at]
        if re.search(r'[;.]', between) or DEATH.search(between) or BREAK.search(text[pos[name]:pos[at]]):
            continue  # «testigo Juan Ruiz. Delmor Quarvan, edad 70»
        if FACTS.search(flat[end:at]):
            continue  # «testigo Juan Ruiz, sacramentado, edad 70»: what follows the name speaks of the deceased
        middle = flat[cuts[0] + 1:cuts[1]] if len(cuts) == 2 else ''
        word = WORD.search(middle)
        if word and (not text[pos[cuts[0] + 1 + word.start()]].islower() or CLAUSE_WORD.search(middle)):
            continue  # «testigo Juan Ruiz, Delmor Quarvan, edad 70», «..., que vio el cuerpo, edad 70»
        return True
    return False


def mentions(text, own=frozenset(), *, rejected=None):
    """[dict(name, age, quote, at)] of every age mention in a free-text description, no number twice. `own`: the
    folded words of the deceased's names, which keep a nameless age that a party word would otherwise take.
    An optional `rejected` list receives fixed codes, never text, for party-shaped ages discarded here."""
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
            if SHORT_UNIT.match(flat, num_end):
                continue  # a number of months, weeks, days or hours gives no year window
            span = (m.start(2) if named else m.start(1), m.end(2) if named else m.end(1))
            if any(span[0] < u[1] and u[0] < span[1] for u in used):
                continue  # one number, one mention ("edad de 37 anos" is a single age)
            start = m.start(0)
            name = ''
            before = None if named else explicit_age_prefix(flat, start)
            if named or before:
                raw, raw_at = (m.group(1), m.start(1)) if named else (before.group(1), before.start(1))
                keep = re.split(r'(?:^| )(?:y|et)(?: de)? ', raw)[-1]  # the age belongs to the nearest name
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
            if not named and not name and party_age(text, flat, pos, m.start(0), own):
                if rejected is not None:
                    rejected.append('party_age_unattributed')
                continue  # «testigo Juan Ruiz, edad 40» is the witness's age, not the deceased's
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
    names = [w for w in words[:cut] if w not in SKIP_WORDS]
    if len(names) > 1 and names[0] in NAME_TITLES:
        names = names[1:]  # skip a title only when there is still a given name to check
    given = names[0] if names else ''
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


def windows_for(tree, pid, *, rejected=None):
    """[dict(edad, anio, quote, acto)] of the age mentions that point at the birth of one person."""
    person = tree.people[pid]
    out = []
    review_seen = set()
    for ref in own_refs(person):
        handle = ref.get('ref')
        event = tree.events.get(handle)
        if event and _s(event.get('type')) in DEATHS and year_of(event):
            visible = not (person.get('private') or ref.get('private') or event.get('private'))
            collect = rejected is not None and visible and handle not in review_seen
            if collect:
                review_seen.add(handle)  # deduplicate notices only; preserve the existing window calculation
            found = mentions(event.get('description'), own_words(person), rejected=rejected if collect else None)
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


def rows_for(tree, root, max_gen, *, review=None):
    """[dict(...)] one per direct ancestor with at least one age mention."""
    out = []
    for pid, gen in sorted(direct_ancestors(tree, root, max_gen).items(), key=lambda kv: (kv[1], kv[0])):
        person = tree.people[pid]
        if tree.living(person):
            continue
        rejected = [] if review is not None else None
        found = windows_for(tree, pid, rejected=rejected)
        if rejected:
            review.append(dict(person=pid, gen=gen, reason='party_age_unattributed', mentions=len(rejected)))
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
    ap.add_argument('--root', default='P000001', help='the person whose direct ancestors are read (default P000001)')
    ap.add_argument('--max-gen', type=int, default=30, help='how many generations to walk (default 30)')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--review-ambiguous', action='store_true', help='list counts of unattributed death-act ages (JSON only)')
    args = ap.parse_args(argv)
    if args.review_ambiguous and not args.json:
        ap.error('--review-ambiguous requires --json')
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
    review = [] if args.review_ambiguous else None
    rows = rows_for(tree, args.root, args.max_gen, review=review)
    if args.json:
        result = dict(indicio=True, rows=rows)
        if review is not None:
            result['review_only'] = review
        print(json.dumps(result, indent=1))
    else:
        print('person\tgen\tnacimiento_arbol\timplicado\tbuscar\tfuentes\testado\tejemplo\tindicio')
        for row in rows:
            print(f"{row['person']}\t{row['gen']}\t{row['arbol']}\t{row['implicado']}\t{row['buscar']}\t"
                  f"{row['fuentes']}\t{row['estado']}\t{row['ejemplo']}\tindicio")
        print(f'# {len(rows)} ancestor(s) with an age window', file=sys.stderr)
    return 0 if rows else 1


if __name__ == '__main__':
    sys.exit(main())
