"""Toolkit friction log: every agent writes down what happened to it, at the moment it happens.

A note is one JSONL line with the command, what was expected and what happened. Each agent writes to its
own file (`<store>/<agent>.jsonl`), so two agents working at the same time never overwrite each other. `dump`
writes the notes to the backlog page without duplicating them: every entry it writes carries a marker
`<!-- feedback:<id> -->`, and a note whose marker is already on the page is not repeated, whoever dumped it.
The id is the fingerprint of the content, so two agents recording the same friction in the same words
produce a single entry. An entry written by hand on the page carries no marker: it is recognised by its text
(the command and what happened, together in the same entry) and is not repeated either. Entries written in
the older Spanish template are recognised the same way, by their text, so a page dumped before this
translation keeps deduplicating.

Offline, standard library, never touches the network.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

KINDS = ('fallo', 'hueco', 'mejora')
COSTS = ('S', 'M', 'L')
DEFAULT_AGENT = 'local'
MARKER = '<!-- feedback:%s -->'
_MARKER_RE = re.compile(r'<!-- feedback:([0-9a-f]{12}) -->')
_HEADING_RE = re.compile(r'^## (\d+)\. ', re.MULTILINE)
_REQUIRED = ('id', 'ts', 'agent', 'command', 'expected', 'got')
SKIPPED_FILE = 'saltadas.jsonl'


class FeedbackError(ValueError):
    """Invalid entry: the note is not written."""


def _clean(text):
    """A note is one line: line breaks and extra spaces are folded together."""
    return ' '.join(str(text).split())


def store_dir(explicit=None):
    """The store: `--store`, or `GWT_FEEDBACK_DIR`, or the user state directory."""
    if explicit:
        return Path(explicit)
    env = os.environ.get('GWT_FEEDBACK_DIR')
    if env:
        return Path(env)
    base = os.environ.get('XDG_STATE_HOME') or os.path.join(os.path.expanduser('~'), '.local', 'state')
    return Path(base) / 'gwt-feedback'


def fingerprint(command, expected, got):
    """A note id: what makes it the same note even when another agent writes it."""
    raw = '\x1f'.join(_clean(part).casefold() for part in (command, expected, got))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]


def make_note(command, expected, got, *, agent=DEFAULT_AGENT, kind='fallo', cost='S', case='', now=None):
    """The validated note with its id. Any empty or out-of-list field is an error, not half a note."""
    command, expected, got = _clean(command), _clean(expected), _clean(got)
    agent = _clean(agent) or DEFAULT_AGENT
    if not command:
        raise FeedbackError('the note needs the command that failed (--command)')
    if not expected:
        raise FeedbackError('the note needs what was expected (--expected)')
    if not got:
        raise FeedbackError('the note needs what happened (--got)')
    if kind not in KINDS:
        raise FeedbackError('unknown kind: %s (valid: %s)' % (kind, ', '.join(KINDS)))
    if cost and cost not in COSTS:
        raise FeedbackError('unknown cost: %s (valid: %s, or empty)' % (cost, ', '.join(COSTS)))
    stamp = now or datetime.now(timezone.utc)
    return {
        'id': fingerprint(command, expected, got),
        'ts': stamp.astimezone(timezone.utc).replace(microsecond=0).isoformat(),
        'agent': agent,
        'command': command,
        'expected': expected,
        'got': got,
        'kind': kind,
        'cost': cost,
        'case': _clean(case),
    }


def agent_file(store, agent):
    """One agent file, with a sanitised name: no slashes, nothing that escapes the store."""
    name = re.sub(r'[^A-Za-z0-9._-]+', '-', _clean(agent)).strip('.-') or DEFAULT_AGENT
    return Path(store) / (name + '.jsonl')


def read_file(path):
    """The notes in one file and the lines that could not be read. One bad line does not wipe the good ones."""
    path = Path(path)
    notes, bad = [], []
    if not path.exists():
        return notes, bad
    with open(path, encoding='utf-8') as handle:
        for number, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                bad.append('%s:%d is not JSON' % (path.name, number))
                continue
            if not isinstance(row, dict) or any(not row.get(key) for key in _REQUIRED):
                bad.append('%s:%d is not a note (missing %s)' % (path.name, number, '/'.join(_REQUIRED)))
                continue
            notes.append(row)
    return notes, bad


def add_note(store, note):
    """Write the note at the end of its agent file. If it is already there, it is not repeated: returns False."""
    path = agent_file(store, note['agent'])
    existing, _ = read_file(path)
    if any(row['id'] == note['id'] for row in existing):
        return False
    store = Path(store)
    store.mkdir(parents=True, exist_ok=True, mode=0o700)
    line = json.dumps(note, ensure_ascii=False, sort_keys=True) + '\n'
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, 'a', encoding='utf-8') as handle:
        handle.write(line)
    return True


def read_skipped(store):
    """The notes someone already looked at that will not go to the page, with their reason and the unreadable lines."""
    path = Path(store) / SKIPPED_FILE
    skipped, bad = {}, []
    if not path.exists():
        return skipped, bad
    with open(path, encoding='utf-8') as handle:
        for number, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                bad.append('%s:%d is not JSON' % (SKIPPED_FILE, number))
                continue
            if not isinstance(row, dict) or not row.get('id'):
                bad.append('%s:%d does not say which note is skipped' % (SKIPPED_FILE, number))
                continue
            skipped[row['id']] = row
    return skipped, bad


def skip_note(store, note_id, porque, *, agent=DEFAULT_AGENT, now=None):
    """Record that a note is already on the page or will not go: the next `dump` run does not write it."""
    note_id = _clean(note_id).lower()
    porque = _clean(porque)
    if not re.fullmatch(r'[0-9a-f]{12}', note_id):
        raise FeedbackError('a note id is 12 hex digits: %s' % (note_id or '(empty)'))
    if not porque:
        raise FeedbackError('say why it is skipped (--porque): whoever comes back to the note will read it')
    path = Path(store) / SKIPPED_FILE
    Path(store).mkdir(parents=True, exist_ok=True, mode=0o700)
    already, _ = read_skipped(store)
    if note_id in already:
        return False
    row = {'id': note_id, 'porque': porque, 'agent': _clean(agent) or DEFAULT_AGENT,
           'ts': (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0).isoformat()}
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, 'a', encoding='utf-8') as handle:
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n')
    return True


def collect(store):
    """Every note in the store, one per id, with the agents that wrote it and the unreadable lines."""
    notes, bad = {}, []
    for path in sorted(Path(store).glob('*.jsonl')):
        if path.name == SKIPPED_FILE:
            continue
        rows, broken = read_file(path)
        bad.extend(broken)
        for row in rows:
            if row['id'] in notes:
                if row['agent'] not in notes[row['id']]['agents']:
                    notes[row['id']]['agents'].append(row['agent'])
                continue
            row = dict(row)
            row['agents'] = [row['agent']]
            notes[row['id']] = row
    skipped, broken = read_skipped(store)
    bad.extend(broken)
    for note_id in skipped:
        notes.pop(note_id, None)
    return sorted(notes.values(), key=lambda row: (row['ts'], row['id'])), bad


def _day(note):
    return note['ts'][:10]


def section(note, number):
    """A note as a backlog entry, with its marker so it is never written twice."""
    agents = ', '.join(note.get('agents') or [note['agent']])
    cost = note.get('cost') or '?'
    kind = note.get('kind') or 'fallo'
    return (
        '## {number}. {command}: {expected}\n'
        '{marker}\n'
        '\n'
        '**What happens.** {got}\n'
        '\n'
        '**How to check it.** `{command}`\n'
        '\n'
        '**Cost.** {cost}\n'
        '\n'
        '**Source.** Note from {agents}, {day} ({kind}).\n'
    ).format(
        number=number, command=note['command'], expected=note['expected'],
        marker=MARKER % note['id'], got=note['got'], cost=cost,
        agents=agents, day=_day(note), kind=kind,
    )


def _flat(text):
    """The comparable text of an entry: no extra spacing, no markup characters, no capitals."""
    return _clean(text).casefold().replace('`', '').replace('*', '')


def _page_blocks(page_text):
    """The entries the page already has, as comparable text, without their heading number."""
    return [_flat(part) for part in re.split(r'^## ', page_text, flags=re.MULTILINE)[1:]]


def _already_on_page(note, blocks):
    """Whether an entry on the page, written by hand or dumped earlier, already tells this same friction.

    The command and what happened are both required in the same entry: the command alone is shared by many
    notes from the same program, and the story only turns up in another entry by chance.
    """
    command = _flat(note['command'])
    got = _flat(note['got'])
    return any(command in block and got in block for block in blocks)


def next_number(page_text):
    """The number after the last `## N.` on the page, so the numbering is never repeated."""
    found = [int(match) for match in _HEADING_RE.findall(page_text)]
    return max(found) + 1 if found else 1


def merge(page_text, notes):
    """Add to the page the notes it does not have yet. Returns the new text, the added and the skipped ones."""
    seen = set(_MARKER_RE.findall(page_text))
    on_page = _page_blocks(page_text)
    number = next_number(page_text)
    added, skipped, blocks = [], [], []
    for note in notes:
        if note['id'] in seen or _already_on_page(note, on_page):
            skipped.append(note)
            continue
        seen.add(note['id'])
        block = section(note, number)
        blocks.append(block)
        on_page.append(_flat(block))
        added.append(note)
        number += 1
    text = page_text.rstrip('\n')
    if blocks:
        text = text + '\n\n' + '\n\n'.join(block.rstrip('\n') for block in blocks)
    return text + '\n', added, skipped


def _write_page(path, text):
    path = Path(path)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def _cmd_add(args):
    agent = getattr(args, 'agent', None) or os.environ.get('GWT_AGENT') or DEFAULT_AGENT
    note = make_note(args.command, args.expected, args.got, agent=agent,
                     kind=args.kind, cost=args.cost, case=args.case)
    store = store_dir(getattr(args, 'store', None))
    if add_note(store, note):
        print('note %s in %s' % (note['id'], agent_file(store, note['agent'])))
    else:
        print('already there: note %s (no changes)' % note['id'])
    return 0


def _cmd_skip(args):
    store = store_dir(getattr(args, 'store', None))
    agent = getattr(args, 'agent', None) or os.environ.get('GWT_AGENT') or DEFAULT_AGENT
    notes, _ = collect(store)
    known = {note['id'] for note in notes}
    if skip_note(store, args.id, args.porque, agent=agent):
        aviso = '' if args.id in known else ' (not in the store: a note arriving with that id will not go to the page either)'
        print('skipped %s%s' % (args.id, aviso))
    else:
        print('already skipped: %s (no changes)' % args.id)
    return 0


def _cmd_list(args):
    store = store_dir(getattr(args, 'store', None))
    notes, bad = collect(store)
    for line in bad:
        print('warning: %s' % line, file=sys.stderr)
    agent = getattr(args, 'agent', None)
    if agent:
        notes = [note for note in notes if agent in note['agents']]
    if args.limit:
        notes = notes[-args.limit:]
    if args.json:
        print(json.dumps({'count': len(notes), 'notes': notes}, ensure_ascii=False, indent=2))
    else:
        if not notes:
            print('no notes in %s' % store)
        for note in notes:
            print('%s  %s  %s  %s  ->  %s' % (
                note['id'], _day(note), ','.join(note['agents']), note['command'], note['expected']))
    return 0


def _cmd_dump(args):
    store = store_dir(getattr(args, 'store', None))
    notes, bad = collect(store)
    if bad:
        for line in bad:
            print('warning: %s' % line, file=sys.stderr)
        print('the page is left alone: %d unreadable line(s) in the store' % len(bad), file=sys.stderr)
        return 2
    saltadas, _ = read_skipped(store)
    page = Path(args.page)
    text = page.read_text(encoding='utf-8') if page.exists() else ''
    new_text, added, skipped = merge(text, notes)
    if args.dry_run:
        if added:
            print('\n'.join(section(note, next_number(text) + index) for index, note in enumerate(added)))
        print('%d new note(s), %d already there, %d skipped' % (len(added), len(skipped), len(saltadas)), file=sys.stderr)
        return 0
    if added:
        _write_page(page, new_text)
    print('%d new note(s) in %s, %d already there, %d skipped' % (len(added), page, len(skipped), len(saltadas)))
    return 0


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--store', default=argparse.SUPPRESS,
                        help='note store (defaults to GWT_FEEDBACK_DIR or the user state directory)')
    common.add_argument('--agent', default=argparse.SUPPRESS,
                        help='who is writing, or whose notes are listed (defaults to GWT_AGENT or "%s")' % DEFAULT_AGENT)
    parser = argparse.ArgumentParser(
        prog='gwt-feedback', parents=[common],
        description='Record the toolkit friction as it happens and dump the notes to the backlog without duplicating them.')
    sub = parser.add_subparsers(dest='command_name', required=True)

    add = sub.add_parser('add', parents=[common], help='record a friction while you have it in front of you')
    add.add_argument('--command', required=True, help='the command that failed or was missing, with its arguments')
    add.add_argument('--expected', required=True, help='what you expected it to do')
    add.add_argument('--got', required=True, help='what actually happened')
    add.add_argument('--kind', default='fallo', choices=KINDS, help='one of fallo, hueco or mejora (stored as written)')
    add.add_argument('--cost', default='S', help='estimated cost: S, M or L')
    add.add_argument('--case', default='', help='the case that motivated it, if any')
    add.set_defaults(handler=_cmd_add)

    skip = sub.add_parser('skip', parents=[common], help='record that a note will not go to the page, with the reason')
    skip.add_argument('id', help='the note id (the one add printed)')
    skip.add_argument('--porque', required=True, help='why it is skipped: already on the page, a site failure...')
    skip.set_defaults(handler=_cmd_skip)

    listing = sub.add_parser('list', parents=[common], help='the notes in the store, oldest first')
    listing.add_argument('--json', action='store_true', help='JSON output')
    listing.add_argument('--limit', type=int, default=0, help='only the N most recent')
    listing.set_defaults(handler=_cmd_list)

    dump = sub.add_parser('dump', parents=[common], help='dump to the backlog the notes the page does not have yet')
    dump.add_argument('--page', default='docs/backlog.md', help='the backlog page')
    dump.add_argument('--dry-run', action='store_true', help='show what it would write, without touching the page')
    dump.set_defaults(handler=_cmd_dump)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except FeedbackError as error:
        print('error: %s' % error, file=sys.stderr)
        return 2
    except OSError as error:
        print('error: %s' % error, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
