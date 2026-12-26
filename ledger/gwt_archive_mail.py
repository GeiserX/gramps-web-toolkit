"""Offline validation of reviewed archive-mail evidence. Nothing here sends mail."""
import csv
import datetime as dt
import hashlib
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


def preflight(intent, evidence, history, as_of, *, exact_scopes=False):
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
    if exact_scopes:
        # A different reviewed req/ scope names a different question, even on the same subject,
        # thread or reference. Untagged messages retain the conservative legacy matching.
        rows = [r for r in rows if not (r.get('topic', '').startswith('req/')
                and SCOPE.fullmatch(r['topic'][4:]) and r['topic'] != tag)]
    if any(r.get('topic', '').strip() == tag or (not exact_scopes and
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


# A reviewed export is evidence from the operator, not a login, a signature or permission to send.
# Require a short-lived review of the exact intent and exact snapshot, separately for each stage.
GUARD_MAX_AGE = dt.timedelta(minutes=5)
DRAFT_ACTIONS = ('orientation', 'quote', 'conditional-order', 'order', 'receipt', 'follow-up')
REVISION = re.compile('[0-9a-f]{64}')


def history_fingerprint(rows):
    payload = json.dumps(rows, ensure_ascii=True, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(payload.encode('ascii')).hexdigest()


def draft_revision(subject_template, body_template, values):
    # Bind the exact snapshot and parsed fields without substituting or exposing draft text.
    payload = json.dumps(['archive-draft/v1', subject_template, body_template, values], ensure_ascii=True,
                         sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(payload.encode('ascii')).hexdigest()


def archive_guard(intent, review, requests, history, stage, now, message_revision=None):
    shape(intent, 'account to institution locality subject pieces')
    shape(review, 'schema_version stage checked_at intent history_sha256 bridges preflight message_scopes message_revision')
    if type(review['schema_version']) is not int or review['schema_version'] != 1:
        raise InvalidEvidence('unsupported archive review version')
    stamp = literal(review['checked_at'])
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z', stamp):
        raise InvalidEvidence('invalid mailbox review time')
    checked_at = dt.datetime.fromisoformat(stamp[:-1] + '+00:00')
    if (review['stage'] != stage or review['intent'] != intent or not dt.timedelta(0) <= now - checked_at <= GUARD_MAX_AGE
            or history_fingerprint(history) != review['history_sha256']):
        return {'status': 'unverified-history'}
    if (not isinstance(message_revision, str) or not REVISION.fullmatch(message_revision)
            or review['message_revision'] != message_revision):
        return {'status': 'unverified-message'}
    pieces, bridges = intent['pieces'], review['bridges']
    if type(pieces) is not list or not pieces or type(bridges) is not dict:
        raise InvalidEvidence('expected request pieces and a reviewed bridge per piece')
    common = {k: literal(intent[k]) for k in ('account', 'to', 'institution', 'locality', 'subject')}
    by_id = {row['id']: row for row in requests}
    proofs = review['preflight']
    if type(proofs) is not dict:
        raise InvalidEvidence('expected reviewed preflight evidence per piece')
    unique = set()
    for item in pieces:
        piece = shape(item, 'scope reference kind action act_topic')
        scope, act_topic = literal(piece['scope']), piece['act_topic']
        if (scope in unique or not SCOPE.fullmatch(scope) or piece['action'] not in DRAFT_ACTIONS
                or not isinstance(act_topic, str) or (act_topic and (
                    not act_topic.startswith('acta/') or not plan.valid_act_topic(act_topic)))
                or (piece['kind'] == 'act' and not act_topic)):
            raise InvalidEvidence('invalid archive piece or act key')
        unique.add(scope)
    if unique != bridges.keys() or unique != proofs.keys():
        return {'status': 'unverified-history'}
    message_scopes = review['message_scopes']
    if type(message_scopes) is not dict or message_scopes.keys() - {r['id'] for r in history}:
        raise InvalidEvidence('reviewed scope relations must cite a message in the checked export')
    for scopes in message_scopes.values():
        if (type(scopes) is not list or not scopes or any(not isinstance(k, str) or not SCOPE.fullmatch(k) for k in scopes)
                or len(set(scopes)) != len(scopes)):
            raise InvalidEvidence('invalid exact scopes for a reviewed message')
    # Conflicting legacy tags cannot be silently rewritten by the review.
    by_message = {}
    for item in history:
        if by_message.setdefault(item['id'], item) != item:
            return {'status': 'unverified-history'}
        topic = item.get('topic', '').strip()
        if item['id'] in message_scopes and topic.startswith('req/') and topic[4:] not in message_scopes[item['id']]:
            return {'status': 'unverified-history'}
    ledger_ids = set()
    for piece in pieces:
        scope = piece['scope']
        bridge = shape(bridges[scope], 'request_id person_key req_topic act_topic action')
        if (bridge['req_topic'], bridge['act_topic'], bridge['action']) != (
                'req/' + scope, piece['act_topic'], piece['action']):
            return {'status': 'unverified-history'}
        request_id = literal(bridge['request_id'])
        row = by_id.get(request_id)
        if (not row or request_id in ledger_ids or row['archive'] != intent['institution']
                or row['person_key'] != literal(bridge['person_key']) or row['channel'] != 'email'):
            return {'status': 'unverified-history'}
        ledger_ids.add(request_id)
        # Represent a many-to-many reviewed relation for this lookup without duplicating mail records.
        scoped_history = []
        for item in by_message.values():
            scopes = message_scopes.get(item['id'])
            if scopes:
                item = dict(item, topic='req/' + (scope if scope in scopes else scopes[0]))
            scoped_history.append(item)
        result = preflight(dict(common, scope=scope, reference=piece['reference'], kind=piece['kind'], review_days=14),
                           proofs[scope], scoped_history, now.date(), exact_scopes=True)
        status = result['status']
        if status in ('unverified-route', 'unverified-history'):
            return {'status': status}
        exact = [r for r in scoped_history if r.get('topic', '').strip() == bridge['req_topic']]
        if piece['action'] == 'order' and piece['act_topic']:
            exact.extend(r for r in by_message.values() if r.get('topic', '').strip() == piece['act_topic'])
        if status == 'already-requested' or exact or row['sent']:
            threads = set()
            for item in exact:
                thread = mail.mail_identifier(item.get('thread'))
                if SCOPE.fullmatch(thread):
                    threads.add(thread)
            if row['sent'] and SCOPE.fullmatch(row['thread']):
                threads.add(row['thread'])
            result = {'status': 'already-requested'}
            if len(threads) == 1:
                result['thread'] = next(iter(threads))
            return result
        if status == 'ambiguous-history' or row['status'] != 'planned' or row['thread']:
            return {'status': 'ambiguous-history'}
    return {'status': 'candidate-for-review', 'pieces_checked': len(pieces), 'send_authorized': False}


def configure_guard(parser):
    for name in ('intent', 'review', 'requests'):
        parser.add_argument('--' + name, type=Path, help='private archive-mail ' + name)
    parser.add_argument('--sent', action='append', type=Path, help='freshly reviewed private mailbox export')


def check_guard(args, stage, message_revision):
    from gwt_ledger import REQUEST_COLUMNS, STATUSES

    result, intent = {'status': 'unverified-history'}, None
    if all((args.intent, args.review, args.requests, args.sent)):
        try:
            now = dt.datetime.now(dt.timezone.utc)
            intent = load_evidence(args.intent)
            result = archive_guard(intent, load_evidence(args.review),
                                   load_requests(args.requests, REQUEST_COLUMNS, STATUSES, now.date()),
                                   plan.load_history(args.sent), stage, now, message_revision)
        except (ValueError, OverflowError, TypeError):
            pass  # The private source and the values that failed validation never go to a diagnostic.
    return result, intent


def run_send_check(args):
    result, _ = check_guard(args, 'pre-send', args.message_revision)
    print(json.dumps(result, sort_keys=True))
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
