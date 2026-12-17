"""Find explicit testament clauses in transcribed burials, offline and ready only for a human review."""
import argparse
from collections import Counter
from copy import deepcopy
import json
import re
import sys

import gwt_reference_contract as R

# Deliberately narrow: a supplied burial transcription with an explicit testament clause naming a notary.
# Naming a notary is orientation towards a protocol, never an identified protocol or a located act.
POINTER = re.compile(
    r'(?:test[oó]|otorg[oó]\s+testamento)\s+ante\s+el\s+escribano'
    r'(?:\s+(?:(?P<name>don\s+[^,;.]+|do[nñ]a\s+[^,;.]+)|(?P<unnamed>[^,;.]+)))?'
    r'(?:\s*[,;]\s*(?P<tail>.+?))?\s*\.?\s*', re.I)
# An internal word-joining hyphen does not start an editorial aside; a free dash can.
DISAVOWAL = re.compile(r'(?<!\w)(?<!\w[-\u2010\u2011])(?:'
                       r'(?:no|nunca|jamás)(?=\s+\w|[)\]»])|'
                       r'sin(?=\s+(?!(?:de|del)\b)'
                       r'(?!(?:indicar|precisar|especificar)\s+(?:la\s+)?(?:jurisdicci[oó]n|parroquia|localidad)\b)\w))', re.I)

# The punctuation supplied by the transcription must mark the place itself. Neither the
# end of the line nor capital letters distinguish a name from the words that follow it.
LOCATIVE_MARK = r'(?i:en)(?:\s+(?i:la villa de|el lugar de|la ciudad de|la parroquia de|el municipio de))?\s+'
MARKED_PLACE = re.compile(LOCATIVE_MARK + r'(?:«(?P<guillemet>[^«»"]+?)»|"(?P<quote>[^«»"]+?)")\s*(?:[,;.]|$)')


def explicit_place(tail):
    match = MARKED_PLACE.match(tail)
    if match is None:
        return None
    place = (match['guillemet'] or match['quote']).strip()
    return place or None


def pointer_from(record):
    R.exact_fields(record, 'origin record_kind literal calendar burial_date', 'burial record')
    R.validate_origin(record['origin'])
    R.require(record['record_kind'] in ('transcribed_burial', 'unknown'), 'invalid burial record kind')
    R.text(record['literal'], 'burial literal', 1600)
    R.text(record['burial_date'], 'burial date', 128, optional=True)
    R.require(record['calendar'] in ('gregorian', 'julian', 'unknown'), 'invalid burial calendar')
    if record['record_kind'] != 'transcribed_burial':
        return None
    literal = record['literal'].strip()
    # "no testó" and other negatives never match the anchored clause grammar below.
    found = POINTER.fullmatch(literal)
    if not found:
        return None
    tail = found['tail'] or ''
    if DISAVOWAL.search(tail):
        return None
    place = explicit_place(tail)
    date = {'literal': None, 'precision': 'unknown', 'calendar': record['calendar'], 'from': None, 'to': None,
            'basis': 'unknown'}
    # The whole clause, mention included, stays in pointer.literal for review; no locator is
    # promoted from an honorific or capitalization. Locator fields come only from a dated review.
    target = dict(act_kind='notarial_protocol', date=date, place_literal=place,
                  locator_literal=None, locator_kind='none', locator=None, person_or_pair=None)
    state = deepcopy(R.PENDING)
    state['locating'] = 'insufficient'  # a named notary never locates a protocol by itself
    return dict(origin=deepcopy(record['origin']), target=target, resolution=state,
                pointer=dict(relation='burial_to_notarial_protocol', reading='partial', literal=literal),
                comparison=dict(independence='undetermined', basis_refs=[]))


def review_map(reviews):
    R.require(isinstance(reviews, list) and len(reviews) <= 2000, 'invalid review list')
    lookup = {}
    for item in reviews:
        R.exact_fields(item, 'origin_locator pointer_literal act_kind locator_kind locator person_or_pair resolution', 'review')
        R.text(item['origin_locator'], 'review origin locator')
        R.text(item['pointer_literal'], 'review literal pointer', 1600)
        key = (item['origin_locator'], item['pointer_literal'], item['act_kind'])
        R.require(item['act_kind'] == 'notarial_protocol', 'invalid review act kind')
        R.require(key not in lookup, 'duplicate review for the same pointer')
        resolution = item['resolution']
        R.require(isinstance(resolution, dict) and resolution.get('reviewed_at') and resolution.get('basis_refs'),
                  'review needs a date and evidence')
        lookup[key] = item
    return lookup


def scan(doc):
    R.exact_fields(doc, 'schema_version burial_records reviews', 'burial manifest')
    R.require(type(doc['schema_version']) is int and doc['schema_version'] == 1, 'expected burial schema version 1')
    R.require(isinstance(doc['burial_records'], list) and len(doc['burial_records']) <= 2000, 'invalid burial record list')
    lookup = review_map(doc['reviews'])
    rows, ignored = [], 0
    for record in doc['burial_records']:
        row = pointer_from(record)
        if row is None:
            ignored += 1
            continue
        key = (row['origin']['locator_literal'], row['pointer']['literal'], row['target']['act_kind'])
        if key in lookup:
            item = lookup.pop(key)
            # Cotejo does not replace the place actually written in the testament clause.
            for field in ('locator_kind', 'locator', 'person_or_pair'):
                row['target'][field] = deepcopy(item[field])
            row['resolution'] = deepcopy(item['resolution'])
        rows.append(row)
    R.require(not lookup, 'review does not match an exact detected pointer')
    manifest = R.validate_manifest(dict(schema_version=1, references=rows))
    by_disposition = Counter()
    for row in rows:
        s = row['resolution']
        resolved = s['target_reading'] == 'original_read' or s['reconciliation'] == 'already_cited'
        if resolved:
            by_disposition['no_repeat'] += 1
        elif s['request'] == 'already_requested':
            by_disposition['awaiting_reply'] += 1
        else:
            by_disposition['needs_review'] += 1
    counts = dict(inputs=len(doc['burial_records']), not_matched=ignored, references=len(rows),
                  needs_review=by_disposition['needs_review'], awaiting_reply=by_disposition['awaiting_reply'],
                  no_repeat=by_disposition['no_repeat'])
    return manifest, counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', help='local JSON with transcribed burial clauses and optional reviewed matches')
    parser.add_argument('--private-local', action='store_true', required=True, help='explicit local-only use')
    parser.add_argument('--show-references', action='store_true', help='include private literals and locators, not just counts')
    args = parser.parse_args(argv)
    try:
        result, counts = scan(R.load_local(args.manifest))
    except (ValueError, OSError):
        # Do not print private path names, excerpts or raw parser data on error.
        print('gwt-notarial-refs: invalid or unreadable private manifest; no results emitted', file=sys.stderr)
        return 2
    out = dict(schema_version=1, scope='private local review only; no requests', counts=counts)
    if args.show_references:
        out['references'] = result['references']
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
