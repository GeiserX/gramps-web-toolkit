#!/usr/bin/env python3
"""gwt-leads: turn the gaps of a tree dump into research tasks for gwt-queue.

Reads an offline dump (the JSON `gwt-check dump` writes, or a `gwt-apply` snapshot; gzipped or not) and never
touches the tree. Exit 2 on a file that is not a dump, never a silent empty list. Prints the gaps highest priority first: direct ancestors of --root count
100 minus a point per generation (never below 40), everyone else 10.

  gwt-leads [--root I0001] [--kinds branch-end,missing-vital,uncited] [--links FILE] [--archives FILE]
            [--parent-hints] [--online-first] [--limit N] [--books FILE] [--format tsv|json|queue|ficha] DUMP

Gaps:
  branch-end     a person with no birth parents recorded: where a line stops
  missing-vital  no birth (or baptism), no marriage (a family with children but no marriage event) or, for people
                 born in --living-after or earlier, no death (or burial); or such an event with no date or no place
  uncited        a birth or death event (or its baptism or burial stand-in) with no citation
  unsupported-link  (only with --links, the report `gwt-check links --json` wrote from the same dump) a birth
                 link whose cited records name neither parent, or only one of two: words only, never a wrong link

Only the person's own events count: refs with role Primary, the birth and death the person points at first.
People who may be living (no death, burial or cremation, and no date of theirs or of a descendant that proves a
birth in --living-after or earlier) and people or events marked private are held back from every format; their Gramps ids go to stderr.

`--fs-registro FILE` (the shared FS register, the gwt-fsrestrict CSV) marks the birth tasks whose estimated year
has no open book to search in: "antes-del-libro-libre" (before every open range) or "restringido" (no open book).
They lose priority, so the lane skips the search and the gap goes to the restricted map.

`--format ficha` prints a TSV work list for readers: one row per act to read, with the persons, the parish, a
window of years (never a date), the collection from `--archives` or `no-source`, and a key that stays the same
from one run to the next.

`--format queue` prints one JSON line per task for `gwt-queue add --jsonl - --dedupe`. `--archives FILE` (a TSV
of place -> archive rows) adds where each gap's record is kept and whether that year is online; it never fetches
anything. `--archives builtin:es,fr` (or `builtin:all`) reads the catalogue shipped in leads/archives/ instead, one
TSV per country; `gwt-leads archives probe [--country CC]` checks its addresses (maintainers only). Standard library
only.
"""
import argparse, calendar, collections, csv, datetime, gzip, json, os, re, string, sys, time, unicodedata, urllib.parse
import http.client, urllib.error, urllib.request, urllib.robotparser

ONLINE_BONUS = 3  # --online-first: priority added to a gap whose record year is online
PARENT_HINTS = 3  # --parent-hints: families named on a branch end
KINDS = ('branch-end', 'missing-vital', 'uncited', 'unsupported-link')
DEFAULT_KINDS = ('branch-end', 'missing-vital', 'uncited')  # unsupported-link needs --links, so it is asked for
LINK_GAPS = {'cited, names neither': 'a cited record names neither parent',
             'a record names one': 'records name only one of the two parents'}
# the other levels gwt-check links writes; a cited link has its own source on the child_ref; 'no record names a
# parent' means no cited birth or baptism at all, which uncited and missing-vital already list
LINK_NOT_GAPS = ('the link itself is cited', 'birth record names both', 'other record names both', 'no record names a parent')
BIRTH_LIKE = ('Birth', 'Baptism', 'Christening')   # in order of preference
DEATH_LIKE = ('Death', 'Burial', 'Cremation')
MARRIAGE_LIKE = ('Marriage',)
FACT_KEYS = {'Birth': 'b', 'Baptism': 'bap', 'Christening': 'bap', 'Death': 'd', 'Burial': 'bur', 'Cremation': 'bur'}
# Gramps date modifiers: 0 none, 1 before, 2 after, 3 about, 4 range, 5 span, 6 text only, 7 from, 8 to
MODIFIER_MARK = {1: '<', 2: '>', 3: '~', 4: '~', 5: '~', 7: '>', 8: '<'}
ABOUT_SLACK = 10  # an "about" or estimated year may be this many years early, for the living test
ARCHIVE_COLUMNS = ('match', 'archive', 'series', 'years', 'url')  # --archives: every one must be in the header
ARCHIVE_OPTIONAL = ('access',)
ACCESS = ('online', 'browser', 'letter', 'unknown')  # an empty access cell reads as unknown
URL_FIELDS = ('place', 'year')
# --archives builtin:CC: the catalogue shipped in leads/archives/<CC>.tsv (XX.tsv: sources for several countries)
BUILTIN = 'builtin:'
CATALOGUE_COLUMNS = ('match', 'match_level', 'archive', 'series', 'record_types', 'years', 'civil_start', 'url',
                     'access', 'robots', 'coverage_places', 'tested', 'notes')
CATALOGUE_LEVELS = ('world', 'country', 'region', 'place')  # world rows match '*', any place at all
CATALOGUE_ACCESS = ('online', 'browser', 'login', 'paid', 'letter', 'in-person')
CATALOGUE_ROBOTS = ('', 'ok', 'disallow', 'challenge')  # empty: not known
RECORD_TYPES = ('birth', 'marriage', 'death', 'census', 'migration', 'military', 'probate', 'land', 'notarial', 'court',
                'press', 'directory', 'tree', 'gazetteer', 'catalogue', 'other')
CATALOGUE_URL_FIELDS = URL_FIELDS + ('surname', 'given', 'code', 'year_from', 'year_to')
YEAR_WINDOW = 5  # {year_from} and {year_to}: this many years either side of {year}
NOTE_HINTS = 3   # a queue note lists at most this many catalogue hints per record
PROBE_AGENT = 'gramps-web-toolkit archives probe (+https://github.com/GeiserX/gramps-web-toolkit)'
PROBE_VALUES = {'place': 'Example', 'year': 1900, 'surname': 'Example', 'given': 'Anna', 'code': '00000',
                'year_from': 1895, 'year_to': 1905}  # invented: a probe never searches for a real person


class BadInput(Exception):
    pass


def default_living_after():
    return datetime.date.today().year - 100


SNAPSHOT_FORMAT = 'gwt-apply-snapshot/1'
# a gwt-apply snapshot keys objects by Gramps class; a gwt-check dump by REST namespace
SNAPSHOT_KEYS = {'Person': 'people', 'Family': 'families', 'Event': 'events', 'Place': 'places',
                 'Citation': 'citations', 'Source': 'sources'}
ACCEPTED = 'a gwt-check dump or a gwt-apply snapshot'


def checked_path(path):
    """A file named on the command line, made absolute with every symlink and `..` resolved, so the file that is
    opened is the one that is reported. Resolving is not a security check and confines nothing: any local path,
    inside the repository or not, is intended. What is refused, as BadInput, is a path with a NUL byte and an
    existing path that is not a regular file (a directory, a device, a pipe). A missing file is left to open()."""
    raw = os.fspath(path)
    if '\0' in os.fsdecode(raw):
        raise BadInput(f'{os.fsdecode(raw)!r}: the path contains a NUL byte')
    real = os.path.realpath(raw)
    if os.path.exists(real) and not os.path.isfile(real):
        raise BadInput(f'{os.fsdecode(raw)}: not a regular file')
    return real


def os_text(exc, real, path):
    """An error's text with the resolved path shown as the user typed it."""
    return str(exc).replace(real, path)


def read_json_file(path, *, object_pairs_hook=None):
    """The parsed JSON of a file, gzipped or not (BadInput when it cannot be read as JSON)."""
    real = checked_path(path)
    try:
        with open(real, 'rb') as f:
            gz = f.read(2) == b'\x1f\x8b'
        with (gzip.open if gz else open)(real, 'rt', encoding='utf-8') as f:
            return json.load(f, object_pairs_hook=object_pairs_hook)
    except (OSError, ValueError, EOFError) as exc:
        raise BadInput(f'{path}: not JSON, so not {ACCEPTED} ({os_text(exc, real, path)})')


def snapshot_objects(path, data):
    """The type -> list map of a parsed dump or snapshot (BadInput when it is neither)."""
    snapshot = isinstance(data, dict) and data.get('format') == SNAPSHOT_FORMAT
    if isinstance(data, dict):
        data = data.get('objects', data)
    if not isinstance(data, dict):
        raise BadInput(f'{path}: not {ACCEPTED}: expected a JSON object with one list per type')
    if snapshot:
        data = {SNAPSHOT_KEYS[k]: v for k, v in data.items() if k in SNAPSHOT_KEYS}
    bad = [t for t in ('people', 'families', 'events') if not isinstance(data.get(t), list)]
    if bad:
        raise BadInput(f"{path}: no {', '.join(bad)} list: is this {ACCEPTED}?")
    if not data['people']:
        raise BadInput(f'{path}: the dump holds no people')
    return data


def load(path, *, unique_handles=False, object_pairs_hook=None):
    """The people, families, events and places of a `gwt-check dump` file ({tree, dumped_at, objects: {people:
    [...]}}) or of a `gwt-apply` snapshot ({format: gwt-apply-snapshot/1, objects: {Person: [...]}}), gzipped or
    not. A bare {people: [...]} map is read too. Anything else is an error, never an empty result."""
    data = snapshot_objects(path, read_json_file(path, object_pairs_hook=object_pairs_hook))
    out = {}
    for t in ('people', 'families', 'events'):
        bad = [o for o in data[t] if not isinstance(o, dict) or 'handle' not in o]
        if bad:
            raise BadInput(f'{path}: {len(bad)} {t} records are not objects with a handle: is this {ACCEPTED}?')
        if unique_handles and (any(not isinstance(o['handle'], str) or not o['handle'] for o in data[t])
                               or len({o['handle'] for o in data[t]}) != len(data[t])):
            raise BadInput(f'{path}: invalid or duplicate {t} handle')
        out[t] = {o['handle']: o for o in data[t]}
    places = data.get('places', [])
    if not isinstance(places, list) or any(not isinstance(o, dict) or 'handle' not in o for o in places):
        raise BadInput(f'{path}: places must be a list of objects with a handle')
    if object_pairs_hook is not None and any(not isinstance(o['handle'], str) or not o['handle'] for o in places):
        raise BadInput('malformed place handle in the dump')
    if unique_handles and len({o['handle'] for o in places}) != len(places):
        raise BadInput('duplicate place handle in the dump')
    out['places'] = {o['handle']: o for o in places}
    if unique_handles:  # the puntas review needs citation/source visibility, never their contents
        for bucket in ('citations', 'sources'):
            values = data.get(bucket)
            if not isinstance(values, list):
                continue
            # Count all raw IDs, including rows whose handles are unusable. Filtering by handle first
            # would make an ID shared with a discarded row appear unique.
            ids = collections.Counter(o['gramps_id'] for o in values
                                      if isinstance(o, dict) and isinstance(o.get('gramps_id'), str))
            records = [o for o in values if isinstance(o, dict) and isinstance(o.get('handle'), str) and o['handle']]
            counts = collections.Counter(o['handle'] for o in records)
            out[bucket] = {o['handle']: {k: o[k] for k in ('gramps_id', 'private', 'source_handle') if k in o}
                           for o in records if counts[o['handle']] == 1
                           and isinstance(o.get('gramps_id'), str) and ids[o['gramps_id']] == 1}
    return out


def text_of(value):
    """A Gramps enum as the dump has it: a plain string, or {"string": ...}."""
    return (value.get('string') if isinstance(value, dict) else value) or ''


def etype(ev):
    return text_of(ev.get('type'))


def year(ev):
    """The structured year of an event's date, or None (no date, or text only)."""
    d = ev.get('date') or {}
    if d.get('modifier') == 6:
        return None
    v = d.get('dateval') or []
    y = d.get('year') if isinstance(d.get('year'), int) and d.get('year') else None
    return y or (v[2] if len(v) > 2 and isinstance(v[2], int) and v[2] else None)


def latest_year(ev):
    """The latest year the event can be in, for the living test: the end of a range or span, the year plus
    ABOUT_SLACK for an "about" or estimated date, None for "after" or "from" (no upper bound) or no year."""
    y = year(ev) if ev else None
    if not y:
        return None
    d = ev.get('date') or {}
    m = d.get('modifier') or 0
    if m in (2, 7):
        return None
    if m in (4, 5):
        v = d.get('dateval') or []
        return v[6] if len(v) > 6 and isinstance(v[6], int) and v[6] >= y else y
    if m == 3 or (d.get('quality') or 0):
        return y + ABOUT_SLACK
    return y


def year_text(ev):
    """The year as a search filter: '1860' only for a plain, regular date; '~1860', '<1860' or '>1860' when the
    date is about, a range, before, after or estimated. '' when there is no year."""
    y = year(ev)
    if not y:
        return ''
    d = ev.get('date') or {}
    mark = MODIFIER_MARK.get(d.get('modifier') or 0, '')
    if not mark and (d.get('quality') or 0):
        mark = '~'
    return f'{mark}{y:d}'


def date_gap(ev):
    """'' if the event has a structured year; else why it has none: no date at all, or text we cannot read as a year."""
    if year(ev):
        return ''
    text = ((ev.get('date') or {}).get('text') or '').strip()
    return f'has date text without an interpretable year ({text})' if text else 'has no date'


def place_chain(T, handle):
    """Every level of a place, the place itself first: ['Parish', 'Town', 'Province', 'Country']."""
    names = []
    seen = set()
    while handle and handle not in seen:
        seen.add(handle)
        pl = T.get('places', {}).get(handle) or {}
        n = pl.get('name')
        name = ((n.get('value') if isinstance(n, dict) else n) or pl.get('title') or '').strip()
        if name:
            names.append(name)
        refs = pl.get('placeref_list') or []
        handle = refs[0].get('ref') if refs and isinstance(refs[0], dict) else None
    return names


def place_name(T, handle, levels=2):
    """The place and the one it sits in, 'Parish, Town', from the dump's place hierarchy."""
    return ', '.join(place_chain(T, handle)[:levels])


def fold(text):
    """Names compare folded the way gwt-ledger's normalize folds them: case, accents and punctuation do not count,
    «Saint-Éxemple» == «saint exemple». A copy of that rule until the shared core lands."""
    text = unicodedata.normalize('NFKD', (text or '').casefold())
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[^\W_]+', text))


def parse_years(text):
    """'1600-1792,1850' -> [(1600, 1792), (1850, 1850)]; '' -> []. Anything else is BadInput."""
    out = []
    for part in (x.strip() for x in text.split(',')) if text.strip() else ():
        m = re.fullmatch(r'(\d{1,4})(?:\s*-\s*(\d{1,4}))?', part)
        if not m or int(m.group(2) or m.group(1)) < int(m.group(1)):
            raise BadInput(f'years {text!r}: write ranges like 1793-1902, comma-separated')
        out.append((int(m.group(1)), int(m.group(2) or m.group(1))))
    return out


def load_archives(path):
    """An --archives TSV as {folded match: row}, the first row of a name kept: a header with match, archive, series,
    years, url (access optional), then one row per place name. Read as plain tab-separated text, like the ledger and
    the queue: a quote is a character, never a field delimiter. A missing, unknown or repeated column, a bad years
    cell, an access value outside ACCESS or a url placeholder other than {place} and {year} is BadInput, never a row
    skipped in silence."""
    header, rows = read_archive_rows(path)
    check_archive_header(path, header)
    index = {}
    for n, row in enumerate(rows, 2):
        where = f'{path} line {n}'
        row = clean_archive_row(row, where)
        check_archive_url(row['url'], where)
        years = archive_years(row['years'], where)
        index.setdefault(fold(row['match']), {'archive': row['archive'], 'series': row['series'], 'years': years,
                                              'url': row['url'], 'access': row['access']})  # the first row of a name wins
    return index


def read_archive_rows(path):
    """(header, rows) of an --archives file: stripped column names and one dict per line (BadInput when unreadable)."""
    real = checked_path(path)
    try:
        with open(real, encoding='utf-8-sig', newline='') as fh:
            reader = csv.DictReader(fh, delimiter='\t', quoting=csv.QUOTE_NONE)
            header = [h.strip() for h in reader.fieldnames or []]
            reader.fieldnames = header
            rows = list(reader)
    except UnicodeDecodeError:
        raise BadInput(f'{path}: the file is not UTF-8; save it as UTF-8 text, tab-separated')
    except (OSError, csv.Error) as exc:
        raise BadInput(f'{path}: {os_text(exc, real, path)}')
    return header, rows


def check_archive_header(path, header):
    """BadInput for a missing, unknown or repeated column of an --archives header."""
    missing = [c for c in ARCHIVE_COLUMNS if c not in header]
    unknown = [c or '(empty)' for c in header if c not in ARCHIVE_COLUMNS + ARCHIVE_OPTIONAL]
    if missing or unknown:
        problems = '; '.join(x for x in (f"missing column {', '.join(missing)}" if missing else '',
                                         f"unknown column {', '.join(unknown)}" if unknown else '') if x)
        raise BadInput(f"{path}: {problems}; the columns are {', '.join(ARCHIVE_COLUMNS)}, "
                       f"plus {', '.join(ARCHIVE_OPTIONAL)} if you want it")
    repeated = sorted({c for c in header if header.count(c) > 1})
    if repeated:
        raise BadInput(f"{path}: column {', '.join(repeated)} appears more than once")


def clean_archive_row(row, where):
    """An --archives row with stripped cells and its access resolved (empty reads as unknown); BadInput for a row
    with extra cells, an empty match or archive, or an access outside ACCESS."""
    if None in row:
        raise BadInput(f'{where}: the row has more cells than the header')
    row = {k: (v or '').strip() for k, v in row.items()}  # trailing empty cells may be left out
    if not fold(row['match']) or not row['archive']:
        raise BadInput(f'{where}: match and archive must not be empty')
    access = row.get('access') or 'unknown'
    if access not in ACCESS:
        raise BadInput(f"{where}: access {access!r} is not one of {', '.join(ACCESS)}")
    row['access'] = access
    return row


def check_archive_url(url, where):
    """BadInput for a url template with a placeholder other than {place} and {year}, or one that does not parse."""
    try:
        fields = [(f, spec, conv) for _, f, spec, conv in string.Formatter().parse(url) if f is not None]
    except ValueError as exc:
        raise BadInput(f'{where}: url: {exc}')
    bad = [f for f, spec, conv in fields if f not in URL_FIELDS or spec or conv]
    if bad:
        raise BadInput(f'{where}: url placeholder {{{bad[0]}}} unknown; only {{place}} and {{year}}')


def archive_years(text, where):
    """parse_years with the row's position in the message."""
    try:
        return parse_years(text)
    except BadInput as exc:
        raise BadInput(f'{where}: {exc}')


def exact_year(ev):
    """The year to test against online ranges: a plain or "about" (or estimated) year; None for before, after,
    a range or span, text only, or no year."""
    d = ev.get('date') or {}
    return year(ev) if (d.get('modifier') or 0) in (0, 3) else None


def where_of(T, ev, archives):
    """The archive row for an event's place (archives as load_archives returns it): the row whose match is the
    deepest level of the place hierarchy, the first such row in the file on a tie. None when no row matches, the event has no place or is private."""
    if not ev or ev.get('private') is True:
        return None
    chain = place_chain(T, ev.get('place'))
    folded = [fold(n) for n in chain]
    row = next((archives[n] for n in folded if n in archives), None)  # one lookup per level, the deepest first
    if row is None:
        return None
    y = exact_year(ev)
    url = row['url'].format(place=urllib.parse.quote(chain[0], safe=''), year=y or '')  # fields checked on load
    return {'archive': row['archive'], 'series': row['series'], 'url': url,
            'online': None if y is None else any(a <= y <= b for a, b in row['years']), 'access': row['access']}


def catalogue_dir():
    """The shipped catalogue: leads/archives/ in a clone, gwt_leads_archives/ beside the module in the wheel."""
    here = os.path.dirname(os.path.abspath(__file__))
    for name in ('archives', 'gwt_leads_archives'):
        if os.path.isdir(os.path.join(here, name)):
            return os.path.join(here, name)
    raise BadInput('the built-in archives catalogue is not installed next to %s' % __file__)


def catalogue_codes(directory):
    return sorted((f[:-4] for f in os.listdir(directory) if re.fullmatch(r'[A-Z]{2}\.tsv', f)),
                  key=lambda c: (c == 'XX', c))  # several-country rows last


def parse_catalogue_years(text):
    """parse_years plus an open end: '1871-' reads as 1871 to 9999, a source that still runs."""
    return parse_years(re.sub(r'(\d{1,4})\s*-\s*(?=,|$)', r'\1-9999', text.strip()))


def read_catalogue(path):
    """One catalogue TSV as a list of rows. Stricter than an --archives file, because we ship it: the header is
    CATALOGUE_COLUMNS in that order, every row has every cell, and every value is checked. BadInput on anything else."""
    try:
        with open(path, encoding='utf-8', newline='') as fh:
            lines = fh.read().split('\n')
    except (OSError, UnicodeDecodeError) as exc:
        raise BadInput('%s: %s' % (path, exc))
    if lines and lines[-1] == '':
        lines.pop()
    if not lines or tuple(lines[0].split('\t')) != CATALOGUE_COLUMNS:
        raise BadInput('%s: the header must be %s' % (path, '\\t'.join(CATALOGUE_COLUMNS)))
    rows = []
    for n, line in enumerate(lines[1:], 2):
        where = '%s line %d' % (path, n)
        cells = line.split('\t')
        if len(cells) != len(CATALOGUE_COLUMNS):
            raise BadInput('%s: %d cells, want %d' % (where, len(cells), len(CATALOGUE_COLUMNS)))
        row = dict(zip(CATALOGUE_COLUMNS, cells))
        if any(v != v.strip() for v in cells):
            raise BadInput('%s: a cell starts or ends with a space' % where)
        folded = [fold(m) if m != '*' else '*' for m in row['match'].split('|')]
        if not all(folded) or len(set(folded)) != len(folded):
            raise BadInput('%s: match %r has an empty or repeated name' % (where, row['match']))
        if row['match_level'] not in CATALOGUE_LEVELS or (row['match_level'] == 'world') != (folded == ['*']):
            raise BadInput('%s: match_level %r: one of %s, and world exactly when match is *' % (
                where, row['match_level'], ', '.join(CATALOGUE_LEVELS)))
        types = row['record_types'].split(',')
        if not row['archive'] or not set(types) <= set(RECORD_TYPES) or len(set(types)) != len(types):
            raise BadInput('%s: archive must not be empty and record_types must be some of %s' % (
                where, ', '.join(RECORD_TYPES)))
        if row['access'] not in CATALOGUE_ACCESS or row['robots'] not in CATALOGUE_ROBOTS:
            raise BadInput('%s: access %r or robots %r unknown' % (where, row['access'], row['robots']))
        if not re.fullmatch(r'(\d{4})?', row['civil_start']):
            raise BadInput('%s: civil_start %r is not a year' % (where, row['civil_start']))
        if row['tested']:
            try:
                datetime.date.fromisoformat(row['tested'])
            except ValueError:
                raise BadInput('%s: tested %r is not a date (YYYY-MM-DD)' % (where, row['tested']))
        try:
            years = parse_catalogue_years(row['years'])
            fields = [part[1:] for part in string.Formatter().parse(row['url']) if part[1] is not None]
        except (BadInput, ValueError) as exc:
            raise BadInput('%s: %s' % (where, exc))
        bad = [f for f, spec, conv in fields if spec or conv or f not in CATALOGUE_URL_FIELDS]
        if bad:
            raise BadInput('%s: url placeholder {%s} unknown; only %s' % (
                where, bad[0], ', '.join('{%s}' % f for f in CATALOGUE_URL_FIELDS)))
        if row['url'] and not row['url'].startswith(('https://', 'http://')):
            raise BadInput('%s: url must start with https:// or http://' % where)
        cover = [fold(c) for c in row['coverage_places'].split('|') if c.strip()]
        rows.append(dict(row, names=folded, record_types=frozenset(types), years_text=row['years'], years=years,
                         coverage=frozenset(cover),
                         line=n))
    return rows


def load_catalogue(spec, directory=None):
    """--archives builtin:es,fr (codes in any case, comma-separated) or builtin:all, as {folded name: [rows]} in file
    order, the files in the order asked. An unknown code is BadInput naming the codes there are. A region or place
    row of a country file carries home (its file's country names) and countries (every country name the catalogue
    knows), so catalogue_hints can refuse it for a same-name place in another country."""
    directory = directory or catalogue_dir()
    have = catalogue_codes(directory)
    asked = [c.strip().upper() for c in spec[len(BUILTIN):].split(',') if c.strip()]
    if asked == ['ALL']:
        asked = have
    unknown = [c for c in asked if c not in have]
    if not asked or unknown:
        raise BadInput('%s: no built-in catalogue %s; there are %s, and all' % (
            spec, ', '.join(unknown) or '(none named)', ', '.join(c.lower() for c in have)))
    files = {code: read_catalogue(os.path.join(directory, code + '.tsv')) for code in have}
    countries = frozenset(n for rows in files.values() for r in rows if r['match_level'] == 'country' for n in r['names'])
    index = {}
    for code in dict.fromkeys(asked):
        home = frozenset(n for r in files[code] if r['match_level'] == 'country' for n in r['names'])
        for row in files[code]:
            if code != 'XX' and row['match_level'] in ('region', 'place'):
                row.update(home=home, countries=countries)
            for name in row['names']:
                index.setdefault(name, []).append(row)
    return index


def given_surname(p):
    n = (p or {}).get('primary_name') or {}
    sn = next((s.get('surname', '') for s in n.get('surname_list', []) if s.get('surname')), '')
    return (n.get('first_name') or '').strip(), sn.strip()


def fill_url(template, values):
    """A catalogue url with its placeholders filled; every value is URL-encoded, so a space or an & in a name never
    breaks the query. A value the tree does not hold is empty."""
    def q(v):
        return urllib.parse.quote(str(v), safe='')
    return template.format(**{f: q(values.get(f, '')) for f in CATALOGUE_URL_FIELDS})


def catalogue_rows(levels, catalogue):
    """The catalogue rows of a place's folded levels, deepest first, then the world rows; by access within a level."""
    named = set(levels)
    rows, seen = [], set()
    for name in levels + ['*']:
        for row in sorted(catalogue.get(name, ()), key=lambda r: CATALOGUE_ACCESS.index(r['access'])):
            if row.get('home') is not None and named & row['countries'] and not named & row['home']:
                continue  # a same-name place in another country
            if id(row) not in seen:
                seen.add(id(row))
                rows.append(row)
    return rows


def catalogue_hints(T, ev, p, catalogue):
    """(hints, outside) for the record a gap asks for, from load_catalogue's index. A row fits when one of its names
    is a level of the event's place (deepest level first, then the world rows), its record_types hold the record
    (birth for a birth or baptism, death for a death or burial), its years hold the event's year and its
    coverage_places, when it has any, include a level of the place. Rows of one level go by access (online first,
    in-person last). A region or place row of a country file fits only when the place names that country, or names
    no country the catalogue knows: Paris, Texas never gets the Archives de Paris. A row that matches a named level
    of the place and the record but not the year or the places is listed in outside with why: searching there cannot
    find this record. World rows (match *) are never listed outside; they are not about this place."""
    if not ev or ev.get('private', False) is True:
        return [], []
    want = 'birth' if etype(ev) in BIRTH_LIKE else 'death' if etype(ev) in DEATH_LIKE else None
    chain = place_chain(T, ev.get('place'))
    if want is None or not chain:
        return [], []
    levels = [fold(n) for n in chain]
    rows = catalogue_rows(levels, catalogue)
    y = exact_year(ev)
    given, surname = given_surname(p)
    place = (T.get('places', {}).get(ev.get('place')) or {})
    values = {'place': chain[0], 'year': y or '', 'surname': surname, 'given': given, 'code': place.get('code') or '',
              'year_from': y - YEAR_WINDOW if y else '', 'year_to': y + YEAR_WINDOW if y else ''}
    hints, outside = [], []
    for row in rows:
        if want not in row['record_types']:
            continue
        world = row['match_level'] == 'world'
        if row['coverage'] and not row['coverage'] & set(levels):
            outside.append({'archive': row['archive'], 'why': 'covers only ' + row['coverage_places'].replace('|', ', ')})
        elif y is not None and row['years'] and not any(lo <= y <= hi for lo, hi in row['years']):
            if not world:  # Yad Vashem's years say nothing about an 1890 death
                outside.append({'archive': row['archive'], 'why': 'covers %s, not %d' % (row['years_text'], y)})
        else:
            hints.append({'archive': row['archive'], 'series': row['series'], 'url': fill_url(row['url'], values),
                          'online': False if row['access'] != 'online' else None if y is None else True,
                          'access': row['access']})
    return hints, outside


def label(p):
    n = p.get('primary_name') or {}
    sn = ' '.join(s.get('surname', '') for s in n.get('surname_list', []) if s.get('surname'))
    return ' '.join(x for x in (n.get('first_name', ''), sn) if x) or p.get('gramps_id', '')


def weak_name(p):
    """A name too thin to search an outside site with: no given name, no surname, or none at all."""
    n = p.get('primary_name') or {}
    given = (n.get('first_name') or '').strip()
    surnames = [s.get('surname', '').strip() for s in n.get('surname_list', []) if s.get('surname', '').strip()]
    return not given or not surnames


def is_birth_relation(value):
    return text_of(value) in ('', 'Birth', 'Unknown')


def parents(T, p):
    """Birth parents only: an adoptive, step or foster family does not continue the blood line."""
    out = []
    for fh in p.get('parent_family_list', []):
        f = T['families'].get(fh) or {}
        ref = next((c for c in f.get('child_ref_list', []) if c.get('ref') == p['handle']), {})
        for h, rel in ((f.get('father_handle'), ref.get('frel')), (f.get('mother_handle'), ref.get('mrel'))):
            if h in T['people'] and is_birth_relation(rel):
                out.append(h)
    return out


def generations(T, root):
    """handle -> generation (0 = root) for the root and every ancestor, breadth first."""
    gen, queue = {root: 0}, collections.deque([root])
    while queue:
        h = queue.popleft()
        for par in parents(T, T['people'][h]):
            if par not in gen:
                gen[par] = gen[h] + 1
                queue.append(par)
    return gen


PUNTAS_ID = re.compile(r'[A-Za-z]+[0-9]+')
PUNTAS_DISPOSITIONS = {'eligible', 'protected', 'reserved'}


def puntas_public(obj):
    """An omitted privacy flag or the boolean false, not zero, null, or coerced strings."""
    return obj.get('private', False) is False


def puntas_public_value(value):
    """REST/native wrappers can carry their own privacy flag, separate from the parent object."""
    return not isinstance(value, dict) or puntas_public(value)


def puntas_structural_person(person):
    """An explicit private person can carry public reciprocal edges, never supply row evidence."""
    return person.get('private') is True or puntas_public(person)


def puntas_memberships(T):
    """Index family -> child references by child, including conflicting/duplicate backlinks."""
    listed = collections.defaultdict(list)
    for fh, f in T['families'].items():
        refs = f.get('child_ref_list', [])
        if not isinstance(refs, list):
            raise BadInput('malformed family child list in the dump')
        for ref in refs:
            if not isinstance(ref, dict) or not isinstance(ref.get('ref'), str):
                raise BadInput('malformed child reference in the dump')
            listed[ref['ref']].append((fh, ref))
    return listed


def puntas_parent_slots(T, p, listed):
    """Two structural slots, or None if the child has no unambiguous public reciprocal birth family."""
    refs = listed.get(p['handle'], ())
    recorded = p.get('parent_family_list', [])
    if len(refs) != 1 or recorded != [refs[0][0]]:
        return None  # includes one-sided, duplicate, and competing links, even from another family
    fh, child_ref = refs[0]
    if not puntas_public(child_ref):
        return None  # a private link cannot make a candidate or an anchor
    f = T['families'][fh]
    if not puntas_public(f):
        return None
    slots = []
    for field, relation in (('father_handle', 'frel'), ('mother_handle', 'mrel')):
        if field not in f:
            return None  # omitted field is not evidence of an empty slot
        h = f[field]
        if h is not None and h != '':
            parent = T['people'].get(h) if isinstance(h, str) else None
            if not parent or h == p['handle'] or not puntas_structural_person(parent):
                return None
            link_kind = child_ref.get(relation)
            if not puntas_public_value(link_kind):
                return None
            backlinks = parent.get('family_list')
            if (not isinstance(backlinks, list) or any(not isinstance(link, str) or not link for link in backlinks)
                    or backlinks.count(fh) != 1 or text_of(link_kind) != 'Birth'):
                return None
        slots.append(h or None)
    return tuple(slots) if slots[0] is None or slots[0] != slots[1] else None


def puntas_direct_generations(root, by_child):
    """Shortest distance to each verified direct, rejecting a cycle on reachable paths."""
    direct, todo = {root: 0}, collections.deque([root])
    while todo:
        child = todo.popleft()
        for parent in by_child.get(child, ()):
            if parent and parent not in direct:
                direct[parent] = direct[child] + 1
                todo.append(parent)
    # A loop can make somebody look direct solely due to malformed data. Do not output that tree.
    incoming = collections.Counter(parent for child in direct for parent in by_child.get(child, ()) if parent)
    leaves = collections.deque(h for h in direct if not incoming[h])
    acyclic = 0
    while leaves:
        child = leaves.popleft()
        acyclic += 1
        for parent in by_child.get(child, ()):
            if parent:
                incoming[parent] -= 1
                if incoming[parent] == 0:
                    leaves.append(parent)
    if acyclic != len(direct):
        raise BadInput('puntas review: cycle in registered direct path')
    return direct


def puntas_generations(root, by_child):
    """Two descendant rounds from all registered directs, not including the directs."""
    direct = puntas_direct_generations(root, by_child)
    descendants = collections.defaultdict(set)
    for child, slots in by_child.items():
        for parent in slots:
            if parent:
                descendants[parent].add(child)
    distances = {}
    frontier = set(direct) - {root}
    for distance in (1, 2):
        frontier = {child for h in frontier for child in descendants[h] if child not in direct and child not in distances}
        distances.update(dict.fromkeys(frontier, distance))
    return distances


def puntas_own_events(T, p):
    """Primary references, or None when a selected or primary path is unsafe to interpret."""
    refs = p.get('event_ref_list', [])
    if not isinstance(refs, list):
        return None
    selected = collections.defaultdict(list)
    for field, kinds in (('birth_ref_index', BIRTH_LIKE), ('death_ref_index', DEATH_LIKE)):
        index = p.get(field, -1)
        if type(index) is not int or not -1 <= index < len(refs):
            return None
        if index >= 0:
            selected[index].append(kinds)
    events = []
    for index, ref in enumerate(refs):
        if not isinstance(ref, dict) or not isinstance(ref.get('ref'), str):
            return None
        raw = ref.get('role', '')
        if not puntas_public_value(raw):
            return None
        role = raw.get('string') if isinstance(raw, dict) else raw
        if not isinstance(role, str):
            return None  # malformed role is not the native absent role
        if role not in ('', 'Primary'):
            if index in selected:
                return None  # the selected vital cannot be replaced with another event
            continue
        if not puntas_public(ref):
            return None  # without following the private link
        event = T['events'].get(ref['ref'])
        if event is None:
            return None
        if not puntas_public_value(event.get('type')):
            return None
        if index in selected and any(etype(event) not in kinds for kinds in selected[index]):
            return None
        events.append(event)
    return events


def puntas_date_bounds(event):
    """Exact or partial Gregorian bounds only; unsupported vital dates hold a row rather than proving age."""
    d = event.get('date')
    if not puntas_public_value(d):
        return None
    if not isinstance(d, dict) or any(d.get(k, 0) not in (0, None) for k in ('calendar', 'modifier', 'newyear', 'quality')):
        return None
    values = d.get('dateval')
    explicit = d.get('year')
    if values is None:
        day, month, year = 0, 0, explicit
    elif (isinstance(values, list) and len(values) == 4 and values[3] is False
          and all(type(x) is int for x in values[:3])):
        day, month, year = values[:3]
        if explicit not in (None, 0, year):
            return None
    else:
        return None
    if type(year) is not int or not 1 <= year <= 9999 or (day and not month) or not 0 <= month <= 12:
        return None
    first_month, last_month = month or 1, month or 12
    last_day = calendar.monthrange(year, last_month)[1]
    if not 0 <= day <= last_day:
        return None
    return (year, first_month, day or 1), (year, last_month, day or last_day)


def puntas_historical(events, cutoff, *, today=None):
    """A coherent visible vital timeline, bounded by a strictly non-increasing privacy cutoff."""
    birth, baptism, death, later = [], [], [], []
    groups = {'Birth': birth, 'Baptism': baptism, 'Christening': baptism,
              'Death': death, 'Burial': later, 'Cremation': later}
    if today is None:
        today = datetime.date.today().timetuple()[:3]
    for event in events:
        if not puntas_public(event):
            return False  # do not inspect its date; it might contradict the public events
        kind = etype(event)
        if not isinstance(kind, str):
            return False
        if kind not in groups:
            continue
        bounds = puntas_date_bounds(event)
        if bounds is None or bounds[0] > today:
            return False
        if kind in BIRTH_LIKE and bounds[1][0] > cutoff:
            return False
        groups[kind].append(bounds)
    for same_act in (birth, death):
        if same_act and max(x[0] for x in same_act) > min(x[1] for x in same_act):
            return False  # two disjoint dates for the same vital event
    earlier = None
    for sequence in (birth, baptism, death, later):
        if not sequence:
            continue
        if earlier is not None and earlier > min(x[1] for x in sequence):
            return False  # for example an old baptism before the earliest possible birth
        earliest = max(x[0] for x in sequence)
        earlier = earliest if earlier is None else max(earlier, earliest)
    return any(high[0] <= cutoff for _, high in birth + baptism + death + later)


def puntas_metadata(records, prefix):
    """Only unique, correctly typed public records can supply a cue."""
    ids = {h: o.get('gramps_id') for h, o in records.items()}
    valid = {h: gid for h, gid in ids.items() if isinstance(gid, str) and re.fullmatch(prefix + r'[0-9]+', gid)}
    counts = collections.Counter(valid.values())
    return {h: records[h] for h, gid in valid.items() if counts[gid] == 1 and puntas_public(records[h])}


def puntas_public_citations(T):
    sources = puntas_metadata(T.get('sources', {}), 'S')
    citations = puntas_metadata(T.get('citations', {}), 'C')
    return {h for h, o in citations.items()
            if isinstance(o.get('source_handle'), str) and o['source_handle'] in sources}


def puntas_review(T, root_gid, scope, living_after):
    """Build an offline, private review list, never genealogy, assignments or change-list operations."""
    cutoff = min(living_after, default_living_after())
    people = T['people']
    roots = [p for p in people.values() if p.get('gramps_id') == root_gid]
    if len(roots) != 1 or not isinstance(root_gid, str) or not PUNTAS_ID.fullmatch(root_gid):
        raise BadInput('puntas review needs a unique valid root ID in the dump')
    listed = puntas_memberships(T)
    slots = {h: v for h, p in people.items() if puntas_structural_person(p)
             and (v := puntas_parent_slots(T, p, listed)) is not None}
    distances = puntas_generations(roots[0]['handle'], slots)
    id_counts = collections.Counter(p['gramps_id'] for p in people.values() if isinstance(p.get('gramps_id'), str))
    rows = []
    citations = puntas_public_citations(T)
    for h, distance in distances.items():
        p = people[h]
        if not puntas_public(p):
            continue  # traverse a private person, but never read their vital evidence or make them a row
        gid = p.get('gramps_id')
        if not (isinstance(gid, str) and PUNTAS_ID.fullmatch(gid)
                and id_counts[gid] == 1 and scope.get(gid) == 'eligible'):
            continue
        father, mother = slots[h]
        if (father is None) == (mother is None):
            continue
        if not puntas_public(people[father or mother]):
            continue  # the output must not describe a slot occupied by a private person
        events = puntas_own_events(T, p)
        if events is None or not puntas_historical(events, cutoff):
            continue  # no inference from conflicting, private or relatives' vital events
        own_cite = any(etype(e) in BIRTH_LIKE and isinstance(e.get('citation_list'), list)
                       and any(isinstance(c, str) and c in citations for c in e['citation_list']) for e in events)
        rows.append({'person': gid, 'distance': distance, 'missing_slot': 'father' if father is None else 'mother',
                     'reason': 'single-recorded-birth-parent',
                     'next': 'review-own-cited-act' if own_cite else 'own-citation-not-verified'})
    rows.sort(key=lambda r: (r['distance'], id_order(r['person'])))
    return {'schema_version': 1, 'mode': 'review-only', 'rows': rows}


def puntas_unique_keys(pairs):
    scope_fields = {}
    for key, value in pairs:
        if key in scope_fields:
            raise ValueError('duplicate puntas scope field')
        scope_fields[key] = value
    return scope_fields


def puntas_scope(path):
    """Positive, local scope; every omitted, protected, or reserved person stays out."""
    document = read_json_file(path, object_pairs_hook=puntas_unique_keys)
    if (not isinstance(document, dict) or set(document) != {'schema_version', 'people'}
            or type(document['schema_version']) is not int or document['schema_version'] != 1
            or not isinstance(document['people'], list)):
        raise BadInput('invalid puntas scope')
    by_gid = {}
    for row in document['people']:
        if not isinstance(row, dict) or set(row) != {'person', 'status'}:
            raise BadInput('invalid puntas scope row')
        gid, status = row['person'], row['status']
        if (not isinstance(gid, str) or not PUNTAS_ID.fullmatch(gid) or gid in by_gid
                or not isinstance(status, str) or status not in PUNTAS_DISPOSITIONS):
            raise BadInput('invalid, duplicate or ambiguous puntas scope row')
        by_gid[gid] = status
    return by_gid


DIRECT_PUNTAS_FIELDS = ('person', 'generation', 'reason', 'access')


def direct_puntas_originals(path):
    """Local, reviewed declarations that a specific public citation's actual original can be opened."""
    document = read_json_file(path, object_pairs_hook=puntas_unique_keys)
    if (not isinstance(document, dict) or set(document) != {'schema_version', 'originals'}
            or type(document['schema_version']) is not int or document['schema_version'] != 1
            or not isinstance(document['originals'], list)):
        raise BadInput('invalid direct puntas access evidence')
    checked = set()
    for row in document['originals']:
        if not isinstance(row, dict) or set(row) != {'person', 'citation', 'access'}:
            raise BadInput('invalid direct puntas access row')
        gid, citation = row['person'], row['citation']
        if (not isinstance(gid, str) or not PUNTAS_ID.fullmatch(gid)
                or not isinstance(citation, str) or not re.fullmatch(r'C[0-9]+', citation)
                or row['access'] != 'original-checked' or (gid, citation) in checked):
            raise BadInput('invalid or duplicate direct puntas access row')
        checked.add((gid, citation))
    return checked


def direct_puntas_deaths(path):
    """Local evidence reviewed for identity and whether the document proves that person's death."""
    document = read_json_file(path, object_pairs_hook=puntas_unique_keys)
    if (not isinstance(document, dict) or set(document) != {'schema_version', 'deaths'}
            or type(document['schema_version']) is not int or document['schema_version'] != 1
            or not isinstance(document['deaths'], list)):
        raise BadInput('invalid direct puntas death evidence')
    checked = set()
    for row in document['deaths']:
        if not isinstance(row, dict) or set(row) != {'person', 'event', 'citation', 'evidence'}:
            raise BadInput('invalid direct puntas death evidence row')
        gid, event, cite = (row[k] for k in ('person', 'event', 'citation'))
        if (not isinstance(gid, str) or not PUNTAS_ID.fullmatch(gid)
                or not isinstance(event, str) or not re.fullmatch(r'E[0-9]+', event)
                or not isinstance(cite, str) or not re.fullmatch(r'C[0-9]+', cite)
                or row['evidence'] != 'own-death-checked' or (gid, event, cite) in checked):
            raise BadInput('invalid or duplicate direct puntas death evidence row')
        checked.add((gid, event, cite))
    return checked


def direct_puntas_death_links(T, deaths, citations):
    """Bind each reviewed attestation to a public, unshared own event and its unique public citation."""
    if not deaths:
        return set()
    # Count references without looking at another person's identity or vital evidence.
    people_by_event = collections.defaultdict(set)
    for h, p in T['people'].items():
        refs = p.get('event_ref_list', [])
        if not isinstance(refs, list):
            continue
        for ref in refs:
            if isinstance(ref, dict) and isinstance(eh := ref.get('ref'), str):
                people_by_event[eh].add(h)
    family_events = {ref['ref'] for family in T['families'].values()
                     for ref in (family['event_ref_list'] if isinstance(family.get('event_ref_list'), list) else ())
                     if isinstance(ref, dict) and isinstance(ref.get('ref'), str)}
    events_by_citation = collections.defaultdict(set)
    for h, event in T['events'].items():
        refs = event.get('citation_list', [])
        if isinstance(refs, list):
            for ref in refs:
                if isinstance(ref, str):
                    events_by_citation[ref].add(h)
    out = set()
    for h, event in puntas_metadata(T['events'], 'E').items():
        users = people_by_event[h]
        if len(users) != 1 or h in family_events or etype(event) not in DEATH_LIKE:
            continue
        ph = next(iter(users))
        person = T['people'][ph]
        if not puntas_public(person):
            continue
        gid = person.get('gramps_id')
        if not isinstance(gid, str):
            continue
        refs = event.get('citation_list', [])
        if (isinstance(refs, list) and all(isinstance(ref, str) for ref in refs)
                and len(set(refs)) == len(refs) and any(ref in citations and events_by_citation[ref] == {h}
                    and (gid, event['gramps_id'], citations[ref]) in deaths for ref in refs)):
            out.add((ph, h))
    return out


def direct_puntas_slots(T, p, listed):
    slots = puntas_parent_slots(T, p, listed)
    if slots is None or any(h is not None and not puntas_public(T['people'][h]) for h in slots):
        return None
    _, ref = listed[p['handle']][0]
    for h, field in zip(slots, ('frel', 'mrel')):
        # A role with another meaning, an unknown value, or a private wrapper cannot establish an empty slot.
        if h is None and field in ref:
            role = ref[field]
            value = role.get('string') if isinstance(role, dict) else role
            if not puntas_public_value(role) or value not in ('', 'Birth'):
                return None
    return slots


def direct_puntas_citations(event, citations):
    refs = event.get('citation_list', [])
    if not isinstance(refs, list) or any(not isinstance(ref, str) for ref in refs) or len(set(refs)) != len(refs):
        return ()
    return tuple(citations[ref] for ref in refs if ref in citations)


def direct_puntas_deceased(events, person_handle, checked_deaths, today):
    """Own coherent public dates, with cited death evidence or an age strictly greater than 100."""
    if not puntas_historical(events, today[0], today=today) or today[0] <= 100:
        return False
    cutoff = (today[0] - 100, *today[1:])
    for event in events:
        raw = event.get('type')
        kind = raw.get('string') if isinstance(raw, dict) else raw
        if not isinstance(kind, str) or not kind:
            return False
        if kind not in BIRTH_LIKE + DEATH_LIKE:
            continue
        _, last = puntas_date_bounds(event)
        if last > today:
            return False
    return any(
        (etype(e) in DEATH_LIKE and (person_handle, e['handle']) in checked_deaths)
        or (etype(e) in BIRTH_LIKE and puntas_date_bounds(e)[1] < cutoff)
        for e in events
    )


def direct_puntas_review(T, root_gid, scope, originals, today=None, *, deaths=()):
    people = T['people']
    root = [h for h, p in people.items() if p.get('gramps_id') == root_gid]
    if (not isinstance(root_gid, str) or not PUNTAS_ID.fullmatch(root_gid) or len(root) != 1
            or not puntas_structural_person(people[root[0]])):
        raise BadInput('direct puntas needs a unique valid root ID in the dump')
    root = root[0]
    today = datetime.date.today().timetuple()[:3] if today is None else today
    listed = puntas_memberships(T)
    ids = collections.Counter(p.get('gramps_id') for p in people.values() if isinstance(p.get('gramps_id'), str))
    public = {h for h, p in people.items() if puntas_public(p) and isinstance(gid := p.get('gramps_id'), str)
              and PUNTAS_ID.fullmatch(gid) and ids[gid] == 1}
    slots = {h: v for h in (*public, root)
             if (v := direct_puntas_slots(T, people[h], listed)) is not None
             and all(parent is None or parent in public for parent in v)}
    direct = puntas_direct_generations(root, slots)
    citations = {h: T['citations'][h]['gramps_id'] for h in puntas_public_citations(T)}
    checked_deaths = direct_puntas_death_links(T, deaths, citations)
    rows = []
    for h, generation in direct.items():
        parents_found = slots.get(h)
        if h == root or parents_found is None or all(parents_found):
            continue
        p = people[h]
        gid = p.get('gramps_id')
        if scope.get(gid) != 'eligible' or p.get('living', False) is not False:
            continue
        evs = puntas_own_events(T, p)
        if evs is None or not direct_puntas_deceased(evs, h, checked_deaths, today):
            continue
        accessible = any((gid, cite) in originals for e in evs if etype(e) in BIRTH_LIKE
                         for cite in direct_puntas_citations(e, citations))
        rows.append({'person': gid, 'generation': generation,
                     'reason': 'single-recorded-birth-parent' if any(parents_found) else 'explicitly-open-filiation',
                     'access': 'original-checked' if accessible else 'not-verified'})
    rows.sort(key=lambda r: (r['access'] != 'original-checked', r['generation'], id_order(r['person'])))
    return {'schema_version': 1, 'mode': 'direct-ancestors-review-only',
            'summary': {'eligible_candidates': len(rows), 'tree_gaps': 'not-assessed'},
            'rows': rows}


def direct_puntas_main(argv):
    parser = argparse.ArgumentParser(prog='gwt-leads puntas direct', allow_abbrev=False)
    parser.add_argument('dump', help='local gwt-check dump or gwt-apply snapshot')
    parser.add_argument('--root', required=True, help='structural Gramps ID from which to walk direct ancestry')
    parser.add_argument('--scope', required=True, help='local positive review dispositions')
    parser.add_argument('--originals', help='local reviewed evidence for access to specific original acts')
    parser.add_argument('--deaths', help='local proof that a specific record attests the death of its subject')
    parser.add_argument('--format', choices=('json', 'tsv'), default='json')
    args = parser.parse_args(argv)
    try:
        originals = direct_puntas_originals(args.originals) if args.originals else set()
        dump = load(args.dump, unique_handles=True, object_pairs_hook=puntas_unique_keys)
        deaths = direct_puntas_deaths(args.deaths) if args.deaths else ()
        report = direct_puntas_review(dump, args.root, puntas_scope(args.scope), originals, deaths=deaths)
    except BadInput:
        print('gwt-leads puntas direct: invalid or unreadable local input; no report produced', file=sys.stderr)
        return 2
    if args.format == 'tsv':
        writer = csv.DictWriter(sys.stdout, DIRECT_PUNTAS_FIELDS, delimiter='\t', lineterminator='\n')
        writer.writeheader()
        writer.writerows(report['rows'])
        if not report['rows']:
            print('gwt-leads puntas direct: 0 eligible candidates; tree-wide gaps were not assessed',
                  file=sys.stderr)
    else:
        print(json.dumps(report))
    return 0


def puntas_main(argv):
    parser = argparse.ArgumentParser(prog='gwt-leads puntas', allow_abbrev=False)
    parser.add_argument('dump', help='local gwt-check dump or gwt-apply snapshot')
    parser.add_argument('--root', required=True, help='Gramps ID whose direct ancestors anchor the review')
    parser.add_argument('--scope', required=True, help='local JSON with review dispositions by person')
    parser.add_argument('--living-after', type=int, default=default_living_after(), metavar='YEAR')
    args = parser.parse_args(argv)
    try:
        report = puntas_review(load(args.dump, unique_handles=True), args.root, puntas_scope(args.scope), args.living_after)
    except BadInput as exc:
        print(f'gwt-leads puntas: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(report))
    return 0


def own_events(T, p):
    """The person's own events, in ref order: refs with role Primary (a missing role reads as Primary).
    A godparent's or witness's ref to someone else's baptism is not their own."""
    return [T['events'][r['ref']] for r in p.get('event_ref_list', [])
            if r.get('ref') in T['events'] and text_of(r.get('role')) in ('', 'Primary')]


def vital(T, p, types, index_field):
    """The event that stands for a person's birth (or death): the one the person points at with
    birth_ref_index (or death_ref_index) when that ref is Primary, else the first own event of the first type in
    `types` that the person has."""
    refs = p.get('event_ref_list', [])
    i = p.get(index_field)
    if isinstance(i, int) and 0 <= i < len(refs):
        r = refs[i]
        e = T['events'].get(r.get('ref'))
        if e and text_of(r.get('role')) in ('', 'Primary') and etype(e) in types:
            return e
    evs = own_events(T, p)
    for t in types:
        for e in evs:
            if etype(e) == t:
                return e
    return None


def birth(T, p):
    return vital(T, p, BIRTH_LIKE, 'birth_ref_index')


def death(T, p):
    return vital(T, p, DEATH_LIKE, 'death_ref_index')


def birth_dated(T, p):
    """The birth event when it has a year, else the first own Baptism or Christening that has one."""
    b = birth(T, p)
    if b and year(b):
        return b
    return next((e for e in own_events(T, p) if etype(e) in BIRTH_LIKE[1:] and year(e)), b)


def not_living(T, living_after):
    """Handles of the people the dates prove were born in living_after or earlier: their own birth or baptism,
    their death, or the marriage of a family they head ends by then, or so does that of anyone descending from
    them. A descendant born in 1900 means every ancestor was born before 1900, so the direct line above any
    dated person is never held back."""
    seeds = dated_person_seeds(T, living_after)
    for f in T['families'].values():
        if marriage_by_cutoff(T, f, living_after):
            seeds.update(h for h in (f.get('father_handle'), f.get('mother_handle')) if h in T['people'])
    return with_ancestors(T, seeds)


def by_cutoff(e, living_after):
    """True when the event's latest possible year (see latest_year) is living_after or earlier."""
    y = latest_year(e)
    return y is not None and y <= living_after


def dated_person_seeds(T, living_after):
    """Handles of the people whose own birth or baptism, birth or death event ends by living_after."""
    return {h for h, p in T['people'].items()
            if any(by_cutoff(e, living_after) for e in own_events(T, p) if etype(e) in BIRTH_LIKE)
            or by_cutoff(birth(T, p), living_after) or by_cutoff(death(T, p), living_after)}


def marriage_by_cutoff(T, f, living_after):
    """True when a Marriage event of the family f ends by living_after."""
    return any(by_cutoff(T['events'].get(r.get('ref')), living_after)
               and etype(T['events'][r['ref']]) in MARRIAGE_LIKE
               for r in f.get('event_ref_list', []) if r.get('ref') in T['events'])


def with_ancestors(T, seeds):
    """The seeds and every person above them through any parent family, breadth first."""
    old, queue = set(seeds), collections.deque(seeds)
    while queue:
        p = T['people'][queue.popleft()]
        for fh in p.get('parent_family_list', []):
            f = T['families'].get(fh) or {}
            for h in (f.get('father_handle'), f.get('mother_handle')):
                if h in T['people'] and h not in old:
                    old.add(h)
                    queue.append(h)
    return old


def held_back(T, p, living_after, old=None):
    """Why a person stays out of every output, or '': marked private, or may be living: no death, burial or
    cremation, and nothing in `old` (see not_living) proves a birth in living_after or earlier."""
    if p.get('private') is True:
        return 'private'
    if death(T, p):
        return ''
    if old is None:
        old = not_living(T, living_after)
    return '' if p['handle'] in old else 'living'


def facts(T, p):
    """What the tree knows about a person's birth and death, as search filters: {'by': '~1860', 'bp': 'Parish,
    Town', 'dy': ...}. A baptism or burial stand-in is keyed 'bap' or 'bur'. Private events say nothing."""
    out = {}
    for e in (birth_dated(T, p), death(T, p)):
        if not e or e.get('private') is True:
            continue
        k = FACT_KEYS[etype(e)]
        if year_text(e):
            out[k + 'y'] = year_text(e)
        place = place_name(T, e.get('place'))
        if place:
            out[k + 'p'] = place
    return out


def gap_event(T, p, gap):
    """The event whose record a gap asks for: the birth (or the baptism that dates it) for a branch end, a birth
    gap or an unsupported link, the death (or burial) for a death gap, None for a marriage gap."""
    if gap == 'branch-end' or gap.startswith(('birth-', 'link-')):
        return birth_dated(T, p)
    if gap.startswith('death-'):
        return death(T, p)
    return None


FS_RANGE = re.compile(r"(\d{4})\s*-\s*(\d{4})")  # the shared register writes years as "1781-1863 (con lagunas)"
FS_SKIP = 30  # a task whose book is not open from home sorts after the searchable ones
FS_BIRTH_BOOK = 'Bautismos'


def fs_ranges(row):
    """Every (first, last) year range of a register row, as gwt-fsrestrict reads them."""
    return [(int(a), int(b)) for a, b in FS_RANGE.findall(row.get('anos') or '') if int(a) <= int(b)]


def fs_status(row):
    """open, restricted or unknown, from the acceso cell of a register row (the shared CSV format)."""
    acceso = fold(row.get('acceso'))
    if acceso.startswith('restringido'):
        return 'restricted'
    if acceso.startswith('abierto'):
        return 'open'
    return 'unknown'


def fs_mark(books, year):
    """'' to search as usual, 'antes-del-libro-libre' when the year is before every open range, 'restringido' when
    no book is open: the lane skips the search and the gap goes to the restricted map."""
    opened = [r for r in books if fs_status(r) == 'open']
    if opened:
        starts = [a for r in opened for a, b in fs_ranges(r)]
        if starts and year < min(starts):
            return 'antes-del-libro-libre'
        return ''  # after an open range, or in a gap of one: the book may still appear
    if any(fs_status(r) == 'restricted' for r in books):
        return 'restringido'
    return ''


def fs_place_rows(register, names):
    """The register rows of the deepest place name the register holds; [] when it holds none."""
    for n in names:
        rows = [r for r in register if fold(r.get('pueblo')) == fold(n)]
        if rows:
            return rows
    return []


def mark_fs(T, rows, register):
    """Rows whose estimated birth year has no open baptism book to search in: marked fs and dropped FS_SKIP in
    priority, so the lane skips the search and the gap goes to the restricted map. Only birth events count, and
    only a plain or "about" year (exact_year)."""
    by_gid = {}
    for h, p in T['people'].items():
        by_gid[p.get('gramps_id', h)] = p
    for r in rows:
        p = by_gid.get(r['person'])
        ev = gap_event(T, p, r['gap']) if p else None
        year = exact_year(ev) if ev else None
        if not year or etype(ev) not in BIRTH_LIKE:
            continue
        books = [x for x in fs_place_rows(register, place_chain(T, ev.get('place')))
                 if fold(x.get('tipo_libro')).startswith(fold(FS_BIRTH_BOOK))]
        mark = fs_mark(books, year) if books else ''
        if mark:
            r['fs'] = mark
            r['priority'] = max(1, r['priority'] - FS_SKIP)


def load_fs_register(path):
    """The shared FS register (the gwt-fsrestrict CSV); a file that does not exist yet is an empty register."""
    if not os.path.exists(path):
        return []
    try:
        with open(path, encoding='utf-8', newline='') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
            rows = list(csv.DictReader(f))
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise BadInput(f'{path}: not a UTF-8 CSV ({exc})')
    fields = set(rows[0]) if rows else set()
    missing = [c for c in ('pueblo', 'tipo_libro', 'anos', 'acceso') if c not in fields]
    if missing:
        raise BadInput(f'{path}: missing columns: {", ".join(missing)}')
    return rows


def leads(T, root_gid=None, kinds=DEFAULT_KINDS, living_after=None, hold=True, links=None, archives=None, catalogue=None,
          parent_hints=False, online_first=False, fs_register=None):
    """(rows, held): one row per gap, highest priority first, and {gramps_id: why} for the people held back
    (none when hold is False). With archives (load_archives), a gap whose place matches a row gets 'where'."""
    living_after = default_living_after() if living_after is None else living_after
    gen = root_generations(T, root_gid)
    collector = GapCollector(T, gen, archives, living_after, hold, not_living(T, living_after))
    collector.catalogue = catalogue
    collector.fathers = father_index(T) if parent_hints and 'branch-end' in kinds else None
    for p in T['people'].values():
        why = collector.hold_reason(p)
        if why:
            collector.held[p.get('gramps_id', p['handle'])] = why
            continue
        collector.person_gaps(p, kinds)
    if 'missing-vital' in kinds:
        collector.marriage_gaps()
    if 'unsupported-link' in kinds:
        collector.link_gaps(links)
    out = collector.rows
    if online_first:
        for r in out:
            if (r.get('where') or {}).get('online') is True:
                r['priority'] = min(100, r['priority'] + ONLINE_BONUS)
    if fs_register:
        mark_fs(T, out, fs_register)
    out.sort(key=lambda r: (-r['priority'], id_order(r['person']), r['kind'], r['gap']))
    return out, collector.held


def first_surname(p):
    """The folded first surname of a person, '' when none."""
    for s in (p.get('primary_name') or {}).get('surname_list', []):
        if s.get('surname', '').strip():
            return fold(s['surname'].strip())
    return ''


def father_index(T):
    """folded first surname of the father -> [(family, father)] for every family with a father in the dump."""
    index = {}
    for f in T['families'].values():
        father = T['people'].get(f.get('father_handle'))
        if father and first_surname(father):
            index.setdefault(first_surname(father), []).append((f, father))
    return index


def candidate_of(T, p, by, f, father, hold_reason):
    """One candidate family for p, or None: not p's own, not a family that lists p, father not held back, and a
    fitting age when both years are known."""
    if father['handle'] == p['handle'] or any(c.get('ref') == p['handle'] for c in f.get('child_ref_list', [])):
        return None
    if hold_reason(father):
        return None
    fe = birth_dated(T, father)
    fy = year(fe) if fe and fe.get('private') is not True else None
    if by and fy and not 15 <= by - fy <= 65:
        return None
    return {'family': f.get('gramps_id', f['handle']), 'father': label(father), 'father_year': fy,
            'weak': not (by and fy), 'gap': abs(by - fy - 30) if by and fy else 999}


def parent_candidates(T, p, by, fathers, hold_reason, limit=PARENT_HINTS):
    """Families whose father has p's first surname and an age that fits (15 to 65 years older than p when both
    years are known), that do not already list p as a child, and whose father is not held back. Both years known
    first, then the age nearest 30. Words only: a surname match proves nothing."""
    sn = first_surname(p)
    found = [candidate_of(T, p, by, f, father, hold_reason) for f, father in (fathers.get(sn, []) if sn else [])]
    out = [c for c in found if c]
    out.sort(key=lambda c: (c['gap'], id_order(c['family'])))
    return [{k: v for k, v in c.items() if k != 'gap'} for c in out[:limit]]


def root_generations(T, root_gid):
    """handle -> generation for the root person with Gramps id root_gid and its ancestors; {} without a root."""
    if not root_gid:
        return {}
    root = next((h for h, p in T['people'].items() if p.get('gramps_id') == root_gid), None)
    if root is None:
        raise BadInput(f'no person {root_gid} in the dump')
    return generations(T, root)


def check_link_row(row):
    """BadInput for a row of a links report that is malformed or from a level this version does not know."""
    if not (isinstance(row, dict) and all(isinstance(row.get(k), str) for k in ('family', 'child', 'level'))):
        raise BadInput('not a gwt-check links report: every row needs a family, a child and a level')
    if row['level'] not in LINK_GAPS and row['level'] not in LINK_NOT_GAPS:
        raise BadInput(f"links report: unknown level {row['level']!r} (is it from a newer gwt-check?)")


def link_gap_text(T, row, f, ref):
    """The gap a report row names for a family f and child ref, or None when the row is no gap here."""
    gap = LINK_GAPS.get(row['level'])
    if gap is None or not (is_birth_relation(ref.get('frel')) and is_birth_relation(ref.get('mrel'))):
        return None  # supported, listed by another kind, or not a birth link a birth record could prove
    if row['level'] == 'a record names one' and \
            sum(f.get(k) in T['people'] for k in ('father_handle', 'mother_handle')) < 2:
        return None  # the one parent the family has is named
    return gap


def link_what(row, gap):
    """The task text of an unsupported link, with the report row's flags to read first."""
    flags = [x for x in row.get('flags') or [] if isinstance(x, str)]
    read_first = f" [read first: {'; '.join(flags)}]" if flags else ''
    return (f"family {row['family']}: {gap}; transcribe the parents from the cited record into its citation, or "
            f'find a record that names both (words only: the link is not shown wrong){read_first}')


class GapCollector:
    """The rows of leads(): what the tree, the living cutoff and the archives say, and who is held back."""

    def __init__(self, T, gen, archives, living_after, hold, old):
        self.T, self.gen, self.archives = T, gen, archives
        self.living_after, self.hold, self.old = living_after, hold, old
        self.rows, self.held = [], {}
        self.fathers = None  # surname -> [(family, father)], set by leads() for --parent-hints

    def add(self, p, kind, gap, what):
        g = self.gen.get(p['handle'])
        prio = max(40, 100 - g) if g is not None else 10
        self.rows.append({'person': p.get('gramps_id', p['handle']), 'label': label(p), 'kind': kind, 'gap': gap,
                          'what': what, 'priority': prio, 'generation': g, 'weak': weak_name(p),
                          'facts': facts(self.T, p)})
        where = where_of(self.T, gap_event(self.T, p, gap), self.archives) if self.archives else None
        if where:
            self.rows[-1]['where'] = where
        if self.catalogue:
            hints, outside = catalogue_hints(self.T, gap_event(self.T, p, gap), p, self.catalogue)
            if hints:
                self.rows[-1]['where'] = hints[0]
                self.rows[-1]['also'] = hints[1:]
            if outside:
                self.rows[-1]['outside'] = outside

    def hold_reason(self, p):
        """Why p is held back ('' when it is not, or when holding back is off)."""
        return held_back(self.T, p, self.living_after, self.old) if self.hold else ''

    def person_gaps(self, p, kinds):
        """Every gap of the kinds asked for in one person's own record."""
        T = self.T
        b, d, by = birth(T, p), death(T, p), birth_dated(T, p)
        if 'branch-end' in kinds and not parents(T, p):
            self.add(p, 'branch-end', 'branch-end', 'no parents recorded')
            if self.fathers is not None:
                self.hint_parents(p, by)
        if 'missing-vital' in kinds:
            self.vital_gaps(p, b, d, by)
        if 'uncited' in kinds:
            for code, e in (('birth', b), ('death', d)):
                if e and not e.get('citation_list'):
                    self.add(p, 'uncited', code + '-uncited', f'{etype(e).lower()} has no citation')

    def hint_parents(self, p, by):
        """Put the families that could be p's on the branch-end row (key 'candidates') and in its text."""
        found = parent_candidates(self.T, p, year(by) if by else None, self.fathers, self.hold_reason)
        if found:
            row = self.rows[-1]
            row['candidates'] = found
            row['what'] += '; could be a child of ' + ', '.join(
                f"{c['family']} ({c['father']}{' b.' + str(c['father_year']) if c['father_year'] else ''}"
                f"{', age not checked' if c['weak'] else ''})" for c in found)

    def vital_gaps(self, p, b, d, by):
        """Missing birth, death, date and place gaps of p (birth b, death d, dated birth or baptism by)."""
        if not b:
            self.add(p, 'missing-vital', 'birth-missing', 'no birth or baptism event')
        if not d and p['handle'] in self.old:
            shown = by and year(by) and by.get('private') is not True
            self.add(p, 'missing-vital', 'death-missing', 'no death or burial event' +
                     (f' ({etype(by).lower()} {year(by):d})' if shown else ''))
        for code, e in (('birth', b), ('death', d)):
            if e:
                self.event_gaps(p, code, e)

    def event_gaps(self, p, code, e):
        """The no-date and no-place gaps of one birth or death event."""
        if date_gap(e):
            gap = date_gap(e)
            if e.get('private') is True and gap != 'has no date':
                gap = 'has date text without an interpretable year'  # the text of a private date stays out
            self.add(p, 'missing-vital', code + '-date', f'{etype(e).lower()} {gap}')
        if not e.get('place'):
            self.add(p, 'missing-vital', code + '-place', f'{etype(e).lower()} has no place')

    def marriage_gaps(self):
        """One gap per family with children and no marriage event, on its first spouse not held back."""
        T = self.T
        for f in T['families'].values():
            if f.get('child_ref_list') and not any(
                    etype(T['events'].get(r.get('ref'), {})) in MARRIAGE_LIKE for r in f.get('event_ref_list', [])):
                self.marriage_gap(f)

    def marriage_gap(self, f):
        for h in (f.get('father_handle'), f.get('mother_handle')):
            p = self.T['people'].get(h)
            if p and not self.hold_reason(p):
                gid = f.get('gramps_id', f['handle'])
                self.add(p, 'missing-vital', f'marriage-missing-{gid}',
                         f"family {f.get('gramps_id', '')} has children but no marriage event")
                break

    def link_gaps(self, links):
        """One gap per row of a gwt-check links report that no record supports (see link_gap_text)."""
        T = self.T
        by_gid = {p.get('gramps_id'): p for p in T['people'].values()}
        fam_by_gid = {f.get('gramps_id'): f for f in T['families'].values()}
        stale = 0
        for row in (links or {}).get('rows', []):
            check_link_row(row)
            p, f = by_gid.get(row['child']), fam_by_gid.get(row['family'])
            ref = next((c for c in (f or {}).get('child_ref_list', []) if p and c.get('ref') == p['handle']), None)
            if ref is None:
                stale += 1
                continue
            gap = link_gap_text(T, row, f, ref)
            if gap is None:
                continue
            why = self.hold_reason(p)
            if why:
                self.held[p.get('gramps_id', p['handle'])] = why
                continue
            self.add(p, 'unsupported-link', f"link-{row['family']}", link_what(row, gap))
        if stale:
            raise BadInput(f'{stale} rows of the links report name a child who is not in that family in this dump: the '
                           'report is from another tree or an older dump, so run gwt-check links on this one')


def id_order(gid):
    """I2 before I10: the letters, then the number, then the ID itself (I01 before I1, whatever the input order)."""
    m = re.fullmatch(r'([A-Za-z]*)(\d+)', gid or '')
    return (m.group(1), int(m.group(2)), gid) if m else (gid, -1, gid)


def task_of(row):
    return 'verify' if row['kind'] in ('uncited', 'unsupported-link') else 'search'


def query_of(row):
    """What a lane types into a search: the name, the birth year and the birth place when the tree knows them."""
    f = row.get('facts') or {}
    y = f.get('by') or f.get('bapy') or ''
    place = (f.get('bp') or f.get('bapp') or '').split(',')[0]
    return ' '.join(x for x in (row['label'], y.lstrip('<>~'), place) if x)


def fact_note(f):
    """facts as 'by=~1860 bp=San_Juan,Villa': spaces as _, and %, |, ;, = and _ escaped so the note stays parseable."""
    def esc(v):
        return re.sub(r'[%|;=_\s]', lambda m: '_' if m.group().isspace() else f'%{ord(m.group()):02X}', str(v))
    return ' '.join(f'{k}={esc(v)}' for k, v in sorted(f.items()))


def where_note(w):
    """A where object in fact_note's escaping; online as true or false, and empty values left out."""
    shown = {k: ('true' if v else 'false') if isinstance(v, bool) else v for k, v in w.items()}
    return fact_note({k: v for k, v in shown.items() if v not in (None, '')})




def group_by_person(rows):
    """One task per person and task kind: the gaps of one person are one search, not one search per gap.
    Priority is per person, so every row of a group carries the same one; an fs-marked gap marks the group and
    pulls its priority down to its own."""
    groups = {}
    for r in rows:
        g = groups.setdefault((r['person'], task_of(r)), dict(r, task=task_of(r), gaps=[]))
        if 'fs' in r:
            g['fs'] = r['fs']  # a marked gap marks the grouped task, so the lane skips the search
            g['priority'] = min(g['priority'], r['priority'])
        g['gaps'].append(r)
    return list(groups.values())


def queue_task(r, source=''):
    """One JSON object for `gwt-queue add --jsonl`. The dedupe key is person, task kind and source (plus the gap
    code with --per-gap), never the name, so a corrected name refreshes the open task instead of adding one."""
    gaps = r.get('gaps') or [r]
    task = task_of(r)
    note = '; '.join(f"{g['gap']}: {g['what']}" for g in gaps)
    wheres = []
    for g in gaps:
        if g.get('where') and g['where'] not in wheres:
            wheres.append(g['where'])
        for w in g.get('also', [])[:NOTE_HINTS - 1]:
            if w not in wheres:
                wheres.append(w)
    if wheres:
        note = f"where: {'; '.join(where_note(w) for w in wheres)} | {note}"
    if r.get('facts'):
        note = f"facts: {fact_note(r['facts'])} | {note}"
    dedupe_key = ':'.join([r['person'].lower(), task, source.lower()] + ([] if 'gaps' in r else [r['gap']]))
    out = {'person': r['person'], 'label': r['label'], 'kind': task, 'source': source, 'query': query_of(r),
           'priority': r['priority'], 'note': note, 'dedupe_key': dedupe_key}
    if r.get('fs'):
        out['fs'] = r['fs']
    return out


def tsv_cell(value):
    return ' '.join(str(value).replace('\t', ' ').splitlines()).strip()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # a 3xx is the answer itself: the probe never follows it
        return None


def http_fetch(method, url, timeout=30):
    """(status, body text) for one request with the probe's User-Agent; status None and the reason as text when no
    answer came. Redirects are not followed, except for a robots.txt, which RFC 9309 says to follow (many hosts
    move theirs to a CDN or to https)."""
    req = urllib.request.Request(url, method=method, headers={'User-Agent': PROBE_AGENT})
    follow = url.endswith('/robots.txt')
    try:
        with urllib.request.build_opener(*(() if follow else (_NoRedirect,))).open(req, timeout=timeout) as r:
            return r.status, r.read(200000).decode('utf-8', 'replace') if method == 'GET' else ''
    except urllib.error.HTTPError as exc:
        return exc.code, ''
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as exc:
        return None, str(getattr(exc, 'reason', exc))


def probe(directory, codes, fetch=http_fetch, sleep=time.sleep, delay=2.0, today=None, out=sys.stdout):
    """Check every url of the catalogue files named by codes, filled with invented values (PROBE_VALUES): robots.txt
    first (one fetch per host; a 4xx robots.txt allows all, a 5xx or no answer forbids all, as RFC 9309 says), then
    HEAD (GET when HEAD is refused with 405 or 501), with delay seconds before each request. A 2xx or 3xx answer
    writes today's date into tested; nothing else in the file changes. Returns how many urls failed or were
    forbidden by robots.txt."""
    today = today or datetime.date.today().isoformat()
    robots, failed = {}, 0
    col = CATALOGUE_COLUMNS.index('tested')
    for code in codes:
        path = os.path.join(directory, code + '.tsv')
        read_catalogue(path)  # a bad file stops here, before any request
        with open(path, encoding='utf-8', newline='') as fh:
            lines = fh.read().split('\n')
        changed = False
        for n, line in enumerate(lines[1:], 1):
            if not line:
                continue
            cells = line.split('\t')
            row = dict(zip(CATALOGUE_COLUMNS, cells))
            if not row['url']:
                continue
            url = fill_url(row['url'], PROBE_VALUES)
            u = urllib.parse.urlsplit(url)
            host = '%s://%s' % (u.scheme, u.netloc)
            if host not in robots:
                sleep(delay)
                status, text = fetch('GET', host + '/robots.txt')
                rp, why = urllib.robotparser.RobotFileParser(), '-'  # '-': robots.txt itself says no
                if status is not None and 200 <= status < 300:
                    rp.parse(text.splitlines())
                elif status is not None and 400 <= status < 500:
                    rp.allow_all = True
                else:
                    rp.disallow_all = True
                    why = 'robots.txt %s' % (status if status is not None else text[:80])
                robots[host] = rp, why
            if not robots[host][0].can_fetch(PROBE_AGENT, url):
                failed += 1
                print('robots\t%s\t%s\t%s\t%s' % (robots[host][1], code, row['archive'], url), file=out)
                continue
            sleep(delay)
            status, reason = fetch('HEAD', url)
            if status in (405, 501):
                sleep(delay)
                status, reason = fetch('GET', url)
            ok = status is not None and 200 <= status < 400
            if ok and cells[col] != today:
                cells[col] = today
                lines[n] = '\t'.join(cells)
                changed = True
            failed += not ok
            print('%s\t%s\t%s\t%s\t%s' % ('ok' if ok else 'FAIL', status if status is not None else reason[:80],
                                          code, row['archive'], url), file=out, flush=True)
        if changed:
            with open(path, 'w', encoding='utf-8', newline='') as fh:
                fh.write('\n'.join(lines))
    return failed


def probe_main(argv):
    p = argparse.ArgumentParser(prog='gwt-leads archives probe',
                                description='Check the catalogue urls live and date the ones that answer. For '
                                            'maintainers, from a clone; never run in CI.')
    p.add_argument('--country', action='append', default=[], metavar='CC',
                   help='only these catalogue files (comma-separated or repeated); default every file')
    p.add_argument('--dir', help='the catalogue folder (default: the one gwt-leads ships)')
    p.add_argument('--delay', type=float, default=2.0, help='seconds before each request (default 2, never less than 1)')
    args = p.parse_args(argv)
    if args.delay < 1:
        p.error('--delay must be at least 1 second')
    try:
        directory = args.dir or catalogue_dir()
        have = catalogue_codes(directory)
        codes = [c.strip().upper() for a in args.country for c in a.split(',') if c.strip()] or have
        unknown = [c for c in codes if c not in have]
        if unknown:
            raise BadInput('no catalogue file %s in %s' % (', '.join(unknown), directory))
        failed = probe(directory, codes, delay=args.delay)
    except BadInput as exc:
        print('gwt-leads: %s' % exc, file=sys.stderr)
        return 2
    print('gwt-leads: %d url(s) did not answer 2xx or 3xx or are forbidden by robots.txt' % failed, file=sys.stderr)
    return 1 if failed else 0



def build_parser():
    p = argparse.ArgumentParser(prog='gwt-leads', description=__doc__.split('\n')[0])
    p.add_argument('dump')
    p.add_argument('--root', help='Gramps id of the person whose ancestors rank first')
    p.add_argument('--kinds', default=','.join(DEFAULT_KINDS))
    p.add_argument('--links', metavar='FILE',
                   help='the JSON `gwt-check links --json` wrote from this same dump: adds the unsupported-link kind')
    p.add_argument('--archives', metavar='FILE',
                   help='TSV with match, archive, series, years, url (and optionally access): each gap whose place '
                        'matches a row gets where its record is kept and whether its year is online. '
                        'builtin:es,fr (country codes) or builtin:all reads the catalogue shipped with gwt-leads')
    p.add_argument('--books', metavar='FILE',
                   help='ficha format: TSV with place, cote, years, records (and optionally archive, lacunae, note); '
                        'each ficha gets the book that holds its window, or book_fit=none')
    p.add_argument('--limit', type=int, default=0, help='keep the N highest-priority rows (tasks, in queue format)')
    p.add_argument('--fs-registro', metavar='FILE',
                   help='the shared FS register (gwt-fsrestrict CSV): birth tasks whose estimated year has no open '
                        'book are marked fs and dropped in priority, so the lane skips the search')
    p.add_argument('--format', choices=('queue', 'tsv', 'json', 'ficha'), default='tsv',
                   help='ficha: a TSV work list for readers, one row per act to read (persons, parish, window of '
                        'years, collection)')
    p.add_argument('--living-after', type=int, default=default_living_after(), metavar='YEAR',
                   help='with no death, burial or cremation, someone whose dates (or a descendant\'s) do not prove a '
                        'birth in YEAR or earlier may be living and is held back from every format '
                        '(default: this year minus 100, %(default)s)')
    p.add_argument('--parent-hints', action='store_true',
                   help=f'branch-end rows also name up to {PARENT_HINTS} families whose father has the same first surname and a '
                        'fitting age (words only: a surname match proves nothing)')
    p.add_argument('--online-first', action='store_true',
                   help=f'with --archives, a gap whose record year is online gets {ONLINE_BONUS} more priority '
                        '(never above 100): what can be read today comes before what needs a trip or a letter')
    p.add_argument('--held-out', metavar='PATH',
                   help='write the Gramps id and reason of every person held back to PATH, one per line; stderr then '
                        'names at most %d of them' % HELD_SHOWN)
    p.add_argument('--include-living', action='store_true',
                   help='do not hold back the possibly living and the private: only for a local, private review')
    p.add_argument('--source', default='', help='queue format: the source of every task, part of its dedupe key')
    p.add_argument('--per-gap', action='store_true', help='queue format: one task per gap instead of one per person')
    p.add_argument('--place-hints', metavar='JSON',
                   help='queue format only: emit at most the reviewed archival lead for one exact open place gap')
    p.add_argument('--skip-weak', action='store_true',
                   help='queue format: leave out people with no given name or no surname, unless they are '
                        'the root or one of its ancestors; their ids go to stderr (default since 2026-10: kept for compatibility)')
    p.add_argument('--keep-weak', action='store_true',
                   help='queue format: also queue people whose name is too thin to search (a one-word name '
                        'matches thousands of people); by default they are skipped and counted on stderr')
    return p


def check_queue_flags(p, args):
    """Refuse (argparse error, exit 2) a queue-only flag given with another format."""
    if args.format != 'queue':
        for flag, on in (('--source', args.source), ('--per-gap', args.per_gap), ('--skip-weak', args.skip_weak), ('--keep-weak', args.keep_weak)):
            if on:
                p.error(f'{flag} only applies to --format queue')


def resolve_kinds(p, args):
    """The kinds asked for, as a tuple; --links adds unsupported-link, and that kind without --links is an error."""
    check_queue_flags(p, args)
    if getattr(args, 'books', None) and args.format != 'ficha':
        p.error('--books only applies to --format ficha')
    kinds = tuple(k for k in args.kinds.split(',') if k)
    bad = [k for k in kinds if k not in KINDS]
    if bad:
        p.error(f"unknown kind: {', '.join(bad)}")
    if args.links and 'unsupported-link' not in kinds:
        kinds += ('unsupported-link',)  # --links can only mean this kind
    if not kinds:
        p.error('--kinds names no kind; the kinds are ' + ', '.join(KINDS))
    if 'unsupported-link' in kinds and not args.links:
        p.error('the unsupported-link kind needs --links FILE, the JSON `gwt-check links --json` writes')
    return kinds


def load_links(path):
    """The parsed `gwt-check links --json` report in a file (BadInput when unreadable or not such a report)."""
    real = checked_path(path)
    try:
        with open(real, encoding='utf-8') as fh:
            links = json.load(fh)
        if not isinstance(links, dict) or not isinstance(links.get('rows'), list):
            raise ValueError('not a gwt-check links report')
    except (OSError, ValueError) as exc:
        raise BadInput(f'{path}: {os_text(exc, real, path)}')
    return links


HELD_SHOWN = 20  # ids named on stderr; the rest go to --held-out


def report_held(held, living_after, out_path=None):
    """The one stderr line naming (ids only) the people held back, when there are any: all of them up to HELD_SHOWN,
    then the count and where to find the rest. --held-out PATH writes every id and why, one per line."""
    if held:
        n_private = sum(1 for why in held.values() if why == 'private')
        ordered = sorted(held, key=id_order)
        if out_path:
            with open(out_path, 'w', encoding='utf-8') as fh:
                fh.writelines(f'{gid}\t{held[gid]}\n' for gid in ordered)
        shown = ' '.join(ordered[:HELD_SHOWN])
        rest = len(ordered) - HELD_SHOWN
        if rest > 0:
            shown += f' ... and {rest} more' + (f' (all in {out_path})' if out_path else ' (all of them with --held-out PATH)')
        elif out_path:
            shown += f' (also in {out_path})'
        print(f'gwt-leads: held back {len(held)} people ({n_private} marked private, {len(held) - n_private} who may '
              f'be living: born after {living_after} or in an unknown year, no death): {shown}', file=sys.stderr)


def queue_rows(rows, args):
    """The rows of --format queue: thin names left out unless --keep-weak (ids to stderr), grouped per person
    unless --per-gap."""
    if not args.keep_weak:
        weak = sorted({r['person'] for r in rows if r['weak'] and r['generation'] is None}, key=id_order)
        rows = [r for r in rows if not (r['weak'] and r['generation'] is None)]
        if weak:
            print(f"gwt-leads: skipped {len(weak)} people whose name is too thin to search "
                  f"(research them by hand, or --keep-weak): {' '.join(weak)}", file=sys.stderr)
    return rows if args.per_gap else group_by_person(rows)


def print_rows(rows, args):
    """One line per row in the format asked for."""
    for r in rows:
        if args.format == 'queue':
            print(json.dumps(queue_task(r, args.source), ensure_ascii=False))
        elif args.format == 'json':
            print(json.dumps(r, ensure_ascii=False))
        else:
            print('\t'.join(tsv_cell(r[c]) for c in ('priority', 'person', 'label', 'kind', 'what')))


# --format ficha: one row per act to read. Every span of years is a window to search, never a date of the tree.
FICHA_COLUMNS = ('key', 'priority', 'generation', 'gaps', 'persons', 'names', 'act', 'parish', 'parish_from',
                 'window_from', 'window_to', 'archive', 'match', 'series', 'years', 'url', 'source')
NO_SOURCE = 'no-source'
ACT_TYPES = {'baptism': BIRTH_LIKE, 'marriage': MARRIAGE_LIKE, 'death': DEATH_LIKE}
ACT_RECORD = {'baptism': 'birth', 'marriage': 'marriage', 'death': 'death'}  # the catalogue's record_types


def load_ficha_archives(path):
    """load_archives for the fichas: a file that is not there gives no table and a row with no match or archive is
    left out, both with a warning, so the work list still comes out. Any other fault is BadInput as usual."""
    if os.path.exists(path) is False:
        print(f'gwt-leads: {path}: no such archives file; every ficha is {NO_SOURCE}', file=sys.stderr)
        return {}
    header, rows = read_archive_rows(path)
    check_archive_header(path, header)
    index, skipped = {}, []
    for n, row in enumerate(rows, 2):
        where = f'{path} line {n}'
        if not fold(row.get('match') or '') or not (row.get('archive') or '').strip():
            skipped.append(str(n))
            continue
        row = clean_archive_row(row, where)
        check_archive_url(row['url'], where)
        index.setdefault(fold(row['match']), dict(row, ranges=archive_years(row['years'], where)))
    if skipped:
        print(f"gwt-leads: {path}: rows with no match or archive left out (lines {', '.join(skipped)})",
              file=sys.stderr)
    return index


def public_event(e):
    return e if e and e.get('private') is not True else None


def own_window(ev):
    """(from, to) to read around an event's own date, or None."""
    y = year(ev) if ev else None
    if not y:
        return None
    d = ev.get('date') or {}
    m = d.get('modifier') or 0
    if m in (4, 5):
        v = d.get('dateval') or []
        return (y, v[6] if len(v) > 6 and isinstance(v[6], int) and v[6] >= y else y)
    if m in (1, 8):
        return (y - 10, y)
    if m in (2, 7):
        return (y, y + 10)
    slack = 5 if m == 3 or d.get('quality') else 1
    return (y - slack, y + slack)


def relatives(T, p, family=None):
    """(children's birth events, marriage events, spouses) of p, or of one family; private ones left out."""
    children, marriages, spouses = [], [], []
    for f in [family] if family else [T['families'].get(h) or {} for h in p.get('family_list', [])]:
        if f.get('private') is True:
            continue
        for c in f.get('child_ref_list', []):
            child = T['people'].get(c.get('ref'))
            if not child or child.get('private') is True:
                continue
            mine = 'frel' if f.get('father_handle') == p['handle'] else 'mrel'
            if is_birth_relation(c.get(mine)):
                children.append(public_event(birth_dated(T, child)))
        marriages += [e for e in (public_event(T['events'].get(r.get('ref'))) for r in f.get('event_ref_list', []))
                      if e and etype(e) in MARRIAGE_LIKE]
        for h in (f.get('father_handle'), f.get('mother_handle')):
            s = T['people'].get(h)
            if s and s is not p and s.get('private') is not True:
                spouses.append(s)
    return [c for c in children if c], marriages, spouses


def reading_window(T, p, act, family=None):
    """(from, to) years to read for an act, None where nothing bounds it. The event's own year wins; otherwise the
    bounds come from the children, the marriage, the birth and the death the tree already holds."""
    children, marriages, spouses = relatives(T, p, family)
    born, died = public_event(birth_dated(T, p)), public_event(death(T, p))
    own = own_window({'baptism': born, 'death': died, 'marriage': None}[act])
    if own:
        return own
    kids = [year(e) for e in children if year(e)]
    weds = [year(e) for e in marriages if year(e)]
    b, d = year(born) if born else None, year(died) if died else None
    lows, highs = [], []
    if act == 'baptism':
        if kids:
            lows.append(max(kids) - 55)
            highs.append(min(kids) - 15)
        if weds:
            lows.append(min(weds) - 45)
            highs.append(min(weds) - 15)
        if d:
            lows.append(d - 100)
            highs.append(d)
    elif act == 'marriage':
        if kids:  # before the first child, at most ten years before
            lows.append(min(kids) - 10)
            highs.append(min(kids))
        for s in [p] + spouses:
            e = public_event(birth_dated(T, s))
            if e and year(e):
                lows.append(year(e) + 15)
                highs.append(year(e) + 60)
    else:
        lows += [y for y in (b, max(weds, default=None), max(kids) - 1 if kids else None) if y]
        if b:
            highs.append(b + 100)
        elif kids:
            highs.append(min(kids) + 85)
    lo, hi = max(lows, default=None), min(highs, default=None)
    if lo and hi and lo > hi:  # the tree contradicts itself: read everything it allows
        lo, hi = min(lows), max(highs)
    return lo, hi


def reading_place(T, p, act, family=None):
    """(place handle, where it came from): the event's own place, else the nearest one the tree knows."""
    children, marriages, _ = relatives(T, p, family)
    born, died = public_event(birth_dated(T, p)), public_event(death(T, p))
    tries = {'baptism': [('event', [born]), ('marriage', marriages), ('child', children)],
             'marriage': [('event', marriages), ('child', children), ('birth', [born])],
             'death': [('event', [died]), ('child', children), ('marriage', marriages), ('birth', [born])]}[act]
    for source, events in tries:
        for e in events:
            if e and place_chain(T, e.get('place')):
                return e['place'], source
    return None, ''


def years_overlap(ranges, lo, hi):
    return not ranges or any((hi is None or a <= hi) and (lo is None or b >= lo) for a, b in ranges)


def ficha_source(T, place, act, p, window, archives, catalogue):
    """The collection to read, {} when none is known: from the --archives table the row of the deepest matching
    level, from the built-in catalogue the first row that holds this record, place and window."""
    chain = place_chain(T, place)
    if not chain:
        return {}
    levels = [fold(n) for n in chain]
    lo, hi = window
    y = (lo + hi) // 2 if lo and hi else lo or hi or ''
    if catalogue:
        for row in catalogue_rows(levels, catalogue):
            if ACT_RECORD[act] not in row['record_types'] or not years_overlap(row['years'], lo, hi) \
                    or (row['coverage'] and not row['coverage'] & set(levels)):
                continue
            given, surname = given_surname(p)
            values = {'place': chain[0], 'year': y, 'surname': surname, 'given': given,
                      'code': (T['places'].get(place) or {}).get('code') or '', 'year_from': lo or '',
                      'year_to': hi or ''}
            return {'archive': row['archive'], 'match': next((n for n in row['names'] if n in levels), '*'),
                    'series': row['series'], 'years': row['years_text'], 'url': fill_url(row['url'], values)}
        return {}
    row = next((archives[n] for n in levels if n in (archives or {})), None)
    if row is None:
        return {}
    return {'archive': row['archive'], 'match': row['match'], 'series': row['series'], 'years': row['years'],
            'url': row['url'].format(place=urllib.parse.quote(chain[0], ''), year=y)}


def fichas(T, rows, archives=None, catalogue=None, hold_reason=lambda p: ''):
    """The rows of leads() as one ficha per (persons, act, collection), in their order. A branch end asks for the
    baptism of the person, the record that names the missing parents."""
    by_gid = {p.get('gramps_id', p['handle']): p for p in T['people'].values()}
    families = {f.get('gramps_id', f['handle']): f for f in T['families'].values()}
    out = {}
    for r in rows:
        p, gap, family = by_gid[r['person']], r['gap'], None
        persons = [p]
        if gap.startswith('marriage-missing-'):
            act, family = 'marriage', families[gap[len('marriage-missing-'):]]
            couple = [T['people'].get(family.get(k)) for k in ('father_handle', 'mother_handle')]
            persons = [s for s in couple if s and not hold_reason(s)]
        else:
            act = 'death' if gap.startswith('death-') else 'baptism'
        ids = [s.get('gramps_id', s['handle']) for s in persons]
        window = reading_window(T, p, act, family)
        place, place_from = reading_place(T, p, act, family)
        src = ficha_source(T, place, act, p, window, archives, catalogue)
        key = f"{'+'.join(ids)}:{act}:{fold(src.get('match', '')) or '-'}"
        if key in out:
            if gap not in out[key]['gaps']:
                out[key]['gaps'].append(gap)
            continue
        out[key] = {'key': key, 'priority': r['priority'], 'generation': r['generation'], 'gaps': [gap],
                    'persons': '+'.join(ids), 'names': ' + '.join(label(s) for s in persons), 'act': act,
                    'parish': ', '.join(place_chain(T, place)), 'parish_from': place_from,
                    'window_from': window[0], 'window_to': window[1],
                    **{k: src.get(k, '') for k in ('archive', 'match', 'series', 'years', 'url')},
                    'source': 'table' if src else NO_SOURCE}
    return list(out.values())


# --books: the sheet of register books that closes a ficha on one call number.
BOOK_COLUMNS = ('place', 'cote', 'years', 'records')
BOOK_OPTIONAL = ('archive', 'lacunae', 'note')
BOOK_RECORDS = ('birth', 'marriage', 'death')
BOOK_FICHA_COLUMNS = ('book_fit', 'cote', 'book_years', 'book_archive', 'book_note', 'next', 'reason')
MAX_SLICES = 3
YEAR_RANGE = re.compile(r'(?<!\d)(\d{4})\s*-\s*(\d{4})(?!\d)')
ONE_YEAR = re.compile(r'\s*-?\s*(\d{4})\s*-?\s*')
ONE_END = 'ventana con un solo extremo: el acta puede estar fuera de este libro'
PARISH_RANGE = re.compile(r'([^;()]+?)\s*\(\s*(\d{4})\s*-\s*(\d{4})\s*\)')
PARISH_PREFIX = re.compile(r"^.*?\b(?:paroisse|parroquia)\s+(?:de\s+|d['’]\s*)?", re.IGNORECASE)
NEEDS_PARISH = 'necesita parroquia'


def window_of_text(text):
    """The first YYYY-YYYY of a window text, never the years of a remark after it. A year alone, with or without its
    hyphen, is a window of that year. None when there is neither."""
    one = ONE_YEAR.fullmatch(text or '')
    if one:
        return int(one.group(1)), int(one.group(1))
    m = YEAR_RANGE.search(text or '')
    if not m or int(m.group(2)) < int(m.group(1)):
        return None
    return int(m.group(1)), int(m.group(2))


def load_books(path):
    """The --books TSV as a list of rows. A missing file is a warning and no books; a bad one is BadInput."""
    if not os.path.lexists(path):
        print(f'gwt-leads: {path}: no such books sheet; every ficha is book_fit=none', file=sys.stderr)
        return []
    header, rows = read_archive_rows(path)
    missing = [c for c in BOOK_COLUMNS if c not in header]
    unknown = [c for c in header if c not in BOOK_COLUMNS + BOOK_OPTIONAL]
    if missing or unknown or len(set(header)) != len(header):
        raise BadInput(f"{path}: the columns are {', '.join(BOOK_COLUMNS)}, plus {', '.join(BOOK_OPTIONAL)}")
    books, skipped = [], 0
    for n, row in enumerate(rows, 2):
        where = f'{path} line {n}'
        if row.get(None) is not None:
            raise BadInput(f'{where}: the row has more cells than the header')
        row = {name: (cell or '').strip() for name, cell in row.items()}
        if not any(row.values()):
            continue
        records = {r.strip() for r in row['records'].split(',') if r.strip()}
        try:
            years, lacunae = (archive_years(row.get(c, ''), where) for c in ('years', 'lacunae'))
        except BadInput as exc:
            print(f'gwt-leads: {exc}; row skipped', file=sys.stderr)
            skipped += 1
            continue
        if not fold(row['place']) or not row['cote'] or len(years) != 1 or not records \
                or records - set(BOOK_RECORDS):
            raise BadInput(f"{where}: needs a place, a cote, one YYYY-YYYY range in years and records among "
                           f"{', '.join(BOOK_RECORDS)}")
        own = {}
        for name, a, b in PARISH_RANGE.findall(row.get('note', '')):
            own[fold(PARISH_PREFIX.sub('', name))] = (int(a), int(b))
        books.append({'place': [fold(x) for x in row['place'].split(',')], 'cote': row['cote'], 'years': years[0],
                      'records': records, 'lacunae': lacunae, 'own': own,
                      'archive': row.get('archive', ''), 'note': row.get('note', '')})
    if skipped and not books:
        raise BadInput(f'{path}: no usable row, {skipped} skipped')
    return books


def book_span(book, chain):
    """The years the book covers for the parish heading this place chain, or None when it is not its book. Names match
    whole, never by call number or prefix. A range the note gives for the parish beats the volume's."""
    if chain[0] in book['own']:
        return book['own'][chain[0]]
    return book['years'] if chain[:len(book['place'])] == book['place'] else None


def books_of(chain, act, books):
    """(book, span) pairs of the first level of the chain that any book of this record names, the parish first."""
    mine = [b for b in books if ACT_RECORD[act] in b['records']]
    for level in range(len(chain)):
        found = [(b, span) for b, span in ((b, book_span(b, chain[level:])) for b in mine) if span]
        if found:
            return found
    return []


def covered(span, lacunae):
    """The stretches of span that have pages: span less the lacunae."""
    out = [span]
    for lo, hi in lacunae:
        out = [piece for a, b in out for piece in ((a, min(b, lo - 1)), (max(a, hi + 1), b)) if piece[0] <= piece[1]]
    return out


def fit_books(parish, act, window_text, books):
    """The books a ficha can be read in, as dicts with book_fit full, slice (window cut to the book) or none.
    A book that does not touch the window is never offered."""
    def none(reason):
        return [{'book_fit': 'none', 'next': 'next-book', 'reason': reason}]

    if not parish or NEEDS_PARISH in fold(parish):
        return none('necesita parroquia')
    window = window_of_text(window_text)
    if not window:
        return none('la ventana no esta acotada')
    chain = [fold(x) for x in parish.split(',')]
    lo, hi = window
    pieces = []
    for book, span in books_of(chain, act, books):
        hit = {'cote': book['cote'], 'book_years': f'{span[0]}-{span[1]}', 'book_archive': book['archive'],
               'book_note': book['note'], 'next': '', 'reason': ''}
        for a, b in covered(span, book['lacunae']):
            if a <= lo and hi <= b:
                return [dict(hit, book_fit='full', window=window)]
            if max(a, lo) <= min(b, hi):
                pieces.append(dict(hit, book_fit='slice', window=(max(a, lo), min(b, hi))))
    if not pieces:
        return none('ningun libro solapa la ventana')
    widest = sorted(pieces, key=lambda p: p['window'][0] - p['window'][1])[:MAX_SLICES]
    return sorted(widest, key=lambda p: (p['window'], p['cote']))


def close_books(rows, books):
    """One row per ficha and book that can be opened; a slice carries its own window and its own key."""
    out, counts = [], collections.Counter()
    for r in rows:
        text = f"{r['window_from'] or ''}-{r['window_to'] or ''}"
        for hit in fit_books(r['parish'], r['act'], text, books):
            row = dict(r, **{k: hit.get(k, '') for k in BOOK_FICHA_COLUMNS})
            if hit['book_fit'] != 'none' and bool(r['window_from']) != bool(r['window_to']):
                row['next'], row['reason'] = 'next-book', ONE_END
            if hit['book_fit'] == 'slice':
                row['window_from'], row['window_to'] = hit['window']
                row['key'] = f"{r['key']}:{fold(hit['cote'])}:{hit['window'][0]}"
            counts[hit['book_fit']] += 1
            out.append(row)
    print(f"gwt-leads: book_fit: {counts['full']} full, {counts['slice']} slice, {counts['none']} none",
          file=sys.stderr)
    return out


def print_fichas(rows, columns=FICHA_COLUMNS):
    print('\t'.join(columns))
    for r in rows:
        r = dict(r, gaps=','.join(r['gaps']))
        print('\t'.join(tsv_cell('' if r[c] is None else r[c]) for c in columns))


# Local, additive place-hint contract. Adapters check their own source and custody.
PLACE_ACTS = ('birth', 'baptism', 'marriage', 'death', 'burial')
PLACE_RULES = {
    'witness-locality': ('witness-act', ('origin', 'residence', 'presence'), PLACE_ACTS),
    'civil-death-origin': ('civil-death', ('origin',), ('birth', 'baptism')),
    'bride-parish': ('bride-document', ('residence', 'presence'), ('marriage',)),
    'padron-origin': ('household-register', ('origin',), PLACE_ACTS),
    'institution-locality': ('institution-mention', ('institution',), ('death', 'burial')),
    'historic-street-parish': ('historical-boundary', ('dated-jurisdiction',), PLACE_ACTS),
}
PLACE_ID = re.compile(r"[\w][\w.:+\-]{0,95}")
OBSERVED_ON = re.compile(r"[0-9]{4}(?:-[0-9]{2}(?:-[0-9]{2})?)?")


def place_id(value):
    if not isinstance(value, str) or not PLACE_ID.fullmatch(value):
        raise ValueError('expected an exact opaque identifier, not a name, locator or URL')
    return value


def place_ids(values, required=False):
    if not isinstance(values, list) or (required and not values):
        raise ValueError('expected a list of place identifiers')
    ids = [place_id(value) for value in values]
    if len(ids) != len(set(ids)):
        raise ValueError('duplicate place identifiers')
    return ids


def place_date(value):
    if value is None:
        return None
    if not isinstance(value, str) or not OBSERVED_ON.fullmatch(value):
        raise ValueError('observed_on must be null or an ISO year, month or day')
    # Only validate the possible date, never put the zero-filled result in evidence or output.
    padded = value + {4: '-01-01', 7: '-01', 10: ''}[len(value)]
    datetime.date.fromisoformat(padded)
    return value


def place_document(raw):
    if not isinstance(raw, dict) or type(raw.get('schema_version')) is not int or raw['schema_version'] != 1:
        raise ValueError('expected place-hints schema_version 1')
    target, signals = raw.get('target'), raw.get('signals')
    if not isinstance(target, dict) or not isinstance(signals, list):
        raise ValueError('expected a target object and a signals list')
    key = place_id(target.get('target_key'))
    act, direct = target.get('act_kind'), target.get('direct_status')
    if act not in PLACE_ACTS or direct not in ('confirmed', 'unresolved'):
        raise ValueError('invalid target act or direct status')
    return key, act, direct, place_ids(target.get('prior_places')), signals


def apply_place_signal(signal, act, direct):
    if not isinstance(signal, dict):
        raise ValueError('expected a signal object')
    rule = signal.get('rule')
    if not isinstance(rule, str) or rule not in PLACE_RULES:
        raise ValueError('unknown place hint rule')
    source, relations, acts = PLACE_RULES[rule]
    proof = place_id(signal.get('evidence_id'))
    observed = place_date(signal.get('observed_on'))
    places = place_ids(signal.get('place_ids'), required=True)
    identity, linked, time_fit = signal.get('identity_status'), signal.get('linked_to_target'), signal.get('time_fit')
    if identity not in ('confirmed', 'unresolved') or type(linked) is not bool or time_fit not in ('verified', 'unverified'):
        raise ValueError('invalid signal attestation fields')
    observation = dict(rule=rule, evidence_id=proof, observed_on=observed)
    if direct != 'confirmed':
        return observation, [], False, False, 'direct-line-unresolved'
    if identity != 'confirmed':
        return observation, [], False, False, 'identity-unresolved'
    if not linked:
        return observation, [], False, False, 'not-linked-to-target'
    if observed is None:
        return observation, [], False, False, 'date-not-recorded'
    if signal.get('source_kind') != source or signal.get('place_relation') not in relations or act not in acts:
        return observation, [], False, False, 'incompatible-signal'
    eligible = rule in ('bride-parish', 'historic-street-parish') and time_fit == 'verified'
    return observation, places, eligible and len(places) == 1, eligible, None


def place_hints(raw):
    """No joins by spelling, no writes, and no removal or reordering of established routes."""
    target, act, direct, prior, signals = place_document(raw)
    routes, priority, held, seen = {}, set(), [], {}
    eligible_sets = []
    for signal in signals:
        obs, places, prefer, eligible, reason = apply_place_signal(signal, act, direct)
        key = (obs['rule'], obs['evidence_id'])
        checked = (obs, places, prefer, eligible, reason)
        if key in seen:
            if seen[key] != checked:
                raise ValueError('conflicting place hints for one evidence identifier and rule')
            continue
        seen[key] = checked
        if reason:
            held.append(dict(evidence_id=obs['evidence_id'], reason=reason))
            continue
        if eligible:
            eligible_sets.append(frozenset(places))
        for place in places:
            observations = routes.setdefault(place, [])
            if obs not in observations:
                observations.append(obs)
            if prefer:
                priority.add(place)
    # A confirmed contemporary hint only prioritises when every such hint shares that one place.
    common = frozenset.intersection(*eligible_sets) if eligible_sets else frozenset()
    return dict(schema_version=1, target_key=target, act_kind=act, prior_places=prior,
                place_ids=list(dict.fromkeys([*prior, *routes])),
                routes=[dict(place_id=place, status='may-prioritise' if common == priority and place in priority else 'alternative',
                             observations=obs) for place, obs in routes.items()], held=held,
                scope='local research leads only; prior routes unchanged')


def place_json_object(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('duplicate key in place-hints JSON')
        out[key] = value
    return out


QUEUE_PLACE_ACTS = {'birth': ('birth-place', 'Birth'), 'baptism': ('birth-place', 'Baptism'),
                    'death': ('death-place', 'Death'), 'burial': ('death-place', 'Burial')}
QUEUE_PLACE_SOURCE = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')


def check_reviewed_place_privacy(raw):
    """Never promote a route after ignoring a private or malformed mark, even on a competing signal."""
    pending = [raw]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            if not puntas_public(value):
                raise ValueError('reviewed place input has a private or invalid visibility mark')
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)


def reviewed_place_target(raw, source, living_after):
    """Require separately checked scope, destination and date; never consume a printed report as input."""
    check_reviewed_place_privacy(raw)
    report = place_hints(raw)
    review = raw.get('queue_review')
    if (not isinstance(review, dict) or set(review) - {'private'} != {'gap', 'place_id', 'search_on', 'source', 'route_checked'}
            or review['route_checked'] is not True or review['source'] != source):
        raise ValueError('a matching reviewed queue route is required')
    place = place_id(review['place_id'])
    when = place_date(review['search_on'])
    if when is None or int(when[:4]) > living_after:
        raise ValueError('an historical search date is required')
    act = report['act_kind']
    prefix, _, gid = report['target_key'].partition(':')
    if prefix != act or not PUNTAS_ID.fullmatch(gid):
        raise ValueError('queue target_key must be the exact act:GrampsID')
    expected = QUEUE_PLACE_ACTS.get(act)
    if expected is None or review['gap'] != expected[0]:
        raise ValueError('this target is not a supported exact place gap')
    if place in report['prior_places'] or not any(r['place_id'] == place and r['status'] == 'may-prioritise'
                                                  for r in report['routes']):
        return None
    return gid, expected[0], expected[1], place, when


def exact_queue_object(bucket, gid):
    # Queue person keys case-fold. A duplicate spelling or casing in the dump is ambiguous, not a second task.
    matches = [o for o in bucket.values() if isinstance(o.get('gramps_id'), str)
               and o['gramps_id'].casefold() == gid.casefold()]
    return matches[0] if len(matches) == 1 and matches[0]['gramps_id'] == gid else None


def reviewed_public_directs(T, root):
    """Use only visible, unique reciprocal Birth links, never Leads' broader ancestry ranking."""
    people = T['people']
    gids = {h: p.get('gramps_id') for h, p in people.items()}
    counts = collections.Counter(gid.casefold() for gid in gids.values() if isinstance(gid, str))
    visible = {h for h, gid in gids.items() if isinstance(gid, str) and PUNTAS_ID.fullmatch(gid)
               and counts[gid.casefold()] == 1 and puntas_public(people[h])}
    if root['handle'] not in visible:
        return {}
    listed = puntas_memberships(T)  # count all competing claims; never filter before checking ambiguity
    verified = {}
    for handle in visible:
        slots = puntas_parent_slots(T, people[handle], listed)
        if slots and all(h is None or h in visible for h in slots):
            verified[handle] = slots
    return puntas_direct_generations(root['handle'], verified)


def reviewed_place_name(place):
    if not place or not puntas_public(place):
        return ''
    value = place.get('name')
    if not puntas_public_value(value):
        return ''
    name = value.get('value') if isinstance(value, dict) else value
    return name.strip() if isinstance(name, str) and not any(c in name for c in '\r\n\t') else ''


def reviewed_event_fits(event, event_type, when):
    if not event or not puntas_public(event) or etype(event) != event_type or event.get('place'):
        return False
    bounds = puntas_date_bounds(event)
    if bounds is None:
        return False
    requested = tuple(int(part) for part in when.split('-'))
    return bounds[0][:len(requested)] <= requested <= bounds[1][:len(requested)]


def reviewed_place_task(T, rows, target, source, cutoff, p, generation):
    gid, gap, event_type, place, when = target
    row = next((r for r in rows if r['person'] == gid and r['gap'] == gap and r['kind'] == 'missing-vital'), None)
    if not row or row['weak'] or row.get('fs'):
        return None
    if (p.get('living', False) is not False
            or not puntas_public_value(p.get('primary_name'))):
        return None
    if any(not puntas_public_value(s) for s in (p.get('primary_name') or {}).get('surname_list', [])):
        return None
    events = puntas_own_events(T, p)
    if not events or not puntas_historical(events, cutoff):
        return None
    event = birth(T, p) if gap == 'birth-place' else death(T, p)
    if not reviewed_event_fits(event, event_type, when):
        return None
    name = reviewed_place_name(exact_queue_object(T.get('places', {}), place))
    if not name:
        return None
    # Use the standard single-gap identifier; repeated admissions match the same task. Do not spread source evidence.
    task = queue_task(dict(row, priority=max(40, 100 - generation)), source)
    task.update(query=' '.join((row['label'], event_type, when, name)),
                note=f'gap={gap} act={event_type.lower()} search_on={when} place_id={place} | reviewed place route')
    return task


def place_queue_main(p, args, kinds):
    if (args.format != 'queue' or not args.per_gap or not args.root or args.include_living or args.keep_weak
            or not QUEUE_PLACE_SOURCE.fullmatch(args.source) or len(args.source) > 64):
        p.error('--place-hints requires --root, --format queue, --per-gap and a source slug; privacy holds stay on')
    if any((args.archives, args.links, args.online_first, args.parent_hints, args.held_out)):
        p.error('--place-hints is a single reviewed route, not a general lead or archive report')
    cutoff = min(args.living_after, default_living_after())
    try:
        with open(args.place_hints, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            target = reviewed_place_target(json.load(fh, object_pairs_hook=place_json_object),
                                           args.source, cutoff)
        if target is None:
            return 0
        T = load(args.dump, unique_handles=True, object_pairs_hook=puntas_unique_keys)
        root = exact_queue_object(T['people'], args.root)
        if root is None:
            raise ValueError('root missing or ambiguous')
        person = exact_queue_object(T['people'], target[0])
        direct = reviewed_public_directs(T, root)
        if person is None or person['handle'] not in direct:
            return 0
        register = load_fs_register(args.fs_registro) if args.fs_registro else None
        rows, _ = leads(T, args.root, kinds, cutoff, fs_register=register)
        task = reviewed_place_task(T, rows, target, args.source, cutoff, person, direct[person['handle']])
    except (BadInput, OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        print('gwt-leads: invalid or unreadable reviewed place input; no queue rows produced', file=sys.stderr)
        return 2
    if task is not None:
        print(json.dumps(task, ensure_ascii=False))
    return 0


def place_hints_main(argv):
    parser = argparse.ArgumentParser(prog='gwt-leads place-hints', description='Add local place leads from checked evidence.')
    parser.add_argument('manifest', metavar='JSON')
    args = parser.parse_args(argv)
    try:
        with open(args.manifest, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            report = place_hints(json.load(fh, object_pairs_hook=place_json_object))
    except (OSError, ValueError) as exc:
        print(f'gwt-leads place-hints: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False))
    return 0


_CL_CIVIL_ARCHIVE = 'Registro Civil e Identificación'
_CL_MARRIAGE_REFERENCE = 'https://www.chileatiende.gob.cl/fichas/4682'


def chile_marriage_reference(rows):
    """Return one checked catalogue reference, without opening it or looking up a person."""
    candidates = [row for row in rows if row['archive'] == _CL_CIVIL_ARCHIVE
                  and 'marriage' in row['record_types']]
    if len(candidates) != 1:
        raise BadInput('exactly one civil marriage reference is required')
    row = candidates[0]
    if (row['match_level'] != 'country' or 'chile' not in row['names']
            or row['record_types'] != {'marriage'} or row['access'] != 'browser'
            or row['url'] != _CL_MARRIAGE_REFERENCE):
        raise BadInput('the row does not match the official Chilean marriage record')
    return {'country': 'CL', 'record_type': 'marriage', 'archive': row['archive'],
            'kind': 'official_reference', 'access': row['access'], 'url': row['url'],
            'manual_only': True, 'online': False, 'historical_availability': 'unverified'}


def chile_marriage_main(argv):
    parser = argparse.ArgumentParser(prog='gwt-leads archives chile-marriage', allow_abbrev=False,
                                     description='Show an orientation sheet. It searches nothing and requests no certificates.')
    if argv and argv not in (['-h'], ['--help']):
        # Do not echo unsupported arguments, which could contain a name or identifier.
        print('gwt-leads archives chile-marriage: no acepta argumentos', file=sys.stderr)
        return 2
    parser.parse_args(argv)
    try:
        rows = read_catalogue(os.path.join(catalogue_dir(), 'CL.tsv'))
        result = chile_marriage_reference(rows)
    except BadInput:
        print('gwt-leads archives chile-marriage: official reference not verifiable in the installed catalogue',
              file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


CHILE_ANCUD_MUNICIPAL = 'https://www.ancud.cl/historia-de-ancud/'
CHILE_ANCUD_ATTESTATION = 'https://coleccion.bcentral.cl/contenido/-/detalle/plaza-de-san-carlos-de-chilo-c3-a9'
CHILE_DECREE_8582 = 'https://www.bcn.cl/leychile/navegar?idNorma=5656'


def chile_historical_places_reference():
    return {
        'rewrites_places': False, 'manual_only': True,
        'online': False, 'names': [
            {
                'label': 'San Carlos de Chiloé', 'place': 'Ancud', 'kind': 'renaming',
                'date_kind': 'renamed_on', 'date': '1834-07-04',
                'note': 'La fecha del cambio no acota todos los usos del rótulo anterior.',
                'sources': [CHILE_ANCUD_MUNICIPAL, CHILE_ANCUD_ATTESTATION],
            },
            {
                'label': 'Magallanes (Punta Arenas)', 'place': 'Punta Arenas', 'kind': 'decree_city_label',
                'date_kind': 'decree_effective_from', 'date': '1928-02-01',
                'note': 'Cabecera y capital en el decreto 8582. No se indica el fin de vigencia.',
                'sources': [CHILE_DECREE_8582],
            },
            {
                'label': 'Magallanes', 'place': None, 'kind': 'ambiguous',
                'note': 'Puede designar territorio o departamento, entre otros usos. No basta para identificar una ciudad.',
                'sources': [CHILE_DECREE_8582],
            },
        ],
        'jurisdictions': [
            {
                'label': 'Provincia de Chiloé', 'capital': 'Puerto Montt',
                'departments': ['Llanquihue', 'Ancud', 'Castro'],
                'date_kind': 'decree_effective_from', 'date': '1928-02-01', 'end_date': None,
                'note': 'División administrativa del decreto 8582, no jurisdicción parroquial ni cobertura de un archivo.',
                'sources': [CHILE_DECREE_8582],
            },
        ],
    }


def chile_historical_places_main(argv):
    parser = argparse.ArgumentParser(
        prog='gwt-leads archives chile-historical-places', allow_abbrev=False,
        description='Show dated references for Chilean place names without searching for or changing places.')
    if argv not in ([], ['-h'], ['--help']):
        print('gwt-leads archives chile-historical-places: no acepta argumentos', file=sys.stderr)
        return 2
    parser.parse_args(argv)
    print(json.dumps(chile_historical_places_reference(), ensure_ascii=False))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:2] == ['archives', 'chile-marriage']:
        return chile_marriage_main(argv[2:])
    if argv[:2] == ['archives', 'chile-historical-places']:
        return chile_historical_places_main(argv[2:])
    if argv[:2] == ['archives', 'probe']:
        return probe_main(argv[2:])
    if argv[:2] == ['puntas', 'direct']:
        return direct_puntas_main(argv[2:])
    if argv[:1] == ['puntas']:
        return puntas_main(argv[1:])
    if argv[:1] == ['place-hints']:
        return place_hints_main(argv[1:])
    p = build_parser()
    args = p.parse_args(argv)
    kinds = resolve_kinds(p, args)
    if args.place_hints:
        return place_queue_main(p, args, kinds)
    try:
        links = load_links(args.links) if args.links else None
        builtin = (args.archives or '').startswith(BUILTIN)
        load_table = load_ficha_archives if args.format == 'ficha' else load_archives
        archives = load_table(args.archives) if args.archives and not builtin else None
        catalogue = load_catalogue(args.archives) if builtin else None
        fs_register = load_fs_register(args.fs_registro) if args.fs_registro else None
        T = load(args.dump)
        rows, held = leads(T, args.root, kinds, args.living_after, hold=not args.include_living,
                           links=links, archives=None if args.format == 'ficha' else archives, catalogue=catalogue, parent_hints=args.parent_hints,
                           online_first=args.online_first, fs_register=fs_register)
        if args.format == 'ficha':
            old = not_living(T, args.living_after)
            why = (lambda s: '') if args.include_living else (lambda s: held_back(T, s, args.living_after, old))
            rows = fichas(T, rows, archives, catalogue, why)
        books = load_books(args.books) if args.books else None
    except BadInput as exc:
        print(f'gwt-leads: {exc}', file=sys.stderr)
        return 2
    report_held(held, args.living_after, args.held_out)
    if args.format == 'queue':
        rows = queue_rows(rows, args)
    if args.limit:
        rows = rows[:args.limit]
    if args.format == 'ficha':
        if books is None:
            print_fichas(rows)
        else:
            print_fichas(close_books(rows, books), FICHA_COLUMNS + BOOK_FICHA_COLUMNS)
    else:
        print_rows(rows, args)
    return 0


if __name__ == '__main__':
    sys.exit(main())
