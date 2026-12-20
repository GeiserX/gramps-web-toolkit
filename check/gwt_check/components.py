"""Offline component review. Structural distance is not evidence of unrelatedness."""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import re

from .dates import kind
from .tree import BadInput, Tree


def fingerprint(tree: Tree) -> str:
    """Bind review assertions to all object contents, not timestamps or file names."""
    objects = {t: sorted(rows.values(), key=lambda o: o['handle']) for t, rows in tree.objs.items()}
    return hashlib.sha256(json.dumps(objects, sort_keys=True, ensure_ascii=False,
                                    separators=(',', ':')).encode()).hexdigest()


def review(tree: Tree, root: str, holds: dict | None = None, *, bridge_inventory: bool = False) -> dict:
    """Include singletons and unilateral family references; never output a deletion plan.

    A hold manifest is an assertion by a reviewer, not authenticated evidence. Text in the
    tree is not parsed for instructions or authority. Shared evidence and associations are
    reported separately and do not add family edges.
    """
    if tree.partial:
        raise BadInput('component-review needs a full JSON dump; XML loading omits evidence and associations')
    P, F = tree.objs['people'], tree.objs['families']
    by_id = defaultdict(list)
    for h, p in P.items():
        by_id[p.get('gramps_id')].append(h)
    if len(by_id.get(root, [])) != 1:
        raise BadInput('root must identify exactly one person by Gramps ID')
    label = lambda h: tree.gid('people', h)
    # Bipartite person-family edges avoid quadratic work for large families.
    family_side, person_side = set(), set()
    dangling = []
    for fh, f in F.items():
        members = [f.get('father_handle'), f.get('mother_handle')]
        members += [r.get('ref') for r in f.get('child_ref_list', [])]
        for ph in filter(None, members):
            if ph in P:
                family_side.add((ph, fh))
            else:
                dangling.append({'owner_type': 'families', 'owner': tree.gid('families', fh), 'target': ph})
    for ph, p in P.items():
        for fh in set(p.get('family_list', []) + p.get('parent_family_list', [])):
            if fh in F:
                person_side.add((ph, fh))
            else:
                dangling.append({'owner_type': 'people', 'owner': label(ph), 'target': fh})
    graph = defaultdict(set)
    for ph, fh in family_side | person_side:
        a, b = ('people', ph), ('families', fh)
        graph[a].add(b)
        graph[b].add(a)
    components, component_of = [], {}
    for ph in sorted(P):
        if ph in component_of:
            continue
        todo, seen, people = [('people', ph)], set(), []
        while todo:
            node = todo.pop()
            if node in seen:
                continue
            seen.add(node)
            if node[0] == 'people':
                people.append(node[1])
            todo.extend(graph[node] - seen)
        key = min(people)  # stable handles, not a genealogical ranking
        for h in people:
            component_of[h] = key
        components.append((key, sorted(people, key=lambda h: (label(h), h))))
    root_component = component_of[by_id[root][0]]
    digest = fingerprint(tree)
    protected, hold_rows = set(), []
    if holds is not None:
        if not isinstance(holds, dict) or holds.get('format') != 'gwt-component-holds/1':
            raise BadInput('hold manifest format must be gwt-component-holds/1')
        if holds.get('tree_sha256') != digest:
            raise BadInput('hold manifest does not match this tree; reconcile before using it')
        rows = holds.get('holds')
        if not isinstance(rows, list):
            raise BadInput('hold manifest needs a holds list')
        for row in rows:
            if not isinstance(row, dict):
                raise BadInput('each hold needs person and nonempty evidence_refs')
            pid, refs = row.get('person'), row.get('evidence_refs')
            if not isinstance(pid, str) or len(by_id.get(pid, [])) != 1:
                raise BadInput('each hold must identify exactly one person')
            if not isinstance(refs, list) or not refs or any(not isinstance(r, str) or not r.strip() for r in refs):
                raise BadInput('each hold needs nonempty evidence_refs; references are not verified by this report')
            protected.add(component_of[by_id[pid][0]])
            hold_rows.append({'person': pid, 'evidence_refs': sorted(set(refs))})
    # Association references are possible leads, not structural family links.
    associations = []
    for ph, p in P.items():
        for ref in p.get('person_ref_list', []):
            target = ref.get('ref')
            if target in P:
                associations.append({'person': label(ph), 'target': label(target),
                                     'cross_component': component_of[ph] != component_of[target]})
            else:
                dangling.append({'owner_type': 'association', 'owner': label(ph), 'target': target})
    # Include evidence attached to each person's directly adjacent families (from either
    # reference direction), plus person/family events. Do not walk relatives recursively.
    # Family evidence is associated with its members for review, not owned exclusively by
    # them and not evidence that any recorded family link is proven.
    # Shared sources, places and repositories are deliberately excluded: same book/town
    # is not a case-specific bridge. No transitive traversal through shared evidence.
    evidence_owners = defaultdict(set)
    for ph, p in P.items():
        queue = [('people', ph)] + sorted(graph[('people', ph)])
        seen = set()
        while queue:
            typ, handle = queue.pop()
            if (typ, handle) in seen:
                continue
            seen.add((typ, handle))
            obj = tree.objs[typ].get(handle, {})
            if typ in ('notes', 'media'):
                continue
            for key, dest in (('note_list', 'notes'), ('citation_list', 'citations')):
                for target in obj.get(key, []):
                    if target in tree.objs[dest]:
                        evidence_owners[(dest, target)].add(ph)
                        if dest == 'citations':
                            queue.append((dest, target))
            for ref in obj.get('media_list', []):
                target = ref.get('ref')
                if target in tree.objs['media']:
                    evidence_owners[('media', target)].add(ph)
            if typ in ('people', 'families'):
                for ref in obj.get('event_ref_list', []):
                    queue.append(('events', ref.get('ref')))
    # Exact existing person IDs in note text are review leads, never instructions.
    ids = [pid for pid in by_id if isinstance(pid, str) and pid]
    pattern = re.compile(r"(?<![\w])(?:" + "|".join(re.escape(pid) for pid in sorted(ids, key=lambda x: (-len(x), x))) + r")(?![\w])") if ids else None
    mentions = []
    for nh, note in sorted(tree.objs['notes'].items()):
        text = note.get('text', '')
        text = text.get('string', '') if isinstance(text, dict) else text
        matches = sorted(set(pattern.findall(text))) if pattern and isinstance(text, str) else []
        if matches:
            mentions.append({'note': tree.gid('notes', nh), 'person_ids': matches})
    shared = []
    for (typ, h), owners in sorted(evidence_owners.items()):
        if len({component_of[o] for o in owners}) > 1:
            shared.append({'type': typ, 'id': tree.gid(typ, h),
                           'people': sorted(label(o) for o in owners)})
    rows = []
    for key, members in components:
        rows.append({'component': key, 'people': [label(h) for h in members],
                     'root_connected': key == root_component,
                     'review_hold': key in protected,
                     'status': 'structurally_connected' if key == root_component else
                               'review_hold' if key in protected else 'unlinked_not_assessed'})
    rows.sort(key=lambda r: (r['people'], r['component']))
    report = {'format': 'gwt-component-review/1', 'tree_sha256': digest, 'root': root,
            'advisory_only': True, 'safe_to_delete': [],
            'limits': ['No deletion, merge, identity or kinship verdict.',
                       'Unlinked does not mean unrelated. Structural links can themselves be hypotheses.',
                       'Holds are reviewer assertions; their references are not authenticated or fetched.',
                       'Textual references and private omitted material require separate review.',
                       'Shared evidence is a review lead, not a family edge or proof of shared identity.'],
            'counts': {'people': len(P), 'components': len(rows),
                       'root_connected': sum(len(r['people']) for r in rows if r['root_connected']),
                       'held_outside_root': sum(len(r['people']) for r in rows
                                                if r['review_hold'] and not r['root_connected'])},
            'components': rows, 'holds': sorted(hold_rows, key=lambda r: (r['person'], r['evidence_refs'])),
            'unilateral_family_refs': sorted([
                {'person': label(ph), 'family': tree.gid('families', fh),
                 'present_on': 'family' if (ph, fh) in family_side else 'person'}
                for ph, fh in family_side ^ person_side], key=lambda r: (r['person'], r['family'])),
            'associations': sorted(associations, key=lambda r: (r['person'], r['target'])),
            'shared_evidence': shared, 'note_person_id_mentions': mentions,
            'dangling_refs': sorted(dangling, key=lambda r: (r['owner_type'], r['owner'], str(r['target'])))}

    if bridge_inventory:
        represented = {family for _, family in family_side.union(person_side)}
        report['families_without_resolved_people'] = sorted(
            tree.gid('families', family) for family in F.keys() - represented)
    return report


def _no_duplicate_review_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise BadInput('duplicate bridge manifest field')
        fields[key] = value
    return fields


def _identifier(value):
    return isinstance(value, str) and bool(re.fullmatch(r'[A-Za-z0-9_.:/-]{1,160}', value))


def _by_ids(objects):
    result = defaultdict(list)
    for handle, row in objects.items():
        if _identifier(row.get('gramps_id')):
            result[row['gramps_id']].append(handle)
    return result


def _birth_index(tree):
    people, families = tree.objs['people'], tree.objs['families']
    declared = {h: set(p.get('parent_family_list') or []) for h, p in people.items()}
    back = {h: set(p.get('family_list') or []) for h, p in people.items()}
    candidates, birth_families = defaultdict(lambda: defaultdict(set)), defaultdict(set)
    for family, row in families.items():
        for link in row.get('child_ref_list') or []:
            child = link.get('ref')
            if not isinstance(child, str) or family not in declared.get(child, ()):
                continue
            for rel, side in (('frel', 'father'), ('mrel', 'mother')):
                parent = row.get(side + '_handle')
                relation = link.get(rel)
                if (isinstance(relation, (str, dict)) and kind(relation) == 'birth' and isinstance(parent, str)
                        and family in back.get(parent, ())):
                    candidates[child][side].add(parent)
                    birth_families[child].add(family)
    return candidates, birth_families


def _distances(root_handle, candidates, *, conservative):
    # Reachability and priority are structural, not rulings about the cited evidence.
    distances, frontier = {root_handle: 0}, [root_handle]
    for child in frontier:
        for parents in candidates.get(child, {}).values():
            if conservative and len(parents) > 1:
                continue
            for parent in sorted(parents):
                if parent not in distances:
                    distances[parent] = distances[child] + 1
                    frontier.append(parent)
    return distances


def audit_bridges(tree: Tree, report: dict, manifest: dict | None = None) -> dict:
    """Classify every component using only exact evidence assertions tied to this dump."""
    if 'families_without_resolved_people' not in report:
        raise BadInput('bridge audit needs the opt-in component inventory')
    objects = tree.objs
    people, citations = _by_ids(objects['people']), _by_ids(objects['citations'])
    root = report['root']
    root_handle = people[root][0]
    candidates, birth_families = _birth_index(tree)
    historical = _distances(root_handle, candidates, conservative=False)
    distances = _distances(root_handle, candidates, conservative=True)
    competing = [{'person': tree.gid('people', child), 'sides': sides,
                  'historical_root_reachable': child in historical}
                 for child, mapping in candidates.items()
                 if (sides := sorted(side for side, parents in mapping.items() if len(parents) > 1))]
    competing.sort(key=lambda row: row['person'])
    by_person = {ident: row for row in report['components'] for ident in row['people']
                 if len(people.get(ident, [])) == 1}
    reviewed = defaultdict(list)
    used = set()
    if manifest is not None:
        if (not isinstance(manifest, dict) or set(manifest) != {'format', 'tree_sha256', 'root', 'reviews'}
                or manifest['format'] != 'gwt-bridge-reviews/1' or manifest['root'] != root
                or manifest['tree_sha256'] != report['tree_sha256'] or not isinstance(manifest['reviews'], list)):
            raise BadInput('bridge manifest does not match the complete dump and root')
        for row in manifest['reviews']:
            if (not isinstance(row, dict) or set(row) != {'id', 'outside_person', 'inside_person', 'finding',
                                                         'citation', 'next_document', 'access', 'reviewer'}
                    or not all(_identifier(row[k]) for k in ('id', 'outside_person', 'inside_person', 'citation', 'reviewer'))
                    or row['finding'] not in ('literal_relationship', 'bridge_to_verify')
                    or row['access'] not in ('available', 'blocked', 'unknown', 'not_needed')
                    or (row['next_document'] is not None and not _identifier(row['next_document']))):
                raise BadInput('invalid bridge review')
            outside, inside = by_person.get(row['outside_person']), by_person.get(row['inside_person'])
            evidence = citations.get(row['citation'], [])
            if (outside is None or inside is None or outside['root_connected'] or not inside['root_connected']
                    or len(evidence) != 1 or row['id'] in used):
                raise BadInput('bridge review needs exact unique endpoints, a citation and an unused review id')
            if row['finding'] == 'bridge_to_verify' and (row['next_document'] is None or row['access'] == 'not_needed'):
                raise BadInput('pending bridge requires a specific next document and access status')
            if row['access'] == 'available' and row['next_document'] is None:
                raise BadInput('available bridge needs a specific next document')
            used.add(row['id'])
            result = dict(row)
            result['root_birth_distance'] = distances.get(people[row['inside_person']][0])
            result['review_hold'] = outside['review_hold'] or inside['review_hold']
            if result['review_hold']:
                result['next_step'] = 'manual_hold_review'
            else:
                result['next_step'] = ('review_document' if row['access'] == 'available' else 'record_review_only')
            reviewed[outside['component']].append(result)
    statuses = ('structurally_connected', 'literal_relationship', 'bridge_to_verify', 'no_reviewed_proof')
    counts = dict.fromkeys(statuses, 0)
    rows, queue = [], []
    for comp in report['components']:
        items = reviewed.get(comp['component'], [])
        if comp['root_connected']:
            status = 'structurally_connected'
        elif any(row['finding'] == 'literal_relationship' for row in items):
            status = 'literal_relationship'
        elif items:
            status = 'bridge_to_verify'
        else:
            status = 'no_reviewed_proof'
        counts[status] += 1
        rows.append({'component': comp['component'], 'people_count': len(comp['people']), 'status': status,
                     'review_hold': comp['review_hold'], 'reviews': [row['id'] for row in sorted(items, key=lambda item: item['id'])]})
        for row in items:
            if row['next_step'] == 'review_document':
                queue.append(row)
    priority = lambda row: (row['root_birth_distance'] is None, row['root_birth_distance'] or 0, row['id'])
    # Preserve pending/blocked reasons without promoting them into the reading queue.
    return {'format': 'gwt-bridge-audit/1', 'root': root, 'tree_sha256': report['tree_sha256'],
            'advisory_only': True, 'counts': {'people': report['counts']['people'], 'families': len(objects['families']),
                'components': len(rows), 'root_structural_people': report['counts']['root_connected'],
                'root_explicit_birth_reachable_people': len(historical),
                'root_conservative_birth_reachable_people': len(distances),
                'people_with_multiple_birth_families': sum(len(fs) > 1 for fs in birth_families.values()),
                'people_with_competing_birth_sides': len(competing),
                'historically_reachable_with_competing_birth_sides': sum(r['historical_root_reachable'] for r in competing),
                'component_statuses': counts,
                'shared_evidence_leads_only': len(report['shared_evidence']),
                'unilateral_family_refs': len(report['unilateral_family_refs']),
                'dangling_refs': len(report['dangling_refs']), 'queued': len(queue),
                'families_without_resolved_people': len(report['families_without_resolved_people']),
                'held_components': sum(row['review_hold'] for row in rows),
                'manual_hold_reviews': sum(row['review_hold'] for items in reviewed.values() for row in items)},
            'components': rows, 'families_without_resolved_people': report['families_without_resolved_people'],
            'competing_birth_sides': competing,
            'reviewed_items': sorted((row for items in reviewed.values() for row in items), key=priority),
            'queue': [row['id'] for row in sorted(queue, key=priority)],
            'manual_hold_reviews': sorted(row['id'] for items in reviewed.values() for row in items if row['review_hold']),
            'limits': ['Private read-only output; no kinship, merge or write authority.',
                       'Reviewed entries are human assertions bound to this dump, not independently authenticated.',
                       'No reviewed proof is not absence of a relationship. Shared citations and names never classify a group.']}


def command(args) -> int:
    from .tree import load
    holds = None
    if args.holds:
        try:
            with open(args.holds, encoding='utf-8') as fh:
                holds = json.load(fh)
        except (OSError, ValueError) as exc:
            raise BadInput(f'cannot read hold manifest: {exc}') from exc
    tree = load(args.tree)
    bridge_audit = getattr(args, 'bridge_audit', False)
    result = review(tree, args.root, holds, bridge_inventory=bridge_audit)
    if bridge_audit:
        manifest = None
        if getattr(args, 'bridges', None):
            try:
                with open(args.bridges, encoding='utf-8') as source:
                    manifest = json.load(source, object_pairs_hook=_no_duplicate_review_fields)
            except (OSError, ValueError) as exc:
                raise BadInput('invalid private bridge manifest') from exc
        result = audit_bridges(tree, result, manifest)
    elif getattr(args, 'bridges', None):
        raise BadInput('--bridges requires --bridge-audit')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
