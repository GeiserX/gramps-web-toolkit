"""gwt-report links: every person's recorded family connection to a root, and who has none.

Offline and read-only. A connection is a chain of RECORDED family references, never proof of kinship: surnames,
citations, event roles (witness, godparent) and person associations are never edges. A family makes these steps:
spouse between its parents, parent and child between each parent and each child, and sibling between its children
only when it records no parent at all. A membership is two-sided when the family record and the person's own list
agree (father/mother and family_list; child_ref_list and parent_family_list); when only one side states it, the step
is one-sided. A person is `connected` when a path of two-sided steps reaches the root, `one_sided` when every path
needs at least one one-sided step, and `outside` when nothing reaches. The path shown uses the fewest one-sided
steps first, then the fewest steps, then the lowest handles, so file order never decides. Consistency problems are
listed, never repaired, and the report authorizes no deletion.

Ids only by default: --names adds names, --include-private identifies people marked private (and with --names
names them). A private person always counts and still carries paths; without --include-private it shows as
`private`, with no id, and a private family or child reference shows no id or relation.
"""
import collections
import heapq
import json

import gwt_report as R

# least claiming first: when two records make the same step, the least claiming kind is the one shown
KIND_ORDER = ('family-nonblood', 'family', 'blood', 'sibling', 'spouse')
STRENGTH_ORDER = ('weak', 'probable', 'unmarked', 'confirmed')  # weakest first
BLOOD, FAMILY = ('Birth',), ('', 'Unknown', 'Adopted')  # every other child relation is family-nonblood
STATUSES = ('connected', 'one_sided', 'outside')
SAMPLE = 5

TEXT = {
    'en': {'summary': 'Summary', 'people': ('person', 'people'), 'connected': 'connected through two-sided records',
           'one_sided': 'connected only through a one-sided family reference', 'outside': 'no recorded connection',
           'component': ('group', 'groups'), 'problem': ('consistency problem', 'consistency problems'),
           'weakest': 'weakest link', 'one_sided_step': 'one-sided', 'group': 'group of',
           'deletion': 'This report deletes nothing and authorizes no deletion.'},
    'es': {'summary': 'Resumen', 'people': ('persona', 'personas'), 'connected': 'conectadas por registros recíprocos',
           'one_sided': 'conectadas solo por una referencia familiar unilateral',
           'outside': 'sin conexión registrada', 'component': ('grupo', 'grupos'),
           'problem': ('problema de consistencia', 'problemas de consistencia'), 'weakest': 'enlace más débil',
           'one_sided_step': 'unilateral', 'group': 'grupo de',
           'deletion': 'Este informe no borra nada ni autoriza borrado alguno.'},
    'fr': {'summary': 'Résumé', 'people': ('personne', 'personnes'),
           'connected': 'reliées par des fiches réciproques',
           'one_sided': 'reliées seulement par une référence familiale unilatérale',
           'outside': 'sans lien enregistré', 'component': ('groupe', 'groupes'),
           'problem': ('problème de cohérence', 'problèmes de cohérence'), 'weakest': 'maillon le plus faible',
           'one_sided_step': 'unilatéral', 'group': 'groupe de',
           'deletion': "Ce rapport ne supprime rien et n'autorise aucune suppression."},
}


# ---- graph ---------------------------------------------------------------------------------------------------------

def child_kind(rel):
    rel = R.text_of(rel)
    return 'blood' if rel in BLOOD else 'family' if rel in FAMILY else 'family-nonblood'


def memberships(T, fh, fam):
    """{(person, 'parent'|'child'): {'record': bool, 'pointer': bool, 'refs': [child_ref], 'slot': 'father'|'mother'}}
    for one family, plus the problems its references show. Only people in the tree become members."""
    people, out, problems = T['people'], {}, []

    def member(h, role):
        return out.setdefault((h, role), {'record': False, 'pointer': False, 'refs': [], 'slot': None})

    for slot in ('father', 'mother'):
        h = fam.get(slot + '_handle')
        if not h:
            continue
        if h not in people:
            problems.append(('family_parent_not_in_tree', None, fh))
            continue
        m = member(h, 'parent')
        m['record'], m['slot'] = True, m['slot'] or slot
    for ref in fam.get('child_ref_list') or []:
        h = ref.get('ref') if isinstance(ref, dict) else None
        if not h:
            continue
        if h not in people:
            problems.append(('family_child_not_in_tree', None, fh))
            continue
        m = member(h, 'child')
        m['record'] = True
        m['refs'].append(ref)  # a child listed twice (Birth and Foster) keeps both records
    return out, problems


def add_pointers(T, members_of, problems):
    """Each person's own family_list and parent_family_list, as the pointer side of a membership."""
    for h in sorted(T['people']):
        p = T['people'][h]
        for key, role, missing in (('family_list', 'parent', 'missing_spouse_family'),
                                   ('parent_family_list', 'child', 'missing_parent_family')):
            for fh in p.get(key) or []:
                if fh not in members_of:
                    problems.append((missing, h, fh))
                    continue
                m = members_of[fh].setdefault((h, role), {'record': False, 'pointer': False, 'refs': [],
                                                          'slot': None})
                m['pointer'] = True


ONE_SIDED_PROBLEM = {
    ('parent', True): 'family_spouse_without_person_family',
    ('parent', False): 'person_family_without_family_spouse',
    ('child', True): 'family_child_without_person_parent_family',
    ('child', False): 'person_parent_family_without_family_child',
}


def family_graph(T):
    """(edges, problems). edges[a][b] is the list of origins of the step a -> b, each a dict with the step kind,
    the role b has seen from a, the family, whether both memberships are two-sided, and the child_ref behind a
    parent-child step. problems is a sorted list of (kind, person handle or None, family handle)."""
    members_of, problems = {}, []
    for fh in sorted(T['families']):
        members_of[fh], found = memberships(T, fh, T['families'][fh])
        problems += found
    add_pointers(T, members_of, problems)
    edges = collections.defaultdict(lambda: collections.defaultdict(list))

    def link(a, b, origin_ab, origin_ba):
        if a != b:
            edges[a][b].append(origin_ab)
            edges[b][a].append(origin_ba)

    for fh in sorted(members_of):
        ms = members_of[fh]
        for (h, role), m in sorted(ms.items()):
            if m['record'] != m['pointer']:
                problems.append((ONE_SIDED_PROBLEM[(role, m['record'])], h, fh))
        parents = sorted((h, m) for (h, role), m in ms.items() if role == 'parent')
        children = sorted((h, m) for (h, role), m in ms.items() if role == 'child')
        two = lambda m1, m2: m1['record'] and m1['pointer'] and m2['record'] and m2['pointer']
        for i, (a, ma) in enumerate(parents):
            for b, mb in parents[i + 1:]:
                o = {'kind': 'spouse', 'family': fh, 'two_sided': two(ma, mb), 'ref': None}
                link(a, b, dict(o, role='spouse'), dict(o, role='spouse'))
        for p, mp in parents:
            for c, mc in children:
                for child_ref in mc['refs'] or [None]:
                    ref = child_ref if mp['record'] else None  # a parent the family does not record has no relation
                    rel = ref.get('frel' if mp['slot'] == 'father' else 'mrel') if ref else None
                    o = {'kind': child_kind(rel) if ref else 'family', 'family': fh, 'two_sided': two(mp, mc),
                         'ref': child_ref, 'child': c, 'parent_slot': mp['slot']}
                    link(p, c, dict(o, role='child'), dict(o, role='parent'))
        recorded = T['families'][fh].get('father_handle') or T['families'][fh].get('mother_handle')
        if not parents and not recorded:  # a parent not in the tree is still a recorded parent: no shortcut
            for i, (a, ma) in enumerate(children):
                for b, mb in children[i + 1:]:
                    o = {'kind': 'sibling', 'family': fh, 'two_sided': two(ma, mb), 'ref': None}
                    link(a, b, dict(o, role='sibling'), dict(o, role='sibling'))
    return edges, sorted(set(problems), key=lambda x: (x[0], x[1] or '', x[2]))


def origin_strength(T, o, weak_tags):
    fam = T['families'][o['family']]
    if o['ref'] is not None and o.get('child') in T['people'] and isinstance(o['ref'], dict):
        return R.link_class(T, (o['child'], None, None, o['family'], o['ref']), weak_tags)
    if R.tagged_weak(T, fam, weak_tags):
        return 'weak'
    return 'unmarked'


def step_of(T, origins, weak_tags):
    """One step from all the records that make it: the least claiming kind, the weakest strength, two-sided when any
    record makes it two-sided."""
    return {
        'kind': min((o['kind'] for o in origins), key=KIND_ORDER.index),
        'roles': sorted({o['role'] for o in origins}),
        'two_sided': any(o['two_sided'] for o in origins),
        'strength': min((origin_strength(T, o, weak_tags) for o in origins), key=STRENGTH_ORDER.index),
        'origins': origins,
    }


def best_paths(edges, root):
    """({handle: path}, {handle: one-sided steps}) for everyone the root reaches: fewest one-sided steps, then fewest
    steps, then the lowest handle sequence. A path is a tuple of handles starting at root."""
    best = {root: ((0, 0), (root,))}
    heap = [(0, 0, (root,))]
    while heap:
        one, n, path = heapq.heappop(heap)
        cur = path[-1]
        if best[cur] != ((one, n), path):
            continue
        for other in sorted(edges.get(cur, ())):
            cost = (one + (not any(o['two_sided'] for o in edges[cur][other])), n + 1)
            cand = (cost, path + (other,))
            if other not in best or cand < best[other]:
                best[other] = cand
                heapq.heappush(heap, (cost[0], cost[1], cand[1]))
    return {h: v[1] for h, v in best.items()}, {h: v[0][0] for h, v in best.items()}


def outside_groups(edges, rest):
    """The people the root does not reach, in connected groups, one pass over them all."""
    groups, seen = [], set()
    for h in sorted(rest):
        if h in seen:
            continue
        seen.add(h)
        todo, members = collections.deque([h]), []
        while todo:
            cur = todo.popleft()
            members.append(cur)
            for other in edges.get(cur, ()):
                if other not in seen:
                    seen.add(other)
                    todo.append(other)
        groups.append(sorted(members))
    return sorted(groups, key=lambda g: (-len(g), g[0]))


def links(T, root, weak_tags=R.WEAK_TAGS):
    """The report, keyed by handle: every reached person's status, distance and path of steps, the outside
    groups, the consistency problems, the counts and deletion_authorized, always False."""
    edges, problems = family_graph(T)
    paths, one_sided = best_paths(edges, root)
    people = {}
    for h, path in paths.items():
        steps = [dict(step_of(T, edges[a][b], weak_tags), person=b) for a, b in zip(path, path[1:])]
        people[h] = {
            'status': 'connected' if one_sided[h] == 0 else 'one_sided',
            'distance': len(steps), 'one_sided_steps': one_sided[h], 'path': steps,
            'weakest': min((s['strength'] for s in steps), key=STRENGTH_ORDER.index) if steps else 'confirmed',
        }
    groups = outside_groups(edges, set(T['people']) - set(paths))
    statuses = collections.Counter(e['status'] for e in people.values())
    counts = {'people': len(T['people']), 'connected': statuses['connected'], 'one_sided': statuses['one_sided'],
              'outside': sum(len(g) for g in groups), 'outside_groups': len(groups), 'problems': len(problems)}
    return {'root': root, 'people': people, 'outside': groups, 'problems': problems, 'counts': counts,
            'deletion_authorized': False}


# ---- output --------------------------------------------------------------------------------------------------------

def is_private(person):
    return bool(person.get('private') or (person.get('primary_name') or {}).get('private'))


def shown(T, h, names, include_private):
    """{'id', 'name'} of a person as this report may show them; a private person is only `private`."""
    if h is None:
        return {'id': None, 'private': False}
    p = T['people'][h]
    if is_private(p) and not include_private:
        return {'id': None, 'private': True}
    out = {'id': p.get('gramps_id') or h, 'private': is_private(p)}
    if names:
        out['name'] = R.label(p)
    return out


def family_id(T, fh, include_private):
    fam = T['families'].get(fh)
    if fam is None:
        return fh  # a dangling pointer names a family that is not in the file; its handle is all there is
    if fam.get('private') and not include_private:
        return None
    return fam.get('gramps_id') or fh


def hidden_kind(o, include_private):
    """Whether the origin's kind comes from a private child reference, so showing it would tell its relation."""
    return not include_private and isinstance(o['ref'], dict) and bool(o['ref'].get('private')) \
        and o['kind'] not in ('spouse', 'sibling')


def origin_json(T, o, include_private):
    out = {'family': family_id(T, o['family'], include_private),
           'kind': 'private' if hidden_kind(o, include_private) else o['kind'], 'two_sided': o['two_sided']}
    ref = o['ref'] if isinstance(o['ref'], dict) else None
    if ref is not None and o['kind'] != 'spouse' and (include_private or not ref.get('private')):
        out['frel'], out['mrel'] = R.text_of(ref.get('frel')), R.text_of(ref.get('mrel'))
    return out


def report_json(T, rep, names=False, include_private=False):
    """The report as JSON-ready data: people by Gramps id, private people redacted unless include_private."""
    who = lambda h: shown(T, h, names, include_private)
    people = []
    for h, e in sorted(rep['people'].items(), key=lambda kv: (kv[1]['distance'], kv[0])):
        people.append(dict(who(h), status=e['status'], distance=e['distance'], one_sided_steps=e['one_sided_steps'],
                           weakest=e['weakest'],
                           path=[dict(who(s['person']), roles=s['roles'], two_sided=s['two_sided'],
                                      kind='private' if any(hidden_kind(o, include_private) for o in s['origins'])
                                      else s['kind'],
                                      strength=s['strength'],
                                      origins=[origin_json(T, o, include_private) for o in s['origins']])
                                 for s in e['path']]))
    return {
        'root': who(rep['root']), 'counts': rep['counts'], 'people': people,
        'outside': [{'size': len(g), 'members': [who(h) for h in g]} for g in rep['outside']],
        'problems': [dict(kind=k, person=who(h), family=family_id(T, fh, include_private))
                     for k, h, fh in rep['problems']],
        'deletion_authorized': False,
    }


def plural(n, forms):
    return forms[0] if n == 1 else forms[1]


def tag(person):
    if person['id'] is None:
        return 'private' if person['private'] else '?'
    return f"{person['name']} ({person['id']})" if person.get('name') else person['id']


def render_text(data, lang='en'):
    """Summary, the one-sided people with their paths, the outside groups and the problems. People connected
    through two-sided records are only counted here; --json lists them all."""
    t, c = TEXT[lang], data['counts']
    lines = [f"{t['summary']}: {c['people']} {plural(c['people'], t['people'])}; {c['connected']} {t['connected']}; "
             f"{c['one_sided']} {t['one_sided']}; {c['outside']} {t['outside']} "
             f"({c['outside_groups']} {plural(c['outside_groups'], t['component'])}); "
             f"{c['problems']} {plural(c['problems'], t['problem'])}"]
    for e in data['people']:
        if e['status'] != 'one_sided':
            continue
        steps = ' > '.join(tag(s) + f" [{s['kind']}{'' if s['two_sided'] else ', ' + t['one_sided_step']}]"
                           for s in e['path'])
        lines.append(f"{tag(e)}: {e['distance']}, {t['weakest']} {e['weakest']}: {tag(data['root'])} > {steps}")
    for g in data['outside']:
        sample = ', '.join(tag(m) for m in g['members'][:SAMPLE]) + (', ...' if g['size'] > SAMPLE else '')
        lines.append(f"{t['group']} {g['size']} {plural(g['size'], t['people'])}: {sample}")
    for p in data['problems']:
        lines.append(f"{p['kind']}: {tag(p['person']) if p['person']['id'] or p['person']['private'] else '-'} "
                     f"{p['family'] or 'private'}")
    lines.append(t['deletion'])
    return '\n'.join(lines) + '\n'


# ---- command line --------------------------------------------------------------------------------------------------

def add_arguments(sub):
    """The `links` subcommand, for gwt_report.build_parser."""
    a = sub.add_parser('links', help="every person's recorded family connection to a root, and who has none")
    a.add_argument('dump')
    a.add_argument('--root', required=True, help='Gramps id of the person every connection is measured from')
    a.add_argument('--lang', choices=sorted(TEXT), default='en', help='language of the text output')
    a.add_argument('--json', action='store_true', help='every person, with each step and the records behind it')
    a.add_argument('--names', action='store_true', help='also show the names of people not marked private')
    a.add_argument('--include-private', action='store_true',
                   help='also identify people marked private (and name them with --names)')
    a.add_argument('--weak-tag', action='append', metavar='TEXT',
                   help='a tag whose name holds TEXT (accents and case ignored) marks a weak link; repeat for more '
                        f"(default: {', '.join(R.WEAK_TAGS)})")
    return a


def run(args):
    T = R.load(R.local_path(args.dump))
    weak = tuple(R.fold(w) for w in args.weak_tag) if args.weak_tag else R.WEAK_TAGS
    rep = links(T, R.person_handle(T, args.root), weak)
    data = report_json(T, rep, args.names, args.include_private)
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=1))
    else:
        print(render_text(data, args.lang), end='')
    return 0
