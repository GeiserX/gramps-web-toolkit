#!/usr/bin/env python3
"""gwt-mailcheck: before an email goes out, was the same mail already sent? And which follow-ups are due?

  gwt-mailcheck check --to ADDR --subject TEXT --sent FILE [--sent FILE ...] [--topic TEXT] [--ref TEXT]
  gwt-mailcheck due --sent FILE [--on YYYY-MM-DD]
  gwt-mailcheck replies --sent FILE --inbox FILE
  gwt-mailcheck render TEMPLATE [--set name=value ...] [--fields]
  gwt-mailcheck row --to ADDR --subject TEXT --sent FILE [--on DAY] [--days 10] [--id-gmail ID] [--account A]

`check` looks for mail to the same recipient in the sent-mail files you give it. Exit 1 when one has the same
subject too (Re:, Fwd:, case and accents ignored): do not send, reply in that thread. A line `recipient` is mail
to the same address with another subject: read it first, exit stays 0. An unreadable file exits 2, never "nothing
sent". Nothing is printed and nothing is sent when no file matches.

With `--topic` (and `--ref`) `check` and `row` also look for mail to the same archive whose `tema` / `referencia`
column is the same, even when the subject or the address changed. The same address with the same topic or reference
blocks: kind `topic` or `ref`, exit 1 like `same`. Another address of the same organisation domain is weaker: one
domain may group several archives (carm.es, madrid.org, gob.es), so the same topic only warns (kind `topic?`, exit 0,
a note on stderr) while the same reference still blocks. A subdomain is another domain: archivo@office.example.org and
fondos@archive.office.example.org never coincide. Free mail services such as gmail.com never count as one archive. Only
metadata is compared: addresses, subjects, topics and references, never the body of a mail. `row` then adds the
columns tema and referencia at the end of the line.

`row` is `check` and then the line to add to the sent-mail sheet once the mail is sent: date, recipient, subject,
id, account, follow-up date (10 days later unless --days), empty reply, note, tab-separated in the sheet's column
order. When the same mail was already sent it prints nothing, says so on stderr and exits 1. Nothing is sent or
written by the tool.

`replies` crosses the sent-mail sheet with an export of the inbox and prints, for every sent row with no reply yet,
the sent id, recipient, subject and the date and id of the answer: the same thread (`hilo`/`thread`, or the sent
id), or the recipient writing back on the same subject; never a mail from before the sending. Two times with an
offset compare to the precision both have (minute, second or fraction), two plain dates by day, any other pair by day
with one day of margin for the time zone. A reply in the thread of a sent row never goes to a request recorded in
another thread. The copy of a sent mail in the inbox export answers no request: it has the id of a sent row and comes
from the address in that row's `cuenta`/`account` (or `de`/`from`). Without that address, it is a copy when its
sender is not the recipient, it repeats the subject as sent (no added Re:) and the two dates agree.
Fill `respuesta` from it and the row leaves `due`. A match is a lead to read, never proof the archive answered the
request.
An answer that fits several requests is given to none of them: each candidate gets a line that starts with
`ambiguous`, then the same five columns and the sending day. A request and its reminders in one thread count as one
request: same subject, or same topic or reference, and no other topic or reference.

`render` fills a letter template (ledger/mail-templates/): a first line `Asunto: ...`, a blank line, the body, with
`{fields}`. A field left unfilled, empty, or a --set the template has no place for exits 2 and prints nothing, so
a half-written letter never goes out. `--fields` lists the fields. Pipe the subject through `check` before sending.

`due` lists the rows of a sent-mail sheet whose follow-up date (`seguimiento` / `followup`) has come and that have
no reply yet (`respuesta` / `reply` empty).

A sent-mail file is a JSON list, one JSON object per line, or a table with commas or tabs (a sheet exported as
CSV or TSV; a semicolon-separated file is refused, exit 2). Columns,
in Spanish or English: destino/to, asunto/subject, id_gmail/id, fecha/date, cuenta/account, seguimiento/followup,
respuesta/reply. Other columns are ignored. The tool never opens a mailbox or a sheet itself: whoever runs it
exports them. Python standard library only.
"""
import argparse
import csv
import datetime
import hashlib
import io
import json
import re
import sys
import unicodedata
from collections import Counter
from email.utils import parsedate_to_datetime

COLUMNS = {'destino': 'to', 'to': 'to', 'asunto': 'subject', 'subject': 'subject', 'id_gmail': 'id', 'id': 'id',
           'fecha': 'date', 'date': 'date', 'seguimiento': 'followup', 'followup': 'followup',
           'respuesta': 'reply', 'reply': 'reply', 'de': 'from', 'from': 'from', 'hilo': 'thread',
           'thread': 'thread', 'tema': 'topic', 'topic': 'topic', 'referencia': 'ref', 'ref': 'ref',
           'reference': 'ref', 'cuenta': 'account', 'account': 'account'}
EXPORTED_FIELDS = frozenset(COLUMNS.values())
FREE_MAIL = {'gmail.com', 'googlemail.com', 'outlook.com', 'outlook.es', 'hotmail.com', 'hotmail.es', 'yahoo.com',
             'yahoo.es', 'icloud.com', 'live.com', 'proton.me', 'protonmail.com'}
SUBJECT_PREFIX = re.compile(r'^(?:(?:re|rv|fw|fwd|enc)\s*:\s*)+', re.I)
WORD = re.compile(r'[^\W_]+')


def fold(text):
    """Casefold, no accents, punctuation to spaces: «Solicitúd, de PARTIDA» -> «solicitud de partida»."""
    text = unicodedata.normalize('NFKD', str(text or '').casefold())
    return ' '.join(WORD.findall(''.join(c for c in text if not unicodedata.combining(c))))


def subject_key(text):
    """A subject as a thread repeats it: «RE: Fwd: Solicitud» and «solicitud» are the same."""
    return fold(SUBJECT_PREFIX.sub('', ' '.join(str(text or '').split())))


def recipients(text):
    """The entries of a To field split at each `,` or `;` outside quotes and <>: «"Archive, North" <a@example.org>»
    is one entry."""
    parts, current, quoted, angle = [], '', False, False
    for char in text:
        if char == '"' and not angle:
            quoted = not quoted
        elif char == '<' and not quoted:
            angle = True
        elif char == '>' and not quoted:
            angle = False
        elif char in ',;' and not quoted and not angle:
            parts.append(current)
            current = ''
            continue
        current += char
    return parts + [current]


def addresses(value):
    """The lower-case addresses of a To field, a string or a list; «Name <a@example.org>» keeps a@example.org."""
    parts = value if isinstance(value, list) else recipients(str(value or ''))
    found = set()
    for part in parts:
        named = re.search(r'<([^<>]+)>', str(part))
        address = (named.group(1) if named else str(part)).strip().casefold()
        if address:
            found.add(address)
    return found


def table(text, address='to'):
    """A sheet exported as CSV or TSV: the header names the columns; other columns are ignored."""
    delimiter = '\t' if text.split('\n', 1)[0].count('\t') else ','
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    names = [COLUMNS.get(fold(c).replace(' ', '_')) for c in rows[0]] if rows else []
    if 'subject' not in names or address not in names:
        wanted = 'a destino (to)' if address == 'to' else 'a de (from)'
        raise ValueError(f'a mail table needs an asunto (subject) and {wanted} column')
    return [{n: c for n, c in zip(names, row) if n} for row in rows[1:] if any(row)]


def read_sent(path, address='to'):
    """The sent mail of one file, as a list of dicts. Raises OSError or ValueError when it cannot be read."""
    with open(path, encoding='utf-8-sig') as stream:  # skipcq: PTC-W6004 - a file the user named
        text = stream.read()
    try:
        items = json.loads(text)
    except ValueError:
        items = [json.loads(line) for line in text.splitlines() if line.strip()] if text.lstrip().startswith('{') \
            else table(text, address)
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list) or not all(isinstance(item, dict) and address in item and 'subject' in item
                                              for item in items):
        raise ValueError('a sent-mail file must hold objects with to, subject, id and date')
    return items


def is_same(item_kind):
    return item_kind == 'same'


def precheck(sent, to, subject):
    """What was already sent to this recipient: (kind, id, date, subject) rows, `same` first."""
    want, subj, found = addresses(to), subject_key(subject), []
    for mail in sent:
        if want & addresses(mail.get('to', '')):
            kind = 'same' if subject_key(mail.get('subject', '')) == subj else 'recipient'
            found.append((kind, str(mail.get('id', '')), str(mail.get('date', '')), str(mail.get('subject', ''))))
    return sorted(found, key=lambda row: not is_same(row[0]))


def archive_domains(value):
    """The domains of the addresses that belong to an organisation: a free mail service says nothing of who it is."""
    return {a.rsplit('@', 1)[1] for a in addresses(value) if '@' in a} - FREE_MAIL


def same_archive(want, mail_to):
    """'address' for the same address, 'domain' when only the organisation domain coincides (archivo@office.example.org and
    fondos@office.example.org may be one archive or two), '' elsewhere. A subdomain
    is another domain: archivo@office.example.org and fondos@archive.office.example.org never coincide."""
    mine = addresses(want)
    if mine & addresses(mail_to):
        return 'address'
    return 'domain' if archive_domains(want) & archive_domains(mail_to) else ''


def precheck_topic(sent, to, subject, topic='', ref=''):
    """precheck, plus mail to the same archive on the same topic or reference, whatever the subject or address.

    Kinds: same (address and subject), ref (same archive and reference), topic (same address and topic),
    topic? (same organisation domain under another address and topic: one domain may group several archives,
    so it warns and never blocks), recipient (same address, other subject). A mail that is both `recipient`
    and a topic kind is listed as the topic kind.
    """
    want_topic, want_ref = fold(topic), fold(ref)
    order = {'same': 0, 'ref': 1, 'topic': 2, 'topic?': 3, 'recipient': 4}
    rows = {}
    for kind, mail_id, date, subj in precheck(sent, to, subject):
        rows[(mail_id, date, subj)] = kind
    for mail in sent:
        how = same_archive(to, mail.get('to', ''))
        if not (want_topic or want_ref) or not how:
            continue
        kind = 'ref' if want_ref and fold(mail.get('ref', '')) == want_ref else \
            'topic' if want_topic and fold(mail.get('topic', '')) == want_topic else ''
        if kind == 'topic' and how == 'domain':
            kind = 'topic?'
        key = (str(mail.get('id', '')), str(mail.get('date', '')), str(mail.get('subject', '')))
        if kind and order[kind] < order.get(rows.get(key), len(order)):
            rows[key] = kind
    return sorted(((kind,) + key for key, kind in rows.items()), key=lambda row: order[row[0]])


def blocks(found):
    """Does the first line mean the mail should not go out? Same mail, same reference or same topic."""
    return bool(found) and found[0][0] in ('same', 'ref', 'topic')


def parse_day(text):
    """YYYY-MM-DD or DD/MM/YYYY (how a sheet shows it) as a date; None when it is neither."""
    text = str(text or '').strip()
    for pattern in ('%Y-%m-%d', '%d/%m/%Y'):
        try:
            return datetime.datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    return None


def sent_identity(mail):
    """A message id identifies one send within a known mailbox."""
    key = mail.get('account'), mail.get('id')
    if all(isinstance(v, str) and v and v == v.strip() for v in key):
        return key
    return None


def exported_value(field, value):
    """Compare sheet dates and recipient lists in either export format."""
    if field in ('to', 'from'):
        return addresses(value)
    if field == 'date' and cell(value):
        day, instant = moment(value)
        # Keep the original text for unzoned times and unrecognized dates.
        return day, instant or ('' if parse_day(value) else cell(value))
    if field in ('followup', 'reply'):
        return parse_day(value) or cell(value)
    return cell(value)


def same_instant(a, b):
    """True when two UTC instant strings from moment() denote the exact same second or fraction (e.g. :00 vs :00.000)."""
    if len(a) < 19 or len(b) < 19:
        return False
    try:
        return datetime.datetime.fromisoformat(a) == datetime.datetime.fromisoformat(b)
    except ValueError:
        return False


def merge_dates(copies):
    """Reconcile populated dates across copies in any order, keeping the most precise agreeing timestamp."""
    timed, other_timed, days = [], [], []
    for mail in copies:
        raw = mail.get('date')
        if not cell(raw):
            continue
        day, instant = moment(raw)
        if instant:
            timed.append((day, instant, raw))
        elif parse_day(raw):
            days.append((day, raw))
        else:
            other_timed.append((day, cell(raw), raw))
    if timed and other_timed:
        return None
    if other_timed:
        ref_day, ref_text, ref_raw = other_timed[0]
        if any((day, text) != (ref_day, ref_text) for day, text, _ in other_timed[1:]):
            return None
        if any(not ref_day or day != ref_day for day, _ in days):
            return None
        return ref_raw
    if not timed:
        return None if len({day for day, _ in days}) > 1 else days[0][1]
    _, ref_time, _ = timed[0]
    if any(time != ref_time and not same_instant(ref_time, time) for _, time, _ in timed[1:]):
        return None
    written_days = {day for day, _, _ in timed if day}
    if any(day not in written_days for day, _ in days):
        return None
    return max(timed, key=lambda item: (len(item[1]), item[0], item[2]))[2]


def merge_copies(copies):
    """Fill missing cells from other exports. Two different populated cells need review."""
    merged = copies[0].copy()
    for other in copies[1:]:
        for field in EXPORTED_FIELDS:
            if field == 'date':
                continue
            value = exported_value(field, other.get(field))
            if not value:
                continue
            current = exported_value(field, merged.get(field))
            if not current:
                merged[field] = other[field]
            elif current != value:
                return None
    if any(cell(mail.get('date')) for mail in copies):
        date = merge_dates(copies)
        if date is None:
            return None
        merged['date'] = date
    return merged


def reconcile_sent(sent):
    """Keep first appearance order. Conflicting variants still count when deciding what an inbox mail answers."""
    groups = {}
    for index, mail in enumerate(sent):
        groups.setdefault(sent_identity(mail) or index, []).append(mail)
    rows, conflicts = [], set()
    for key, copies in groups.items():
        if len(copies) == 1:
            rows.append(copies[0])
            continue
        merged = merge_copies(copies)
        if merged is not None:
            rows.append(merged)
        else:
            account, message_id = key
            sys.stderr.write(f"gwt-mailcheck: conflicting exports for account {account!r}, message {message_id!r}. "
                             "Check the sent rows before following up.\n")
            conflicts.add(key)
            rows.extend(copies)
    return rows, conflicts


def due(sent, on, every=False):
    """Rows with a follow-up date up to `on` (any date with every) and no reply, oldest date first."""
    sent, conflicts = reconcile_sent(sent)
    rows = []
    for mail in sent:
        if sent_identity(mail) in conflicts:
            continue
        day = parse_day(mail.get('followup'))
        if day is None and str(mail.get('followup', '')).strip():  # never skipped without a word
            sys.stderr.write(f"gwt-mailcheck: {mail.get('id', '') or mail.get('to', '')}: follow-up date "
                             f"{mail['followup']!r} is not YYYY-MM-DD or DD/MM/YYYY, left out\n")
        if day and (every or day <= on) and not str(mail.get('reply') or '').strip():
            rows.append((day, mail))
    return [mail for _, mail in sorted(rows, key=lambda row: row[0])]


def load(paths, address='to'):
    sent = []
    for path in paths:
        sent += read_sent(path, address)
    return sent


def need_address(to):
    if not addresses(to):
        raise ValueError('--to has no address')


def warn_domain_topic(found):
    if any(kind == 'topic?' for kind, *_ in found):
        sys.stderr.write("gwt-mailcheck: 'topic?' is mail to another address of the same domain (one domain may "
                         "group several archives): read it first; it does not block the send\n")


def run_check(args):
    need_address(args.to)
    found = precheck_topic(load(args.sent), args.to, args.subject, args.topic, args.ref)
    for kind, mail_id, date, subject in found:
        print('\t'.join((kind, mail_id, date, subject)))
    if not found:
        sys.stderr.write(f'gwt-mailcheck: nothing sent to {args.to} in {len(args.sent)} file(s)\n')
    warn_domain_topic(found)
    return 1 if blocks(found) else 0


def cell(value):
    return ' '.join(str(value or '').split())


def positive_days(value):
    """A whole number of days, 1 to 3650; anything else is an argparse error."""
    if not value.isdigit() or not 1 <= int(value) <= 3650:
        raise argparse.ArgumentTypeError(f'{value!r} is not a whole number of days (1 to 3650)')
    return int(value)


def run_row(args):
    """The check, then the sheet row to add once the mail is sent. Nothing is sent or written here."""
    need_address(args.to)
    day = parse_day(args.on) if args.on else datetime.date.today()
    if day is None:
        raise ValueError(f'--on {args.on!r} is not YYYY-MM-DD')
    found = precheck_topic(load(args.sent), args.to, args.subject, args.topic, args.ref)
    for kind, mail_id, date, subject in found:
        sys.stderr.write('\t'.join((kind, mail_id, date, subject)) + '\n')
    warn_domain_topic(found)
    if blocks(found):
        sys.stderr.write('gwt-mailcheck: the same mail, reference or topic was already sent, no row\n')
        return 1
    followup = day + datetime.timedelta(days=args.days)
    values = (day.isoformat(), args.to, args.subject, args.id_gmail, args.account, followup.isoformat(), '', args.note)
    if args.topic or args.ref:  # a sheet that tracks topics gets two more columns: tema, referencia
        values += (args.topic, args.ref)
    # csv quoting, as the sheet reader expects: a subject that starts with a quote stays one cell
    csv.writer(sys.stdout, delimiter='\t', lineterminator='\n').writerow([cell(v) for v in values])
    return 0


def thread_ids(sent):
    """What names the conversation of a mail: its thread, and its own id (a thread is named after its first mail)."""
    return {str(sent.get(k) or '').strip() for k in ('thread', 'id')} - {''}


ISO_STAMP = re.compile(r'([0-9]{4}-[0-9]{2}-[0-9]{2})[Tt ]((?:[01][0-9]|2[0-3]):[0-5][0-9])'
                       r'(?::([0-5][0-9])(?:\.([0-9]+))?)? ?([Zz]|[+-](?:[01][0-9]|2[0-3]):?[0-5][0-9])?')
MAIL_STAMP = re.compile(r'(?:[A-Z]{3} ?, ?)?[0-9]{1,2} [A-Z]{3} ([0-9]{4}) [0-9]{2}:[0-9]{2}(:[0-9]{2})?'
                        r'(?: (?:[+-](?:[01][0-9]|2[0-3])[0-5][0-9]|[A-Z]{1,5}))?', re.I | re.A)


def without_comments(text):
    """A mail header with one space for each comment, nested ones too, and for each run of white space; '' when a
    parenthesis has no pair."""
    kept, depth = [], 0
    for token in re.findall(r'\\.|.', text, re.S):  # a backslash takes the next character with it
        if token == '(':
            depth += 1
        elif token == ')':
            depth -= 1
            if depth < 0:
                return ''
            kept.append(' ')
        elif not depth:
            kept.append(token)
    return '' if depth else ' '.join(''.join(kept).split()).replace(' ,', ',')


def moment(value):
    """(day, instant) of a date cell. The day is the one written. The instant is UTC text as precise as the cell,
    `2026-12-04T16:00` or `2026-12-04T16:00:30.125`, and '' without a known offset. (None, '') when it is no date."""
    text = str(value or '').strip()
    day = parse_day(text)
    if day:
        return day, ''
    plain = without_comments(text)
    iso, header = ISO_STAMP.fullmatch(text), MAIL_STAMP.fullmatch(plain)
    try:
        if iso:
            date, minute, second, fraction, zone = iso.groups()
            offset = (zone or '').upper().replace('Z', '+00:00')
            when = datetime.datetime.fromisoformat(f"{date}T{minute}:{second or '00'}{offset}")
        elif header:  # the Date header of a mail: Fri, 4 Dec 2026 16:00:00 +0000
            (year, second), fraction = header.groups(), None
            # -0000 is a UTC time from an unknown zone (RFC 2822, 3.3); Python would drop the offset.
            when = parsedate_to_datetime(plain.replace('-0000', '+0000'))
            if int(year) < 1000:  # refuse years below 1000 (including Python's 0001 -> 2001 expansion)
                return None, ''
        else:
            return None, ''
        if when.tzinfo is None:
            return when.date(), ''
        instant = when.astimezone(datetime.timezone.utc).replace(tzinfo=None).isoformat()
    except (ValueError, OverflowError):
        return None, ''
    if not second:
        instant = instant[:-3]
    return when.date(), instant + (f'.{fraction}' if fraction else '')


def predates(mail_date, sent_date):
    """Was a mail with this date written before the sending? False when the two dates cannot tell."""
    (mail_day, mail_time), (sent_day, sent_time) = moment(mail_date), moment(sent_date)
    if mail_time and sent_time:  # compared at the precision both have: 14:43 may be after 14:43:54
        shared = min(len(mail_time), len(sent_time))
        return mail_time[:shared] < sent_time[:shared]
    if not mail_day or not sent_day:
        return False
    # Two plain dates compare as written. A time with no offset, or beside a plain date, may be in another time
    # zone, where the same moment can fall on the next day.
    margin = 0 if parse_day(mail_date) and parse_day(sent_date) else 1
    return (sent_day - mail_day).days > margin


def is_copy(sent, mail):
    """Is `mail` (from the inbox) the sent mail itself? A thread export holds it too. The same id is not enough:
    folders that number their mail can give an answer the id of a sent mail. The sender decides when the row records
    who sent it, even in a mail to oneself. If not, all of this must hold: the sender is not the recipient, the
    subject is the one sent (an answer adds Re:), and neither date is before the other."""
    sent_id, sender = str(sent.get('id') or '').strip(), addresses(mail.get('from', ''))
    if not sent_id or sent_id != str(mail.get('id') or '').strip():
        return False
    owner = {a for k in ('account', 'from') for a in addresses(sent.get(k, '')) if '@' in a}  # not a label: «work»
    if owner:
        return bool(owner & sender)
    sent_thread, mail_thread = str(sent.get('thread') or '').strip(), str(mail.get('thread') or '').strip()
    if sent_thread and mail_thread and mail_thread not in thread_ids(sent):
        return False
    if addresses(sent.get('to', '')) & sender:
        return False
    if cell(sent.get('subject')).casefold() != cell(mail.get('subject')).casefold():
        return False
    return not predates(mail.get('date'), sent.get('date')) and not predates(sent.get('date'), mail.get('date'))


def is_reply(sent, mail):
    """Is `mail` (from the inbox) an answer to `sent`? The same thread, or the recipient writing back on the same
    subject; never a mail from before the sending."""
    ids = thread_ids(sent)
    from_recipient = bool(addresses(sent.get('to', '')) & addresses(mail.get('from', '')))
    if predates(mail.get('date'), sent.get('date')):
        return False
    if str(mail.get('thread') or '').strip() in ids:
        return True
    if not from_recipient:
        return False
    wanted = subject_key(sent.get('subject', ''))
    if not wanted or subject_key(mail.get('subject', '')) != wanted:  # no subject on both sides is no match
        return False
    return True


def candidates(sent, incoming):
    """The sent rows `incoming` may answer. Rows already answered count too: the mail may be the answer they had.
    When its thread names a sent row, even one sent after it, a row recorded in another thread is out, whatever its
    subject. The copy of a sent mail answers none of them, not even another request in its thread."""
    if any(is_copy(m, incoming) for m in sent):
        return []
    found = [m for m in sent if is_reply(m, incoming)]
    thread = thread_ids({'thread': incoming.get('thread')})
    if any(thread & thread_ids(m) for m in sent):
        found = [m for m in found if thread & thread_ids(m) or not str(m.get('thread') or '').strip()]
    return found


def one_request(mails):
    """Are these sent rows one request and its reminders? They share a thread, carry no two topics or references,
    and repeat the subject, the topic or the reference. Anything less may be a second request."""
    if len(mails) < 2:
        return True
    topics, refs = ({fold(m.get(k, '')) for m in mails} for k in ('topic', 'ref'))
    if not set.intersection(*map(thread_ids, mails)):
        return False
    if len(topics - {''}) > 1 or len(refs - {''}) > 1:
        return False
    return '' not in topics or '' not in refs or len({subject_key(m.get('subject', '')) for m in mails}) == 1


def attribute(sent, inbox):
    """(clear, unclear). clear: (sent mail, its first inbox mail) for every sent row with no reply recorded yet.
    unclear: (inbox mail, the sent rows it may answer) when those are several requests, one at least unanswered."""
    sent, conflicts = reconcile_sent(sent)
    first, unclear = {}, []
    for incoming in inbox:
        matches = candidates(sent, incoming)
        found = [m for m in matches if sent_identity(m) not in conflicts]
        if len(found) == len(matches) and one_request(found):
            for mail in found:
                first.setdefault(id(mail), incoming)
        elif any(not str(m.get('reply') or '').strip() for m in found):
            unclear.append((incoming, found))
    clear = []
    for mail in sent:
        if str(mail.get('reply') or '').strip():
            continue
        if id(mail) in first:
            clear.append((mail, first[id(mail)]))
    return clear, unclear


def replies(sent, inbox):
    """The clear answers only: (sent mail, first inbox mail) for every sent row with no reply recorded yet."""
    return attribute(sent, inbox)[0]


def reply_line(mail, incoming):
    return [cell(v) for v in (mail.get('id', ''), mail.get('to', ''), mail.get('subject', ''),
                              incoming.get('date', ''), incoming.get('id', ''))]


def run_replies(args):
    clear, unclear = attribute(load(args.sent), load(args.inbox, 'from'))
    for mail, incoming in clear:
        print('\t'.join(reply_line(mail, incoming)))
    for incoming, found in unclear:
        for mail in found:
            print('\t'.join(['ambiguous', *reply_line(mail, incoming), cell(mail.get('date', ''))]))
    if unclear:
        sys.stderr.write(f"gwt-mailcheck: {len(unclear)} received mail(s) fit more than one request ('ambiguous'): read "
                         "each and fill respuesta only for the request it answers\n")
    return 0


PLACEHOLDER = re.compile(r'\{([A-Za-z_][A-Za-z0-9_]*)\}')


def read_template(path):
    """A template: a first line `Asunto: ...`, a blank line, then the body. Returns (subject, body)."""
    with open(path, encoding='utf-8') as stream:  # skipcq: PTC-W6004 - a file the user named
        text = stream.read()
    head, _, body = text.partition('\n')
    if not head.startswith('Asunto:') or not body.strip():
        raise ValueError(f'{path}: a template starts with "Asunto: ..." and then has a body')
    return head[len('Asunto:'):].strip(), body.lstrip('\n')


def fill(text, values):
    return PLACEHOLDER.sub(lambda m: values[m.group(1)], text)


def parse_sets(pairs):
    values = {}
    for pair in pairs:
        name, sep, value = pair.partition('=')
        if not sep or not PLACEHOLDER.fullmatch('{' + name + '}'):
            raise ValueError(f'--set {pair!r} is not name=value with a name of letters, digits and _')
        values[name] = value.strip()
    return values


def render(subject, body, values):
    """(subject, body) with every {name} filled. A name left unfilled, or a --set the template has no place for,
    is an error: a typo never reaches an archive as a half-written letter."""
    names = set(PLACEHOLDER.findall(subject)) | set(PLACEHOLDER.findall(body))
    missing, extra = sorted(names - set(values)), sorted(set(values) - names)
    if missing:
        raise ValueError('not filled: ' + ', '.join(missing))
    if extra:
        raise ValueError('the template has no place for: ' + ', '.join(extra))
    if any(not values[n] for n in names):
        raise ValueError('empty value for: ' + ', '.join(sorted(n for n in names if not values[n])))
    return cell(fill(subject, values)), fill(body, values)


def run_render(args):
    subject, body = read_template(args.template)
    if args.fields:
        print('\n'.join(sorted(set(PLACEHOLDER.findall(subject + '\n' + body)))))
        return 0
    subject, body = render(subject, body, parse_sets(args.set))
    print(f'Asunto: {subject}\n\n{body}', end='')
    return 0


def due_line(mail):
    return '\t'.join((str(mail.get('followup', '')), str(mail.get('to', '')), str(mail.get('id', '')),
                      str(mail.get('subject', ''))))


def print_grouped(mails):
    """The follow-ups under their recipient, the recipient with the oldest follow-up first."""
    groups = {}
    for mail in mails:
        groups.setdefault(cell(mail.get('to', '')) or '(no recipient)', []).append(mail)
    for to, group in groups.items():
        print(f'# {to} ({len(group)})')
        for mail in group:
            print(due_line(mail))


def ics_text(value):
    return str(value).replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')


def ics_fold(line):
    """A content line cut at 75 bytes, each continuation starting with a space, never inside a character."""
    out, current = [], ''
    for char in line:
        limit = 75 if not out else 74
        if len((current + char).encode('utf-8')) > limit:
            out.append(current)
            current = ''
        current += char
    out.append(current)
    return '\r\n '.join(out)


def ics_key(mail):
    mail_id = str(mail.get('id') or '').strip()  # a null id is no id
    # Without an id, the UID comes from what the sent mail was (to, subject, day sent), never from the follow-up
    # date: a rescheduled follow-up stays the same calendar event.
    sent = parse_day(mail.get('date')) or str(mail.get('date') or '').strip()  # 01/12/2026 and 2026-12-01 are one day
    key = mail_id or hashlib.sha256(
        f"{mail.get('to', '')}|{mail.get('subject', '')}|{sent}".encode('utf-8')).hexdigest()[:16]
    account = cell(mail.get('account'))
    if account:
        key += '-' + hashlib.sha256(account.encode('utf-8')).hexdigest()[:16]
    return key


def ics_event(mail, stamp, key=None):
    if key is None:
        key = ics_key(mail)
    day = parse_day(mail.get('followup'))
    summary = cell(f"Seguimiento: {mail.get('to', '')} - {mail.get('subject', '')}")
    lines = ['BEGIN:VEVENT', f'UID:{key}-followup@gwt-mailcheck', f'DTSTAMP:{stamp:%Y%m%dT%H%M%SZ}',
             f'DTSTART;VALUE=DATE:{day:%Y%m%d}', f'DTEND;VALUE=DATE:{day + datetime.timedelta(days=1):%Y%m%d}',
             f'SUMMARY:{ics_text(summary)}']
    if cell(mail.get('id')):
        lines.append(f"DESCRIPTION:{ics_text('Gmail id ' + cell(mail['id']))}")
    lines.append('END:VEVENT')
    return lines


def print_ics(mails, stamp):
    """The follow-ups as an iCalendar file to import into a calendar: one all-day event each."""
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//gwt-mailcheck//follow-ups//EN']
    mails = list(mails)
    keys = [ics_key(mail) for mail in mails]
    counts = Counter(keys)
    used = set(keys)
    for mail, key in zip(mails, keys):
        if counts[key] > 1:
            # Rows without a reliable identity can still share a key. Reserve all original keys.
            base, n = key, 0
            while key in used:
                n += 1
                key = f'{base}-{n}'
            used.add(key)
        lines += ics_event(mail, stamp, key)
    lines.append('END:VCALENDAR')
    sys.stdout.write(''.join(ics_fold(line) + '\r\n' for line in lines))


def utc_now():
    """When the calendar file is made: its DTSTAMP, whatever day --on selects."""
    return datetime.datetime.now(datetime.timezone.utc)


def run_due(args):
    on = parse_day(args.on) if args.on else datetime.date.today()
    if on is None:
        raise ValueError(f'--on {args.on!r} is not YYYY-MM-DD')
    if args.group and args.ics:
        raise ValueError('use --group or --ics, not both')
    mails = due(load(args.sent), on, args.all)
    if args.ics:
        print_ics(mails, utc_now())
    elif args.group:
        print_grouped(mails)
    else:
        for mail in mails:
            print(due_line(mail))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog='gwt-mailcheck', description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='cmd', required=True)
    check = sub.add_parser('check', help='was this mail already sent?')
    check.add_argument('--to', required=True)
    check.add_argument('--subject', required=True)
    check.add_argument('--sent', action='append', required=True, help='a sent-mail file (repeatable)')
    check.add_argument('--topic', default='', help='what the mail asks about (e.g. testamentos-1795-1860)')
    check.add_argument('--ref', default='', help='the reference the archive gave (e.g. an expediente number)')
    pending = sub.add_parser('due', help='follow-ups that have come due and have no reply')
    pending.add_argument('--sent', action='append', required=True, help='a sent-mail sheet export (repeatable)')
    pending.add_argument('--on', default='', help='the day to check, YYYY-MM-DD (default: today)')
    pending.add_argument('--all', action='store_true', help='every follow-up with no reply, due or not')
    pending.add_argument('--group', action='store_true', help='group the lines under each recipient')
    pending.add_argument('--ics', action='store_true', help='an iCalendar file of the follow-ups, to import into a calendar')
    answers = sub.add_parser('replies', help='sent mail that already has an answer in the inbox export')
    answers.add_argument('--sent', action='append', required=True, help='a sent-mail sheet export (repeatable)')
    answers.add_argument('--inbox', action='append', required=True,
                         help='received mail exported from the mailbox: de/from, asunto/subject, fecha/date, id, hilo/thread')
    letter = sub.add_parser('render', help='fill an archive template; refuses unfilled or unknown fields')
    letter.add_argument('template', help='a template file: Asunto: ..., a blank line, the body, with {fields}')
    letter.add_argument('--set', action='append', default=[], help='name=value for a {field} (repeatable)')
    letter.add_argument('--fields', action='store_true', help='only list the template\'s fields')
    row = sub.add_parser('row', help='check, then print the sheet row to add after sending (follow-up in 10 days)')
    row.add_argument('--to', required=True)
    row.add_argument('--subject', required=True)
    row.add_argument('--sent', action='append', required=True, help='a sent-mail file (repeatable)')
    row.add_argument('--on', default='', help='the day of sending, YYYY-MM-DD (default: today)')
    row.add_argument('--days', type=positive_days, default=10, help='days until the follow-up (default 10, at most 3650)')
    row.add_argument('--id-gmail', default='', help='the sent message id, when already known')
    row.add_argument('--account', default='', help='the mailbox it was sent from')
    row.add_argument('--note', default='')
    row.add_argument('--topic', default='', help='what the mail asks about; a repeat to the same archive is refused')
    row.add_argument('--ref', default='', help='the reference the archive gave')
    args = parser.parse_args(argv)
    runners = {'check': run_check, 'due': run_due, 'row': run_row, 'replies': run_replies, 'render': run_render}
    try:
        return runners[args.cmd](args)
    except (OSError, ValueError, OverflowError, csv.Error) as exc:  # an unreadable file is never "nothing sent"
        sys.stderr.write(f'gwt-mailcheck: {exc}\n')
        return 2


if __name__ == '__main__':
    sys.exit(main())
