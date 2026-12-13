"""daily: one report of a day's work across the shared logs.

Every agent already writes what it does: searches to the [ledger](../ledger.md), images read
to the [coverage log](../coverage.md), clues to the [clue register](../clues.md), work to the
[queue](../queue.md). `daily` reads the four files and prints a single compact report of one
day, so the evening message is one message, not one per agent.

Standard library only. It never touches the tree or the network.

    gwt report daily [--date YYYY-MM-DD] [--ledger L.tsv] [--coverage C.tsv] [--clues K.tsv]
                     [--queue Q.tsv] [--agent NAME] [--lang es|en] [--json]

At least one log is required. A row belongs to the day when its date column starts with it
(a datetime belongs to its day). `--agent` keeps one agent's rows. The queue section is state,
not day activity: counts by status and the open tasks due now, highest priority first (at most
five in the text). Exit 0 with anything to report, 1 when the day shows nothing, 2 on bad input.
"""
import csv, datetime, json, re
from collections import Counter

from gwt_report import fold

POSITIVE = ('hit', 'found', 'hallazgo')
ALERT_KINDS = ('marriage', 'boda', 'matrimonio', 'child', 'hijo')
ALERT_PAGES = 3
DATE_SHAPE = re.compile(r'\d{4}-\d{2}-\d{2}$')
# the ledger's columns (ledger/gwt_ledger.py COLUMNS): an older ledger has the first eight or nine in its header
LEDGER_COLUMNS = ('person_key', 'person_label', 'source', 'query', 'date', 'result', 'evidence', 'agent',
                  'next_date', 'control')

WORDS = {
    'es': {'title': 'Informe del {}', 'searches': 'Búsquedas', 'readings': 'Lecturas',
           'clues': 'Indicios nuevos', 'alerts': 'Alertas', 'images_in': '{0} en {1}',
           'image': ('imagen', 'imágenes'), 'book': ('libro', 'libros'),
           'queue': 'Cola', 'due': 'pendientes ahora',
           'appearances': '{} apariciones', 'none': 'Sin actividad el {}.'},
    'en': {'title': 'Report for {}', 'searches': 'Searches', 'readings': 'Readings',
           'clues': 'New clues', 'alerts': 'Alerts', 'images_in': '{0} in {1}',
           'image': ('image', 'images'), 'book': ('book', 'books'),
           'queue': 'Queue', 'due': 'due',
           'appearances': '{} appearances', 'none': 'No activity on {}.'},
}


def plural(w, n, what):
    one, many = w[what]
    return f'{n} {one}' if n == 1 else f'{n} {many}'


def read_ledger(path, required):
    """The ledger read as gwt-ledger reads it: fields are literal (a quote is text, never CSV syntax), and an older
    header of eight or nine columns takes rows with the later columns."""
    with open(path, encoding='utf-8-sig', newline='') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
        table = [line.rstrip('\r\n').split('\t') for line in f if line.strip('\r\n')]
    header = table[0] if table else []
    if len(set(header)) != len(header) or not set(required) <= set(header):
        raise ValueError('invalid log columns')
    names = list(LEDGER_COLUMNS) if header == list(LEDGER_COLUMNS[:len(header)]) else header
    rows = []
    for parts in table[1:]:
        if not len(header) <= len(parts) <= len(names):
            raise ValueError('invalid log row')
        rows.append(dict(zip(names, parts + [''] * (len(names) - len(parts)))))
    return rows


def read_tsv(path, required):
    with open(path, encoding='utf-8-sig', newline='') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
        rd = csv.DictReader(f, delimiter='\t')
        if not rd.fieldnames or len(set(rd.fieldnames)) != len(rd.fieldnames) or not set(required) <= set(rd.fieldnames):
            raise ValueError('invalid log columns')
        rows = list(rd)
        if any(None in row or None in row.values() for row in rows):
            raise ValueError('invalid log row')
        return rows


def read_queue(path, required):
    """The queue read as gwt-queue writes it: fields joined by tabs, a quote is text, never CSV syntax."""
    with open(path, encoding='utf-8-sig', newline='') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
        table = [line.rstrip('\r\n').split('\t') for line in f if line.strip('\r\n')]
    header = table[0] if table else []
    if len(set(header)) != len(header) or not set(required) <= set(header):
        raise ValueError('invalid log columns')
    if any(len(parts) != len(header) for parts in table[1:]):
        raise ValueError('invalid log row')
    return [dict(zip(header, parts)) for parts in table[1:]]


def day_rows(rows, date, agent):
    out = []
    for r in rows:
        stamp = r.get('date') or r.get('fecha') or ''
        if not stamp.startswith(date):
            continue
        if agent and (r.get('agent') or r.get('agente') or '').strip().lower() != agent.lower():
            continue
        out.append(r)
    return out


def clue_alerts(all_rows, today_rows, date):
    """People who reach ALERT_PAGES appearances with a clue from today, and today's
    marriage/child clues. The count is over the file up to the report's day: a page counts
    once, and a clue of a later day does not fire the alert early."""
    pages, earlier, display = {}, {}, {}
    for r in all_rows:
        if (r.get('date') or '')[:10] > date:
            continue
        key = fold(r['person'])
        page = (fold(r['book']), r['ark'], r['image'])
        pages.setdefault(key, set()).add(page)
        if r['date'][:10] < date:
            earlier.setdefault(key, set()).add(page)
        display.setdefault(key, r['person'])
    alerts = []
    today_pages = {}
    for r in today_rows:
        key = fold(r['person'])
        today_pages.setdefault(key, set()).add((fold(r['book']), r['ark'], r['image']))
    for key, got in today_pages.items():
        total = len(pages[key])
        if len(earlier.get(key, ())) < ALERT_PAGES <= total and got - earlier.get(key, set()):
            alerts.append({'person': display[key], 'appearances': total, 'kind': ''})
    for r in today_rows:
        if fold(r['kind']) in ALERT_KINDS:
            alerts.append({'person': r['person'], 'appearances': 0, 'kind': r['kind']})
    return alerts


def collect_ledger(args, date):
    rows = day_rows(read_ledger(args.ledger, ('date', 'result', 'person_label', 'source', 'query')), date, args.agent)
    return {'total': len(rows), 'by_result': dict(Counter(r['result'] for r in rows)),
            'findings': [{'person': r['person_label'], 'source': r['source'], 'query': r['query']}
                         for r in rows if r['result'] in POSITIVE]}


def collect_coverage(args, date):
    rows = day_rows(read_tsv(args.coverage, ('fecha', 'libro', 'vue_imagen', 'comuna', 'años', 'hallazgo_o_vacio')), date, args.agent)
    return {'images': len(rows), 'books': dict(Counter(r['libro'] for r in rows)),
            'findings': [{'book': r['libro'], 'image': r['vue_imagen'], 'place': r['comuna'],
                          'years': r['años']} for r in rows if r['hallazgo_o_vacio'] == 'hallazgo']}


def parse_iso(value):
    """ISO instant or bare date, read as UTC when it names no zone; empty or invalid -> None."""
    if not value:
        return None
    try:
        when = datetime.datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    return when.replace(tzinfo=datetime.timezone.utc) if when.tzinfo is None else when


def task_order(r):
    """Higher priority first, then the older task (q2 before q10); a negative priority never beats zero."""
    m = re.fullmatch(r'q(\d+)', r.get('id', ''))
    try:
        priority = int(r.get('priority') or 0)
    except ValueError:
        priority = 0
    return (-priority, 0 if m else 1, int(m.group(1)) if m else 0, r.get('id', ''))


def due_tasks(rows, now):
    """The open tasks whose next_at is empty or past, highest priority first."""
    due = []
    for r in rows:
        if r.get('status') != 'open':
            continue
        nxt = parse_iso(r.get('next_at', ''))
        if r.get('next_at') and nxt is None:
            raise ValueError('invalid next_at')
        if nxt and nxt > now:
            continue
        due.append(r)
    due.sort(key=task_order)
    return due


def collect_queue(args, now):
    rows = read_queue(args.queue, ('id', 'status', 'next_at'))
    due = due_tasks(rows, now)
    return {'total': len(rows), 'by_status': dict(Counter(r.get('status', '') for r in rows)),
            'due': [{'id': r.get('id', ''), 'person': r.get('person_label', ''), 'kind': r.get('kind', ''),
                     'source': r.get('source', ''), 'query': r.get('query', '')} for r in due]}


def collect_clues(args, date):
    all_rows = read_tsv(args.clues, ('date', 'person', 'book', 'ark', 'image', 'kind'))
    if args.agent:
        all_rows = [r for r in all_rows if (r.get('agent') or '').strip().lower() == args.agent.lower()]
    rows = day_rows(all_rows, date, args.agent)
    return {'new': len(rows), 'alerts': clue_alerts(all_rows, rows, date)}


def run(args):
    if not (args.ledger or args.coverage or args.clues or args.queue):
        raise ValueError('daily needs at least one of --ledger, --coverage, --clues or --queue')
    if args.lang not in WORDS:
        raise ValueError(f'--lang {args.lang}: es or en')
    date = args.date or datetime.date.today().isoformat()
    if not DATE_SHAPE.fullmatch(date):
        raise ValueError(f'--date {date}: YYYY-MM-DD')
    datetime.date.fromisoformat(date)
    out = {'date': date}
    for name, collect in (('ledger', collect_ledger), ('coverage', collect_coverage), ('clues', collect_clues)):
        if getattr(args, name):
            out[name] = collect(args, date)
    if args.queue:
        out['queue'] = collect_queue(args, datetime.datetime.now(datetime.timezone.utc))
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print_text(WORDS[args.lang], out)
    activity = (out.get('ledger', {}).get('total', 0) + out.get('coverage', {}).get('images', 0)
                + out.get('clues', {}).get('new', 0))
    return 0 if activity or out.get('queue', {}).get('total', 0) else 1


def ledger_lines(w, out):
    if 'ledger' not in out or not out['ledger']['total']:
        return []
    l = out['ledger']
    parts = ', '.join(f'{n} {k}' for k, n in sorted(l['by_result'].items(), key=lambda kv: -kv[1]))
    lines = [f"{w['searches']}: {l['total']} ({parts})"]
    lines.extend(f"  {f['person']} — {f['source']} ({f['query']})" for f in l['findings'])
    return lines


def coverage_lines(w, out):
    if 'coverage' not in out or not out['coverage']['images']:
        return []
    c = out['coverage']
    lines = [f"{w['readings']}: " + w['images_in'].format(
        plural(w, c['images'], 'image'), plural(w, len(c['books']), 'book'))]
    lines.extend(f'  {b}: {n}' for b, n in sorted(c['books'].items()))
    lines.extend(f"  {f['book']} {f['image']} ({f['place']} {f['years']})" for f in c['findings'])
    return lines


def queue_lines(w, out):
    if 'queue' not in out or not out['queue']['total']:
        return []
    q = out['queue']
    parts = ', '.join(f'{n} {k}' for k, n in sorted(q['by_status'].items(), key=lambda kv: -kv[1]))
    lines = [f"{w['queue']}: {q['total']} ({parts})"]
    lines.extend(f"  {w['due']}: {f['id']} {f['person']} — {f['source']} ({f['query']})" for f in q['due'][:5])
    return lines


def clue_lines(w, out):
    if 'clues' not in out or not out['clues']['new']:
        return []
    lines = [f"{w['clues']}: {out['clues']['new']}"]
    for a in out['clues']['alerts']:
        what = a['kind'] or w['appearances'].format(a['appearances'])
        lines.append(f"  {w['alerts']}: {a['person']} ({what})")
    return lines


def print_text(w, out):
    lines = [w['title'].format(out['date'])]
    for part in (ledger_lines, coverage_lines, queue_lines, clue_lines):
        lines.extend(part(w, out))
    if len(lines) == 1:
        lines.append(w['none'].format(out['date']))
    print('\n'.join(lines))
