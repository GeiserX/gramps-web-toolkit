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
import argparse, contextlib, fcntl, json, os, sys, time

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


@contextlib.contextmanager
def locked(path):
    """Read the state, then write it back, under one flock."""
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path + '.lock', 'w', encoding='utf-8') as lock:  # skipcq: PTC-W6004 - a command line tool writes where its user says
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            with open(path, encoding='utf-8') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
                state = json.load(f)
        except FileNotFoundError:
            state = {}
        if not isinstance(state, dict):
            raise ValueError('lease state must be a JSON object')
        state.setdefault('seats', {})
        state.setdefault('waiters', {})
        state.setdefault('pause_until', 0)
        yield state
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:  # skipcq: PTC-W6004 - a command line tool writes where its user says
            json.dump(state, f, indent=1)
        os.replace(tmp, path)


def reconcile_yields(state):
    """Keep one yield reservation per higher-priority waiter; drop reservations whose waiter left or expired."""
    waiters = state['waiters']
    seats = state['seats']
    for seat in seats.values():
        owner = seat.get('yield_for')
        if seat.get('yield') and (not owner or owner not in waiters
                                  or RANK[waiters[owner]['priority']] >= RANK[seat['priority']]):
            seat['yield'] = False
            seat.pop('yield_for', None)
    if len(seats) < SEATS:
        return
    reserved_by = {s['yield_for'] for s in seats.values() if s.get('yield') and s.get('yield_for')}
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
    reconcile_yields(state)


def paused(state, now):
    return state['pause_until'] > now


def grant(state, lane, priority, task, now):
    state['waiters'].pop(lane, None)
    state['seats'][lane] = {'priority': priority, 'task': task or '', 'at': now,
                            'until': now + MAX_MINUTES * 60, 'yield': False}
    reconcile_yields(state)


def outranked(state, lane, priority, since):
    """Is another live waiter ahead of this one: a strictly better rank, or the same rank and waiting longer?"""
    mine = (RANK[priority], since)
    return any((RANK[w['priority']], w.get('since', w['at'])) < mine
               for other, w in state['waiters'].items() if other != lane)


def decide(state, lane, priority, task, now):
    """The request decision: 0 granted, 3 paused, 4 wait (pool full, or a waiter ahead is served first)."""
    if paused(state, now):
        if lane in state['waiters']:
            state['waiters'][lane]['at'] = now
        return 3
    if lane in state['seats']:
        return 0
    since = state['waiters'].get(lane, {}).get('since', now)
    if len(state['seats']) < SEATS and not outranked(state, lane, priority, since):
        grant(state, lane, priority, task, now)
        return 0
    state['waiters'][lane] = {'priority': priority, 'task': task or '', 'at': now, 'since': since}
    reconcile_yields(state)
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
        reconcile_yields(state)
    return emit(args, 0, {'decision': 'released'})


def cmd_pause(args, now=None):
    with locked(state_path(args)) as state:
        now = time.time() if now is None else now
        state['pause_until'] = max(state['pause_until'], now + args.minutes * 60)
        until = state['pause_until']
    return emit(args, 0, {'decision': 'paused', 'until': until})


def cmd_resume(args, _now=None):
    with locked(state_path(args)) as state:
        state['pause_until'] = 0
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
    except (OSError, ValueError) as e:
        print(f'gwt-lease: cannot read state: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
