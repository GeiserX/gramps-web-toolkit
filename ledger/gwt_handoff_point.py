#!/usr/bin/env python3
"""Read-only proposal: exact, private sub-folio handoff on a frozen ledger cut."""
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import gwt_ledger as ledger

LIMIT = 8_000_000
DIGEST = re.compile(r'[0-9a-f]{64}\Z')
UTC = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z')
NUMERIC_LEAF = re.compile(r'(?:(?:f|fol|folio)\.?\s*)?([0-9]+)\s*([rv])?\Z', re.IGNORECASE | re.ASCII)
FACE_SUFFIX = {'r': 'recto', 'v': 'verso'}


def closed(obj, *fields):
    if type(obj) is not dict or obj.keys() != set(fields):
        raise ValueError


def integer(value):
    if type(value) is not int or not 1 <= value <= 10**9:
        raise ValueError
    return value


def text(value, limit=300):
    if type(value) is not str or not value.strip() or len(value) > limit or '\0' in value:
        raise ValueError
    return value


def stamp(value):
    if not UTC.fullmatch(text(value, 20)):
        raise ValueError
    return datetime.fromisoformat(value[:-1] + '+00:00')


def pairs_unique(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError
        obj[k] = v
    return obj


def limited(path):
    with path.open('rb') as f:
        value = f.read(LIMIT + 1)
    if len(value) > LIMIT:
        raise ValueError
    return value


def cursor(obj, start, end):
    closed(obj, 'view', 'screen_side', 'folio', 'face', 'entry')
    if not start <= integer(obj['view']) <= end or obj['screen_side'] not in ('left', 'right', 'single'):
        raise ValueError
    if (obj['folio'] is None) != (obj['face'] is None):
        raise ValueError
    if obj['folio'] is not None:
        if obj['face'] not in ('recto', 'verso', 'single'):
            raise ValueError
        text(obj['folio'], 40)
    integer(obj['entry'])
    return obj


def comparable_leaf(point):
    """Yield a private comparison key without rewriting the attested literal."""
    label = point['folio'].strip()
    match = NUMERIC_LEAF.fullmatch(label)
    if match is None:
        return ('literal', label, point['face'])
    number, suffix = match.groups()
    if suffix is not None and FACE_SUFFIX[suffix.lower()] != point['face']:
        return None
    return ('decimal', number.lstrip('0') or '0', point['face'])


def leaf_relation(last, nxt):
    old, new = comparable_leaf(last), comparable_leaf(nxt)
    if old is None or new is None:
        return 'unresolved'
    if old == new:
        return 'same'
    if old[0] == new[0] == 'decimal' or old[:2] == new[:2]:
        return 'distinct'
    return 'unresolved'


def rows_from_bytes(raw):
    lines = raw.decode('utf-8').split('\n')
    if lines and lines[-1] == '':
        lines.pop()
    if not lines:
        raise ValueError
    full = ledger.COLUMNS + ledger.READING_COLUMNS + ledger.SCOPE_COLUMNS
    legacy = ledger.COLUMNS + ledger.READING_COLUMNS
    header = tuple(lines[0].split('\t'))
    if header not in (full, legacy):
        raise ValueError
    for line in lines[1:]:
        parts = line.split('\t')
        if len(parts) != len(header):
            raise ValueError
        yield dict(zip(header, parts))


def project(raw, data):
    closed(data, 'version', 'ledger_sha256', 'source', 'range', 'total', 'cursor')
    if type(data['version']) is not int or data['version'] != 1 or data['ledger_sha256'] != hashlib.sha256(raw).hexdigest():
        raise ValueError
    source = text(data['source'], 1024)
    if type(data['range']) is not list or len(data['range']) != 2:
        raise ValueError
    start, end = map(integer, data['range'])
    total = integer(data['total'])
    if not start <= end <= total:
        raise ValueError
    for row in rows_from_bytes(raw):
        if row['ark'] == source:
            scope = row.get('scope', '')
            if scope not in ('', 'full', 'crop', 'transcription') and not scope.startswith('targeted:'):
                raise ValueError
    summary = ledger.reading_coverage(rows_from_bytes(raw), source, total, resume=True)
    if not summary['rows']:
        raise ValueError

    def clip(seq):
        return [[max(start, lo), min(end, hi)] for lo, hi in seq if lo <= end and hi >= start]

    pending = {k: clip(v) for k, v in summary['resume'].items()}
    first = min((r[0][0] for r in pending.values() if r), default=None)
    result = {'version': 1, 'range': [start, end], 'covered': clip(summary['covered']), **pending,
              'next_visual_image': first, 'cursor_status': 'not_attested', 'handoff': None}
    mark = data['cursor']
    if mark is None:
        return result
    closed(mark, 'case', 'subject', 'place', 'target_interval', 'act_kind', 'unit', 'exemplar', 'state', 'at',
           'last', 'next', 'last_literal', 'next_instruction', 'receipt', 'crop_custodian', 'manifestations',
           'sought', 'missing')
    for name in ('case', 'subject', 'place', 'target_interval', 'act_kind', 'unit', 'exemplar', 'crop_custodian',
                 'sought', 'missing'):
        text(mark[name])
    if mark['state'] not in ('resume-reviewed', 'blocked-reviewed'):
        raise ValueError
    reviewed_day = stamp(mark['at']).date()
    last = cursor(mark['last'], start, end)
    text(mark['last_literal'], 4096)
    text(mark['next_instruction'], 4096)
    manifests = mark['manifestations']
    if type(manifests) is not list or not 1 <= len(manifests) <= 16 or len({text(x) for x in manifests}) != len(manifests):
        raise ValueError
    if first is None or last['view'] not in (first, first - 1):
        raise ValueError
    receipt = mark['receipt']
    closed(receipt, 'reader', 'date', 'scope', 'ref_sha256')
    text(receipt['reader'])
    if receipt['scope'] not in ('crop', 'full') or not DIGEST.fullmatch(text(receipt['ref_sha256'], 64)):
        raise ValueError
    day = text(receipt['date'], 10)
    reading_day = stamp(day + 'T00:00:00Z').date()
    if reading_day > reviewed_day:
        raise ValueError
    matches = [r for r in summary['rows'] if r['reader'] == receipt['reader'] and r['date'] == day
               and r['scope'] == receipt['scope'] and r['image_from'] <= last['view'] <= r['image_to']
               and hashlib.sha256(r['ref'].encode()).hexdigest() == receipt['ref_sha256']]
    if len(matches) != 1 or (last['view'] == first and receipt['scope'] != 'crop'):
        raise ValueError
    hold_advance = False
    if mark['state'] == 'resume-reviewed':
        nxt = cursor(mark['next'], start, end)
        if nxt['view'] != first:
            raise ValueError
        if last['folio'] is None or nxt['folio'] is None:
            # The viewer cursor alone is valid only inside one reviewed screen area.
            if (last['folio'] is not None or nxt['folio'] is not None
                    or last['view'] != nxt['view'] or last['screen_side'] != nxt['screen_side']
                    or nxt['entry'] != 1 + last['entry']):
                raise ValueError
        else:
            relation = leaf_relation(last, nxt)
            if relation == 'unresolved' or (relation == 'same' and nxt['view'] != last['view']):
                # A different take or spelling cannot certify a new leaf or a later ordinal.
                hold_advance = True
            elif nxt['view'] == last['view']:
                same_side = nxt['screen_side'] == last['screen_side']
                same_leaf = relation == 'same'
                if same_side != same_leaf or (same_leaf and nxt['entry'] != last['entry'] + 1):
                    raise ValueError
                if not same_leaf and nxt['entry'] != 1:
                    raise ValueError
            elif nxt['entry'] != 1:
                raise ValueError
    elif mark['next'] is not None:
        raise ValueError
    result['cursor_status'] = mark['state']
    # The approved literal is returned verbatim, even with multiple lines. No
    # other ledger row, raw reference, digest, reader or locator is printed.
    result['handoff'] = {k: v for k, v in mark.items() if k != 'receipt'}
    if hold_advance:
        result['cursor_status'] = 'advance-not-attested'
        result['handoff'].update(state='advance-not-attested', next=None,
                                 next_instruction='Cotejar que el siguiente punto avanza en el ejemplar antes de continuar.')
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--frozen-ledger', type=Path, required=True)
    ap.add_argument('--reviewed', type=Path, required=True)
    args = ap.parse_args(argv)
    try:
        report = project(limited(args.frozen_ledger), json.loads(limited(args.reviewed), object_pairs_hook=pairs_unique))
    except (AttributeError, ValueError, OSError, TypeError, RecursionError):
        print('Private handoff: invalid cut or record.', file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
