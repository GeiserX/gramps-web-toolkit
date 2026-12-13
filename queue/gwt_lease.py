#!/usr/bin/env python3
"""gwt-lease: a small local pool of browser turns, so several research agents share one browser politely.

A site warns, an account gets flagged: the browser is one resource and every agent wants it. This hands out
at most five seats of ten minutes each, by priority: direct ancestors first, then blocked lines, then
collateral, then sweep work. When the pool is full a requester waits; a waiting request of higher priority
than the lowest seated lane marks that seat "yield", and the lane's next `check` tells it to release early.
A `pause` lock refuses every request until a set time passes (for when a site warns); resume clears it.

  gwt-lease request --lane L --priority direct [--task "..."]   exit 0 granted, 3 paused, 4 pool full
  gwt-lease check --lane L                                      exit 0 keep working, 5 yield now, 4 still waiting
  gwt-lease release --lane L
  gwt-lease pause --minutes N        refuse requests for N minutes (a longer pause is never shortened)
  gwt-lease resume
  gwt-lease status [--json]

The state lives in one JSON file: --dir, else $GWT_LEASES, else ./leases. Every command rewrites it whole
under a local flock. A seat past its ten minutes is dropped on the next command; a waiter not heard from
for five minutes is dead and dropped. Sweep work never asks anyone to yield. Standard library only.
"""
import argparse, contextlib, fcntl, json, math, os, stat, sys, tempfile, time

SEATS = 5
MAX_MINUTES = 10
WAIT_SECONDS = 150      # the retry hint a waiting lane gets
STALE_WAITER = 300      # a waiter not heard from for this long is dead
RANK = {'direct': 0, 'blocked': 1, 'collateral': 2, 'sweep': 3}


def state_path(args):
    folder = args.dir
    if not folder:
        folder = os.environ.get('GWT_LEASES', './leases')
    return os.path.join(folder, 'leases.json')


def unique_pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate lease state key')
        obj[key] = value
    return obj


def timestamp(value):
    return (type(value) is int and 0 <= value <= 2**63 - 1) or (
        type(value) is float and math.isfinite(value) and 0 <= value <= 2**63 - 1)


def validate_state(state):
    """Accept legacy optional fields, but never repair malformed saved state by overwriting it."""
    if not isinstance(state, dict) or not timestamp(state.get('pause_until', 0)):
        raise ValueError('invalid lease state')
    seats, waiters = state.get('seats', {}), state.get('waiters', {})
    if not isinstance(seats, dict) or not isinstance(waiters, dict) or len(seats) > SEATS or seats.keys() & waiters.keys():
        raise ValueError('invalid lease state pool')
    for entries, seat in ((seats, True), (waiters, False)):
        for lane, row in entries.items():
            if not isinstance(lane, str) or not lane.strip() or not isinstance(row, dict):
                raise ValueError('invalid lease entry')
            prio = row.get('priority')
            at = row.get('at')
            if not isinstance(prio, str) or prio not in RANK or not timestamp(at) or not isinstance(row.get('task'), str):
                raise ValueError('invalid lease entry')
            if seat:
                until, owner = row.get('until'), row.get('yield_for')
                if not timestamp(until) or until <= at or type(row.get('yield')) is not bool:
                    raise ValueError('invalid leased seat')
                if 'yield_for' in row and (not isinstance(owner, str) or not owner.strip() or not row['yield']):
                    raise ValueError('invalid yield reservation')
            else:
                since = row.get('since', at)
                if not timestamp(since):
                    raise ValueError('invalid waiting lease')


@contextlib.contextmanager
def private_file(path, flags):
    """Open an owned regular file without following links, then restrict legacy modes."""
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, mode=0o600)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.geteuid():
            raise ValueError('invalid lease state file')
        if stat.S_IMODE(st.st_mode) != 0o600:
            os.fchmod(fd, 0o600)
        yield fd
    finally:
        os.close(fd)


@contextlib.contextmanager
def locked(path):
    """Read the state, then atomically replace it with a private file under one flock."""
    folder = os.path.dirname(path) or '.'
    os.makedirs(folder, mode=0o700, exist_ok=True)
    with private_file(path + '.lock', os.O_RDWR | os.O_CREAT) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            with private_file(path, os.O_RDONLY) as fd, open(fd, encoding='utf-8', closefd=False) as f:
                state = json.load(f, object_pairs_hook=unique_pairs)
        except FileNotFoundError:
            state = {}
        validate_state(state)
        state.setdefault('seats', {})
        state.setdefault('waiters', {})
        state.setdefault('pause_until', 0)
        for waiter in state['waiters'].values():
            waiter.setdefault('since', waiter['at'])
        yield state
        validate_state(state)  # validate the result before replacing the file
        fd, tmp = tempfile.mkstemp(dir=folder, prefix='.leases-', suffix='.tmp')
        try:
            with open(fd, 'w', encoding='utf-8') as f:
                os.fchmod(f.fileno(), 0o600)
                json.dump(state, f, indent=1)
            os.replace(tmp, path)
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp)


def reconcile_yields(state, now):
    """Keep one yield reservation per higher-priority waiter; drop reservations whose waiter left or expired."""
    waiters = state['waiters']
    seats = state['seats']
    if len(seats) < SEATS or paused(state, now):
        for seat in seats.values():
            seat['yield'] = False
            seat.pop('yield_for', None)
        return
    reserved_by = set()
    for seat in seats.values():
        owner = seat.get('yield_for')
        if seat.get('yield') and (not owner or owner not in waiters
                                  or owner in reserved_by or RANK[waiters[owner]['priority']] >= RANK[seat['priority']]):
            seat['yield'] = False
            seat.pop('yield_for', None)
        elif owner:
            reserved_by.add(owner)
    order = sorted(waiters.items(), key=lambda item: (RANK[item[1]['priority']], item[1].get('since', item[1]['at'])))
    for lane, waiter in order:
        if lane in reserved_by:
            continue
        open_seats = [item for item in seats.items() if not item[1]['yield']]
        if not open_seats:
            break
        lowest = min(open_seats, key=lambda item: (-RANK[item[1]['priority']], item[1]['at']))
        if RANK[waiter['priority']] < RANK[lowest[1]['priority']]:
            lowest[1]['yield'] = True
            lowest[1]['yield_for'] = lane
            reserved_by.add(lane)


def expire(state, now):
    """Drop the seats past their turn and the waiters not heard from."""
    state['seats'] = {lane: s for lane, s in state['seats'].items() if s['until'] > now}
    state['waiters'] = {lane: w for lane, w in state['waiters'].items() if now - w['at'] < STALE_WAITER}
    reconcile_yields(state, now)


def paused(state, now):
    return state['pause_until'] > now


def grant(state, lane, priority, task, now):
    state['waiters'].pop(lane, None)
    state['seats'][lane] = {'priority': priority, 'task': task or '', 'at': now,
                            'until': now + MAX_MINUTES * 60, 'yield': False}
    reconcile_yields(state, now)


def outranked(state, lane, priority, since):
    """Is another live waiter ahead of this one: a strictly better rank, or the same rank and waiting longer?"""
    mine = (RANK[priority], since)
    return any((RANK[w['priority']], w.get('since', w['at'])) < mine
               for other, w in state['waiters'].items() if other != lane)


def arrival(state, lane, now):
    """A waiter's place in line: kept across its polls, and behind every waiter already queued even when the
    clock stepped back, so a backward step never reorders the line."""
    queued = state['waiters'].get(lane)
    if queued:
        return queued['since']
    latest = max((w['since'] for w in state['waiters'].values()), default=None)
    return now if latest is None or now > latest else math.nextafter(latest, math.inf)


def decide(state, lane, priority, task, now):
    """The request decision: 0 granted, 3 paused, 4 wait (pool full, or a waiter ahead is served first)."""
    if paused(state, now):
        if lane in state['waiters']:
            waiter = state['waiters'][lane]
            waiter['at'] = now
        return 3
    if lane in state['seats']:
        return 0
    since = arrival(state, lane, now)
    if len(state['seats']) < SEATS and not outranked(state, lane, priority, since):
        grant(state, lane, priority, task, now)
        return 0
    state['waiters'][lane] = {'priority': priority, 'task': task or '', 'at': now, 'since': since}
    reconcile_yields(state, now)
    return 4


def cmd_request(args, now=None):
    with locked(state_path(args)) as state:
        now = time.time() if now is None else now
        expire(state, now)
        code = decide(state, args.lane, args.priority, args.task, now)
        hint = {'decision': {0: 'granted', 3: 'paused', 4: 'wait'}[code], 'retry_after': WAIT_SECONDS}
    return emit(args, code, hint)


def cmd_check(args, now=None):
    with locked(state_path(args)) as state:
        now = time.time() if now is None else now
        expire(state, now)
        seat = state['seats'].get(args.lane)
        if seat:
            code = 5 if seat['yield'] else 0
            hint = {'decision': 'yield' if code else 'keep', 'until': seat['until']}
        elif args.lane in state['waiters']:
            waiter = state['waiters'][args.lane]
            code = decide(state, args.lane, waiter['priority'], waiter['task'], now)
            hint = {'decision': {0: 'granted', 3: 'paused', 4: 'wait'}[code], 'retry_after': WAIT_SECONDS}
        else:
            code, hint = 4, {'decision': 'none', 'retry_after': WAIT_SECONDS}
    return emit(args, code, hint)


def cmd_release(args, now=None):
    with locked(state_path(args)) as state:
        now = time.time() if now is None else now
        expire(state, now)
        state['seats'].pop(args.lane, None)
        state['waiters'].pop(args.lane, None)
        reconcile_yields(state, now)
    return emit(args, 0, {'decision': 'released'})


def cmd_pause(args, now=None):
    with locked(state_path(args)) as state:
        now = time.time() if now is None else now
        state['pause_until'] = max(state['pause_until'], now + args.minutes * 60)
        expire(state, now)
        until = state['pause_until']
    return emit(args, 0, {'decision': 'paused', 'until': until})


def cmd_resume(args, now=None):
    with locked(state_path(args)) as state:
        now = time.time() if now is None else now
        state['pause_until'] = 0
        expire(state, now)
    return emit(args, 0, {'decision': 'resumed'})


def cmd_status(args, now=None):
    with locked(state_path(args)) as state:
        now = time.time() if now is None else now
        expire(state, now)
        seats = state['seats']
        out = {'paused_until': state['pause_until'] if paused(state, now) else 0,
               'seats': [{'lane': lane, 'priority': s['priority'], 'left': int(s['until'] - now),
                          'yield': s['yield']} for lane, s in sorted(seats.items())],
               'waiters': [{'lane': lane, 'priority': w['priority'], 'waiting': int(now - w.get('since', w['at']))}
                           for lane, w in sorted(state['waiters'].items())]}
    if args.json:
        print(json.dumps(out, indent=1))
    else:
        print(f"seats {len(out['seats'])}/{SEATS} waiters {len(out['waiters'])}"
              + (' PAUSED' if out['paused_until'] else ''))
        for s in out['seats']:
            print(f"  seat {s['lane']} {s['priority']} {s['left']}s left" + (' YIELD' if s['yield'] else ''))
        for w in out['waiters']:
            print(f"  wait {w['lane']} {w['priority']} {w['waiting']}s")
    return 0


def emit(args, code, hint):
    if getattr(args, 'json', False):
        print(json.dumps(dict(code=code, **hint)))
    elif code != 0 or 'decision' in hint:
        print(f"{hint['decision']}" + (f" (retry in {hint['retry_after']}s)" if code == 4 else ''))
    return code


def main(argv=None):
    p = argparse.ArgumentParser(prog='gwt-lease', description=__doc__.splitlines()[0])
    p.add_argument('--dir', help='state directory (default: $GWT_LEASES or ./leases)')
    sub = p.add_subparsers(dest='cmd', required=True)
    for name in ('request', 'check', 'release', 'status'):
        c = sub.add_parser(name)
        if name != 'status':
            c.add_argument('--lane', required=True)
        if name == 'request':
            c.add_argument('--priority', required=True,
                           help='direct, blocked, collateral or sweep')
            c.add_argument('--task', default='')
        c.add_argument('--json', action='store_true')
    c = sub.add_parser('pause')
    c.add_argument('--minutes', type=int, required=True)
    c.add_argument('--json', action='store_true')
    sub.add_parser('resume').add_argument('--json', action='store_true')
    args = p.parse_args(argv)
    if getattr(args, 'priority', None) is not None and args.priority not in RANK:
        p.error(f"--priority must be one of: {', '.join(RANK)}")
    if getattr(args, 'minutes', 1) < 1:
        p.error('--minutes must be at least 1')
    commands = {'request': cmd_request, 'check': cmd_check, 'release': cmd_release, 'pause': cmd_pause,
                'resume': cmd_resume, 'status': cmd_status}
    try:
        return commands[args.cmd](args)
    except (ValueError, RecursionError):
        print('gwt-lease: invalid lease state', file=sys.stderr)
        return 2
    except OSError:
        print('gwt-lease: cannot access lease state', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
