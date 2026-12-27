#!/usr/bin/env python3
"""gwt-mailcheck: before an email goes out, was the same mail already sent? And which follow-ups are due?

  gwt-mailcheck check --to ADDR --subject TEXT --sent FILE [--sent FILE ...] [--topic TEXT] [--ref TEXT] [--explain]
  gwt-mailcheck due --sent FILE [--on YYYY-MM-DD]
  gwt-mailcheck replies --sent FILE --inbox FILE
  gwt-mailcheck render TEMPLATE --intent FILE --review FILE --requests FILE --sent FILE [--set name=value ...]
  gwt-mailcheck render TEMPLATE --fields
  gwt-mailcheck pre-send --intent FILE --review FILE --requests FILE --sent FILE --message-revision SHA256
  gwt-mailcheck row --to ADDR --subject TEXT --sent FILE [--on DAY] [--days 10] [--id-gmail ID] [--account A]

`check` looks for mail to the same recipient in the sent-mail files you give it. Exit 1 when one has the same
subject too (Re:, Fwd:, case and accents ignored): do not send again; verify the existing thread. A line `recipient` is mail
to the same address with another subject: read it first, exit stays 0. An unreadable file exits 2, never "nothing
sent". Nothing is printed and nothing is sent when no file matches.

With `--topic` (and `--ref`) `check` and `row` also look for mail to the same archive whose `tema` / `referencia`
column is the same, even when the subject or the address changed. The same address with the same topic or reference
blocks: kind `topic` or `ref`, exit 1 like `same`. Another address of the same organisation domain is weaker: one
domain may group several archives (carm.es, madrid.org, gob.es), so the same topic only warns (kind `topic?`, exit 0,
a note on stderr) while the same reference still blocks. A subdomain is another domain: archivo@dip.es and
fondos@archivo.dip.es never coincide. Free mail services such as gmail.com never count as one archive. Only
metadata is compared: addresses, subjects, topics and references, never the body of a mail. `row` then adds the
columns tema and referencia at the end of the line.

`row` is `check` and then the line to add to the sent-mail sheet once the mail is sent: date, recipient, subject,
id, account, follow-up date (10 days later unless --days), empty reply, note, tab-separated in the sheet's column
order. When the same mail was already sent it prints nothing, says so on stderr and exits 1. Nothing is sent or
written by the tool.

`replies` crosses a sent-mail sheet with an inbox export and prints the sent id, recipient, subject, and the
answer's date and id. It requires a known later day and a unique candidate send: the same thread (`hilo`/`thread`,
or the sent id), or the recipient writing back on the same subject. An earlier, same-day, undated or ambiguous
answer never closes a row. When the inbox thread is known to the sent sheet, a different explicit sent thread
also blocks a subject-only lead; the known thread never resolves an ambiguity by itself. Read both messages
before filling `respuesta`; this is a lead, not proof the archive
answered the request.

`render` fills a letter template (ledger/mail-templates/): a first line `Asunto: ...`, a blank line, the body, with
`{fields}`. A field left unfilled, empty, or a --set the template has no place for exits 2 and prints nothing, so
a half-written letter never goes out. `--fields` lists the fields without rendering. Every draft requires
a fresh archive check; before sending, `pre-send` reads fresh evidence separately and never authorizes sending.

`due` lists the rows of a sent-mail sheet whose follow-up date (`seguimiento` / `followup`) has come and that have
no reply yet (`respuesta` / `reply` empty).

A sent-mail file is a JSON list, one JSON object per line, or a table with commas or tabs (a sheet exported as
CSV or TSV; a semicolon-separated file is refused, exit 2). Columns,
in Spanish or English: destino/to, asunto/subject, id_gmail/id, fecha/date, seguimiento/followup,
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

COLUMNS = {'destino': 'to', 'to': 'to', 'asunto': 'subject', 'subject': 'subject', 'id_gmail': 'id', 'id': 'id',
           'fecha': 'date', 'date': 'date', 'seguimiento': 'followup', 'followup': 'followup',
           'respuesta': 'reply', 'reply': 'reply', 'de': 'from', 'from': 'from', 'hilo': 'thread',
           'thread': 'thread', 'tema': 'topic', 'topic': 'topic', 'referencia': 'ref', 'ref': 'ref',
           'reference': 'ref', 'cuenta_origen': 'account', 'account': 'account'}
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


def addresses(value):
    """The lower-case addresses of a To field, a string or a list; «Name <a@b.es>» keeps a@b.es."""
    parts = value if isinstance(value, list) else re.split(r'[;,]', str(value or ''))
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
    with open(path, encoding='utf-8') as stream:  # skipcq: PTC-W6004 - a file the user named
        text = stream.read()
    try:
        items = json.loads(text)
    except ValueError:
        items = [json.loads(line) for line in text.splitlines() if line.strip()] if text.lstrip().startswith('{') \
            else table(text, address)
    if isinstance(items, dict):
        items = [items]
    if not all(isinstance(item, dict) for item in items):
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
    """'address' for the same address, 'domain' when only the organisation domain coincides (archivo@x.es and
    fondos@x.es may be one archive or two: carm.es, madrid.org and gob.es group many), '' elsewhere. A subdomain
    is another domain: archivo@dip.es and fondos@archivo.dip.es never coincide."""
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
        if kind and rows.get(key) != 'same':
            rows[key] = kind
    order = {'same': 0, 'ref': 1, 'topic': 2, 'topic?': 3, 'recipient': 4}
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


EXPORTED_FIELDS = tuple(sorted(set(COLUMNS.values())))


def comparable(mail):
    """Only the fields an export carries: a format's extra keys are not a difference."""
    return {field: mail.get(field) for field in EXPORTED_FIELDS}


def sent_identity(mail):
    """An exported ID is only comparable within an explicitly named sending account."""
    account, message_id = (mail.get(field) for field in ('account', 'id'))
    if all(isinstance(value, str) and value and value == value.strip() for value in (account, message_id)):
        return account, message_id
    return None


def reconcile_sent_copies(sent):
    """Keep one copy that agrees on the exported fields. Retain conflicting variants as ambiguity evidence."""
    first, conflicts, rows = {}, set(), []
    for mail in sent:
        key = sent_identity(mail)
        if key is not None:
            if key in first:
                if comparable(first[key]) == comparable(mail):
                    continue
                conflicts.add(key)
            else:
                first[key] = mail
        rows.append(mail)
    for account, message_id in sorted(conflicts):
        print(f'gwt-mailcheck: conflicting exports for account {account!r}, message {message_id!r}; '
              'reconcile before using it', file=sys.stderr)
    return rows, conflicts


def due(sent, on, every=False):
    """Rows with a follow-up date up to `on` (any date with every) and no reply, oldest date first."""
    sent, conflicts = reconcile_sent_copies(sent)
    rows = []
    for mail in sent:
        if sent_identity(mail) in conflicts:
            continue
        day = parse_day(mail.get('followup'))
        if day is None and str(mail.get('followup', '')).strip():  # never skipped without a word
            sys.stderr.write(f"gwt-mailcheck: {mail.get('id', '') or mail.get('to', '')}: follow-up date "
                             f"{mail['followup']!r} is not YYYY-MM-DD or DD/MM/YYYY, left out\n")
        if day and (every or day <= on) and not str(mail.get('reply', '')).strip():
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


def explanation(sent, found, to, subject, topic, ref):
    """Report all match reasons without changing the blocking decision or authorizing a reply."""
    wanted, wanted_topic, folded_ref = subject_key(subject), fold(topic), fold(ref)
    reasons, exact, identities = {}, set(), {}
    for mail in sent:
        key = tuple(str(mail.get(field, '')) for field in ('id', 'date', 'subject'))
        how = same_archive(to, mail.get('to', ''))
        literal = mail.get('ref')
        seen_ref = literal.strip() if isinstance(literal, str) else ''
        dest = frozenset(addresses(mail.get('to', '')))
        raw_id = mail.get('id')
        usable_id = isinstance(raw_id, str) and bool(raw_id.strip())
        identities.setdefault(key[0], set()).add((key, dest, seen_ref, str(mail.get('thread') or ''),
                                                 str(mail.get('account') or ''), usable_id))
        row = reasons.setdefault(key, set())
        if how == 'address':
            row.add('same-address')
            if subject_key(key[2]) == wanted:
                row.add('same-normalized-subject')
        if how and wanted_topic and fold(mail.get('topic', '')) == wanted_topic:
            row.add('same-topic' if how == 'address' else 'same-domain-topic')
        if how and folded_ref and fold(literal) == folded_ref:
            is_literal = seen_ref == ref.strip()
            row.add(('exact-reference' if is_literal else 'normalized-reference') if how == 'address'
                    else ('same-domain-exact-reference' if is_literal else 'same-domain-normalized-reference'))
            if is_literal and how == 'address':
                exact.add(key)
    blocked = blocks(found)
    candidate = None
    if blocked and len(exact) == 1:
        key, = exact
        ident = identities[key[0]]
        if len(ident) == 1:
            _, dest, _, _, _, usable_id = next(iter(ident))
            if usable_id and dest == addresses(to) and len(dest) == 1:
                candidate = key[0]
    return {
        'blocks_new_send': blocked,
        'matches': [dict(kind=kind, id=mail_id, date=date, subject=subj,
                         reasons=sorted(reasons[(mail_id, date, subj)]))
                    for kind, mail_id, date, subj in found],
        'followup': {'candidate_sent_id': candidate, 'existing_thread_only': True,
                     'requires_live_reference_and_thread_verification': True,
                     'requires_authorization': True, 'sends_automatically': False},
    }


def run_check(args):
    need_address(args.to)
    sent = load(args.sent)
    found = precheck_topic(sent, args.to, args.subject, args.topic, args.ref)
    if args.explain:
        details = explanation(sent, found, args.to, args.subject, args.topic, args.ref)
        print(json.dumps(details, ensure_ascii=True))
        if details['blocks_new_send']:
            sys.stderr.write('gwt-mailcheck: do not send again; if authorized, first verify the exact reference, '
                             'mailbox, recipient and existing thread live; follow up only there\n')
    else:
        for kind, mail_id, date, subject in found:
            print('\t'.join((kind, mail_id, date, subject)))
    if not found:
        sys.stderr.write(f'gwt-mailcheck: nothing sent to {args.to} in {len(args.sent)} file(s)\n')
    warn_domain_topic(found)
    return 1 if blocks(found) else 0


SHEET_ROW = ('fecha', 'destino', 'asunto', 'id_gmail', 'cuenta_origen', 'seguimiento', 'respuesta', 'notas')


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
    print('\t'.join(cell(v) for v in values))
    return 0


def mail_identifier(value):
    """JSON null is missing, not the conversation identifier 'None'."""
    return '' if value is None else str(value).strip()


def conversation_ids(mail):
    return {mail_identifier(mail.get(k)) for k in ('thread', 'id')} - {''}


def same_conversation(sent, mail):
    """Same thread, or the recipient writing back on the same non-empty subject."""
    ids = conversation_ids(sent)
    if mail_identifier(mail.get('thread')) in ids:
        return True
    if not addresses(sent.get('to', '')) & addresses(mail.get('from', '')):
        return False
    wanted = subject_key(sent.get('subject', ''))
    if not wanted or subject_key(mail.get('subject', '')) != wanted:
        return False
    return True


def replies(sent, inbox):
    """First unambiguous, later-day inbox lead per sent message, in sent-sheet order."""
    sent, conflicts = reconcile_sent_copies(sent)
    sent_days = [parse_day(mail.get('date')) for mail in sent]
    known_ids = {item for mail in sent for item in conversation_ids(mail)}
    found = {}
    for incoming in inbox:
        mail_day = parse_day(incoming.get('date'))
        if mail_day is None:
            continue
        thread = mail_identifier(incoming.get('thread'))
        possible = []
        for i, (mail, sent_day) in enumerate(zip(sent, sent_days)):
            if sent_day is not None and mail_day < sent_day:
                continue
            if same_conversation(mail, incoming):
                # Already-answered rows and rows with uncertain order still compete for attribution.
                possible.append(i)
                if len(possible) == 2:
                    break
        if len(possible) != 1:
            continue
        i = possible[0]
        if sent_identity(sent[i]) in conflicts:
            continue
        # A known thread vetoes a contradictory subject-only lead; it never resolves an otherwise ambiguous match.
        if thread in known_ids and mail_identifier(sent[i].get('thread')) and thread not in conversation_ids(sent[i]):
            continue
        if sent_days[i] is not None and mail_day > sent_days[i] and not str(sent[i].get('reply', '')).strip():
            found.setdefault(i, incoming)
    return [(sent[i], found[i]) for i in sorted(found)]


def run_replies(args):
    for mail, incoming in replies(load(args.sent), load(args.inbox, 'from')):
        print('\t'.join(cell(v) for v in (mail.get('id', ''), mail.get('to', ''), mail.get('subject', ''),
                                          incoming.get('date', ''), incoming.get('id', ''))))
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
            raise ValueError('--set argument is not name=value with a name of letters, digits and _')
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
    from gwt_archive_mail import check_guard, draft_revision
    values = parse_sets(args.set)
    result, intent = check_guard(args, 'draft', draft_revision(subject, body, values))
    if result['status'] != 'candidate-for-review':
        print('gwt-mailcheck: ' + json.dumps(result, sort_keys=True), file=sys.stderr)
        return 1
    subject, body = render(subject, body, values)
    if subject != intent['subject']:
        print('gwt-mailcheck: unverified-history (rendered subject differs from reviewed intent)', file=sys.stderr)
        return 1
    print('gwt-mailcheck: ' + json.dumps(result, sort_keys=True), file=sys.stderr)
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


def ics_event(mail, stamp):
    day = parse_day(mail.get('followup'))
    key = str(mail.get('id', '')).strip() or hashlib.sha256(
        f"{mail.get('to', '')}|{mail.get('subject', '')}|{day}".encode('utf-8')).hexdigest()[:16]
    summary = cell(f"Seguimiento: {mail.get('to', '')} - {mail.get('subject', '')}")
    lines = ['BEGIN:VEVENT', f'UID:{key}-followup@gwt-mailcheck', f'DTSTAMP:{stamp:%Y%m%d}T000000Z',
             f'DTSTART;VALUE=DATE:{day:%Y%m%d}', f'DTEND;VALUE=DATE:{day + datetime.timedelta(days=1):%Y%m%d}',
             f'SUMMARY:{ics_text(summary)}']
    if str(mail.get('id', '')).strip():
        lines.append(f"DESCRIPTION:{ics_text('Gmail id ' + cell(mail['id']))}")
    lines.append('END:VEVENT')
    return lines


def print_ics(mails, stamp):
    """The follow-ups as an iCalendar file to import into a calendar: one all-day event each."""
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//gwt-mailcheck//follow-ups//EN']
    for mail in mails:
        lines += ics_event(mail, stamp)
    lines.append('END:VCALENDAR')
    sys.stdout.write(''.join(ics_fold(line) + '\r\n' for line in lines))


def run_due(args):
    on = parse_day(args.on) if args.on else datetime.date.today()
    if on is None:
        raise ValueError(f'--on {args.on!r} is not YYYY-MM-DD')
    if args.group and args.ics:
        raise ValueError('use --group or --ics, not both')
    mails = due(load(args.sent), on, args.all)
    if args.ics:
        print_ics(mails, on)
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
    check.add_argument('--explain', action='store_true', help='print JSON match reasons and a manual follow-up hint')
    from gwt_archive_mail import configure_guard, configure_preflight, run_preflight, run_send_check
    configure_preflight(sub)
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
    letter = sub.add_parser('render', help='check private archive evidence, then fill a template')
    configure_guard(letter)
    send_check = sub.add_parser('pre-send', help='rerun the archive check against freshly reviewed evidence; never sends')
    configure_guard(send_check)
    send_check.add_argument('--message-revision', help='revision of the exact outgoing message, freshly computed')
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
    runners = {'preflight': run_preflight, 'pre-send': run_send_check, 'check': run_check, 'due': run_due, 'row': run_row, 'replies': run_replies, 'render': run_render}
    try:
        return runners[args.cmd](args)
    except (OSError, ValueError, OverflowError) as exc:  # an unreadable file is never "nothing sent"
        sys.stderr.write(f'gwt-mailcheck: {exc}\n')
        return 2


if __name__ == '__main__':
    sys.exit(main())
