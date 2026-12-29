#!/usr/bin/env python3
"""gwt-acts: check act cards offline before anything is written to the tree.

A reader of a register hands over one card per act (a TSV row). This checks the cards and, with a tree dump,
says whether the person is already in the tree. It reads; it never writes to a tree and never fetches anything.

  gwt-acts check CARDS.tsv [--dump dump.json] [--require-act-body]
  gwt-acts hints CARDS.tsv [--country fr|es] [--majority N]

Header (any order): card, type, given, surname, date, date_iso, republican, father, mother, state, cote, ark,
url, filiation, zoom, place, notes, cote_ink. Only the columns below are required in a card:

  state       verificado-zoom | dudoso | por-confirmar-acta
  cote ark url filiation date_iso   where the act is, what it says of the parents, the day it carries
  classe matricule_no   required when type is matricule: the conscription class and the register number;
              date_iso is then the birth date the entry gives. unit, campaigns, decorations are free text.
  cote_ink    optional: the cote written on the document itself when it differs from the catalogue's. The
              citation always keeps the catalogue cote; a drift is reported on stderr with the card id and both
              values, and it never rejects the card.
  zoom        required when state is verificado-zoom (the image or crop the identity lines were read on)
  portales    required when state is verificado-zoom: the portals where the entry was looked for, separated by
              ; or , . Two portals with the same entry are one original, so an act is not certified before
              someone has looked in the others.
  original    si (the portals hold one original), no (different acts) or unico (only one portal holds it);
              required when portales names more than one portal
  republican  when set, date_iso must be what `gwt-dates` computes for it

A card is rejected when a required column is empty, the state is unknown, "verificado-zoom" has no zoom or a
name with "(?)", a Republican date does not give date_iso, or an "acte delivre" is not dated "bef ...".
A card with parents and a state other than verificado-zoom is marked read-only: its parents are not to be written.
With --require-act-body, a verificado-zoom card must explicitly declare source_kind=act-body.

With --dump: the card is looked up in the tree (surname with spelling variants, given name, year, place) and
gets "nouveau", "already as P..." or "possible duplicate (?) P...", plus a spelling note when the surname matched
only by sound, and a CONFLICT line when the act's day differs from the tree's for the same person. A conflict
is reported, never replaced.

Output: one TSV line per card (card, verdict, detail). Exit 0 when nothing was rejected and no conflict was
found, 1 otherwise, 2 when a file cannot be read.
"""
import argparse, csv, datetime, json, os, re, sys, unicodedata

HERE = os.path.dirname(os.path.realpath(__file__))
for sibling in ('cross', 'dates'):
    sys.path.insert(0, os.path.join(HERE, '..', sibling))
import gwt_cross as cross
import gwt_dates as dates

STATES = ('verificado-zoom', 'dudoso', 'por-confirmar-acta')
REQUIRED = ('cote', 'ark', 'url', 'filiation', 'date_iso')
SAME, POSSIBLE = 10, 7
EVENTS = {'bautismo': 'Baptism', 'nacimiento': 'Birth', 'entierro': 'Burial', 'defuncion': 'Death', 'boda': 'Marriage'}
MILITARY = 'matricule'  # a conscription register entry: matched to a person, compared with no event
MILITARY_REQUIRED = ('classe', 'matricule_no')
DATE = re.compile(r'^(?:(bef|aft|abt) )?(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$')


def split_date(text):
    """(qualifier, YYYY[-MM[-DD]]) of a card date, or None when it is not a real date."""
    m = DATE.match((text or '').strip())
    if not m:
        return None
    q, y, mo, d = m.groups()
    try:
        datetime.date(int(y), int(mo or 1), int(d or 1))
    except ValueError:
        return None
    return q or '', text.strip().split(' ')[-1]


def cell(text):
    """One output cell: one line, no tab, no leading spreadsheet-formula character."""
    out = re.sub(r'\s+', ' ', str(text or '')).strip()
    return "'" + out if out[:1] in ('=', '+', '-', '@') else out


def read_cards(path):
    """Cards from a TSV. A header name reads the same in any case and with space around it: a sheet that titles
    a column `Type` is a card sheet."""
    with open(path, encoding='utf-8-sig', newline='') as fh:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
        rows = list(csv.DictReader(fh, delimiter='\t', quoting=csv.QUOTE_NONE))
    for i, r in enumerate(rows, 1):
        for k, v in list(r.items()):
            low = k.strip().lower() if k else k
            if low != k and low not in r:
                r[low] = v
        r['card'] = (r.get('card') or '').strip() or f'row{i}'
    return rows


CARD_COLUMNS = ('type', 'given', 'surname', 'date_iso', 'cote', 'ark', 'url', 'filiation', 'state')


def wrong_columns(cards):
    """The header the file has, when it shares none of the columns a card needs (a transcription sheet with its own
    column names, say); an empty string when the header is a card header or the file has no rows."""
    if not cards:
        return ''
    have = [k for k in cards[0] if k != 'card']
    return ', '.join(have) if not set(have) & set(CARD_COLUMNS) else ''


def event_type(text):
    """The Gramps event a card's type names, or None. A marriage comes under any of the names a reader uses for it."""
    kind = cross.norm(text)
    return EVENTS.get('boda' if kind in MARRIAGE_TYPES else kind)


def type_problems(get):
    out = []
    kind = cross.norm(get('type'))
    if get('type') and not event_type(get('type')) and kind != MILITARY:
        out.append('type must be one of ' + ', '.join(EVENTS) + ', ' + MILITARY)
    if kind == MILITARY:
        out += [f'missing {k} (a matricule card needs the class and the register number)' for k in MILITARY_REQUIRED if not get(k)]
    return out


def line_floor(flag):
    """The floor in pixels: the flag, else $GWT_MIN_LINE_PX, else 0 (no check)."""
    text = str(flag) if flag is not None else os.environ.get('GWT_MIN_LINE_PX', '').strip() or '0'
    if not (text.isascii() and text.isdecimal()):
        raise ValueError(f'the line height floor must be a whole number of pixels, not {text!r}')
    return int(text)


def line_problems(get, min_line_px):
    """A name or an age read on a text line lower than the floor was read at page resolution, not on the act."""
    if not min_line_px or get('state') != 'verificado-zoom':
        return []
    text = get('line_px')
    if not (text.isascii() and text.isdecimal()):
        return ['verificado-zoom needs line_px, the height in pixels of a text line in the image read (--min-line-px)']
    if int(text) < min_line_px:
        return [f'line_px {int(text)} is below --min-line-px {min_line_px}: cut the region at native size and read again']
    return []


def zoom_problems(get):
    out = []
    if get('state') == 'verificado-zoom':
        if not get('zoom'):
            out.append('verificado-zoom needs a zoom (the crop the identity lines were read on)')
        if any('?' in get(k) for k in ('given', 'surname', 'father', 'mother')):
            out.append('verificado-zoom with a name marked (?)')
    return out



def cotejo_portales(value):
    """The portals named on a card, folded to lowercase and without repeats: "FamilySearch" and " familysearch "
    are one portal, not two."""
    seen, out = set(), []
    for name in re.split(r'[;,]', value or ''):
        name = name.strip().lower()
        if name and name not in seen:
            seen.add(name)
            out.append(name)
    return out


def cotejo_problems(get):
    """A certified act says where it was looked for. Two portals holding the same entry are one original, so a card
    that names two of them has to say whether they are one original, and no card is certified before someone has
    looked in the other portals."""
    out = []
    portales = cotejo_portales(get('portales'))
    original = get('original').strip().lower()
    if get('state') == 'verificado-zoom' and not portales:
        out.append('verificado-zoom needs portales: the portals where the entry was looked for')
    if len(portales) > 1 and original not in ('si', 'no'):
        out.append(f'portales names {len(portales)} portals: say original=si (one original) or original=no '
                   f'(different acts), because two portals with the same entry are one original')
    if original and original not in ('si', 'no', 'unico'):
        out.append('original must be si, no or unico')
    return out


def source_problems(get, *, require_act_body=False):
    """Optional provenance fields cannot promote an index entry to a verified act."""
    out = []
    source = get('source_kind')
    if require_act_body and get('state') == 'verificado-zoom' and not source:
        out.append('verificado-zoom needs explicit source_kind=act-body (--require-act-body)')
    if source and source not in ('act-body', 'decennial-table', 'margin'):
        out.append('source_kind must be act-body, decennial-table or margin')
    if source in ('decennial-table', 'margin') and get('state') == 'verificado-zoom':
        out.append('verificado-zoom needs the act body, not a table or margin')
    for prefix in ('table', 'margin'):
        value = get(prefix + '_date_iso')
        if value and not split_date(value):
            out.append(prefix + '_date_iso is not a date; keep ambiguous text such as idem in notes')
    return out


def source_conflicts(card):
    """Compare independent readings, retaining both; never choose or edit an event."""
    out = []
    actual = (card.get('date_iso') or '').strip()
    name = ' '.join((card.get(k) or '').strip() for k in ('given', 'surname')).strip()
    for prefix in ('table', 'margin'):
        other_date = (card.get(prefix + '_date_iso') or '').strip()
        other_name = (card.get(prefix + '_name') or '').strip()
        if other_date and other_date != actual:
            out.append(f'CONFLICT {prefix} date: card says {actual}; {prefix} says {other_date}')
        if other_name and dates.fold(other_name) != dates.fold(name):
            out.append(f'CONFLICT {prefix} name: card says {name}; {prefix} says {other_name}')
    return out

def card_problems(card, *, require_act_body=False, min_line_px=0):
    """Why this card is rejected: a list of short messages, empty when it is fine."""
    def get(k):
        return (card.get(k) or '').strip()

    out = [f'missing {k}' for k in ('type', 'given', 'surname') + REQUIRED if not get(k)]
    if get('date_iso') and not split_date(get('date_iso')):
        out.append('date_iso is not a date: use YYYY, YYYY-MM or YYYY-MM-DD, optionally after bef, aft or abt')
    out += type_problems(get)
    if get('state') not in STATES:
        out.append(f'state must be one of {", ".join(STATES)}')
    out += zoom_problems(get)
    out += line_problems(get, min_line_px)
    out += republican_problems(get)
    out += cotejo_problems(get)
    out += source_problems(get, require_act_body=require_act_body)
    return out


def cote_drift(card):
    """The cote written on the document when it is not the catalogue's, as one message; [] when there is none.

    A reader copies what the leaf says (an ink label such as 228/46 on leaves filed under 228/45), and the
    citation must still carry the catalogue cote the archive's inventory uses. The card is not rejected: the
    drift is reported so the writer sees it and cites the right one."""
    catalogue = (card.get('cote') or '').strip()
    ink = (card.get('cote_ink') or '').strip()
    if not ink or not catalogue or dates.fold(ink) == dates.fold(catalogue):
        return []
    return [f'cote-ink {ink} differs from cote {catalogue}: the citation keeps the catalogue cote']


def date_drift(card):
    """The opening date of an act (margin, heading or index) when it is not the date of its body; [] otherwise.

    An act opened in one month can be written in another and indexed under either. The card's date_iso is what the
    body says; opening_date is kept only to find the act again. Compared at the precision both share."""
    opening, body = (split_date(card.get(k)) for k in ('opening_date', 'date_iso'))
    if not (card.get('opening_date') or '').strip():
        return []
    if opening is None:
        return ['opening_date is not a date: use YYYY, YYYY-MM or YYYY-MM-DD']
    if body is None:
        return []
    size = min(len(opening[1]), len(body[1]))
    if opening[1][:size] == body[1][:size]:
        return []
    return [f'opening_date {opening[1]} differs from date_iso {body[1]}: check which one the body of the act says']


def republican_problems(get):
    out = []
    if get('republican'):
        try:
            want = dates.parse_republican(get('republican')).isoformat()
        except ValueError as e:
            return [str(e)]
        core = (split_date(get('date_iso')) or ('', ''))[1]
        if get('date_iso') and core != want:
            out.append(f'republican date gives {want}, the card says {get("date_iso")}')
    text = dates.fold(' '.join(get(k) for k in ('date', 'notes')))
    if 'delivre' in text and not get('date_iso').startswith('bef '):
        out.append('an acte delivre is a date of issue, not of the event: write date_iso as "bef YYYY-MM-DD"')
    return out


def event_date(e):
    """YYYY[-MM[-DD]] of a tree event, with a leading ? when it is not an exact Gregorian date; '' without a year."""
    d = e.get('date') or {}
    v = d.get('dateval') or []
    if len(v) < 3 or not v[2]:
        return ''
    iso = f'{v[2]:04d}' + (f'-{v[1]:02d}' if v[1] else '') + (f'-{v[0]:02d}' if v[1] and v[0] else '')
    inexact = len(v) != 4 or v[3] or any(d.get(k) for k in ('calendar', 'modifier', 'quality', 'newyear'))
    return '?' + iso if inexact else iso  # before/after/about, a span, another calendar or a doubtful date: not compared


def tree_dates(dump):
    """gramps id -> {event type: [dates as event_date gives them]} for the events that carry a year."""
    objs = dump.get('objects', dump)
    events = cross.events_by_handle(objs.get('events'))
    out = {}
    for p in objs['people']:
        for kind, e in cross.own_events(p, events):
            iso = event_date(e)
            if iso:
                out.setdefault(p.get('gramps_id'), {}).setdefault(kind, []).append(iso)
    return out


def spelled_differently(why):
    return any(k in why for k in ('apellido(fonetico)', 'apellido~', 'apellido(partes)'))


def judge(top, tied):
    """The verdict for the best matches, each judged on its own, and the notes. tied is [(person, why)]."""
    ids = ','.join(p['id'] for p, _ in tied)
    weak = [p['id'] for p, why in tied if not ('nombre completo' in why and 'ano exacto' in why)]
    verdict = f'already as {ids}' if top >= SAME and not weak else f'possible duplicate (?) {ids}'
    notes = []
    if top >= SAME and weak:
        notes.append(f'not enough to say it is the same person ({",".join(weak)}): the full given name and the exact year must both match')
    if any(spelled_differently(why) for _, why in tied):
        notes.append('spelling: the tree writes ' + '/'.join(sorted({x for p, _ in tied for x in p['surnames']})))
    return verdict, notes


def exact_years(person, by_id):
    """The person with only the birth and death years that come from exact Gregorian dates."""
    when = by_id.get(person['id'], {})
    def keep(kinds):
        return [int(d[:4]) for k in kinds for d in when.get(k, []) if not d.startswith('?')]

    return {**person, 'births': keep(('Birth', 'Baptism')), 'deaths': keep(('Death',))}


def lookup(card, people, by_id):
    """(verdict, details) for one card against the tree."""
    qual, iso = split_date(card.get('date_iso')) or ('', '')
    year = int(iso[:4]) if iso and not qual else None  # a bound is not a year to match on
    row = {'surname': cross.norm(card.get('surname')), 'given': cross.norm(card.get('given')),
           'place': cross.norm(card.get('place')), 'year': year}
    scored = [(cross.score(row, exact_years(p, by_id)), p) for p in people if row['surname']]
    top = max((s[0] for s, _ in scored), default=0)
    if top < POSSIBLE:
        return 'nouveau', []
    tied = [(p, s[1]) for s, p in scored if s[0] == top]
    verdict, notes = judge(top, tied)
    notes += conflicts(card, qual, iso, [p for p, _ in tied], by_id)
    return verdict, notes


def conflicts(card, qual, iso, tied, by_id):
    kind = event_type(card.get('type'))
    if not kind or qual == 'aft' or qual == 'abt' or (not qual and len(iso) != 10):
        return []
    out = []
    for p in tied:
        for theirs in by_id.get(p['id'], {}).get(kind, []):
            if theirs.startswith('?'):
                out.append(f'not compared {p["id"]} {kind}: the tree date is not an exact Gregorian date')
                continue
            n = min(len(theirs), len(iso))  # a vaguer tree date that holds the day is no conflict
            if (qual == 'bef' and theirs[:n] > iso[:n]) or (not qual and theirs[:n] != iso[:n]):
                what = 'the act says at most' if qual else 'the act says'
                out.append(f'CONFLICT {p["id"]} {kind}: {what} {iso}, the tree says {theirs}')
    return out


def check(cards, dump=None, *, require_act_body=False, min_line_px=0):
    """A list of (card id, verdict, detail, failed)."""
    people = cross.tree_people(dump) if dump else []
    by_id = tree_dates(dump) if dump else {}
    results = []
    for card in cards:
        problems = card_problems(card, require_act_body=require_act_body, min_line_px=min_line_px)
        if problems:
            results.append((card['card'], 'rejected', '; '.join(problems), True))
            continue
        verdict, notes = lookup(card, people, by_id) if dump else ('ok', [])
        notes += source_conflicts(card)
        if (card.get('father') or card.get('mother')) and (card.get('state') or '').strip() != 'verificado-zoom':
            notes.append('read-only: the parents are not to be written (not verificado-zoom)')
        results.append((card['card'], verdict, '; '.join(notes), any(n.startswith('CONFLICT') for n in notes)))
    return results


FRAGMENT_KEY = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}')
FRAGMENT_SCOPE = ('book', 'edition', 'section')
FRAGMENT_EDGES = ('tail-open', 'tail-closed', 'head-continuation', 'new-act', 'unknown')


def _fragment(row):
    if not isinstance(row, dict) or any(not isinstance(row.get(key), str) or not FRAGMENT_KEY.fullmatch(row[key])
                                       for key in (*FRAGMENT_SCOPE, 'evidence', 'source_key')):
        raise ValueError('expected opaque fragment identifiers')
    if (type(row.get('image')) is not int or row['image'] < 1 or row.get('side') not in ('left', 'right', 'single')
            or row.get('edge') not in FRAGMENT_EDGES or type(row.get('original_image')) is not bool):
        raise ValueError('expected positive image, side, edge and original-image flag')
    return row


def _next_fragment(tail, head, layout):
    a, b = tail['image'], head['image']
    sides = tail['side'], head['side']
    if layout == 'spread':
        return (a == b and sides == ('left', 'right')) or (b == a + 1 and sides == ('right', 'left'))
    return layout == 'single' and b == a + 1 and sides == ('single', 'single')


def continuation(raw):
    if not isinstance(raw, dict) or type(raw.get('schema_version')) is not int or raw['schema_version'] != 1:
        raise ValueError('expected continuation schema_version 1')
    if raw.get('layout') not in ('spread', 'single', 'unknown') or type(raw.get('continuity_verified')) is not bool:
        raise ValueError('expected known layout status and a continuity attestation')
    tail, head = _fragment(raw.get('tail')), _fragment(raw.get('head'))
    apart = dict(schema_version=1, status='keep-separate', scope='reading packet only; no merged text or confirmed act')
    if (not raw['continuity_verified'] or any(tail[key] != head[key] for key in FRAGMENT_SCOPE)
            or tail['evidence'] != head['evidence'] or tail['source_key'] == head['source_key']
            or not tail['original_image'] or not head['original_image']
            or tail['edge'] != 'tail-open' or head['edge'] != 'head-continuation'
            or not _next_fragment(tail, head, raw['layout'])):
        return apart
    return dict(apart, status='review-together', fragments=[{key: row[key] for key in ('image', 'side', 'source_key')}
                                                            for row in (tail, head)])


def _continuation_json(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate continuation JSON key')
        obj[key] = value
    return obj


def _continuation_main(argv):
    ap = argparse.ArgumentParser(prog='gwt-acts continuation', description='Prepare a two-fragment reading packet.')
    ap.add_argument('manifest', metavar='JSON')
    args = ap.parse_args(argv)
    try:
        with open(args.manifest, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            report = continuation(json.load(fh, object_pairs_hook=_continuation_json))
    except (OSError, ValueError) as exc:
        print(f'gwt-acts continuation: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False))
    return 0


NOTICE_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}')
NOTICE_DAY = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}')
NOTICE_SCOPE = ('periodical', 'series', 'edition', 'issue', 'publication_day', 'page', 'notice')


def _erratum_locator(row):
    if (not isinstance(row, dict) or any(not isinstance(row.get(k), str) or not NOTICE_ID.fullmatch(row[k])
                                        for k in ('periodical', 'series', 'edition', 'issue', 'notice'))
            or type(row.get('page')) is not int or row['page'] < 1
            or not isinstance(row.get('publication_day'), str) or not NOTICE_DAY.fullmatch(row['publication_day'])):
        raise ValueError('expected an exact issue date, edition, page and opaque notice locator')
    datetime.date.fromisoformat(row['publication_day'])
    return tuple(row[k] for k in NOTICE_SCOPE)


def erratum(raw):
    if not isinstance(raw, dict) or type(raw.get('schema_version')) is not int or raw['schema_version'] != 1:
        raise ValueError('expected erratum schema_version 1')
    notice = _erratum_locator(raw.get('notice'))
    rows = raw.get('corrections')
    if not isinstance(rows, list) or len(rows) > 10000:
        raise ValueError('expected correction rows')
    known, matches = {}, set()
    for row in rows:
        if not isinstance(row, dict) or type(row.get('reference_verified')) is not bool or type(row.get('correction_verified')) is not bool:
            raise ValueError('expected explicit reference and correction verification flags')
        location = _erratum_locator(row.get('location'))
        printed = _erratum_locator(row.get('printed_reference'))
        checked = (printed, row['reference_verified'], row['correction_verified'])
        if location in known and known[location] != checked:
            raise ValueError('conflicting claims for one correction location')
        known[location] = checked
        if (printed != notice or not row['reference_verified'] or not row['correction_verified']
                or location[:3] != notice[:3] or location[4] <= notice[4]):
            continue
        matches.add(location)
    status = 'insufficient' if not matches else 'review-erratum' if len(matches) == 1 else 'review-multiple'
    return dict(schema_version=1, status=status, notice=dict(zip(NOTICE_SCOPE, notice)),
                corrections=[dict(zip(NOTICE_SCOPE, row)) for row in sorted(matches)],
                scope='cross-reference only; no corrected fact adopted')


def _erratum_json(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate erratum JSON key')
        obj[key] = value
    return obj


def _erratum_main(argv):
    ap = argparse.ArgumentParser(prog='gwt-acts erratum', description='Compare an exact printed erratum reference.')
    ap.add_argument('manifest', metavar='JSON')
    args = ap.parse_args(argv)
    try:
        with open(args.manifest, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            report = erratum(json.load(fh, object_pairs_hook=_erratum_json))
    except (OSError, ValueError) as exc:
        print(f'gwt-acts erratum: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False))
    return 0


CURATOR_WORDS = ('curateur', 'curatrice', 'curatelle', 'tuteur', 'tutrice', 'tutelle', 'curador', 'curadora',
                 'curatela', 'tutor', 'tutela')
KINSHIP_WORDS = ('cousin', 'cousine', 'oncle', 'tante', 'neveu', 'niece', 'frere', 'soeur', 'beau-frere',
                 'tio', 'tia', 'sobrino', 'sobrina', 'hermano', 'hermana', 'primo', 'prima', 'abuelo', 'abuela',
                 'ayeul', 'grand-pere', 'grand-mere', 'pere', 'mere', 'beau-pere', 'belle-mere')
# a whole word only: 'tio' sits inside 'portion' and 'pere' inside 'compere', and a false kinship would be a wrong claim
KINSHIP = re.compile(r'(?<![^\W_])(?:' + '|'.join(KINSHIP_WORDS) + r')(?![^\W_])')
MARRIAGE_PARTY = (('de la future', 'de la futura', 'de la novia', 'de la esposa', "de l'epouse", 'de l epouse'),
                  ('du futur', 'del novio', 'del esposo', "de l'epoux", 'de l epoux'))
MARRIAGE_TYPES = ('boda', 'bodas', 'mariage', 'marriage', 'matrimonio', 'casamiento')
MAJORITY = {'fr': 25, 'es': 25}   # Francia, antiguo regimen, y Espana: 25 anos; en Espana ademas curador ad litem
MARRIAGE_AGE = 12                  # edad minima legal para casarse en las dos epocas; por debajo no se busca


def _folded(text):
    """The text in lower case and without accents, so a word is found however it was typed."""
    flat = unicodedata.normalize('NFKD', str(text or '')).lower()
    return ''.join(c for c in flat if not unicodedata.combining(c))


def _card_text(card):
    """The free text of a card, folded, where the words of the act are looked for."""
    return _folded(' '.join(str(card.get(k) or '') for k in ('notes', 'text', 'detail', 'filiation')))


def curator_mentions(card):
    """Every place the act names a curator or a guardian, as (position, word): a marriage can name two, one for each
    person being married, and saying how many there are is part of the lead."""
    text = _card_text(card)
    found = []
    for word in CURATOR_WORDS:
        at = text.find(word)
        while at >= 0:
            found.append((at, word))
            at = text.find(word, at + len(word))
    return sorted(found)


def curator_words(card):
    """The curator or guardian words a card carries, in the order they appear in its text: the sign that the person
    in the act may have been a minor, which is a lead and never a fact."""
    seen = []
    for _, word in curator_mentions(card):
        if word not in seen:
            seen.append(word)
    return seen


def kinship_words(card):
    """The kinship words the act itself uses. When one is there the lead is already answered: the act says how the
    curator is related, and a reader needs no second search for it."""
    text = _card_text(card)
    found = []
    for match in KINSHIP.finditer(text):
        if match.group(0) not in found:
            found.append(match.group(0))
    return found


def marriage_parties(card):
    """Whose curator the act says it is, as the parties it names: 'la futura', 'el novio', both, or none."""
    text = _card_text(card)
    out = []
    for side, names in zip(('la futura', 'el novio'), MARRIAGE_PARTY):
        if any(name in text for name in names):
            out.append(side)
    return out


def hints(card, majority=25, country='fr'):
    """Automatic leads from a marriage card: what to look for next, never a fact and never a link. Each row is
    (card, person, date, lead, why). A card with no curator word gives no leads: without that sign the person may
    simply have been of age, and the leads would send a reader after nothing."""
    words = curator_words(card)
    if not words:
        return []
    who = ' '.join(x for x in (card.get('given'), card.get('surname')) if x) or '-'
    when = card.get('date_iso') or card.get('date') or '-'
    mentions = len(curator_mentions(card))
    parties = marriage_parties(card)
    named = ', '.join(words)
    if mentions > 1:
        named = f'{mentions} curadores o tutores ({named})'
        if parties:
            named += ', uno de ellos de ' + ' y otro de '.join(parties)
    out = [(card.get('card') or '-', who, when, 'menor-con-curador',
            'el acta nombra ' + named + ': la persona puede ser menor de edad, no se afirma')]
    year = None
    iso = str(card.get('date_iso') or '')
    if len(iso) >= 4 and iso[:4].isdigit():
        year = int(iso[:4])
    if year:
        out.append((card.get('card') or '-', who, when, 'ventana-bautismo',
                    f'entre {year - majority} y {year - MARRIAGE_AGE}: mayoria de edad {majority} anos ({country}) '
                    f'y casamiento desde los {MARRIAGE_AGE}'))
    out += [(card.get('card') or '-', who, when, 'entierro-padre-madre',
             'probable, no seguro: puede estar emancipado, asi que la ausencia de entierro no prueba nada'),
            (card.get('card') or '-', who, when, 'acta-tutela-curatela',
             'busca el acto de tutela o curatela: suele nombrar al tutor y decir por que'),
            (card.get('card') or '-', who, when, 'contrato-matrimonial',
             'busca el contrato matrimonial ante notario del mismo ano o del anterior'),
            (card.get('card') or '-', who, when, 'parentesco-del-curador',
             'el acta ya lo dice: ' + ', '.join(kinship_words(card)) if kinship_words(card)
             else 'nombra el parentesco del curador: si es tio o primo, el padre probablemente ha muerto')]
    return out


def _hints_main(argv):
    ap = argparse.ArgumentParser(prog='gwt-acts hints',
                                 description='automatic leads from a marriage card that names a curator or a guardian')
    ap.add_argument('cards')
    ap.add_argument('--majority', type=int, default=None,
                    help='age of majority to use (default: 25 in France and Spain)')
    ap.add_argument('--country', default='fr', choices=sorted(MAJORITY),
                    help='whose majority applies: fr or es (default fr)')
    args = ap.parse_args(argv)
    majority = args.majority if args.majority is not None else MAJORITY[args.country]
    if majority < MARRIAGE_AGE:
        print(f'gwt-acts: --majority must be {MARRIAGE_AGE} or more', file=sys.stderr)
        return 2
    try:
        cards = read_cards(args.cards)
    except (OSError, ValueError, csv.Error) as e:
        print(f'gwt-acts: cannot read the cards: {e}', file=sys.stderr)
        return 2
    rows = []
    for card in cards:
        kind = _folded(card.get('type'))
        if kind and not any(t in kind for t in MARRIAGE_TYPES):
            continue
        rows += hints(card, majority, args.country)
    print('card\tpersona\tfecha\tpista\tpor_que')
    for row in rows:
        print('\t'.join(cell(x) for x in row))
    return 0 if rows else 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ['continuation']:
        return _continuation_main(argv[1:])
    if argv[:1] == ['erratum']:
        return _erratum_main(argv[1:])
    if argv[:1] == ['hints']:
        return _hints_main(argv[1:])
    if argv[:1] == ['who']:
        import gwt_who
        return gwt_who.main(argv[1:])
    ap = argparse.ArgumentParser(prog='gwt-acts', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('check', help='check act cards, and look them up in a tree dump')
    c.add_argument('cards')
    c.add_argument('--dump', help='a gwt-check tree dump (JSON)')
    c.add_argument('--require-act-body', action='store_true',
                   help='require explicit source_kind=act-body on verificado-zoom cards')
    c.add_argument('--min-line-px', type=int, default=None,
                   help='reject verificado-zoom cards whose line_px (text line height in the image read) is lower; default $GWT_MIN_LINE_PX, else off')
    c.add_argument('--no-hints', action='store_true',
                   help='do not print the leads of a marriage that names a curator (they are printed by default)')
    c.add_argument('--country', default='fr', choices=sorted(MAJORITY),
                   help='whose age of majority the leads use: fr or es (default fr)')
    c.add_argument('--majority', type=int, default=None,
                   help='the age of majority the leads use (default: 25 in France and Spain)')
    args = ap.parse_args(argv)
    majority = args.majority if args.majority is not None else MAJORITY[args.country]
    if not args.no_hints and majority < MARRIAGE_AGE:
        print(f'gwt-acts: --majority must be {MARRIAGE_AGE} or more', file=sys.stderr)
        return 2
    try:
        cards = read_cards(args.cards)
        if wrong_columns(cards):
            print(f'gwt-acts: {args.cards} has none of the card columns (it has: {wrong_columns(cards)}). A card needs '
                  + ', '.join(CARD_COLUMNS) + '; see docs/acts.md', file=sys.stderr)
            return 2
        dump = json.load(open(args.dump, encoding='utf-8')) if args.dump else None
        floor = line_floor(args.min_line_px)
        results = check(cards, dump, require_act_body=args.require_act_body, min_line_px=floor)
    except (OSError, ValueError, KeyError, csv.Error) as e:
        print(f'gwt-acts: cannot read the cards or the dump: {e}', file=sys.stderr)
        return 2
    zoomed = sum((card.get('state') or '').strip() == 'verificado-zoom' and bool((card.get('line_px') or '').strip())
                 for card in cards)
    if not floor and zoomed:
        print(f'gwt-acts: {zoomed} card(s) record line_px but no floor is set, so it is not checked: '
              'set --min-line-px or GWT_MIN_LINE_PX', file=sys.stderr)
    print('card\tverdict\tdetail')
    for card, verdict, detail, _ in results:
        print(f'{cell(card)}\t{cell(verdict)}\t{cell(detail)}')
    for card in cards:
        for drift in cote_drift(card) + date_drift(card):
            print(f'gwt-acts: card {cell(card.get("card"))}: {drift}', file=sys.stderr)
    if not args.no_hints:
        for card in cards:
            if event_type(card.get('type')) != EVENTS['boda']:
                continue
            for row in hints(card, majority, args.country):
                print(f'gwt-acts: card {cell(card.get("card"))}: pista {row[3]}: {row[4]}', file=sys.stderr)
    return 1 if any(r[3] for r in results) else 0


if __name__ == '__main__':
    sys.exit(main())
