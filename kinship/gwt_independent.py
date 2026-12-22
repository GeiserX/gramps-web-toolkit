#!/usr/bin/env python3
"""gwt-independent: how many independent acts stand behind a hypothesis. Two profiles of the same wedding (the
husband's index card and the wife's, or a parent's card that points at that wedding) are ONE clue, not two. A clue
from another relative's act, with another folio or act number, is another clue. Offline and read-only: it reads one
TSV and prints; it never touches a tree or a site.

  gwt-independent --clues clues.tsv [--json]

clues.tsv has a header and the columns hypothesis, ark, place, date, tipo, folio and nivel. `nivel` is acta (the act
was read) or indice (only the index card was seen). Clues of one hypothesis that share place, date (read as a
day, in ISO, "2 May 1805" or "2 mayo 1805", and 02/05/1805 as day first) and tipo are shown as one act, unless both
give a folio and the folios differ (f. 12 recto, 12r and 12 are one folio, 12r and 12v are two). Only a clue with
nivel acta checks a group: a folio on an index card tells acts apart, it proves nothing. A clue with an empty place,
date or tipo, or a date that cannot be read, is never grouped and never counted.

Different folios help tell clues apart but do not prove two originals: without the optional original_id column, one
place, day and tipo counts once. original_id names an original the reader has verified, not a copy or an index
card: copies with one ID count once, an ID whose copies disagree anywhere in the file, or two IDs at one ARK and
folio, count for nothing. A hypothesis is `corroborada` with two or more counted originals and `hipotesis` otherwise:
duplicates never lift a hypothesis to a certainty. Exit 0 when it printed, 2 on bad input."""
import argparse, csv, datetime, json, re, sys, unicodedata

COLUMNS = ('hypothesis', 'ark', 'place', 'date', 'tipo', 'folio', 'nivel')
NEED = 2
ORIGINAL_ID = re.compile(r'[a-z0-9][a-z0-9._:-]{0,127}', re.ASCII | re.IGNORECASE)


def fold(text):
    text = unicodedata.normalize('NFD', str(text or '').casefold())
    return ' '.join(''.join(c for c in text if not unicodedata.combining(c)).split())


def read_clues(path):
    with open(path, newline='', encoding='utf-8-sig') as fh:  # skipcq: PTC-W6004 - the file the user named
        reader = csv.DictReader(fh, delimiter='\t')
        missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f'{path}: missing columns {", ".join(missing)}')
        fields = reader.fieldnames
        if len(set(fields)) != len(fields):
            raise ValueError(f'{path}: a column name appears twice')
        explicit = 'original_id' in fields
        rows = []
        for row in reader:
            value = row.get('original_id')
            if explicit and (None in row or None in row.values()):  # a short or long row would shift the ID column
                raise ValueError(f'{path}: line {reader.line_num}: the row does not have one cell per column')
            value = (value or '').strip()
            if value and not ORIGINAL_ID.fullmatch(value):
                raise ValueError(f'{path}: line {reader.line_num}: invalid original_id')
            clean = {c: (row.get(c) or '').strip() for c in COLUMNS}
            if explicit:
                clean['original_id'] = value.lower()
            rows.append(clean)
        return rows


MONTHS = {'january': 1, 'jan': 1, 'enero': 1, 'ene': 1, 'february': 2, 'feb': 2, 'febrero': 2, 'march': 3, 'mar': 3,
          'marzo': 3, 'april': 4, 'apr': 4, 'abril': 4, 'abr': 4, 'may': 5, 'mayo': 5, 'june': 6, 'jun': 6, 'junio': 6,
          'july': 7, 'jul': 7, 'julio': 7, 'august': 8, 'aug': 8, 'agosto': 8, 'ago': 8, 'september': 9, 'sep': 9,
          'sept': 9, 'septiembre': 9, 'setiembre': 9, 'october': 10, 'oct': 10, 'octubre': 10, 'november': 11,
          'nov': 11, 'noviembre': 11, 'december': 12, 'dec': 12, 'diciembre': 12, 'dic': 12}


def iso_date(text):
    """The date as YYYY-MM-DD, or None when it cannot be read with certainty. Day first for 02/05/1805."""
    value = fold(text)
    if match := re.fullmatch(r'([0-9]{4})-([0-9]{1,2})-([0-9]{1,2})', value):
        year, month, day = map(int, match.groups())
    elif match := re.fullmatch(r'([0-9]{1,2})/([0-9]{1,2})/([0-9]{4})', value):
        day, month, year = map(int, match.groups())
    elif match := re.fullmatch(r'([0-9]{1,2}) (?:de )?([a-z]+)\.? (?:de )?([0-9]{4})', value):
        day, month, year = int(match[1]), MONTHS.get(match[2], 0), int(match[3])
    else:
        return None
    try:
        return datetime.date(year, month, day).isoformat()
    except ValueError:  # 31 February, day 0, month 13: a date that never existed is not read
        return None


TIPOS = {'boda': 'matrimonio', 'casamiento': 'matrimonio', 'marriage': 'matrimonio', 'wedding': 'matrimonio',
         'bautizo': 'bautismo', 'baptism': 'bautismo', 'defuncion': 'defuncion', 'muerte': 'defuncion',
         'death': 'defuncion', 'burial': 'entierro'}


def plain(text):
    """Folded, with every hyphen, dot or other mark read as a space: Saint-Arnoult and Saint Arnoult are one place."""
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', fold(text)).split())


def act_key(row):
    """(place, ISO date, tipo), or None when one of them is empty or the date cannot be read: such a clue is never
    grouped with another and never counted."""
    date = iso_date(row['date'])
    place, tipo = plain(row['place']), plain(row['tipo'])
    tipo = TIPOS.get(tipo, tipo)
    return (place, date, tipo) if place and date and tipo else None


FOLIO = re.compile(r'(?:(?:f|fol|folio)\s*)?(\d+)\s*(r|ro|recto|v|vo|vto|vuelto|verso)?')


def folio_ref(text):
    """(number, side) of a folio written only as a number, with or without f./fol./folio before it and r/ro/recto or
    v/vo/vto/vuelto/verso after it ('f. 12 recto', 'fº 12 r', '12 rº', '12v'); side is 'r', 'v' or None. None when
    anything else is written (a book or act number before the folio included): that is never cut down to a number."""
    m = FOLIO.fullmatch(' '.join(re.sub(r'[.,\u00ba\u00b0\u00aa]', ' ', fold(text)).split()))
    return (int(m.group(1)), m.group(2)[0] if m.group(2) else None) if m else None


def same_folio(a, b):
    """The same folio: equal numbers whose sides do not differ (12 and 12r are one folio, 12r and 12v are two), or,
    when either is not a plain folio, the same words once folded."""
    ra, rb = folio_ref(a), folio_ref(b)
    if ra and rb:
        return ra[0] == rb[0] and (ra[1] == rb[1] or None in (ra[1], rb[1]))
    return fold(a) == fold(b)


def same_act(a, b):
    ka, kb = act_key(a), act_key(b)
    if ka is None or ka != kb:
        return False
    return not (fold(a['folio']) and fold(b['folio']) and not same_folio(a['folio'], b['folio']))


def group_acts(rows):
    """Group rows that can be the same act without merging conflicting explicit folios."""
    parent = list(range(len(rows)))
    members = {i: [i] for i in range(len(rows))}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, a in enumerate(rows):
        for j in range(i):
            ri, rj = find(i), find(j)
            if ri != rj and same_act(a, rows[j]) and all(same_act(rows[u], rows[v]) for u in members[ri] for v in members[rj]):
                parent[ri] = rj
                members[rj].extend(members.pop(ri))
    groups = {}
    for i, row in enumerate(rows):
        groups.setdefault(find(i), []).append(row)
    return list(groups.values())


def checked(group):
    """Only a read act (nivel acta) validates a group; a folio on an index card separates acts, it proves nothing."""
    return act_key(group[0]) is not None and any(fold(r['nivel']) == 'acta' for r in group)


def original(row):
    """The verified original's ID, only on a read act: an index card cannot vouch for the original's identity."""
    return row.get('original_id', '') if fold(row['nivel']) == 'acta' else ''


def conflicting_ids(rows):
    """IDs that cannot be trusted, checked over the whole file, every hypothesis: copies that disagree on place,
    day or tipo, and two IDs claiming the same ARK and folio (including an unsided folio that overlaps a side,
    unless anchored to one explicit side with consistent readable metadata)."""
    locations, metadata = {}, {}
    for row in rows:
        if not (identity := original(row)):
            continue
        metadata.setdefault(identity, set()).add(act_key(row))
        ark, folio = row['ark'].strip(), fold(row['folio'])
        if ark and folio:  # an ARK alone may name a whole book; with its folio it names one entry
            locations.setdefault(ark, {}).setdefault(folio_ref(folio) or folio, set()).add(identity)
    conflicts = {identity for identity, keys in metadata.items() if len(keys) != 1}
    can_anchor = {identity for identity, keys in metadata.items() if len(keys) == 1 and None not in keys}
    for by_folio in locations.values():
        for locator, ids in by_folio.items():
            if not isinstance(locator, tuple) or locator[1] is not None:
                if len(ids) > 1:
                    conflicts.update(ids)
                continue
            recto = by_folio.get((locator[0], 'r'), set())
            verso = by_folio.get((locator[0], 'v'), set())
            # Only a consistently attributed ID on one explicit side resolves its unsided copy.
            # Incompatible, unreadable, or unanchored IDs are still compatible with both sides.
            unresolved = ids - ((recto ^ verso) & can_anchor)
            for side_ids in (recto, verso):
                overlapping = unresolved | side_ids
                if unresolved and len(overlapping) > 1:
                    conflicts.update(overlapping)
    return conflicts


def evidence(rows, conflicts):
    """(originals counted, display groups) for one hypothesis. With the original_id column only identified read acts
    count, once per ID; without it, at most one original per place, day and tipo, whatever the folios."""
    named, other = {}, []
    explicit = any('original_id' in row for row in rows)
    for row in rows:
        if identity := original(row):
            named.setdefault(identity, []).append(row)
        else:
            other.append(row)
    count, groups = 0, []
    for identity, copies in named.items():
        keys = {act_key(row) for row in copies}
        conflict = identity in conflicts
        count += int(not conflict and None not in keys)
        groups.append({'arks': [r['ark'] for r in copies], 'checked': None not in keys,
                       'unreadable': None in keys, 'identity_conflict': conflict})
    legacy_keys = set()
    for group in group_acts(other):
        key = act_key(group[0])
        read = checked(group)
        if read and not explicit:
            legacy_keys.add(key)
        groups.append({'arks': [r['ark'] for r in group], 'checked': read,
                       'unreadable': key is None, 'identity_unconfirmed': read})
    return count + len(legacy_keys), groups


def judge(rows):
    out = {}
    conflicts = conflicting_ids(rows)
    for name in dict.fromkeys(r['hypothesis'] for r in rows):
        clues = [r for r in rows if r['hypothesis'] == name]
        firm, groups = evidence(clues, conflicts)
        out[name] = {'verdict': 'corroborada' if firm >= NEED else 'hipotesis', 'clues': len(clues),
                     'acts': len(groups), 'checked': sum(g['checked'] for g in groups),
                     'independent': firm, 'groups': groups}
    return out


def _reference_json(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate key in reference-roots JSON')
        obj[key] = value
    return obj


REFERENCE_LIMIT = 512 * 1024
REFERENCE_MAX_ASSERTIONS = 512
REFERENCE_MAX_MENTIONS = 4096
REFERENCE_TYPES = {'identity', 'parentage', 'spelling'}
REFERENCE_ROLES = {'original-states', 'refers-to', 'index-only', 'unverified'}
REFERENCE_PLACEHOLDERS = {'unknown', 'none', 'null', 'tbd', 'n-a', 'na', 'unverified'}


def _reference_id(value):
    if not isinstance(value, str) or not ORIGINAL_ID.fullmatch(value) or value.lower() in REFERENCE_PLACEHOLDERS:
        raise ValueError('invalid documentary key')
    return value.lower()


def _reference_mention(raw):
    if not isinstance(raw, dict) or set(raw) != {'item_id', 'role', 'root_ids'}:
        raise ValueError('invalid documentary mention')
    item, role, roots = _reference_id(raw['item_id']), raw['role'], raw['root_ids']
    if not isinstance(role, str) or role not in REFERENCE_ROLES or not isinstance(roots, list) or len(roots) > 8:
        raise ValueError('invalid documentary mention role')
    known = {_reference_id(root) for root in roots}
    if len(known) != len(roots):
        raise ValueError('duplicate documentary root')
    if role == 'original-states' and known != {item}:
        raise ValueError('a direct statement must name its own original')
    if role == 'refers-to' and (not known or item in known):
        raise ValueError('a reference must name a different root')
    if role in ('index-only', 'unverified') and known:
        raise ValueError('index or unverified evidence cannot establish a root')
    return item, role, known


def _reference_counts(mentions):
    seen, roots, direct, non_roots = set(), set(), set(), set()
    references = pending = indexes = 0
    for raw in mentions:
        item, role, declared = _reference_mention(raw)
        if item in seen:
            raise ValueError('ambiguous mention of the same item for one assertion')
        seen.add(item)
        roots.update(declared)
        if role == 'original-states':
            direct.update(declared)
        elif role == 'refers-to':
            non_roots.add(item)
            references += 1
        elif role == 'index-only':
            non_roots.add(item)
            indexes += 1
        else:
            non_roots.add(item)
            pending += 1
    if roots & non_roots:
        raise ValueError('an intermediary or unverified item cannot be a declared root')
    return {'mentions': len(seen), 'references': references, 'index_only': indexes, 'uncertain': pending,
            'linked_roots': len(roots), 'direct_roots': len(direct)}


def reference_roots(raw):
    """Summarize documentary roots by assertion, without judging or establishing a relationship."""
    if (not isinstance(raw, dict) or set(raw) != {'schema_version', 'assertions'}
            or type(raw['schema_version']) is not int or raw['schema_version'] != 1
            or not isinstance(raw['assertions'], list) or not 1 <= len(raw['assertions']) <= REFERENCE_MAX_ASSERTIONS):
        raise ValueError('invalid documentary summary')
    assertions, claims, count = [], set(), 0
    for index, row in enumerate(raw['assertions'], 1):
        if not isinstance(row, dict) or set(row) != {'id', 'type', 'mentions'}:
            raise ValueError('invalid documentary assertion')
        claim, typ, mentions = _reference_id(row['id']), row['type'], row['mentions']
        if claim in claims or not isinstance(typ, str) or typ not in REFERENCE_TYPES or not isinstance(mentions, list):
            raise ValueError('invalid documentary assertion type or identity')
        claims.add(claim)
        count += len(mentions)
        if count > REFERENCE_MAX_MENTIONS:
            raise ValueError('too many documentary mentions')
        assertions.append({'index': index, 'type': typ, **_reference_counts(mentions)})
    return {'schema_version': 1, 'review_only': True, 'genealogical_verdict': None, 'assertions': assertions}


def _reference_main(argv):
    class ReferenceParser(argparse.ArgumentParser):
        def error(self, _message):
            self.exit(2, 'gwt-independent reference-roots: invalid arguments\n')

    parser = ReferenceParser(prog='gwt-independent reference-roots', allow_abbrev=False)
    parser.add_argument('manifest', metavar='JSON')
    args = parser.parse_args(argv)
    try:
        with open(args.manifest, 'rb') as stream:
            raw = stream.read(REFERENCE_LIMIT + 1)
        if len(raw) > REFERENCE_LIMIT:
            raise ValueError('documentary file too large')
        document = json.loads(
            raw.decode('utf-8'), object_pairs_hook=_reference_json,
        )
        report = reference_roots(document)
    except (OSError, ValueError, RecursionError):
        print('gwt-independent reference-roots: invalid or unreadable input', file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ['reference-roots']:
        return _reference_main(argv[1:])
    ap = argparse.ArgumentParser(prog='gwt-independent', description=__doc__.split('\n')[0])
    ap.add_argument('--clues', required=True)
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    try:
        result = judge(read_clues(args.clues))
    except (OSError, ValueError, csv.Error) as exc:
        print(f'gwt-independent: {exc}', file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    for name, info in result.items():
        print(f'{name}\t{info["verdict"]}\t{info["clues"]} clues, {info["acts"]} acts, {info["checked"]} checked, '
              f'{info["independent"]} independent')
        for g in info['groups']:
            if g.get('identity_conflict'):
                note = '  identidad en conflicto, revisar a mano'
            elif g['unreadable']:
                note = '  fecha no normalizada o datos vacios, revisar a mano'
            elif g.get('identity_unconfirmed'):
                note = '  identidad del original no comprobada'
            else:
                note = '' if g['checked'] else '  independencia no comprobada'
            print('  ' + ' + '.join(g['arks']) + note)
    return 0


if __name__ == '__main__':
    sys.exit(main())
