#!/usr/bin/env python3
"""gwt-consulta: ask a Gramps Web dump what is already there, read-only, offline.

Before any search, ask the tree: is this person, couple or act already there? This prints a person's card
(name, birth and death, parents, spouses, children, and the acts cited on their events), the people who carry
a surname, or two people's cards, from a `gwt-check` dump. It never touches the server or a site. Possibly
living people are never described: only "ID (posiblemente vivo)", with no events, no year and no relatives,
as in gwt-siblings.

  gwt-consulta --dump dump.json[.gz] --persona I0001 [--json]
  gwt-consulta --dump dump.json[.gz] --apellido Garcia
  gwt-consulta --dump dump.json[.gz] --pareja I0001 I0002      (the two must share a family in the dump)

Exit 0 when something is found, 1 when nothing matches, 2 on bad input. Standard library only.
"""
import argparse, sys, unicodedata
from gwt_siblings import Tree, load_dump, year_of

def fold(text):
    text = unicodedata.normalize('NFD', (text or '').lower())
    return ''.join(c for c in text if unicodedata.category(c) != 'Mn').strip()

def name_of(person):
    name = person.get('primary_name') or {}
    first = (name.get('first_name') or '').strip()
    surnames = ' '.join((s.get('surname') or '').strip() for s in name.get('surname_list', []) if s.get('surname'))
    return (first + ' ' + surnames).strip()

def shown(tree, person):
    """The name to print, or the redaction mark for someone possibly alive."""
    return name_of(person) if not tree.living(person) else '(posiblemente vivo)'

class Consulta:
    def __init__(self, objs):
        self.tree = Tree(objs)
        self.events = self.tree.events
        self.places = {p['handle']: p for p in objs.get('places', [])}
        self.citations = {c['handle']: c for c in objs.get('citations', [])}
        self.sources = {s['handle']: s for s in objs.get('sources', [])}

    def place_of(self, event):
        place = self.places.get(event.get('place') or '')
        if not place:
            return ''
        name = place.get('name')
        return (name.get('value') if isinstance(name, dict) else name) or place.get('title') or ''

    def acts_of(self, event):
        out = []
        for handle in event.get('citation_list', []):
            cite = self.citations.get(handle)
            if not cite:
                continue
            source = self.sources.get(cite.get('source_handle') or '', {})
            out.append(((source.get('title') or '').strip(), (cite.get('page') or '').strip()))
        return out

    def event_line(self, event):
        year = year_of(event)
        line = f'{event.get("type")}\t{year or ""}\t{self.place_of(event)}'
        acts = [' / '.join(p for p in act if p) for act in self.acts_of(event)]
        return line + ('\t' + '; '.join(a for a in acts if a) if any(acts) else '')

    def other_of(self, handle):
        tree = self.tree
        return tree.people.get(tree.by_handle.get(handle or '') or '')

    def card_row(self, label, other):
        return f'\t{label}\t{other["gramps_id"]}\t{shown(self.tree, other)}'

    def parent_rows(self, person):
        rows = []
        for handle in person.get('parent_family_list', []):
            family = self.tree.families.get(handle) or {}
            for role in ('father_handle', 'mother_handle'):
                other = self.other_of(family.get(role))
                if other:
                    rows.append(self.card_row('padre/madre', other))
        return rows

    def wedding_rows(self, family):
        rows = []
        for ref in family.get('event_ref_list', []):
            event = self.events.get(ref.get('ref'))
            if event and str(event.get('type')) == 'Marriage':
                rows.append('\tboda\t' + self.event_line(event).split('\t', 1)[1])
        return rows

    def family_rows(self, pid, person):
        rows = []
        for family in self.tree.spouse_families(person):
            for role in ('father_handle', 'mother_handle'):
                other = self.other_of(family.get(role))
                if other and other['gramps_id'] != pid:
                    rows.append(self.card_row('pareja', other))
            rows += self.wedding_rows(family)
            for child in family.get('child_ref_list', []):
                other = self.other_of(child.get('ref'))
                if other:
                    rows.append(self.card_row('hijo/a', other))
        return rows

    def person_card(self, pid):
        tree = self.tree
        person = tree.people.get(pid)
        if person is None:
            return None
        lines = [f'{pid}\t{shown(tree, person)}']
        if tree.living(person):
            return lines
        for ref in person.get('event_ref_list', []):
            event = self.events.get(ref.get('ref'))
            if event:
                lines.append('\t' + self.event_line(event))
        return lines + self.parent_rows(person) + self.family_rows(pid, person)

    def are_spouses(self, one, two):
        """True when a family of the dump lists both people as its two spouses."""
        tree = self.tree
        for family in tree.families.values():
            spouses = {tree.by_handle.get(family.get('father_handle') or ''),
                       tree.by_handle.get(family.get('mother_handle') or '')}
            if {one, two} <= spouses and one != two:
                return True
        return False

    def by_surname(self, apellido):
        want = fold(apellido)
        out = []
        for pid, person in sorted(self.tree.people.items()):
            surnames = ' '.join((s.get('surname') or '') for s in (person.get('primary_name') or {}).get('surname_list', []))
            if want and want in fold(surnames).split():
                out.append((pid, person))
        return out

def cmd_consulta(args):
    try:
        objs = load_dump(args.dump)
    except (ValueError, OSError) as exc:
        print(f'gwt-consulta: {exc}', file=sys.stderr)
        return 2
    consulta = Consulta(objs)
    tree = consulta.tree
    if args.persona:
        lines = consulta.person_card(args.persona)
        if lines is None:
            print(f'gwt-consulta: {args.persona} no está en el volcado', file=sys.stderr)
            return 1
        print('\n'.join(lines))
        return 0
    if args.apellido:
        rows = consulta.by_surname(args.apellido)
        for pid, person in rows:
            birth = '' if tree.living(person) else (tree.birth_year(person) or '')
            print(f'{pid}\t{shown(tree, person)}\t{birth}')
        print(f'{len(rows)} personas', file=sys.stderr)
        return 0 if rows else 1
    lines1, lines2 = consulta.person_card(args.pareja[0]), consulta.person_card(args.pareja[1])
    if lines1 is None or lines2 is None:
        print('gwt-consulta: uno de los dos no está en el volcado', file=sys.stderr)
        return 1
    if not consulta.are_spouses(*args.pareja):
        print('gwt-consulta: no comparten familia en el volcado; usa --persona con cada uno', file=sys.stderr)
        return 1
    print('\n'.join(lines1))
    print('\n'.join(lines2))
    return 0

def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-consulta', description=__doc__.splitlines()[0])
    ap.add_argument('--dump', required=True)
    ap.add_argument('--persona')
    ap.add_argument('--apellido')
    ap.add_argument('--pareja', nargs=2, metavar=('ID1', 'ID2'))
    args = ap.parse_args(argv)
    chosen = sum(1 for v in (args.persona, args.apellido, args.pareja) if v)
    if chosen != 1:
        print('gwt-consulta: uno de --persona, --apellido o --pareja', file=sys.stderr)
        return 2
    return cmd_consulta(args)

if __name__ == '__main__':
    sys.exit(main())
