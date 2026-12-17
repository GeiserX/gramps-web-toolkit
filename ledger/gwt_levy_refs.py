"""Trace explicit birth-record citations in conscription files, offline and ready only for a human review."""
import argparse
import calendar
from collections import Counter
from copy import deepcopy
import datetime as dt
import json
import re
import sys

import gwt_reference_contract as R

# An internal hyphen belongs to the name. A negator in prose needs context, not a bare token.
DISAVOWAL = re.compile(r'(?<!\w)(?<!\w[-\u2010\u2011])(?:'
                       r'(?:no|nunca|jamás)(?=\s+\w|[)\]»])|'
                       r'sin(?=\s+(?!(?:de|del)\b)\w))', re.I)

# Deliberately narrow: a supplied transcription line that explicitly cites the birth or baptism record.
# A bare birth fact, a narrative mention or a request without that citation creates no target.
POINTER = re.compile(
    r'(?:seg[uú]n|conforme\s+a|consta\s+en)\s+la\s+partida\s+de\s+(?P<kind>bautismo|nacimiento)'
    r'(?:\s+de\s+la\s+parroquia\s+de\s+(?P<place>[^,;]+?))?'
    r'(?:\s*[,;]?\s*(?:de\s+fecha\s+|del?\s+)?(?P<date>[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}|[0-9]{4}(?:-[0-9]{2}(?:-[0-9]{2})?)?))?'
    r'(?:\s*[,;]\s*(?P<where>(?:libro|tomo|folio|f\.|asiento)\s+[0-9]+(?:[rv])?))?'
    r'\s*\.?\s*', re.I)


def reference_date(literal, calendar_name):
    if '/' in literal:
        day, month, year = map(int, literal.split('/'))
        parts = [year, month, day]
    else:
        parts = [int(p) for p in literal.split('-')]
    precision = ('year', 'month', 'day')[len(parts) - 1]
    out = {'literal': literal, 'precision': precision, 'calendar': calendar_name, 'from': None, 'to': None,
           'basis': 'literal'}
    year = parts[0]
    month = parts[1] if len(parts) > 1 else 1
    day = parts[2] if len(parts) > 2 else 1
    R.require(1 <= year <= 9999 and 1 <= month <= 12 and 1 <= day <= R.month_days(year, month, calendar_name),
              'invalid date parts')
    if calendar_name != 'gregorian':
        return out  # do not harmonise historical calendars or invent a comparable date
    first = dt.date(year, month, day)
    if precision == 'day':
        last = first
    elif precision == 'month':
        last = dt.date(year, month, calendar.monthrange(year, month)[1])
    else:
        last = dt.date(year, 12, 31)
    out.update({'from': first.isoformat(), 'to': last.isoformat(),
                'basis': 'literal' if precision == 'day' else 'derived'})
    return out


def pointer_from(record):
    R.exact_fields(record, 'origin record_kind literal calendar levy_date', 'levy record')
    R.validate_origin(record['origin'])
    R.require(record['record_kind'] in ('transcribed_levy', 'unknown'), 'invalid levy record kind')
    R.text(record['literal'], 'levy literal', 1600)
    R.text(record['levy_date'], 'levy date', 128, optional=True)
    R.require(record['calendar'] in ('gregorian', 'julian', 'unknown'), 'invalid levy calendar')
    if record['record_kind'] != 'transcribed_levy':
        return None
    literal = record['literal'].strip()
    found = POINTER.fullmatch(literal)
    if not found:
        return None
    place = found['place']
    if place and DISAVOWAL.search(place):
        return None  # a disavowal inside the free place span is not a referral target
    if found['date']:
        date = reference_date(found['date'], record['calendar'])
    else:
        date = {'literal': None, 'precision': 'unknown', 'calendar': record['calendar'], 'from': None,
                'to': None, 'basis': 'unknown'}
    target = dict(act_kind='baptism' if found['kind'].lower() == 'bautismo' else 'birth',
                  date=date, place_literal=place, locator_literal=found['where'],
                  locator_kind='none', locator=None, person_or_pair=None)
    state = deepcopy(R.PENDING)
    state['locating'] = 'candidate' if found['where'] else 'insufficient'
    return dict(origin=deepcopy(record['origin']), target=target, resolution=state,
                pointer=dict(relation='levy_to_birth_entry',
                             reading='clear' if (found['where'] and found['date']) else 'partial',
                             literal=literal), comparison=dict(independence='undetermined', basis_refs=[]))


def review_map(reviews):
    R.require(isinstance(reviews, list) and len(reviews) <= 2000, 'invalid review list')
    lookup = {}
    for item in reviews:
        R.exact_fields(item, 'origin_locator pointer_literal act_kind locator_kind locator person_or_pair resolution', 'review')
        R.text(item['origin_locator'], 'review origin locator')
        R.text(item['pointer_literal'], 'review literal pointer', 1600)
        key = (item['origin_locator'], item['pointer_literal'], item['act_kind'])
        R.require(item['act_kind'] in ('baptism', 'birth'), 'invalid review act kind')
        R.require(key not in lookup, 'duplicate review for the same pointer')
        resolution = item['resolution']
        R.require(isinstance(resolution, dict) and resolution.get('reviewed_at') and resolution.get('basis_refs'),
                  'review needs a date and evidence')
        lookup[key] = item
    return lookup


def scan(doc):
    R.exact_fields(doc, 'schema_version levy_records reviews', 'levy manifest')
    R.require(type(doc['schema_version']) is int and doc['schema_version'] == 1, 'expected levy schema version 1')
    R.require(isinstance(doc['levy_records'], list) and len(doc['levy_records']) <= 2000, 'invalid levy record list')
    lookup = review_map(doc['reviews'])
    rows, ignored = [], 0
    for record in doc['levy_records']:
        row = pointer_from(record)
        if row is None:
            ignored += 1
            continue
        key = (row['origin']['locator_literal'], row['pointer']['literal'], row['target']['act_kind'])
        if key in lookup:
            item = lookup.pop(key)
            # Cotejo does not replace the date or place actually written in the citation.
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
    counts = dict(inputs=len(doc['levy_records']), not_matched=ignored, references=len(rows),
                  needs_review=by_disposition['needs_review'], awaiting_reply=by_disposition['awaiting_reply'],
                  no_repeat=by_disposition['no_repeat'])
    return manifest, counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', help='local JSON with transcribed conscription citations and optional reviewed matches')
    parser.add_argument('--private-local', action='store_true', required=True, help='explicit local-only use')
    parser.add_argument('--show-references', action='store_true', help='include private literals and locators, not just counts')
    args = parser.parse_args(argv)
    try:
        result, counts = scan(R.load_local(args.manifest))
    except (ValueError, OSError):
        # Do not print private path names, excerpts or raw parser data on error.
        print('gwt-levy-refs: invalid or unreadable private manifest; no results emitted', file=sys.stderr)
        return 2
    out = dict(schema_version=1, scope='private local review only; no requests', counts=counts)
    if args.show_references:
        out['references'] = result['references']
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
