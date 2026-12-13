#!/usr/bin/env python3
"""gwt-sweep: walk a register image by image in small batches, with a checkpoint and a pause lock.

For a sweep of a whole book (every image, in order) the agent that opens the images asks this tool for the next
batch, reads it, then marks it done. Nothing is fetched here: it is only a local state file, so a stopped sweep
resumes where it was and a warning from the site stops every batch until the pause ends.

  gwt-sweep start  --book B --total N [--first 1]      begin a book (images first..N)
  gwt-sweep next   --book B [--size 10]                the next batch of images not yet done (refused while paused)
  gwt-sweep done   --book B --images 1-10,14           mark images as read
  gwt-sweep pause  --hours H --reason "..."            lock: no batch is given until the time passes
  gwt-sweep resume                                     lift the lock now
  gwt-sweep status [--book B]                          progress per book and the lock

The state is a JSON file: --state, else $GWT_SWEEP, else ./barrido.json. Each command holds a lock on a file next to
it (barrido.json.lock) from reading the state to writing it, so two commands at once never undo each other.
Standard library only.
"""
import argparse, datetime, json, os, tempfile

from gwt_books import lock

DEFAULT_SIZE = 10


def now():
    return datetime.datetime.now().replace(microsecond=0)


def state_path(args):
    return args.state or os.environ.get('GWT_SWEEP') or 'barrido.json'


def load(path):
    if not os.path.exists(path):
        return {'books': {}, 'pause': None}
    try:
        with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            state = json.load(fh)
    except (OSError, ValueError):
        state = None
    if not isinstance(state, dict) or not isinstance(state.get('books'), dict):
        raise SystemExit(f'{path} is not a sweep state file (unreadable or corrupt JSON): fix it or move it away')
    return state


def save(path, state):
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=folder)
    with os.fdopen(fd, 'w', encoding='utf-8') as fh:
        json.dump(state, fh, indent=1, sort_keys=True)
    os.replace(tmp, path)


def parse_images(text, first, last):
    """'1-10,14' as a sorted list of image numbers between first and last; anything else stops before any range
    is expanded, so a huge range costs nothing."""
    out = set()
    for part in (text or '').split(','):
        lo, dash, hi = part.strip().partition('-')
        hi = hi if dash else lo
        if not (lo.isdigit() and hi.isdigit()) or int(hi) < int(lo) or int(lo) < 1:
            raise SystemExit(f'bad images {text!r}: use 1-10,14')
        if int(lo) < first or int(hi) > last:
            raise SystemExit(f'images outside the book ({first}-{last}): {part.strip()}')
        out.update(range(int(lo), int(hi) + 1))
    return sorted(out)


def paused_until(state, at):
    """The end of the pause if it is still on at that time, else None."""
    p = state.get('pause')
    if p and datetime.datetime.fromisoformat(p['until']) > at:
        return p
    return None


def pending(book):
    done = set(book['done'])
    return [n for n in range(book['first'], book['total'] + 1) if n not in done]


def get_book(state, name):
    if name not in state['books']:
        raise SystemExit(f'book {name!r} not started: gwt-sweep start --book {name} --total N')
    return state['books'][name]


def cmd_start(state, args, _at):
    if args.total < args.first or args.first < 1:
        raise SystemExit('--total must be at least --first, and --first at least 1')
    old = state['books'].get(args.book)
    done = [n for n in old['done'] if args.first <= n <= args.total] if old else []
    state['books'][args.book] = {'first': args.first, 'total': args.total, 'done': done}
    return f'{args.book}: images {args.first}-{args.total}, {len(done)} already done'


def cmd_next(state, args, at):
    p = paused_until(state, at)
    if p:
        raise SystemExit(f"PAUSED until {p['until']} ({p['reason']}): no batch given")
    if args.size < 1:
        raise SystemExit('--size must be at least 1')
    todo = pending(get_book(state, args.book))
    if not todo:
        return f'{args.book}: sweep finished'
    return f'{args.book}: next batch {",".join(map(str, todo[:args.size]))} ({len(todo)} left)'


def cmd_done(state, args, _at):
    book = get_book(state, args.book)
    nums = parse_images(args.images, book['first'], book['total'])
    book['done'] = sorted(set(book['done']).union(nums))
    return f'{args.book}: {len(book["done"])} done, {len(pending(book))} left'


def cmd_pause(state, args, at):
    if args.hours <= 0:
        raise SystemExit('--hours must be above 0')
    until = at + datetime.timedelta(hours=args.hours)
    current = paused_until(state, at)
    if current and datetime.datetime.fromisoformat(current['until']) >= until:
        return f"pause kept: until {current['until']} ({current['reason']}), later than the new one"
    state['pause'] = {'until': until.isoformat(), 'reason': args.reason}
    return f'paused until {until.isoformat()}: {args.reason}'


def cmd_resume(state, _args, _at):
    state['pause'] = None
    return 'pause lifted'


def cmd_status(state, args, at):
    lines = []
    p = paused_until(state, at)
    lines.append(f"PAUSED until {p['until']}: {p['reason']}" if p else 'not paused')
    for name in sorted(state['books']):
        if args.book in (None, name):
            b = state['books'][name]
            lines.append(f'{name}: {len(b["done"])} of {b["total"] - b["first"] + 1} done')
    return '\n'.join(lines)


COMMANDS = {'start': cmd_start, 'next': cmd_next, 'done': cmd_done, 'pause': cmd_pause,
            'resume': cmd_resume, 'status': cmd_status}
CHANGES = ('start', 'done', 'pause', 'resume')


def build_parser():
    ap = argparse.ArgumentParser(prog='gwt-sweep', description=__doc__.split('\n')[0])
    ap.add_argument('--state')
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in COMMANDS:
        p = sub.add_parser(name)
        if name not in ('pause', 'resume'):
            p.add_argument('--book', required=name != 'status')
        if name == 'start':
            p.add_argument('--total', type=int, required=True)
            p.add_argument('--first', type=int, default=1)
        if name == 'next':
            p.add_argument('--size', type=int, default=DEFAULT_SIZE)
        if name == 'done':
            p.add_argument('--images', required=True)
        if name == 'pause':
            p.add_argument('--hours', type=float, required=True)
            p.add_argument('--reason', required=True)
    return ap


def main(argv=None, at=None):
    args = build_parser().parse_args(argv)
    path = state_path(args)
    with open(path + '.lock', 'a', encoding='utf-8') as held:  # save() replaces the state file, so lock a stable one
        lock(held)
        state = load(path)
        print(COMMANDS[args.cmd](state, args, at or now()))
        if args.cmd in CHANGES:
            save(path, state)


if __name__ == '__main__':
    main()
