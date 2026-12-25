#!/usr/bin/env python3
"""gwt-rank: order the rows of a record search by how well they fit a person in the tree.

A search by name returns thousands of rows, and a lane that stops at "N results" has found nothing.
This reads the rows and puts the ones that agree with what the tree already knows first. It never
hides a row: every row is printed with a tier, so a page with no strong row is still a list of leads.

Every source is first turned into one normalized candidate record per row (see record() and
docs/rank.md), and the scorer reads only that record. Inputs: the FamilySearch search JSON (GEDCOM X,
the body `gwt-fscache` stores for a `/service/search/hr/` URL), already normalized records
(`{"candidates": [...]}`, what another site's normalizer writes), or, as the fallback, the visible
text of a results page with Spanish or English labels.

  gwt-rank FILE... --given "Maria del Carmen" --surname Perez [--surname Lopez]
           [--facts "by=1901 bp=Madrid dy=1970 dp=Murcia"] [--spouse "Juan Ruiz"] [--format tsv|json]

Tiers, best first: strong (the principal, name matches, two independent agreements beyond the name),
possible (name matches and one agreement), weak (everything else), conflict (a year the tree
contradicts). A strong row is a lead for the verifier, never an identification.

Exit 0 when a row is strong, 1 when rows exist and none is strong (ledger outcome `partial`, never
`none`), 2 when there is nothing to rank (not a results page, not loaded, or 0 rows).
"""
import argparse
from datetime import date
import difflib
import json
import re
import sys
import unicodedata
import urllib.parse

YEAR = re.compile(r'(?<!\d)(1[0-9]{3}|20[0-9]{2})(?!\d)')
DATE_QUALIFIERS = ('', 'before', 'after', 'approx', 'range', 'unknown-range')
# A date qualifier counts only when it leads to a year: 'abt 1880', 'before 12 May 1880'.
QUALIFIED = r'(?<![a-z])(?:%s)(?![a-z])\.?(?:\s*(?:\d{1,2}(?!\d)|[a-z]{2,10}(?![a-z])\.?))*?\s*(?=\d{4})'
QUALIFIERS = (('before', re.compile(QUALIFIED % 'bef|before|antes', re.I)),
              ('after', re.compile(QUALIFIED % 'aft|after|despu[eé]s', re.I)),
              ('approx', re.compile(QUALIFIED % 'abt|about|circa|ca|c|approx|est|hacia|aprox', re.I)))
# One written year can govern both days. Keep the literal interval when a search result omits formal endpoints.
DAY = r'[0-9]{1,2}'  # recognize impossible day numbers so they cannot score as a bare year
# Month names and common abbreviations in the same three inscription languages.
MONTH_FORMS = (
    'jan january janvier janv ene enero', 'feb february febrero fev fevr fevrier',
    'mar march marzo mars', 'apr april abr abril avr avril', 'may mayo mai', 'jun june junio juin',
    'jul july julio juil juillet', 'aug august ago agosto aout',
    'sep sept september septiembre septembre set setiembre',
    'oct october octubre octobre', 'nov november noviembre novembre', 'dec december dic diciembre decembre',
)
MONTH_NUMBER = {m: n for n, forms in enumerate(MONTH_FORMS, 1) for m in forms.split()}
MONTH = r'(?:' + '|'.join(sorted(MONTH_NUMBER, key=lambda m: (-len(m), m))) + r')\.?'
ONE_YEAR = r'(?P<year>1[0-9]{3}|20[0-9]{2})'
FIRST_DAY = rf'(?P<d1>{DAY})(?:\s+(?:de\s+)?(?P<m1>{MONTH}))?'
LAST_DAY = rf'(?P<d2>{DAY})\s+(?:de\s+)?(?P<m2>{MONTH})\s+(?:de\s+)?{ONE_YEAR}\b'
DAY_SEPARATORS = (r'entre\s+(?:el\s+)?\s*{}\s+y\s+(?:el\s+)?', r'del?\s+{}\s+al\s+',
                  r'between\s+{}\s+and\s+', r'from\s+{}\s+to\s+', r'du\s+{}\s+au\s+',
                  r'{}(?:\s+(?:a|to|au)\s+|\s*[-\u2013\u2014]\s*)')
DAY_INTERVALS = tuple(re.compile(r'\b' + sep.format(FIRST_DAY) + LAST_DAY) for sep in DAY_SEPARATORS) + (
    re.compile(rf"\b(?P<m2>{MONTH})\s+(?P<d1>{DAY})\s*[-\u2013\u2014]\s*(?P<d2>{DAY}),?\s+{ONE_YEAR}\b"),
)
MONTH_INTERVAL = re.compile(
    rf"\b(?:(?:desde|de|entre|from|between|du)\s+)?(?P<m1>{MONTH})\s+"
    rf"(?:hasta|to|and|au|a|y|et)\s+(?P<m2>{MONTH})\s+(?:de\s+)?{ONE_YEAR}\b")
FORMAL_DATE = re.compile(r'([+-][0-9]{4})(?:-([0-9]{2})(?:-([0-9]{2}))?)?(?:T[^/]*)?')
GX = 'http://gedcomx.org/'
FS = 'http://familysearch.org/types/facts/'
# GEDCOM X facts keep their own event keys; scoring names a substitute as a proxy.
BIRTH_TYPES = (GX + 'Birth', FS + 'BirthRegistration')
BAPTISM_TYPES = (GX + 'Baptism',)
CHRISTENING_TYPES = (GX + 'Christening',)
DEATH_TYPES = (GX + 'Death', FS + 'DeathRegistration')
BURIAL_TYPES = (GX + 'Burial',)
CREMATION_TYPES = (GX + 'Cremation',)
GEDCOMX_EVENTS = (('birth', BIRTH_TYPES), ('baptism', BAPTISM_TYPES), ('christening', CHRISTENING_TYPES),
                  ('death', DEATH_TYPES), ('burial', BURIAL_TYPES), ('cremation', CREMATION_TYPES))
# record-persons.tsv keeps its established birth/death columns and best-evidence order.
PERSON_BIRTH_TYPES = (GX + 'Birth', GX + 'Christening', GX + 'Baptism', FS + 'BirthRegistration')
PERSON_DEATH_TYPES = (GX + 'Death', GX + 'Burial', GX + 'Cremation', FS + 'DeathRegistration')
NAME_PARTICLES = {'de', 'del', 'la', 'las', 'los', 'y', 'i', 'e', 'da', 'das', 'do', 'dos', 'di', 'van', 'von', 'der'}
PLACE_GENERIC = {'san', 'santa', 'santo', 'saint', 'sainte', 'st', 'ste', 'la', 'le', 'les', 'el', 'los', 'las', 'new',
                 'de', 'del', 'du', 'des', 'sur', 'sous', 'en', 'y', 'and', 'of', 'the', 'villa', 'puerto', 'port',
                 'mont', 'monte', 'val', 'ville'}
TIERS = ('strong', 'possible', 'weak', 'conflict')
NAME_SUFFIXES = {'jr', 'sr', 'ii', 'iii', 'iv'}

# Page-text labels, compared after norm(): English and Spanish FamilySearch, and the generic ones other sites use.
PRINCIPAL = {'principal', 'persona principal', 'self'}
ROLES = PRINCIPAL | {'father', 'mother', 'spouse', 'husband', 'wife', 'son', 'daughter', 'child', 'groom', 'bride',
                     'deceased', 'head', 'other', 'padre', 'madre', 'conyuge', 'esposo', 'esposa', 'marido', 'mujer',
                     'hijo', 'hija', 'novio', 'novia', 'difunto', 'difunta', 'fallecido', 'fallecida', 'otro', 'otra',
                     'cabeza de familia', 'jefe de familia'}
SPOUSE_LABEL = r'(spouses?|husband|wife|c[oó]nyuges?|esposo|esposa|marido)'
BIRTH_TEXT = re.compile(r'^(birth|baptism|christening|nacimiento|bautismo|bautizo)\b', re.I)
DEATH_TEXT = re.compile(r'^(death|burial|defunci[oó]n|fallecimiento|muerte|entierro|sepultura)\b', re.I)
NOT_A_PLACE = re.compile(r'^(birth|baptism|christening|death|burial|marriage|residence|census|immigration|emigration|'
                         r'parents|spouses?|more|nacimiento|bautismo|bautizo|defunci[oó]n|fallecimiento|muerte|entierro|'
                         r'sepultura|matrimonio|residencia|censo|inmigraci[oó]n|emigraci[oó]n|padres|c[oó]nyuges?|'
                         r'esposo|esposa|m[aá]s)\b', re.I)


def norm(text):
    t = unicodedata.normalize('NFKD', text or '')
    t = ''.join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r'[^a-z0-9 ]+', ' ', t).split()


def _duration_parts(text):
    t = (text or '').strip()
    start, _, length = t.removeprefix('A').partition('/')
    if re.fullmatch(r'\+\d{4}(?:[-T][^/]*)?', start) and length.startswith('P'):
        return start, length
    return '', ''


def _whole_year_duration(start, length):
    # Only whole-year durations have a known end year without doing calendar arithmetic.
    elapsed = re.fullmatch(r'P([0-9]{1,4})Y', length)
    if not elapsed or not YEAR.fullmatch(start[1:5]):
        return None
    year = int(start[1:5])
    end = year + int(elapsed[1])
    return (year, end) if end <= 2099 else None


def _formal_ends(text):
    """Formal start and end, keeping the precision of each written endpoint."""
    start, _, end = (text or '').strip().removeprefix('A').partition('/')
    a, b = FORMAL_DATE.fullmatch(start), FORMAL_DATE.fullmatch(end)
    if a and b:
        return tuple(int(v) for v in a.groups() if v is not None), tuple(int(v) for v in b.groups() if v is not None)
    return None


def _closed_ends(text):
    """Read both explicit bounds before applying the scorer's supported-year limits."""
    formal = _formal_ends(text)
    if formal:
        return formal[0][0], formal[1][0]
    t = (text or '').strip().removeprefix('A')
    linear = re.fullmatch(r'([0-9]{4})\s*[-/]\s*([0-9]{4})', t)
    if linear:
        return int(linear[1]), int(linear[2])
    return None


def years(text):
    """(low, high) of the years in a date, or None. A range '+1860/+1865' gives (1860, 1865)."""
    endpoints = _closed_ends(text)
    if endpoints:
        supported = [y for y in endpoints if 1000 <= y <= 2099]
        return (min(supported), max(supported)) if supported else None
    start, length = _duration_parts(text)
    if start:
        span = _whole_year_duration(start, length)
        if span:
            return span
        text = start  # retain the anchor, never extract digit runs from the duration
    ys = [int(y) for y in YEAR.findall(text or '')]
    return (min(ys), max(ys)) if ys else None


def _literal_interval(text):
    """Separate no literal interval from one with invalid or reversed written endpoints."""
    folded = unicodedata.normalize('NFKD', text.lower())
    folded = ''.join(c for c in folded if not unicodedata.combining(c))
    matches = [m for pattern in DAY_INTERVALS for m in pattern.finditer(folded)]
    if not matches:
        months = MONTH_INTERVAL.search(folded)
        if not months:
            return ''
        left = MONTH_NUMBER[months['m1'].rstrip('.')]
        right = MONTH_NUMBER[months['m2'].rstrip('.')]
        return 'unknown-range' if left > right else 'range'
    for match in matches:
        year = int(match['year'])
        right = MONTH_NUMBER[match['m2'].rstrip('.')]
        m1 = match.groupdict().get('m1')
        left = MONTH_NUMBER[m1.rstrip('.')] if m1 else right
        try:
            start = date(year, left, int(match['d1']))
            end = date(year, right, int(match['d2']))
        except ValueError:
            return 'unknown-range'
        if start > end:
            return 'unknown-range'
    return 'range'


def qualifier(text):
    """Keep a date's qualifier even when both endpoints reduce to the same year."""
    t = (text or '').strip()
    if t.startswith(('/', 'A/')):
        return 'before'
    if t.endswith('/'):
        return 'after'
    start, length = _duration_parts(t)
    if start:
        return 'range' if _whole_year_duration(start, length) else 'unknown-range'
    if re.match(r'R[0-9]*/', t):
        return 'unknown-range'
    endpoints = _closed_ends(t)
    if endpoints and not (1000 <= endpoints[0] <= endpoints[1] <= 2099):
        return 'unknown-range'
    formal_ends = _formal_ends(t)
    if formal_ends:
        lo, hi = formal_ends
        precision = min(len(lo), len(hi))
        if lo[:precision] > hi[:precision]:
            return 'unknown-range'
    literal = _literal_interval(t)
    if literal == 'unknown-range':
        return literal
    q = next((q for q, pattern in QUALIFIERS if pattern.search(t)), '')
    if q or t.startswith(('A+', '~')):
        return q or 'approx'
    if literal:
        return literal
    # Unlike years(), count occurrences: two equal years can still bracket dates.
    matches = YEAR.findall(t)
    return 'range' if len(matches) > 1 and len(set(matches)) == 1 else ''


def _span(interval):
    return '%d' % interval[0] if interval[0] == interval[1] else '%d-%d' % interval


def record(source, rid, name, role, principal, given=None, surnames=None):
    """The normalized candidate record, the only thing the scorer reads. given and surnames are None
    when the source gives only the full name. Each event is {'year', 'year_to', 'place'}, plus 'qual'
    when the source qualified the date."""
    return {'source': source, 'id': rid, 'name': name, 'role': role, 'principal': principal,
            'given': given, 'surnames': surnames, 'events': {}, 'relatives': []}


def _set_event(r, kind, yr, place, qual=''):
    if yr or place:
        r['events'][kind] = {'year': yr and yr[0], 'year_to': yr and yr[1], 'place': place or ''}
        if qual:
            r['events'][kind]['qual'] = qual


def _year_range(event):
    if not event or event.get('year') is None:
        return None
    return int(event['year']), int(event.get('year_to') or event['year'])


# --- GEDCOM X search JSON -------------------------------------------------------------------------

def _name(person):
    for n in person.get('names') or []:
        for form in n.get('nameForms') or []:
            given = [p.get('value', '') for p in form.get('parts') or [] if p.get('type') == GX + 'Given']
            sur = [p.get('value', '') for p in form.get('parts') or [] if p.get('type') == GX + 'Surname']
            full = form.get('fullText') or ' '.join(given + sur)
            if full:
                return full, (' '.join(given) if given or sur else None), (sur if given or sur else None)
    return (person.get('display') or {}).get('name', ''), None, None


def _place(fact):
    pl = fact.get('place') or {}
    return ', '.join([pl.get('original', '')] + [v.get('value', '') for v in pl.get('normalized') or []]).strip(', ')


def _event(facts, types):
    """(year range, place, qualifier) from the best fact of these types; year and place may come from different facts."""
    yr = place = None
    qual = ''
    for t in types:
        for f in facts:
            if f.get('type') != t:
                continue
            d = f.get('date') or {}
            if not yr:
                formal, original = d.get('formal'), d.get('original')
                bounds = years(formal)
                if bounds:
                    yr, qual = bounds, qualifier(formal)
                    original_bounds, original_qual = years(original), qualifier(original)
                    if original_bounds and original_qual:
                        compatible = qual == 'approx' and original_qual == 'range' and _formal_ends(formal)
                        if original_bounds != bounds or (qual and qual != original_qual and not compatible):
                            qual = 'unknown-range'
                        else:
                            qual = qual or original_qual
                else:
                    yr = years(original)
                    if yr:
                        qual = qualifier(original)
            place = place or _place(f)
    return yr, place or '', qual


def gedcomx_rows(doc):
    """One record per entry: the persona the search matched, with only its own facts."""
    rows = []
    for e in doc.get('entries') or []:
        g = (e.get('content') or {}).get('gedcomx') or {}
        persons = g.get('persons') or []
        by_ref = {'#' + p.get('id', ''): p for p in persons}
        eid = e.get('id', '')
        hit = [p for p in persons if eid and any(i.rstrip('/').endswith((':' + eid, '/' + eid))
                                                 for i in (p.get('identifiers') or {}).get(GX + 'Persistent', []))]
        for p in hit or [p for p in persons if p.get('principal')]:
            full, given, sur = _name(p)
            role = (p.get('display') or {}).get('role') or ('Principal' if p.get('principal') else '')
            c = record('familysearch', eid, full, role, bool(p.get('principal')), given, sur)
            facts = p.get('facts') or []
            for kind, types in GEDCOMX_EVENTS:
                _set_event(c, kind, *_event(facts, types))
            ref = '#' + p.get('id', '')
            for r in g.get('relationships') or []:
                ends = [(r.get('person1') or {}).get('resource'), (r.get('person2') or {}).get('resource')]
                if ref not in ends:
                    continue
                other = by_ref.get(ends[1] if ends[0] == ref else ends[0])
                if not other:
                    continue
                if r.get('type') == GX + 'Couple':
                    rel = 'spouse'
                elif r.get('type') == GX + 'ParentChild' and ends[1] == ref:   # person1 is the parent
                    rel = {GX + 'Male': 'father', GX + 'Female': 'mother'}.get((other.get('gender') or {}).get('type'), 'parent')
                elif r.get('type') == GX + 'ParentChild':
                    rel = 'child'
                else:
                    rel = 'other'
                c['relatives'].append({'role': rel, 'name': _name(other)[0]})
            rows.append(c)
    return rows


def gedcomx_persons(doc):
    """One row per person of a single record's GEDCOM X: name, role, birth and death years. The role is the
    record's own (display.role) when it gives one, else the relationship to the principal person
    (father/mother/parent/spouse/child), else 'Principal' for the principal or 'other'. The rows follow the
    document's order; a lane reads them instead of parsing the raw JSON for who the mother is."""
    persons = doc.get('persons') or []
    by_ref = {'#' + p.get('id', ''): p for p in persons}
    principal = next((p for p in persons if p.get('principal')), None)
    pref = '#' + (principal or {}).get('id', '')
    rel_of = {}
    for r in doc.get('relationships') or []:
        ends = [(r.get('person1') or {}).get('resource'), (r.get('person2') or {}).get('resource')]
        if pref not in ends:
            continue
        other = by_ref.get(ends[1] if ends[0] == pref else ends[0])
        if not other:
            continue
        if r.get('type') == GX + 'Couple':
            rel = 'spouse'
        elif r.get('type') == GX + 'ParentChild' and ends[1] == pref:
            rel = {GX + 'Male': 'father', GX + 'Female': 'mother'}.get((other.get('gender') or {}).get('type'), 'parent')
        elif r.get('type') == GX + 'ParentChild':
            rel = 'child'
        else:
            rel = 'other'
        rel_of['#' + other.get('id', '')] = rel
    rows = []
    for p in persons:
        full, given, sur = _name(p)
        ref = '#' + p.get('id', '')
        role = (p.get('display') or {}).get('role') or rel_of.get(ref) or ('Principal' if p.get('principal') else 'other')
        facts = p.get('facts') or []
        birth = _event(facts, PERSON_BIRTH_TYPES)[0]
        death = _event(facts, PERSON_DEATH_TYPES)[0]
        rows.append({'name': full, 'given': given, 'surnames': sur, 'role': role,
                     'principal': bool(p.get('principal')),
                     'birth': birth[0] if birth else None, 'death': death[0] if death else None})
    return rows


def _bad_record(r):
    """Why a normalized record does not have the documented shape, or '' when it does."""
    def strs(v):
        return isinstance(v, list) and all(isinstance(x, str) for x in v)
    if not isinstance(r, dict) or not isinstance(r.get('name'), str):
        return 'needs a name string'
    if r.get('given') is not None and not isinstance(r['given'], str):
        return 'given must be a string or null'
    if r.get('surnames') is not None and not strs(r['surnames']):
        return 'surnames must be a list of strings or null'
    if not isinstance(r.get('events', {}), dict):
        return 'events must be an object'
    for kind, e in (r.get('events') or {}).items():
        if not isinstance(e, dict) or not isinstance(e.get('place', ''), str) or \
                any(e.get(k) is not None and (isinstance(e[k], bool) or not isinstance(e[k], int)) for k in ('year', 'year_to')):
            return 'events.%s must be {year, year_to, place}' % kind
        if e.get('qual', '') not in DATE_QUALIFIERS:
            return 'events.%s.qual must be before, after, approx, range, unknown-range or empty' % kind
    rel = r.get('relatives') or []
    if not isinstance(rel, list) or not all(isinstance(x, dict) and isinstance(x.get('name', ''), str)
                                            and isinstance(x.get('role', ''), str) for x in rel):
        return 'relatives must be a list of {role, name}'
    return ''


def normalized_event_kind(candidate, kind):
    """Classify Genae's old birth-only export using its block evidence, never a short row code alone."""
    events = candidate.get('events') or {}
    if kind != 'birth' or candidate.get('source') != 'genae' or 'baptism' in events:
        return kind
    if str(candidate.get('id') or '').startswith('bautismos-') or candidate.get('role') == 'bautismos':
        return 'baptism'
    url = candidate.get('url')
    if isinstance(url, str):
        try:
            p = urllib.parse.urlsplit(url)
            if p.scheme == 'https' and p.netloc in ('genae.org', 'www.genae.org') and p.path == '/buscar/resultados':
                return 'baptism'  # the previous exporter used this endpoint only for its baptism block
        except ValueError:
            pass
    return 'unclassified'  # no documentary event type: keep as a lead but never score or cross as a birth


def normalized_rows(doc):
    """Records another normalizer already wrote, checked for the fields the scorer reads."""
    rows = []
    for n, r in enumerate(doc.get('candidates') or []):
        bad = _bad_record(r)
        if bad:
            raise ValueError('candidate %d: %s' % (n + 1, bad))
        c = record(r.get('source', ''), str(r.get('id', '')), r['name'], r.get('role', ''), bool(r.get('principal')),
                   r.get('given'), r.get('surnames'))
        for kind in ('birth', 'baptism', 'christening', 'death', 'burial', 'cremation'):
            e = (r.get('events') or {}).get(kind)
            if e:
                indexed_kind = normalized_event_kind(r, kind)
                _set_event(c, indexed_kind, _year_range(e), e.get('place'), e.get('qual', ''))
        c['relatives'] = [{'role': x.get('role', ''), 'name': x.get('name', '')} for x in r.get('relatives') or []]
        rows.append(c)
    return rows


# --- page text, the fallback ------------------------------------------------------------------------

def text_rows(text):
    """Rows from the visible text of a results page: a name line, then a role line, starts a row.

    When the page puts a blank line between the name and the role (FamilySearch does), only that
    shape starts a row, so a 'Spouse' label inside a row is read as a field, not as a new row."""
    lines, blank = [], False
    for raw in text.splitlines():
        if raw.strip():
            lines.append((raw.strip(), blank))
            blank = False
        else:
            blank = True
    key = [' '.join(norm(l)) for l, _ in lines]
    starts = [i for i in range(len(lines) - 1) if key[i + 1] in ROLES and key[i] not in ROLES
              and not BIRTH_TEXT.match(lines[i][0]) and not DEATH_TEXT.match(lines[i][0])]
    if any(lines[i + 1][1] for i in starts):
        starts = [i for i in starts if lines[i + 1][1]]
    rows = []
    for n, i in enumerate(starts):
        body = [l for l, _ in lines[i + 2:(starts[n + 1] if n + 1 < len(starts) else len(lines))]]
        c = record('text', '', lines[i][0], lines[i + 1][0], key[i + 1] in PRINCIPAL)
        ev = {}
        j = 1   # body[0] is the collection title: 'Baptism Register 1850-1900' is not an event
        while j < len(body):
            line = body[j]
            first = (norm(line) or [''])[0]
            if BIRTH_TEXT.match(line):
                kind = {'birth': 'birth', 'nacimiento': 'birth', 'nacido': 'birth', 'christening': 'christening'}.get(first, 'baptism')
            elif DEATH_TEXT.match(line):
                kind = {'death': 'death', 'defuncion': 'death', 'fallecimiento': 'death', 'muerte': 'death'}.get(first, 'burial')
            else:
                kind = None
            if kind:
                # the year sits on the event line, or on the next line when the date is on its own line
                k = j if years(line) else (j + 1 if j + 1 < len(body) and years(body[j + 1]) else None)
                if k is not None and kind not in ev:
                    place = body[k + 1] if k + 1 < len(body) and not NOT_A_PLACE.match(body[k + 1]) else ''
                    ev[kind] = (years(body[k]), place, qualifier(body[k]))
                    j = k
            m = re.match(SPOUSE_LABEL + r'\s*:?\s*(.*)$', line, re.I)
            if m:
                value = m.group(2) or (body[j + 1] if j + 1 < len(body) else '')
                c['relatives'] += [{'role': 'spouse', 'name': s} for s in re.split(r'\s*[,;]\s*|\s+(?:and|y)\s+', value) if s.strip()]
                j += 0 if m.group(2) else 1
            j += 1
        for kind in ('birth', 'baptism', 'christening', 'death', 'burial'):
            if kind in ev:
                _set_event(c, kind, *ev[kind])
        rows.append(c)
    return rows


# --- scoring ----------------------------------------------------------------------------------------

def parse_facts(s):
    f = {}
    for part in (s or '').split():
        if '=' in part:
            k, v = part.split('=', 1)
            f[k] = v.replace('_', ' ')
    return f


def _surname_at(s, tokens):
    """Index of the first token of a whole surname in tokens, or None: every significant token present,
    or an exact split (Le Noir = Lenoir), never a substring."""
    sig = [w for w in s if w not in NAME_PARTICLES] or s
    if s and all(w in tokens for w in sig):
        return min(tokens.index(w) for w in sig)
    joined = ''.join(s)
    for i in range(len(tokens)):
        for j in range(i + 1, min(len(tokens), i + 3) + 1):
            if ''.join(tokens[i:j]) == joined:
                return i
    return None


def _surname_in(s, tokens):
    return _surname_at(s, tokens) is not None


def _place_match(want, have):
    """The most specific part of the tree's place (before the first comma) must be in the row's place.
    A row that only says 'Spain' never matches 'Murcia, Spain'; a shared 'San' or 'La' never counts."""
    first = norm(want.split(',')[0])
    sig = [w for w in first if w not in PLACE_GENERIC] or first
    tokens = norm(have)
    return bool(sig) and all(w in tokens for w in sig)


def _spouse_match(want, spouses):
    """Given name and a surname of the tree's spouse, both inside ONE spouse entry of the row."""
    w = norm(want)
    rest = [t for t in w[1:] if t not in NAME_PARTICLES]
    if not rest:
        return None
    for s in spouses:
        t = norm(s)
        if w[0] in t and any(r in t for r in rest):
            return s
    return False


def scoring_events(events):
    """A named substitute can help rank a lead, without becoming a birth or death in the result."""
    return {k: next(((kind, events[kind]) for kind in (k,) + alternatives if events.get(kind)), (k, {}))
            for k, alternatives in (('birth', ('baptism', 'christening')), ('death', ('burial', 'cremation')))}


def _open_bounds(span, qualifier):
    """An open date can constrain a comparison, but never corroborate a match."""
    return (float('-inf') if qualifier == 'before' else span[0],
            float('inf') if qualifier == 'after' else span[1])


def score(c, given, surnames, facts, spouse='', window=3):
    """(tier, points, reasons) for one row. Never drops a row: a rejection is a tier, not a cut."""
    rn = norm(c['name'])
    rs = norm(' '.join(c['surnames'])) if c.get('surnames') is not None else rn
    ev = scoring_events(c.get('events') or {})
    sur = [norm(s) for s in surnames if norm(s)]
    parts = c['name'].split(',')
    while len(parts) > 1 and all(w in NAME_SUFFIXES for w in norm(parts[-1])):   # 'Juan Garcia,' or ', Jr'
        parts.pop()
    head, comma, tail = ','.join(parts[:-1]), len(parts) > 1, parts[-1]
    if c.get('given') is not None:
        rg = norm(c['given'])
    elif comma:   # surname first, split at the last comma: 'Garcia Martin, Juan', 'Garcia, Martin, Juan'
        rg = norm(tail)
        if c.get('surnames') is None:
            rs = norm(head)
    else:   # only the full name: the given name is what comes before the first surname, at least one word
        at = [i for i in (_surname_at(x, rn) for x in sur) if i is not None]
        rg = rn[:max(1, min(at))] if at else rn
    g = [w for w in norm(given) if w not in NAME_PARTICLES]
    pts, why, agree, conflict = 0, [], 0, False

    s1 = bool(sur) and _surname_in(sur[0], rs)
    s2 = len(sur) > 1 and _surname_in(sur[1], rs)
    if s1:
        pts += 2 + (1 if s2 else 0); why.append('surname1' + ('+2' if s2 else ''))
    elif s2:
        pts += 1; why.append('surname2 only')
    elif sur:
        why.append('surname differs')
    else:
        why.append('no surname to check')
    gm = None
    if g and g[0] in rg:
        gm = 'given'
    elif g and any(w in rg for w in g[1:]):
        gm = 'given (other part)'
    elif g and any(len(w) >= 4 and difflib.SequenceMatcher(None, g[0], w).ratio() >= 0.8 for w in rg):
        gm = 'given variant'
    if gm:
        pts += 1 if gm == 'given variant' else 2; why.append(gm)
    else:
        why.append('given differs' if g else 'no given name to check')

    for key, kind in (('by', 'birth'), ('dy', 'death')):
        source, event = ev[kind]
        key_label = key if source == kind else '%s (%s proxy)' % (key, source)
        want, have = years(facts.get(key, '')), _year_range(event)
        if not want or not have:
            continue
        wq, hq = qualifier(facts[key]), event.get('qual')
        if 'unknown-range' in (wq, hq):
            why.append('%s date interval with unresolved endpoint; review' % key_label)
            continue
        wlo, whi = _open_bounds(want, wq)
        hlo, hhi = _open_bounds(have, hq)
        if hlo - window <= whi and wlo <= hhi + window:
            if wq in ('before', 'after') or hq in ('before', 'after'):
                why.append('%s open-ended date; review' % key_label)
                continue
            agree += 1
            exact = want[0] == want[1] == have[0] == have[1] and not (wq or hq)   # equal ranges only overlap
            pts += 3 if exact else 2
            why.append('%s %s%s%s' % (key_label, _span(have), '=' if exact else '~', _span(want)))
        elif source != kind:
            why.append('%s %s outside search window; review' % (key_label, _span(have)))
        else:
            conflict = True; why.append('%s %s contradicts %s' % (key_label, _span(have), _span(want)))
    for key, kind in (('bp', 'birth'), ('dp', 'death')):   # each place against its own event, never across
        source, event = ev[kind]
        key_label = key if source == kind else '%s (%s proxy)' % (key, source)
        have = event.get('place')
        if facts.get(key) and have and _place_match(facts[key], have):
            agree += 1; pts += 2; why.append('%s %s' % (key_label, facts[key]))
    if spouse:
        m = _spouse_match(spouse, [x['name'] for x in c.get('relatives') or [] if x.get('role') == 'spouse'])
        if m is None:
            why.append('spouse needs a given name and a surname')
        elif m:
            agree += 1; pts += 2; why.append('spouse ' + m)
    if 'unclassified' in (c.get('events') or {}):
        why.append('Genae event type unclassified; review original; not scored as birth')
    if not c['principal']:
        why.append('matched as %s, not the principal' % (c['role'] or 'a relative'))

    name_ok = s1 and gm in ('given', 'given (other part)')
    if conflict:
        tier = 'conflict'
    elif name_ok and c['principal'] and agree >= 2:
        tier = 'strong'
    elif (s1 or s2) and gm and agree >= 1:
        tier = 'possible'
    else:
        tier = 'weak'
    return tier, pts, why


def load(path):
    """Records from one file ('-' for stdin): search JSON or normalized records when it parses, else page text."""
    text = sys.stdin.read() if path == '-' else open(path, encoding='utf-8').read()
    try:
        doc = json.loads(text)
    except ValueError:
        return text_rows(text)
    if isinstance(doc, dict) and 'candidates' in doc:
        return normalized_rows(doc)
    if not isinstance(doc, dict) or 'entries' not in doc:
        raise ValueError('%s is JSON but neither a FamilySearch search result nor {"candidates": [...]}' % path)
    return gedcomx_rows(doc)


def rank(rows, given, surnames, facts, spouse=''):
    out = []
    for i, c in enumerate(rows):
        tier, pts, why = score(c, given, surnames, facts, spouse)
        b, d = c['events'].get('birth') or {}, c['events'].get('death') or {}
        out.append({'tier': tier, 'score': pts, 'source': c['source'], 'name': c['name'], 'role': c['role'], 'id': c['id'],
                    'by': b.get('year'), 'bp': b.get('place', ''), 'dy': d.get('year'), 'dp': d.get('place', ''),
                    'relatives': c['relatives'], 'why': why, 'n': i + 1})
        proxy = {k: dict(event, kind=source) for k, (source, event) in scoring_events(c['events']).items()
                 if source != k}
        if proxy:
            out[-1]['scoring_proxy'] = proxy
    out.sort(key=lambda r: (TIERS.index(r['tier']), -r['score'], r['n']))
    return out


def main(argv=None):
    p = argparse.ArgumentParser(prog='gwt-rank', description=__doc__.split('\n')[0])
    p.add_argument('files', nargs='+', help="search JSON or page text; '-' reads stdin")
    p.add_argument('--given', default='', help='given name(s) as in the tree')
    p.add_argument('--surname', action='append', default=[], help='first surname, then again for the second')
    p.add_argument('--facts', default='', help="'by=1901 bp=Madrid dy=1970 dp=Murcia', spaces in places as _")
    p.add_argument('--spouse', default='', help='spouse given name and surname')
    p.add_argument('--format', choices=('tsv', 'json'), default='tsv')
    a = p.parse_args(argv)
    if not a.given and not a.surname:
        p.error('give --given, --surname or both')
    rows = []
    try:
        for f in a.files:
            rows += load(f)
        res = rank(rows, a.given, a.surname, parse_facts(a.facts), a.spouse)
    except (OSError, ValueError, UnicodeDecodeError, TypeError, AttributeError, KeyError) as exc:
        # a malformed file is "nothing read" (2), never "rows read, none strong" (1)
        print('gwt-rank: %s: %s' % (type(exc).__name__, exc), file=sys.stderr)
        return 2
    if not rows:
        print('gwt-rank: no rows to rank: 0 results, not a results page, or not loaded', file=sys.stderr)
        return 2
    for r in res:
        if a.format == 'json':
            print(json.dumps(r, ensure_ascii=False))
        else:
            print('\t'.join(re.sub(r'[\t\r\n]+', ' ', str(v)) for v in (r['tier'], r['score'], r['id'], r['name'], r['role'], r['by'] or '', r['bp'],
                                            r['dy'] or '', r['dp'], '; '.join(r['why']))))
    counts = {t: sum(r['tier'] == t for r in res) for t in TIERS}
    print('gwt-rank: %d rows, %s' % (len(res), ', '.join('%d %s' % (counts[t], t) for t in TIERS)), file=sys.stderr)
    return 0 if counts['strong'] else 1


if __name__ == '__main__':
    sys.exit(main())
