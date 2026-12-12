#!/usr/bin/env python3
"""gwt-fr-branches (example): the French gaps of a tree, one section per surname branch.

  gwt-check dump tree.json
  gwt-leads tree.json --archives builtin:fr --format json > leads.jsonl
  python3 gwt_fr_branches.py tree.json leads.jsonl [--ledger ledger.tsv] > fr-branches.md

It keeps the gaps whose record sits in France, says which French register holds that record (the parish register
before 1793, the état civil and its tables décennales from 1793), drops the people the ledger already has a search
for, and groups what is left by first surname, best gwt-leads priority first. The order, the archive and the living
hold come from gwt-leads; this adds no score of its own. It never calls a site and never writes to the tree.

A person who is private or may be living (the shared rule in gwt_core.rules) is always held back, even when
gwt-leads ran with --include-living: their ids go to stderr, never their names. The output names the people of
your tree, so keep it private like the dump.

Exit 0 with a worksheet (it may say there is nothing to search), 2 on unreadable input.
"""
import argparse
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _pkg in ('core', 'leads', 'ledger'):  # a clone: the tools live in sibling folders of examples/
    sys.path.insert(0, os.path.join(HERE, '..', '..', _pkg))

import gwt_leads as leads  # noqa: E402
import gwt_ledger as ledger  # noqa: E402
from gwt_core import rules  # noqa: E402

CIVIL_START = 1793  # the état civil and the tables décennales start here; earlier acts are in the parish registers


def france_names():
    """The folded names the shipped catalogue gives France (its country row), so no name is hard-coded here."""
    rows = leads.read_catalogue(os.path.join(leads.catalogue_dir(), 'FR.tsv'))
    return frozenset(n for r in rows if r['match_level'] == 'country' for n in r['names'])


def register(y):
    """Which French register holds a record of year y."""
    if not y:
        return 'year unknown: start with the tables décennales of the commune'
    if y < CIVIL_START:
        return f'parish register (baptêmes, mariages, sépultures), about {y}'
    return f'état civil act, about {y}; tables décennales {y - (y - CIVIL_START) % 10}-{y - (y - CIVIL_START) % 10 + 9}'


def record_place(T, p, gap):
    """(place chain, year) of the record a gap asks for; with no place on it, the first own event with a place."""
    ev = leads.gap_event(T, p, gap)
    y = leads.year(ev) if ev else None
    if ev and ev.get('place') and not ev.get('private'):
        return leads.place_chain(T, ev['place']), y
    for r in p.get('event_ref_list') or []:
        e = T['events'].get(r.get('ref')) or {}
        if r.get('role') in (None, '', 'Primary') and e.get('place') and not e.get('private'):
            return leads.place_chain(T, e['place']), y
    return [], y


def searched(path):
    """person key -> live ledger rows (void rows and the rows they retract do not count)."""
    out = collections.defaultdict(list)
    for r in ledger.live(ledger.read_rows(path)) if path else []:
        out[ledger.key(r['person_key'])].append(r)
    return out


def worksheet(dump, lead_rows, ledger_path=None, this_year=None):
    """(markdown, held ids). lead_rows are gwt-leads --format json rows."""
    T = leads.load(dump)
    ix = rules.Index(T)
    by_id = {p.get('gramps_id'): p for p in T['people'].values()}
    fr = france_names()
    done = searched(ledger_path)
    held, logged, other = set(), set(), 0
    branches = collections.defaultdict(list)
    for row in lead_rows:
        p = by_id.get(row.get('person'))
        if not p:
            other += 1
            continue
        if p.get('private') or rules.possibly_living(p, ix, this_year=this_year)[0]:
            held.add(row['person'])
            continue
        chain, y = record_place(T, p, row.get('gap') or row.get('kind') or '')
        if not any(leads.fold(level) in fr for level in chain):
            other += 1
            continue
        if done.get(ledger.key(row['person'])):
            logged.add(row['person'])
            continue
        where = row.get('where') or {}
        surname = leads.given_surname(p)[1] or '(no surname)'
        branches[rules.fold(surname)].append(dict(
            priority=row.get('priority', 0), person=row['person'], label=row.get('label', ''), surname=surname,
            what=row.get('what', ''), place=', '.join(chain[:2]), record=register(y),
            archive=' '.join(x for x in (where.get('archive', ''), where.get('url', '')) if x)
            or 'no archive row: run gwt-leads with --archives builtin:fr or your own file'))
    for rows in branches.values():
        rows.sort(key=lambda r: (-r['priority'], r['person']))
    order = sorted(branches.values(), key=lambda rows: (-rows[0]['priority'], rows[0]['surname']))
    gaps = sum(len(rows) for rows in order)
    out = [f'# French branches: {gaps} gaps in {len(order)} surnames', '',
           f'Held back (private or possibly living): {len(held)}. Already in the ledger: {len(logged)}. '
           f'Not in France or not in the dump: {other}.', '']
    for rows in order:
        out += [f'## {rows[0]["surname"]} ({len(rows)})', '',
                '| Priority | Person | Gap | Place | Record | Archive |', '|---|---|---|---|---|---|']
        out += ['| %s |' % ' | '.join(str(r[k]).replace('|', '/') for k in
                                      ('priority', 'person', 'what', 'place', 'record', 'archive'))
                for r in rows]
        out.append('')
    return '\n'.join(out), sorted(held)


def read_leads(path):
    with open(path, encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('dump', help='a gwt-check dump or gwt-apply snapshot')
    ap.add_argument('leads', help='gwt-leads --format json output, one JSON object per line')
    ap.add_argument('--ledger', help='a gwt-ledger file: people with a live search there are left out')
    args = ap.parse_args(argv)
    try:
        text, held = worksheet(args.dump, read_leads(args.leads), args.ledger)
    except (OSError, ValueError, KeyError, leads.BadInput) as exc:
        print(f'gwt-fr-branches: {exc}', file=sys.stderr)
        return 2
    if held:
        print(f'gwt-fr-branches: held back {len(held)}: {" ".join(held[:20])}'
              + (f' and {len(held) - 20} more' if len(held) > 20 else ''), file=sys.stderr)
    print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
