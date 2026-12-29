#!/usr/bin/env python3
"""gwt-queue: a durable work queue so parallel research agents know what to search next.

One TSV file, one row per task: who to research, what kind of task, where, with what query, at what
priority, and who claimed it. A planner (or gwt-leads) seeds the queue; every lane `claim`s its next
task, then `done` or `fail` it. Every claim carries a lease; a claim whose lease ran out (its lane died)
reopens on its own, and counts as a failed attempt.

  gwt-queue add --person KEY --label "..." --kind sweep --source SRC --query "..." --priority 100
  gwt-queue add --jsonl - [--dedupe]                     many tasks, one per JSON line, under one lock and one write
  gwt-queue claim --lane LANE [--kind K] [--source S]   exit 0 and print the task (column 17 = its token), 1 if none is due
  gwt-queue renew --id ID --token T                      push the lease out again during a long task
  gwt-queue done --id ID --token T --result hit [--evidence F]
  gwt-queue fail --id ID --token T [--note why]          back off, or park the task after --max-tries attempts
  gwt-queue release --id ID --token T [--retry-after M]  nothing ran (a gate pause, a shutdown): give the try back
  gwt-queue next [--kind K] [--source S]          when the next task becomes claimable: now, wait <iso> <s>, or empty
  gwt-queue list [--status S] [--person KEY] [--lane L] [--result R]
  gwt-queue report [--limit N]                           the open-leads report: what is due, by priority
  gwt-queue stats

The queue path comes from --queue, else $GWT_QUEUE, else ./cola.tsv. Keep the file untracked and on one
host: every command rewrites it whole under a local flock, which does not hold across clones or machines.
Standard library only.
"""
import argparse, collections, datetime, fcntl, hashlib, json, os, re, stat, sys, unicodedata, uuid

COLUMNS = ('id', 'person_key', 'person_label', 'kind', 'source', 'query', 'priority', 'status',
           'lane', 'claimed_at', 'done_at', 'result', 'evidence', 'tries', 'next_at', 'note', 'token',
           'lease_until', 'dedupe_key')
RESULTS = ('hit', 'none', 'partial', 'blocked', 'denied', 'restricted', 'paid', 'in-person', 'out-of-coverage',
           'unproven')  # same words as gwt-ledger
SEARCHED = ('hit', 'none', 'partial', 'out-of-coverage')  # results of a search that ran, as in gwt-ledger
KINDS = ('search', 'sweep', 'verify', 'followup')
STATUS = ('open', 'claimed', 'done', 'failed', 'parked')
DEFAULT_LEASE_MINUTES = 120
DEFAULT_MAX_TRIES = 5
DEFAULT_BACKOFF_MINUTES = 60
MAX_RESERVED_MINUTES = 10
MAX_RESERVED_KEYS = 8
RESERVED_CLAIM_PREFIX = 'r1.'
RESERVATION_DIGEST = re.compile(r'[0-9a-f]{64}')
RESERVATION_REQUEST_ID = re.compile(r'[0-9a-f]{32}')
RESERVATION_UNCERTAIN = 3


def normalize(text):
    """Casefold, strip accents and punctuation, collapse spaces: «Velándé, José» -> «velande jose». Letters and
    digits of every script stay (Иван -> иван, Ørsted -> ørsted); the underscore separates words."""
    text = unicodedata.normalize('NFKD', (text or '').casefold())
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[^\W_]+', text))


def key(text):
    return normalize(text).replace(' ', '-')


def clean(value):
    return ' '.join(str(value or '').replace('\t', ' ').splitlines()).strip()


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def utc_iso(when):
    return when.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_iso(value):
    """ISO instant or bare date, read as UTC when it names no zone; empty or invalid -> None."""
    if not value:
        return None
    try:
        when = datetime.datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    return when.replace(tzinfo=datetime.timezone.utc) if when.tzinfo is None else when


def as_int(value):
    """A number from the file; a hand-edited value that is not one counts as 0 instead of stopping every lane."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def parse_rows(text):
    rows = []
    first = True
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split('\t')
        if first and parts[0] == COLUMNS[0]:
            first = False
            continue  # the header: the first line that is not blank
        first = False
        if len(parts) < len(COLUMNS):
            parts += [''] * (len(COLUMNS) - len(parts))
        rows.append(dict(zip(COLUMNS, parts)))
    return rows


def read_file(path):
    try:
        with open(path, encoding='utf-8') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
            return parse_rows(f.read())
    except FileNotFoundError:
        return []


class QueueSaveRefused(ValueError):
    """An ordinary queue write would replace an unreadable or incompatible file."""


def queue_save_rows(path):
    """Read an ordinary queue once under the lock before a callback can change it."""
    try:
        with open(path, encoding='utf-8-sig') as source:
            text = source.read()
    except FileNotFoundError:
        return []
    except (OSError, UnicodeError):
        raise QueueSaveRefused('cannot read the queue for saving') from None
    header = False
    for line in text.splitlines():
        if not line.strip():
            continue
        fields = line.split('\t')
        padded = any(cell.strip() for cell in fields[len(COLUMNS):])
        if not header:
            if tuple(fields[:len(COLUMNS)]) != COLUMNS or padded:
                raise QueueSaveRefused('not the declared queue header')
            header = True
        elif padded:
            raise QueueSaveRefused('a row would lose data from more columns than the queue header')
    return parse_rows(text)


def strict_rows(text):
    lines = text.splitlines()
    if not lines or lines[0] != '\t'.join(COLUMNS):
        raise ValueError('invalid queue header')
    rows, ids = [], set()
    for line in lines[1:]:
        fields = line.split('\t')
        if len(fields) != len(COLUMNS):
            raise ValueError('invalid queue row width')
        if not re.fullmatch(r'q[1-9][0-9]*', fields[0]):
            raise ValueError('non-canonical queue task ID')
        if fields[0] in ids:
            raise ValueError('duplicate queue task ID')
        ids.add(fields[0])
        rows.append(dict(zip(COLUMNS, fields)))
    return rows


def read_seed_queue(path):
    try:
        with open(path, encoding='utf-8', newline='') as f:
            return strict_rows(f.read())
    except FileNotFoundError:
        return []


class QueueReplaceUncertain(OSError):
    """The queue replacement returned, but syncing its directory did not."""


def sync_queue_directory(path):
    fd = os.open(os.path.dirname(os.path.abspath(path)), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_rows(path, rows, *, strict=False):
    """Atomically replace the queue after writing and syncing an exclusive private temporary."""
    if strict:
        if any(row.keys() != set(COLUMNS) or any(type(value) is not str for value in row.values()) for row in rows):
            raise ValueError('queue row cannot be saved losslessly')
        body = '\t'.join(COLUMNS) + '\n' + ''.join('\t'.join(row[c] for c in COLUMNS) + '\n' for row in rows)
        if strict_rows(body) != rows:
            raise ValueError('queue row cannot be saved losslessly')
    directory = os.path.dirname(os.path.abspath(path))
    try:
        previous_mode = stat.S_IMODE(os.stat(path).st_mode)
    except FileNotFoundError:
        previous_mode = None
    tmp = os.path.join(directory, f'.gwt-queue-{uuid.uuid4().hex}.tmp')
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666 if previous_mode is None else 0o600)
    try:
        with open(fd, 'w', encoding='utf-8', newline='') as f:
            if strict:
                f.write(body)
            else:
                f.write('\t'.join(COLUMNS) + '\n')
                for r in rows:
                    f.write('\t'.join(clean(r.get(c)) for c in COLUMNS) + '\n')
            f.flush()
            if previous_mode is not None:
                os.fchmod(f.fileno(), previous_mode)
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    try:
        sync_queue_directory(path)
    except OSError as error:
        raise QueueReplaceUncertain() from error


def check_seed_files(path, source):
    """Refuse to replace the seed input through the same path or an alias."""
    try:
        if os.path.samefile(path, source):
            raise ValueError('overlapping seed input and queue')
    except FileNotFoundError:
        return


def with_queue(path, fn, write=True, *, seed_source=None, reconcile=None):
    """Run fn(rows) under an exclusive lock on <queue>.lock (a file that is never replaced, so the lock
    survives the atomic rename) and save the rows; fn returns (rows, exit_code).
    An ordinary callback may return (None, status) to certify it did not change the queue.
    A refused command (exit 2) leaves the queue file unchanged or absent. The
    parent directory and sidecar lock may still be created to coordinate access."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path + '.lock', 'a', encoding='utf-8') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            if seed_source is not None:
                check_seed_files(path, seed_source)
                before = read_seed_queue(path)
                rows, code = fn([r.copy() for r in before])
                if write and code != 2 and rows != before:
                    try:
                        write_rows(path, rows, strict=True)
                    except QueueReplaceUncertain:
                        if reconcile is None:
                            raise
                        if not reconcile(path, rows):
                            return RESERVATION_UNCERTAIN
            else:
                rows, code = fn(queue_save_rows(path) if write else read_file(path))
                if write and code != 2:
                    if rows is not None:
                        write_rows(path, rows)
            return code
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def top_id(rows):
    """The highest N of the qN ids in use, 0 when there are none."""
    top = 0
    for r in rows:
        if r['id'].startswith('q') and r['id'][1:].isdigit():
            top = max(top, int(r['id'][1:]))
    return top


def new_id(rows):
    """q1, q2, ... one above the highest number in use, so a human can say 'claim q7' in a brief."""
    return f'q{top_id(rows) + 1}'


def lease_end(r):
    """When the claim on r runs out: its own lease_until, else claimed_at plus the default lease."""
    until = parse_iso(r['lease_until'])
    if until or r.get('token', '').startswith(RESERVED_CLAIM_PREFIX):
        return until
    claimed = parse_iso(r['claimed_at'])
    return claimed + datetime.timedelta(minutes=DEFAULT_LEASE_MINUTES) if claimed else None


def reopen_stale(rows, max_tries):
    """Claims past their own lease go back to open: their lane died without done/fail/release. The dead
    attempt keeps its try, so a task that kills every lane that takes it parks as failed after max_tries."""
    now = datetime.datetime.now(datetime.timezone.utc)
    n = 0
    for r in rows:
        if r['status'] == 'claimed':
            end = lease_end(r)
            if end and now > end:
                r['status'] = 'failed' if as_int(r['tries']) >= max_tries else 'open'
                r['lane'], r['claimed_at'], r['token'], r['lease_until'] = '', '', '', ''
                n += 1
    return n


def print_row(r):
    sys.stdout.write('\t'.join(clean(r.get(c)) for c in COLUMNS) + '\n')


def claimable(r, now, kind=None, source=None):
    if r['status'] != 'open':
        return False
    due = parse_iso(r['next_at'])
    if due and due > now:
        return False
    if kind and r['kind'] != kind:
        return False
    if source and key(source) != key(r['source']):
        return False
    return True


def matches(r, kind=None, source=None):
    """Whether r is of the kind and source a lane asked for, whatever its status or due time."""
    if kind and r['kind'] != kind:
        return False
    if source and key(source) != key(r['source']):
        return False
    return True


def by_priority(r):
    """Higher priority first, then the older task (q2 before q10); a negative priority never beats zero."""
    m = re.fullmatch(r'q(\d+)', r['id'])
    return (-as_int(r['priority']), 0 if m else 1, int(m.group(1)) if m else 0, r['id'])


def owned(rows, task_id, token, action):
    """The row if it is claimed and `token` is the one its current claim was given; else (None, message).
    A lane whose claim went stale and was handed to another lane holds a dead token and is refused."""
    r = find_row(rows, task_id)
    if r is None:
        return None, f'no task {task_id}'
    if r['status'] != 'claimed':
        return None, f"{task_id} is {r['status']}, not claimed: cannot {action}"
    if not token or r['token'] != token:
        return None, f'{task_id} is held under another claim (stale or wrong token): cannot {action}'
    if token.startswith(RESERVED_CLAIM_PREFIX):
        end = parse_iso(r['lease_until'])
        if end is None or end <= ready_pair_clock():
            return None, f'{task_id} reservation expired: cannot {action}'
    return r, ''


def find_row(rows, task_id):
    for r in rows:
        if r['id'] == task_id:
            return r
    return None


def iso_or_empty(value):
    """An --next-at value as a UTC instant; a value that does not parse is an error, never 'now'."""
    if value is not None and not isinstance(value, str):
        raise argparse.ArgumentTypeError(f'not an ISO date or instant: {value!r}')
    if not (value or '').strip():
        return ''
    when = parse_iso(value)
    if when is None:
        raise argparse.ArgumentTypeError(f'not an ISO date or instant: {value!r}')
    return utc_iso(when)


def at_least_one(value):
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError(f'must be 1 or more, not {n}')
    return n


def nonnegative_report_limit(value):
    n = int(value)
    if n < 0:
        raise argparse.ArgumentTypeError(f'must be a non-negative integer, not {n}')
    return n


def priority_value(priority):
    """The priority of a new row, parsed as `--priority` (argparse type=int) parses it. JSON adds floats and
    bools, which int() would truncate or coerce (2.9 to 2, true to 1), so those are refused."""
    if priority is None:
        return ''
    if isinstance(priority, bool):
        raise ValueError(f'priority must be an integer, not {priority!r}')
    if isinstance(priority, float):
        raise ValueError(f'priority must be an integer, not {priority!r}')
    return str(int(priority))




def new_row(rows, person, label='', kind='search', source='', query='', priority=None, note='', next_at='',
            dedupe_key='', task_id=None):
    """A new open row. Its id is a placeholder until add_rows appends it; task_id skips scanning rows for it."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}, not {kind!r}")
    return {'id': new_id(rows) if task_id is None else task_id, 'person_key': key(person),
            'person_label': clean(label), 'kind': kind,
            'source': key(source), 'query': normalize(query),
            'priority': priority_value(priority), 'status': 'open',
            'lane': '', 'claimed_at': '', 'done_at': '', 'result': '', 'evidence': '', 'tries': '0',
            'next_at': iso_or_empty(next_at), 'note': clean(note), 'token': '', 'lease_until': '',
            'dedupe_key': clean(dedupe_key)}


def add_rows(rows, wanted, dedupe, retry_failed, *, keep_existing=False):  # skipcq: PY-R1000 - pre-existing complexity, not this change's
    """Append each wanted row unless dedupe finds it already queued. A hit on an open row refreshes its label,
    query, note and priority unless keep_existing, so a re-seed normally carries the latest gaps. Returns the rows
    to print, one per wanted row.

    With dedupe, a row matches the first existing row that stands for the same task: on its dedupe_key when
    either side has one, else on person + kind + source + query. A done row matches when its search ran (result
    hit, none or partial); a done row that was blocked or denied does not stop a re-seed. Failed rows match too
    unless retry_failed. The rows that can match are indexed once, so a batch costs one pass over the queue,
    not one pass per wanted row."""
    by_key, by_task, by_review_query = {}, {}, {}

    def review_key(r):
        return r['person_key'], r['kind'], r['source'], normalize(r['query'])

    def index(r):
        if r['dedupe_key']:
            by_key.setdefault(r['dedupe_key'], r)
        else:
            by_task.setdefault((r['person_key'], r['kind'], r['source']), []).append(r)
        if keep_existing and r['query']:
            by_review_query.setdefault(review_key(r), r)

    if dedupe:
        statuses = ('open', 'claimed', 'done') if retry_failed else ('open', 'claimed', 'done', 'failed')
        for r in rows:
            if (r['status'] in statuses or r['status'] == 'parked') and (r['status'] != 'done' or r['result'] in SEARCHED):
                index(r)
    top = None
    shown = []
    for row in wanted:
        hit = None
        if dedupe and row['dedupe_key']:
            hit = by_key.get(row['dedupe_key'])
        elif dedupe:
            # The query is compared at lookup time, as stored now: an open hit's query can change below.
            hit = next((r for r in by_task.get((row['person_key'], row['kind'], row['source']), ())
                        if normalize(r['query']) == row['query']), None)
        if hit is None and keep_existing:
            # An older grouped Leads task may already own this gap. Do not inspect or replace its note.
            group = ':'.join((row['person_key'], row['kind'], row['source']))
            if row['dedupe_key'].startswith(group + ':'):
                hit = by_key.get(group)
            if hit is None and row['query']:
                hit = by_review_query.get(review_key(row))
        if hit is None:
            top = top_id(rows) if top is None else top
            top += 1
            row['id'] = f'q{top}'
            row['priority'] = row['priority'] or '0'
            rows.append(row)
            shown.append(row)
            if dedupe:
                index(row)
            continue
        if hit['status'] == 'open' and not keep_existing:
            for col in ('person_label', 'query', 'priority', 'note'):
                if row[col]:
                    hit[col] = row[col]
        shown.append(hit)
    return shown


def read_jsonl(stream, rows):
    """Rows from JSON lines: {"person", "label", "kind", "source", "query", "priority", "note", "next_at",
    "dedupe_key"}; only person is required. A bad line stops the whole batch before anything is written."""
    out, task_id = [], None
    for n, line in enumerate(stream, 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
            if not isinstance(obj, dict) or not str(obj.get('person') or '').strip():
                raise ValueError('needs an object with a "person"')
            out.append(new_row(rows, obj['person'], obj.get('label', ''), obj.get('kind', 'search'),
                               obj.get('source', ''), obj.get('query', ''), obj.get('priority'),
                               obj.get('note', ''), obj.get('next_at', ''), obj.get('dedupe_key', ''),
                               task_id))
            task_id = out[-1]['id']  # every row of a batch gets the same placeholder id
        except (ValueError, TypeError, argparse.ArgumentTypeError) as e:
            raise ValueError(f'line {n}: {e}')
    return out


def person_name(p):
    n = p.get('primary_name') or {}
    sur = (n.get('surname_list') or [{}])[0].get('surname', '')
    return clean(f"{n.get('first_name', '')} {sur}")


def frontier(dump, root, max_gen=12, this_year=None, dead_from_gen=None):  # skipcq: PY-R1000 - pre-existing complexity, not this change's
    """Tasks to extend a tree upward, from a gwt-check dump: every ancestor of the root person (Gramps ID) with no
    parents in the tree, nearest generation first. Only people shown to be dead (a death event, or born over 100
    years ago): nothing is sought outside about someone who may be alive. dead_from_gen, when given, also takes
    every ancestor from that generation up as dead (the owner's call, never the default). Returns dicts for read_jsonl."""
    this_year = this_year or datetime.date.today().year
    objs = dump['objects'] if 'objects' in dump else dump
    people = {p['handle']: p for p in objs['people']}
    fams = {f['handle']: f for f in objs['families']}
    events = {e['handle']: e for e in objs['events']}
    places = {x['handle']: x for x in objs.get('places', [])}
    start = [p for p in people.values() if p.get('gramps_id') == root]
    if not start:
        raise ValueError(f'no person {root} in the dump')

    def parents(p):
        for fh in p.get('parent_family_list') or []:
            f = fams.get(fh) or {}
            return [people[h] for h in (f.get('father_handle'), f.get('mother_handle')) if h in people]
        return []

    def facts(p):
        out = {}
        for r in p.get('event_ref_list') or []:
            e = events.get(r.get('ref'))
            if not e or e.get('type') not in ('Birth', 'Death', 'Baptism', 'Marriage'):
                continue
            val = (e.get('date') or {}).get('dateval') or []
            year = val[2] if len(val) > 2 and val[2] else None
            pl = places.get(e.get('place'))
            name = ((pl or {}).get('name') or {}).get('value', '')
            out.setdefault(e['type'], (year, name))
        return out

    seen, level, tasks = {start[0]['handle']}, start, []
    for gen in range(1, max_gen + 1):
        nxt = []
        for child in level:
            for par in parents(child):
                if par['handle'] in seen:
                    continue
                seen.add(par['handle'])
                nxt.append(par)
        for p in nxt:
            if parents(p):
                continue
            f = facts(p)
            born = (f.get('Birth') or f.get('Baptism') or (None, ''))
            dead = 'Death' in f or (born[0] is not None and this_year - born[0] > 100) \
                or (dead_from_gen is not None and gen >= dead_from_gen)
            if not dead:
                continue
            place = born[1] or (f.get('Death') or (None, ''))[1]
            year = born[0] or (f.get('Death') or (None, ''))[0]
            gaps = [w for w, ev in (('nacimiento', 'Birth'), ('matrimonio', 'Marriage'), ('defuncion', 'Death')) if ev not in f]
            what = 'acta de matrimonio y de nacimiento' if 'Birth' not in f and 'Baptism' not in f else 'acta de matrimonio de los padres'
            tasks.append({'person': p['gramps_id'], 'label': person_name(p), 'kind': 'search', 'source': place,
                          'query': ' '.join(x for x in (person_name(p), str(year or ''), place) if x),
                          'priority': max(1, 100 - 5 * gen),
                          'note': f"gen {gen}, sin padres en el arbol; buscar {what}. Falta: {', '.join(gaps) or 'nada'}",
                          'dedupe_key': f"{p['gramps_id']}:frontier:"})
        level = nxt
        if not level:
            break
    return tasks


def book_key(book, pending):
    """Separate exact book identity from the current sorted set of outstanding images."""
    identity = hashlib.sha256(book.encode('utf-8')).hexdigest()
    images = hashlib.sha256(','.join(map(str, pending)).encode('ascii')).hexdigest()
    return f'book-v2:{identity}:{images}'


def seed_book_rows(rows, wanted, empty_books=(), max_tries=DEFAULT_MAX_TRIES):
    live, completed, parked, failed = collections.defaultdict(list), {}, {}, {}
    empty_keys = {book_key(book, ()).rpartition(':')[0] for book in empty_books}
    wanted = list(wanted)
    affected = empty_keys | {row['dedupe_key'].rpartition(':')[0] for _, row in wanted}
    shown, remaining = [], []
    for row in rows:
        dedupe = row['dedupe_key']
        if dedupe.startswith('book-v2:'):
            key = dedupe.rpartition(':')[0]
        elif dedupe.startswith('book:'):
            key = book_key(dedupe[5:], ()).rpartition(':')[0]
        else:
            continue
        if key in affected and row['status'] == 'claimed':
            reopen_stale([row], max_tries)
        if row['status'] == 'done' and row['result'] in SEARCHED:
            completed.setdefault(dedupe, row)
        elif row['status'] == 'parked':
            parked.setdefault(dedupe, row)
        elif row['status'] == 'failed':
            failed.setdefault(dedupe, row)
        elif row['status'] in ('open', 'claimed'):
            live[key].append(row)

    for key in affected:
        if sum(row['status'] == 'claimed' for row in live[key]) > 1:
            raise ValueError('multiple active book claims')

    def park_open(matches, keep=None):
        for item in matches:
            if item is not keep and item['status'] == 'open':
                item['status'] = 'parked'
                shown.append(item)

    for key in empty_keys:
        park_open(live[key])
    for _, row in wanted:
        key = row['dedupe_key'].rpartition(':')[0]
        matches = live[key]
        active = next((item for item in matches if item['status'] == 'claimed'), None)
        if active is not None:
            park_open(matches)
            shown.append(active)
            continue
        terminal = completed.get(row['dedupe_key']) or failed.get(row['dedupe_key'])
        if terminal is not None:
            park_open(matches)
            shown.append(terminal)
            continue
        current = parked.get(row['dedupe_key']) or next(
            (item for item in matches if item['dedupe_key'] == row['dedupe_key']), None)
        if current is None:
            current = next(iter(matches), None)
        park_open(matches, current)
        if current is None:
            remaining.append(row)
            continue
        if current['status'] == 'parked':
            current['status'] = 'open'
        for column in ('person_label', 'query', 'note', 'priority', 'dedupe_key'):
            if row[column]:
                current[column] = row[column]
        shown.append(current)
    shown.extend(add_rows(rows, remaining, True, False))
    return shown


def book_tasks(path, kind='sweep'):
    """One task per book that still has views without their acts recorded, from a gwt-books log
    (tab-separated: book, image, date, note, seen, acts, priest; the latest row of an image wins).
    The least recorded book claims first: priority is the share of views still without acts, in
    percent (100 = nothing recorded, 1 = one view short). A fully recorded book gets no task.
    Returns dicts for read_jsonl."""
    return scan_book_tasks(path, kind)[0]


def scan_book_tasks(path, kind):
    """Return seedable tasks and books explicitly present with no pending images."""
    try:
        with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
            lines = fh.read().splitlines()
    except (OSError, UnicodeError):
        raise ValueError('cannot read the books log') from None
    if not lines or lines[0] != 'book\timage\tdate\tnote\tseen\tacts\tpriest':
        raise ValueError('invalid books log header')
    books = {}
    for n, line in enumerate(lines[1:], 2):
        if not line.strip():
            continue
        cells = (line.split('\t') + [''] * 7)[:7]
        book, image, acts = cells[0].strip(), cells[1].strip(), cells[5].strip()
        if not book:
            raise ValueError(f'line {n}: no book')
        try:
            books.setdefault(book, {})[int(image)] = acts
        except ValueError:
            raise ValueError(f'line {n}: image is not a number') from None
    tasks, empty_books = [], []
    for book in sorted(books):
        views = books[book]
        done = sum(1 for a in views.values() if a)
        if done >= len(views):
            empty_books.append(book)
            continue
        span = sorted(views)
        pending = [image for image in span if not views[image]]
        tasks.append({'person': book, 'label': f'book {book}', 'kind': kind,
                      'priority': max(1, round(100 * (len(views) - done) / len(views))),
                      'note': f'{done}/{len(views)} views with acts; images {span[0]}..{span[-1]}',
                      'dedupe_key': book_key(book, pending)})
    return tasks, empty_books


READY_STATES = ('ready', 'blocked', 'unverified', 'claimed', 'closed')
READY_FIELDS = {'id', 'priority', 'state', 'unit_key'}
READY_OPTIONAL = {'dependencies', 'dependencies_complete'}
READY_TIME = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z')
READY_TOKEN = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}')
READY_ID = re.compile(r'q[1-9][0-9]{0,8}')
READY_RESERVED = {'unknown', 'none', 'null', 'any', 'all', 'na', 'n-a', 'tbd', 'unverified'}
READY_MAX_BYTES = 512 * 1024


def ready_pair_error():
    return ValueError('invalid or unreadable readiness snapshot')


def ready_pair_keyed(pairs):
    """Do not let JSON silently overwrite an earlier declaration."""
    result = {}
    for name, value in pairs:
        if name in result:
            raise ready_pair_error()
        result[name] = value
    return result


def ready_pair_token(value):
    return isinstance(value, str) and READY_TOKEN.fullmatch(value) is not None and value not in READY_RESERVED


def ready_pair_timestamp(value):
    if not isinstance(value, str) or not READY_TIME.fullmatch(value):
        raise ready_pair_error()
    try:
        return datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        raise ready_pair_error() from None


def ready_pair_clock():
    return datetime.datetime.now(datetime.timezone.utc)


def ready_pair_report(snapshot, *, parallel=None):
    """Rank a declared snapshot, without checking archives, claiming tasks or reading a queue."""
    if parallel is not None and (type(parallel) is not int or not 1 <= parallel <= 5):
        raise ready_pair_error()
    if (not isinstance(snapshot, dict) or set(snapshot) != {'schema_version', 'observed_at', 'valid_until', 'candidates'}
            or type(snapshot['schema_version']) is not int or snapshot['schema_version'] != 1
            or not isinstance(snapshot['candidates'], list) or len(snapshot['candidates']) > 4096):
        raise ready_pair_error()
    observed = ready_pair_timestamp(snapshot['observed_at'])
    expiry = ready_pair_timestamp(snapshot['valid_until'])
    if not datetime.timedelta(0) < expiry - observed <= datetime.timedelta(hours=1):
        raise ready_pair_error()
    now = ready_pair_clock()
    freshness = 'future' if now < observed else 'expired' if now >= expiry else 'current'
    incomplete_ready, incomplete_claimed = 0, 0
    counts = dict.fromkeys(READY_STATES, 0)
    ids, scopes, held_units, claimed_deps, ready = set(), {}, set(), set(), []
    for index, row in enumerate(snapshot['candidates']):
        if not isinstance(row, dict) or not READY_FIELDS <= row.keys() <= READY_FIELDS | READY_OPTIONAL:
            raise ready_pair_error()
        qid, priority, state, unit = (row[k] for k in ('id', 'priority', 'state', 'unit_key'))
        deps, disclosed = row.get('dependencies', []), row.get('dependencies_complete', False)
        if (not isinstance(qid, str) or not READY_ID.fullmatch(qid) or qid in ids
                or type(priority) is not int or not 0 <= priority <= 1000
                or not isinstance(state, str) or state not in counts or not ready_pair_token(unit)
                or type(disclosed) is not bool or not isinstance(deps, list) or len(deps) > 64
                or not all(map(ready_pair_token, deps))):
            raise ready_pair_error()
        shared = frozenset(deps)
        complete = disclosed and bool(shared)
        if len(shared) != len(deps) or (complete and scopes.setdefault(unit, shared) != shared):
            raise ready_pair_error()
        ids.add(qid)
        counts[state] += 1
        if state == 'ready' and complete:
            ready.append((-priority, index, qid, unit, shared))
        elif state == 'ready':
            incomplete_ready += 1
        if state in ('blocked', 'claimed'):
            held_units.add(unit)
        if state == 'claimed':
            claimed_deps.update(shared)
            if not complete:
                incomplete_claimed += 1
    result = ({'primary': None, 'backup': None} if parallel is None else
              {'requested': parallel, 'suggested': []})
    result.update(snapshot_status=freshness, counts=counts,
                  incomplete_ready=incomplete_ready, incomplete_claimed=incomplete_claimed)
    if freshness != 'current' or incomplete_claimed:
        return result
    eligible = sorted(r for r in ready if r[3] not in held_units and r[4].isdisjoint(claimed_deps))
    limit = 2 if parallel is None else parallel
    selected, used_units, used_deps = [], set(), set()
    for _, _, qid, unit, deps in eligible:
        if unit in used_units or not deps.isdisjoint(used_deps):
            continue
        selected.append(qid)
        used_units.add(unit)
        used_deps.update(deps)
        if len(selected) == limit:
            break
    if parallel is None:
        result['primary'], result['backup'] = (selected + [None, None])[:2]
    else:
        result['suggested'] = selected
    return result


def run_ready_pair(path, *, parallel=None):
    try:
        with open(path, 'rb') as stream:
            raw = stream.read(READY_MAX_BYTES + 1)
        if len(raw) > READY_MAX_BYTES:
            raise ready_pair_error()
        snapshot = json.loads(raw.decode('utf-8'), object_pairs_hook=ready_pair_keyed)
        report = ready_pair_report(snapshot, parallel=parallel)
    except (OSError, ValueError, RecursionError):
        print('gwt-queue ready-pair: invalid or unreadable readiness snapshot', file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=True))
    return 0


def _invalid_reservation_constant(_value):
    raise ValueError('invalid reservation JSON constant')


def _reservation_keys(reservation_file):
    with open(reservation_file, 'rb') as stream:
        raw = stream.read(4097)
    if len(raw) > 4096:
        raise ValueError('reservation input too large')
    request = json.loads(raw.decode('utf-8'), object_pairs_hook=ready_pair_keyed,
                         parse_constant=_invalid_reservation_constant)
    if (not isinstance(request, dict) or set(request) != {'id', 'unit_key', 'resource_keys', 'complete', 'request_id'}
            or not isinstance(request['id'], str) or not READY_ID.fullmatch(request['id'])
            or not ready_pair_token(request['unit_key']) or request['complete'] is not True
            or not isinstance(request['request_id'], str) or not RESERVATION_REQUEST_ID.fullmatch(request['request_id'])):
        raise ValueError('invalid reservation request')
    keys = request['resource_keys']
    if (not isinstance(keys, list) or not 1 <= len(keys) < MAX_RESERVED_KEYS
            or not all(map(ready_pair_token, keys)) or len(set(keys)) != len(keys)):
        raise ValueError('invalid resource keys')
    scoped = ['unit:' + request['unit_key'], *('resource:' + key for key in keys)]
    bound = hashlib.sha256(request['request_id'].encode('ascii')).hexdigest()
    return request['id'], bound, frozenset(hashlib.sha256(key.encode('ascii')).hexdigest() for key in scoped)


def _held_resources(token):
    if not token.startswith(RESERVED_CLAIM_PREFIX):
        raise ValueError('active claim has no resource reservation')
    parts = token.split('.')
    keys = parts[3:]
    if (len(parts) < 5 or not RESERVATION_REQUEST_ID.fullmatch(parts[1])
            or not RESERVATION_DIGEST.fullmatch(parts[2]) or not 2 <= len(keys) <= MAX_RESERVED_KEYS
            or not all(RESERVATION_DIGEST.fullmatch(b) for b in keys) or len(set(keys)) != len(keys)):
        raise ValueError('active reservation is invalid')
    return parts[2], frozenset(keys)


def _reservation_occupancy(rows, now):
    """Never infer that a malformed paired token or lease has expired."""
    held, requests = set(), set()
    for row in rows:
        if row['status'] not in STATUS or (row['status'] != 'claimed' and row['token']):
            raise ValueError('resource occupancy is ambiguous')
        if row['status'] != 'claimed':
            continue
        paired = row['token'].startswith(RESERVED_CLAIM_PREFIX)
        end = parse_iso(row['lease_until']) if paired else lease_end(row)
        if end is None:
            raise ValueError('unverifiable claim expiry')
        if end < now:
            continue
        request, active = _held_resources(row['token'])
        if held & active or request in requests:
            raise ValueError('resource occupancy is ambiguous')
        held.update(active)
        requests.add(request)
    return held, requests


def _live_reservation(rows, now):
    for row in rows:
        if row['status'] == 'claimed' and row['token'].startswith(RESERVED_CLAIM_PREFIX):
            end = parse_iso(row['lease_until'])
            if end is None or end >= now:
                return True
    return False


def guard_unscoped_claim(rows, callback):
    if _live_reservation(rows, ready_pair_clock()):
        print('gwt-queue: unscoped claim refused while resources are reserved', file=sys.stderr)
        return rows, 2
    return callback(rows)


def reconcile_queue_replace(path, expected):
    """Still under the queue lock: never acknowledge a different or unsynced state."""
    try:
        if read_seed_queue(path) != expected:
            return False
        sync_queue_directory(path)
    except (ValueError, OSError):
        return False
    return True


def _reservation_uncertain():
    print('gwt-queue: reservation outcome uncertain; reconcile before retry or use', file=sys.stderr)
    return RESERVATION_UNCERTAIN


def reconcile_reservation(args):
    """Read back the very same private request without issuing or renewing any claim."""
    found = None

    def check(rows):
        nonlocal found
        os.stat(args.queue)  # a missing queue cannot establish that the pending claim is absent
        task_id, request, keys = _reservation_keys(args.reserve_file)
        now = ready_pair_clock()
        _, live_requests = _reservation_occupancy(rows, now)
        if request not in live_requests:
            return rows, 1
        task = find_row(rows, task_id)
        if (task is None or task['status'] != 'claimed' or task['lane'] != clean(args.lane)
                or not task['token'].startswith(RESERVED_CLAIM_PREFIX)
                or _held_resources(task['token']) != (request, keys)
                or parse_iso(task['lease_until']) <= now):
            return rows, 2
        if not reconcile_queue_replace(args.queue, rows):
            return rows, RESERVATION_UNCERTAIN
        found = task
        return rows, 0

    try:
        code = with_queue(args.queue, check, write=False, seed_source=args.reserve_file)
    except (OSError, ValueError, RecursionError):
        # A failed read cannot establish absence. Preserve the pending decision.
        return _reservation_uncertain()
    if code == RESERVATION_UNCERTAIN:
        return _reservation_uncertain()
    if code == 2:
        print('gwt-queue: reservation does not match the live claim', file=sys.stderr)
    if code == 0:
        if parse_iso(found['lease_until']) <= ready_pair_clock():
            return _reservation_uncertain()
        print_row(found)
    return code


def claim_with_resources(args):
    """Reserve the exact due task and all declared resources in its existing fenced claim row."""
    if args.lease_minutes > MAX_RESERVED_MINUTES or not clean(args.lane):
        print('gwt-queue: reserved claim needs a lane and a lease of 1 to 10 minutes', file=sys.stderr)
        return 2
    result = None

    def reserve(rows):
        nonlocal result
        task_id, request, keys = _reservation_keys(args.reserve_file)
        now = ready_pair_clock()
        held, live_requests = _reservation_occupancy(rows, now)
        if request in live_requests:
            return rows, RESERVATION_UNCERTAIN
        reopen_stale(rows, args.max_tries)
        task = find_row(rows, task_id)
        if task is None or not claimable(task, now, args.kind, args.source) or keys & held:
            return rows, 1
        task['status'], task['lane'], task['claimed_at'] = 'claimed', clean(args.lane), utc_iso(now)
        task['lease_until'] = utc_iso(now + datetime.timedelta(minutes=args.lease_minutes))
        task['token'] = RESERVED_CLAIM_PREFIX + '.'.join((uuid.uuid4().hex, request, *sorted(keys)))
        task['tries'] = str(as_int(task['tries']) + 1)
        result = task
        return rows, 0

    try:
        # The existing strict reader/writer keeps exact row structure and rejects queue/input aliases.
        code = with_queue(args.queue, reserve, seed_source=args.reserve_file, reconcile=reconcile_queue_replace)
    except (OSError, ValueError, RecursionError):
        print('gwt-queue: invalid or incomplete reservation state', file=sys.stderr)
        return 2
    if code == RESERVATION_UNCERTAIN:
        return _reservation_uncertain()
    if code == 0:
        if parse_iso(result['lease_until']) <= ready_pair_clock():
            return _reservation_uncertain()
        print_row(result)  # a receipt is only printed after the queue commit
    return code


def main(argv=None):
    try:
        return run(argv)
    except QueueSaveRefused as error:
        print(f'gwt-queue: {error}', file=sys.stderr)
        return 2


def run(argv=None):  # skipcq: PY-R1000 - a dispatch table: its complexity is the count of subcommands
    argv = sys.argv[1:] if argv is None else argv
    # Parse failures can occur before argparse resolves an abbreviated option.
    claim_args = 'claim' in argv
    sanitize_arguments = 'seed-books' in argv or 'ready-pair' in argv or claim_args
    parsing = True

    class QueueParser(argparse.ArgumentParser):
        def error(self, message):
            if parsing and sanitize_arguments:
                if claim_args:
                    message = 'claim: invalid reservation arguments'
                elif 'ready-pair' in argv:
                    message = 'ready-pair: invalid arguments'
                else:
                    message = 'seed-books: invalid arguments'
            super().error(message)

    p = QueueParser(prog='gwt-queue', description=__doc__.split('\n')[0])
    p.add_argument('--queue', default=os.environ.get('GWT_QUEUE', 'cola.tsv'))
    p.add_argument('--max-tries', type=int, default=DEFAULT_MAX_TRIES,
                   help='attempts not given back by release before a task parks as failed: a fail or a lease '
                        'that ran out each count one (default %(default)s)')
    sub = p.add_subparsers(dest='cmd', required=True)
    token_help = 'column 17 of the row `claim` printed'

    a = sub.add_parser('add', help='seed a task, or many with --jsonl (safe with concurrent writers)')
    a.add_argument('--person'); a.add_argument('--label', default='')
    a.add_argument('--kind', default='search', choices=KINDS)
    a.add_argument('--source', default=''); a.add_argument('--query', default='')
    a.add_argument('--priority', type=int,
                   help='higher goes first (default 0); suggested: 100 direct ancestor, 50 their sibling, 10 collateral')
    a.add_argument('--note', default=''); a.add_argument('--next-at', default='', type=iso_or_empty,
                   help='not claimable before this ISO instant (UTC when no zone is given), e.g. a cool-down')
    a.add_argument('--dedupe-key', default='',
                   help='match duplicates on this key instead of person+kind+source+query')
    a.add_argument('--jsonl', metavar='FILE',
                   help='read tasks as JSON lines from FILE (- for stdin) and add them under one lock')
    a.add_argument('--dedupe', action='store_true',
                   help='skip a task already queued, running or done (same dedupe key, else same '
                        'person+kind+source+query); an open match gets the new label, query, note and priority')
    a.add_argument('--retry-failed', action='store_true', help='with --dedupe, queue again a task that parked as failed')
    a.add_argument('--keep-existing', action='store_true',
                   help='with --dedupe, return an existing open task without replacing its query, note or priority')

    sd = sub.add_parser('seed', help='queue the ancestors of a person who have no parents yet, nearest generation first')
    sd.add_argument('dump', help='gwt-check dump (JSON)'); sd.add_argument('--root', required=True, help='Gramps ID of the person to count from')
    sd.add_argument('--max-gen', type=int, default=12)
    sd.add_argument('--dead-from-gen', type=int, help='treat ancestors from this generation up as dead even with no dates (your decision)')

    sb = sub.add_parser('seed-books', help='queue one task per book that still has unindexed views, least recorded first (from a gwt-books log)')
    sb.add_argument('--log', required=True, help='the gwt-books log (tab-separated)')
    sb.add_argument('--kind', default='sweep', choices=KINDS)

    c = sub.add_parser('claim', help='take the best due task for a lane; exit 1 if none is due')
    c.add_argument('--lane', required=True, help='lane name; recorded on the row')
    c.add_argument('--kind', choices=KINDS); c.add_argument('--source')
    c.add_argument('--reserve-file', metavar='FILE', help='joint reservation for the exact task in private JSON')
    c.add_argument('--reconcile-reservation', action='store_true', help='read back a matching live reservation')
    c.add_argument('--lease-minutes', type=at_least_one, default=DEFAULT_LEASE_MINUTES,
                   help='the claim reopens if neither renewed nor finished by then (default %(default)s)')

    n = sub.add_parser('renew', help='push the lease of a claimed task out again')
    n.add_argument('--id', required=True); n.add_argument('--token', required=True, help=token_help)
    n.add_argument('--lease-minutes', type=at_least_one, default=DEFAULT_LEASE_MINUTES)

    d = sub.add_parser('done', help='mark a claimed task finished')
    d.add_argument('--id', required=True); d.add_argument('--token', required=True, help=token_help)
    d.add_argument('--result', required=True, choices=RESULTS)
    d.add_argument('--evidence', default=''); d.add_argument('--note', default='')

    f = sub.add_parser('fail', help='the attempt ran and could not finish: back it off, or park it for good')
    f.add_argument('--id', required=True); f.add_argument('--token', required=True, help=token_help)
    f.add_argument('--note', default='')
    f.add_argument('--backoff-minutes', type=int, default=DEFAULT_BACKOFF_MINUTES,
                   help='wait this many minutes per attempt so far before the task is due again')

    r = sub.add_parser('release', help='nothing ran (a gate pause, a shutdown): reopen the task and give its try back')
    r.add_argument('--id', required=True); r.add_argument('--token', required=True, help=token_help)
    r.add_argument('--retry-after', type=int, default=0, metavar='MINUTES',
                   help='not claimable again for this many minutes, so a paused lane does not re-claim it at once')

    l = sub.add_parser('list', help='rows, optionally filtered')
    l.add_argument('--status', choices=STATUS); l.add_argument('--person'); l.add_argument('--lane')
    l.add_argument('--result', choices=RESULTS, help='e.g. blocked: searches a captcha or rate limit stopped, for a person to look at')

    rep = sub.add_parser('report', help='open leads: due tasks by priority, then not-yet-due and failed')
    rep.add_argument('--limit', type=nonnegative_report_limit, default=20,
                     help='maximum due rows printed (non-negative, default 20)')

    sub.add_parser('stats', help='counts by status, kind, source and lane')
    nx = sub.add_parser('next', help='when the next task becomes claimable, so a lane waits exactly that long')
    nx.add_argument('--kind', choices=KINDS)
    nx.add_argument('--source')
    pair = sub.add_parser('ready-pair', help='rank a local readiness snapshot, without claiming or changing the queue')
    pair.add_argument('snapshot', help='local JSON snapshot, not a queue file')
    pair.add_argument('--parallel', type=int, choices=range(1, 6), metavar='N',
                      help='suggest up to N compatible tasks (1 to 5) instead of a primary and backup')
    args = p.parse_args(argv)
    parsing = False
    if args.cmd == 'ready-pair':
        return run_ready_pair(args.snapshot, parallel=args.parallel)

    def refuse(rows, why):
        sys.stderr.write(f'gwt-queue: {why}\n')
        return rows, 2

    if args.cmd == 'add':
        if bool(args.jsonl) == bool(args.person):
            p.error('add needs exactly one of --person and --jsonl')
        if args.retry_failed and not args.dedupe:
            p.error('--retry-failed only means something with --dedupe')
        if args.keep_existing and not args.dedupe:
            p.error('--keep-existing requires --dedupe')
        batch = None
        if args.jsonl:
            try:
                if args.jsonl == '-':
                    batch = sys.stdin.readlines()  # stdin belongs to the caller; never close it
                else:
                    with open(args.jsonl, encoding='utf-8') as stream:
                        batch = stream.readlines()
            except OSError as e:
                p.error(f'cannot read {args.jsonl}: {e}')

        def add_fn(rows):
            try:
                if batch is not None:
                    wanted = read_jsonl(batch, rows)
                else:
                    wanted = [new_row(rows, args.person, args.label, args.kind, args.source, args.query,
                                      args.priority, args.note, args.next_at, args.dedupe_key)]
            except ValueError as e:
                return refuse(rows, str(e))
            for row in add_rows(rows, wanted, args.dedupe, args.retry_failed, keep_existing=args.keep_existing):
                print_row(row)
            return rows, 0
        return with_queue(args.queue, add_fn)

    if args.cmd == 'seed':
        try:
            with open(args.dump, encoding='utf-8') as fh:
                tasks = frontier(json.load(fh), args.root, args.max_gen, dead_from_gen=args.dead_from_gen)
        except (OSError, ValueError) as e:
            p.error(f'seed: {e}')
        batch = [json.dumps(t, ensure_ascii=False) for t in tasks]

        def seed_fn(rows):
            for row in add_rows(rows, read_jsonl(batch, rows), True, False):
                print_row(row)
            return rows, 0
        return with_queue(args.queue, seed_fn)

    if args.cmd == 'seed-books':
        try:
            tasks, empty_books = scan_book_tasks(args.log, args.kind)
            batch = [json.dumps(tk, ensure_ascii=False) for tk in tasks]
        except ValueError as e:
            p.error(f'seed-books: {e}')
        if not batch and (not empty_books or not os.path.exists(args.queue)):
            print('seed-books: no pending images in the log, nothing to queue')
            return 1

        counts = collections.Counter()

        def seed_books_fn(rows):
            wanted = zip((task['person'] for task in tasks), read_jsonl(batch, rows))
            counts.update(row['status'] for row in seed_book_rows(rows, wanted, empty_books, args.max_tries))
            return rows, 0 if batch or counts else 1

        try:
            code = with_queue(args.queue, seed_books_fn, seed_source=args.log)
        except (OSError, ValueError):
            p.error('seed-books: cannot access queue state')
        print('seed-books: ' + ', '.join(f'{status}={counts[status]}' for status in STATUS))
        return code

    if args.cmd == 'claim' and args.reconcile_reservation:
        if not args.reserve_file or not clean(args.lane):
            print('gwt-queue: invalid reservation arguments', file=sys.stderr)
            return 2
        return reconcile_reservation(args)

    if args.cmd == 'claim' and args.reserve_file is not None:
        return claim_with_resources(args)

    if args.cmd == 'claim':
        def claim_fn(rows):
            recovered = reopen_stale(rows, args.max_tries)
            now = datetime.datetime.now(datetime.timezone.utc)
            due = sorted((r for r in rows if claimable(r, now, args.kind, args.source)), key=by_priority)
            if not due:
                return (rows if recovered else None), 1
            r = due[0]
            r['status'], r['lane'], r['claimed_at'] = 'claimed', clean(args.lane), utc_iso(now)
            r['lease_until'] = utc_iso(now + datetime.timedelta(minutes=args.lease_minutes))
            r['token'] = uuid.uuid4().hex[:12]
            r['tries'] = str(as_int(r['tries']) + 1)
            print_row(r)
            return rows, 0
        return with_queue(args.queue, lambda rows: guard_unscoped_claim(rows, claim_fn))

    if args.cmd == 'renew':
        def renew_fn(rows):
            r, why = owned(rows, args.id, args.token, 'renew')
            if r is None:
                return refuse(rows, why)
            if r['token'].startswith(RESERVED_CLAIM_PREFIX) and args.lease_minutes > MAX_RESERVED_MINUTES:
                return refuse(rows, 'reserved claim renewal needs a lease of 1 to 10 minutes')
            r['lease_until'] = utc_iso(datetime.datetime.now(datetime.timezone.utc)
                                       + datetime.timedelta(minutes=args.lease_minutes))
            print_row(r)
            return rows, 0
        return with_queue(args.queue, renew_fn)

    if args.cmd == 'done':
        def done_fn(rows):
            r, why = owned(rows, args.id, args.token, 'done')
            if r is None:
                return refuse(rows, why)
            r['status'], r['done_at'], r['result'], r['token'], r['lease_until'] = 'done', now_iso(), args.result, '', ''
            if args.evidence:
                r['evidence'] = clean(args.evidence)
            if args.note:
                r['note'] = clean(args.note)
            print_row(r)
            return rows, 0
        return with_queue(args.queue, done_fn)

    if args.cmd == 'fail':
        def fail_fn(rows):
            r, why = owned(rows, args.id, args.token, 'fail')
            if r is None:
                return refuse(rows, why)
            tries = as_int(r['tries'])
            if tries >= args.max_tries:
                r['status'] = 'failed'
                r['next_at'] = ''
            else:
                r['status'] = 'open'
                r['next_at'] = utc_iso(datetime.datetime.now(datetime.timezone.utc)
                                       + datetime.timedelta(minutes=args.backoff_minutes * tries))
            r['lane'], r['claimed_at'], r['token'], r['lease_until'] = '', '', '', ''
            if args.note:
                r['note'] = clean(args.note)
            print_row(r)
            return rows, 0
        return with_queue(args.queue, fail_fn)

    if args.cmd == 'release':
        def release_fn(rows):
            r, why = owned(rows, args.id, args.token, 'release')
            if r is None:
                return refuse(rows, why)
            r['status'], r['lane'], r['claimed_at'], r['token'], r['lease_until'] = 'open', '', '', '', ''
            # the claim counted as a try, but nothing ran: give it back so pauses cannot park a task
            r['tries'] = str(max(0, as_int(r['tries']) - 1))
            r['next_at'] = utc_iso(datetime.datetime.now(datetime.timezone.utc)
                                   + datetime.timedelta(minutes=args.retry_after)) if args.retry_after > 0 else ''
            print_row(r)
            return rows, 0
        return with_queue(args.queue, release_fn)

    # read-only commands: a claim past its lease is reopened and saved first, so report and stats tell the truth
    holder = {'rows': []}

    def read_only(rows):
        reopen_stale(rows, args.max_tries)
        holder['rows'] = rows
        return rows, 0
    if os.path.exists(args.queue):
        with_queue(args.queue, read_only, write=args.cmd in ('report', 'stats', 'next'))
    rows = holder['rows']

    if args.cmd == 'list':
        for r in rows:
            if args.status and r['status'] != args.status:
                continue
            if args.person and r['person_key'] != key(args.person):
                continue
            if args.lane and r['lane'] != args.lane:
                continue
            if args.result and r['result'] != args.result:
                continue
            print_row(r)
        return 0

    if args.cmd == 'next':
        now = datetime.datetime.now(datetime.timezone.utc)
        due = [r for r in rows if claimable(r, now, args.kind, args.source)]
        later = [r for r in rows if r['status'] == 'open' and matches(r, args.kind, args.source)
                 and not claimable(r, now, args.kind, args.source)]
        when = min((parse_iso(r['next_at']) for r in later if parse_iso(r['next_at'])), default=None)
        if due:
            print(f'now\t{len(due)}\t-\t-')
        elif when is None:
            print('empty\t0\t-\t-')
        else:
            print(f"wait\t0\t{utc_iso(when)}\t{max(0, int((when - now).total_seconds()))}")
        return 0

    if args.cmd == 'report':
        now = datetime.datetime.now(datetime.timezone.utc)
        due = sorted((r for r in rows if claimable(r, now)), key=by_priority)
        later = sorted((r for r in rows if r['status'] == 'open' and not claimable(r, now)), key=by_priority)
        failed = [r for r in rows if r['status'] == 'failed']
        print(f'due\t{len(due)}\t(claimable now)')
        for r in due[:args.limit]:
            print_row(r)
        if len(due) > args.limit:
            print(f'...\t{len(due) - args.limit} more due (raise --limit)')
        print(f'waiting\t{len(later)}\t(open, not yet due)')
        print(f'failed\t{len(failed)}\t(parked after max tries)')
        return 0

    print(f'rows\t{len(rows)}')
    for col in ('status', 'kind', 'source', 'lane'):
        for value, n in collections.Counter(r[col] for r in rows if r['status'] != 'done' or col == 'status').most_common():
            print(f"{col}\t{value or '-'}\t{n}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
