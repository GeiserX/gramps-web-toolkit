"""Local, fixed-pattern collateral clues. A human must validate every literal."""
from __future__ import annotations

import csv
import datetime
import functools
import json
import os
import re
import sys
import unicodedata
from bisect import bisect_left
from collections import Counter
from html.entities import html5
from pathlib import Path

from .names import fold
from .touraine import clean_cell

_core = os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', '..', 'core')
if os.path.isdir(_core) and _core not in sys.path:
    sys.path.insert(0, _core)
from gwt_core.rules import load_locale

def _phrase_rx(phrase, *, space=r'\s+', accents=True):
    parts = []
    for ch in phrase:
        if ch == ' ':
            parts.append(space)
        elif ch == "'":
            parts.append(r"['’]")
        elif accents:
            base = ''.join(c for c in unicodedata.normalize('NFKD', ch) if not unicodedata.combining(c))
            parts.append(f'[{re.escape(base)}{re.escape(ch)}]' if base != ch else re.escape(ch))
        else:
            parts.append(re.escape(ch))
    return ''.join(parts)


# A table entry written «{role} word {name}» counts only between a role marker and a name.
ROLE_BOUND = re.compile(r'\{role\} (.+) \{name\}')


def _require(key, table=None, locale='fr', role_bound=False):
    if table is None:
        table = load_locale(locale)['leads']
    if role_bound:
        words = [m.group(1) for m in map(ROLE_BOUND.fullmatch, table[key]) if m]
    else:
        words = [w for w in table[key] if not ROLE_BOUND.fullmatch(w)]
    if not words:
        raise ValueError(f'locale {locale!r} has empty leads.{key}')
    return words


def _alt(key, *, space=r'\s+', accents=True, table=None, locale='fr', role_bound=False):
    words = _require(key, table, locale, role_bound)
    return '|'.join(_phrase_rx(p, space=space, accents=accents) for p in sorted(words, key=lambda s: (-len(s), s)))


def _stems(key, table=None, locale='fr'):
    return '|'.join(_phrase_rx(s) + r'\w*' for s in _require(key, table, locale))


COLUMNS = ['ref', 'date', 'name', 'role', 'declared_relation', 'confidence', 'literal']
# Deliberately bounded grammar: capitalised given name(s) and surname, optional particles.
# Œ, œ and Ÿ sit outside the Latin-1 ranges: without them "Lecœur" is cut to "Lec" and "Œuvrard" is not a name.
WORD = r"[A-ZÀ-ÖØ-ÞŒŸ][a-zA-ZÀ-ÖØ-öø-ÿŒœŸ]*(?:[-'’][A-Za-zÀ-ÖØ-öø-ÿŒœŸ]+)*"
ROLES = {'dead': 'deceased_parent', 'parent': 'parent', 'god': 'godparent',
         'witness': 'witness', 'sibling': 'sibling', 'grand': 'grandparent',
         'spouse': 'spouse', 'other': 'other'}


@functools.lru_cache(maxsize=8)
def _build_patterns(_loader):
    relation = rf"(?:\s+(?:{_alt('relation')}))?"
    name = re.compile(rf"(?<![\w'’])(?:[=+@-])?{WORD}(?:\s*\(\?\))?(?:[ \t]+(?:(?:{_alt('particles')})[ \t]*)?{WORD}(?:\s*\(\?\))?)+")
    marker = re.compile(
        r"(?<!\w)(?:"
        rf"(?P<dead>{_alt('dead')})\b|"
        rf"(?P<parent>{_alt('parent')})\b|"
        rf"(?P<god>{_alt('god')})\b|"
        rf"(?P<witness>{_alt('witness')})\b" + relation + r"|"
        rf"(?P<sibling>{_alt('sibling')})\b" + relation + r"|"
        rf"(?P<grand>{_alt('grand', space=' ')})\b" + relation + r"|"
        rf"(?P<spouse>{_alt('spouse')})\b|"
        rf"(?P<other>{_alt('other')})\b" + relation + r")", re.I)
    principal = re.compile(rf"(?:{_alt('principal', accents=False)})\s*$", re.I)
    friends = re.compile(rf"(?:\s*,\s*|\s+)((?:{_alt('friends')})\b)", re.I)
    # Conservative clause-level guards: a hit anywhere in the clause withdraws the role.
    doubt_stems = _stems('doubt_stems')
    doubt = re.compile(
        rf"(?<!\w)(?:{_alt('doubt_elided')})|"
        rf"(?<!\w)(?:{_alt('doubt_words', space=' ')}|{doubt_stems})(?!\w)|\?", re.I)
    # Case matters here: a capitalised «Présumé» can be part of the name.
    role_doubt = re.compile(rf"\s+(?:{_alt('doubt_words', role_bound=True)})\s+(?={name.pattern})")
    gap = re.compile(rf"\s*(?:,\s*)?(?:(?:{_alt('gap_join')})\s+(?:(?:{_alt('gap_of')})\s+)?)?")
    return {
        'NAME': name,
        'RELATION': relation,
        'MARKER': marker,
        'PRINCIPAL': principal,
        'FRIENDS': friends,
        'DOUBT': doubt,
        'ROLE_DOUBT': role_doubt,
        'GAP_BETWEEN_NAMES': gap,
    }


def _patterns():
    return _build_patterns(load_locale)


_LAZY_ATTRS = ('NAME', 'RELATION', 'MARKER', 'PRINCIPAL', 'FRIENDS', 'DOUBT', 'ROLE_DOUBT', 'GAP_BETWEEN_NAMES')


def __getattr__(name):
    if name in _LAZY_ATTRS:
        return _patterns()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(_LAZY_ATTRS))


def _doubtful(clause):
    p = _patterns()
    DOUBT = p['DOUBT']
    wording = CLAUSE_TOKEN.sub(_mask_valid_entity, clause)
    if any(p['ROLE_DOUBT'].match(wording, role.end()) for role in p['MARKER'].finditer(wording)):
        return True
    return bool(DOUBT.search(wording.replace('(?)', ' ')))


def _blocks(text):
    if not text.strip():
        raise ValueError('empty transcription')
    blocks = []
    for block in re.split(r'^\s*---\s*$', text, flags=re.M):
        lines = block.strip().splitlines(keepends=True)
        headers = {}
        while lines and re.match(r'^(ref|date):', lines[0]):
            key, value = lines.pop(0).split(':', 1)
            if key in headers:
                raise ValueError(f'duplicate {key} header')
            headers[key] = value.strip()
        if not headers.get('ref') or '/' not in headers['ref']:
            raise ValueError('each act needs ref: <cote>/<image>')
        date = headers.get('date', '')
        if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', date):
            raise ValueError('each act needs date: YYYY-MM-DD')
        datetime.date.fromisoformat(date)
        blocks.append((headers, ''.join(lines)))
    return blocks


PARENT_ROLES = ('parent', 'deceased_parent')
CLAUSE_TOKEN = re.compile(
    r'&(?P<entity>[A-Za-z][A-Za-z0-9]{0,31}|#0*[1-9][0-9]{0,6}|#[xX]0*[1-9A-Fa-f][0-9A-Fa-f]{0,5});|[.;]'
)


def _marker_kind(marker):
    # Explicit resolution: a MARKER match always sets exactly one ROLES group.
    # Anything else is a grammar/table mismatch and must fail safely, not guess a role.
    kinds = [k for k in ROLES if marker.group(k) is not None]
    if not kinds:
        raise ValueError('leads marker matched without a known role group')
    return kinds[0]


def _same_name(name, subject):
    # NAME accepts a tab or a run of spaces between words; compare the words, not the white space
    return bool(subject) and fold(name).split() == fold(subject).split()


def _is_principal(left, name, subject):
    p = _patterns()
    return bool(p['PRINCIPAL'].search(left) or (_same_name(name, subject) and not p['MARKER'].search(left)))


def _advance_role(left, previous_end, active, chain):
    """Return (active role, subject-parent chain) after the text between two names."""
    # `left` starts after the last clause stop (_extract_block moves past it), so a marker in a clause
    # already closed is never seen here; the ; that ends an entity such as &amp; is not a stop
    p = _patterns()
    markers = list(p['MARKER'].finditer(left))
    if markers:
        marker = markers[-1]
        return (ROLES[_marker_kind(marker)], marker.group(), previous_end + marker.start()), chain
    if not p['GAP_BETWEEN_NAMES'].fullmatch(left):
        return None, False
    return active, chain


def _shared_relation(body, role, relation, end):
    # A collective trailing declaration belongs to each listed witness.
    if role != 'witness':
        return relation, end
    p = _patterns()
    # Walk the rest of this list only (names joined by a comma or «et»): another role marker or any
    # other text ends it, so a later declaration belongs to the later names.
    pos = end
    while True:
        friends = p['FRIENDS'].match(body, pos)
        if friends:
            return friends.group(1), friends.end()
        next_name = p['GAP_BETWEEN_NAMES'].match(body, pos).end()
        if p['MARKER'].match(body, next_name):
            return relation, end
        following = p['NAME'].match(body, next_name)
        if not following:
            return relation, end
        pos = following.end()


def _confidence(left, name, role):
    return 'low' if '(?)' in left + name or role == 'other' else 'high'


def _valid_clause_entity(entity):
    if not entity.startswith('#'):
        return entity + ';' in html5
    digits = entity[1:]
    if digits[0] in 'xX':
        significant = digits[1:].lstrip('0') or '0'
        codepoint = int(significant, 16)
    else:
        significant = digits.lstrip('0') or '0'
        codepoint = int(significant, 10)
    return 0 < codepoint <= 0x10FFFF and not 0xD800 <= codepoint <= 0xDFFF


def _mask_valid_entity(token):
    entity = token.group('entity')
    return ' ' * len(token.group()) if entity is not None and _valid_clause_entity(entity) else token.group()


def _clause_stops(body):
    """Raw punctuation only: the closing semicolon of a known entity is not a stop."""
    stops = []
    for token in CLAUSE_TOKEN.finditer(body):
        entity = token.group('entity')
        if entity is None or not _valid_clause_entity(entity):
            stops.append(token.end() - 1)
    return stops


def _clause(body, stops, name_start, end):
    previous = bisect_left(stops, name_start)
    next_stop = bisect_left(stops, end)
    clause_start = stops[previous - 1] + 1 if previous else 0
    clause_end = stops[next_stop] if next_stop < len(stops) else len(body)
    return body[clause_start:clause_end]


def _withdraw_if_doubtful(body, stops, name_start, end, role, confidence, literal):
    # Negated, doubtful or alternative wording anywhere in the clause
    # means the role is not declared: keep the whole clause as evidence.
    clause = _clause(body, stops, name_start, end)
    if _doubtful(clause):
        role, confidence = 'other', 'low'
        literal = clause.strip()
    return role, confidence, literal


def _evidence_row(headers, body, stops, found, left, declared, end):
    role, relation, start = declared
    name = found.group()
    literal = body[start:end]
    confidence = _confidence(left, name, role)
    role, confidence, literal = _withdraw_if_doubtful(body, stops, found.start(), end, role, confidence, literal)
    return dict(ref=headers['ref'], date=headers['date'], name=name, role=role,
                declared_relation=relation, confidence=confidence,
                literal=literal)


def _extract_block(headers, body, subject):
    rows = []
    stops = _clause_stops(body)
    previous_end = 0
    active = None
    chain = False
    for found in _patterns()['NAME'].finditer(body):
        name = found.group()
        prior_stop = bisect_left(stops, found.start())
        if prior_stop and stops[prior_stop - 1] >= previous_end:
            previous_end = stops[prior_stop - 1] + 1
            active, chain = None, False
        left = body[previous_end:found.start()]
        if _is_principal(left, name, subject):
            active, chain = None, _same_name(name, subject)
            previous_end = found.end()
            continue
        active, chain = _advance_role(left, previous_end, active, chain)
        role, relation, start = active or ('other', '', found.start())
        relation, end = _shared_relation(body, role, relation, found.end())
        # Only affirmative parent declarations can suppress collateral clues.
        excluded_parent = chain and role in PARENT_ROLES and not _doubtful(_clause(body, stops, found.start(), end))
        if role not in PARENT_ROLES:
            chain = False
        if not excluded_parent and not _same_name(name, subject):
            rows.append(_evidence_row(headers, body, stops, found, left, (role, relation, start), end))
        previous_end = found.end()
    return rows


def extract(text, subject=None):
    _patterns()
    rows = []
    for headers, body in _blocks(text):
        rows.extend(_extract_block(headers, body, subject))
    return rows


def group_names(rows):
    return [{'name': name, 'count': count} for name, count in Counter(r['name'] for r in rows).items()]


def match_names(rows, catalogue):
    # Variants are explicit, pipe-separated; no fuzzy identity or kinship claim.
    variants = {fold(v.strip()) for line in catalogue for v in line.split('|') if v.strip()}
    result = []
    for row in rows:
        name = row['name']
        if name.startswith("'") and name[1:2] in ('=', '+', '-', '@'):
            name = name[1:]
        tokens = re.sub(r'\(\?\)', '', name).split()
        # Try surname suffixes (including particles), never the first given name.
        surnames = {fold(' '.join(tokens[i:])) for i in range(1, len(tokens))}
        result.append({**row, 'match': 'posible coincidencia' if surnames & variants else ''})
    return result


def write_rows(rows, columns, fmt, out=None):
    out = sys.stdout if out is None else out
    if fmt == 'json':
        json.dump(rows, out, ensure_ascii=False, indent=2)
        out.write('\n')
    else:
        writer = csv.writer(out, delimiter='\t', lineterminator='\n')
        writer.writerow(columns)
        for row in rows:
            writer.writerow([clean_cell(str(row.get(k, '')), markup=False, preserve_whitespace=True) for k in columns])


def add_parser(sub):
    p = sub.add_parser('leads', help='offline collateral clues from local transcriptions; human validation required')
    commands = p.add_subparsers(dest='action', required=True)
    ex = commands.add_parser('extract', help='fixed French patterns; clues only, never creates people or kinship')
    ex.add_argument('--in', dest='input', required=True, help='UTF-8 text; ref/date headers; acts separated by ---')
    ex.add_argument('--subject', help='exclude subject and explicitly declared parents in that subject clause')
    ex.add_argument('--format', choices=['tsv', 'json'], default='tsv')
    ex.add_argument('--group-by', choices=['name'], help='emit name/count instead of individual evidence rows')
    match = commands.add_parser('match', help='surname variants yield only "posible coincidencia"')
    match.add_argument('--leads', required=True, help='ungrouped extract TSV')
    match.add_argument('--catalogue-names', help='optional UTF-8 surnames, one per line; variants separated by |')
    match.add_argument('--format', choices=['tsv', 'json'], default='tsv')


def _run_extract(args):
    path = os.path.realpath(os.path.abspath(os.path.expanduser(args.input)))
    with open(path, encoding='utf-8', newline='') as source:
        rows = extract(source.read(), args.subject)
    if args.group_by:
        return group_names(rows), ['name', 'count']
    return rows, COLUMNS


def _read_leads(path):
    # CLI deliberately reads the local file the caller names. Resolve it before parsing.
    path = Path(path).expanduser().resolve(strict=True)
    with path.open(encoding='utf-8', newline='') as source:
        reader = csv.DictReader(source, delimiter='\t')
        if reader.fieldnames != COLUMNS:
            raise ValueError('leads TSV must have the ungrouped extract header')
        rows = list(reader)
    if any(None in r or any(v is None for v in r.values()) for r in rows):
        raise ValueError('malformed leads TSV row')
    return rows


def _run_match(args):
    rows = _read_leads(args.leads)
    catalogue = Path(args.catalogue_names).read_text(encoding='utf-8').splitlines() if args.catalogue_names else []
    return match_names(rows, catalogue), COLUMNS + ['match']


def run(args, _client=None):
    rows, columns = _run_extract(args) if args.action == 'extract' else _run_match(args)
    write_rows(rows, columns, args.format)
    return 0


__all__ = sorted({k for k in globals() if not k.startswith('_')} | set(_LAZY_ATTRS))
