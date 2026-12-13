"""Connection checker over a raw Gramps export {fam, ppl} (read only, stdlib).

Reports, never edits:
  unlinked   people with no blood or marriage path to ROOT (components, by size)
  unsourced  parent links (child_ref) with no citation on the link
  homonyms   unlinked people sharing a normalised name with another person
  gaps       direct ancestors with a missing parent, by generation
Counts first, names only on request. No deletion, no write."""
import collections, unicodedata


def _norm(s):
    # drop the accent marks only: 'Ángel' matches 'Angel', and a Cyrillic or Greek name keeps its letters
    s = ''.join(c for c in unicodedata.normalize('NFKD', s or '') if not unicodedata.combining(c)).lower()
    return ' '.join(s.split())


def _name(p):
    n = p.get('primary_name') or {}
    sl = n.get('surname_list') or []
    return _norm((n.get('first_name') or '') + ' ' + (sl[0].get('surname', '') if sl else ''))


def check(d, root_id, max_listed=50, events=None):
    P = {p['handle']: p for p in d['ppl']}
    G = {p['gramps_id']: p['handle'] for p in d['ppl']}
    root = G[root_id]
    adj = collections.defaultdict(set)
    parents = collections.defaultdict(list)
    unsourced = []
    sourced_person = set()
    if events:   # {'ev': [[handle, type, n_citations]], 'pe': [[person_handle, [event_handles]]]}
        ec = {e[0]: (e[1], e[2]) for e in events['ev']}
        for ph, ehs in events['pe']:
            if any(ec.get(e, ('', 0))[0] in ('Birth', 'Baptism', 'Christening') and ec[e][1] for e in ehs):
                sourced_person.add(ph)
    for f in d['fam']:
        fa, mo = f.get('father_handle'), f.get('mother_handle')
        if fa and mo:
            adj[fa].add(mo); adj[mo].add(fa)
        for c in f.get('child_ref_list', []):
            h = c['ref']
            for x in (fa, mo):
                if x:
                    adj[h].add(x); adj[x].add(h)
            parents[h].append((fa, mo))
            if not c.get('citation_list') and h not in sourced_person:
                unsourced.append((f['gramps_id'], P[h]['gramps_id'] if h in P else '?'))
    seen, stack = {root}, [root]
    while stack:
        for y in adj[stack.pop()]:
            if y not in seen:
                seen.add(y); stack.append(y)
    unlinked = [h for h in P if h not in seen]
    comp, comps = set(), []
    for h in unlinked:
        if h in comp: continue
        c, st = {h}, [h]
        while st:
            for y in adj[st.pop()]:
                if y not in c: c.add(y); st.append(y)
        comp |= c; comps.append(c)
    names = collections.defaultdict(list)
    for h in P:
        names[_name(P[h])].append(h)
    homonyms = [(k, [P[h]['gramps_id'] for h in v]) for k, v in names.items()
                if k.strip() and len(v) > 1 and any(h not in seen for h in v)]
    gaps = collections.Counter()
    ends = []
    # each ancestor counted once, at the shortest Ahnentafel number (implex and cycles safe):
    # a strictly shorter number re-pushes and re-processes, moving any gap already counted
    seen_anc = {root: 1}
    recorded = {}
    stack = [(root, 1)]
    while stack:
        h, n = stack.pop()
        if n.bit_length() > seen_anc[h].bit_length():
            continue  # stale entry: a shorter number was found after this push
        ps = parents.get(h, [])
        if not ps or not (ps[0][0] and ps[0][1]):
            g = n.bit_length() - 1
            if h in recorded:
                old = recorded[h]
                gaps[old] -= 1
                if not gaps[old]:
                    del gaps[old]
                ends.remove((old, P[h]['gramps_id']))
            gaps[g] += 1; ends.append((g, P[h]['gramps_id']))
            recorded[h] = g
        for fa, mo in ps[:1]:
            for x, m in ((fa, 2 * n), (mo, 2 * n + 1)):
                if x and (x not in seen_anc or m.bit_length() < seen_anc[x].bit_length()):
                    seen_anc[x] = m
                    stack.append((x, m))
    return dict(
        people=len(P), linked=len(seen), unlinked=len(unlinked),
        components=sorted((len(c) for c in comps), reverse=True)[:max_listed],
        unsourced_links=len(unsourced), unsourced_sample=unsourced[:max_listed],
        homonym_groups=len(homonyms), homonym_sample=homonyms[:max_listed],
        ancestor_gaps_by_generation=dict(sorted(gaps.items())),
        nearest_gaps=sorted(ends)[:max_listed])
