"""daily: one report of a day's work across the shared logs.

Every agent already writes what it does: searches to the [ledger](../ledger.md), images read
to the [coverage log](../coverage.md), clues to the [clue register](../clues.md). `daily`
reads the three files and prints a single compact report of one day, so the evening message
is one message, not one per agent.

Standard library only. It never touches the tree or the network.

    gwt report daily [--date YYYY-MM-DD] [--ledger L.tsv] [--coverage C.tsv] [--clues K.tsv]
                     [--agent NAME] [--lang es|en] [--json]

At least one log is required. A row belongs to the day when its date column starts with it
(a datetime belongs to its day). `--agent` keeps one agent's rows. Exit 0 with activity to
report, 1 when the day shows nothing, 2 on bad input.
"""
import csv, datetime, json, re
from collections import Counter

from gwt_report import fold

POSITIVE = ('hit', 'found', 'hallazgo')
ALERT_KINDS = ('marriage', 'boda', 'matrimonio', 'child', 'hijo')
ALERT_PAGES = 3
DATE_SHAPE = re.compile(r'\d{4}-\d{2}-\d{2}$')

WORDS = {
    'es': {'title': 'Informe del {}', 'searches': 'Búsquedas', 'readings': 'Lecturas',
           'clues': 'Indicios nuevos', 'alerts': 'Alertas', 'images_in': '{0} en {1}',
           'image': ('imagen', 'imágenes'), 'book': ('libro', 'libros'),
           'appearances': '{} apariciones', 'none': 'Sin actividad el {}.'},
    'en': {'title': 'Report for {}', 'searches': 'Searches', 'readings': 'Readings',
           'clues': 'New clues', 'alerts': 'Alerts', 'images_in': '{0} in {1}',
           'image': ('image', 'images'), 'book': ('book', 'books'),
           'appearances': '{} appearances', 'none': 'No activity on {}.'},
}


def plural(w, n, what):
    one, many = w[what]
    return f'{n} {one}' if n == 1 else f'{n} {many}'


def read_tsv(path):
    with open(path, encoding='utf-8', newline='') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
        rd = csv.DictReader(f, delimiter='\t')
        if not rd.fieldnames:
            raise ValueError(f'{path}: empty file')
        return list(rd)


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
    pages, display = {}, {}
    for r in all_rows:
        if (r.get('date') or '')[:10] > date:
            continue
        key = fold(r['person'])
        pages.setdefault(key, set()).add((fold(r['book']), r['ark'], r['image']))
        display.setdefault(key, r['person'])
    alerts = []
    today_pages = {}
    for r in today_rows:
        key = fold(r['person'])
        today_pages.setdefault(key, set()).add((fold(r['book']), r['ark'], r['image']))
    for key, got in today_pages.items():
        total = len(pages[key])
        if total - len(got) < ALERT_PAGES <= total:
            alerts.append({'person': display[key], 'appearances': total, 'kind': ''})
    for r in today_rows:
        if fold(r['kind']) in ALERT_KINDS:
            alerts.append({'person': r['person'], 'appearances': 0, 'kind': r['kind']})
    return alerts


def collect_ledger(args, date):
    rows = day_rows(read_tsv(args.ledger), date, args.agent)
    return {'total': len(rows), 'by_result': dict(Counter(r['result'] for r in rows)),
            'findings': [{'person': r['person_label'], 'source': r['source'], 'query': r['query']}
                         for r in rows if r['result'] in POSITIVE]}


def collect_coverage(args, date):
    rows = day_rows(read_tsv(args.coverage), date, args.agent)
    return {'images': len(rows), 'books': dict(Counter(r['libro'] for r in rows)),
            'findings': [{'book': r['libro'], 'image': r['vue_imagen'], 'place': r['comuna'],
                          'years': r['años']} for r in rows if r['hallazgo_o_vacio'] == 'hallazgo']}


def collect_clues(args, date):
    all_rows = read_tsv(args.clues)
    rows = day_rows(all_rows, date, args.agent)
    return {'new': len(rows), 'alerts': clue_alerts(all_rows, rows, date)}


def run(args):
    if not (args.ledger or args.coverage or args.clues):
        raise ValueError('daily needs at least one of --ledger, --coverage or --clues')
    if args.lang not in WORDS:
        raise ValueError(f'--lang {args.lang}: es or en')
    date = args.date or datetime.date.today().isoformat()
    if not DATE_SHAPE.fullmatch(date):
        raise ValueError(f'--date {date}: YYYY-MM-DD')
    out = {'date': date}
    for name, collect in (('ledger', collect_ledger), ('coverage', collect_coverage), ('clues', collect_clues)):
        if getattr(args, name):
            out[name] = collect(args, date)
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print_text(WORDS[args.lang], out)
    activity = (out.get('ledger', {}).get('total', 0) + out.get('coverage', {}).get('images', 0)
                + out.get('clues', {}).get('new', 0))
    return 0 if activity else 1


def print_text(w, out):
    lines = [w['title'].format(out['date'])]
    if 'ledger' in out and out['ledger']['total']:
        l = out['ledger']
        parts = ', '.join(f'{n} {k}' for k, n in sorted(l['by_result'].items(), key=lambda kv: -kv[1]))
        lines.append(f"{w['searches']}: {l['total']} ({parts})")
        for f in l['findings']:
            lines.append(f"  {f['person']} — {f['source']} ({f['query']})")
    if 'coverage' in out and out['coverage']['images']:
        c = out['coverage']
        lines.append(f"{w['readings']}: " + w['images_in'].format(
            plural(w, c['images'], 'image'), plural(w, len(c['books']), 'book')))
        for b, n in sorted(c['books'].items()):
            lines.append(f'  {b}: {n}')
        for f in c['findings']:
            lines.append(f"  {f['book']} {f['image']} ({f['place']} {f['years']})")
    if 'clues' in out and out['clues']['new']:
        lines.append(f"{w['clues']}: {out['clues']['new']}")
        for a in out['clues']['alerts']:
            what = a['kind'] or w['appearances'].format(a['appearances'])
            lines.append(f"  {w['alerts']}: {a['person']} ({what})")
    if len(lines) == 1:
        lines.append(w['none'].format(out['date']))
    print('\n'.join(lines))
