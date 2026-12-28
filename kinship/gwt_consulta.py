#!/usr/bin/env python3
"""gwt-consulta: ask a Gramps Web dump what is already there, read-only, offline.

Before any search, ask the tree: is this person, couple or act already there? This prints a person's card
(name, birth and death, parents, spouses, children, and the acts cited on their events), the people who carry
a surname, or two people's cards, from a `gwt-check` dump. It never touches the server or a site. Possibly
living people are never described: only "ID (posiblemente vivo)", with no events, no year and no relatives,
as in gwt-siblings.

  gwt-consulta --dump dump.json[.gz] --persona I0001 [--json]
  gwt-consulta --dump dump.json[.gz] --apellido Garcia [--variantes variantes.json]
      --variantes reads a JSON object of surname: [spellings] (the gwt-fsindex format) and also lists people
      who carry any spelling of the surname asked for; the table key ignores case and accents.
  gwt-consulta --dump dump.json[.gz] --pareja I0001 I0002      (the two must share a family in the dump)
  gwt-consulta --dump dump.json[.gz] --ancestro I0001 [--raiz P000001]
      DIRECTO (an ancestor of the root), COLATERAL (shares an ancestor with it), DESCENDIENTE or SIN CONEXION,
      with the chain of families from the root. A possibly living person gets only the mark.

  gwt-consulta --dump dump.json[.gz] --homonimos ["Ana Inventada"]
      before naming somebody: every person with that name, or every repeated name, with years, place,
      parents and spouses. It decides nothing about identity.

Exit 0 when something is found, 1 when nothing matches, 2 on bad input. Standard library only.
"""
import argparse, json, sys, unicodedata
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

    def anchors(self, person):
        """What tells this person from a namesake: years, birth place, parents and spouses. Never for the living."""
        tree = self.tree
        if self.tree.living(person):
            return f'\t{person["gramps_id"]}\t(posiblemente vivo)'
        years = {kind: y for kind, y in reversed(tree.event_years(person, ('Birth', 'Baptism', 'Death', 'Burial'))) if y}
        born, died = years.get('Birth') or years.get('Baptism'), years.get('Death') or years.get('Burial')
        place = next((self.place_of(e) for ref in person.get('event_ref_list', [])
                      for e in [self.events.get(ref.get('ref'))]
                      if e and str(e.get('type')) in ('Birth', 'Baptism') and self.place_of(e)), '')
        parents, spouses = [], []
        for h in person.get('parent_family_list', []):
            fam = tree.families.get(h) or {}
            parents += [self.other_of(fam.get(k)) for k in ('father_handle', 'mother_handle')]
        for fam in tree.spouse_families(person):
            spouses += [o for o in (self.other_of(fam.get(k)) for k in ('father_handle', 'mother_handle'))
                        if o and o is not person]
        kin = lambda rows: '; '.join(f'{o["gramps_id"]} {shown(tree, o)}' for o in rows if o) or '-'
        return (f'\t{person["gramps_id"]}\t{born or "?"}-{died or "?"}\t{place or "-"}'
                f'\tpadres: {kin(parents)}\tparejas: {kin(spouses)}')

    def homonyms(self, wanted):
        """Without a name, every full name two or more people carry; with one, everybody who carries all its words."""
        words = set(fold(wanted).split())
        groups = {}
        for person in self.tree.people.values():
            key = fold(name_of(person))
            if key and words <= set(key.split()):
                groups.setdefault(key, []).append(person)
        lines = []
        for key, people in sorted(groups.items()):
            if not words and len(people) < 2:
                continue
            public = [p for p in people if not self.tree.living(p)]
            if not words and not public:
                continue  # a name only the possibly living carry is not printed
            title = name_of(public[0]) if public else wanted
            lines.append(f'{title}: {len(people)} persona(s)')
            lines += [self.anchors(p) for p in sorted(people, key=lambda p: p['gramps_id'])]
        return lines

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

    def parents_of(self, pid):
        """[(family gramps id or handle, parent id)] one step up from the person, father then mother."""
        person = self.tree.people.get(pid) or {}
        out = []
        for handle in person.get('parent_family_list', []):
            family = self.tree.families.get(handle)
            if not family:
                continue
            label = family.get('gramps_id') or handle
            for key in ('father_handle', 'mother_handle'):
                parent = self.tree.by_handle.get(family.get(key) or '')
                if parent:
                    out.append((label, parent))
        return out

    def ancestry(self, pid):
        """{ancestor id: chain} for every ancestor of pid, pid itself included with an empty chain. A chain is the
        list of (family, ancestor) steps going up; the first, shortest way found wins."""
        found = {pid: []}
        queue = [pid]
        while queue:
            here = queue.pop(0)
            for family, parent in self.parents_of(here):
                if parent not in found:
                    found[parent] = found[here] + [(family, parent)]
                    queue.append(parent)
        return found

    def relation(self, pid, root):
        """(label, up chain from the root, down chain to the person) against the root.
        Labels: RAIZ, DIRECTO, DESCENDIENTE, COLATERAL, SIN CONEXION."""
        if pid == root:
            return 'RAIZ', [], []
        mine, theirs = self.ancestry(pid), self.ancestry(root)
        if pid in theirs:
            return 'DIRECTO', theirs[pid], []
        if root in mine:
            return 'DESCENDIENTE', [], mine[root]
        common = [a for a in mine if a in theirs]
        if not common:
            return 'SIN CONEXION', [], []
        best = min(common, key=lambda a: (len(mine[a]) + len(theirs[a]), a))
        return 'COLATERAL', theirs[best], mine[best]

    def chain_text(self, pid, root, label, up, down):
        tree = self.tree

        def node(i):
            return f'{i} (posiblemente vivo)' if tree.living(tree.people[i]) else i
        parts = [node(root)]
        for family, parent in up:
            parts += [family, node(parent)]
        if label in ('COLATERAL', 'DESCENDIENTE'):
            # the down chain runs from the person up; print it from the top down, one family and one person per step
            steps = list(reversed(down))
            below = [step[1] for step in steps[1:]] + [pid]
            for (family, _), person in zip(steps, below):
                parts += [family, node(person)]
        return ' > '.join(parts)

    def by_surname(self, apellido):
        want = fold(apellido)
        out = []
        for pid, person in sorted(self.tree.people.items()):
            surnames = ' '.join((s.get('surname') or '') for s in (person.get('primary_name') or {}).get('surname_list', []))
            if want and want in fold(surnames).split():
                out.append((pid, person))
        return out

    def by_surname_variants(self, apellido, variants):
        spellings = [apellido]
        for key, listed in variants.items():
            if fold(key) == fold(apellido):
                spellings += listed
        found = {}
        for spelling in spellings:
            found.update(self.by_surname(spelling))
        return sorted(found.items())

def read_variants(path):
    """The spellings table {surname: [spellings]}, or None after printing why it cannot be used."""
    try:
        with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f'gwt-consulta: {path}: {exc}', file=sys.stderr)
        return None
    if not isinstance(data, dict) or not all(isinstance(v, list) and all(isinstance(x, str) for x in v) for v in data.values()):
        print(f'gwt-consulta: {path}: want a JSON object of surname: [spellings]', file=sys.stderr)
        return None
    return data

def cmd_consulta(args):
    variants = None
    if args.variantes:
        if not args.apellido:
            print('gwt-consulta: --variantes solo va con --apellido', file=sys.stderr)
            return 2
        variants = read_variants(args.variantes)
        if variants is None:
            return 2
    try:
        objs = load_dump(args.dump)
    except (ValueError, OSError) as exc:
        print(f'gwt-consulta: {exc}', file=sys.stderr)
        return 2
    consulta = Consulta(objs)
    tree = consulta.tree
    if args.homonimos is not None:
        lines = consulta.homonyms(args.homonimos)
        if not lines:
            print('gwt-consulta: ningún nombre repetido' if not args.homonimos else
                  f'gwt-consulta: nadie en el volcado se llama así: {args.homonimos}', file=sys.stderr)
            return 1
        print('\n'.join(lines))
        return 0
    if args.persona:
        lines = consulta.person_card(args.persona)
        if lines is None:
            print(f'gwt-consulta: {args.persona} no está en el volcado', file=sys.stderr)
            return 1
        print('\n'.join(lines))
        return 0
    if args.ancestro:
        for pid in (args.ancestro, args.raiz):
            if pid not in tree.people:
                print(f'gwt-consulta: {pid} no está en el volcado', file=sys.stderr)
                return 1
        if tree.living(tree.people[args.ancestro]):
            print(f'{args.ancestro} (posiblemente vivo)')
            return 0
        label, up, down = consulta.relation(args.ancestro, args.raiz)
        if label == 'SIN CONEXION':
            print(f'{args.ancestro}\t{label}')
            return 1
        print(f'{args.ancestro}\t{label}\t{consulta.chain_text(args.ancestro, args.raiz, label, up, down)}')
        return 0
    if args.apellido:
        rows = consulta.by_surname_variants(args.apellido, variants or {})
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
    ap.add_argument('--homonimos', nargs='?', const='', metavar='NOMBRE',
                    help='people sharing a name, with what tells them apart; without NOMBRE, every repeated name')
    ap.add_argument('--apellido')
    ap.add_argument('--variantes', metavar='FILE', help='JSON object of surname: [spellings]; with --apellido, also match those spellings')
    ap.add_argument('--pareja', nargs=2, metavar=('ID1', 'ID2'))
    ap.add_argument('--ancestro', metavar='ID')
    ap.add_argument('--raiz', default='P000001', metavar='ID', help='the person the relation is measured from (default P000001)')
    args = ap.parse_args(argv)
    chosen = sum(1 for v in (args.persona, args.apellido, args.pareja, args.ancestro) if v) + (args.homonimos is not None)
    if chosen != 1:
        print('gwt-consulta: uno de --persona, --apellido, --pareja, --ancestro o --homonimos', file=sys.stderr)
        return 2
    return cmd_consulta(args)

if __name__ == '__main__':
    sys.exit(main())
