"""Offline, read-only birth and death years for direct ancestors that have none, with the rule used and how many
people each rule newly colours. An estimate is a hint for a chart colour or a search, never a fact. No tree writes."""
import json
import re
import statistics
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
# an age in months, weeks, days or hours is not an age in years (Spanish, English, French)
SHORT_AGE_UNITS = ('mes', 'month', 'mois', 'seman', 'week', 'dia', 'day', 'jour', 'hora', 'hour', 'heure')
NOT_BY_BIRTH = ('Adopted', 'Stepchild', 'Foster', 'Sponsored')  # child links that say nothing about an age gap


def _type(event):
    return R.text_of(event.get('type'))


def withheld_vitals(T, person, include_private):
    """Remember hidden fields without copying their dates into the report view."""
    withheld = set()
    for ref in person.get('event_ref_list') or []:
        event = T['events'].get(ref.get('ref'), {})
        if _type(event) not in ('Birth', 'Death'):
            continue
        private = ref.get('private') or event.get('private')
        if (private and not include_private) or P.conflicted(T, ref) or P.conflicted(T, event):
            withheld.add(_type(event))
    return withheld


def report_view(T, include_private=False):
    """Use visible, non-conflicting evidence and family links both sides record, preserving private Birth blockers
    for the batch."""
    view = dict(T) if include_private else R.public_tree(T)
    events = view['events']
    view['events'] = {}
    view['people'] = dict(view['people'])
    families = view['families']
    view['families'] = {}
    linked = {h: {fh for fh in p.get('parent_family_list') or () if isinstance(fh, str)} for h, p in view['people'].items()}
    for h, family in families.items():
        if P.conflicted(T, family):
            continue
        cleaned = dict(family)
        for key in ('child_ref_list', 'event_ref_list'):
            cleaned[key] = [ref for ref in family.get(key) or [] if not P.conflicted(T, ref)]
        # A child counts only when it names this family as a parent family too.
        cleaned['child_ref_list'] = [ref for ref in cleaned['child_ref_list'] if isinstance(ref.get('ref'), str)
                                     and h in linked.get(ref['ref'], ())]
        view['families'][h] = cleaned
    for h, event in events.items():
        if P.conflicted(T, event):
            continue
        citations = [c for c in event.get('citation_list') or []
                     if c in view['citations'] and view['citations'][c].get('source_handle') in view['sources']]
        view['events'][h] = dict(event, citation_list=citations)
    for h, person in view['people'].items():
        links = person.get('parent_family_list') or []
        # The person's own child link must be visible before consulting parents or siblings.
        visible = [fh for fh in links if any(c.get('ref') == h for c in
                   view['families'].get(fh, {}).get('child_ref_list') or [])]
        # A partner family counts only when the family names the person as its father or mother.
        partner = [fh for fh in person.get('family_list') or [] if isinstance(fh, str) and fh in view['families']
                   and h in (view['families'][fh].get('father_handle'), view['families'][fh].get('mother_handle'))]
        refs = [ref for ref in person.get('event_ref_list') or [] if not P.conflicted(T, ref)]
        hidden = withheld_vitals(T, T['people'][h], include_private)
        view['people'][h] = dict(person, parent_family_list=visible, family_list=partner, event_ref_list=refs,
                                 _withheld_vitals=hidden)
    return view


def own_events(T, person):
    """The person's own Primary events, each as (event, year or None)."""
    out = []
    for ref in person.get('event_ref_list') or []:
        event = T['events'].get(ref.get('ref'))
        if event and ref.get('role') == 'Primary' and not P.conflicted(T, ref):
            out.append((event, R.year_of(event)))
    return out


def dated(T, person, types):
    return _dated(own_events(T, person), types)


def _dated(events, types):
    return [y for e, y in events if y and _type(e) in types]


def date_class(T, person, kind, *, events=None):
    """acta (dated, cited), no-citation (dated, uncited) or none, from the Birth or Death event itself. A date in a
    calendar nobody can convert is still a date: it has a class, and no Gregorian year for the rules."""
    best = 'none'
    if events is None:
        events = own_events(T, person)
    for event, _ in events:
        if _type(event) == kind and R.written_year(event):
            if event.get('citation_list'):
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


def by_birth(ref, role):
    """Whether a child link is a birth link for the father or the mother: an adopted, step, foster or sponsored
    child is family, but no evidence of anyone's age."""
    return R.text_of(ref.get('frel' if role == 'father' else 'mrel')) not in NOT_BY_BIRTH


def own_child_ref(family, person):
    return next((ref for ref in family.get('child_ref_list') or [] if ref.get('ref') == person.get('handle')), {})


def children(T, person):
    """The person's children by birth."""
    out = []
    for fh in person.get('family_list') or []:
        fam = T['families'].get(fh) or {}
        role = ('father' if fam.get('father_handle') == person.get('handle') else
                'mother' if fam.get('mother_handle') == person.get('handle') else None)
        for ref in fam.get('child_ref_list') or []:
            if ref.get('ref') in T['people'] and (role is None or by_birth(ref, role)):
                out.append(T['people'][ref['ref']])
    return out


def parents(T, person):
    """The person's parents by birth."""
    out = []
    for fh in person.get('parent_family_list') or []:
        fam = T['families'].get(fh) or {}
        own = own_child_ref(fam, person)
        for key, role in (('father_handle', 'father'), ('mother_handle', 'mother')):
            if fam.get(key) in T['people'] and by_birth(own, role):
                out.append(T['people'][fam[key]])
    return out


def siblings(T, person):
    """The children of the person's parent families who share a parent by birth with the person."""
    out = {}  # by handle: a sibling in two parent families counts once
    for fh in person.get('parent_family_list') or []:
        fam = T['families'].get(fh) or {}
        own = own_child_ref(fam, person)
        for ref in fam.get('child_ref_list') or []:
            if ref.get('ref') in T['people'] and ref['ref'] != person.get('handle') and \
                    any(by_birth(own, role) and by_birth(ref, role) for role in ('father', 'mother')):
                out[ref['ref']] = T['people'][ref['ref']]
    return list(out.values())


def age_in_act(T, person, *, events=None):
    """Return the dated event and age together so the batch cites the supporting act."""
    if events is None:
        events = own_events(T, person)
    for event, year in events:
        if not year or _type(event) not in ('Death',) + BURIAL_TYPES:
            continue
        for attr in event.get('attribute_list') or []:
            if R.text_of(attr.get('type')) == AGE_ATTRIBUTE:
                value = R.fold(R.text_of(attr.get('value')))
                nums = re.findall(r'\d+', value)
                if re.search(r'-\s*\d', value) or any(w.startswith(SHORT_AGE_UNITS) for w in re.findall(r'[a-z]+', value)):
                    continue  # a negative age, or one not in years
                if len(nums) == 1 and 0 < int(nums[0]) < 110:
                    return event, int(nums[0])
    return None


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


def birth_age_in_act(T, person, *, events=None):
    found = age_in_act(T, person, events=events)
    return R.year_of(found[0]) - found[1] if found else None


def birth_parents(T, person):
    years = [y for p in parents(T, person) for y in dated(T, p, ('Birth',))]
    return round(statistics.mean(years)) + PARENT_AGE if years else None


def _evidence(T, person, events=None):
    """Primary events and child birth years for one person in this view."""
    if events is None:
        events = own_events(T, person)
    return events, born_years(T, children(T, person))


def birth_candidates(T, person, *, evidence=None):
    """{rule: year} for every birth rule that applies, whatever the others say."""
    out = {}
    events, kids = evidence or _evidence(T, person)
    own = _dated(events, BAPTISM_TYPES)
    sib = born_years(T, siblings(T, person))
    every = [y for _, y in events if y]
    marriages = family_events(T, person, 'Marriage')
    god = [y for _, y in godparent_events(T, person)]
    values = {'baptism': min(own) if own else None, 'age-in-act': birth_age_in_act(T, person, events=events),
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
    events, kids = evidence or _evidence(T, person)
    out = {}
    burial = _dated(events, BURIAL_TYPES)
    every = [y for _, y in events if y] + family_events(T, person, 'Marriage')
    god = [y for _, y in godparent_events(T, person)]
    values = {'burial': min(burial) if burial else None, 'last-event': max(every) if every else None,
              'children-born': max(kids) if kids else None,
              'padrino-alive': max(god) if god else None}
    for rule in DEATH_RULES:
        if values[rule]:
            out[rule] = values[rule]
    return out


def father(T, person):
    """The father by birth of the person's parent family, or None."""
    for fh in person.get('parent_family_list') or []:
        fam = T['families'].get(fh) or {}
        dad = T['people'].get(fam.get('father_handle'))
        if dad and by_birth(own_child_ref(fam, person), 'father'):
            return dad
    return None


def birth_bounds(T, person, *, evidence=None):
    """Years a birth estimate must not pass, each named by what sets it: the births of the children (a parent is
    at least PARENT_MIN_AGE old then), the father's death (a posthumous birth within POSTHUMOUS_YEARS) and the
    person's own death or burial. A burial also bounds from below: nobody is buried older than MAX_AGE."""
    events, kids = evidence or _evidence(T, person)
    caps = {}
    if kids:
        caps['a child'] = min(kids) - PARENT_MIN_AGE
    dad = father(T, person)
    gone = dated(T, dad, ('Death',) + BURIAL_TYPES) if dad else []
    if gone:
        caps["the father's death"] = min(gone) + POSTHUMOUS_YEARS
    end = _dated(events, ('Death',) + BURIAL_TYPES)
    if end:
        caps['own death or burial'] = min(end)
    return caps


def bounded_births(T, person, candidates, *, evidence=None):
    """(kept, dropped): the candidates within birth_bounds and the burial age, and the rest with the reason."""
    evidence = evidence or _evidence(T, person)
    caps = birth_bounds(T, person, evidence=evidence)
    events, _ = evidence
    burial = _dated(events, BURIAL_TYPES)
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


def person_row(T, person, generation):
    row = dict(person=person.get('gramps_id', person.get('handle')), generation=generation)
    # Reuse evidence only within this row of the filtered view. A fully dated row needs no children.
    events = own_events(T, person)
    evidence = None
    for kind, cands, order in (('birth', birth_candidates, BIRTH_RULES), ('death', death_candidates, DEATH_RULES)):
        cls = date_class(T, person, kind.capitalize(), events=events)
        entry = dict(cls=cls)
        if cls == 'none':
            if evidence is None:
                evidence = _evidence(T, person, events)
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


def derived_birth(T, person):
    """The birth year the first rule gives, or None: what is left to tell a person's age by when the Birth is dated
    in a calendar nobody can convert."""
    chosen = first_rule(bounded_births(T, person, birth_candidates(T, person))[0], BIRTH_RULES)
    return chosen[1] if chosen else None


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
    if P.deceased(T, person, include_private=True):
        return True
    if 'Birth' in person.get('_withheld_vitals', ()):
        return False
    births = dated(T, person, ('Birth',))
    year = max(births) if births else row['birth'].get('year')
    return bool(year and 0 < year <= 1900)


def report(T, root, max_generation=12, include_private=False):
    slots, _ = P.ancestry(T, root, max_generation, include_private)
    root_id = R.gramps_id(T, root)
    T = report_view(T, include_private)
    rows, excluded, seen = [], 0, set()
    for slot, handle in sorted(slots.items()):
        if slot == 1 or handle in seen:
            continue
        seen.add(handle)
        person = T['people'][handle]
        row = person_row(T, person, slot.bit_length() - 1)
        derived = dict(birth=dict(year=derived_birth(T, person)))
        if known_deceased(T, person, derived) and (not person.get('private') or P.deceased(T, person, True)):
            rows.append(row)
        else:
            excluded += 1
    return dict(schema_version=3, root=root_id, max_generation=max_generation,
                scope='offline derived estimates for deceased direct ancestors; never a fact',
                classes={'acta': 'dated event with a citation', 'no-citation': 'dated event without a citation',
                         'estimated': 'derived by the named rule', 'no-date': 'nothing to derive from'},
                rules=dict(birth={r: RULE_TEXT[r] for r in BIRTH_RULES}, death={r: RULE_TEXT[r] for r in DEATH_RULES}),
                gain=dict(birth=tally(rows, 'birth', BIRTH_RULES), death=tally(rows, 'death', DEATH_RULES)),
                by_generation=by_generation(rows), excluded_possibly_living=excluded,
                people=rows)


def run(args):
    T = R.load(R.local_path(args.dump))
    root = R.person_handle(T, args.root)
    result = report(T, root, args.max_generation, args.include_private_deceased)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
