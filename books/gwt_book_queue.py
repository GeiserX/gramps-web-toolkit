"""Offline queue of images to open: for each act still missing (the JSON of `gwt report missing-acts`), which indexed
book covers its year and which image of it to open next. It reads three local files and writes nothing; it never
fetches an image and never touches the tree. The books sheet is the user's own: book, place, first_year,
last_year, total (tab-separated, with a header) and, optionally, kind: indice, transcripcion or imagen (the default).
A name index or a transcription is listed before the images of the same person: look up the name first, open an image
only when the index does not answer."""
import argparse, collections
import datetime
import json
import os
import re
import sys
import unicodedata
import gwt_books as B
def _stale_line():
    # the same warning the `gwt` command gives: a copy nobody pulled must say so before it hands out a queue
    try:
        from gwt_core import stalecopy
    except ImportError:
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sibling = os.path.join(here, 'core')
        if not (os.path.isdir(os.path.join(sibling, 'gwt_core')) and sibling not in sys.path):
            return ''
        sys.path.insert(0, sibling)
        try:
            from gwt_core import stalecopy
        except ImportError:
            return ''
    try:
        return stalecopy.line(__file__)
    except Exception:
        return ''


def _usage():
    # the notes live in gwt_core, which is not installed: from a checkout the folders are on the path, or the
    # tool runs from its own folder, so look for the sibling core before giving up
    try:
        from gwt_core import usage
        return usage
    except ImportError:
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sibling = os.path.join(here, 'core')
        if os.path.isdir(os.path.join(sibling, 'gwt_core')) and sibling not in sys.path:
            sys.path.insert(0, sibling)
            try:
                from gwt_core import usage
                return usage
            except ImportError:
                pass
        return None


usage = _usage()

COLUMNS = ('book', 'place', 'first_year', 'last_year', 'total', 'kind', 'tipo', 'url', 'copia_de', 'describes')
KINDS = {'': 'image', 'imagen': 'image', 'image': 'image', 'indice': 'index', 'index': 'index',
         'transcripcion': 'transcription', 'transcription': 'transcription'}
KIND_ORDER = {'index': 0, 'transcription': 1, 'image': 2}
ACT_BY_REGISTER = {
    'baptisms': 'birth', 'births': 'birth', 'bautismos': 'birth', 'nacimientos': 'birth',
    'deaths': 'death', 'burials': 'death', 'defunciones': 'death', 'entierros': 'death',
    'marriages': 'marriage', 'matrimonios': 'marriage',
}
SPAN = 5
ORDER = {'link-unproven': 0, 'dead-end': 1, 'other-act': 2}


def fold(text):
    text = unicodedata.normalize('NFD', (text or '').casefold())
    return ' '.join(''.join(c for c in text if not unicodedata.combining(c)).split())


def read_books(path):
    """The sheet's rows as dicts, by the header's column names: a column the header does not name is ignored
    (an old sheet's 6th column of notes is not a kind) and without a kind column every book is an image.
    A row with a non-numeric year or total is refused with its line number."""
    out = []
    with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        lines = fh.read().splitlines()
    header = [fold(c).replace(' ', '_') for c in lines[0].split('\t')] if lines else []
    header = [BOOK_ALIASES.get(c, c) for c in header]  # a lane's own names for the same columns
    pos = {name: header.index(name) for name in COLUMNS if name in header}
    for n, line in enumerate(lines[1:], 2):
        if not line.strip():
            continue
        cells = line.split('\t')
        row = {name: '' for name in COLUMNS}
        row.update({name: cells[i] for name, i in pos.items() if i < len(cells)})
        try:
            row.update(first_year=int(row['first_year']), last_year=int(row['last_year']),
                       total=int(row['total'] or 0))
        except ValueError:
            raise SystemExit(f'{path} line {n}: first_year, last_year and total must be whole numbers') from None
        if row['first_year'] > row['last_year']:
            # a backwards span never covers a year, so the book would silently match nothing
            raise SystemExit(f'{path} line {n}: first_year must not be after last_year')
        kind = KINDS.get(fold(row['kind']))
        if kind is None:
            raise SystemExit(f'{path} line {n}: kind must be indice, transcripcion or imagen')
        row['kind'] = kind
        out.append(row)
    return out


FILAS = ('persona', 'sosa', 'generacion', 'acta', 'parroquia', 'años', 'coleccion', 'visor')
FILA_ALIASES = {'nombre': 'persona', 'persona': 'persona', 'sosa': 'sosa', 'gen': 'generacion',
                'generacion': 'generacion', 'acta': 'acta', 'parroquia': 'parroquia', 'anios': 'años',
                'años': 'años', 'cote': 'coleccion', 'coleccion': 'coleccion', 'ark_vista1': 'visor',
                # the window of years as the lanes name it
                'tramo': 'años', 'anos': 'años', 'periodo': 'años', 'year_range': 'años',
                'ark': 'visor', 'visor': 'visor',
                # the columns a reading lane already writes: the person is a couple, or one of its two sides
                'persona_o_pareja': 'persona', 'pareja': 'persona', 'esposo': 'persona', 'esposa': 'persona',
                'marido': 'persona', 'mujer': 'persona'}

# The books sheet's own names first, then what a lane writes for the same thing
BOOK_ALIASES = {'volumen': 'book', 'libro': 'book', 'tomo': 'book', 'parroquia': 'place', 'lugar': 'place',
                'desde': 'first_year', 'hasta': 'last_year', 'from': 'first_year', 'to': 'last_year'}


# The columns that name the person itself, and the ones that name one side of a couple: an explicit name wins, and
# two sides with no name column is a file that does not say who it is about.
NAME_COLUMNS = ('nombre', 'persona', 'persona_o_pareja', 'pareja')
SPOUSE_COLUMNS = ('esposo', 'esposa', 'marido', 'mujer')


def read_filas(path):
    """A list of folios already prepared to be opened: one row per person and vue, with its ark. Column names
    are accepted in Spanish and in English (`nombre`, `sosa`, `gen`, `acta`, `parroquia`, `anios`, `cote`,
    `ark_vista1`); a column it does not recognise is ignored. It returns the rows and how many come with no ark."""
    with open(path, encoding='utf-8-sig', newline='') as fh:
        head = [h.strip().lower() for h in fh.readline().rstrip('\n').split('\t')]
        pos = {FILA_ALIASES[h]: i for i, h in enumerate(head) if h in FILA_ALIASES and FILA_ALIASES[h] != 'persona'}
        named = [i for i, h in enumerate(head) if h in NAME_COLUMNS]
        sides = [i for i, h in enumerate(head) if h in SPOUSE_COLUMNS]
        if named:  # the person itself wins over one side of the couple, whatever the order of the columns
            pos['persona'] = named[0]
        elif len(sides) == 1:
            pos['persona'] = sides[0]
        elif len(sides) > 1:
            raise SystemExit(f'{path}: {", ".join(head[i] for i in sides)} name two sides of a couple and there is '
                             'no name column: give the person in one column (nombre, persona or persona_o_pareja)')
        if 'persona' not in pos:
            raise SystemExit(f'{path}: want a header with a name column (nombre, persona, persona_o_pareja, '
                             'esposo or esposa)')
        rows, sin_ark = [], 0
        for line in fh:
            if not line.strip():
                continue
            cells = line.rstrip('\n').split('\t')
            row = {name: (cells[pos[name]].strip() if name in pos and pos[name] < len(cells) else '')
                   for name in FILAS}
            if not row['visor']:
                sin_ark += 1
            rows.append(row)
        return rows, sin_ark
def book_view_offsets(path):
    """The number to add to a portal's view to reach the sheet's image number, per book, from the sheet's `book` and
    `view_offset` columns: a portal that counts views from zero needs 1. A sheet without the column changes nothing,
    which is right only while the round and the sheet number views the same way."""
    if not path:
        return {}
    try:
        with open(path, encoding='utf-8-sig') as fh:
            head = [h.strip().lower() for h in fh.readline().rstrip('\n').split('\t')]
            if 'book' not in head or 'view_offset' not in head:
                return {}
            ib, io = head.index('book'), head.index('view_offset')
            out = {}
            for line in fh:
                cells = line.rstrip('\n').split('\t')
                if len(cells) <= max(ib, io):
                    continue
                book, offset = cells[ib].strip(), cells[io].strip()
                if book and offset:
                    try:
                        out[book] = int(offset)
                    except ValueError:
                        print(f'gwt-book-queue: {book}: view_offset {offset!r} is not a number, so no offset is '
                              'applied for that book', file=sys.stderr)
                        continue
            return out
    except OSError:
        return {}


def book_arks(path):
    """The ark of each book, from the catalogue sheet (`book` and `ark`): with it, the folio row carries the
    viewer address ready and the reader opens from there without copying the ark by hand. With no such column
    there is no address."""
    if not path:
        return {}
    try:
        with open(path, encoding='utf-8-sig') as fh:
            head = [h.strip().lower() for h in fh.readline().rstrip('\n').split('\t')]
            if 'book' not in head or 'ark' not in head:
                return {}
            ib, ia = head.index('book'), head.index('ark')
            out = {}
            for line in fh:
                cells = line.rstrip('\n').split('\t')
                if len(cells) <= max(ib, ia):
                    continue
                book, ark = cells[ib].strip(), cells[ia].strip()
                if book and ark:
                    out[book] = ark
            return out
    except OSError:
        return {}


def viewer_link(ark, image):
    """The viewer address for one ark and one image; the viewer counts from zero, so image 66 is ?i=65.
    It is the same one `gwt-film fsview` builds, so the two say the same thing."""
    if not ark or not isinstance(image, int):
        return '-'
    return f'https://www.familysearch.org/ark:/61903/{ark}?i={image - 1}'


def book_copies(path):
    """The books the sheet declares a copy of another (`book` and `copia_de`): the same original in two portals
    or two catalogues. With no such column nothing changes and the queue offers what it always offers."""
    if not path:
        return {}
    try:
        with open(path, encoding='utf-8-sig') as fh:
            head = [h.strip().lower() for h in fh.readline().rstrip('\n').split('\t')]
            if 'book' not in head or 'copia_de' not in head:
                return {}
            ib, ic = head.index('book'), head.index('copia_de')
            out = {}
            for line in fh:
                cells = line.rstrip('\n').split('\t')
                if len(cells) <= max(ib, ic):
                    continue
                book, orig = cells[ib].strip(), cells[ic].strip()
                if book and orig and book != orig:
                    out[book] = orig
            return out
    except OSError:
        return {}


def read_years(log, name):
    """The years the log's own readings of one book show."""
    return sorted({day.year for _, day, _ in B.landmarks(log, name)})


def mark_coverage(books, log):
    """A book whose own readings fall outside the span its sheet row declares: those years are then not a limit,
    because the images say otherwise (an item declared 1743-1746 whose image 290 shows 1750 is not only 1743-1746),
    and the book is named so a person can fix the sheet."""
    for book in books:
        years = read_years(log, book['book'])
        book['read_years'] = years
        book['unreliable'] = bool(years) and (years[0] < book['first_year'] or years[-1] > book['last_year'])
    return [book for book in books if book['unreliable']]


def covers(book, year, span=SPAN):
    first, last = book['first_year'], book['last_year']
    if book.get('unreliable'):
        # a reading contradicts the declared span, so neither side is dropped: the union of the two decides, and the
        # years the sheet declares that nothing contradicts keep their rows
        first, last = min(first, book['read_years'][0]), max(last, book['read_years'][-1])
    return first - span <= year <= last + span


def same_place(book, place):
    """True when either side names no place, or the two names match without accents and case."""
    return not book['place'] or not place or fold(book['place']) == fold(place)


def place_verdict(book_place, person_place, book_country='', person_country=''):
    """Whether a book may be queued for a person by place alone: `accept`, `reject` or `quarantine`, and the reason.

    A folio is worth opening only when the book is of the person's own parish, so an unknown place on the book's side
    is not a match: it goes to quarantine, held with its reason instead of dropped. A book of another commune, or of
    another country when both sides name one, is rejected. With no parish on the person's side there is nothing to
    compare, so the book is accepted here and `--exigir-parroquia` is what decides; `same_place` stays the older,
    permissive test for the listings that predate this guard."""
    if not fold(person_place):
        return 'accept', 'parish-unknown'
    if not fold(book_place):
        return 'quarantine', 'book-place-unresolved'
    if fold(book_place) != fold(person_place):
        return 'reject', 'place-mismatch'
    if fold(book_country) and fold(person_country) and fold(book_country) != fold(person_country):
        return 'reject', 'country-mismatch'
    return 'accept', 'ok'


# A year taken from an act of the person itself is a date; any other comes from a relative's act, so it is a guess
# and the window it opens is a conjecture.
ACT_RULES = ('baptism', 'age-in-act', 'burial')
# What would fix an estimated year, in the words of the rule that guessed it.
RULE_TEXT = {'baptism': 'own baptism act', 'age-in-act': 'the age written in an act', 'siblings': 'dated siblings',
             'marriage-25': 'earliest own marriage', 'child-25': 'earliest child baptism',
             'parents-30': 'parents birth years', 'padrino': 'a godparent alive', 'event-25': 'first own event'}


def provenance(rule):
    """Where the year of a row comes from: `acta` when the person's own act gives it, `estimada` otherwise."""
    if not rule:
        return '-'
    return 'acta' if rule in ACT_RULES else 'estimada'


def applicable_missing(book, row):
    """An untyped or mixed book stays as orientation; match a single declared register kind when known."""
    act = ACT_BY_REGISTER.get(fold(book.get('tipo')))
    return [kind for kind in row['missing'] if act is None or kind == act]


def candidates(books, row):
    year, place = row['hint']['year'], row['hint']['place']
    return [b for b in books if covers(b, year) and same_place(b, place) and applicable_missing(b, row)]


def guarded_candidates(books, row):
    """The candidates a reader may open: the same filter, with a book of unknown place left out when the person
    brings a parish (see `place_verdict`). The book of another commune was already left out by `same_place`."""
    year, place = row['hint']['year'], row['hint']['place']
    return [b for b in books if covers(b, year) and applicable_missing(b, row)
            and place_verdict(b['place'], place)[0] == 'accept']


def next_image(log, book, year):
    marks = B.landmarks(log, book['book'])
    target = datetime.date(year, 1, 1)
    image, why = B.suggest(marks, target, book['total'] or None)
    return image, why


def drop_copies(candidates, copies):
    """The books the sheet declares a copy of another that also serves that person: opening both is opening
    the same original twice. The original stays; the copy is offered only when the original does not serve."""
    served = {b['book'] for b in candidates}
    kept = [b for b in candidates if copies.get(b['book']) not in served]
    return kept, len(candidates) - len(kept)


def queue_rows(missing, books, log, copies=None):
    """One row per (missing person, covering book); people with no year hint come back separately."""
    copies = copies or {}
    mark_coverage(books, log)
    rows, no_year, seen = [], [], set()
    for person in sorted(missing.get('people', []), key=lambda p: p.get('slot', 0)):
        if person['person'] in seen:
            continue
        seen.add(person['person'])
        year = person['hint']['year']
        if not year:
            no_year.append(person['person'])
            continue
        chosen, _ = drop_copies(candidates(books, person), copies)
        for book in chosen:
            image, why = folio_target(log, book, year)
            rows.append(dict(kind=book['kind'], person=person['person'], generation=person['generation'], missing='+'.join(applicable_missing(book, person)),
                             priority=person['priority'], year=year, book=book['book'], image=image, why=why,
                             fecha=provenance(person['hint'].get('rule')),
                             porque=RULE_TEXT.get(person['hint'].get('rule'), '-'),
                             lugar=person['hint'].get('place') or ''))
    return rows, no_year


def year_window(text):
    """The window of years a reading lane writes in its own column: `1710-1715`, `1710`, `c. 1710`, `1710/15`.
    The first year is where the book is looked up and the last one only says how wide the window is, so a row with
    no four-digit year is a row with no window and is not guessed."""
    years = [int(y) for y in re.findall(r'\b(1[5-9]\d\d|20\d\d)\b', text or '')]
    if not years:
        return None
    return years[0], years[-1]


def rows_from_filas(filas, books, log, copies=None):
    """The folios to open for a reading lane's own table. The lane brings the person, the parish and the window of
    years; the sheet says which book covers that window in that parish; the log says where the reading of that book
    stopped. A row with no window, and a window no book covers, come back apart and are named, never queued blind."""
    copies = copies or {}
    mark_coverage(books, log)
    rows, no_year, no_book, no_parish = [], [], [], []
    for fila in filas:
        window = year_window(fila.get('años') or '')
        if not window:
            no_year.append(fila['persona'])
            continue
        year, place = window[0], fila.get('parroquia') or ''
        if not place.strip():  # sin parroquia no hay libro que elegir, y adivinarlo abre el libro de otro
            no_parish.append(fila['persona'])
            continue
        chosen, _ = drop_copies([b for b in books if covers(b, year)
                                 and place_verdict(b['place'], place)[0] == 'accept'], copies)
        if not chosen:
            no_book.append((fila['persona'], year, place))
            continue
        for book in chosen:
            image, why = folio_target(log, book, year)
            rows.append(dict(kind=book['kind'], person=fila['persona'],
                             generation=fila.get('generacion') or None,
                             missing=fila.get('acta') or '-', priority=0, year=year, book=book['book'],
                             image=image, why=why, fecha=provenance(''),
                             porque="la ventana del carril (%s)" % (fila.get('años') or ''), lugar=place))
    return rows, no_year, no_book, no_parish


def folio_rows(rows):
    """The same queue seen as the folios to open: one row per book and image, with the people it serves, so an
    image three people need is opened once. An index or a transcription has no image, so its rows fold into one
    row per book: every name to look up there, in the same order. The order of `rows` is kept, so a folio comes
    where its first person came."""
    out, seen = [], {}
    for r in rows:
        key = (r['book'], r['image'] if r['kind'] == 'image' else None)
        folio = seen.get(key)
        if folio is None:
            folio = seen[key] = dict(book=r['book'], image=r['image'], kind=r['kind'], why=r['why'],
                                     people=[], missing=[], years=[], generations={}, fechas=[], porques=[])
            out.append(folio)
        if r['person'] not in folio['people']:
            folio['people'].append(r['person'])
        folio['generations'].setdefault(r['person'], r.get('generation'))
        for act in r['missing'].split('+'):
            if act and act not in folio['missing']:
                folio['missing'].append(act)
        if r['year'] not in folio['years']:
            folio['years'].append(r['year'])
        fecha = r.get('fecha') or '-'
        if fecha not in folio['fechas']:
            folio['fechas'].append(fecha)
        porque = r.get('porque') or '-'
        if porque not in folio['porques']:
            folio['porques'].append(porque)
    for folio in out:
        folio['generacion'] = ','.join(generation_label(folio['generations'].get(p)) for p in folio['people'])
        folio['people'] = ','.join(folio['people'])
        folio['missing'] = '+'.join(folio['missing'])
        folio['years'] = ','.join(str(year) for year in folio['years'])
        folio['fecha'] = ','.join(folio['fechas']) or '-'
        folio['porque'] = ','.join(folio['porques']) or '-'
    return out


READY = ('persona', 'acta', 'parroquia', 'años', 'fecha', 'porque', 'coleccion', 'vista', 'visor',
         'ultima_vista', 'fiable', 'generacion', 'retomar')


def generation_label(value):
    """A person's generation as the queue says it: a number, or a dash when it brings none. It goes in the
    same row as the folio so whoever opens it knows which generation each person it serves belongs to."""
    return '-' if value in (None, '') else str(value)


def last_views(log):
    """(book -> the last image read in it) from the log: where the reader before this one stopped in that book, so a
    folio list also carries the handoff and nobody reopens the tail of a book someone already walked."""
    out = {}
    for r in log:
        try:
            image = int(r['image'])
        except (KeyError, TypeError, ValueError):
            continue
        book = r.get('book')
        if book and image > out.get(book, 0):
            out[book] = image
    return out


STOPPED = 'parada:'


def stopped_views(log):
    """(book -> (vue, note)) of the readings that were left stopped: a note that starts with `parada:` says
    that vue is where reading stopped. The next reader is given that same vue back, not the next one blindly."""
    out, seen = {}, {}
    for r in log:
        try:
            image = int(r['image'])
        except (KeyError, TypeError, ValueError):
            continue
        book = r.get('book')
        if not book:
            continue
        if image >= seen.get(book, 0):
            seen[book] = image
            note = (r.get('note') or '').strip()
            if note.casefold().startswith(STOPPED):
                out[book] = (image, note)
            else:
                out.pop(book, None)
    return out


def last_notes(log):
    """(book -> what whoever left the last vue of that book noted) from the log: the handover travels with the
    folio, so the next reader knows what was left to do there without opening the handover page."""
    out, seen = {}, {}
    for r in log:
        try:
            image = int(r['image'])
        except (KeyError, TypeError, ValueError):
            continue
        book = r.get('book')
        if not book:
            continue
        if image >= seen.get(book, 0):
            # manda la vista mas avanzada: si esa no dejo nota, una nota vieja no es el relevo
            seen[book] = image
            note = (r.get('note') or '').strip()
            if note and note != '-':
                out[book] = note
            else:
                out.pop(book, None)
    return out


def pending_folios(views, last, resume=None):
    """(the folios still to be opened, how many are already read). A folio with an image that does not go past
    the last vue read in that book was already opened by someone: repeating it is lost work and noise in the
    next reader's list."""
    resume = resume or {}
    kept, skipped = [], 0
    for folio in views:
        image, book_last = folio.get('image'), last.get(folio.get('book'))
        if isinstance(image, int) and image == resume.get(folio.get('book')):
            kept.append(folio)  # la vista donde se paro la lectura vuelve a la lista: se retoma, no se salta
            continue
        if isinstance(image, int) and isinstance(book_last, int) and image <= book_last:
            skipped += 1
            continue
        kept.append(folio)
    return kept, skipped


def per_person(ready):
    """One line per person: the first folio of the ready list that serves each one."""
    out = {}
    for row in ready:
        for person in row['persona'].split(','):
            out.setdefault(person, row)
    return [(person, row) for person, row in out.items()]


NO_RELAY = 'sin relevo: el libro tiene vistas leidas y ninguna nota de donde retomar'


def relay_gate(ready, last=None, notes=None):
    """Split the ready folios by whether the route left a relay. A book with views already read in the log and no
    note saying where the reading stopped is held in `sin_relevo` with its reason, instead of handing the next reader
    a folio with nothing to resume from; a book with no views read yet is a fresh route and keeps going. `last` maps
    a book to its last read view and `notes` to the note that says how to resume, as `last_views` and `last_notes`
    return them; a dash means there is none."""
    last, notes = last or {}, notes or {}
    siguen, sin_relevo = [], []
    for row in ready:
        book = row.get('libro')
        read = str(last.get(book) or '-') != '-'
        relay = str(notes.get(book) or '-') != '-'
        if read and not relay:
            sin_relevo.append(dict(row, motivo=NO_RELAY))
        else:
            siguen.append(row)
    return siguen, sin_relevo
ADMITTED_REVIEWS = ('same-leaf-reviewed', 'other-exemplar-reviewed')


def read_marks(reviewed, units=None, offsets=None):
    """The views a reviewed round already has, by `(unit, view)`: `leida` when a review admitted that leaf as the
    same original (or as another exemplar of it), `posible-duplicado` when a review left it open as a possible
    duplicate. The round is the one `gwt-round-reconcile` reads: `readings[].manifestation` carries the physical
    coordinates (`unit`, `view`) and `reviews[]` decides. Nothing is inferred: a reading without a decision, or a
    decision of another kind, marks nothing.

    A portal may renumber a view: the FamilySearch viewer counts from zero, so the sheet image 66 is `?i=65` and that
    portal's offset is 1. `offsets` carries that number per book, added to the round's view to reach the sheet image;
    without it a round and a sheet that number differently match nothing in silence. `units`, when given, is the set
    of books the sheet knows: a round naming a unit the sheet does not have stops the run instead of dropping every
    mark without a word."""
    if not isinstance(reviewed, dict):
        raise ValueError('the reviewed round must be a JSON object')
    readings = reviewed.get('readings') or []
    reviews = reviewed.get('reviews') or []
    where, unknown = {}, {}
    for reading in readings:
        if not isinstance(reading, dict):
            continue
        man = reading.get('manifestation') or {}
        key, unit, view = reading.get('key'), man.get('unit'), man.get('view')
        if key is None or unit is None or view is None:
            continue
        if units is not None and str(unit) not in units:
            unknown[key] = str(unit)  # solo para cuando una revision apunte a esa lectura
            continue
        if offsets:
            try:
                view = int(view) + int(offsets.get(str(unit), 0))
            except (TypeError, ValueError):
                raise ValueError(f'the reviewed round gives view {str(view)!r} for {str(unit)!r}: it is not an image '
                                 'number, so the portal offset cannot be applied')
        where[key] = (str(unit), str(view))
    marks = {}
    for review in reviews:
        if not isinstance(review, dict):
            continue
        spot = where.get(review.get('reading'))
        if spot is None:
            if review.get('reading') in unknown:
                raise ValueError(f"the reviewed round decides on {unknown[review['reading']]!r}, which is not a book "
                                 'of the books sheet: its marks would match no folio, so nothing is applied')
            continue
        status = review.get('status')
        if status in ADMITTED_REVIEWS:
            marks[spot] = 'leida'
        elif status == 'possible-duplicate' and marks.get(spot) != 'leida':
            marks[spot] = 'posible-duplicado'
    return marks


def apply_marks(ready, marks):
    """Split the ready folios by what the reviewed round already knows: `leidas` (already admitted, not handed out
    again), `dudosas` (handed out, flagged as a possible duplicate) and `siguen` (nothing known). The mark travels in
    the row as `revisado`, so the reader sees why a folio is repeated."""
    siguen, leidas, dudosas = [], [], []
    for row in ready:
        spot = (str(row.get('libro') or ''), str(row.get('vista') if row.get('vista') is not None else ''))
        mark = marks.get(spot)
        if mark == 'leida':
            leidas.append(row)
        elif mark == 'posible-duplicado':
            dudosas.append(dict(row, revisado='posible-duplicado'))
        else:
            siguen.append(row)
    return siguen, leidas, dudosas


def ready_rows(rows, books, last=None, solo_pendientes=False, notes=None, resume=None, arks=None):
    """The folios as the six things a reader needs to open one: who it serves, which act, the parish, the years,
    the collection and the view. The next view to open comes first inside each book, and the books keep the order
    the queue gave them. `books` is the sheet, by book label, for the parish and the collection."""
    by_book = {b['book']: b for b in books}
    last = last or {}
    views = folio_rows(rows)
    if solo_pendientes:
        views, _ = pending_folios(views, last, resume)
    order = []
    for folio in views:
        if folio['book'] not in order:
            order.append(folio['book'])
    views.sort(key=lambda f: (order.index(f['book']), f['image'] if isinstance(f['image'], int) else 0))
    out = []
    for folio in views:
        book = by_book.get(folio['book']) or {}
        collection = folio['book'] + (f" ({book['url']})" if book.get('url') else '')
        if book.get('describes'):
            collection += f" [indice de {book['describes']}]"
        out.append({'libro': folio['book'], 'persona': folio['people'], 'acta': folio['missing'] or '-',
                    'parroquia': book.get('place') or '-', 'años': folio['years'] or '-',
                    'fecha': folio.get('fecha') or '-',
                    'porque': folio.get('porque') or '-',
                    'coleccion': collection,
                    'vista': folio['image'] if folio['image'] is not None else '-',
                    'visor': viewer_link((arks or {}).get(folio['book']), folio['image']),
                    'ultima_vista': last.get(folio['book'], '-'),
                    'fiable': 'no' if book.get('unreliable') else 'si',
                    'generacion': folio.get('generacion') or '-',
                    'retomar': (notes or {}).get(folio['book'], '-') or '-'})
    return out


def read_portadas(path):
    """({book: portada}, {book: [missing field]}) from the `gwt-sweep` state: what the title page itself says
    (place, from, to, who read it). A book with no record at all is in neither map; a record missing its place or a
    year is in the second one, because a title page half read is not a book without a title page."""
    with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        state = json.load(fh)
    if not isinstance(state, dict):
        raise ValueError('the state is not an object')
    out, incomplete = {}, {}
    for name, book in (state.get('books') or {}).items():
        portada = (book or {}).get('portada')
        if not isinstance(portada, dict):
            continue
        missing = [k for k in ('place', 'from', 'to') if not portada.get(k)]
        if missing:
            incomplete[name] = missing
        else:
            out[name] = portada
    return out, incomplete


def apply_portadas(books, portadas, exigir=False, incompletas=None):
    """(kept books, books with no title page, books whose sheet years the title page contradicts). A book with a
    title page takes the parish and the years the page itself says: the label on the catalogue card is not the
    book. With `exigir`, a book with no title page recorded is left out, because its years are the label's."""
    incompletas = incompletas or {}
    kept, sin, contradicen = [], [], []
    for book in books:
        portada = portadas.get(book['book'])
        if not portada and book['book'] in incompletas:
            # a title page half read is not a book without one: it is counted on its own, and `exigir` holds it
            if not exigir:
                kept.append(book)
            continue
        if not portada:
            sin.append(book)
            if not exigir:
                kept.append(book)
            continue
        years = (int(portada['from']), int(portada['to']))
        if years != (book['first_year'], book['last_year']):
            contradicen.append((book['book'], '%s-%s' % (book['first_year'], book['last_year']),
                                '%s-%s' % years))
        kept.append(dict(book, place=portada['place'], first_year=years[0], last_year=years[1],
                         portada=portada))
    return kept, sin, contradicen


def folio_target(log, book, year):
    """The view to open for a book and a year, and why: an index or a transcription is searched by name, so it has
    no image to open."""
    if book['kind'] == 'image':
        return next_image(log, book, year)
    return None, 'search the name here first'


def ready_from_rows(rows, books, log, arks=None, desde_ultima=False, exigir_relevo=False):
    """The `--ready` list for a set of queue rows, with the relay of a stopped route: the view where the reading
    stopped is opened again instead of skipped. Shared by `--ready` and `--desde-filas`, so both hand out the same
    folio for the same rows."""
    last = last_views(log)
    stopped = stopped_views(log)
    resume = {book: view for book, (view, _note) in stopped.items()}
    for row in rows:  # la vista donde se paro la lectura se retoma, no se salta a la siguiente
        if row['book'] in resume:
            row['image'] = resume[row['book']]
            row['why'] = 'se retoma: ' + stopped[row['book']][1]
    _, skipped = pending_folios(folio_rows(rows), last, resume)
    ready = ready_rows(rows, books, last, solo_pendientes=not desde_ultima, notes=last_notes(log), resume=resume,
                       arks=arks)
    if exigir_relevo is True:
        ready, sin_relevo = relay_gate(ready, last, last_notes(log))
        if sin_relevo:
            print(f'gwt-book-queue: {len(sin_relevo)} folio(s) held back, {NO_RELAY}', file=sys.stderr)
    if skipped and not desde_ultima:
        print(f'gwt-book-queue: {skipped} folio(s) already read stay out of the list; --desde-ultima shows them',
              file=sys.stderr)
    return ready


def apply_limit(ready, limite):
    """The next N folios. A limit below 1 is an input error and returns None."""
    if isinstance(limite, int):
        if limite < 1:
            print('gwt-book-queue: --limite has to be 1 or more', file=sys.stderr)
            return None
        ready = ready[:limite]
    return ready


def run_desde_filas(args):
    """`--desde-filas`: the folios to open, built from a reading lane's own table plus the books sheet, without the
    JSON of `gwt report missing-acts`. The lane brings the person, the parish and the window of years; the sheet says
    which book covers them; the log says where the reading stopped, so the folio to open is the next one and a route
    that stopped is resumed instead of reopened. `--ready` keeps its output and its inputs unchanged."""
    if not isinstance(getattr(args, 'books', None), str):
        print('gwt-book-queue: --desde-filas needs --books: the lane brings the parish and the window of years, and '
              'the sheet says which book covers them', file=sys.stderr)
        return 2
    refused = [flag for flag in ('json', 'por_persona', 'queue_jsonl', 'revisado')
               if getattr(args, flag, False) is True or isinstance(getattr(args, flag, None), str)]
    if refused:
        names = ', '.join('--' + flag.replace('_', '-') for flag in refused)
        print(f'gwt-book-queue: {names} do not apply with --desde-filas: it prints the ready list from a lane table '
              'and the books sheet, so ask for --json, --por-persona, --queue-jsonl or --revisado with --ready',
              file=sys.stderr)
        return 2
    filas, sin_ark = read_filas(args.filas)
    books = read_books(args.books)
    books, code = books_with_portadas(books, args)
    if code is not None:
        return code
    log = B.read_log(args.log or 'libros.tsv')
    rows, no_year, no_book, no_parish = rows_from_filas(filas, books, log, book_copies(args.books))
    ready = ready_from_rows(rows, books, log, arks=book_arks(args.books),
                            desde_ultima=getattr(args, 'desde_ultima', False) is True,
                            exigir_relevo=getattr(args, 'exigir_relevo', False))
    ready = apply_limit(ready, getattr(args, 'limite', None))
    if ready is None:
        return 2
    if sin_ark:
        print(f'gwt-book-queue: {sin_ark} row(s) of the lane bring no ark: the view comes from the book and the log, '
              'not from the row', file=sys.stderr)
    if no_year:
        print(f'gwt-book-queue: {len(no_year)} row(s) with no window of years, left out: '
              f'{", ".join(no_year[:5])}', file=sys.stderr)
    if no_parish:
        print(f'gwt-book-queue: {len(no_parish)} row(s) with no parish, left out: the parish is what picks the book, '
              f'and a row without one would open another parish\'s book: {", ".join(no_parish[:5])}', file=sys.stderr)
    if no_book:
        for name, year, place in no_book[:5]:
            print(f'gwt-book-queue: no book covers {year} in {place or "(no parish)"}: {name} stays out',
                  file=sys.stderr)
        if len(no_book) > 5:
            print(f'gwt-book-queue: {len(no_book) - 5} more row(s) with no book in the sheet', file=sys.stderr)
    print('\t'.join(READY))
    for row in ready:
        print('\t'.join(str(row.get(k, '-')) for k in READY))
    return 0


def books_with_portadas(books, args):
    """The sheet's books with the parish and the years their title page itself says, and the notes the run has
    to make about them: a page that contradicts the sheet wins, and a book with no page keeps the label's
    years unless `--exigir-portada` holds it back. Returns (books, exit code or None)."""
    exigir_portada = getattr(args, 'exigir_portada', False) is True
    portadas_path = getattr(args, 'portadas', None)
    if exigir_portada and not isinstance(portadas_path, str):
        print('gwt-book-queue: --exigir-portada needs --portadas STATE: the title page record lives in the gwt-sweep '
              'state', file=sys.stderr)
        return books, 2
    if isinstance(portadas_path, str):
        try:
            portadas, incompletas = read_portadas(portadas_path)
        except OSError as exc:
            print(f'gwt-book-queue: {exc}', file=sys.stderr)
            return books, 2
        except ValueError as exc:
            print(f'gwt-book-queue: {portadas_path}: {exc}', file=sys.stderr)
            return books, 2
        if incompletas:
            names = ', '.join('%s (no %s)' % (b, '/'.join(m)) for b, m in list(incompletas.items())[:5])
            left_out = 'left out of the queue; ' if exigir_portada else ''
            print(f'gwt-book-queue: {len(incompletas)} book(s) with a title page recorded but incomplete: {names}. '
                  f'{left_out}Read it again and record it: gwt-sweep portada --book BOOK --place PARISH --from YEAR '
                  f'--to YEAR', file=sys.stderr)
        books, sin_portada, contradicen = apply_portadas(books, portadas, exigir_portada, incompletas)
        if contradicen:
            book, sheet_years, page_years = contradicen[0]
            print(f'gwt-book-queue: {len(contradicen)} book(s) whose sheet years the title page contradicts: '
                  f'{book} sheet {sheet_years} page {page_years}; the page wins', file=sys.stderr)
        if sin_portada:
            names = ', '.join(b['book'] for b in sin_portada[:5])
            if exigir_portada:
                print(f'gwt-book-queue: {len(sin_portada)} book(s) left out, no title page recorded: {names}. Read '
                      f'it and record it first: gwt-sweep portada --book BOOK --place PARISH --from YEAR --to YEAR',
                      file=sys.stderr)
            else:
                print(f'gwt-book-queue: {len(sin_portada)} book(s) with no title page recorded ({names}): their '
                      f'years are the catalogue label\'s', file=sys.stderr)
    return books, None


def run(args):
    warning = _stale_line()
    if warning:
        print(warning, file=sys.stderr)
    if getattr(args, 'desde_filas', False) is True:
        if isinstance(getattr(args, 'filas', None), str):
            return run_desde_filas(args)
        print('gwt-book-queue: --desde-filas needs --filas FILE: the lane table is what says who and which parish',
              file=sys.stderr)
        return 2
    if isinstance(getattr(args, 'filas', None), str):
        filas, sin_ark = read_filas(args.filas)
        if args.json:
            print(json.dumps(dict(rows=filas, without_view=sin_ark), ensure_ascii=False, indent=2))
            return 0
        print('\t'.join(FILAS))
        for row in filas:
            print('\t'.join(row[name] or '-' for name in FILAS))
        if sin_ark:
            print(f'gwt-book-queue: {sin_ark} row(s) without an ark: they cannot be opened as they are. Give the '
                  'image to open in a column of its own (ark, ark_vista1 or visor); an ark written inside a note is '
                  'not read', file=sys.stderr)
        return 0
    if not args.missing or not args.books:
        raise SystemExit('gwt-book-queue: want --missing and --books, or --filas')
    with open(args.missing, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        missing = json.load(fh)
    books = read_books(args.books)
    books, code = books_with_portadas(books, args)
    if code is not None:
        return code
    log = B.read_log(args.log or 'libros.tsv')
    rows, no_year = queue_rows(missing, books, log, book_copies(args.books))
    repeated = sorted(pid for pid, n in collections.Counter(
        person.get('person') for person in missing.get('people', []) if person.get('person')).items() if n > 1)
    if repeated:
        print(f'gwt-book-queue: {len(repeated)} id(s) repeated in the list: the first row of each is kept '
              f'({", ".join(repeated[:5])})', file=sys.stderr)
    if getattr(args, 'exigir_lugar', False):
        by_book = {b['book']: b for b in books}
        kept, quarantine, rejected = [], [], []
        for row in rows:
            book = by_book.get(row['book']) or {}
            verdict, reason = place_verdict(book.get('place') or '', row.get('lugar') or '',
                                            book.get('country') or '', row.get('country') or '')
            if verdict == 'accept':
                kept.append(row)
            elif verdict == 'quarantine':
                quarantine.append((row, reason))
            else:
                rejected.append((row, reason))
        rows = kept
        if quarantine:
            print(f'gwt-book-queue: {len(quarantine)} row(s) in quarantine, book with no place: '
                  f'{quarantine[0][1]}', file=sys.stderr)
        if rejected:
            print(f'gwt-book-queue: {len(rejected)} row(s) rejected, book of another place: '
                  f'{rejected[0][1]}', file=sys.stderr)
    if getattr(args, 'exigir_parroquia', False):
        con = [r for r in rows if r.get('lugar')]
        sin = {r['person'] for r in rows if not r.get('lugar')}
        rows = con
        if sin:
            print(f'gwt-book-queue: {len(sin)} person(s) without a parish left out of the queue; '
                  f'--exigir-parroquia leaves them out on purpose', file=sys.stderr)
    unreliable = [b for b in books if b.get('unreliable')]
    rows.sort(key=lambda r: (ORDER.get(r['priority'], 9), r['generation'], r['person'], KIND_ORDER[r['kind']], r['book']))
    folios = folio_rows(rows)
    if args.json:
        print(json.dumps(dict(rows=rows, folios=folios, people_without_year=no_year,
                              unreliable_coverage=[dict(book=b['book'], log_years=[b['read_years'][0], b['read_years'][-1]],
                                                        sheet_years=[b['first_year'], b['last_year']]) for b in unreliable]),
                         ensure_ascii=False, indent=2))
        return 0
    if args.ready:
        desde_ultima = getattr(args, 'desde_ultima', False) is True
        limite = getattr(args, 'limite', None)
        last = last_views(log)
        stopped = stopped_views(log)
        resume = {book: view for book, (view, _note) in stopped.items()}
        ready = ready_from_rows(rows, books, log, arks=book_arks(args.books), desde_ultima=desde_ultima,
                                exigir_relevo=getattr(args, 'exigir_relevo', False))
        if isinstance(getattr(args, 'revisado', None), str):
            with open(args.revisado, encoding='utf-8') as fh:  # skipcq: PTC-W6004
                try:
                    marks = read_marks(json.load(fh), units={b['book'] for b in books},
                                       offsets=book_view_offsets(args.books))
                except ValueError as exc:
                    print(f'gwt-book-queue: {exc}', file=sys.stderr)
                    return 2
            ready, leidas, dudosas = apply_marks(ready, marks)
            ready = ready + dudosas
            if leidas:
                print(f'gwt-book-queue: {len(leidas)} folio(s) already admitted in the reviewed round stay out of '
                      f'the list', file=sys.stderr)
            if dudosas:
                print(f'gwt-book-queue: {len(dudosas)} folio(s) go out flagged as a possible duplicate',
                      file=sys.stderr)
        if getattr(args, 'queue_jsonl', False) is True:
            if not args.fuente:
                print('gwt-book-queue: no --fuente: the tasks carry no source, so a lane that claims by source '
                      'will not take them', file=sys.stderr)
            for row in ready:  # una tarea por folio: la clave es libro y vista, no la persona
                book, vista = row.get('libro'), row.get('vista')
                note = (f"libro {book}, vista {vista}; ultima leida {row.get('ultima_vista')}; "
                        f"retomar: {row.get('retomar')}; visor: {row.get('visor')}")
                if row.get('revisado'):
                    note += f"; revisado={row['revisado']}"
                print(json.dumps({'person': str(row.get('persona') or '-').split(',')[0],
                                  'label': row.get('persona') or '', 'kind': 'sweep',
                                  'source': args.fuente or '', 'query': f'{book} {vista}', 'priority': 0,
                                  'note': note, 'dedupe_key': f'{book}:{vista}'}, ensure_ascii=False))
            return 0
        if getattr(args, 'por_persona', False) is True:
            acts = {}
            for r in rows:
                acts.setdefault((r['person'], r['book']), r['missing'])
            generations = {r['person']: r.get('generation') for r in rows}
            ready = [dict(row, persona=person, acta=acts.get((person, row['libro'])) or '-',
                          generacion=generation_label(generations.get(person)))
                     for person, row in per_person(ready)]
        ready = apply_limit(ready, limite)
        if ready is None:
            return 2
        header = READY + (('revisado',) if isinstance(getattr(args, 'revisado', None), str) else ())
        print('\t'.join(header))
        for row in ready:
            print('\t'.join(str(row.get(k, '-')) for k in header))
    elif args.folios:
        print('book\timage\tkind\tpeople\tmissing\tyears\twhy')
        for f in folios:
            print('\t'.join(str(f[k] if f[k] is not None else '-') for k in
                            ('book', 'image', 'kind', 'people', 'missing', 'years', 'why')))
    else:
        print('person\tgeneration\tmissing\tyear\tbook\tkind\timage\twhy')
        for r in rows:
            print('\t'.join(str(r[k] if r[k] is not None else '-') for k in
                            ('person', 'generation', 'missing', 'year', 'book', 'kind', 'image', 'why')))
    if usage is not None:
        log = B.read_log(args.log or 'libros.tsv')
        for book in unreliable:
            outside = [image for image, day, _ in B.landmarks(log, book['book'])
                       if day.year < book['first_year'] or day.year > book['last_year']]
            usage.catalogue(book['book'], f"{book['first_year']}-{book['last_year']}",
                            f"{book['read_years'][0]}-{book['read_years'][-1]}", outside, book.get('url', ''))
    for book in unreliable:
        print(f"gwt-book-queue: {book['book']}: its log shows {book['read_years'][0]}-{book['read_years'][-1]} "
              f"and the sheet says {book['first_year']}-{book['last_year']}: the sheet years are not a limit for it",
              file=sys.stderr)
    if no_year:
        print(f'# {len(no_year)} people have no year hint: {", ".join(no_year)}', file=sys.stderr)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog='gwt-book-queue', description=__doc__)
    p.add_argument('--missing', help='JSON from gwt report missing-acts (not needed with --filas)')
    p.add_argument('--books', help='TSV: book, place, first_year, last_year, total, kind (optional)')
    p.add_argument('--log', help='the gwt-books log (default ./libros.tsv)')
    p.add_argument('--json', action='store_true')
    p.add_argument('--folios', action='store_true',
                   help='one row per book and image, with the people it serves, instead of one per person')
    p.add_argument('--desde-ultima', action='store_true',
                   help='with --ready, also include the folios the log already counts as read; by default the '
                        'list is only what is still to be opened')
    p.add_argument('--limite', type=int, help='with --ready, only the first N folios still to be opened')
    p.add_argument('--exigir-parroquia', action='store_true', dest='exigir_parroquia',
                   help='leaves out the rows whose person brings no parish, and counts them on stderr')
    p.add_argument('--exigir-relevo', action='store_true', dest='exigir_relevo',
                   help='with --ready, holds back the folios of a book that has views read and no note saying where '
                        'the reading stopped: a route is resumed from its relay, not reopened from the first view')
    p.add_argument('--exigir-lugar', action='store_true', dest='exigir_lugar',
                   help='leaves out the rows whose book names no place, and the books of another place, counting '
                        'each side on stderr: a book of unknown place is quarantined, not used (see place_verdict)')
    p.add_argument('--portadas', help='the gwt-sweep state JSON: a book whose title page was read takes the parish '
                   'and the years the page itself says, not the sheet\'s')
    p.add_argument('--exigir-portada', action='store_true', dest='exigir_portada',
                   help='with --portadas, leaves out the books with no title page recorded: their years are the '
                        'catalogue label\'s, and a sweep on a label reads the wrong register')
    p.add_argument('--ready', action='store_true',
                   help='the folios as a reader opens them: persona, acta, parroquia, años, coleccion, vista, '
                        'the next view first')
    p.add_argument('--revisado', help='with --ready, the reviewed round gwt-round-reconcile reads: a folio the '
                                      'round already admitted as the same original stays out, and one left as a '
                                      'possible duplicate goes out flagged')
    p.add_argument('--queue-jsonl', action='store_true', dest='queue_jsonl',
                   help='with --ready, print the folios as JSON lines for `gwt-queue add --jsonl --dedupe`: one task '
                        'per folio, keyed by book and view, so a folio a lane is reading is not handed to another. '
                        'It prints the folios as they are and returns, so --limite and --por-persona do not apply')
    p.add_argument('--fuente', default='', help='with --queue-jsonl, the source a lane claims these folios for')
    p.add_argument('--por-persona', action='store_true', dest='por_persona',
                   help='with --ready, one line per person (their first folio to open) instead of one per folio')
    p.add_argument('--desde-filas', action='store_true', dest='desde_filas',
                   help='with --filas and --books, print the folios to open for the lane table: the book that covers '
                        'its parish and window of years, and the view the log says comes next (a route that stopped '
                        'is resumed, not reopened). It does not need the JSON of gwt report missing-acts, and it '
                        'leaves --ready as it is')
    p.add_argument('--filas', help='a list of folios already prepared (nombre, sosa, gen, acta, parroquia, anios, '
                                   'cote, ark_vista1): printed as it comes, with its ark, and the rows without one are counted')
    return run(p.parse_args(argv))


if __name__ == '__main__':
    sys.exit(main())
