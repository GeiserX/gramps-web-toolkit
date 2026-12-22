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


class QueueSyncError(OSError):
    """Raised when syncing the parent directory fails after os.replace already updated the queue."""


class _SeedLogError(ValueError):
    """Raised when the books log cannot be read or parsed during seed-books."""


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
        fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError as exc:
        raise QueueSyncError('directory sync failed after queue update') from exc


def check_seed_files(path, source):
    """Refuse to replace the seed input through the same path or an alias."""
    try:
        if os.path.samefile(path, source):
            raise ValueError('overlapping seed input and queue')
    except FileNotFoundError:
        return


def with_queue(path, fn, write=True, *, seed_source=None):
    """Run fn(rows) under an exclusive lock on <queue>.lock (a file that is never replaced, so the lock
    survives the atomic rename) and save the rows; fn returns (rows, exit_code).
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
                    write_rows(path, rows, strict=True)
            else:
                rows, code = fn(read_file(path))
                if write and code != 2:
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
    if until:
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


def add_rows(rows, wanted, dedupe, retry_failed):  # skipcq: PY-R1000 - pre-existing complexity, not this change's
    """Append each wanted row unless dedupe finds it already queued. A hit on an open row refreshes its label,
    query, note and priority, so a re-seed carries the latest gaps instead of the first seed's. Returns the rows
    to print, one per wanted row.

    With dedupe, a row matches the first existing row that stands for the same task: on its dedupe_key when
    either side has one, else on person + kind + source + query. A done row matches when its search ran (result
    hit, none or partial); a done row that was blocked or denied does not stop a re-seed. Failed rows match too
    unless retry_failed. The rows that can match are indexed once, so a batch costs one pass over the queue,
    not one pass per wanted row."""
    by_key, by_task = {}, {}

    def index(r):
        if r['dedupe_key']:
            by_key.setdefault(r['dedupe_key'], r)
        else:
            by_task.setdefault((r['person_key'], r['kind'], r['source']), []).append(r)

    if dedupe:
        statuses = ('open', 'claimed', 'done') if retry_failed else ('open', 'claimed', 'done', 'failed')
        for r in rows:
            if r['status'] in statuses and (r['status'] != 'done' or r['result'] in SEARCHED):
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
        if hit['status'] == 'open':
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
            note = obj.get('note', '')
            if obj.get('fs') and not re.search(r'(?:^|\|\s*)fs:', str(note)):
                fs_tag = f"fs: {clean(obj['fs'])}"
                note = f'{fs_tag} | {note}' if note else fs_tag
            out.append(new_row(rows, obj['person'], obj.get('label', ''), obj.get('kind', 'search'),
                               obj.get('source', ''), obj.get('query', ''), obj.get('priority'),
                               note, obj.get('next_at', ''), obj.get('dedupe_key', ''),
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
            if not f.get('private'):
                for h in (f.get('father_handle'), f.get('mother_handle')):
                    if h in people:
                        yield people[h]

    def has_parent(p):
        # A private or unresolved link gives no evidence of a gap. A public
        # family with neither parent filled in still needs research.
        for fh in p.get('parent_family_list') or []:
            family = fams.get(fh)
            if not family or family.get('private') or family.get('father_handle') or family.get('mother_handle'):
                return True
        return False

    def event_fact(r):
        e = events.get(r.get('ref'))
        if not e or r.get('private') or e.get('private'):
            return None
        role = r.get('role')
        if isinstance(role, dict):
            role = role.get('string')
        if (role or '') not in ('', 'Primary'):
            return None
        kind = e.get('type')
        if isinstance(kind, dict):
            kind = kind.get('string')
        if kind not in ('Birth', 'Death', 'Baptism', 'Marriage'):
            return None
        date = e.get('date') or {}
        val = date.get('dateval') or []
        raw_year = date.get('year') or (val[2] if len(val) > 2 else None)
        if type(raw_year) is not int or not raw_year or date.get('modifier') == 6:
            raw_year = None
        cal = date.get('calendar')
        if isinstance(cal, dict):
            cal = cal.get('value')
        if raw_year and cal:
            sv = date.get('sortval')
            if type(sv) is int and 1721425 < sv <= 1721425 + datetime.date.max.toordinal():
                year = datetime.date.fromordinal(sv - 1721425).year
            else:
                year = None
        else:
            year = raw_year
        # As in gwt-leads, the latest possible year governs the living cutoff.
        latest = year
        if date.get('modifier') in (2, 7):
            latest = None
        elif date.get('modifier') in (4, 5):
            if year and raw_year and len(val) > 6 and type(val[6]) is int and val[6] >= raw_year:
                latest = year + (val[6] - raw_year)
            else:
                latest = None
        elif year and (date.get('modifier') == 3 or date.get('quality')):
            latest = year + 10
        pl = places.get(e.get('place'))
        name = pl.get('name') if pl and not pl.get('private') else None
        if isinstance(name, dict):
            name = '' if name.get('private') else name.get('value')
        name = name or ''
        return kind, (year, name, latest)

    def facts(p):
        out = {}
        refs = p.get('event_ref_list') or []
        for idx_field, allowed_kinds in (('birth_ref_index', ('Birth', 'Baptism')), ('death_ref_index', ('Death',))):
            idx = p.get(idx_field)
            if type(idx) is int and 0 <= idx < len(refs):
                got = event_fact(refs[idx])
                if got and got[0] in allowed_kinds:
                    out[got[0]] = got[1]
        for r in refs:
            got = event_fact(r)
            if got:
                out.setdefault(got[0], got[1])
        return out

    seen, level, tasks = {start[0]['handle']}, start, []
    for gen in range(1, max_gen + 1):
        nxt = []
        for child in level:
            for par in parents(child):
                if par.get('private') or par['handle'] in seen:
                    continue
                seen.add(par['handle'])
                nxt.append(par)
        for p in nxt:
            if has_parent(p) or (p.get('primary_name') or {}).get('private'):
                continue
            f = facts(p)
            b_ev, bap_ev = f.get('Birth'), f.get('Baptism')
            born = b_ev if (b_ev and b_ev[0] is not None) else (
                bap_ev if (bap_ev and bap_ev[0] is not None) else (b_ev or bap_ev or (None, '', None))
            )
            dead = 'Death' in f or (born[2] is not None and this_year - born[2] > 100) \
                or (dead_from_gen is not None and gen >= dead_from_gen)
            if not dead:
                continue
            place = born[1] or (b_ev[1] if b_ev else '') or (f.get('Death') or (None, ''))[1]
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


def _pending_sig(pending):
    """The pending-image part of a gwt-queue 1.8 book key (`book:<name>:<sig>`): ranges, or a hash when long."""
    parts = []
    start = prev = pending[0]
    for img in pending[1:]:
        if img == prev + 1:
            prev = img
        else:
            parts.append(f'{start}-{prev}' if prev > start else str(start))
            start = prev = img
    parts.append(f'{start}-{prev}' if prev > start else str(start))
    sig = ','.join(parts)
    return 'h' + hashlib.sha256(sig.encode('utf-8')).hexdigest()[:16] if len(sig) > 80 else sig


LEGACY_SIG = re.compile(r'[0-9]+(?:-[0-9]+)?(?:,[0-9]+(?:-[0-9]+)?)*|h[0-9a-f]{16}')


def legacy_book(row, books):
    """The book an older key names: `book:<name>`, or `book:<name>:<sig>` as gwt-queue 1.8 wrote it.
    Uses the row's label or person key to keep a 1.8 row attached to its original book when both
    `<name>` and `<name>:<sig>` are valid book names; refuses an ambiguous key."""
    if isinstance(row, str):
        row = {'dedupe_key': row}
    rest = row['dedupe_key'][5:]
    name, sep, sig = rest.rpartition(':')
    if not (sep and name and LEGACY_SIG.fullmatch(sig)):
        return rest
    identified = (
        [b for b in (rest, name) if row.get('person_label') == clean(f'book {b}')]
        or [b for b in (rest, name) if row.get('person_key') == key(b)]
    )
    if len(identified) == 1:
        return identified[0]
    if rest in books and name in books:
        raise ValueError('ambiguous legacy book key')
    if rest not in books and name in books:
        return name
    return rest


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
    books = set(empty_books) | {task['person'] for task, _ in wanted}
    shown, remaining = [], []
    for row in rows:
        dedupe = row['dedupe_key']
        if dedupe.startswith('book-v2:'):
            book_id = dedupe.rpartition(':')[0]
        elif dedupe.startswith('book:'):
            book_id = book_key(legacy_book(row, books), ()).rpartition(':')[0]
        else:
            continue
        if book_id in affected and row['status'] == 'claimed':
            reopen_stale([row], max_tries)
        if row['status'] == 'done' and row['result'] in SEARCHED:
            completed.setdefault((book_id, dedupe), row)
        elif row['status'] == 'parked':
            parked.setdefault((book_id, dedupe), row)
        elif row['status'] == 'failed':
            failed.setdefault((book_id, dedupe), row)
        elif row['status'] in ('open', 'claimed'):
            live[book_id].append(row)

    for book_id in affected:
        if sum(row['status'] == 'claimed' for row in live[book_id]) > 1:
            raise ValueError('multiple active book claims')

    def park_open(matches, keep=None):
        for item in matches:
            if item is not keep and item['status'] == 'open':
                item['status'] = 'parked'
                shown.append(item)

    for book_id in empty_keys:
        park_open(live[book_id])
    for task, row in wanted:
        book_id = row['dedupe_key'].rpartition(':')[0]
        matches = live[book_id]
        active = next((item for item in matches if item['status'] == 'claimed'), None)
        if active is not None:
            park_open(matches)
            shown.append(active)
            continue
        # a 1.8 key saved the pending set too, so its completed or failed row still counts for the same set
        terminal = next((found.get((book_id, k)) for k in (row['dedupe_key'], task.get('legacy_key'))
                         for found in (completed, failed) if k and found.get((book_id, k))), None)
        if terminal is not None:
            park_open(matches)
            shown.append(terminal)
            continue
        current = parked.get((book_id, row['dedupe_key'])) or next(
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
                      'dedupe_key': book_key(book, pending), 'legacy_key': f'book:{book}:{_pending_sig(pending)}'})
    return tasks, empty_books


GLOBAL_VALUE_OPTIONS = ('--queue', '--max-tries')


def _takes_value(arg):
    """A global option that eats the next argument; argparse also takes an unambiguous prefix (--que, --max-t)."""
    return len(arg) > 2 and '=' not in arg and any(option.startswith(arg) for option in GLOBAL_VALUE_OPTIONS)


def _subcommand(argv):
    """Return the selected top-level subcommand without matching flag values."""
    i = 0
    while i < len(argv):
        arg = argv[i]
        if _takes_value(arg):
            i += 2
            continue
        if arg.startswith('-'):
            i += 1
            continue
        return arg
    return None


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


def ready_pair_report(snapshot):
    """Rank a declared snapshot, without checking archives, claiming tasks or reading a queue."""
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
    result = {'primary': None, 'backup': None, 'snapshot_status': freshness, 'counts': counts,
              'incomplete_ready': incomplete_ready, 'incomplete_claimed': incomplete_claimed}
    if freshness != 'current' or incomplete_claimed:
        return result
    eligible = sorted(r for r in ready if r[3] not in held_units and r[4].isdisjoint(claimed_deps))
    primary = eligible[0] if eligible else None
    backup = next((r for r in eligible[1:] if r[3] != primary[3] and r[4].isdisjoint(primary[4])), None)
    result.update(primary=primary[2] if primary else None, backup=backup[2] if backup else None)
    return result


def run_ready_pair(path):
    try:
        with open(path, 'rb') as stream:
            raw = stream.read(READY_MAX_BYTES + 1)
        if len(raw) > READY_MAX_BYTES:
            raise ready_pair_error()
        snapshot = json.loads(raw.decode('utf-8'), object_pairs_hook=ready_pair_keyed)
        report = ready_pair_report(snapshot)
    except (OSError, ValueError, RecursionError):
        print('gwt-queue ready-pair: invalid or unreadable readiness snapshot', file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=True))
    return 0


def main(argv=None):  # skipcq: PY-R1000 - a dispatch table: its complexity is the count of subcommands
    argv = sys.argv[1:] if argv is None else argv
    sanitize_arguments = _subcommand(argv) == 'seed-books'
    sanitize_ready_pair = _subcommand(argv) == 'ready-pair'
    parsing = True

    class QueueParser(argparse.ArgumentParser):
        def error(self, message):
            if parsing and sanitize_arguments:
                message = 'seed-books: invalid arguments'
            elif parsing and sanitize_ready_pair:
                message = 'ready-pair: invalid arguments'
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

    sd = sub.add_parser('seed', help='queue the ancestors of a person who have no parents yet, nearest generation first')
    sd.add_argument('dump', help='gwt-check dump (JSON)'); sd.add_argument('--root', required=True, help='Gramps ID of the person to count from')
    sd.add_argument('--max-gen', type=at_least_one, default=12)
    sd.add_argument('--dead-from-gen', type=at_least_one, help='treat ancestors from this generation up as dead even with no dates (your decision)')

    sb = sub.add_parser('seed-books', help='queue one task per book that still has unindexed views, least recorded first (from a gwt-books log)')
    sb.add_argument('--log', required=True, help='the gwt-books log (tab-separated)')
    sb.add_argument('--kind', default='sweep', choices=KINDS)

    c = sub.add_parser('claim', help='take the best due task for a lane; exit 1 if none is due')
    c.add_argument('--lane', required=True, help='lane name; recorded on the row')
    c.add_argument('--kind', choices=KINDS); c.add_argument('--source')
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
    rep.add_argument('--limit', type=int, default=20)

    sub.add_parser('stats', help='counts by status, kind, source and lane')
    pair = sub.add_parser('ready-pair', help='rank a local readiness snapshot, without claiming or changing the queue')
    pair.add_argument('snapshot', help='local JSON snapshot, not a queue file')
    args = p.parse_args(argv)
    parsing = False
    if args.cmd == 'ready-pair':
        return run_ready_pair(args.snapshot)

    def refuse(rows, why):
        sys.stderr.write(f'gwt-queue: {why}\n')
        return rows, 2

    if args.cmd == 'add':
        if bool(args.jsonl) == bool(args.person):
            p.error('add needs exactly one of --person and --jsonl')
        if args.retry_failed and not args.dedupe:
            p.error('--retry-failed only means something with --dedupe')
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
            for row in add_rows(rows, wanted, args.dedupe, args.retry_failed):
                print_row(row)
            return rows, 0
        return with_queue(args.queue, add_fn)

    if args.cmd == 'seed':
        try:
            with open(args.dump, encoding='utf-8') as fh:
                tasks = frontier(json.load(fh), args.root, args.max_gen, dead_from_gen=args.dead_from_gen)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            p.error(f'seed: {e}')
        batch = [json.dumps(t, ensure_ascii=False) for t in tasks]

        def seed_fn(rows):
            for row in add_rows(rows, read_jsonl(batch, rows), True, False):
                print_row(row)
            return rows, 0
        return with_queue(args.queue, seed_fn)

    if args.cmd == 'seed-books':
        counts = collections.Counter()
        no_pending = False

        def seed_books_fn(rows):
            nonlocal no_pending
            try:
                tasks, empty_books = scan_book_tasks(args.log, args.kind)
            except ValueError as e:
                raise _SeedLogError(str(e)) from None
            batch = [json.dumps(tk, ensure_ascii=False) for tk in tasks]
            if not batch and (not empty_books or (not rows and not os.path.exists(args.queue))):
                no_pending = True
                return rows, 1
            wanted = zip(tasks, read_jsonl(batch, rows))
            counts.update(row['status'] for row in seed_book_rows(rows, wanted, empty_books, args.max_tries))
            return rows, 0 if batch or counts else 1

        try:
            code = with_queue(args.queue, seed_books_fn, seed_source=args.log)
        except _SeedLogError as e:
            p.error(f'seed-books: {e}')
        except QueueSyncError:
            sys.stderr.write('gwt-queue: seed-books: queue updated, but directory sync failed\n')
            return 3
        except (OSError, ValueError):
            p.error('seed-books: cannot access queue state')
        if no_pending:
            print('seed-books: no pending images in the log, nothing to queue')
        else:
            print('seed-books: ' + ', '.join(f'{status}={counts[status]}' for status in STATUS))
        return code

    if args.cmd == 'claim':
        def claim_fn(rows):
            reopen_stale(rows, args.max_tries)
            now = datetime.datetime.now(datetime.timezone.utc)
            due = sorted((r for r in rows if claimable(r, now, args.kind, args.source)), key=by_priority)
            if not due:
                return rows, 1
            r = due[0]
            r['status'], r['lane'], r['claimed_at'] = 'claimed', clean(args.lane), utc_iso(now)
            r['lease_until'] = utc_iso(now + datetime.timedelta(minutes=args.lease_minutes))
            r['token'] = uuid.uuid4().hex[:12]
            r['tries'] = str(as_int(r['tries']) + 1)
            print_row(r)
            return rows, 0
        return with_queue(args.queue, claim_fn)

    if args.cmd == 'renew':
        def renew_fn(rows):
            r, why = owned(rows, args.id, args.token, 'renew')
            if r is None:
                return refuse(rows, why)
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
        with_queue(args.queue, read_only, write=args.cmd in ('report', 'stats'))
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
