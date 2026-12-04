#!/usr/bin/env python3
"""gwt-mailcheck: before an email goes out, was the same mail already sent? And which follow-ups are due?

  gwt-mailcheck check --to ADDR --subject TEXT --sent FILE [--sent FILE ...]
  gwt-mailcheck due --sent FILE [--on YYYY-MM-DD]

`check` looks for mail to the same recipient in the sent-mail files you give it. Exit 1 when one has the same
subject too (Re:, Fwd:, case and accents ignored): do not send, reply in that thread. A line `recipient` is mail
to the same address with another subject: read it first, exit stays 0. An unreadable file exits 2, never "nothing
sent". Nothing is printed and nothing is sent when no file matches.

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
import io
import json
import re
import sys
import unicodedata

COLUMNS = {'destino': 'to', 'to': 'to', 'asunto': 'subject', 'subject': 'subject', 'id_gmail': 'id', 'id': 'id',
           'fecha': 'date', 'date': 'date', 'seguimiento': 'followup', 'followup': 'followup',
           'respuesta': 'reply', 'reply': 'reply'}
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


def table(text):
    """A sheet exported as CSV or TSV: the header names the columns; other columns are ignored."""
    delimiter = '\t' if text.split('\n', 1)[0].count('\t') else ','
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    names = [COLUMNS.get(fold(c).replace(' ', '_')) for c in rows[0]] if rows else []
    if 'to' not in names or 'subject' not in names:
        raise ValueError('a sent-mail table needs a destino (to) and an asunto (subject) column')
    return [{n: c for n, c in zip(names, row) if n} for row in rows[1:] if any(row)]


def read_sent(path):
    """The sent mail of one file, as a list of dicts. Raises OSError or ValueError when it cannot be read."""
    with open(path, encoding='utf-8') as stream:  # skipcq: PTC-W6004 - a file the user named
        text = stream.read()
    try:
        items = json.loads(text)
    except ValueError:
        items = [json.loads(line) for line in text.splitlines() if line.strip()] if text.lstrip().startswith('{') \
            else table(text)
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


def parse_day(text):
    """YYYY-MM-DD or DD/MM/YYYY (how a sheet shows it) as a date; None when it is neither."""
    text = str(text or '').strip()
    for pattern in ('%Y-%m-%d', '%d/%m/%Y'):
        try:
            return datetime.datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    return None


def due(sent, on):
    """Rows with a follow-up date up to `on` and no reply, oldest date first."""
    rows = []
    for mail in sent:
        day = parse_day(mail.get('followup'))
        if day is None and str(mail.get('followup', '')).strip():  # never skipped without a word
            sys.stderr.write(f"gwt-mailcheck: {mail.get('id', '') or mail.get('to', '')}: follow-up date "
                             f"{mail['followup']!r} is not YYYY-MM-DD or DD/MM/YYYY, left out\n")
        if day and day <= on and not str(mail.get('reply', '')).strip():
            rows.append((day, mail))
    return [mail for _, mail in sorted(rows, key=lambda row: row[0])]


def load(paths):
    sent = []
    for path in paths:
        sent += read_sent(path)
    return sent


def run_check(args):
    if not addresses(args.to):
        raise ValueError('--to has no address')
    found = precheck(load(args.sent), args.to, args.subject)
    for kind, mail_id, date, subject in found:
        print('\t'.join((kind, mail_id, date, subject)))
    if not found:
        sys.stderr.write(f'gwt-mailcheck: nothing sent to {args.to} in {len(args.sent)} file(s)\n')
    return 1 if found and is_same(found[0][0]) else 0


def run_due(args):
    on = parse_day(args.on) if args.on else datetime.date.today()
    if on is None:
        raise ValueError(f'--on {args.on!r} is not YYYY-MM-DD')
    for mail in due(load(args.sent), on):
        print('\t'.join((str(mail.get('followup', '')), str(mail.get('to', '')), str(mail.get('id', '')),
                         str(mail.get('subject', '')))))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog='gwt-mailcheck', description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='cmd', required=True)
    check = sub.add_parser('check', help='was this mail already sent?')
    check.add_argument('--to', required=True)
    check.add_argument('--subject', required=True)
    check.add_argument('--sent', action='append', required=True, help='a sent-mail file (repeatable)')
    pending = sub.add_parser('due', help='follow-ups that have come due and have no reply')
    pending.add_argument('--sent', action='append', required=True, help='a sent-mail sheet export (repeatable)')
    pending.add_argument('--on', default='', help='the day to check, YYYY-MM-DD (default: today)')
    args = parser.parse_args(argv)
    try:
        return run_check(args) if args.cmd == 'check' else run_due(args)
    except (OSError, ValueError) as exc:  # an unreadable file is never "nothing sent"
        sys.stderr.write(f'gwt-mailcheck: {exc}\n')
        return 2


if __name__ == '__main__':
    sys.exit(main())
