"""Offline validation of reviewed archive-mail evidence. Nothing here sends mail."""
import csv
import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import gwt_mailcheck as mail
import gwt_request_plan as plan


SCOPE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/+-]{0,199}')
BOOK_AND_LEAF = re.compile(
    r'(?:L(?:ibro)?|Book|Vol(?:umen)?)[ .]*'             # full series context, not a leaf on its own
    r'([0-9]+)[ ,;:]+'
    r'(?:ff?\.?|folios?)[ ]*([0-9]+)[rv]?'
    r'(?:[ ]*(?:[-–−]|a|y)[ ]*([0-9]+)[rv]?)?', re.IGNORECASE | re.ASCII)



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


def address(value):
    # Single bare address only, unlike the legacy check's permissive parser.
    value = literal(value)
    if not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", value):
        raise InvalidEvidence('expected one bare mailbox address')
    local, domain = value.rsplit('@', 1)
    return local + '@' + domain.casefold()


def official_url(value):
    value = literal(value)
    try:
        u = urlsplit(value)
        if u.scheme != 'https' or not u.hostname or u.username is not None or u.password is not None \
                or any(c.isspace() or c == '\\' for c in value):
            raise InvalidEvidence('expected HTTPS official-directory evidence')
    except ValueError:
        raise InvalidEvidence('expected HTTPS official-directory evidence') from None
    return value


def book_span(reference):
    match = BOOK_AND_LEAF.fullmatch(reference)
    if not match:
        return None
    book, low, high = match.groups()
    low, high = int(low), int(high or low)
    if not 0 < low <= high:
        return None
    number = int(book)
    if number <= 0:
        return None
    return number, low, high


def distinguishes_request(row, current):
    topic = row.get('topic', '').strip()
    if topic.startswith('req/') and SCOPE.fullmatch(topic[4:]):
        return True  # Exact matching scopes already stopped a new send above.
    prior = book_span((row.get('ref') or '').strip())
    if prior is None or current is None:
        return False
    book, low, high = prior
    want_book, want_low, want_high = current
    return book != want_book or high < want_low or want_high < low


def preflight(intent, evidence, history, as_of):
    shape(evidence, 'route mailbox_review')
    route = shape(evidence['route'], 'institution locality to date official_url disposition')
    review = shape(evidence['mailbox_review'], 'account date scope complete')
    for item in ('institution', 'locality', 'reference', 'subject', 'scope'):
        literal(intent[item])
    if not SCOPE.fullmatch(intent['scope']):
        raise InvalidEvidence('expected a stable request-scope key')
    if intent['kind'] not in ('index', 'unit', 'act'):
        raise InvalidEvidence('unsupported reference kind')
    if not 1 <= intent['review_days'] <= 365:
        raise InvalidEvidence('review interval must be 1 through 365 days')
    to = address(intent['to'])
    account = address(intent['account'])
    url = official_url(route['official_url'])
    route_day = day(route['date'])
    review_day = day(review['date'])
    if route['disposition'] != 'verified-direct' or route_day != as_of \
            or (literal(route['institution']), literal(route['locality']), address(route['to'])) != (
                intent['institution'], intent['locality'], to):
        return {'status': 'unverified-route'}
    if review['complete'] is not True or review_day != as_of \
            or address(review['account']) != account or literal(review['scope']) != intent['scope']:
        return {'status': 'unverified-history'}

    seen = {}
    for row in history:
        if 'account' not in row or address(row['account']) != account or mail.parse_day(row['date']) > as_of:
            return {'status': 'unverified-history'}
        if any(field in row and not isinstance(row[field], str) for field in ('subject', 'ref')):
            raise InvalidEvidence('invalid history metadata')
        key = row['id']
        if key in seen and seen[key] != row:
            return {'status': 'unverified-history'}
        seen[key] = row
    tag = 'req/' + intent['scope']
    rows = seen.values()
    if any(r.get('topic', '').strip() == tag or (
            mail.addresses(r['to']) == {to.casefold()} and r.get('ref', '').strip() == intent['reference']) for r in rows):
        return {'status': 'already-requested'}
    current_span = book_span(intent['reference'])
    if any(to.casefold() in mail.addresses(r['to']) and not distinguishes_request(r, current_span) for r in rows):
        return {'status': 'ambiguous-history'}
    matches = mail.precheck_topic(rows, to, intent['subject'], tag, intent['reference'])
    if any(kind != 'recipient' for kind, *_ in matches):
        return {'status': 'ambiguous-history'}
    return {'status': 'candidate-for-review', 'reference_kind': intent['kind'], 'as_of': as_of.isoformat(),
            'directory_attestation': url, 'review_on': (as_of + dt.timedelta(days=intent['review_days'])).isoformat(),
            'related_count': len(matches), 'send_authorized': False}


def configure_preflight(sub):
    p = sub.add_parser('preflight', help='offline check against a reviewed official route and searched mail history')
    for arg in ('to', 'account', 'institution', 'locality', 'scope', 'reference', 'subject', 'as-of', 'evidence'):
        p.add_argument('--' + arg, required=True)
    p.add_argument('--kind', required=True, choices=('index', 'unit', 'act'))
    p.add_argument('--review-days', type=int, default=14)
    p.add_argument('--sent', action='append', type=Path, required=True)


def run_preflight(args):
    history = plan.load_history(args.sent)
    result = preflight(vars(args), load_evidence(args.evidence), history, day(args.as_of))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result['status'] == 'candidate-for-review' else 1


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
