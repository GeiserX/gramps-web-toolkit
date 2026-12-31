#!/usr/bin/env python3
"""gwt-fan: a fan chart of the direct ancestors of one person, as an SVG, offline and read-only.

  gwt-fan --dump DUMP.json[.gz] --root I1 --out fan.svg [--generations 12] [--new NEW.txt] [--theme dark|light]
          [--mobile | --compact] [--root-label LABEL] [--table fan.tsv]
          [--states estados.tsv] [--tips puntas.tsv] [--dumped-at YYYY-MM-DD] [--against old-fan.svg]

The root is always the centre. Ring 1 holds the parents, ring 2 the grandparents, and so on. Each cell is one place of
the Sosa numbering (the father of n is 2n, the mother 2n+1); the number is only in the hover text and the table. Rings 1
to 3 write the tree id, the name and the years; from ring 4 the name and the years. The four lines of the
grandparents get four colours, lighter ring by ring. Ancestors named in --new (a text file of tree ids or Sosa
numbers, one per line or separated by commas or spaces) are drawn in amber. A grey cell is a gap: the child is known
and the parent is not. A person met on two lines keeps one dashed cell on each. The image carries its own legend, the counts of known and new direct ancestors per ring and
the date and the mark of the dump. The canvas is computed from the number of rings, so nothing is cut.

--mobile writes a tall image 1080 px wide with large type, at most 6 rings. With more rings it writes one image per
grandparent line (fan-1.svg ... fan-4.svg from fan.svg) so each cell stays readable on a phone. Possibly living people
are never named: only their id. --table writes every cell as TSV (sosa, id, name, years, status,
repeated; the header ends with the dump mark) for the rings where
a label does not fit. The dump is a `gwt-check dump` file. Standard library only, no network.

Exit 0 when the image is written, 2 on bad input.
"""
import argparse, colorsys, hashlib, json, math, os, re, subprocess, sys
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import gwt_siblings as sib
from gwt_consulta import name_of

MAX_GEN = 20
DEFAULT_GEN = 12          # rings drawn when --generations is not given: the tree's own depth, up to this
MAX_DRAWN = 40000        # a sector count above this makes an unreadable and huge file
BRANCH_HUES = (212, 168, 276, 336)   # blue, green, violet, rose: the four grandparent lines
AMBER = '#f59e0b'
ALT_STEP = 0.045          # lightness added to every other cell of a ring
HATCH = {'dark': '#555c6b', 'light': '#aab0bd'}   # the diagonal lines drawn over a gap
GAP = {'dark': '#3a3f4b', 'light': '#d4d7de'}
THEME = {'dark': {'bg': '#14171f', 'ink': '#f3f4f6', 'soft': '#9ca3af', 'line': '#14171f'},
         'light': {'bg': '#ffffff', 'ink': '#111827', 'soft': '#4b5563', 'line': '#ffffff'}}
MOBILE_WIDTH, MOBILE_RINGS, MOBILE_FONT, DESKTOP_FONT, PAD = 1080, 6, 24, 9, 20

# Estado de la punta (--states): lo que se sabe de esa rama, no de la persona. El ambar sigue siendo solo "nuevo hoy"
# y el gris rayado solo el hueco; la hipotesis lleva puntos y el limite de archivo rayas negras, para no confundirlos.
STATE_FILL = {'guardada': '#16a34a', 'pedida': '#06b6d4', 'bloqueada': '#b91c1c', 'cerrada': '#7f1d1d',
              'hipotesis': '#c026d3', 'limite': '#ffe100', 'sinacta': '#b7a184', 'leida': '#84cc16',
              'conacta': '#7dd3fc', 'sinrevisar': '#ffffff', 'actacierra': '#a78bfa'}
STATE_PATTERN = {'hipotesis': 'hyp-dots', 'limite': 'file-stripe'}
STATE_LABEL = {'guardada': 'Vínculo probado con acta', 'pedida': 'Falta el acta: copia pedida, en espera',
               'bloqueada': 'Falta el acta: libro bloqueado', 'cerrada': 'Falta el acta: cerrado por acceso',
               'hipotesis': 'Hipótesis', 'limite': 'Límite de archivo', 'sinacta': 'Falta su propia acta', 'leida': 'Acta propia leída',
               'conacta': 'Tiene acta; padres sin enlazar', 'sinrevisar': 'Sin revisar',
               'actacierra': 'Cerrada por el acta (los padres no constan)'}
STATE_ALIAS = {'guardada': 'guardada', 'pedida': 'pedida', 'bloqueada': 'bloqueada',
               'cerrada por acceso': 'cerrada', 'hipotesis': 'hipotesis', 'hipótesis': 'hipotesis',
               'limite de archivo': 'limite', 'límite de archivo': 'limite',
               'falta su propia acta': 'sinacta', 'acta propia leida': 'leida', 'acta propia leída': 'leida',
               'solo indicio': 'hipotesis', 'sin evaluar': 'sinrevisar', 'enlace sin evaluar': 'sinrevisar',
               'tiene acta, padres sin enlazar': 'conacta', 'tiene acta; padres sin enlazar': 'conacta',
               'sin revisar': 'sinrevisar', 'cerrada por el acta': 'actacierra',
               'cerrada por el acta (los padres no constan)': 'actacierra'}
STATE_ORDER = ('guardada', 'leida', 'pedida', 'bloqueada', 'cerrada', 'actacierra', 'hipotesis', 'limite', 'conacta', 'sinrevisar', 'sinacta')   # sinacta al final: es la mayoria y no debe tapar las demas
STATE_BAND = 0.035      # grosor del anillo de estado, como fraccion del radio: se ve a simple vista en la punta
OUTER_RING, OUTER_FONT = 9, 5   # past this ring the cells are narrow: a label may be as small as OUTER_FONT px (the SVG zooms)
LOOK = {'outer_from': None, 'no_ids': False, 'private': False, 'title': None}   # --outer-from, --no-ids, --private, and the centre label used as the legend title
ID_RINGS = 3             # the first rings also show the tree id of each person; the outer ones show the name only
NAMES_FROM = 4           # from this ring on, a person with no events whose descendant on the line was born before 1900 is named


def load(path, full=False):
    """(objects, dumped_at or '') of the dump file; with full, (objects, everything else the file says)."""
    objs, meta = sib.load_dump_with_meta(path)
    return objs, meta if full else meta.get('dumped_at') or ''


def dump_date(path, meta, given=None):
    """The date stamped on the image: --dumped-at, else what the dump says, else the date of the file, marked as such."""
    if given:
        return given
    if meta.get('dumped_at'):
        return str(meta['dumped_at'])[:10]
    taken = meta.get('taken') or meta.get('read_started')
    if isinstance(taken, (int, float)):
        return datetime.fromtimestamp(taken).strftime('%Y-%m-%d')
    if taken:
        return str(taken)[:10]
    return datetime.fromtimestamp(os.path.getmtime(path)).strftime('%Y-%m-%d') + ' (fecha del fichero)'


def dump_mark(objs):
    """12 hex digits of the people, families and events: the same data gives the same mark, whatever the file."""
    digest = hashlib.sha256()
    for key in ('people', 'families', 'events'):
        for obj in sorted(objs.get(key) or [], key=lambda o: str(o.get('handle'))):
            digest.update(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode('utf-8'))
    return digest.hexdigest()[:12]


def marks_in(path):
    """The dump marks a previous fan (SVG) or its --table/--tips file carries."""
    with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004 - the file the user named
        text = fh.read()
    return set(re.findall(r'data-dump-mark="([0-9a-f]{12})"', text) + re.findall(r'\bmarca ([0-9a-f]{12})\b', text))


# Gramps date modifiers and qualities: a year that carries one is an estimate or a bound, never a documented date.
MODIFIER = {1: 'antes de {}', 2: 'después de {}', 3: 'hacia {}', 4: 'entre {} y {}', 5: 'de {} a {}',
            7: 'desde {}', 8: 'hasta {}'}
QUALITY = {1: 'est. ', 2: 'calc. '}


def event_year(event):
    """(year, the year as written with its modifier and quality, True when it is plain) or None."""
    year = sib.year_of(event)
    if not year:
        return None
    date = event.get('date') or {}
    modifier, quality = date.get('modifier') or 0, date.get('quality') or 0
    val = date.get('dateval') or []
    second = val[6] if len(val) > 6 and val[6] else '?'
    text = MODIFIER.get(modifier, '{}').format(year, second)
    return year, QUALITY.get(quality, '') + text, modifier not in MODIFIER and quality not in QUALITY


def best_year(tree, person, kinds):
    """The year to show for these event kinds: a plain date before a qualified one, then the earliest."""
    found = []
    for ref in person.get('event_ref_list', []):
        event = tree.events.get(ref.get('ref'))
        got = event_year(event) if event and str(event.get('type')) in kinds else None
        if got:
            found.append(got)
    return min(found, key=lambda x: (not x[2], x[0])) if found else None


def shown_years(tree, person):
    return (best_year(tree, person, ('Birth', 'Baptism', 'Christening')), best_year(tree, person, ('Death', 'Burial')))


def years(tree, person):
    b, d = shown_years(tree, person)
    if not b and not d:
        return ''
    return (b[1] if b else '') + '-' + (d[1] if d else '')


def estimated(tree, person):
    """True when a year the cell shows carries a modifier or a quality."""
    return any(y and not y[2] for y in shown_years(tree, person))


def parents_of(tree, pid):
    """(father id or None, mother id or None) from the first family of the person that names a parent."""
    for h in (tree.people.get(pid) or {}).get('parent_family_list') or []:
        fam = tree.families.get(h) or {}
        f, m = tree.by_handle.get(fam.get('father_handle') or ''), tree.by_handle.get(fam.get('mother_handle') or '')
        if f or m:
            return f, m
    return None, None


def ancestors(tree, root, generations):
    """{sosa: id} for the root (1) and every known direct ancestor up to the given ring. A person who is an ancestor
    along two lines (cousins who married) keeps one place per line; a person who would be their own ancestor is skipped."""
    found, queue = {1: root}, [(1, root)]
    while queue:
        n, pid = queue.pop(0)
        if n.bit_length() > generations:
            continue
        f, m = parents_of(tree, pid)
        for k, parent in ((2 * n, f), (2 * n + 1, m)):
            if parent and not on_own_line(found, n, parent):
                found[k] = parent
                queue.append((k, parent))
    return found


def on_own_line(found, n, pid):
    """True when pid is already the person at n or at one of the places above n (a loop in the data)."""
    while n:
        if found[n] == pid:
            return True
        n >>= 1
    return False


def repeats(sosa):
    """{sosa: first sosa of the same person} for every place that repeats a person met at a lower number."""
    first, out = {}, {}
    for n in sorted(sosa):
        if sosa[n] in first:
            out[n] = first[sosa[n]]
        else:
            first[sosa[n]] = n
    return out


def read_new(path, tree, sosa):
    """The set of Sosa numbers named in the file: a tree id counts for its place in the chart, a number as is.

    The file may also be a table with a header, as a coordinator writes it: then only its id column is read, because a
    `sosa` column would otherwise be taken for tree ids and every one of them would count as new. A table with several
    columns and no recognisable header is refused instead of counted wrongly."""
    ids = {}
    for k, v in sosa.items():
        ids.setdefault(v, set()).add(k)
    out = set()
    with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004 - the file the user named
        lines = [ln for ln in fh.read().splitlines() if ln.strip()]
    if len(lines) == 0:
        return set()
    head = [c.strip().lower().lstrip('#').strip() for c in lines[0].split('\t')]
    column = None
    if 'gramps_id' in head or 'id' in head:
        column = head.index('gramps_id') if 'gramps_id' in head else head.index('id')
        lines = lines[1:]
    elif len(head) > 1:
        raise SystemExit(f'{path}: {len(head)} columns and no gramps_id column: give a list of tree ids or Sosa '
                         'numbers, or a table whose header names its gramps_id column')
    words = ' '.join(lines).replace(',', ' ').split()
    if column is not None:
        words = [ln.split('\t')[column].strip() for ln in lines if len(ln.split('\t')) > column]
    for w in words:
        if w.isascii() and w.isdigit():
            out.add(int(w))
        elif w in ids:
            out |= ids[w]
    return out & set(sosa)


def unlocked(tree, sosa, n, names_from):
    """True when the cell of Sosa number n may show a name although the tree calls the person possibly living only
    because the person has no events at all (a person with any event, a private one included, keeps the rule of the
    tree): the ring is names_from or more and the nearest person below on the line with a birth year was born before
    1900, so nobody on that line above can be alive."""
    if tree.people[sosa[n]].get('private'):
        return False
    if n.bit_length() - 1 < names_from or tree.people[sosa[n]].get('event_ref_list'):
        return False
    m = n // 2
    while m >= 1:
        born = tree.birth_year(tree.people[sosa[m]])
        if born:
            return born < sib.LIVING_FROM
        m //= 2
    return False


def cell_info(tree, pid, unlock=False):
    """(label parts, status) of a person: a possibly living person is only an id."""
    person = tree.people.get(pid)
    if unlock:
        return [name_of(person) or pid, years(tree, person)], 'sin fechas'
    if person is None or tree.living(person):
        return [pid], 'vivo'
    return [name_of(person) or pid, years(tree, person)], 'estimado' if estimated(tree, person) else 'consta'


def state_rows(path):
    """(columns, rows) of a --states table."""
    with open(path, encoding='utf-8') as fh:
        rows = [line.rstrip('\n').split('\t') for line in fh if line.strip()]
    if not rows:
        raise SystemExit(f'{path}: the table is empty')
    col = {name.strip().lower(): i for i, name in enumerate(rows[0])}
    if 'sosa' not in col or 'estado' not in col:
        raise SystemExit(f'{path}: the table needs a sosa column and an estado column')
    return col, rows[1:]


def field(col, row, name):
    i = col.get(name)
    return row[i].strip() if i is not None and i < len(row) else ''


def sosa_numbers(cell):
    """The Sosa numbers of a cell such as '12', '852-855' or '4,6'."""
    nums = []
    for part in cell.replace(' ', '').split(','):
        if '-' in part:
            a, b = part.split('-', 1)
            if a.isascii() and a.isdigit() and b.isascii() and b.isdigit():
                nums.extend(range(int(a), int(b) + 1))
        elif part.isascii() and part.isdigit():
            nums.append(int(part))
    return nums


def load_states(path):
    """(Sosa number -> state, cells it could not place) from a TSV of tips: sosa, estado and the reason in the other
    columns. A range like 852-855 names every Sosa number in it, because a couple holds two slots. An unknown state
    stops the run instead of painting something wrong."""
    states, unplaced = {}, []
    col, rows = state_rows(path)
    for row in rows:
        cell = field(col, row, 'sosa')
        raw = field(col, row, 'estado').lower()
        key = STATE_ALIAS.get(raw)
        if key is None:
            raise SystemExit(f'{path}: unknown estado {raw!r}; known: ' + ', '.join(sorted(STATE_ALIAS)))
        nums = sosa_numbers(cell)
        if not nums:
            unplaced.append(cell)
            continue
        for n in nums:
            states[n] = key
    return states, unplaced


NOTE_SEP = ' | '


def note_fields(text):
    """{field in lowercase without accents: value} of one private state note: the fields are separated by ' | '."""
    out = {}
    for part in str(text or '').split(NOTE_SEP):
        if ':' in part:
            name, value = part.split(':', 1)
            out[sib.fold(name).strip()] = value.strip()
    return out


def note_state(text):
    """(state key, closure date, previous note id) of one private note, or None when it carries no state.

    A reopening carries no state of its own: it names the closing note it replaces, and the state that survives is the
    one that note recorded.
    """
    fields = note_fields(text)
    if fields.get('reapertura') and not fields.get('estado'):
        return 'reapertura', fields.get('reapertura', ''), fields.get('cierre previo', '')
    raw = sib.fold(fields.get('estado', '')).strip()
    if not raw:
        return None
    known = STATE_ALIAS.get(raw)
    if known is None:
        raise SystemExit(f'private note: unknown estado {raw!r}; known: ' + ', '.join(sorted(STATE_ALIAS)))
    key = known
    closed = fields.get('fecha de cierre') or fields.get('reapertura') or ''
    return key, closed, fields.get('cierre previo', '')


def _date_key(value):
    """A DD/MM/YYYY date as a sortable tuple; an unreadable one sorts first, never last."""
    parts = [p for p in str(value or '').replace('-', '/').split('/') if p.strip()]
    if len(parts) == 3 and all(p.strip().isdigit() for p in parts):
        d, m, y = (int(p) for p in parts)
        return (y, m, d)
    return (0, 0, 0)


def note_links(person):
    """The handles a person's note_list points at."""
    out = []
    for ref in person.get('note_list') or []:
        handle = ref.get('ref') if isinstance(ref, dict) else ref
        if handle:
            out.append(str(handle))
    return out


def states_from_notes(objs, tree):
    """(handle -> (state key, reason), notes it could not use) from the private state notes of the dump.

    The format is the one docs/fan.md documents: one private General note linked from the person's note_list, fields
    separated by ' | ', 'Estado:' naming the state and 'Fecha de cierre:' the day it was decided. A reopening is a new
    note with 'Reapertura:' and 'Cierre previo:' naming the note it replaces; the closing note is never edited.
    """
    notes = {}
    for note in objs.get('notes') or []:
        if isinstance(note, dict) and note.get('handle'):
            notes[str(note['handle'])] = note
    by_handle = {}
    for person in objs.get('people') or []:
        if isinstance(person, dict) and person.get('handle'):
            by_handle[str(person['handle'])] = person
    closures, reopenings, warnings = [], [], []
    for handle, person in by_handle.items():
        for note_handle in note_links(person):
            note = notes.get(note_handle)
            if not note:
                continue
            text = ((note.get('text') or {}).get('string') if isinstance(note.get('text'), dict) else note.get('text')) or ''
            try:
                parsed = note_state(text)
            except SystemExit as exc:
                warnings.append(str(exc))
                continue
            if not parsed:
                continue
            key, when, previous = parsed
            if sib.fold(previous).strip() or 'reapertura:' in str(text):
                reopenings.append((handle, key, when, str(previous).strip(), note.get('gramps_id') or ''))
            else:
                closures.append((handle, key, when, str(note.get('gramps_id') or note_handle)))
    superseded = set()
    for handle, _key, when, previous, _own in reopenings:
        for h, _k, closed_on, note_id in closures:
            if h != handle:
                continue
            if previous and previous in (note_id, ):
                if _date_key(when) >= _date_key(closed_on):
                    superseded.add((h, note_id))
            elif not previous and _date_key(when) >= _date_key(closed_on):
                superseded.add((h, note_id))
    out = {}
    for handle, key, when, note_id in sorted(closures, key=lambda row: _date_key(row[2])):
        if (handle, note_id) in superseded:
            continue
        out[handle] = (key, f'marca privada del {when}' if when else 'marca privada')
    # A reopening means the closure no longer holds: the tip goes back to what the tree itself says (its own act),
    # so it carries no state from a note until someone writes a new closure.
    return out, warnings


OWN_ACTS = ('Birth', 'Baptism', 'Christening', 'Death', 'Burial')   # the acts a person is the subject of
OWN_FAMILY_ACTS = ('Marriage', 'Marriage Banns', 'Marriage Settlement', 'Engagement')   # and the one they are a party to


def own_events(tree, person):
    """The events that are the person's own act: their birth, baptism, death and burial, and the marriage of a couple
    they belong to. A citation hung anywhere else on the record does not make the tip read."""
    handles = [str(ref.get('ref')) for ref in person.get('event_ref_list') or []]
    for family_handle in person.get('family_list') or []:
        family = tree.families.get(str(family_handle)) or {}
        for ref in family.get('event_ref_list') or []:
            handles.append(str(ref.get('ref')))
    events = []
    for handle in handles:
        event = tree.events.get(handle)
        if not event:
            continue
        kind = event.get('type') or ''
        if kind in OWN_ACTS or kind in OWN_FAMILY_ACTS:
            events.append(event)
    return events



def citations_with_source(objs):
    """Handles de las citas que citan una fuente. El volcado lista las citas de un evento por handle, asi que la
    fuente hay que buscarla en la Citation, no en la referencia."""
    out = set()
    for key in ('Citation', 'citations', 'citation'):
        for cit in objs.get(key) or []:
            if isinstance(cit, dict) and cit.get('handle') and cit.get('source_handle'):
                out.add(str(cit['handle']))
    return out

def own_act_state(tree, person, cited_ok=None):
    """The state a tip gets from its own acts: 'conacta' when the citation carries a source (the act is read, the
    parents are simply not linked), 'sinrevisar' when there are citations but none with a source, and 'sinacta' when
    the tree cites none of the person's own acts."""
    events = own_events(tree, person)
    if not events:
        return 'sinrevisar'
    cited = [c for event in events for c in (event.get('citation_list') or [])]
    if not cited:
        return 'sinacta'
    if cited_ok is not None:
        # El volcado guarda citation_list como handles: la fuente vive en la Citation, no en la referencia.
        handles = [str(c.get('ref')) if isinstance(c, dict) and c.get('ref') else str(c) for c in cited]
        return 'conacta' if any(h in cited_ok for h in handles) else 'sinrevisar'
    with_source = [c for c in cited if (c.get('source_handle') if isinstance(c, dict) else None)]
    return 'conacta' if with_source else 'sinrevisar'


def one_parent_child(tree, sosa, n):
    """True when the empty slot n sits above a person of the chart who has one parent and lacks this one."""
    child = sosa.get(n // 2)
    if not child:
        return False
    father, mother = parents_of(tree, child)
    return bool(father) != bool(mother)


def is_gap_place(sosa, n, rings):
    """True when n is the empty place right above a known person, on a ring that is drawn."""
    return n > 1 and n not in sosa and n // 2 in sosa and n.bit_length() - 1 <= rings


def colour(branch, gen, new, theme, gap=False, alt=False):
    if gap:
        return GAP[theme]
    if new:
        return AMBER
    if branch is None:
        return '#6b7280'
    light = (0.34 + 0.035 * gen) if theme == 'dark' else (0.40 + 0.035 * gen)
    light += ALT_STEP if alt else 0.0   # neighbours on one ring differ a little, so each cell reads on its own
    r, g, b = colorsys.hls_to_rgb(BRANCH_HUES[branch] / 360.0, min(light, 0.82), 0.62)
    return '#%02x%02x%02x' % (round(r * 255), round(g * 255), round(b * 255))


def branch_of(n):
    """0..3 for the line of a grandparent (the Sosa 4..7 the cell descends from), 0 or 1 for a parent, None for the root."""
    g = n.bit_length() - 1
    if g == 0:
        return None
    if g == 1:
        return (n - 2) * 2        # the father is the first blue line, the mother the violet one
    return (n >> (g - 2)) - 4


def on_branch(n, root_n):
    g, h = n.bit_length(), root_n.bit_length()
    return g >= h and (n >> (g - h)) == root_n


def textcolour(fill):
    r, g, b = int(fill[1:3], 16), int(fill[3:5], 16), int(fill[5:7], 16)
    return '#111827' if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else '#ffffff'


def halo(fill, size):
    """A thin outline in the opposite shade, drawn under the letters, so small type stays readable on any cell colour."""
    ink = textcolour(fill)
    return (f'stroke="{"#111827" if ink == "#ffffff" else "#ffffff"}" stroke-opacity="0.35" stroke-width="{max(size * 0.1, 0.4):.2f}" '
            'stroke-linejoin="round" paint-order="stroke"')


def fit(parts, arc, width, minfont):
    """(lines, size) with the largest type that fits the cell, dropping years then the name until it does."""
    for keep in range(len(parts), 0, -1):
        lines = parts[:keep]
        longest = max(len(x) for x in lines)
        size = min(arc * 0.9 / (len(lines) * 1.15), width * 0.94 / (longest * 0.56))
        if size >= minfont:
            return lines, min(size, 34)
    return None, 0


def colour_only(g):
    """True when ring g is at or past --outer-from: its cells carry no text."""
    start = LOOK['outer_from']
    return start is not None and g >= start


def polar(cx, cy, r, deg):
    a = math.radians(deg)
    return cx + r * math.cos(a), cy + r * math.sin(a)


def sector_path(cx, cy, r0, r1, a0, a1, digits=1):
    x0, y0 = polar(cx, cy, r1, a0)
    x1, y1 = polar(cx, cy, r1, a1)
    x2, y2 = polar(cx, cy, r0, a1)
    x3, y3 = polar(cx, cy, r0, a0)
    big = 1 if (a1 - a0) > 180 else 0
    return (f'M{x0:.{digits}f},{y0:.{digits}f} A{r1:.{digits}f},{r1:.{digits}f} 0 {big} 1 {x1:.{digits}f},{y1:.{digits}f} '
            f'L{x2:.{digits}f},{y2:.{digits}f} A{r0:.{digits}f},{r0:.{digits}f} 0 {big} 0 {x3:.{digits}f},{y3:.{digits}f} Z')


def rings_to_draw(sosa, generations):
    """How many rings to draw: every generation the tree has, and the empty rings asked for beyond it. A fan that
    stops at the last generation with people is not what --generations N asked for, and it does not say so."""
    deepest = max(n.bit_length() - 1 for n in sosa) if len(sosa) > 1 else 1
    return max(1, deepest, generations)


def geometry(rings, mobile, quarter):
    """(ring width, core radius, outer radius, first ring drawn) so the whole chart fits its canvas."""
    first = 2 if quarter else 1
    count = rings - first + 1
    if quarter:
        w = (MOBILE_WIDTH - 2 * PAD) / (count + 0.5) if mobile else 118.0
        return w, w * 0.5, w * 0.5 + w * count, first
    w = (MOBILE_WIDTH / 2.0 - PAD) / (rings + 0.9) if mobile else 118.0
    return w, w * 0.9, w * 0.9 + w * rings, first


def lines_svg(lines, size, x):
    """tspans for the lines of one label, the block centred on its anchor."""
    out = []
    for i, line in enumerate(lines):
        dy = -(len(lines) - 1) / 2.0 * size * 1.15 if i == 0 else size * 1.15
        out.append(f'<tspan x="{x}" dy="{dy:.1f}">{escape(line)}</tspan>')
    return ''.join(out)


def compact_markers(points, cx, cy, background):
    """Group marks that would overlap on a phone, with one numbered callout per group."""
    groups = []
    for x, y in points:
        near, far = [], []
        for group in groups:
            (near if any(math.hypot(x - gx, y - gy) <= 56 for gx, gy in group) else far).append(group)
        groups = far + [[(x, y)] + [point for group in near for point in group]]
    out = []
    for group in groups:
        count = len(group)
        x = sum(x for x, _ in group) / count
        y = sum(y for _, y in group) / count
        if count == 1:
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6" fill="{AMBER}" '
                       f'stroke="{background}" stroke-width="2"/>')
            continue
        dx, dy = x - cx, y - cy
        dist = math.hypot(dx, dy) or 1
        # Leave room at the edge of the circle for a callout centred 30 px from its cells.
        step = 30 if dist <= 485 else -30
        bx, by = x + step * dx / dist, y + step * dy / dist
        out.append(f'<g class="new-callout" data-count="{count}">'
                   f'<path d="M{x:.1f},{y:.1f} L{bx:.1f},{by:.1f}" stroke="{AMBER}" stroke-width="3"/>'
                   f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="19" fill="{AMBER}" '
                   f'stroke="{background}" stroke-width="2"/>'
                   f'<text x="{bx:.1f}" y="{by + 9:.1f}" text-anchor="middle" font-size="26" '
                   f'font-weight="bold" fill="#111827">{count}</text></g>')
    return out


def new_count(positions, people):
    """How the legend says the new ones: the positions, and the people when a person holds more than one.

    A cell is a place in the fan, not a person: a cousin marriage gives the same ancestor two Sosa numbers, so a
    batch of two new people can fill four cells. Saying only the positions makes that read as four people."""
    if people == positions:
        return f'({positions})'
    return f'({people} {"persona" if people == 1 else "personas"}, {positions} casillas)'


def compact_legend(sosa, new, rings, theme, width, cut, states=None, stamp=''):
    """Place the update outside the circle. Count only new positions actually drawn."""
    pal = THEME[theme]
    drawn = [k for k in new if k in sosa and 1 <= k.bit_length() - 1 <= rings]
    visible = Counter(k.bit_length() - 1 for k in drawn)
    n = sum(visible.values())
    people = len({sosa[k] for k in drawn})
    if cut > 0:
        text = f'{cut} casillas sin dibujar · usa menos generaciones'
    elif not n:
        text = f'{rings} anillos'
    else:
        detail = f'generación {next(iter(visible)) + 1}' if len(visible) == 1 else f'{len(visible)} generaciones'
        count = f'{n} {"nuevo" if n == 1 else "nuevos"}'
        if people != n:  # one ancestor holding two cells is one person, and the caption says so
            count = f'{people} {"nuevo" if people == 1 else "nuevos"} ({n} casillas)'
        text = f'{count} · {detail}'
    ink = ('#fbbf24' if theme == 'dark' else '#92400e') if (n or cut) else pal['ink']
    headline = (f'<text x="{width / 2:.0f}" y="48" text-anchor="middle" font-size="36" '
                f'font-weight="bold" fill="{ink}">{escape(text)}</text>')
    empty = rings - max((n.bit_length() - 1 for n in sosa), default=0)
    top = 66
    if empty > 0:
        note = '1 anillo sin datos' if empty == 1 else f'{empty} anillos sin datos'
        headline += (f'<text x="{width / 2:.0f}" y="79" text-anchor="middle" font-size="26" '
                     f'fill="{pal["soft"]}">{note}</text>')
        top = 95
    if stamp:
        headline += (f'<text x="{width / 2:.0f}" y="{top + 16}" text-anchor="middle" font-size="20" '
                     f'fill="{pal["soft"]}">{escape(stamp)}</text>')
        top += 24
    if states:
        counts = {}
        for n in sosa:
            st = states.get(n)
            if st:
                counts[st] = counts.get(st, 0) + 1
        fs = 22
        x, y = 14, top + fs + 6
        for key in STATE_ORDER:
            if key not in counts:
                continue
            label = f'{STATE_LABEL[key]} ({counts[key]})'
            w = fs * (len(label) * 0.56 + 2.6)
            if x + w > width and x > 14:
                x, y = 14, y + fs * 1.5
            headline += (f'<rect x="{x}" y="{y - fs * 0.85:.0f}" width="{fs}" height="{fs}" rx="4" '
                         f'fill="{STATE_FILL[key]}"/>')
            if key in STATE_PATTERN:
                headline += (f'<rect x="{x}" y="{y - fs * 0.85:.0f}" width="{fs}" height="{fs}" rx="4" '
                             f'fill="url(#{STATE_PATTERN[key]})"/>')
            headline += (f'<text x="{x + fs * 1.4:.0f}" y="{y:.0f}" font-size="{fs}" '
                         f'fill="{pal["ink"]}">{escape(label)}</text>')
            x += w
        top = y + 12
    return headline, top


def render(tree, sosa, new, root_label, rings, theme='dark', dumped='', mobile=False, branch=None, stats=None, names_from=NAMES_FROM, *, compact=False, center_label=None, states=None, mark=''):
    """The SVG text. `branch` (a Sosa number 4..7) draws only that grandparent line as a quarter fan."""
    pal = THEME[theme]
    minfont = MOBILE_FONT if mobile else DESKTOP_FONT
    quarter = branch is not None
    ring_w, core, outer, first = geometry(rings, mobile, quarter)
    if compact:
        margin = 12
        outer = MOBILE_WIDTH / 2 - margin
        core = max(84, outer * 0.15)
        ring_w = (outer - core) / rings
        cx = cy = MOBILE_WIDTH / 2
        cw = ch = MOBILE_WIDTH
        full = 360.0
    elif quarter:
        cx, cy, cw = PAD, outer + PAD, outer + 2 * PAD
        ch = cw
        full = 90.0
    else:
        margin = max(PAD, outer * 0.02)
        if states:
            margin += outer * STATE_BAND + 4      # room for the state ring drawn outside the fan
        cx = cy = outer + margin
        cw = ch = 2 * (outer + margin)
        full = 360.0
    again = repeats(sosa)
    cells = [(n, False) for n in sorted(sosa) if n.bit_length() - 1 <= rings]
    cells += [(k, True) for n in sorted(sosa) if n.bit_length() - 1 < rings for k in (2 * n, 2 * n + 1) if k not in sosa]
    body, labels, markers, cut, drawn_new = [], [], [], 0, set()
    for n, is_gap in cells:
        g = n.bit_length() - 1
        if g < first or (quarter and not on_branch(n, branch)):
            continue
        if len(body) >= MAX_DRAWN:
            cut += 1
            continue
        if quarter:
            rel, base, sectors = g - 2, branch << (g - 2), 1 << (g - 2)
        else:
            rel, base, sectors = g - 1, 1 << g, 1 << g
        r0, r1 = core + ring_w * rel, core + ring_w * (rel + 1)
        a0 = -90.0 + (n - base) * full / sectors
        a1 = a0 + full / sectors
        st = (states or {}).get(n) if (not is_gap or (states or {}).get(n)) else None
        fill = STATE_FILL[st] if st else colour(branch_of(n), g, n in new, theme, gap=is_gap, alt=bool(n & 1))
        narrow = compact and r1 * math.radians(a1 - a0) < 2.5
        path = sector_path(cx, cy, r0, r1, a0, a1, digits=4 if compact else 1)
        if n in again:
            border = f'stroke="{pal["ink"]}" stroke-dasharray="6 3" stroke-width="{0.5 if narrow else 3}"'
        elif not is_gap and n in new:
            # El relleno ambar solo no se ve en un anillo profundo, donde la cuna mide unos pocos píxeles:
            # la casilla nueva lleva también borde ambar, con el grosor del anillo pero nunca menos de 6.
            border = f'stroke="{AMBER}" stroke-width="{max((r1 - r0) * 0.30, 6):.1f}" stroke-linejoin="round"'
        else:
            border = 'stroke="none"' if narrow else f'stroke="{pal["line"]}" stroke-width="1.5"'
        body.append(f'<path d="{path}" fill="{fill}" {border}><title>Sosa {n}'
                    + (f' (repetido: es el mismo que {again[n]})' if n in again else '') + '</title></path>')
        if st in STATE_PATTERN:
            body.append(f'<path d="{path}" fill="url(#{STATE_PATTERN[st]})" stroke="none"/>')
        if not is_gap and n in new:
            drawn_new.add(n)
            # At phone width a deep cell can be less than a pixel across. Mark its position without changing its colour.
            if compact and len(new) <= 12:
                mx, my = polar(cx, cy, (r0 + r1) / 2, (a0 + a1) / 2)
                markers.append((mx, my))
        if is_gap:
            if st:                            # the empty slot above a one-parent tip carries that tip's state
                body.append(f'<path d="{path}" fill="{STATE_FILL[st]}" stroke="{pal["line"]}" stroke-width="1.5">'
                            f'<title>Sosa {n}: {STATE_LABEL[st]}</title></path>')
            else:
                body.append(f'<path d="{path}" fill="url(#gap-hatch)" stroke="none"/>')
            continue
        if colour_only(g):
            continue
        parts, status = cell_info(tree, sosa[n], LOOK['private'] or unlocked(tree, sosa, n, names_from))
        mid, rm = (a0 + a1) / 2, (r0 + r1) / 2
        text = ([sosa[n]] if g <= ID_RINGS and status != 'vivo' and not LOOK['no_ids'] else []) + [x for x in parts if x]
        lines, size = fit(text, rm * math.radians(a1 - a0), ring_w, OUTER_FONT if g > OUTER_RING else minfont)
        if not lines:
            continue
        x, y = polar(cx, cy, rm, mid)
        rot = mid + 180 if 90 < (mid % 360) < 270 else mid
        labels.append(f'<text transform="translate({x:.1f},{y:.1f}) rotate({rot:.1f})" text-anchor="middle" '
                      f'dominant-baseline="central" font-size="{size:.1f}" fill="{textcolour(fill)}" {halo(fill, size)}>{lines_svg(lines, size, 0)}</text>')
    if not quarter:
        for k in range(4):   # a clear seam between the four grandparent lines
            x2, y2 = polar(cx, cy, outer, -90.0 + 90.0 * k)
            body.append(f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{pal["bg"]}" stroke-width="4"/>')
        body.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{core:.1f}" fill="#6b7280" stroke="{pal["line"]}" stroke-width="1.5"/>')
        parts, _ = cell_info(tree, sosa[1], LOOK['private'])
        if compact or center_label:
            name = center_label or parts[0]
            words = name.split()
            if len(words) > 1 and len(name) > 9:
                split = min(range(1, len(words)), key=lambda i: abs(len(' '.join(words[:i])) - len(' '.join(words[i:]))))
                center_lines = [' '.join(words[:split]), ' '.join(words[split:])]
            else:
                center_lines = [name]
            size = min(42, core * 0.48, 2 * core * 0.76 / max(1, max(map(len, center_lines))) / 0.62)
        else:
            center_lines = [sosa[1]] + [x for x in parts if x and x != sosa[1]]
            size = max(min(core * 0.2, 34), minfont)
        labels.append(f'<text text-anchor="middle" dominant-baseline="central" font-size="{size:.1f}" fill="#ffffff" '
                      f'y="{cy:.1f}">{lines_svg(center_lines, size, f"{cx:.1f}")}</text>')
    empty_guides = []
    if compact:
        known_depth = max((n.bit_length() - 1 for n in sosa), default=0)
        for g in range(known_depth + 1, rings + 1):
            empty_guides.append(f'<circle class="empty-ring" cx="{cx:.1f}" cy="{cy:.1f}" '
                                f'r="{core + ring_w * g:.2f}" fill="none" stroke="{pal["soft"]}" '
                                'stroke-width="1.6" stroke-opacity="0.52"/>')
    if states and not quarter and not compact:
        band = outer * STATE_BAND
        for n in sorted(states):
            st = states[n]
            if n not in sosa or st is None:
                continue
            g = n.bit_length() - 1
            if g < first or g > rings:
                continue
            rel, base, sectors = g - 1, 1 << g, 1 << g
            a0 = -90.0 + (n - base) * full / sectors
            a1 = a0 + full / sectors
            edge = core + ring_w * (rel + 1)
            path = sector_path(cx, cy, edge + 1, edge + 1 + band, a0, a1, digits=2)
            body.append(f'<path d="{path}" fill="{STATE_FILL[st]}" stroke="{pal["line"]}" stroke-width="0.8">'
                        f'<title>Sosa {n}: {STATE_LABEL[st]}</title></path>')
            if st in STATE_PATTERN:
                body.append(f'<path d="{path}" fill="url(#{STATE_PATTERN[st]})" stroke="none"/>')
    stamp = f'Volcado: {dumped} · marca {mark}' if mark else ''
    head, top = (compact_legend(sosa, drawn_new, rings, theme, cw, cut, states, stamp) if compact else
                 legend(tree, sosa, new, root_label, rings, theme, dumped, cw, mobile, branch, cut, states, mark))
    if stats is not None:
        stats['cut'] = cut
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {cw:.0f} {ch + top:.0f}" width="{cw:.0f}" height="{ch + top:.0f}" '
            f'font-family="DejaVu Sans, Verdana, sans-serif"' + (f' data-dump-mark="{mark}"' if mark else '') + f'>\n<defs><pattern id="gap-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            f'<line x1="0" y1="0" x2="0" y2="8" stroke="{HATCH[theme]}" stroke-width="2"/></pattern>'
            '<pattern id="hyp-dots" width="6" height="6" patternUnits="userSpaceOnUse">'
            '<rect x="0.7" y="0.7" width="2.6" height="2.6" fill="#3b0764"/></pattern>'
            '<pattern id="file-stripe" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            '<line x1="0" y1="0" x2="0" y2="7" stroke="#000000" stroke-width="3.4"/></pattern></defs>\n'
            f'<rect width="100%" height="100%" fill="{pal["bg"]}"/>\n{head}\n'
            f'<g transform="translate(0,{top:.0f})">\n' + '\n'.join(empty_guides + body + labels + compact_markers(markers, cx, cy, pal["bg"])) + '\n</g>\n</svg>\n')


def legend(tree, sosa, new, root_label, rings, theme, dumped, width, mobile, branch, cut=0, states=None, mark=''):
    """(svg text drawn above the fan, its height)."""
    pal = THEME[theme]
    dumped = dumped if 'fichero' in dumped else dumped[:10]
    fs = max(15, int(width / 70)) if not mobile else 30
    lh = fs * 1.5
    known = {}
    news = {}
    for n in sosa:
        g = n.bit_length() - 1
        known[g] = known.get(g, 0) + 1
        if n in new:
            news[g] = news.get(g, 0) + 1
    again = repeats(sosa)
    total, total_new = len(sosa) - 1, len([n for n in new if n != 1])
    new_people = {sosa[n] for n in new if n != 1 and n in sosa}
    gaps = sum(1 for n in sosa for k in (2 * n, 2 * n + 1) if k not in sosa and n.bit_length() - 1 < rings)
    y = lh
    title_label = LOOK.get('title') or root_label
    out = [f'<text x="{fs}" y="{y:.0f}" font-size="{fs * 1.35:.0f}" font-weight="bold" fill="{pal["ink"]}">Abanico de ascendientes: {escape(title_label)}</text>']
    y += lh
    lines = ['Centro: la persona raíz. Cada anillo es una generación (1 padres, 2 abuelos, 3 bisabuelos...).',
             'Hasta la generación 3 cada casilla lleva su id del árbol; desde la 4 solo el nombre y los años.']
    if LOOK['no_ids']:
        lines[1] = 'Ninguna casilla lleva el id del árbol: solo el nombre y los años.'
    if mobile:
        lines = ['Centro: la raíz. Cada anillo = una generación.', 'Hasta la generacion 3, id; desde la 4, nombre.']
    if states:
        lines = lines + ['Colores de estado solo en las puntas de cada rama: el anillo grueso de fuera marca el estado de esa punta.']
    for t in lines:
        out.append(f'<text x="{fs}" y="{y:.0f}" font-size="{fs}" fill="{pal["soft"]}">{escape(t)}</text>')
        y += lh
    items = [(colour(i, 3, False, theme), 'Línea de ' + (label_of(tree, sosa, 4 + i))) for i in range(4) if 4 + i in sosa]
    items += [(AMBER, 'Nuevo ' + new_count(total_new, len(new_people))), (GAP[theme], f'Hueco: no consta ({gaps})')]
    if states:
        counts = {}
        for n in sosa:
            st = states.get(n)
            if st:
                counts[st] = counts.get(st, 0) + 1
        for key in STATE_ORDER:
            if key in counts:
                items.append((STATE_FILL[key], f'{STATE_LABEL[key]} ({counts[key]})'))
    if again:
        items.append((pal['soft'], f'Repetido (borde discontinuo): mismo antepasado por otra linea ({len(again)})'))
    if branch is not None:
        items = [(colour(branch - 4, 3, False, theme), 'Línea de ' + label_of(tree, sosa, branch))] + items[-2:]
    x = fs
    for fill, text in items:
        w = fs * (len(text) * 0.66 + 3.4)
        if x + w > width and x > fs:
            x, y = fs, y + lh
        out.append(f'<rect x="{x:.0f}" y="{y - fs * 0.85:.0f}" width="{fs}" height="{fs}" rx="3" fill="{fill}"/>'
                   f'<text x="{x + fs * 1.4:.0f}" y="{y:.0f}" font-size="{fs}" fill="{pal["ink"]}">{escape(text)}</text>')
        x += w
    y += lh
    if cut:
        out.append(f'<text x="{fs}" y="{y:.0f}" font-size="{fs}" font-weight="bold" fill="{AMBER}">'
                   f'Recortado: {cut} casillas sin dibujar (demasiadas). Usa menos generaciones.</text>')
        y += lh
    twice = f' Repetidos: {len(again)}.' if again else ''
    new_summary = str(len(new_people)) if len(new_people) == total_new else f'{len(new_people)} ({total_new} casillas)'
    summary = f'Directos conocidos: {total}. Nuevos: {new_summary}.{twice} Anillos: {rings}. Volcado: {dumped or "sin fecha"}.' + (f' marca {mark}.' if mark else '')
    out.append(f'<text x="{fs}" y="{y:.0f}" font-size="{fs}" fill="{pal["ink"]}">{escape(summary)}</text>')
    y += lh
    if not mobile:
        chunks = [f'{g}:{known.get(g, 0)}/{1 << g}' + (f'(+{news[g]})' if g in news else '') for g in range(1, rings + 1) if known.get(g)]
        per_line = max(3, int(width / (fs * 13)))
        for start in range(0, len(chunks), per_line):
            row = ' '.join(chunks[start:start + per_line])
            head = 'Por anillo, conocidos/posibles (+nuevos): ' if start == 0 else ''
            out.append(f'<text x="{fs}" y="{y:.0f}" font-size="{fs * 0.9:.0f}" fill="{pal["soft"]}">{escape(head + row)}</text>')
            y += lh * 0.95
    return '\n'.join(out), y + lh * 0.3


def label_of(tree, sosa, n):
    parts, status = cell_info(tree, sosa[n], LOOK['private'])
    return parts[0]


def tsv_text(text):
    """A value that cannot break the row: tabs and line breaks become spaces."""
    return ' '.join(str(text).split())


def table_cell(tree, sosa, n, names_from):
    """(name, years, status) of a place, with the same privacy rule as the image."""
    person = tree.people[sosa[n]]
    unlock = unlocked(tree, sosa, n, names_from)
    parts, status = cell_info(tree, sosa[n], LOOK['private'] or unlock)
    if LOOK['private'] and not unlock:
        status = 'vivo' if tree.living(person) else 'estimado' if estimated(tree, person) else 'consta'
    hidden = status == 'vivo' and not LOOK['private']
    return '' if hidden else parts[0], parts[1] if len(parts) > 1 else '', status


def table(tree, sosa, new, names_from=NAMES_FROM, mark=''):
    rows = ['sosa\tid\tnombre\tanos\testado\trepetido' + (f'\tmarca {mark}' if mark else '')]
    again = repeats(sosa)
    for n in sorted(sosa):
        name, yrs, status = table_cell(tree, sosa, n, names_from)
        rows.append(f'{n}\t{tsv_text(sosa[n])}\t{tsv_text(name)}\t{tsv_text(yrs)}\t' + ('nuevo' if n in new else status)
                    + f'\t{again.get(n, "")}')
    return '\n'.join(rows) + '\n'


def words_of(text):
    return set(re.findall(r'\w+', sib.fold(text)))


def tips_table(tree, sosa, rings, states_path=None, names_from=NAMES_FROM, mark='', derived=None):
    """(TSV, counts): every tip of the chart crossed with the dump and with the --states table. A tip is a known
    person who lacks a parent; a row of the table that points anywhere else is listed too, with what is wrong."""
    listed = {}
    if states_path:
        col, rows = state_rows(states_path)
        for row in rows:
            for n in sosa_numbers(field(col, row, 'sosa')):
                listed[n] = (field(col, row, 'estado'), field(col, row, 'persona'), field(col, row, 'gramps_id'))
    missing = {n: parents_of(tree, sosa[n]) for n in sosa}
    tips = {n for n, (f, m) in missing.items() if n.bit_length() - 1 <= rings and not (f and m)}
    counts = Counter()
    head = 'sosa\tid\tnombre\tpadres\testado\tpersona_tabla\taviso'
    if derived:
        head += '\tderivado\tde_donde'
    out = [head + (f'\tmarca {mark}' if mark else '')]
    for n in sorted(tips | set(listed)):
        state, person, gid = listed.get(n, ('', '', ''))
        notes, name, pid = [], '', sosa.get(n, '')
        if pid:
            name = table_cell(tree, sosa, n, names_from)[0]
            f, m = missing[n]
            parents = 'ninguno' if not (f or m) else 'falta el padre' if not f else 'falta la madre' if not m else 'los dos'
            counts[parents] += 1
            if parents == 'los dos':
                notes.append('no es punta: tiene padres')
            if gid and gid != pid:
                notes.append('el id no coincide')
            elif not gid and person and name:
                have, want = words_of(name), words_of(person)
                if not (have <= want or want <= have):
                    notes.append('la persona no coincide')
        elif is_gap_place(sosa, n, rings):
            parents = 'hueco'
            counts[parents] += 1
        else:
            parents = ''
            notes.append('no está en el abanico')
        if notes and gid:
            there = [str(k) for k in sorted(sosa) if sosa[k] == gid and k != n]
        elif notes and person:
            there = [str(k) for k in sorted(sosa) if k != n and words_of(table_cell(tree, sosa, k, names_from)[0])
                     and words_of(table_cell(tree, sosa, k, names_from)[0]) <= words_of(person)]
        else:
            there = []
        if there:
            notes.append('esa persona está en Sosa ' + ','.join(there))
        counts['avisos'] += bool(notes)
        cells = [n, pid, name, parents, state, person, '; '.join(notes)]
        if derived:
            got = derived.get(n)
            cells += [STATE_LABEL[got[0]] if got else '', got[1] if got else '']
        out.append('\t'.join(tsv_text(x) for x in cells))
    return '\n'.join(out) + '\n', counts


RASTERISER = 'magick'
MIN_SATURATED = 0.002      # proporción de píxeles muestreados que tienen que llevar color
MIN_COLOURS = 200          # colores distintos en la muestra


def png_colour_stats(path):
    """(share with colour, distinct colours) of a PNG, by sampling. OSError when it cannot be read.
"""
    from PIL import Image
    im = Image.open(path).convert('RGB')
    w, h = im.size
    px = im.load()
    total = sat = 0
    seen = set()
    for y in range(0, h, 3):
        for x in range(0, w, 3):
            r, g, b = px[x, y]
            total += 1
            seen.add((r, g, b))
            if max(r, g, b) - min(r, g, b) > 40:
                sat += 1
    return (sat / total if total else 0.0), len(seen)


def check_png(path, min_saturated=MIN_SATURATED, min_colours=MIN_COLOURS):
    """It refuses to hand over a rasterised fan that has lost the colour.

    A rasteriser that drops every fill still writes a dark, plausible PNG with the labels in place: the fan
    looks delivered and carries neither the colour of the branches nor the amber. Counting the colour is the
    proof; a thicker border only hides the symptom. Both thresholds count: the bad PNG of 28-XII passed the
    colour one."""
    share, colours = png_colour_stats(path)
    if share < min_saturated or colours < min_colours:
        raise SystemExit(
            f'gwt-fan: not delivering {path}: {share * 100:.2f}% of the sampled pixels carry colour '
            f'({min_saturated * 100:.2f}% needed) and there are {colours} distinct colours ({min_colours} needed). '
            'The rasteriser dropped the fills: the SVG is fine and the PNG is not. Try another rasteriser.')
    return share, colours


def check_size(svg_path, png_path):
    """It refuses to hand over a cropped PNG: it has to keep the proportions of the SVG and be no smaller than it.
"""
    from PIL import Image
    root = ET.parse(svg_path).getroot()
    box = (root.get('viewBox') or '').split()
    if len(box) != 4:
        return
    want_w, want_h = float(box[2]), float(box[3])
    with Image.open(png_path) as im:
        w, h = im.size
    sx, sy = w / want_w, h / want_h
    if min(sx, sy) < 0.99 or abs(sx - sy) > 0.01 * max(sx, sy):
        raise SystemExit(f'gwt-fan: not delivering {png_path}: it measures {w}x{h} and the SVG measures '
                         f'{want_w:.0f}x{want_h:.0f}: it is cropped or shrunk. Rasterise the whole SVG, with no '
                         'fixed-size window.')


def rasterise(svg_path, png_path):
    """It writes the PNG with the external rasteriser and checks the colour before anyone sees it.
"""
    try:
        subprocess.run([RASTERISER, svg_path, png_path], check=True, capture_output=True)
    except FileNotFoundError:
        raise SystemExit(f'gwt-fan: {RASTERISER} no está instalado; no se escribe {png_path}') from None
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f'gwt-fan: {RASTERISER} falló con {svg_path}: {exc.stderr.decode()[:300]}') from None
    try:
        result = check_png(png_path)
        check_size(svg_path, png_path)
        return result
    except SystemExit:
        if os.path.exists(png_path):
            os.remove(png_path)  # un abanico sin color es peor que ningún fichero: que nadie lo mande por error
        raise


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-fan', description='Fan chart of the direct ancestors of a person (SVG, offline).')
    ap.add_argument('--dump', required=True, help='a gwt-check dump (JSON, gzipped or not)')
    ap.add_argument('--root', required=True, help='tree id of the person in the centre')
    ap.add_argument('--out', required=True, help='SVG file to write')
    ap.add_argument('--generations', type=int, default=None,
                    help=f'rings to draw, 1 to {MAX_GEN} (default: the tree\'s own depth, up to {DEFAULT_GEN}); an explicit number draws that many, the outer ones empty when the tree is shallower')
    ap.add_argument('--new', help='text file of tree ids or Sosa numbers to draw in amber')
    ap.add_argument('--states-from-dump', action='store_true', help='read the tip states from the dump itself: the private state notes of each tip, and its own birth or baptism citation when it has no note (see docs/fan.md); an explicit --states row wins over this'),
    ap.add_argument('--states', help='TSV of tip states (sosa, estado, motivo...): GUARDADA, PEDIDA, BLOQUEADA, CERRADA POR ACCESO, HIPOTESIS, LIMITE DE ARCHIVO, SIN EVALUAR; a summary of what was not painted goes to stderr')
    ap.add_argument('--theme', choices=('dark', 'light'), default='dark')
    layout = ap.add_mutually_exclusive_group()
    layout.add_argument('--compact', action='store_true', help='one full-width 1080 px fan, without splitting into quarters')
    layout.add_argument('--mobile', action='store_true', help='1080 px wide, large type; one image per grandparent line past 6 rings')
    ap.add_argument('--root-label', help='explicit centre label for an owner-approved private export')
    ap.add_argument('--no-ids', action='store_true', help='never write a tree id inside a cell: names and years only')
    ap.add_argument('--private', action='store_true', help='a private export for the owner alone: living people are named too; the default keeps them as ids')
    ap.add_argument('--table', help='write every cell as TSV (sosa, id, nombre, anos, estado, repetido; the header ends with the dump mark)')
    ap.add_argument('--tips', help='write a TSV of the tree tips crossed with the dump and with --states: who lacks which parent, and the rows of --states that point at the wrong place')
    ap.add_argument('--dumped-at', help='date of the dump, YYYY-MM-DD; default: the one in the dump, else the date of the file')
    ap.add_argument('--against', help='an earlier fan SVG, --table or --tips file: warn when it was made from other data')
    ap.add_argument('--png', help='also rasterise the SVG to this PNG and refuse it if it has lost the colour')
    ap.add_argument('--names-from', type=int, default=NAMES_FROM, help=f'ring from which a person with no events is named when a descendant on the line was born before 1900 (default {NAMES_FROM}; a number above --generations turns it off)')
    ap.add_argument('--outer-from', type=int, default=None, help='from this ring on draw colour only, no text (default: every ring that fits a label keeps it); the names stay in --table')
    ap.add_argument('--auto', action='store_true', help='read every known generation and draw one empty ring beyond the deepest one (replaces --generations)')
    args = ap.parse_args(argv)
    if args.root_label is not None:
        args.root_label = ' '.join(args.root_label.split())
        if not args.root_label or len(args.root_label) > 60:
            ap.error('--root-label needs a nonempty label of at most 60 characters')
    if args.generations is not None and not 1 <= args.generations <= MAX_GEN:
        print(f'gwt-fan: --generations must be between 1 and {MAX_GEN}', file=sys.stderr)
        return 2
    if args.auto and args.generations is not None:
        print('gwt-fan: warning: --auto replaces --generations, which is ignored', file=sys.stderr)
    if args.names_from < 1:
        print('gwt-fan: --names-from must be 1 or more', file=sys.stderr)
        return 2
    if args.dumped_at is not None:
        try:
            args.dumped_at = datetime.strptime(args.dumped_at, '%Y-%m-%d').strftime('%Y-%m-%d')
        except ValueError:
            print('gwt-fan: --dumped-at must be a date, YYYY-MM-DD', file=sys.stderr)
            return 2
    if args.outer_from is not None and args.outer_from < 1:
        print('gwt-fan: --outer-from must be 1 or more', file=sys.stderr)
        return 2
    LOOK['outer_from'] = args.outer_from
    LOOK['no_ids'] = args.no_ids
    LOOK['private'] = args.private
    LOOK['title'] = args.root_label
    if args.auto:
        if any(a.startswith('--gen') for a in (sys.argv[1:] if argv is None else argv)):
            print('gwt-fan: warning: --auto replaces --generations, which is ignored', file=sys.stderr)
        args.generations = MAX_GEN
    stem, ext = os.path.splitext(args.out)
    outs = [args.out] + [f'{stem}-{i}{ext or ".svg"}' for i in (1, 2, 3, 4)] + [p for p in (args.table, args.tips) if p]
    for flag, path in (('--table', args.table), ('--tips', args.tips)):
        if path and os.path.realpath(path) == os.path.realpath(args.out):
            print(f'gwt-fan: {flag} must not be the same file as --out', file=sys.stderr)
            return 2
    if args.table and args.tips and os.path.realpath(args.table) == os.path.realpath(args.tips):
        print('gwt-fan: --tips must not be the same file as --table', file=sys.stderr)
        return 2
    if any(os.path.realpath(o) == os.path.realpath(args.dump) for o in outs):
        print('gwt-fan: --out, --table and --tips must not be the dump file', file=sys.stderr)
        return 2
    try:
        objs, meta = load(args.dump, full=True)
        dumped = dump_date(args.dump, meta, args.dumped_at)
    except (OSError, ValueError) as e:
        print(f'gwt-fan: cannot read the dump: {e}', file=sys.stderr)
        return 2
    if meta.get('partial'):
        print('gwt-fan: this is a partial dump (gwt-check dump --only/--since): its missing people would be drawn as '
              'gaps; use a full dump', file=sys.stderr)
        return 2
    mark = dump_mark(objs)
    if args.against:
        try:
            old = marks_in(args.against)
        except (OSError, ValueError) as e:
            print(f'gwt-fan: cannot read --against: {e}', file=sys.stderr)
            return 2
        if not old:
            print(f'gwt-fan: warning: {args.against} carries no dump mark; it cannot be compared', file=sys.stderr)
        elif old != {mark}:
            print(f'gwt-fan: warning: {args.against} was made from other data (marca {", ".join(sorted(old))}; '
                  f'this dump is {mark})', file=sys.stderr)
    tree = sib.Tree(objs)
    if args.root not in tree.people:
        print(f'gwt-fan: {args.root} is not in the dump', file=sys.stderr)
        return 2
    sosa = ancestors(tree, args.root, args.generations or DEFAULT_GEN)
    try:
        states, unplaced = load_states(args.states) if args.states else ({}, [])
    except (OSError, SystemExit) as e:
        print(f'gwt-fan: cannot read --states: {e}', file=sys.stderr)
        return 2
    if args.states_from_dump:
        noted, note_warnings = states_from_notes(objs, tree)
        for warning in note_warnings:
            print(f'gwt-fan: {warning}', file=sys.stderr)
        derived = {}
        by_id = {}
        for person in objs.get('people') or []:
            if isinstance(person, dict) and person.get('gramps_id') and person.get('handle'):
                by_id[person['gramps_id']] = person
        cited_ok = citations_with_source(objs)
        for n, person_id in sorted(sosa.items()):
            if n == 1:
                continue
            person = by_id.get(person_id)
            if not person:
                continue
            father, mother = parents_of(tree, person_id)
            if father and mother:
                continue                      # a person with both parents is the middle of a branch, never a tip
            noted_state = noted.get(str(person.get('handle')))
            state = noted_state[0] if noted_state else own_act_state(tree, person, cited_ok)
            source = noted_state[1] if noted_state else 'su propia acta'
            if not father and not mother:
                derived[n] = (state, source)
            else:                             # a tip missing one parent: the state belongs to the empty slot above it
                derived[2 * n + (1 if father else 0)] = (state, source)
        for n, (key, _source) in derived.items():
            states.setdefault(n, key)
    try:
        new = read_new(args.new, tree, sosa) if args.new else set()
    except SystemExit as e:            # a table with columns and no header: a clear message, exit 2 like the rest
        print(f'gwt-fan: {e}', file=sys.stderr)
        return 2
    except OSError as e:
        print(f'gwt-fan: cannot read --new: {e}', file=sys.stderr)
        return 2
    deepest = max(n.bit_length() - 1 for n in sosa) if len(sosa) > 1 else 1
    if args.auto:
        rings = max(1, min(deepest + 1, MAX_GEN)) if len(sosa) > 1 else 1
    elif args.generations is None:
        rings = max(1, min(deepest, DEFAULT_GEN))
    else:
        rings = rings_to_draw(sosa, args.generations)
    if not args.auto and rings > deepest:
        print(f'gwt-fan: the tree has {deepest} generations; rings {deepest + 1} to {rings} are drawn empty',
              file=sys.stderr)
    if args.auto and sosa:
        deep = max(n.bit_length() - 1 for n in sosa)
        empty = 0 if deep >= MAX_GEN else 2 * sum(1 for n in sosa if n.bit_length() - 1 == deep)
        print(f'gwt-fan: --auto read {deep} generations; the extra ring has {empty} empty cells', file=sys.stderr)
    if args.compact and not args.auto:
        rings = args.generations or DEFAULT_GEN
    if args.states or args.states_from_dump:
        # A tip is a person with no parents in the tree: a state anywhere else would colour the middle of a branch.
        unpainted = [(repr(name), 'names no Sosa number') for name in unplaced]
        painted = {}
        for n, st in sorted(states.items()):
            if n in sosa and n != 1 and parents_of(tree, sosa[n]) == (None, None) and n.bit_length() - 1 <= rings:
                painted[n] = st
            elif is_gap_place(sosa, n, rings) and one_parent_child(tree, sosa, n):
                painted[n] = st
            else:
                why = ('is the centre' if n == 1 else 'has parents, so it is not a tip'
                       if n in sosa and parents_of(tree, sosa[n]) != (None, None)
                       else 'is a gap, not a person' if is_gap_place(sosa, n, rings) else 'is not in the chart')
                unpainted.append((f'Sosa {n}', why))
        states = painted
        print(f'gwt-fan: --states: {len(painted)} painted, {len(unpainted)} not painted', file=sys.stderr)
        for who, why in unpainted:
            print(f'  {who}: {why}', file=sys.stderr)
    label = cell_info(tree, args.root, args.private)[0][0]
    written, stats = [], {'cut': 0}
    if args.mobile and rings > MOBILE_RINGS:
        stem, ext = os.path.splitext(args.out)
        for b in (4, 5, 6, 7):
            if b not in sosa:
                continue
            path = f'{stem}-{b - 3}{ext or ".svg"}'
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(render(tree, sosa, new, label, rings, args.theme, dumped, True, b, stats, args.names_from, states=states, mark=mark))
            written.append(path)
    else:
        with open(args.out, 'w', encoding='utf-8') as fh:
            fh.write(render(tree, sosa, new, label, min(rings, MOBILE_RINGS) if args.mobile else rings, args.theme, dumped, args.mobile, None, stats, args.names_from, compact=args.compact, center_label=args.root_label, states=states, mark=mark))
        written.append(args.out)
    if args.png:
        if len(written) != 1:
            raise SystemExit('gwt-fan: --png needs a single output SVG, not the per-grandparent split of --mobile')
        share, colours = rasterise(written[0], args.png)
        print(f'gwt-fan: PNG {args.png}: {share * 100:.1f}% of the sampled pixels with colour, {colours} distinct colours')
    if args.table:
        with open(args.table, 'w', encoding='utf-8') as fh:
            fh.write(table(tree, sosa, new, args.names_from, mark))
    if args.tips:
        try:
            text, counts = tips_table(tree, sosa, rings, args.states, args.names_from, mark,
                                      derived if args.states_from_dump else None)
        except (OSError, SystemExit) as e:
            print(f'gwt-fan: cannot read --states: {e}', file=sys.stderr)
            return 2
        with open(args.tips, 'w', encoding='utf-8') as fh:
            fh.write(text)
        print(f'gwt-fan: --tips: {counts["ninguno"]} with no parents, {counts["falta el padre"] + counts["falta la madre"]} '
              f'with one parent missing, {counts["avisos"]} rows to review -> {args.tips}', file=sys.stderr)
    if stats['cut']:
        print(f'gwt-fan: warning: {stats["cut"]} cells were not drawn (too many); use fewer --generations', file=sys.stderr)
    print(f'gwt-fan: {len(sosa) - 1} direct ancestors, {len(new)} new, {rings} rings -> ' + ', '.join(written))
    return 0


if __name__ == '__main__':
    sys.exit(main())
