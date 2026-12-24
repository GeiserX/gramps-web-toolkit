"""Offline, read-only review before proposing secondary citation changes."""
import collections
import datetime
import json
import re
import sys
import unicodedata

import gwt_estimated_years as E
import gwt_report as R

ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:+-]{0,95}')
FIELDS = {'testigo', 'padrino', 'naturaleza', 'feligresia', 'nota', 'asiento', 'fecha', 'lugar'}
SINGLE = {'naturaleza', 'feligresia', 'fecha', 'lugar'}
CLASSES = {'Event': 'events', 'Citation': 'citations', 'Source': 'sources', 'Note': 'notes', 'Place': 'places'}
CARRIERS = {'citation-page', 'event-description', 'citation-note', 'event-note'}
SCOPES = {'checked', 'unverified', 'protected'}
UNCERTAIN = re.compile(r'\?|\.{3}|[\[\]…]|\b(?:dudos[ao]s?|ilegible|inciert[ao]s?)\b', re.I)


def require(ok):
    if not ok:
        raise ValueError('invalid citation-detail input')


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def key(value):
    return isinstance(value, str) and ID.fullmatch(value) is not None


def text(value):
    if isinstance(value, dict):
        value = value.get('string')
    return value if isinstance(value, str) else None


def literal(value, size):
    return (isinstance(value, str) and 0 < len(value) <= size and value == value.strip()
            and not any(unicodedata.category(c).startswith('C') for c in value))


def norm(value):
    return ' '.join(unicodedata.normalize('NFC', value).casefold().split())


def span(value, source):
    return re.search(r'(?<!\w)' + re.escape(norm(value)) + r'(?!\w)', norm(source)) is not None


def proposal_rows(doc):
    require(isinstance(doc, dict) and set(doc) == {'schema_version', 'proposals'} and
            type(doc['schema_version']) is int and doc['schema_version'] == 1 and
            isinstance(doc['proposals'], list))
    out = collections.defaultdict(list)
    cases = set()
    for row in doc['proposals']:
        required = {'case', 'event', 'citation', 'field', 'role', 'value', 'scope'}
        require(isinstance(row, dict) and required <= set(row) <= required | {'attested'})
        require(all(key(row[k]) for k in ('case', 'event', 'citation', 'role')) and row['case'] not in cases
                and row['field'] in FIELDS and row['scope'] in SCOPES and literal(row['value'], 500))
        if row['field'] == 'fecha':
            require(re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', row['value']) and
                    datetime.date.fromisoformat(row['value']).isoformat() == row['value'])
        if row['field'] == 'lugar':
            require(key(row['value']))  # Exact Gramps place ID, not a place label.
        if 'attested' in row:
            proof = row['attested']
            require(isinstance(proof, dict) and proof.get('carrier') in CARRIERS)
            note = proof['carrier'].endswith('-note')
            binding = {'carrier', 'clause', 'field', 'role', 'value'}
            require(set(proof) == (binding | {'note'} if note else binding) and
                    row['field'] not in {'fecha', 'lugar'} and
                    all(proof[k] == row[k] for k in ('field', 'role', 'value')) and
                    literal(proof['clause'], 1200) and not UNCERTAIN.search(proof['clause']) and
                    span(row['value'], proof['clause']) and (not note or key(proof['note'])))
        identity = (row['event'], row['citation'], row['field'], row['role'], norm(row['value']))
        # Place identifiers, unlike prose, are exact and case-sensitive.
        if row['field'] == 'lugar':
            identity = (*identity[:-1], row['value'])
        out[identity].append(row)
        cases.add(row['case'])
    return out


def object_index(doc):
    require(isinstance(doc, dict) and isinstance(doc.get('objects'), dict))
    raw = doc['objects']
    require(all(not (k in raw and v in raw) for k, v in CLASSES.items()))
    out = {}
    for cls, name in CLASSES.items():
        rows = raw.get(name, raw.get(cls, []))
        require(isinstance(rows, list))
        handles, ids = {}, {}
        for obj in rows:
            require(isinstance(obj, dict) and key(obj.get('handle')) and obj['handle'] not in handles)
            handles[obj['handle']] = obj
            gid = obj.get('gramps_id')
            if gid not in (None, ''):
                require(key(gid) and gid not in ids)
                ids[gid] = obj
        out[name] = (handles, ids)
    return out


def refs(obj, name):
    value = obj.get(name)
    if not isinstance(value, list) or not all(map(key, value)) or len(set(value)) != len(value):
        return None
    return value


def protected(obj):
    return isinstance(obj, dict) and obj.get('private', False) is not False


def linked_detail(index, row):
    event = index['events'][1].get(row['event'])
    cite = index['citations'][1].get(row['citation'])
    if row['scope'] == 'protected' or protected(event) or protected(cite):
        return 'held-protected', None, None
    if event is None or cite is None:
        return 'held-link', None, None
    covers = refs(event, 'citation_list')
    source_h = cite.get('source_handle')
    source = index['sources'][0].get(source_h) if key(source_h) else None
    if protected(source):
        return 'held-protected', None, None
    if covers is None or cite['handle'] not in covers or source is None:
        return 'held-link', None, None
    carriers, incomplete, confidential = {}, False, False
    for prefix, obj, field in (('citation', cite, 'page'), ('event', event, 'description')):
        item = text(obj.get(field))
        if item is not None:
            carriers[(prefix + '-' + field, '')] = item
        elif obj.get(field) is not None:
            incomplete = True
        handles = refs(obj, 'note_list')
        if handles is None:
            incomplete = True
        for h in handles or ():
            note = index['notes'][0].get(h)
            if protected(note):
                confidential = True
            elif note is None or not key(note.get('gramps_id')) or text(note.get('text')) is None:
                incomplete = True
            else:
                carriers[(prefix + '-note', note['gramps_id'])] = text(note['text'])
    if confidential:
        return 'held-protected', None, None
    if incomplete:
        return 'held-detail', None, None
    return None, event, carriers


def structured(index, event, carriers, row):
    field, value = row['field'], row['value']
    if field == 'fecha':
        parts = E.exact_gregorian_parts(event)
        if parts:
            try:
                d, m, y = parts
                return 'covered-structured' if datetime.date(y, m, d).isoformat() == value else 'held-stored-conflict'
            except ValueError:
                return 'held-detail'
    if field == 'lugar' and event.get('place') not in (None, ''):
        h = event['place']
        place = index['places'][0].get(h) if key(h) else None
        if protected(place):
            return 'held-protected'
        if place is None or not key(place.get('gramps_id')):
            return 'held-detail'
        return 'covered-structured' if place['gramps_id'] == value else 'held-stored-conflict'
    if field == 'asiento' and norm(carriers.get(('citation-page', ''), '')) == norm(value):
        return 'covered-structured'
    return None


def verdict(index, entries, conflict, protected_pair):
    if protected_pair:
        return 'held-protected'
    row = entries[0]
    state, event, carriers = linked_detail(index, row)
    if state is not None:
        return state
    result = structured(index, event, carriers, row)
    if result == 'held-protected':
        return result
    if conflict:
        return 'held-proposal-conflict'
    if any(r['scope'] != 'checked' for r in entries):
        return 'held-scope'
    if result is not None:
        return result
    if UNCERTAIN.search(row['value']):
        return 'held-reading'
    proofs = [r['attested'] for r in entries if 'attested' in r]
    if proofs:
        # The operator attests that this clause is affirmative evidence of this field/role/value.
        # Refind a complete line, not a substring: adding a negation elsewhere on the line invalidates it.
        # An identically worded line on a different note does not qualify.
        if all(norm(p['clause']) in {norm(s) for s in carriers.get((p['carrier'], p.get('note', '')), '').splitlines()}
               for p in proofs):
            return 'covered-attested-text'
        return 'held-stale-attestation'
    if row['field'] != 'lugar' and any(span(row['value'], x) for x in carriers.values()):
        return 'review-text-match'  # A mention alone does not establish role or affirmative assertion.
    return 'review-not-matched'  # Never infer absence from free text or authorize a mutation.


def compare(dump, manifest):
    entries, index = proposal_rows(manifest), object_index(dump)
    variants = collections.Counter(identity[:-1] for identity in entries)
    held_pairs = {identity[:2] for identity, rows in entries.items() if any(r['scope'] == 'protected' for r in rows)}
    out = []
    for identity, rows in sorted(entries.items()):
        status = verdict(index, rows, identity[2] in SINGLE and variants[identity[:-1]] > 1, identity[:2] in held_pairs)
        out.append({'cases': sorted(r['case'] for r in rows), 'status': status})
    return {'schema_version': 1, 'mode': 'private-local-review-only', 'proposals': sum(map(len, entries.values())),
            'distinct': len(out), 'duplicates': sum(map(len, entries.values())) - len(out), 'rows': out}


def run(args):
    out = compare(R.read_json(R.local_path(args.dump), object_pairs_hook=unique),
                  R.read_json(R.local_path(args.proposals), object_pairs_hook=unique))
    if args.counts_only:
        out['counts'] = dict(sorted(collections.Counter(r['status'] for r in out.pop('rows')).items()))
    print(json.dumps(out, ensure_ascii=False))
    return 0
