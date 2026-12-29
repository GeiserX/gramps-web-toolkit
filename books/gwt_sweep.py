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
  gwt-sweep relevo --book B [--log F] [--target D]     what the next reader needs: the last view read, what is
                                                       still missing, what not to read again

The state is a JSON file: --state, else $GWT_SWEEP, else ./barrido.json. Standard library only.
"""
import argparse, datetime, json, os, re, sys, tempfile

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


def parse_images(text):
    """'1-10,14' as a sorted list of image numbers; anything else stops."""
    out = set()
    for part in (text or '').split(','):
        lo, dash, hi = part.strip().partition('-')
        hi = hi if dash else lo
        if not (lo.isdigit() and hi.isdigit()) or int(hi) < int(lo) or int(lo) < 1:
            raise SystemExit(f'bad images {text!r}: use 1-10,14')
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


def cmd_portada(state, args, at):
    """Record the book's title page: the parish and the years as the page itself says them. The label on the
    catalogue card is not the book: only what the page says keeps a sweep from being aimed at the wrong register."""
    place = (args.place or '').strip()
    if not place or any(c in place for c in '\t\r\n'):
        raise SystemExit('--place needs the parish the title page names, on one line')
    if not (3 <= len(str(args.from_year)) <= 4 and 3 <= len(str(args.to_year)) <= 4):
        raise SystemExit('--from and --to are the years the title page covers')
    if args.from_year > args.to_year:
        raise SystemExit('--from cannot be after --to')
    book = state['books'].setdefault(args.book, {'first': 1, 'total': 0, 'done': []})
    book['portada'] = {'place': place, 'from': args.from_year, 'to': args.to_year,
                       'read_by': args.read_by, 'at': at.isoformat() if hasattr(at, 'isoformat') else at}
    return f'{args.book}: title page read, {place} {args.from_year}-{args.to_year}'


def cmd_start(state, args, _at):
    if args.total < args.first or args.first < 1:
        raise SystemExit('--total must be at least --first, and --first at least 1')
    portada = (state['books'].get(args.book) or {}).get('portada')
    if not portada:
        raise SystemExit(f'{args.book}: no title page recorded: a sweep does not start on a catalogue label. Read '
                         f'the title page and record it first: gwt-sweep portada --book {args.book} --place PARISH '
                         f'--from YEAR --to YEAR')
    book = state['books'].setdefault(args.book, {})
    done = [n for n in book.get('done') or [] if args.first <= n <= args.total]
    book['first'], book['total'], book['done'] = args.first, args.total, done
    # la ficha de la portada y lo demas que el libro ya tuviera se quedan: start solo mueve el tramo y lo hecho
    return f'{args.book}: images {args.first}-{args.total}, {len(done)} already done'


def cmd_next(state, args, at):
    p = paused_until(state, at)
    if p:
        raise SystemExit(f"PAUSED until {p['until']} ({p['reason']}): no batch given")
    if args.size < 1:
        raise SystemExit('--size must be at least 1')
    book = get_book(state, args.book)
    if not book.get('total'):
        # una ficha de portada sin tramo no es un barrido acabado: no hay nada que pedir ni que dar por hecho
        return f'{args.book}: not started: gwt-sweep start --book {args.book} --total N'
    todo = pending(book)
    if not todo:
        return f'{args.book}: sweep finished'
    return f'{args.book}: next batch {",".join(map(str, todo[:args.size]))} ({len(todo)} left)'


def cmd_done(state, args, _at):
    book = get_book(state, args.book)
    nums = parse_images(args.images)
    outside = [n for n in nums if not book['first'] <= n <= book['total']]
    if outside:
        raise SystemExit(f'images outside the book: {outside}')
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


CONTROL_SCOPE = ('book', 'edition', 'batch', 'first_image', 'last_image')
CONTROL_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}')


def _control_scope(raw):
    if not isinstance(raw, dict) or type(raw.get('schema_version')) is not int or raw['schema_version'] != 1:
        raise ValueError('expected sweep control schema_version 1')
    if any(not isinstance(raw.get(key), str) or not CONTROL_ID.fullmatch(raw[key]) for key in CONTROL_SCOPE[:3]):
        raise ValueError('expected opaque book, edition and batch identifiers')
    first, last = raw.get('first_image'), raw.get('last_image')
    if type(first) is not int or type(last) is not int or not 1 <= first <= last:
        raise ValueError('invalid sweep span')
    return tuple(raw[key] for key in CONTROL_SCOPE)


def _act_in_batch(row, first, last):
    if not isinstance(row, dict):
        raise ValueError('expected act object')
    image, side, entry = (row.get(key) for key in ('image', 'side', 'entry'))
    if type(image) is not int or not first <= image <= last or side not in ('left', 'right', 'single') or type(entry) is not int or entry < 1:
        raise ValueError('expected an exact image, side and positive entry position within the batch')
    return image, side, entry


def check_controls(controls, reading):
    left, right = _control_scope(controls), _control_scope(reading)
    scope = 'control check only; not coverage or a negative finding'
    if left != right:
        return dict(schema_version=1, status='scope-mismatch', scope=scope)
    rows, observations = controls.get('controls'), reading.get('observations')
    if not isinstance(rows, list) or not isinstance(observations, list):
        raise ValueError('expected a controls list and an observations list')
    first, last = left[-2:]
    seen = {}
    for row in rows:
        key = _act_in_batch(row, first, last)
        flags = (row.get('legible'), row.get('verified_before_batch'))
        if any(type(flag) is not bool for flag in flags):
            raise ValueError('a control must attest readability and prior verification')
        if key in seen and seen[key] != flags:
            raise ValueError('conflicting attestations for one control')
        seen[key] = flags
    eligible = {key for key, (legible, earlier) in seen.items() if legible and earlier}
    observed = {_act_in_batch(row, first, last) for row in observations}
    found = len(eligible & observed)
    missed = len(eligible) - found
    status = 'review-needed' if missed else 'controls-observed' if eligible else 'no-control'
    return dict(schema_version=1, status=status, eligible=len(eligible), detected=found, omitted=missed, scope=scope)


def _sweep_json(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError('duplicate key in sweep control JSON')
        value[key] = item
    return value


def cmd_check_controls(args):
    def read(path):
        with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            return json.load(fh, object_pairs_hook=_sweep_json)
    try:
        result = check_controls(read(args.controls), read(args.observations))
    except (OSError, ValueError) as exc:
        print(f'gwt-sweep check-controls: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


def _ranges(numbers):
    """1-10,14,20-22 of a set of images: what is left, said short."""
    out, run = [], []
    for n in sorted(numbers):
        if run and n == run[-1] + 1:
            run.append(n)
            continue
        if run:
            out.append(f'{run[0]}-{run[-1]}' if len(run) > 1 else str(run[0]))
        run = [n]
    if run:
        out.append(f'{run[0]}-{run[-1]}' if len(run) > 1 else str(run[0]))
    return ','.join(out)


def cmd_relevo(state, args, at):
    """The handoff: the last view this book has read, the images still missing, the acts already read (so the next
    reader does not read them again) and, with --target, the window the search still has to look at."""
    import gwt_books as B
    book = state['books'].get(args.book)
    if book is None:
        return f'{args.book}: no sweep state for this book (gwt-sweep start --book {args.book} --total N)'
    total, first = book['total'], book['first']
    done = set(book['done'])
    missing = [n for n in range(first, total + 1) if n not in done]
    lines = [f'{args.book}: {len(done)} of {total - first + 1} views done ({first}-{total})']
    log = B.read_log(args.log or 'libros.tsv') if os.path.exists(args.log or 'libros.tsv') else {}
    marks = B.landmarks(log, args.book)
    read = [m for m in marks if m[0] in done]  # a dated view the sweep has not marked read was not read
    if not marks:
        lines.append('no view of this book has a date yet: the next reader starts at the first missing image')
    elif not read:
        lines.append('no dated view has been marked read yet: the next reader starts at the first missing image')
    else:
        image, day, acts = read[-1]
        lines.append(f'last view read: {image} ({day.isoformat()})' + (f', acts: {acts}' if acts else ''))
        lines.append('already read, do not repeat: ' + '; '.join(
            f'{m[0]} = {m[1].isoformat()}' + (f' ({m[2]})' if m[2] else '') for m in read))
    lines.append('still to read: ' + (_ranges(missing) if missing else 'nothing'))
    if args.target:
        zone = B.zone(marks, B.parse_date(args.target), total) if marks else None
        if zone is None:
            lines.append(f'no window for {args.target}: no dated view yet, or the dates are out of order')
        else:
            lo, hi, count = zone
            lines.append(f'window for {args.target}: {lo}-{hi if hi is not None else total} ({count} views between)')
    return '\n'.join(lines)


COMMANDS = {'portada': cmd_portada, 'start': cmd_start, 'next': cmd_next, 'done': cmd_done, 'pause': cmd_pause,
            'resume': cmd_resume, 'status': cmd_status, 'relevo': cmd_relevo}
CHANGES = ('portada', 'start', 'done', 'pause', 'resume')


def build_parser():
    ap = argparse.ArgumentParser(prog='gwt-sweep', description=__doc__.split('\n')[0])
    ap.add_argument('--state')
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in COMMANDS:
        p = sub.add_parser(name)
        if name not in ('pause', 'resume'):
            p.add_argument('--book', required=name != 'status')
        if name == 'portada':
            p.add_argument('--place', required=True, help='the parish the title page names')
            p.add_argument('--from', dest='from_year', type=int, required=True, help='first year on the title page')
            p.add_argument('--to', dest='to_year', type=int, required=True, help='last year on the title page')
            p.add_argument('--read-by', dest='read_by', default='', help='who read the title page')
        if name == 'relevo':
            p.add_argument('--log', help='the gwt-books log (default ./libros.tsv)')
            p.add_argument('--target', help='the date the search is after, to say which window is left')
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
    check = sub.add_parser('check-controls', help='operator-only blind control reconciliation; does not change sweep state')
    check.add_argument('--controls', required=True, metavar='JSON')
    check.add_argument('--observations', required=True, metavar='JSON')
    return ap


def main(argv=None, at=None):
    args = build_parser().parse_args(argv)
    if args.cmd == 'check-controls':
        return cmd_check_controls(args)
    path = state_path(args)
    state = load(path)
    print(COMMANDS[args.cmd](state, args, at or now()))
    if args.cmd in CHANGES:
        save(path, state)


if __name__ == '__main__':
    sys.exit(main())
