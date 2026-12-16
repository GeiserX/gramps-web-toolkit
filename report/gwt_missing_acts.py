"""Offline, read-only list of the acts still missing for each deceased direct ancestor of a root: the birth or baptism
act, the death or burial act, and the marriage act of each couple. A birth act that is missing while the person has
parents in the tree comes first, because the parent link then rests on no act. Ids, a year hint and a place only;
no names, no private people, no people who could be living. Nothing is written to the tree."""
import json
import gwt_report as R
import gwt_estimated_years as E
import gwt_pedigree_reports as P

BIRTH = ('Birth',) + E.BAPTISM_TYPES
DEATH = ('Death',) + E.BURIAL_TYPES
PRIORITY = {'link-unproven': 1, 'dead-end': 2, 'other-act': 3}


def kind_of(event):
    return R.text_of(event.get('type'))


def cited(T, person, types):
    """True when one of the person's own events of these types carries a citation."""
    return any(kind_of(e) in types and e.get('citation_list') for e, _ in E.own_events(T, person))


def place_of(T, person):
    for event, _ in E.own_events(T, person):
        raw = (T['places'].get(event.get('place')) or {}).get('name')
        name = R.text_of(raw.get('value', raw) if isinstance(raw, dict) else raw)
        if name:
            return name
    return None


def year_hint_view(T):
    """Keep reciprocal family links for year hints after the report's visibility and conflict filters."""
    parent_links = {h: {f for f in p.get('parent_family_list') or [] if isinstance(f, str)}
                    for h, p in T['people'].items()}
    families = {h: dict(f, child_ref_list=[ref for ref in f.get('child_ref_list') or []
                                          if isinstance(ref.get('ref'), str) and h in parent_links.get(ref['ref'], ())])
                for h, f in T['families'].items()}
    people = {h: dict(p, family_list=[f for f in p.get('family_list') or [] if isinstance(f, str) and f in families
                                      and h in (families[f].get('father_handle'), families[f].get('mother_handle'))])
              for h, p in T['people'].items()}
    return dict(T, people=people, families=families)


def hint(T, person):
    candidates, _ = E.bounded_births(T, person, E.birth_candidates(T, person))
    chosen = E.first_rule(candidates, E.BIRTH_RULES)
    return dict(year=chosen[1] if chosen else None, rule=chosen[0] if chosen else None, place=place_of(T, person))


def priority(missing, has_parents):
    if 'birth' in missing:
        return 'link-unproven' if has_parents else 'dead-end'
    return 'other-act'


def person_row(T, hints, slots, n, handle, past=frozenset()):
    person = T['people'][handle]
    missing = [k for k, types in (('birth', BIRTH), ('death', DEATH)) if not cited(T, person, types)]
    if not missing:
        return None
    has_parents = 2 * n in slots or 2 * n + 1 in slots
    has_parents = has_parents or n in past  # parents recorded past --max-generation, where the walk stopped
    return dict(slot=n, generation=n.bit_length() - 1, person=person.get('gramps_id', handle), missing=missing,
                priority=priority(missing, has_parents), parents_in_tree=has_parents, hint=hint(hints, hints['people'][handle]))


def couple_family(T, child, parents):
    for fh in child.get('parent_family_list') or []:
        fam = T['families'].get(fh) or {}
        if (fam.get('father_handle'), fam.get('mother_handle')) == tuple(parents) and any(
                ref.get('ref') == child['handle'] for ref in fam.get('child_ref_list') or []):
            return fam
    return None


def marriage_cited(T, fam):
    for ref in fam.get('event_ref_list') or []:
        event = T['events'].get(ref.get('ref'))
        if event and kind_of(event) == 'Marriage' and event.get('citation_list'):
            return True
    return False


def couple_rows(T, slots, allowed):
    """Couples whose members are all listed ancestors (deceased, not private), with no cited Marriage event."""
    rows, seen = [], set()
    for n, handle in sorted(slots.items()):
        parents = [slots[s] for s in (2 * n, 2 * n + 1) if s in slots]
        if not parents or not set(parents) <= allowed:
            continue
        if len(set(parents)) != 2 or handle not in T['people']:
            continue
        fam = couple_family(T, T['people'][handle], parents)
        if fam and fam['handle'] in seen:
            continue
        if fam and not marriage_cited(T, fam):
            seen.add(fam['handle'])
            rows.append(dict(child_slot=n, couple=[T['people'][p].get('gramps_id', p) for p in parents],
                             missing=['marriage']))
    return rows


def parents_past_limit(T, slots, max_generation, include_private):
    """Slots at the generation limit whose person has a parent the walk would have taken (one parent for the role,
    not excluded as adopted, private or conflicting), had the limit allowed it."""
    past = set()
    for n, h in slots.items():
        if n.bit_length() - 1 >= max_generation:
            options, blocked = P.parent_options(T, n, h, include_private, [])
            if any(role not in blocked and len(found) == 1 for role, found in options.items()):
                past.add(n)
    return past


def report(T, root, max_generation=12, include_private=False):
    slots, _ = P.ancestry(T, root, max_generation, include_private)
    past = parents_past_limit(T, slots, max_generation, include_private)
    root_id = R.gramps_id(T, root)
    T = E.report_view(T, include_private)
    listed, seen = {}, set()
    for n, h in sorted(slots.items()):
        if n > 1 and h not in seen and P.deceased(T, T['people'][h], include_private) \
                and (include_private or not T['people'][h].get('private')):
            listed[n] = h
            seen.add(h)
    hints = year_hint_view(T)
    rows = [r for r in (person_row(T, hints, slots, n, h, past) for n, h in sorted(listed.items())) if r]
    rows.sort(key=lambda r: (PRIORITY[r['priority']], r['generation'], r['slot']))
    counts = {k: sum(1 for r in rows if r['priority'] == k) for k in PRIORITY}
    couples = couple_rows(T, slots, set(listed.values()))
    return dict(schema_version=1, root=root_id, max_generation=max_generation,
                scope='acts still missing for deceased direct ancestors; ids only, never names',
                ancestors_listed=len(listed), people_missing_acts=len(rows), by_priority=counts,
                couples_without_marriage_act=len(couples), people=rows, couples=couples)


def run(args):
    T = R.load(R.local_path(args.dump))
    root = R.person_handle(T, args.root)
    print(json.dumps(report(T, root, args.max_generation, args.include_private_deceased), ensure_ascii=False, indent=2))
    return 0
