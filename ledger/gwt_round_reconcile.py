#!/usr/bin/env python3
"""Private local experiment: reconcile body reads, manifestations and reopened saves."""
import argparse
from collections import defaultdict
from datetime import datetime
import json
from pathlib import Path
import re
import sys

LIMIT = 8_000_000
TOKEN = re.compile(r'[a-zA-Z0-9_.:-]{1,120}\Z')
UTC = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z')
QUALITIES = ('full-body', 'full-copy', 'crop', 'index', 'certificate-summary', 'candidate')
KINDS = ('birth', 'baptism', 'marriage', 'death', 'burial', 'other')
DECISIONS = ('same-leaf-reviewed', 'other-exemplar-reviewed', 'distinct-reviewed',
             'possible-duplicate', 'unreviewed', 'withdrawn')
ACCEPTED = frozenset(DECISIONS[:3])
EFFECTS = ('private', 'link', 'create')


def required(obj, *fields):
    if type(obj) is not dict or obj.keys() != set(fields):
        raise ValueError


def token(value):
    if type(value) is not str or not TOKEN.fullmatch(value):
        raise ValueError
    return value


def stamp(value):
    if type(value) is not str or not UTC.fullmatch(value):
        raise ValueError
    return datetime.fromisoformat(value[:-1] + '+00:00')


def rows(data, name):
    out = data[name]
    if type(out) is not list or len(out) > 50_000:
        raise ValueError
    return out


def place(data, *, manifestation=False):
    fields = ('unit', 'folio', 'face', 'entry', 'kind')
    fields = (('route', 'portal', 'repository', 'view') if manifestation else ('archive',)) + fields
    required(data, *fields)
    pending_locator = manifestation and data['folio'] is None and data['face'] is None
    if data['kind'] not in KINDS or (not pending_locator and data['face'] not in ('recto', 'verso', 'single')):
        raise ValueError
    for f in fields:
        if not (pending_locator and f in ('folio', 'face', 'entry') and data[f] is None):
            token(data[f])
    return tuple(data[f] for f in fields)


def get_sessions(data):
    out = {}
    for row in rows(data, 'sessions'):
        required(row, 'key', 'reader', 'route', 'opened_at', 'open_reported_at', 'closed_at', 'close_reported_at', 'body_evidence')
        key, who, route = map(token, (row['key'], row['reader'], row['route']))
        token(row['body_evidence'])  # reviewed evidence of actual body access, not a reservation
        opened, reported = stamp(row['opened_at']), stamp(row['open_reported_at'])
        closed, closed_reported = row['closed_at'], row['close_reported_at']
        if key in out or reported < opened or (closed is None) != (closed_reported is None):
            raise ValueError
        if closed is not None:
            closed, closed_reported = stamp(closed), stamp(closed_reported)
            if not opened < closed <= closed_reported or closed_reported < reported:
                raise ValueError
        out[key] = (who, route, opened, reported, closed, closed_reported)
    return out


def get_reads(data, sessions):
    out = {}
    for row in rows(data, 'readings'):
        required(row, 'key', 'session', 'observed_at', 'reported_at', 'quality', 'manifestation')
        key, session = token(row['key']), token(row['session'])
        if key in out or session not in sessions or row['quality'] not in QUALITIES:
            raise ValueError
        actual, reported = stamp(row['observed_at']), stamp(row['reported_at'])
        _, route, opened, open_reported, closed, _ = sessions[session]
        witness = place(row['manifestation'], manifestation=True)
        if (witness[0] != route or not opened <= actual <= reported or reported < open_reported
                or (closed is not None and actual >= closed)):
            raise ValueError
        out[key] = (actual, reported, row['quality'], witness)
    return out


def physical_key(witness):
    return (witness[2], *witness[4:])


def resolve(data, readings, as_of):
    known, seen, by_reading = {}, set(), defaultdict(list)
    for row in rows(data, 'reviews'):
        required(row, 'reading', 'reviewed_at', 'status', 'canonical_act', 'evidence')
        key, when = token(row['reading']), stamp(row['reviewed_at'])
        state = row['status']
        if key not in readings or state not in DECISIONS or (key, when) in seen:
            raise ValueError
        seen.add((key, when))
        actual, reported, quality, witness = readings[key]
        token(row['evidence'])
        if when < reported:
            raise ValueError
        act = row['canonical_act']
        if state in ACCEPTED:
            act = place(act)
            physical = physical_key(witness)
            same_exemplar = act[:2] == physical[:2]
            if (quality not in ('full-body', 'full-copy') or witness[5] is None or act[-1] != witness[-1]
                    or ((same_exemplar or state != 'other-exemplar-reviewed') and act != physical)):
                raise ValueError
        elif act is not None:
            raise ValueError
        if when <= as_of:
            by_reading[key].append((when, state, act))
    # Latest status determines eligibility, while uninterrupted concordant
    # reviews retain the first admission's timestamp. A hold/withdrawal ends
    # that run; resuming after it needs a new, explicit affirmative review.
    # No apparent correction may silently retarget a reading to another act.
    admission = {}
    for key, decisions in by_reading.items():
        if len({act for _, state, act in decisions if state in ACCEPTED}) > 1:
            raise ValueError
        for when, state, act in sorted(decisions):
            known[key] = (when, state, act)
            if state in ACCEPTED:
                admission.setdefault(key, when)
            else:
                admission.pop(key, None)
    witnesses, accepted = {}, {}
    for key, (_, state, act) in known.items():
        if state not in ACCEPTED:
            continue
        actual, _, _, witness = readings[key]
        # Physical coordinates are attested even if a portal renumbers a view.
        physical = physical_key(witness)
        if witnesses.setdefault(physical, act) != act:
            raise ValueError
        accepted[key] = (actual, admission[key], act, witness)
    return known, accepted


def reopens(data, readings, accepted, as_of):
    custodian, scope = token(data['custodian']), token(data['tree_scope'])
    valid, seen = {}, {}
    for row in rows(data, 'reopened'):
        required(row, 'package', 'reading', 'tree_scope', 'custodian', 'effect', 'at', 'reported_at', 'proof',
                 'person', 'identity', 'filiation', 'direct')
        key, read = token(row['package']), token(row['reading'])
        at, reported = stamp(row['at']), stamp(row['reported_at'])
        if (row['custodian'] != custodian or row['tree_scope'] != scope or row['effect'] not in EFFECTS or read not in readings
                or not readings[read][0] <= at <= reported):
            raise ValueError
        token(row['proof'])
        person = row['person']
        flags = (row['identity'], row['filiation'], row['direct'])
        if any(type(flag) is not bool for flag in flags):
            raise ValueError
        if row['effect'] == 'private':
            if person is not None or any(flags):
                raise ValueError
        else:
            token(person)
            if row['direct'] and not (row['identity'] and row['filiation']):
                raise ValueError
        identity = accepted[read][2] if read in accepted else read
        signature = (identity, row['effect'], person, flags, row['proof'])
        if reported <= as_of:
            if seen.setdefault(key, signature) != signature:
                raise ValueError
            if read in accepted:
                earliest = min(at, valid[key][0]) if key in valid else at
                valid[key] = (earliest, *signature)
    return valid


def report(data, start, end, as_of):
    if type(data) is not dict:
        raise ValueError
    required({k:v for k,v in data.items() if k != 'reading_spans'}, 'version', 'tree_scope', 'custodian',
             'sessions', 'readings', 'reviews', 'reopened')
    if type(data['version']) is not int or data['version'] != 1 or not start < end <= as_of:
        raise ValueError
    def during(when):
        return start <= when < end
    sessions = get_sessions(data)
    readings = get_reads(data, sessions)
    known, accepted = resolve(data, readings, as_of)
    saved = reopens(data, readings, accepted, as_of)
    access, access_open = set(), set()
    for who, _, opened, reported, closed, close_reported in sessions.values():
        if reported > as_of or opened >= end:
            continue
        if close_reported is not None and close_reported > as_of:
            closed = None
        if closed is None or closed > start:
            access.add(who)
        if closed is None or closed >= end:
            access_open.add(who)
    effective, active = set(), set()
    for record in data['readings']:
        at, reported, quality, _ = readings[record['key']]
        if quality in ('full-body', 'full-copy') and during(at) and reported <= as_of:
            effective.add(sessions[record['session']][0])
    spans = rows(data, 'reading_spans') if 'reading_spans' in data else []
    access_receipts = {row[field] for row in data['sessions'] for field in ('key','body_evidence')}
    partial_read_ids = {record['key'] for record in data['readings'] if record['quality'] not in ('full-body','full-copy')}
    # The projection uses separate IDs and evidence references. A partial observation is not a body
    # interval proof under either name, including an earlier or superseded review in this projection.
    partial_review_refs = {row['evidence'] for row in data['reviews'] if row['reading'] in partial_read_ids}
    non_interval_proofs = access_receipts | partial_read_ids | partial_review_refs
    span_ids, span_receipts = set(), {}
    for row in spans:
        required(row, 'key', 'session', 'started_at', 'confirmed_through', 'reported_at', 'attested_by',
                 'attestation_kind', 'body_read_evidence')
        key, session = token(row['key']), token(row['session'])
        attester = token(row['attested_by'])
        proof = token(row['body_read_evidence'])
        if row['attestation_kind'] != 'body-reading-interval' or proof in non_interval_proofs:
            raise ValueError
        if key in span_ids or session not in sessions:
            raise ValueError
        span_ids.add(key)
        lo, hi, reported = (stamp(row[k]) for k in ('started_at','confirmed_through','reported_at'))
        who, _, opened, open_reported, closed, _ = sessions[session]
        if not opened <= lo < hi <= reported or reported < open_reported or (closed is not None and hi > closed):
            raise ValueError
        if reported <= as_of:
            scope = (session, lo, hi, attester)
            if span_receipts.setdefault(proof, scope) != scope:
                raise ValueError
        if reported <= as_of and lo < end and hi > start:
            effective.add(who)
            if hi >= end:
                active.add(who)
    first = {}
    for at, review, act, _ in accepted.values():
        # Once admitted, later checks of another exemplar of this act do not
        # move its original count. Keep the true reading time of the first
        # verified admission; ties retain the earlier actual body reading.
        first[act] = min((review, at), first.get(act, (review, at)))
    originals = sum(during(at) for _, at in first.values())
    corrections = sum(at < start and during(review) for review, at in first.values())
    guards = dict.fromkeys(EFFECTS, 0)
    direct_first = {}
    for at, _, effect, person, flags, _ in saved.values():
        if during(at):
            guards[effect] += 1
        if effect != 'private' and all(flags):
            direct_first[person] = min(at, direct_first.get(person, at))
    summary = {
        'version': 2, 'readers_in_window': len(effective), 'active_before_end': len(active),
        'readers_with_body_access_in_window': len(access), 'body_access_open_before_end': len(access_open),
        'distinct_originals_in_read_window': originals,
        'late_reviews_correcting_a_prior_read_window': corrections,
        'verified_manifestations_in_read_window': len({(a, physical_key(w)) for at, _, a, w in accepted.values() if during(at)}),
        'unresolved_possible_duplicates_in_read_window': sum(
            state == 'possible-duplicate' and during(readings[key][0]) for key, (_, state, _) in known.items()),
        'reopened_saves': guards,
        'new_proven_reopened_direct_people': sum(during(at) for at in direct_first.values()),
        'review_attestations_not_live_validation': True,
    }
    pending = sum(during(at) and reported <= as_of and quality in ('full-body', 'full-copy') and witness[5] is None
                  for at, reported, quality, witness in readings.values())
    if pending:
        summary['body_readings_pending_physical_locator_in_read_window'] = pending
    return summary


def unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError
        out[k] = v
    return out


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('reviewed_projection', type=Path)
    for option in ('start', 'end', 'as-of'):
        cli.add_argument('--' + option, required=True)
    args = cli.parse_args(argv)
    try:
        with args.reviewed_projection.open('rb') as fh:
            raw = fh.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError
        data = json.loads(raw, object_pairs_hook=unique)
        summary = report(data, stamp(args.start), stamp(args.end), stamp(args.as_of))
    except (AttributeError, OSError, RecursionError, TypeError, ValueError):
        print('Conciliación privada: corte o proyección inválidos.', file=sys.stderr)
        return 2
    print(json.dumps(summary, ensure_ascii=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
