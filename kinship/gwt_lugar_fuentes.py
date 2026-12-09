#!/usr/bin/env python3
"""gwt-lugar-fuentes: places the tree already writes down but has not loaded. For each direct ancestor of `--root`
with no place of birth or baptism, it looks at the children, spouses and brothers and sisters whose own birth, baptism
or christening has NO place but has a citation or a note that writes one ("natural de X", "bautizado en X", or a place
the tree already knows), and prints that place, so the places can be loaded first and gwt-lugar then has support.
The birth sources of the ancestor himself are read as well and printed with relacion propio: a hint, never a support.
The marriage events of the families of those relatives, and of the ancestor himself, are read the same way: the
citation of the wedding of a child often writes the place.
Offline and read-only, from a `gwt-check` dump; it writes nothing and never changes the tree. Possibly living people
are skipped, as a subject and as a relative.

  gwt-lugar-fuentes --dump dump.json[.gz] [--root P000001] [--max-gen 30] [--json]

TSV `person gen pariente relacion lugar via conocido indicio tipo_frase`: `person` is the ancestor, `pariente` the
relative whose birth event carries the text, `relacion` propio, hijo, conyuge or hermano, `via` cita or nota, `conocido`
si when the tree already has a place with that name. `tipo_frase` says how the place is written: natural (natural de,
nacido en, oriundo de), bautizado, vecino, mencion (a known place named without a birth phrase) or boda (the text of a
marriage: where the couple lived, not where anyone was born). Every row is an indicio: the text is read by a pattern, a
person must check the source before loading the place. Exit 0 when a row is printed, 1 when none, 2 on bad input."""
import argparse, json, re, sys
from gwt_siblings import Tree, direct_ancestors, fold, load_dump
from gwt_lugar import BIRTHS, birth_place, old_direct, place_name, relatives

STOP = r"\s,;.()\u00bb\u00ab\"'"   # the end of a place: a space, punctuation, a bracket or a closing quotation mark
OPENING = r"\u00ab\"'"   # an opening quotation mark before the place: it is read but never kept
NAME = r"[A-Z][^" + STOP + r"]*(?:\s+(?:(?:de|del|la|las|los|el)\s+)*[A-Z][^" + STOP + r"]*)*"
WRITTEN = re.compile(r"(?:natural|naturales|nacid[oa]|bautizad[oa]|vecin[oa]|oriund[oa])\s+(?:de|en)\s+(?:(?:la|el|los|las)\s+)?[" + OPENING + r"]?(" + NAME + ")")


def text_of(obj):
    """The text of a note or a citation: a plain string, or {'string': ...} or {'text': {'string': ...}}."""
    for key in ('text', 'page', 'string'):
        value = (obj or {}).get(key)
        if isinstance(value, dict):
            value = value.get('string')
        if isinstance(value, str) and value.strip():
            return value
    return ''


def written_places(text, known):
    """[place] written in a text: the ones that follow a birth phrase, then the known places named in it as whole words."""
    found = []
    for match in WRITTEN.finditer(text):
        name = match.group(1).strip()
        if name and fold(name) not in [fold(f) for f in found]:
            found.append(name)
    folded = ' ' + fold(re.sub(r'[^\w\s]', ' ', text)) + ' '
    for name in known:
        if f' {fold(name)} ' in folded and fold(name) not in [fold(f) for f in found]:
            found.append(name)
    return found


def lookups(objs):
    """(places by handle, known place names, citations by handle, notes by handle)."""
    places = {p['handle']: p for p in objs.get('places', [])}
    known = sorted({place_name({'k': p}, {'place': 'k'}) for p in places.values()} - {''})
    return (places, known, {c['handle']: c for c in objs.get('citations', [])}, {n['handle']: n for n in objs.get('notes', [])})


def event_texts(event, citations, notes):
    """[(via, text)] of the citations and notes of one event."""
    out = [('cita', text_of(citations.get(h))) for h in event.get('citation_list', [])]
    out += [('nota', text_of(notes.get(h))) for h in event.get('note_list', [])]
    return [(via, text) for via, text in out if text]


def relative_rows(tree, tables, pid, other):
    """[(place, via)] written in the sources of the birth events of a relative who has no birth place."""
    places, known, citations, notes = tables
    person = tree.people[other]
    if birth_place(tree, places, person):
        return []
    out = []
    for ref in person.get('event_ref_list', []):
        event = tree.events.get(ref.get('ref'))
        if event and str(event.get('type')) in BIRTHS:
            for via, text in event_texts(event, citations, notes):
                out += [(name, via) for name in written_places(text, known)]
    return out


MARRIAGES = {'Marriage'}


def marriage_rows(tree, tables, pid, other, seen_events):
    """[(place, via)] written in the sources of the marriage events of the families of a relative with no birth
    place. A marriage already read through another relative (the own wedding of the ancestor is also the wedding of
    the spouse) is not read twice."""
    places, known, citations, notes = tables
    person = tree.people[other]
    placed = bool(birth_place(tree, places, person))
    out = []
    if placed:
        return out
    for fh in person.get('family_list', []):
        family = tree.families.get(fh)
        for ref in (family or {}).get('event_ref_list', []):
            event = tree.events.get(ref.get('ref'))
            if event and str(event.get('type')) in MARRIAGES:
                if ref.get('ref') in seen_events:
                    continue
                seen_events.add(ref.get('ref'))
                for via, text in event_texts(event, citations, notes):
                    out += [(name, via) for name in written_places(text, known)]
    return out


def row_dict(pid, gen, other, source, name, via, known):
    """One output row: an indicio, never a support."""
    return dict(person=pid, gen=gen, pariente=other, relacion=source, lugar=name, via=via,
                conocido=known_mark(name, known))


def own_rows(tree, tables, pid):
    """[(place, via)] written in the birth sources of the ancestor himself: a propio hint, never a support."""
    return relative_rows(tree, tables, pid, pid)


def known_mark(name, known):
    """'si' when the tree already has a place with that name, else 'no'."""
    return 'si' if fold(name) in {fold(k) for k in known} else 'no'


VERBS = re.compile(r"(bautizad[oa]|vecin[oa]|natural(?:es)?|nacid[oa]|oriund[oa])")


def phrase_kind(text, name):
    """natural, bautizado, vecino or mencion: the birth phrase that writes the place, when there is one."""
    for match in WRITTEN.finditer(text):
        if match.group(1).strip() == name:
            head = text[:match.start(1)]
            verbs = VERBS.findall(head)
            verb = verbs[-1] if verbs else ''
            if verb.startswith('bautizad'):
                return 'bautizado'
            if verb.startswith('vecin'):
                return 'vecino'
            return 'natural'
    return 'mencion'


def source_texts(tree, tables, pid):
    """[(text, via, marriage)] of the birth and marriage sources of a person with no birth place."""
    places, known, citations, notes = tables
    person = tree.people[pid]
    has_place = birth_place(tree, places, person)
    if has_place:
        return []
    out = []
    refs = [(r, False) for r in person.get('event_ref_list', [])]
    for fh in list(person.get('family_list', [])):
        family = tree.families.get(fh)
        refs += [(r, True) for r in (family or {}).get('event_ref_list', [])]
    for ref, marriage in refs:
        event = tree.events.get(ref.get('ref'))
        if event is None:
            continue
        kind = str(event.get('type'))
        wanted = kind in MARRIAGES if marriage else kind in BIRTHS
        if wanted:
            out += [(text, via, marriage) for via, text in event_texts(event, citations, notes)]
    return out


def kind_of(tables, texts, name, via):
    """The tipo_frase of one row: boda from a marriage source, else the birth phrase, else mencion. A place written
    in a birth source and in a marriage source alike is read from the birth source, the stronger hint."""
    known = tables[1]
    kinds = []
    for text, row_via, marriage in texts:
        if row_via == via and name in written_places(text, known):
            kinds.append('boda' if marriage else phrase_kind(text, name))
    return kinds[0] if kinds else 'mencion'


def with_kinds(tree, tables, rows):
    """The rows with their tipo_frase: the text that wrote each place says how it was written."""
    cache = {}
    out = []
    for row in rows:
        other = row['pariente']
        if other not in cache:
            cache[other] = source_texts(tree, tables, other)
        out.append(dict(row, tipo_frase=kind_of(tables, cache[other], row['lugar'], row['via'])))
    return out


def rows_for(tree, tables, root, max_gen):
    places, known = tables[0], tables[1]
    out = []
    for pid, gen in sorted(direct_ancestors(tree, root, max_gen).items(), key=lambda kv: (kv[1], kv[0])):
        person = tree.people[pid]
        if tree.living(person) or birth_place(tree, places, person):
            if not old_direct(tree, person, gen) or birth_place(tree, places, person):
                continue  # living, or a place already known; an old direct with no events and no place is listed
        seen = set()
        for name, via in own_rows(tree, tables, pid):
            out.append(dict(person=pid, gen=gen, pariente=pid, relacion='propio', lugar=name, via=via,
                            conocido=known_mark(name, known)))
        marriages_seen = set()
        for name, via in marriage_rows(tree, tables, pid, pid, marriages_seen):
            out.append(row_dict(pid, gen, pid, 'propio', name, via, known))
        for source, other in relatives(tree, pid):
            if tree.living(tree.people[other]) or other in seen:
                continue
            seen.add(other)
            for name, via in relative_rows(tree, tables, pid, other):
                out.append(dict(person=pid, gen=gen, pariente=other, relacion=source, lugar=name, via=via,
                                conocido='si' if fold(name) in {fold(k) for k in known} else 'no'))
            for name, via in marriage_rows(tree, tables, pid, other, marriages_seen):
                out.append(row_dict(pid, gen, other, source, name, via, known))
    return with_kinds(tree, tables, out)


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-lugar-fuentes', description=__doc__.split('\n\n')[0])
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
        print(f'gwt-lugar-fuentes: {exc}', file=sys.stderr)
        return 2
    rows = rows_for(tree, lookups(objs), args.root, args.max_gen)
    if args.json:
        print(json.dumps(dict(indicio=True, rows=[dict(r, indicio=True) for r in rows]), indent=1))
    else:
        print('person\tgen\tpariente\trelacion\tlugar\tvia\tconocido\tindicio\ttipo_frase')
        for r in rows:
            print(f"{r['person']}\t{r['gen']}\t{r['pariente']}\t{r['relacion']}\t{r['lugar']}\t{r['via']}\t{r['conocido']}\tindicio\t{r['tipo_frase']}")
        print(f'# {len({r["person"] for r in rows})} ancestor(s) with a place written in a relative\'s sources', file=sys.stderr)
    return 0 if rows else 1


if __name__ == '__main__':
    sys.exit(main())
