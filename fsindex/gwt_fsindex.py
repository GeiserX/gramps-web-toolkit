#!/usr/bin/env python3
"""gwt-fsindex: query an exported index by the parents, offline, standard library only.

An index export (the open FamilySearch indexes, a parish index, a CSV passed round as TSV) lists one act per
row with the child and both parents. Searched by the parents it answers two things at once: which children of
the couple are already indexed, and where a child is probably missing, because siblings on a baptism index
tend to arrive every one to three years.

  gwt-fsindex INDEX.tsv --padre "Tibo Arnal" --madre "Rosa Miral" [--hueco-meses 36] [--variantes VARIANTES.json] [--json]

INDEX.tsv has a header and the columns given, surname, father, mother, date_iso (YYYY or YYYY-MM-DD), type,
place, ref; only given, father, mother and date_iso are required. Names match without case or accents, on the
first given name and the first surname, so a hit is a lead to verify against the act, never a match.

With --variantes (a JSON object of surname: [spellings], the format of gwt-fulltext --table and gwt-fetch
variants --file) a parent also matches when the index spells the surname as one of its listed variants; the
given name still has to match. The table stays outside the repository.

The children found print ordered by date. Two siblings more than --hueco-meses apart (default 36) leave a gap
worth a search ("hueco: posible hijo no indexado"), and two less than nine months apart cannot both be right
("revisar fechas"). Exit 0 with children found, 1 when the couple has none in the index, 2 on input it cannot
use. Offline: it reads the file and nothing else, and writes nothing.
"""
import argparse, csv, datetime, json, os, sys, unicodedata

COLUMNS = ('given', 'surname', 'father', 'mother', 'date_iso', 'type', 'place', 'ref')
REQUIRED = ('given', 'father', 'mother', 'date_iso')
GAP_MONTHS = 36
MIN_MONTHS = 9

def norm(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text or '') if unicodedata.category(c) != 'Mn').casefold()

def key_name(text):
    parts = norm(text).split()
    return (parts[0], parts[1] if len(parts) > 1 else '') if parts else ('', '')

def year_of(date_iso):
    try:
        return int((date_iso or '')[:4])
    except ValueError:
        return None

def months_of(date_iso):
    try:
        d = datetime.date.fromisoformat(date_iso)
        return d.year * 12 + d.month
    except ValueError:
        y = year_of(date_iso)
        return y * 12 + 6 if y else None

def read_index(path):
    if not os.path.exists(path):
        print(f'gwt-fsindex: {path}: no such file', file=sys.stderr)
        return None
    with open(path, encoding='utf-8', newline='') as fh:  # skipcq: PTC-W6004
        rows = list(csv.DictReader(fh, delimiter='\t'))
    if not rows:
        print(f'gwt-fsindex: {path}: a header with no rows', file=sys.stderr)
        return None
    missing = [c for c in REQUIRED if c not in rows[0]]
    if missing:
        print(f'gwt-fsindex: {path}: missing column(s): {", ".join(missing)}', file=sys.stderr)
        return None
    return rows

def read_variants(path):
    """The spellings table: {surname: [spellings]}, or None after printing why it cannot be used."""
    try:
        with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f'gwt-fsindex: {path}: {exc}', file=sys.stderr)
        return None
    if not isinstance(data, dict) or not all(isinstance(v, list) and all(isinstance(x, str) for x in v) for v in data.values()):
        print(f'gwt-fsindex: {path}: want a JSON object of surname: [spellings]', file=sys.stderr)
        return None
    return data

def same_person(row_name, query, variants):
    """The first given name is equal and the first surname is the query's or one of its listed variants."""
    rg, rs = key_name(row_name)
    qg, qs = key_name(query)
    if rg != qg:
        return False
    if rs == qs:
        return True
    return rs in {norm(v).strip() for k, vs in (variants or {}).items() if norm(k).strip() == qs for v in vs}

def children_of(rows, padre, madre, variants=None):
    out = []
    for row in rows:
        if same_person(row.get('father'), padre, variants) and same_person(row.get('mother'), madre, variants):
            out.append(row)
    out.sort(key=lambda r: (months_of(r.get('date_iso')) or 0, r.get('given') or ''))
    return out

def gaps(children, hueco_meses):
    notes = []
    prev = None
    for row in children:
        m = months_of(row.get('date_iso'))
        if prev is not None and m is not None:
            diff = m - prev[0]
            if diff > hueco_meses:
                notes.append(('hueco', diff, prev[1], row))
            elif 0 <= diff < MIN_MONTHS:
                notes.append(('revisar', diff, prev[1], row))
        if m is not None:
            prev = (m, row)
    return notes

def line(row):
    return (f"{row.get('date_iso')}\t{row.get('given', '')} {row.get('surname', '')}".rstrip() +
            f"\t{row.get('type', '')}\t{row.get('place', '')}\t{row.get('ref', '')}".rstrip())

def main(argv=None):
    p = argparse.ArgumentParser(prog='gwt-fsindex', description=__doc__.splitlines()[0])
    p.add_argument('index', help='the index TSV (given, surname, father, mother, date_iso, type, place, ref)')
    p.add_argument('--padre', required=True, help='the father, as "given surname"')
    p.add_argument('--madre', required=True, help='the mother, as "given surname"')
    p.add_argument('--hueco-meses', type=int, default=GAP_MONTHS, help='a sibling gap wider than this is a lead (default 36)')
    p.add_argument('--variantes', help='a JSON file of surname: [spellings]; a parent also matches under a listed spelling')
    p.add_argument('--json', action='store_true')
    args = p.parse_args(argv)
    rows = read_index(args.index)
    if rows is None:
        return 2
    if args.hueco_meses < MIN_MONTHS:
        print(f'gwt-fsindex: --hueco-meses under {MIN_MONTHS} hides real gaps', file=sys.stderr)
        return 2
    variants = None
    if args.variantes:
        variants = read_variants(args.variantes)
        if variants is None:
            return 2
    children = children_of(rows, args.padre, args.madre, variants)
    if args.json:
        import json
        print(json.dumps({'hijos': [dict(r) for r in children],
                          'avisos': [{'tipo': t, 'meses': d, 'antes': a.get('date_iso'), 'despues': b.get('date_iso')}
                                     for t, d, a, b in gaps(children, args.hueco_meses)]}, ensure_ascii=False, indent=1))
        return 0 if children else 1
    for row in children:
        print(line(row))
    for tipo, diff, antes, despues in gaps(children, args.hueco_meses):
        if tipo == 'hueco':
            print(f"hueco {antes.get('date_iso')}..{despues.get('date_iso')} ({diff} meses): posible hijo no indexado")
        else:
            print(f"revisar fechas: {diff} meses entre {antes.get('date_iso')} y {despues.get('date_iso')}")
    return 0 if children else 1  # 1: the couple has no children in the index

if __name__ == '__main__':
    sys.exit(main())
