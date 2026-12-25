"""Offline, read-only batch of estimated birth years for every deceased person without a dated Birth, in the
tree and not only among the direct ancestors. One row per person: the year, a range, the rule, a confidence and
the Gramps ids it came from, so whoever writes can apply it as a marked estimate. Nothing here writes to a tree."""
import csv
import io
import json
import re
import tempfile
from pathlib import Path
import gwt_report as R
import gwt_estimated_years as E

RULE_CONFIDENCE = {'baptism': ('high', 1, 0), 'age-in-act': ('high', 1, 1), 'siblings': ('medium', 5, 5),
                   'marriage-25': ('medium', 7, 7), 'child-25': ('low', 20, 10), 'parents-30': ('low', 15, 15),
                   'padrino': ('low', 45, 0), 'event-25': ('low', 10, 10)}
MIN_PARENT_GAP = 14


def kind_of(event):
    return R.text_of(event.get('type'))


def gid(item):
    return item.get('gramps_id') or item.get('handle')


def event_ids(T, people, types):
    found = [(y, gid(e)) for p in people for e, y in E.own_events(T, p) if y and kind_of(e) in types]
    return [i for _, i in sorted(found)]


def marriage_ids(T, person):
    found = []
    for fh in person.get('family_list') or []:
        for ref in (T['families'].get(fh) or {}).get('event_ref_list') or []:
            event = T['events'].get(ref.get('ref'))
            if event and kind_of(event) == 'Marriage' and R.year_of(event):
                found.append((R.year_of(event), gid(event)))
    return [i for _, i in sorted(found)]


def median_ids(T, people, types):
    """One event per person, the earliest dated one, as born_years counts them; then the one or two events in the
    middle of that sorted list give the median year."""
    found = []
    for p in people:
        own = sorted((y, gid(e)) for e, y in E.own_events(T, p) if y and kind_of(e) in types)
        if own:
            found.append(own[0])
    found.sort()
    mid = {(len(found) - 1) // 2, len(found) // 2}
    return [found[i][1] for i in sorted(mid)] if found else []


def sources(T, person, rule):
    """Gramps ids of the events behind the rule: the person's own, or the relatives' birth or baptism events."""
    born = ('Birth',) + E.BAPTISM_TYPES
    ids = {'baptism': lambda: event_ids(T, [person], E.BAPTISM_TYPES),
           'age-in-act': lambda: [gid(E.age_in_act(T, person)[0])],
           'siblings': lambda: median_ids(T, E.siblings(T, person), born),
           'child-25': lambda: event_ids(T, E.children(T, person), born),
           'parents-30': lambda: event_ids(T, E.parents(T, person), ('Birth',)),
           'padrino': lambda: [gid(e) for e, _ in sorted(E.godparent_events(T, person), key=lambda p: p[1])],
           'marriage-25': lambda: marriage_ids(T, person)}
    anything = tuple(kind_of(e) for e, y in E.own_events(T, person) if y)
    return ids.get(rule, lambda: event_ids(T, [person], anything))()


def conflict(T, person, year):
    """Why a derived year cannot hold: after an own dated event, fewer than 14 years after a dated parent, after
    the father's death, too late for a dated child, or more than a lifespan before the burial."""
    own = [y for _, y in E.own_events(T, person) if y]
    if own and year > min(own):
        return 'after-own-event'
    for p in E.parents(T, person):
        born = E.dated(T, p, ('Birth',))
        if born and year - min(born) < MIN_PARENT_GAP:
            return 'parent-too-close'
    dad = E.father(T, person)
    gone = E.dated(T, dad, ('Death',) + E.BURIAL_TYPES) if dad else []
    if gone and year > min(gone) + E.POSTHUMOUS_YEARS:
        return 'after-father-death'
    kids = E.born_years(T, E.children(T, person))
    if kids and year > min(kids) - MIN_PARENT_GAP:
        return 'after-child-birth'
    burial = E.dated(T, person, E.BURIAL_TYPES)
    if burial and min(burial) - year > E.MAX_AGE:
        return 'too-old-at-burial'
    return None


def has_undated_birth(T, person):
    return any(kind_of(e) == 'Birth' and not y for e, y in E.own_events(T, person))


def has_dated_birth(T, person):
    """A Birth with a date is dated even when its year cannot be read as a Gregorian one (a Republican date with
    no serial day): an estimate must not stand in for it."""
    return any(kind_of(e) == 'Birth' and R.written_year(e) for e, _ in E.own_events(T, person))


def person_entry(T, person, view=None):
    if person.get('private') or has_dated_birth(T, person):
        return None
    T = view if view is not None else E.report_view(T)
    person = T['people'][person['handle']]
    if 'Birth' in person['_withheld_vitals']:
        return None
    cands = E.birth_candidates(T, person)
    chosen = E.first_rule(cands, E.BIRTH_RULES)
    if not chosen or not E.known_deceased(T, person, dict(birth=dict(year=chosen[1]))):
        return None
    rule, year = chosen
    conf, low, high = RULE_CONFIDENCE[rule]
    why = conflict(T, person, year)
    return dict(person=gid(person), birth_year=year, range=[year - low, year + high], rule=rule,
                confidence='conflict' if why else conf, conflict=why,
                action='fill-date' if has_undated_birth(T, person) else 'create-event', sources=sources(T, person, rule),
                others={r: y for r, y in cands.items() if r != rule})


RANKS = {'conflict': 0, 'low': 1, 'medium': 2, 'high': 3}


def report(T, min_confidence='low'):
    """All rows at or above min_confidence (low keeps everything, conflicts included); counts follow the filter."""
    if min_confidence not in RANKS or min_confidence == 'conflict':
        raise ValueError('--min-confidence is low, medium or high')
    view = E.report_view(T)
    rows = [r for r in (person_entry(T, p, view) for p in T['people'].values()) if r]
    rows = [r for r in rows if min_confidence == 'low' or RANKS[r['confidence']] >= RANKS[min_confidence]]
    rows.sort(key=lambda r: r['person'])
    by_conf, by_rule = {}, {}
    for r in rows:
        by_conf[r['confidence']] = by_conf.get(r['confidence'], 0) + 1
        by_rule[r['rule']] = by_rule.get(r['rule'], 0) + 1
    return dict(schema_version=1, scope='estimated birth years, deceased people with no dated Birth; never a fact', min_confidence=min_confidence,
                total_people=len(T['people']), covered=len(rows), by_confidence=by_conf, by_rule=by_rule,
                rules={r: E.RULE_TEXT[r] for r in E.BIRTH_RULES}, rows=rows)


def death_act_year(T, person):
    """Year of a dated Death event that carries a citation, or None."""
    years = [y for e, y in E.own_events(T, person) if y and kind_of(e) == 'Death' and e.get('citation_list')]
    return min(years) if years else None


def server_rows(T, rows, max_year=1920):
    """Rows the writer accepts: a cited Death dated up to max_year, and a source event; conflicts stay out."""
    T = E.report_view(T)
    by_id = {gid(p): p for p in T['people'].values()}
    if len(by_id) != len(T['people']):
        raise ValueError('duplicate person id')
    out = []
    for r in rows:
        year = death_act_year(T, by_id[r['person']])
        if year and year <= max_year and r['sources'] and r['confidence'] != 'conflict':
            out.append(r)
    return out


def csv_batches(rows, size=40):
    """CSV text per batch of at most size rows: person, field, year, rule, supporting event id."""
    out = []
    for i in range(0, len(rows), size):
        stream = io.StringIO(newline='')
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(['id_persona', 'campo', 'anio_estimado', 'regla', 'id_evento'])
        for row in rows[i:i + size]:
            writer.writerow([row['person'], 'Birth', row['birth_year'], row['rule'], row['sources'][0]])
        out.append(stream.getvalue())
    return out


def write_batches(directory, batches):
    directory.mkdir(parents=True, exist_ok=True)
    existing = {path for path in directory.glob('lote-*.csv') if re.fullmatch(r'lote-[0-9]{3,}\.csv', path.name)}
    for n, text in enumerate(batches, 1):
        target = directory / f'lote-{n:03d}.csv'
        with tempfile.NamedTemporaryFile('w', dir=directory, encoding='utf-8', delete=False) as stream:
            temp = Path(stream.name)
            try:
                stream.write(text)
                stream.close()
                temp.replace(target)
            finally:
                temp.unlink(missing_ok=True)
        existing.discard(target)
    for old in sorted(existing):
        if old.is_file() and not old.is_symlink():
            old.unlink()


def run(args):
    T = R.load(R.local_path(args.dump))
    result = report(T, args.min_confidence)
    if args.csv_dir:
        write_batches(Path(args.csv_dir), csv_batches(server_rows(T, result['rows'])))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
