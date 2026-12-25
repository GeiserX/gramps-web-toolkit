"""Offline report on reviewed archive-mail request follow-ups. Nothing here sends mail."""
import csv
import datetime as dt
import json
import re
from pathlib import Path


class InvalidEvidence(ValueError):
    pass


def object_pairs(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise InvalidEvidence('duplicate evidence field')
    return obj


def load_evidence(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=object_pairs)
    except (OSError, ValueError):
        raise InvalidEvidence('unreadable or malformed evidence file') from None


def shape(obj, fields):
    if type(obj) is not dict or obj.keys() != set(fields.split()):
        raise InvalidEvidence('unexpected or missing evidence fields')
    return obj


def literal(value):
    if not isinstance(value, str) or not value or not value.isprintable() or value != value.strip():
        raise InvalidEvidence('invalid evidence value')
    return value


def day(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value, re.ASCII):
        raise InvalidEvidence('expected a date in YYYY-MM-DD')
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        raise InvalidEvidence('invalid date') from None


OUTCOMES = ('no-reply', 'automatic', 'bounce', 'procedural', 'substantive', 'document')


def load_requests(path, columns, statuses, as_of):
    """Read the existing append-only request TSV strictly, keeping the first sent date."""
    state, dates = {}, {}
    try:
        with Path(path).open(encoding='utf-8', newline='') as stream:
            rows = csv.reader(stream, delimiter='\t', quoting=csv.QUOTE_NONE, strict=True)
            if tuple(next(rows, ())) != columns:
                raise InvalidEvidence('missing or invalid request ledger header')
            for cells in rows:
                if len(cells) != len(columns):
                    raise InvalidEvidence('malformed request ledger row')
                row = dict(zip(columns, cells))
                rid = row['id']
                if not re.fullmatch(r'rq-[1-9][0-9]*', rid) or (row['status'] and row['status'] not in statuses):
                    raise InvalidEvidence('invalid request identity or status')
                if not row['date']:
                    raise InvalidEvidence('request history row has no recorded change date')
                recorded = day(row['date'])
                if recorded < dates.get(rid, recorded):
                    raise InvalidEvidence('request history change dates are out of order')
                dates[rid] = recorded
                if recorded > as_of:
                    continue
                if row['sent'] and day(row['sent']) > recorded:
                    raise InvalidEvidence('request row records a send after its own change date')
                entry = state.setdefault(rid, dict.fromkeys(columns, ''))
                if row['sent'] and entry['sent'] and day(row['sent']) < day(entry['sent']):
                    raise InvalidEvidence('send update predates the recorded first send')
                for key in ('archive', 'channel', 'person_key'):
                    if row[key] and entry[key] and row[key] != entry[key]:
                        raise InvalidEvidence('request identity changed; reconcile before reporting')
                entry.update({k: v for k, v in row.items() if v and (k != 'sent' or not entry[k])})
    except (OSError, csv.Error, UnicodeError):
        raise InvalidEvidence('unreadable request ledger') from None
    if any(not r['archive'] or not r['channel'] or not r['status'] for r in state.values()):
        raise InvalidEvidence('incomplete request ledger record')
    return list(state.values())


def followup_report(requests, evidence, since, as_of, window):
    """One initial send per ledger ID; review decisions are private attestations, not inferred replies."""
    shape(evidence, 'checks notified')
    checks, notified = evidence['checks'], evidence['notified']
    if type(checks) is not dict or type(notified) is not dict or since > as_of or not 1 <= window <= 365:
        raise InvalidEvidence('invalid follow-up inputs or measurement window')
    known = {r['id'] for r in requests}
    if (set(checks) | set(notified)) - known:
        raise InvalidEvidence('evidence contains IDs not in the request ledger')
    for dates in notified.values():
        if type(dates) is not list or any(day(value) > as_of for value in dates):
            raise InvalidEvidence('invalid prior notice dates')
    groups, notices = {}, []
    for r in requests:
        rid = r['id']
        if r['status'] == 'planned' or not r['sent']:
            continue
        sent = day(r['sent'])
        if sent > as_of:
            raise InvalidEvidence('ledger contains a future send')
        cutoff = sent + dt.timedelta(days=window)
        due = day(r['next_date']) if r['next_date'] else None
        if due is not None and due < sent:
            raise InvalidEvidence('review precedes send date')
        review, outcome, answer = None, '', None
        if rid in checks:
            check = shape(checks[rid], 'thread reviewed outcome first_date')
            review = day(check['reviewed'])
            outcome = check['outcome']
            if literal(check['thread']) != r['thread'] or not sent <= review <= as_of or outcome not in OUTCOMES:
                raise InvalidEvidence('reply review does not match the recorded thread or date')
            answer = day(check['first_date']) if outcome != 'no-reply' else None
            if (answer is None and check['first_date'] != '') or (answer is not None and not sent <= answer <= review):
                raise InvalidEvidence('invalid date of observed reply')
        if sent >= since:
            k = literal(r['archive']), literal(r['channel'])
            g = groups.setdefault(k, {'sent': 0, 'answered_within_window': 0, 'no_answer_within_window': 0,
                                     'awaiting_window': 0, 'unchecked': 0, 'delivery_failed': 0, 'days_to_reply': []})
            g['sent'] += 1
            if outcome == 'bounce':
                g['delivery_failed'] += 1
            elif outcome in ('substantive', 'document') and answer <= cutoff:
                g['answered_within_window'] += 1
                g['days_to_reply'].append((answer - sent).days)
            elif cutoff > as_of:
                g['awaiting_window'] += 1
            elif review is not None and review >= cutoff:
                g['no_answer_within_window'] += 1
            else:
                g['unchecked'] += 1
        if r['status'] == 'sent' and due is not None and due <= as_of and review == as_of \
                and outcome in ('no-reply', 'automatic') and due.isoformat() not in notified.get(rid, []):
            notices.append({'request': rid, 'review_on': due.isoformat(), 'kind': 'no-substantive-reply'})
    result = []
    for (archive, channel), g in sorted(groups.items()):
        numerator = g['answered_within_window']
        denominator = numerator + g['no_answer_within_window']
        g['days_to_reply'].sort()
        result.append(dict(g, archive=archive, channel=channel, measured=denominator,
                           observed_rate=numerator / denominator if denominator else None))
    return {'as_of': as_of.isoformat(), 'since': since.isoformat(), 'window_days': window,
            'groups': result, 'notices': sorted(notices, key=lambda item: (item['review_on'], item['request']))}
