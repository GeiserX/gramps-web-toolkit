"""Validate private local documentary references; validation never verifies a record in an archive."""
import calendar
import datetime as dt
import json
import re
import unicodedata

ORIGIN_KINDS = ('original_image', 'certified_copy', 'transcription', 'index', 'reconstruction', 'unknown')
RELATIONS = ('margin_to_act', 'marriage_file_to_entry', 'reconstruction_to_counterpart',
             'levy_to_birth_entry', 'burial_to_notarial_protocol')
LOCATOR_KINDS = ('none', 'index', 'unit', 'act')
PENDING = dict(locating='unreviewed', target_reading='unchecked', reconciliation='unchecked', request='unchecked',
               reviewed_at=None, basis_refs=[])
RESOLUTION = {
    'locating': ('unreviewed', 'insufficient', 'candidate', 'located', 'conflicting'),
    'target_reading': ('unchecked', 'index_only', 'copy_read', 'original_read', 'illegible'),
    'reconciliation': ('unchecked', 'open', 'already_cited', 'conflicting'),
    'request': ('unchecked', 'none_found', 'already_requested', 'reply_recorded'),
}
DAY = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}\Z')
ISO_DAY = re.compile(r'([0-9]{4})-([0-9]{2})-([0-9]{2})\Z')
ISO_MONTH = re.compile(r'([0-9]{4})-([0-9]{2})\Z')
ISO_YEAR = re.compile(r'[0-9]{4}\Z')
SLASH_DAY = re.compile(r'([0-9]{1,2})/([0-9]{1,2})/([0-9]{4})')
SPANISH_MONTHS = dict(enero=1, febrero=2, marzo=3, abril=4, mayo=5, junio=6, julio=7, agosto=8,
                      septiembre=9, setiembre=9, octubre=10, noviembre=11, diciembre=12)
# Scope ASCII case folding to the lookup token; keep Unicode spaces elsewhere.
SPANISH_MONTH = '(?ai:' + '|'.join(SPANISH_MONTHS) + ')'
SPANISH_DAY = re.compile(r'([0-9]{1,2})\s+de\s+(' + SPANISH_MONTH + r')\s+de\s+([0-9]{4})', re.I)
SPANISH_MONTH_YEAR = re.compile(r'(' + SPANISH_MONTH + r')\s+de\s+([0-9]{4})', re.I)
MAX_BYTES = 2_000_000


def require(condition, message):
    if not condition:
        raise ValueError(message)


def exact_fields(obj, names, label):
    require(isinstance(obj, dict) and set(obj) == set(names.split()), f'invalid {label} fields')


def unique_pairs(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, 'duplicate JSON member')
        obj[key] = value
    return obj


def load_local(path):
    with open(path, 'rb') as stream:
        data = stream.read(MAX_BYTES + 1)
    require(len(data) <= MAX_BYTES, 'reference manifest too large')
    try:
        return json.loads(data.decode('utf-8-sig'), object_pairs_hook=unique_pairs)
    except RecursionError as error:
        raise ValueError('reference manifest nested too deeply') from error


def text(value, label, limit=512, optional=False):
    if optional and value is None:
        return
    require(isinstance(value, str) and bool(value.strip()) and len(value) <= limit and not any(
        unicodedata.category(c).startswith('C') or unicodedata.category(c) in ('Zl', 'Zp') for c in value),
        f'invalid {label}')


def iso(value):
    require(isinstance(value, str) and DAY.fullmatch(value), 'expected an ISO day')
    return dt.date.fromisoformat(value)


def month_days(year, month, calendar_name):
    if month == 2:
        if calendar_name in ('julian', 'unknown'):
            # Unknown may be Julian: this is the larger of the two calendars' limits.
            return 29 if year % 4 == 0 else 28
        return 29 if calendar.isleap(year) else 28
    return calendar.monthrange(2000, month)[1]


def literal_date_parts(literal):
    """Recognize only whole exact forms. Unparsed text remains an unnormalised literal."""
    match = ISO_DAY.fullmatch(literal)
    if match:
        return tuple(map(int, match.groups()))
    match = SLASH_DAY.fullmatch(literal)
    if match:
        day, month, year = map(int, match.groups())
        return year, month, day
    match = SPANISH_DAY.fullmatch(literal)
    if match:
        day, word, year = match.groups()
        return int(year), SPANISH_MONTHS[word.lower()], int(day)
    match = ISO_MONTH.fullmatch(literal)
    if match:
        return tuple(map(int, match.groups()))
    match = SPANISH_MONTH_YEAR.fullmatch(literal)
    if match:
        return int(match[2]), SPANISH_MONTHS[match[1].lower()]
    if ISO_YEAR.fullmatch(literal):
        return (int(literal),)
    return ()


def validate_date(obj):
    exact_fields(obj, 'literal precision calendar from to basis', 'date')
    text(obj['literal'], 'date literal', optional=True)
    precision, calendar_name, basis = obj['precision'], obj['calendar'], obj['basis']
    require(precision in ('unknown', 'year', 'month', 'day', 'range') and
            calendar_name in ('gregorian', 'julian', 'unknown') and basis in ('literal', 'derived', 'unknown'),
            'invalid date interpretation')
    if precision != 'unknown':
        require(obj['literal'] is not None, 'precision needs a date literal')
    else:
        require(basis == 'unknown', 'unknown precision has no date basis')
    literal = (obj['literal'] or '').strip()
    parts = literal_date_parts(literal)
    if parts:
        require(parts[0] >= 1, 'impossible literal year')
    if len(parts) >= 2:
        require(1 <= parts[1] <= 12, 'impossible literal month')
    if len(parts) == 3:
        year, month, day = parts
        require(1 <= day <= month_days(year, month, calendar_name), 'impossible literal day')
    if obj['from'] is None and obj['to'] is None:
        return  # possible or unrecognised literal preserved without credited bounds
    require(calendar_name == 'gregorian' and precision != 'unknown' and basis != 'unknown' and literal,
            'normalized bounds need a comparable gregorian date')
    lo, hi = iso(obj['from']), iso(obj['to'])
    require(lo <= hi, 'reversed reference date')
    if len(parts) == 3:
        require(precision == 'day' and lo == hi == dt.date(*parts),
                'normalized bounds must match the literal day')
        return
    if len(parts) == 2:
        yr, mo = parts
        require(precision == 'month' and basis == 'derived' and lo == dt.date(yr, mo, 1) and
                hi == dt.date(yr, mo, month_days(yr, mo, 'gregorian')),
                'normalized bounds must match the literal month')
        return
    if len(parts) == 1:
        yr, = parts
        require(precision == 'year' and basis == 'derived' and lo == dt.date(yr, 1, 1) and hi == dt.date(yr, 12, 31),
                'normalized bounds must match the literal year')
        return
    raise ValueError('normalized bounds need an unambiguous literal date grammar')


def validate_origin(origin):
    exact_fields(origin, 'document_type locator_literal evidence_kind transmission', 'origin')
    text(origin['document_type'], 'origin document type', 80)
    text(origin['locator_literal'], 'origin locator')
    text(origin['transmission'], 'transmission id', 128, optional=True)
    require(origin['evidence_kind'] in ORIGIN_KINDS, 'invalid origin evidence')


def validate_target(target):
    exact_fields(target, 'act_kind date place_literal locator_literal locator_kind locator person_or_pair', 'target')
    text(target['act_kind'], 'target act kind', 80)
    text(target['place_literal'], 'target place', optional=True)
    text(target['locator_literal'], 'target literal locator', optional=True)
    text(target['person_or_pair'], 'target person or pair', optional=True)
    validate_date(target['date'])
    kind, locator = target['locator_kind'], target['locator']
    require(kind in LOCATOR_KINDS, 'invalid target locator kind')
    if kind == 'none':
        require(locator is None, 'unverified locator must stay literal')
        return
    exact_fields(locator, 'custodian series unit position uri', 'target locator')
    for k in ('custodian', 'series', 'unit', 'position', 'uri'):
        text(locator[k], 'target locator ' + k, optional=k not in ('custodian', 'unit') and not (k == 'position' and kind == 'act'))


def basis_refs(value):
    require(isinstance(value, list) and len(value) <= 32, 'invalid basis references')
    for ref in value:
        text(ref, 'basis reference')


def validate_resolution(resolution, target):
    exact_fields(resolution, 'locating target_reading reconciliation request reviewed_at basis_refs', 'resolution')
    for key, choices in RESOLUTION.items():
        require(resolution[key] in choices, 'invalid resolution state: ' + key)
    basis_refs(resolution['basis_refs'])
    if resolution['reviewed_at'] is not None:
        iso(resolution['reviewed_at'])
    if (resolution['locating'] in ('located', 'conflicting') or
        any(resolution[key] != 'unchecked' for key in ('target_reading', 'reconciliation', 'request'))):
        require(resolution['reviewed_at'] is not None and resolution['basis_refs'], 'review states need dated evidence')
    if resolution['locating'] == 'located':
        require(target['locator_kind'] != 'none', 'located target needs a locator')
    if resolution['target_reading'] == 'original_read':
        require(target['locator_kind'] == 'act', 'read original needs an act locator')
    if resolution['reconciliation'] == 'already_cited':
        require(target['person_or_pair'] is not None and target['locator_kind'] == 'act',
                'cited target needs an exact person or pair and act locator')


def validate_reference(row):
    exact_fields(row, 'origin pointer target resolution comparison', 'reference')
    validate_origin(row['origin'])
    pointer = row['pointer']
    exact_fields(pointer, 'relation literal reading', 'pointer')
    require(pointer['relation'] in RELATIONS and pointer['reading'] in ('clear', 'partial', 'ambiguous'), 'invalid pointer state')
    text(pointer['literal'], 'pointer literal', 1600)
    target = row['target']
    if pointer['relation'] == 'marriage_file_to_entry' and isinstance(target, dict) and 'material' in target:
        target = target.copy()
        material = target.pop('material')
        require(material in ('certified_copy', 'register_entry'), 'invalid marriage reference material')
        if material == 'certified_copy' and isinstance(row['resolution'], dict):
            require(row['resolution'].get('target_reading') != 'original_read', 'a certified copy is not a read original')
    validate_target(target)
    validate_resolution(row['resolution'], row['target'])
    comparison = row['comparison']
    exact_fields(comparison, 'independence basis_refs', 'comparison')
    require(comparison['independence'] in ('same_transmission', 'independent', 'undetermined'), 'invalid comparison state')
    basis_refs(comparison['basis_refs'])
    require(comparison['independence'] == 'undetermined' or comparison['basis_refs'],
            'claimed independence or shared transmission needs evidence')
    return row


def validate_manifest(doc):
    exact_fields(doc, 'schema_version references', 'manifest')
    require(type(doc['schema_version']) is int and doc['schema_version'] == 1, 'expected reference schema version 1')
    require(isinstance(doc['references'], list) and len(doc['references']) <= 2000, 'invalid reference list')
    seen = set()
    for row in doc['references']:
        validate_reference(row)
        key = (row['origin']['locator_literal'], row['pointer']['relation'], row['pointer']['literal'])
        if row['pointer']['relation'] == 'marriage_file_to_entry':
            key += (row['target']['act_kind'], row['target']['locator_literal'])
        require(key not in seen, 'duplicate documentary pointer')
        seen.add(key)
    return doc
