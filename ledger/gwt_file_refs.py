"""Trace transcribed marriage-file references, keeping certified copies apart from book entries."""
import argparse
from collections import Counter
from copy import deepcopy
import json
import re
import sys

from gwt_levy_refs import reference_date
import gwt_reference_contract as R

ACTS = {'bautismo': 'baptism', 'nacimiento': 'birth', 'matrimonio': 'marriage', 'defunción': 'death'}
ACT = (r'(?P<act>bautismo|nacimiento|matrimonio|defunción)'
       r'(?: de fecha (?P<date>[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}|[0-9]{4}(?:-[0-9]{2}(?:-[0-9]{2})?)?))?')
FILE_CLAUSE = re.compile(r'se acompaña copia certificada de la partida de ' + ACT +
                         r'(?: en (?P<copy>[^;]+))?(?:; consta el asiento en (?P<book>[^;]+))?', re.I)
BOOK_CLAUSE = re.compile(r'consta la partida de ' + ACT + r' en (?P<book>[^;]+)', re.I)
UNCERTAIN = re.compile(r'\b(?:no|sin|nunca|jamás|quizá|acaso)\b|[?\[\]]', re.I)


def unknown_date(calendar='unknown'):
    return dict(literal=None, precision='unknown', calendar=calendar, basis='unknown', **{'from': None, 'to': None})


def references_from(record):
    R.exact_fields(record, 'origin record_kind literal calendar file_date', 'marriage file record')
    R.validate_origin(record['origin'])
    R.require(record['origin']['document_type'] == 'marriage_file', 'expected marriage file provenance')
    R.require(record['record_kind'] in ('transcribed_file', 'unknown'), 'invalid marriage file record kind')
    R.text(record['literal'], 'marriage file literal', 1600)
    R.text(record['file_date'], 'file date', 128, optional=True)
    calendar = record['calendar']
    R.require(calendar in ('gregorian', 'julian', 'unknown'), 'invalid marriage file calendar')
    literal = record['literal']
    if record['record_kind'] != 'transcribed_file' or UNCERTAIN.search(literal):
        return []
    clause = literal.strip().removesuffix('.')
    copy = FILE_CLAUSE.fullmatch(clause)
    match = copy or BOOK_CLAUSE.fullmatch(clause)
    if match is None:
        return []
    captures = match.groupdict()
    copy_locator = (captures.get('copy') or '').strip() or None
    book_locator = (captures.get('book') or '').strip() or None
    if copy_locator and book_locator and copy_locator.casefold() == book_locator.casefold():
        return []  # the supplied references do not distinguish the two witnesses
    routes = []
    if copy:
        routes.append(('certified_copy', copy_locator))
    if book_locator:
        routes.append(('register_entry', book_locator))
    date = reference_date(captures['date'], calendar) if captures['date'] else unknown_date(calendar)
    rows = []
    for material, locator in routes:
        target = dict(act_kind=ACTS[captures['act'].casefold()], date=deepcopy(date), place_literal=None,
                      locator_literal=locator, locator_kind='none', locator=None, person_or_pair=None,
                      material=material)
        state = deepcopy(R.PENDING)
        state['locating'] = 'candidate' if locator else 'insufficient'
        rows.append(dict(origin=deepcopy(record['origin']), target=target, resolution=state,
                         pointer=dict(relation='marriage_file_to_entry', reading='clear' if locator else 'partial',
                                      literal=literal), comparison=dict(independence='undetermined', basis_refs=[])))
    return rows


def review_map(reviews):
    R.require(isinstance(reviews, list) and len(reviews) <= 2000, 'invalid review list')
    lookup = {}
    for item in reviews:
        R.exact_fields(item, 'origin_locator pointer_literal act_kind material locator_literal '
                       'locator_kind locator person_or_pair resolution', 'marriage file review')
        R.text(item['origin_locator'], 'review origin locator')
        R.text(item['pointer_literal'], 'review pointer literal', 1600)
        R.text(item['locator_literal'], 'review destination', optional=True)
        R.require(item['act_kind'] in ACTS.values() and item['material'] in ('certified_copy', 'register_entry'),
                  'invalid review destination type')
        key = tuple(item[k] for k in ('origin_locator', 'pointer_literal', 'act_kind', 'material', 'locator_literal'))
        R.require(key not in lookup, 'duplicate review for the same destination')
        resolution = item['resolution']
        R.require(isinstance(resolution, dict) and resolution.get('reviewed_at') and resolution.get('basis_refs'),
                  'review needs a date and evidence')
        lookup[key] = item
    return lookup


def scan(doc):
    R.exact_fields(doc, 'schema_version file_records reviews', 'marriage file manifest')
    R.require(type(doc['schema_version']) is int and doc['schema_version'] == 1, 'expected marriage file schema 1')
    records = doc['file_records']
    R.require(isinstance(records, list) and len(records) <= 2000, 'invalid marriage file record list')
    reviews = review_map(doc['reviews'])
    rows, ignored = [], 0
    counts = Counter()
    for record in records:
        found = references_from(record)
        if not found:
            ignored += 1
        for row in found:
            target = row['target']
            key = (row['origin']['locator_literal'], row['pointer']['literal'], target['act_kind'],
                   target['material'], target['locator_literal'])
            review = reviews.pop(key, None)
            if review is not None:
                for field in ('locator_kind', 'locator', 'person_or_pair'):
                    target[field] = deepcopy(review[field])
                row['resolution'] = deepcopy(review['resolution'])
            counts[target['material']] += 1
            state = row['resolution']
            if state['target_reading'] == 'original_read' or state['reconciliation'] == 'already_cited':
                counts['no_repeat'] += 1
            elif state['request'] == 'already_requested':
                counts['awaiting_reply'] += 1
            else:
                counts['needs_review'] += 1
            rows.append(row)
    R.require(not reviews, 'review does not match an exact destination')
    manifest = R.validate_manifest(dict(schema_version=1, references=rows))
    return manifest, dict(inputs=len(records), not_matched=ignored, references=len(rows),
                          **{state: counts[state] for state in ('certified_copy', 'register_entry', 'no_repeat',
                                                               'awaiting_reply', 'needs_review')})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest')
    parser.add_argument('--private-local', action='store_true', required=True)
    parser.add_argument('--show-references', action='store_true')
    args = parser.parse_args(argv)
    try:
        manifest, counts = scan(R.load_local(args.manifest))
    except (OSError, ValueError):
        print('gwt-file-refs: invalid or unreadable private manifest; no results emitted', file=sys.stderr)
        return 2
    result = dict(schema_version=1, scope='private local review only; no requests', counts=counts)
    if args.show_references:
        result['references'] = manifest['references']
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
