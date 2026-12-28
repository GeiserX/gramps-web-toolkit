"""Offline, read-only list of the acts still missing for each deceased direct ancestor of a root: the birth or baptism
act, the death or burial act, and the marriage act of each couple. A birth act that is missing while the person has
parents in the tree comes first, because the parent link then rests on no act. Ids, a year hint and a place only;
no names, no private people, no people who could be living. A citation counts only when it resolves to a citation and source record visible at the chosen privacy setting; it stays a citation, never a read original. Year and place hints only use records visible at the chosen setting. Nothing is written to the tree."""
import collections
import json
import sys
import gwt_report as R
import gwt_estimated_years as E
import gwt_pedigree_reports as P

BIRTH = ('Birth',) + E.BAPTISM_TYPES
DEATH = ('Death',) + E.BURIAL_TYPES
PRIORITY = {'link-unproven': 1, 'dead-end': 2, 'other-act': 3}


def kind_of(event):
    return R.text_of(event.get('type'))


def valid_citation(T, handle, include_private):
    """A citation row resolved to a source row, both visible at this privacy setting."""
    citation = T['citations'].get(handle) if isinstance(handle, str) else None
    if not visible_link(citation, include_private):
        return False
    source_handle = citation.get('source_handle')
    source = T['sources'].get(source_handle) if isinstance(source_handle, str) else None
    return visible_link(source, include_private)


def cited_ref(T, ref, types, include_private):
    """A visible reference to a visible event of these types, carrying one valid citation."""
    if not visible_link(ref, include_private):
        return False
    event = T['events'].get(ref.get('ref')) if isinstance(ref.get('ref'), str) else None
    if not visible_link(event, include_private) or kind_of(event) not in types:
        return False
    return any(valid_citation(T, handle, include_private) for handle in event.get('citation_list') or ())


def cited(T, person, types, include_private=False):
    """True when one of the person's own visible events of these types carries a valid citation."""
    return any(cited_ref(T, ref, types, include_private) for ref in person.get('event_ref_list') or [] if isinstance(ref, dict) and ref.get('role', 'Primary') == 'Primary')


def place_of(T, person):
    for event, _ in E.own_events(T, person):
        name = R.text_of((T['places'].get(event.get('place')) or {}).get('name'))
        if name:
            return name
    return None


def scoped_view(T, include_private):
    """Use the shared reciprocal estimate view, with the report's own place visibility."""
    view = E.scoped_view(T, include_private)
    if not include_private:
        view['places'] = {h: p for h, p in T['places'].items() if visible_link(p, False)}
    return view


def hint(view, handle):
    scoped = view['people'].get(handle)
    if scoped is None:
        return dict(year=None, rule=None, place=None)
    chosen = E.first_rule(E.birth_candidates(view, scoped), E.BIRTH_RULES)
    return dict(year=chosen[1] if chosen else None, rule=chosen[0] if chosen else None, place=place_of(view, scoped))


def priority(missing, has_parents):
    if 'birth' in missing:
        return 'link-unproven' if has_parents else 'dead-end'
    return 'other-act'


def person_row(T, view, slots, n, handle, include_private=False):
    person = T['people'][handle]
    missing = [k for k, types in (('birth', BIRTH), ('death', DEATH)) if not cited(T, person, types, include_private)]
    if not missing:
        return None
    has_parents = 2 * n in slots or 2 * n + 1 in slots
    return dict(slot=n, generation=n.bit_length() - 1, person=person.get('gramps_id', handle), missing=missing,
                priority=priority(missing, has_parents), parents_in_tree=has_parents, hint=hint(view, handle))


visible_link = E.visible  # Keep private and malformed link records scoped like the other report.


BLOOD_LINK = ('', 'Birth', 'Unknown')  # the child relations the ancestry parser follows


def birth_link(ref):
    return R.text_of(ref.get('frel')) in BLOOD_LINK and R.text_of(ref.get('mrel')) in BLOOD_LINK


def couple_families(T, child, parents, include_private):
    """Reciprocal families for these exact two parent slots; do not borrow a spouse's other marriage."""
    links = child.get('parent_family_list')
    for fh in links if isinstance(links, list) else ():
        fam = T['families'].get(fh) if isinstance(fh, str) else None
        if not visible_link(fam, include_private):
            continue
        pair = (fam.get('father_handle') or None, fam.get('mother_handle') or None)
        if pair != parents:
            continue
        refs = fam.get('child_ref_list')
        child_refs = [ref for ref in refs if isinstance(ref, dict) and ref.get('ref') == child['handle']] \
            if isinstance(refs, list) else []
        if len(child_refs) == 1 and visible_link(child_refs[0], include_private) and birth_link(child_refs[0]):
            yield fam


def marriage_cited(T, fam, include_private):
    return any(cited_ref(T, ref, ('Marriage',), include_private) for ref in fam.get('event_ref_list') or [])


def couple_rows(T, slots, allowed, include_private=False):
    """Couples whose members are all listed ancestors (deceased, not private), with no cited Marriage event."""
    rows = []
    for n, handle in sorted(slots.items()):
        pair = (slots.get(2 * n), slots.get(2 * n + 1))
        parents = [parent for parent in pair if parent is not None]
        if not parents or not set(parents) <= allowed:
            continue
        families = list(couple_families(T, T['people'][handle], pair, include_private))
        if families and not any(marriage_cited(T, family, include_private) for family in families):
            rows.append(dict(child_slot=n, couple=[T['people'][p].get('gramps_id', p) for p in parents],
                             missing=['marriage']))
    return rows


def exclusion_note(listed, issues, unlisted=0):
    """Why nobody is listed, in the words of the exclusion that did it. A tree of private parents otherwise reads
    exactly like a tree with nothing missing."""
    if listed:
        return ''
    counts = collections.Counter(issue['reason'] for issue in issues)
    if counts.get('private-link-excluded'):
        return (f'no ancestor passed the filters: {counts["private-link-excluded"]} parent link(s) are hidden by '
                f'privacy; rerun with --include-private-deceased')
    parts = []
    if unlisted:
        parts.append(f'{unlisted} ancestor(s) reached are not listed: no death or burial visible at this privacy '
                     f'setting, or marked private; this zero does not mean that no act is missing '
                     f'(see --include-private-deceased)')
    if counts:
        parts.append('links excluded: ' + ', '.join(f'{reason} {counts[reason]}' for reason in sorted(counts)))
    return 'no ancestor passed the filters; ' + '; '.join(parts) if parts else ''


def report(T, root, max_generation=12, include_private=False):
    slots, issues = P.ancestry(T, root, max_generation, include_private)
    listed, seen = {}, set()
    for n, h in sorted(slots.items()):
        if n > 1 and h not in seen and P.deceased(T, T['people'][h], include_private) \
                and (include_private or not T['people'][h].get('private')):
            listed[n] = h
            seen.add(h)
    unlisted = len({h for n, h in slots.items() if n > 1} - set(listed.values()))
    view = scoped_view(T, include_private)
    rows = [r for r in (person_row(T, view, slots, n, h, include_private) for n, h in sorted(listed.items())) if r]
    rows.sort(key=lambda r: (PRIORITY[r['priority']], r['generation'], r['slot']))
    counts = {k: sum(1 for r in rows if r['priority'] == k) for k in PRIORITY}
    couples = couple_rows(T, slots, set(listed.values()), include_private)
    return dict(schema_version=1, root=T['people'][root].get('gramps_id', root), max_generation=max_generation,
                scope='acts still missing for deceased direct ancestors; ids only, never names',
                ancestors_listed=len(listed), people_missing_acts=len(rows), by_priority=counts,
                couples_without_marriage_act=len(couples), excluded_links=dict(collections.Counter(
                    issue['reason'] for issue in issues)), ancestors_not_listed=unlisted,
                note=exclusion_note(listed, issues, unlisted),
                people=rows, couples=couples)


def run(args):
    T = R.load(R.local_path(args.dump))
    root = R.person_handle(T, args.root)
    result = report(T, root, args.max_generation, args.include_private_deceased)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result['note']:
        print(f"gwt-report: {result['note']}", file=sys.stderr)
    return 0
