"""Offline, read-only birth and death years for direct ancestors that have none, with the rule used and how many
people each rule newly colours. An estimate is a hint for a chart colour or a search, never a fact. No tree writes."""
import datetime
import json
import re
import statistics
from functools import cached_property
import gwt_report as R
import gwt_pedigree_reports as P

MARRIAGE_AGE = 25
CHILDBIRTH_AGE = 25
PARENT_AGE = 30
GODPARENT_AGE = 15
PARENT_MIN_AGE = 14   # a parent is at least this old at a child's birth
MAX_AGE = 110         # nobody is buried older than this
POSTHUMOUS_YEARS = 1  # a birth at most this long after the father's death (~300 days, in whole years)
BAPTISM_TYPES = ('Baptism', 'Christening')
BURIAL_TYPES = ('Burial', 'Cremation')
GODPARENT_ROLES = ('padrino', 'madrina', 'godparent')
BIRTH_RULES = ('baptism', 'age-in-act', 'siblings', 'marriage-25', 'child-25', 'parents-30', 'padrino', 'event-25')
DEATH_RULES = ('burial', 'last-event', 'children-born', 'padrino-alive')
RULE_TEXT = {
    'baptism': 'the baptism or christening year',
    'age-in-act': 'the death or burial year minus the age written in the act',
    'siblings': 'the median birth or baptism year of the dated siblings',
    'marriage-25': 'the earliest own marriage year minus 25',
    'child-25': 'the earliest child birth or baptism year minus 25',
    'parents-30': 'the mean of the parents birth years plus 30',
    'padrino': 'the earliest baptism as godparent minus 15 (born before)',
    'event-25': 'the earliest own dated event year minus 25',
    'burial': 'the burial or cremation year',
    'last-event': 'the latest own dated event or marriage year (died after)',
    'children-born': 'the latest child birth or baptism year (died after)',
    'padrino-alive': 'the latest baptism as godparent (died after)',
}
AGE_ATTRIBUTE = 'Edad en acta'


def _type(event):
    return R.text_of(event.get('type'))


def own_events(T, person):
    """The person's own Primary events, each as (event, year or None)."""
    out = []
    for ref in person.get('event_ref_list') or []:
        event = T['events'].get(ref.get('ref'))
        if event and ref.get('role', 'Primary') == 'Primary':
            out.append((event, R.year_of(event)))
    return out


class RowEvidence:
    """Facts for one person in one already selected tree view; children's years stay lazy."""

    def __init__(self, tree, person):
        self.tree, self.person = tree, person

    @cached_property
    def own(self):
        return own_events(self.tree, self.person)

    @cached_property
    def kids(self):
        return born_years(self.tree, children(self.tree, self.person))

    @cached_property
    def age_with_event(self):
        return _select_age_in_act(self.own)


def _own(T, person, evidence):
    return own_events(T, person) if evidence is None else evidence.own


def _kids(T, person, evidence):
    return born_years(T, children(T, person)) if evidence is None else evidence.kids


def dated(T, person, types, *, evidence=None):
    return [y for e, y in _own(T, person, evidence) if y and _type(e) in types]


def visible(record, include_private):
    return isinstance(record, dict) and type(record.get('private', False)) is bool and (
        include_private or not record.get('private', False))


def list_items(value):
    return value if isinstance(value, list) else ()


def resolved_citation(T, handle, include_private):
    citation = T['citations'].get(handle) if isinstance(handle, str) else None
    if not visible(citation, include_private):
        return False
    source = citation.get('source_handle')
    return isinstance(source, str) and visible(T['sources'].get(source), include_private)


def date_class(T, person, kind, include_private=False, *, evidence=None):
    """acta (dated, cited), no-citation (dated, uncited) or none, from the Birth or Death event itself."""
    best = 'none'
    for event, year in _own(T, person, evidence):
        if _type(event) == kind and year:
            if any(resolved_citation(T, c, include_private) for c in list_items(event.get('citation_list'))):
                return 'acta'
            best = 'no-citation'
    return best


def family_events(T, person, kind):
    years = []
    for fh in person.get('family_list') or []:
        for ref in (T['families'].get(fh) or {}).get('event_ref_list') or []:
            event = T['events'].get(ref.get('ref'))
            if event and _type(event) == kind and R.year_of(event):
                years.append(R.year_of(event))
    return years


def children(T, person):
    out = []
    for fh in person.get('family_list') or []:
        for ref in (T['families'].get(fh) or {}).get('child_ref_list') or []:
            if ref.get('ref') in T['people']:
                out.append(T['people'][ref['ref']])
    return out


def parents(T, person):
    out = []
    for fh in person.get('parent_family_list') or []:
        fam = T['families'].get(fh) or {}
        for key in ('father_handle', 'mother_handle'):
            if fam.get(key) in T['people']:
                out.append(T['people'][fam[key]])
    return out


def siblings(T, person):
    out = []
    for fh in person.get('parent_family_list') or []:
        for ref in (T['families'].get(fh) or {}).get('child_ref_list') or []:
            if ref.get('ref') in T['people'] and ref['ref'] != person.get('handle'):
                out.append(T['people'][ref['ref']])
    return out


def _select_age_in_act(own):
    """The first accepted whole-number age on an own death or burial, with that event and its year, if any."""
    for event, year in own:
        if _type(event) not in ('Death',) + BURIAL_TYPES:
            continue
        for attr in event.get('attribute_list') or []:
            if R.text_of(attr.get('type')) == AGE_ATTRIBUTE:
                nums = re.findall(r'\d+', R.text_of(attr.get('value')))
                if len(nums) == 1 and 0 < int(nums[0]) < 110:
                    return year, int(nums[0]), event
    return None


def age_with_event(T, person, *, evidence=None):
    return _select_age_in_act(own_events(T, person)) if evidence is None else evidence.age_with_event


def age_in_act(T, person, *, evidence=None):
    """Project the existing (event year, age) pair without exposing the supporting event."""
    selected = age_with_event(T, person, evidence=evidence)
    return selected[:2] if selected else None


def born_years(T, people):
    """One year per person, the earliest of the birth, baptism or christening years, so a person who has both counts once."""
    years = (dated(T, p, ('Birth',) + BAPTISM_TYPES) for p in people)
    return [min(y) for y in years if y]


def godparent_events(T, person):
    """The dated baptisms where the person stands as godparent (Padrino, Madrina), each as (event, year):
    a godparent was alive that day and born at least GODPARENT_AGE years before it."""
    out = []
    for ref in person.get('event_ref_list') or []:
        event = T['events'].get(ref.get('ref'))
        role = (R.text_of(ref.get('role')) or '').lower()
        if event and role in GODPARENT_ROLES and _type(event) in BAPTISM_TYPES and R.year_of(event):
            out.append((event, R.year_of(event)))
    return out


def birth_age_in_act(T, person, *, evidence=None):
    found = age_in_act(T, person, evidence=evidence)
    return found[0] - found[1] if found and found[0] else None


def birth_parents(T, person):
    years = [y for p in parents(T, person) for y in dated(T, p, ('Birth',))]
    return round(statistics.mean(years)) + PARENT_AGE if years else None


def birth_candidates(T, person, *, evidence=None):
    """{rule: year} for every birth rule that applies, whatever the others say."""
    out = {}
    own = dated(T, person, BAPTISM_TYPES, evidence=evidence)
    sib = born_years(T, siblings(T, person))
    kids = _kids(T, person, evidence)
    every = [y for _, y in _own(T, person, evidence) if y]
    marriages = family_events(T, person, 'Marriage')
    god = [y for _, y in godparent_events(T, person)]
    values = {'baptism': min(own) if own else None, 'age-in-act': birth_age_in_act(T, person, evidence=evidence),
              'siblings': round(statistics.median(sib)) if sib else None,
              'marriage-25': min(marriages) - MARRIAGE_AGE if marriages else None,
              'child-25': min(kids) - CHILDBIRTH_AGE if kids else None,
              'parents-30': birth_parents(T, person),
              'padrino': min(god) - GODPARENT_AGE if god else None,
              'event-25': min(every) - MARRIAGE_AGE if every else None}
    for rule in BIRTH_RULES:
        if values[rule]:
            out[rule] = values[rule]
    return out


def death_candidates(T, person, *, evidence=None):
    out = {}
    burial = dated(T, person, BURIAL_TYPES, evidence=evidence)
    every = [y for _, y in _own(T, person, evidence) if y] + family_events(T, person, 'Marriage')
    kids = _kids(T, person, evidence)
    god = [y for _, y in godparent_events(T, person)]
    values = {'burial': min(burial) if burial else None, 'last-event': max(every) if every else None,
              'children-born': max(kids) if kids else None,
              'padrino-alive': max(god) if god else None}
    for rule in DEATH_RULES:
        if values[rule]:
            out[rule] = values[rule]
    return out


def father(T, person):
    """The father of the person's parent family, or None."""
    for fh in person.get('parent_family_list') or []:
        dad = T['people'].get((T['families'].get(fh) or {}).get('father_handle'))
        if dad:
            return dad
    return None


def birth_bounds(T, person, *, evidence=None):
    """Years a birth estimate must not pass, each named by what sets it: the births of the children (a parent is
    at least PARENT_MIN_AGE old then), the father's death (a posthumous birth within POSTHUMOUS_YEARS) and the
    person's own death or burial. A burial also bounds from below: nobody is buried older than MAX_AGE."""
    caps = {}
    kids = _kids(T, person, evidence)
    if kids:
        caps['a child'] = min(kids) - PARENT_MIN_AGE
    dad = father(T, person)
    gone = dated(T, dad, ('Death',) + BURIAL_TYPES) if dad else []
    if gone:
        caps["the father's death"] = min(gone) + POSTHUMOUS_YEARS
    end = dated(T, person, ('Death',) + BURIAL_TYPES, evidence=evidence)
    if end:
        caps['own death or burial'] = min(end)
    return caps


def bounded_births(T, person, candidates, *, evidence=None):
    """(kept, dropped): the candidates within birth_bounds and the burial age, and the rest with the reason."""
    caps = birth_bounds(T, person, evidence=evidence)
    burial = dated(T, person, BURIAL_TYPES, evidence=evidence)
    low = min(burial) - MAX_AGE if burial else None
    kept, dropped = {}, {}
    for rule, year in candidates.items():
        over = next((name for name, cap in caps.items() if year > cap), None)
        if over:
            dropped[rule] = (year, f'after {over}')
        elif low is not None and year < low:
            dropped[rule] = (year, f'more than {MAX_AGE} before the burial')
        else:
            kept[rule] = year
    return kept, dropped


def first_rule(candidates, order):
    return next(((rule, candidates[rule]) for rule in order if rule in candidates), None)


def person_row(T, person, generation, include_private=False):
    row = dict(person=person.get('gramps_id', person.get('handle')), generation=generation)
    evidence = RowEvidence(T, person)
    for kind, cands, order in (('birth', birth_candidates, BIRTH_RULES), ('death', death_candidates, DEATH_RULES)):
        cls = date_class(T, person, kind.capitalize(), include_private, evidence=evidence)
        entry = dict(cls=cls)
        if cls == 'none':
            candidates = cands(T, person, evidence=evidence)
            dropped = {}
            if kind == 'birth':
                candidates, dropped = bounded_births(T, person, candidates, evidence=evidence)
            chosen = first_rule(candidates, order)
            if chosen:
                entry.update(cls='estimated', rule=chosen[0], year=chosen[1], candidates=candidates)
            else:
                entry['cls'] = 'no-date'
            if dropped:
                entry['dropped'] = {r: f'{y} ({why})' for r, (y, why) in dropped.items()}
        row[kind] = entry
    return row


def tally(rows, kind, order):
    """Per rule: people it could colour alone, people it colours first (new colours), and the classes."""
    classes, alone, first = {}, {r: 0 for r in order}, {r: 0 for r in order}
    for row in rows:
        entry = row[kind]
        classes[entry['cls']] = classes.get(entry['cls'], 0) + 1
        for rule in entry.get('candidates', {}):
            alone[rule] += 1
        if entry['cls'] == 'estimated':
            first[entry['rule']] += 1
    return dict(classes=classes, alone=alone, new_colours=first)


def by_generation(rows):
    gens = {}
    for row in rows:
        g = gens.setdefault(row['generation'], dict(people=0, birth_estimated=0, death_estimated=0,
                                                    birth_no_date=0, death_no_date=0))
        g['people'] += 1
        for kind in ('birth', 'death'):
            if row[kind]['cls'] == 'estimated':
                g[kind + '_estimated'] += 1
            elif row[kind]['cls'] == 'no-date':
                g[kind + '_no_date'] += 1
    return dict(sorted(gens.items()))


def known_deceased(T, person, row):
    """Deceased by the toolkit's privacy rule: a death or burial fact, a burial year, or a birth year (dated or
    derived) up to 1900. Anyone else stays out of the list as possibly living."""
    if any(_type(e) in ('Death',) + BURIAL_TYPES for e, _ in own_events(T, person)):
        return True
    b = row['birth']
    year = b.get('year') or (dated(T, person, ('Birth',)) or [None])[0]
    return bool(year and year <= 1900)


def scoped_view(T, include_private):
    """Copy only eligible records and the links to them. Never reinterpret malformed privacy marks."""
    people = {h: p for h, p in T['people'].items() if visible(p, include_private)}
    parent_links = {h: {f for f in list_items(p.get('parent_family_list')) if isinstance(f, str)}
                    for h, p in people.items()}
    events = {h: dict(e, attribute_list=[a for a in list_items(e.get('attribute_list'))
                                        if visible(a, include_private)])
              for h, e in T['events'].items() if visible(e, include_private)}

    def event_refs(obj):
        return [ref for ref in list_items(obj.get('event_ref_list'))
                if visible(ref, include_private) and isinstance(ref.get('ref'), str) and ref['ref'] in events]

    families, children_by_family = {}, {}
    for handle, family in T['families'].items():
        if not visible(family, include_private):
            continue
        child_refs = [child for child in list_items(family.get('child_ref_list'))
                      if visible(child, include_private) and isinstance(child.get('ref'), str)
                      and handle in parent_links.get(child['ref'], ())]
        copy = dict(family, child_ref_list=child_refs, event_ref_list=event_refs(family))
        for key in ('father_handle', 'mother_handle'):
            parent = family.get(key)
            if not isinstance(parent, str) or parent not in people:
                copy[key] = None
        families[handle] = copy
        children_by_family[handle] = {ref['ref'] for ref in child_refs}

    people = {h: dict(p, event_ref_list=event_refs(p),
                      family_list=[f for f in list_items(p.get('family_list')) if isinstance(f, str) and f in families
                                   and h in (families[f].get('father_handle'), families[f].get('mother_handle'))],
                      parent_family_list=[f for f in list_items(p.get('parent_family_list'))
                                          if isinstance(f, str) and h in children_by_family.get(f, ())])
              for h, p in people.items()}
    return dict(T, people=people, families=families, events=events)


def exact_gregorian_parts(event):
    date = event.get('date')
    if not isinstance(date, dict):
        return None
    if any(type(date.get(k, 0)) is not int or date.get(k, 0) != 0 for k in ('calendar', 'modifier', 'quality', 'newyear')):
        return None
    parts = date.get('dateval')
    if not isinstance(parts, list) or len(parts) != 4 or parts[3] is not False \
            or any(type(n) is not int for n in parts[:3]):
        return None
    return parts[:3]


def review_tags_clear(T, obj):
    """Malformed conflict metadata cannot support a date-review cue."""
    tags = obj.get('tag_list', [])
    if not isinstance(tags, list) or any(not isinstance(tag, str) or not tag for tag in tags):
        return False
    visible_tags = []
    for handle in tags:
        tag = T['tags'].get(handle)
        if not isinstance(tag, dict):
            return False
        if not visible(tag, False):
            continue
        name = R.text_of(tag.get('name'))
        if not isinstance(name, str) or not name.strip():
            return False
        visible_tags.append(handle)
    return not P.conflicted(T, dict(obj, tag_list=visible_tags))


def birth_year_review(T, person):
    """A review cue, not evidence that one event was inferred from the other."""
    refs = [ref for ref in person['event_ref_list'] if ref.get('role', 'Primary') == 'Primary']
    events = [(ref, T['events'][ref['ref']]) for ref in refs]
    births = [(ref, event) for ref, event in events if _type(event) == 'Birth']
    deaths = [(ref, event) for ref, event in events if _type(event) == 'Death']
    if len(births) != 1 or len(deaths) != 1:
        return None
    (bref, birth), (dref, death) = births[0], deaths[0]
    if not all(review_tags_clear(T, obj) for obj in (bref, birth, dref, death)):
        return None
    born, died = exact_gregorian_parts(birth), exact_gregorian_parts(death)
    if not born or born[:2] != [0, 0] or not 1 <= born[2] <= 1900 or not died:
        return None
    day, month, year = died
    try:
        datetime.date(year, month, day)
    except ValueError:
        return None
    ages = [R.text_of(a.get('value')) for a in death['attribute_list'] if R.text_of(a.get('type')) == AGE_ATTRIBUTE]
    if len(ages) != 1 or not isinstance(ages[0], str) or not re.fullmatch(r'[1-9][0-9]{0,2}', ages[0].strip()):
        return None
    age = int(ages[0])
    if not 1 <= age < 110:
        return None
    latest = year - age
    earliest = latest if (month, day) == (12, 31) else max(1, latest - 1)
    if not earliest <= born[2] <= latest:
        return None
    bc, dc = ({c for c in list_items(event.get('citation_list')) if resolved_citation(T, c, False)}
              for event in (birth, death))
    if len(bc) != 1 or bc != dc:
        return None
    return dict(birth_year=born[2], age_window=[earliest, latest], reason='shared-citation-and-compatible-age')


def report(T, root, max_generation=12, include_private=False, review_birth_years=False):
    if review_birth_years and include_private:
        raise R.BadInput('birth-year review requires standard visibility; remove --include-private-deceased')
    # Keep genuine private links during selection: in normal mode ancestry treats them as blockers,
    # not as proof that a competing visible path is unique. Malformed marks never enter either view.
    selection = scoped_view(T, True)
    if root not in selection['people']:
        raise R.BadInput('invalid root for estimated-years')
    slots, _ = P.ancestry(selection, root, max_generation, include_private)
    view = selection if include_private else scoped_view(selection, False)
    rows, excluded, review = [], [], {}
    for slot, handle in sorted(slots.items()):
        if slot == 1 or handle not in view['people']:
            continue
        person = view['people'][handle]
        row = person_row(view, person, slot.bit_length() - 1, include_private)
        if known_deceased(view, person, row):
            rows.append(row)
            if review_birth_years and row['person'] not in review:
                finding = birth_year_review(view, person)
                if finding:
                    review[row['person']] = dict(person=row['person'], **finding)
        else:
            excluded.append(row)
    result = dict(schema_version=2, root=T['people'][root].get('gramps_id', root), max_generation=max_generation,
                scope='offline derived estimates for deceased direct ancestors; never a fact',
                classes={'acta': 'dated event with a citation resolved to a visible source; original not verified',
                         'no-citation': 'dated event without a resolvable visible citation',
                         'estimated': 'derived by the named rule', 'no-date': 'nothing to derive from'},
                rules=dict(birth={r: RULE_TEXT[r] for r in BIRTH_RULES}, death={r: RULE_TEXT[r] for r in DEATH_RULES}),
                gain=dict(birth=tally(rows, 'birth', BIRTH_RULES), death=tally(rows, 'death', DEATH_RULES)),
                by_generation=by_generation(rows), excluded_possibly_living=[r['person'] for r in excluded],
                people=rows)
    if review_birth_years:
        result['birth_year_review'] = list(review.values())
    return result


def run(args):
    T = R.load(R.local_path(args.dump))
    root = R.person_handle(T, args.root)
    result = report(T, root, args.max_generation, args.include_private_deceased, args.review_birth_years)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
