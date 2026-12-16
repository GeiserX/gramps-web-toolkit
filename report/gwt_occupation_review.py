"""Local review of occupations explicitly read in original acts; no write plan."""
import collections
import datetime
import json
import re
import unicodedata

import gwt_estimated_years as E
import gwt_report as R

IDENTIFIER = re.compile(r'[^\W_][\w.:-]{0,127}')
DAY = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}')
UNCERTAIN = re.compile(r'\?|\.{3}|[\[\]…]|\b(?:ilegible|illegible|unclear|illisible|dudoso|dudosa)\b', re.I)
ACT_TYPES = {'Birth', 'Baptism', 'Marriage', 'Death', 'Burial', 'Census', 'Residence'}
DEATH_TYPES = {'Death', 'Burial', 'Cremation'}
READINGS = {'documented', 'no_occupation', 'uncertain', 'not_reviewed', 'inaccessible'}
EVIDENCE = {'original', 'image', 'index', 'citation', 'transcription', 'unknown'}
KEYS = ('person', 'original_id')
LINK_KEYS = ('act_event', 'citation')
FIELDS = {*KEYS, *LINK_KEYS, 'reading', 'evidence', 'role', 'locator', 'literal', 'observed_on', 'family'}
ROLES = {'subject', 'other', 'unknown'}
ACTION = {'review_add_citation', 'review_new_occupation'}
UNRESOLVED = {'unresolved_person', 'unresolved_events', 'not_explicitly_deceased', 'unresolved_act_or_citation',
              'unresolved_marriage_family'}


def unique_pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('duplicate JSON member')
        out[key] = value
    return out


def is_id(value):
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) is not None


def day(value):
    return datetime.date.fromisoformat(value) if isinstance(value, str) and DAY.fullmatch(value) else None


def local_text(value, limit):
    return (isinstance(value, str) and 0 < len(value) <= limit and value == value.strip()
            and not any(unicodedata.category(c)[0] == 'C' or unicodedata.category(c) in {'Zl', 'Zp'} for c in value))


def literal_ok(value):
    return (local_text(value, 160) and any(c.isalpha() for c in value)
            and not UNCERTAIN.search(unicodedata.normalize('NFKC', value)))


def read_manifest(path):
    with path.open(encoding='utf-8') as stream:
        raw = stream.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError('reading manifest too large')
    doc = json.loads(raw, object_pairs_hook=unique_pairs)
    if (not isinstance(doc, dict) or doc.keys() != {'schema_version', 'readings'}
            or type(doc['schema_version']) is not int or doc['schema_version'] != 1
            or not isinstance(doc['readings'], list)):
        raise ValueError('invalid reading manifest')
    out, originals_by_citation = {}, {}
    for row in doc['readings']:
        if not isinstance(row, dict) or row.keys() - FIELDS or any(not is_id(row.get(k)) for k in KEYS):
            raise ValueError('invalid reading row')
        linked = any(k in row for k in LINK_KEYS)
        if linked and any(not is_id(row.get(k)) for k in LINK_KEYS):
            raise ValueError('supply both exact act and citation IDs, or neither')
        if 'family' in row and (not linked or not is_id(row['family'])):
            raise ValueError('a marriage family needs exact family, act and citation IDs')
        status, evidence = row.get('reading'), row.get('evidence')
        if not isinstance(status, str) or status not in READINGS or not isinstance(evidence, str) or evidence not in EVIDENCE:
            raise ValueError('unknown reading or evidence state')
        role = row.get('role')
        if not isinstance(role, str) or role not in ROLES or not local_text(row.get('locator'), 280):
            raise ValueError('invalid role or locator')
        if status == 'documented':
            if not literal_ok(row.get('literal')) or ('observed_on' in row and day(row['observed_on']) is None):
                raise ValueError('invalid literal or observed date')
        elif 'literal' in row or 'observed_on' in row:
            raise ValueError('unresolved or absent reading cannot carry a literal/date')
        if linked and originals_by_citation.setdefault(row['citation'], row['original_id']) != row['original_id']:
            raise ValueError('the same exact citation points to different declared originals')
        key = tuple(row.get(k, '') for k in KEYS + LINK_KEYS) + (evidence,)
        if key in out:
            raise ValueError('duplicate person, original, act, citation and evidence reading')
        out[key] = row
    return dict(sorted(out.items()))


def keyed(path, readings):
    classes = R.classes_of(path, R.read_json(path, object_pairs_hook=unique_pairs))
    table, ids = {}, {}
    names = ('people', 'events', 'citations', 'sources', 'tags', 'families')
    for name in names:
        if name == 'families' and not needs_family_index(ids['events'], readings):
            break
        rows = classes.get(name, [])
        if not isinstance(rows, list):
            raise ValueError('invalid object list')
        keys, handles = {}, {}
        for row in rows:
            if not isinstance(row, dict) or not is_id(row.get('handle')) or row['handle'] in handles:
                raise ValueError('invalid or duplicate handle')
            handle, gid = row['handle'], row.get('gramps_id')
            handles[handle] = row
            if gid not in (None, ''):
                if not is_id(gid) or gid in keys:
                    raise ValueError('invalid or duplicate Gramps ID')
                keys[gid] = row
        table[name], ids[name] = handles, keys
    if 'families' in table:
        table['family_event_refs'] = index_family_events(table['families'])
    return table, ids


def clear(T, obj):
    # This run is explicitly private/local; even a private conflicting tag can block it.
    if not E.visible(obj, True):
        return False
    tags = obj.get('tag_list', [])
    if not isinstance(tags, list):
        return False
    for handle in tags:
        tag = T['tags'].get(handle) if is_id(handle) else None
        name = R.text_of(tag.get('name')) if E.visible(tag, True) else None
        if not isinstance(name, str) or not name.strip() or any(p in R.fold(name) for p in ('conflict', 'contradic')):
            return False
    return True


def own_events(T, person):
    refs = person.get('event_ref_list', [])
    if not isinstance(refs, list):
        return None
    out = {}
    for ref in refs:
        if not isinstance(ref, dict) or not is_id(ref.get('ref')) or not isinstance(ref.get('role'), str):
            return None
        ev = T['events'].get(ref['ref'])
        kind = R.text_of(ev.get('type')) if isinstance(ev, dict) else None
        if not isinstance(kind, str) or not kind:
            return None
        if ref['role'] != 'Primary':
            if kind == 'Occupation':
                return None  # don't treat a non-primary occupation as the person's own or ignore it for dedupe
            continue
        if ref['ref'] in out or not clear(T, ref) or not clear(T, ev):
            return None
        out[ref['ref']] = ev
    return out


def citation_handles(T, ev):
    refs = ev.get('citation_list', [])
    if not isinstance(refs, list):
        return None
    for handle in refs:
        cite = T['citations'].get(handle) if is_id(handle) else None
        if not clear(T, cite):
            return None
        source = cite.get('source_handle')
        if not is_id(source) or not clear(T, T['sources'].get(source)):
            return None
    return frozenset(refs)


def citation_locator(cite):
    """Same source and nonempty page are a duplicate cue, never proof of an act."""
    source, page = cite.get('source_handle'), cite.get('page')
    if is_id(source) and isinstance(page, str) and page.strip():
        return source, page.strip()
    return None


def citation_aliases(citations):
    by_locator = {}
    for cite in citations:
        locator = citation_locator(cite)
        if locator is not None and by_locator.setdefault(locator, cite['handle']) != cite['handle']:
            return True
    return False


def event_day(event):
    parts = E.exact_gregorian_parts(event)
    if parts is None:
        return None
    d, m, y = parts
    try:
        return datetime.date(y, m, d)
    except ValueError:
        return None


def canonical(value):
    return ' '.join(unicodedata.normalize('NFC', value).split())


def eligible_person(T, person):
    if not clear(T, person):
        return 'unresolved_person', None
    own = own_events(T, person)
    if own is None:
        return 'unresolved_events', None
    if not any(R.text_of(ev.get('type')) in DEATH_TYPES for ev in own.values()):
        return 'not_explicitly_deceased', None
    return None, own


def needs_family_index(events, readings):
    return any('family' in r or R.text_of(events.get(r.get('act_event'), {}).get('type')) == 'Marriage'
               for r in readings.values())


def index_family_events(families):
    """Record every reference, including wrong roles and duplicate entries; neither can prove exclusivity."""
    index = collections.defaultdict(list)
    for handle, family in families.items():
        refs = family.get('event_ref_list', [])
        if not isinstance(refs, list):
            return None
        for ref in refs:
            if not isinstance(ref, dict) or not is_id(ref.get('ref')):
                return None
            index[ref['ref']].append((handle, ref))
    return index


def marriage_for_spouse(T, ids, act, row):
    family = ids.get('families', {}).get(row['family'])
    if not clear(T, family) or not clear(T, act) or R.text_of(act.get('type')) != 'Marriage':
        return False
    refs = (T.get('family_event_refs') or {}).get(act['handle'], ())
    if len(refs) != 1:
        return False
    owner, ref = refs[0]
    if owner != family['handle'] or ref.get('role') != 'Family' or not clear(T, ref):
        return False
    partners = (family.get('father_handle'), family.get('mother_handle'))
    person = ids['people'][row['person']]['handle']
    if not all(map(is_id, partners)) or partners[0] == partners[1] or person not in partners:
        return False
    children = family.get('child_ref_list', [])
    if (not isinstance(children, list) or any(not isinstance(child, dict) or not is_id(child.get('ref'))
                                              or child['ref'] in partners for child in children)):
        return False
    for handle in partners:
        partner = T['people'].get(handle)
        if not clear(T, partner):
            return False
        unions = partner.get('family_list', [])
        origins = partner.get('parent_family_list', [])
        if (not isinstance(unions, list) or not all(map(is_id, unions)) or unions.count(owner) != 1
                or not isinstance(origins, list) or not all(map(is_id, origins)) or owner in origins):
            return False
        personal_refs = partner.get('event_ref_list', [])
        if not isinstance(personal_refs, list) or not all(isinstance(r, dict) for r in personal_refs):
            return False
        personal = [r for r in personal_refs if r.get('ref') == act['handle']]
        if personal and (len(personal) != 1 or personal[0].get('role') != 'Primary' or not clear(T, personal[0])):
            return False
    return True


def decide(T, ids, own, row):
    # No aliases: require the exact person, own act or explicit spouse route, and exact citation ID.
    if row['role'] != 'subject':
        return 'review_person_role', None
    if row['reading'] in {'not_reviewed', 'inaccessible', 'uncertain'}:
        return row['reading'], None
    if 'act_event' not in row:
        return 'review_unlinked_original', None
    act, cite = ids['events'].get(row['act_event']), ids['citations'].get(row['citation'])
    if 'family' in row:
        if not marriage_for_spouse(T, ids, act, row):
            return 'unresolved_marriage_family', None
    else:
        if not act or act['handle'] not in own or R.text_of(act.get('type')) not in ACT_TYPES:
            return 'unresolved_act_or_citation', None
        if R.text_of(act.get('type')) == 'Marriage':
            owners = T.get('family_event_refs')
            if owners is None or owners.get(act['handle']):
                return 'unresolved_marriage_family', None
    if not cite or cite['handle'] not in (citation_handles(T, act) or ()):
        return 'unresolved_act_or_citation', None
    if row['reading'] == 'no_occupation':
        return 'no_occupation_in_this_reading', None
    occupations = []
    for ev in own.values():
        if R.text_of(ev.get('type')) != 'Occupation':
            continue
        refs = citation_handles(T, ev)
        if refs is None or not literal_ok(ev.get('description')) or not is_id(ev.get('gramps_id')):
            return 'unresolved_occupation', None
        occupations.append((ev, refs, canonical(ev['description'])))
    text = canonical(row['literal'])
    exact = [(ev, refs) for ev, refs, value in occupations if value == text]
    if len(exact) > 1:
        return 'review_duplicate_occupations', None
    if any(value != text and cite['handle'] in refs for _, refs, value in occupations):
        return 'review_other_occupation', None
    locator = citation_locator(cite)
    if locator is not None and any(h != cite['handle'] and citation_locator(T['citations'][h]) == locator
                                   for _, refs, _ in occupations for h in refs):
        return 'review_citation_alias', None
    if exact and cite['handle'] in exact[0][1]:
        return 'already_cited', exact[0][0]['gramps_id']
    if any(value != text and R.fold(value) == R.fold(text) for _, _, value in occupations):
        return 'review_literal_variant', None
    date = day(row.get('observed_on'))
    if date is None or date != event_day(act):
        return 'review_occupation_date', None
    if any(value != text and event_day(ev) == date for ev, _, value in occupations):
        return 'review_other_occupation', None
    if exact:
        ev = exact[0][0]
        if event_day(ev) != date:
            return 'review_existing_date', None
        return 'review_add_citation', ev['gramps_id']
    return 'review_new_occupation', None


def pair_resolution(T, ids, inputs):
    hold, own = eligible_person(T, ids['people'].get(inputs[0]['person']))
    if hold:
        return hold, None, []
    if len({row['role'] for row in inputs}) != 1:
        return 'review_person_role', None, []
    originals = [row for row in inputs if row['evidence'] == 'original']
    if not originals:
        states = {row['reading'] for row in inputs}
        return ('inaccessible' if states == {'inaccessible'} else
                'not_reviewed' if states <= {'not_reviewed', 'inaccessible'} else 'not_read_from_original'), None, []
    stated = [row for row in originals if row['reading'] not in {'not_reviewed', 'inaccessible'}]
    if not stated:
        status = 'inaccessible' if all(row['reading'] == 'inaccessible' for row in originals) else 'not_reviewed'
        return status, None, []
    signatures = {(r['role'], r['reading'], canonical(r.get('literal', '')), r.get('observed_on'), r.get('family'))
                  for r in stated}
    if len(signatures) != 1:
        return 'review_conflicting_original', None, []
    options = [(row, *decide(T, ids, own, row)) for row in stated]
    states = {state for _, state, _ in options}
    eligible_cites = [ids['citations'][r['citation']] for r, state, _ in options
                      if state in ACTION or state == 'already_cited']
    if 'review_citation_alias' in states or citation_aliases(eligible_cites):
        return 'review_citation_alias', None, []
    if 'already_cited' in states:
        target = next(target for _, state, target in options if state == 'already_cited')
        return 'already_cited', target, []
    if len(states) == 1:
        state = options[0][1]
        target = options[0][2]
        if state in ACTION and any(other != target for _, _, other in options):
            return 'review_conflicting_original', None, []
        return state, target, [r for r, _, _ in options] if state in ACTION else []
    return 'review_conflicting_original', None, []


def review(T, ids, rows, counts_only):
    pairs = collections.defaultdict(list)
    for row in rows.values():
        pairs[row['person'], row['original_id']].append(row)
    counts = collections.Counter()
    details, proposals = [], collections.defaultdict(list)
    for (person, original), inputs in sorted(pairs.items()):
        state, target, eligible = pair_resolution(T, ids, inputs)
        counts[state] += 1
        # No IDs for a person out of scope or a broken provenance chain. All output is local/private.
        if state not in UNRESOLVED and clear(T, ids['people'].get(person)):
            detail = {'person': person, 'original_id': original, 'status': state,
                      'readings': [{k: v for k, v in r.items() if k not in ('person', 'original_id')} for r in inputs]}
            if target:
                detail['occupation_event'] = target
            details.append(detail)
        for row in eligible:
            group = (person, row['observed_on'], canonical(row['literal']))
            proposals[group].append((state, target, row))
    candidates = []
    people_dates, person_literals = collections.Counter(), collections.Counter()
    by_person_locator = collections.defaultdict(set)
    for (person, date, text), inputs in proposals.items():
        people_dates[person, date] += 1
        person_literals[person, text] += 1
        for _, _, row in inputs:
            if locator := citation_locator(ids['citations'][row['citation']]):
                by_person_locator[person, locator].add(row['citation'])
    held = 0
    held_pairs = {}
    for group, inputs in sorted(proposals.items()):
        person, date, text = group
        hold = None
        if any(len(by_person_locator.get((person, citation_locator(ids['citations'][r['citation']])), ())) > 1
               for _, _, r in inputs):
            hold = 'review_citation_alias'
        elif people_dates[person, date] > 1 or person_literals[person, text] > 1:
            hold = 'review_candidate_overlap'
        if hold:
            held += 1
            held_pairs.update({(person, r['original_id']): hold for _, _, r in inputs})
            continue
        state, target, row = inputs[0]
        candidate = {'person': person, 'observed_on': date, 'literal': row['literal'], 'status': state,
                     'original_ids': sorted({r['original_id'] for _, _, r in inputs}),
                     'citations': sorted({r['citation'] for _, _, r in inputs})}
        if target:
            candidate['occupation_event'] = target
        candidates.append(candidate)
    for detail in details:
        hold = held_pairs.get((detail['person'], detail['original_id']))
        if hold and detail['status'] in ACTION:
            counts[detail['status']] -= 1
            counts[hold] += 1
            detail['status'] = hold
    out = {'schema_version': 1, 'scope': 'private local review only', 'auto_applied': 0,
           'input_people': len({p for p, _ in pairs}), 'input_originals': len({o for _, o in pairs}),
           'input_person_original_pairs': len(pairs), 'reading_rows': len(rows),
           'candidate_groups_held': held, 'status_counts': dict(sorted((s, count) for s, count in counts.items() if count)),
           'candidate_count': len(candidates)}
    if not counts_only:
        out.update(documents=details, candidates=candidates)
    return out


def run(args):
    rows = read_manifest(R.local_path(args.readings))
    T, ids = keyed(R.local_path(args.dump), rows)
    print(json.dumps(review(T, ids, rows, args.counts_only), ensure_ascii=False, indent=2))
    return 0
