#!/usr/bin/env python3
"""Put the changelog.d fragments into the Unreleased section of CHANGELOG.md.

  python3 changelog.d/assemble.py [--changelog CHANGELOG.md] [--dir changelog.d] [--write]

A fragment is `<name>.<kind>.md` with kind added, changed, fixed or change-lists (one bullet, with or without
"- "). Each goes at the end of its heading under `## [Unreleased]` (the heading is created when missing). Without
--write the new text is printed and nothing changes; with --write the changelog is rewritten and the fragment
files are deleted. Exit 0 on success, 2 on a bad fragment name, an empty fragment or a changelog with no
Unreleased section, or a .consumed fragment left by an interrupted --write (the message says which to delete and
which to rename back). --write holds a lock on the fragment folder from the first read to the last delete, so two
runs at once never lose a bullet. Standard library only."""
import argparse, fcntl, os, re, sys

MARKER = re.compile(r'^-(?:\s+|$)')  # the optional "- " of a fragment, never the minus of "-10% memory use"
CONSUMED = '.consumed'  # a fragment renamed so while --write runs; no longer a .md, so never read twice

HEADINGS = {'added': 'Added', 'changed': 'Changed', 'fixed': 'Fixed', 'change-lists': 'Change lists'}
FRAGMENT = re.compile(r'(?P<name>[^.]+(?:\.[^.]+)*)\.(?P<kind>[a-z-]+)\.md')


def fail(message):
    """The message on stderr, exit 2."""
    print(message, file=sys.stderr)
    raise SystemExit(2)


def read_fragments(folder):
    """([(kind, bullet, path)] for every fragment sorted by name, [the .consumed fragments left]). SystemExit(2) on a
    bad name or an empty file."""
    found, left = [], []
    for name in sorted(os.listdir(folder)):
        if name.endswith('.md' + CONSUMED):
            left.append(name)
        if not name.endswith('.md') or name == 'README.md':
            continue
        m = FRAGMENT.fullmatch(name)
        if not m or m.group('kind') not in HEADINGS:
            fail(f'{name}: the name must end in .added.md, .changed.md, .fixed.md or .change-lists.md')
        path = os.path.join(folder, name)
        with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            text = ' '.join(fh.read().split())
        text = MARKER.sub('', text)
        if not text:
            fail(f'{name}: empty fragment')
        found.append((m.group('kind'), '- ' + text, path))
    return found, left


def unfinished(folder, left, changelog):
    """SystemExit(2) naming each .consumed fragment an interrupted --write left: deleted when its bullet is already in
    the changelog, renamed back when it is not. Fixing it by hand first means a retry never adds a bullet twice."""
    lines = changelog.split('\n')
    start = next((i for i, l in enumerate(lines) if l.startswith('## [Unreleased]')), len(lines))
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith('## ')), len(lines))
    unreleased = set(lines[start:end])  # a bullet of the same text in an older release is no proof
    advice = []
    for name in left:
        with open(os.path.join(folder, name), encoding='utf-8') as fh:  # skipcq: PTC-W6004
            text = MARKER.sub('', ' '.join(fh.read().split()))
        done = '- ' + text in unreleased
        advice.append(f'  {name}: ' + ('its bullet is in the changelog; delete it' if done else
                                       f'its bullet is not in the changelog; rename it to {name[:-len(CONSUMED)]}'))
    fail('an earlier --write stopped half way; nothing written. Fix these first:\n' + '\n'.join(advice))


def merge(changelog, fragments):
    """The changelog text with each bullet added at the end of its heading in the Unreleased section."""
    lines = changelog.split('\n')
    start = next((i for i, l in enumerate(lines) if re.match(r'## \[Unreleased\]', l)), None)
    if start is None:
        fail('CHANGELOG.md has no "## [Unreleased]" section')
    for kind, bullet, _ in fragments:
        heading = '### ' + HEADINGS[kind]
        end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith('## ')), len(lines))
        at = next((i for i in range(start + 1, end) if lines[i].strip() == heading), None)
        if at is None:
            lines[end:end] = [heading, '', bullet, '']
            continue
        stop = next((i for i in range(at + 1, end) if lines[i].startswith('### ')), end)
        while stop > at + 1 and not lines[stop - 1].strip():
            stop -= 1
        lines.insert(stop, bullet)
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog='assemble.py', description=__doc__.split('\n')[0])
    ap.add_argument('--changelog', default='CHANGELOG.md')
    ap.add_argument('--dir', default='changelog.d')
    ap.add_argument('--write', action='store_true')
    args = ap.parse_args(argv)
    if not args.write:
        return assemble(args)
    # The folder itself is the lock: it is never replaced, and a second --write waits here until the first has
    # replaced the changelog and deleted its fragments, so it never writes back a changelog read before that.
    lock = os.open(args.dir, os.O_RDONLY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return assemble(args)
    finally:
        os.close(lock)


def assemble(args):
    """Read the fragments and the changelog, then print the result or, with --write, write it."""
    fragments, left = read_fragments(args.dir)
    with open(args.changelog, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        text = fh.read()
    if left:
        unfinished(args.dir, left, text)
    merged = merge(text, fragments)
    if not args.write:
        sys.stdout.write(merged)
        return 0
    # Take the fragments out of the listing before the changelog changes, and put them back if it cannot: a retry
    # after any failure then adds each bullet once.
    taken, tmp = [], ''
    try:
        for _, _, path in fragments:
            os.rename(path, path + CONSUMED)
            taken.append(path)
        tmp = args.changelog + CONSUMED  # a full new changelog, then one rename: never half a file
        with open(tmp, 'w', encoding='utf-8') as fh:  # skipcq: PTC-W6004
            fh.write(merged)
        os.replace(tmp, args.changelog)
    except OSError as exc:
        if os.path.exists(tmp):
            os.remove(tmp)
        for path in taken:
            os.rename(path + CONSUMED, path)
        fail(f'nothing written: {exc}')
    for path in taken:
        try:
            os.remove(path + CONSUMED)
        except OSError as exc:  # the changelog is done; the next run stops until this file is deleted
            print(f'{path}{CONSUMED}: not deleted, delete it by hand: {exc}', file=sys.stderr)
    print(f'{len(fragments)} fragment(s) added to {args.changelog}', file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
