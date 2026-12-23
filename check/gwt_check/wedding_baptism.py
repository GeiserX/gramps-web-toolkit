"""Cruce privado y reproducible de registros ya transcritos de boda y bautismo."""
from calendar import monthrange
from collections import defaultdict
from contextlib import contextmanager
from datetime import date
from functools import lru_cache
import json
from pathlib import Path
import re
import sys
from typing import NamedTuple
import unicodedata

from .act_duplicates import _one_edit
from .derived_dates import derived as _derived_days

LIMIT = 512 * 1024
LOC = ('archivo', 'parroquia', 'libro', 'folio', 'asiento')
CORROBORATION = ('origen', 'padre', 'madre')
PERSON = ('nombre', *CORROBORATION)
TOKEN = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}')
DAY = re.compile(r'([0-9]{4})(?:-([0-9]{2})(?:-([0-9]{2}))?)?')
DOUBT = re.compile(r'[?¿\[\]…]|\.\.')
TILDE = '\u0303'
MARRIAGE_AGE = (14, 90)  # years from baptism to wedding; outside it the row is shown, never counted
IGUAL, DUDOSO, DISTINTO, FALTA = 'igual', 'dudoso', 'distinto', 'falta'


class BatchError(ValueError):
    """Where the batch is wrong and what was expected there. Never the value: batches are private."""
    def __init__(self, reason, where=()):
        super().__init__(', '.join(where) + ': ' * bool(where) + reason)
        self.reason, self.where = reason, where


@contextmanager
def _at(step):
    try:
        yield
    except BatchError as e:
        raise BatchError(e.reason, (step, *e.where)) from None


class Name(NamedTuple):
    words: tuple   # folded; an abbreviation keeps its full stop
    doubt: bool    # the transcriber marked it with ?, [ ] or an ellipsis


class Repeated(dict):
    """A JSON object with a key written twice; _shape refuses it where it stands."""


def _shape(row, fields):
    if type(row) is Repeated:
        raise BatchError('clave JSON repetida')
    if type(row) is not dict or set(row) != set(fields):
        raise BatchError('se esperan exactamente estos campos: ' + ', '.join(fields))
    return row


def _pairs(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        return Repeated(obj)
    return obj


def _token(value):
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise BatchError('se espera una clave de 1 a 80 letras ASCII, cifras o _.:- sin espacios')
    return value


def _name(value):
    if value is None:
        return None
    if (not isinstance(value, str) or not 0 < len(value) <= 140 or not any(c.isalpha() for c in value)
            or any(unicodedata.category(c)[0] == 'C' for c in value)):
        raise BatchError('se espera null o un nombre de 1 a 140 caracteres')
    # Every accent goes except the tilde of ñ, as in cross/variantes.py: gwt_core.rules.fold would merge ñ and n.
    letters = []
    for c in unicodedata.normalize('NFKD', value.replace('ª','a.').replace('º','o.').casefold()):
        if not unicodedata.combining(c) or (c == TILDE and letters and letters[-1] == 'n'):
            letters.append(c)
    text = unicodedata.normalize('NFC', ''.join(letters))
    return Name(tuple(re.findall(r'[^\W_]+\.?', text)), bool(DOUBT.search(value)))


def _plain(value):
    return ' '.join(w.rstrip('.') for w in value.words) if isinstance(value, Name) else value


def _word(a, b):
    """The same word, an abbreviation of it, or a spelling too close to call it another word."""
    x, y = a.rstrip('.'), b.rstrip('.')
    if x == y or x.replace('ñ','n') == y.replace('ñ','n') or _one_edit(x, y):
        return True
    for short, abbreviated, full in ((x, a != x or len(x) == 1, y), (y, b != y or len(y) == 1, x)):
        rest = iter(full)
        if abbreviated and short[0] == full[0] and all(c in rest for c in short):
            return True
    return False


def _abbreviated(name):
    """An initial, or a word with a full stop. The stop after a longer last word only ends the text."""
    return len(name.words[0]) == 1 or any(w[-1] == '.' and (n < len(name.words) or len(w) <= 4)
                                          for n, w in enumerate(name.words, 1))


@lru_cache(maxsize=65536)
def _same(a, b):
    """IGUAL, DISTINTO, or DUDOSO when one text could be a shorter, abbreviated or misspelt form of the other."""
    if a.doubt or b.doubt:
        return DUDOSO
    if _plain(a) == _plain(b):
        return DUDOSO if _abbreviated(a) or _abbreviated(b) else IGUAL
    if _plain(a).replace(' ', '') == _plain(b).replace(' ', ''):
        return DUDOSO
    short, full = sorted((a.words, b.words), key=len)
    rest = iter(full)
    return DUDOSO if all(any(_word(w, v) for v in rest) for w in short) else DISTINTO


def _compare(left, right):
    """The best result over two sets of readings: in a disputed field, one compatible value is enough to compete."""
    if not left or not right:
        return FALTA
    if len(left) == len(right) == 1:
        (a,), (b,) = left, right
        return _same(a, b) if isinstance(a, Name) else IGUAL if a == b else DISTINTO
    marks = {_same(a, b) if isinstance(a, Name) else IGUAL if a == b else DISTINTO for a in left for b in right}
    return next(m for m in (IGUAL, DUDOSO, DISTINTO) if m in marks)


def _rows(value, limit):
    if type(value) is not list or len(value) > limit:
        raise BatchError(f'se espera una lista de {limit} filas como máximo')
    return value


def _date(value):
    """The first and last day a written date can mean, or None."""
    if value is None:
        return None
    try:
        days = _derived_days(value)
    except ValueError:
        raise BatchError('se espera null, una fecha AAAA, AAAA-MM, AAAA-MM-DD, AAAA/AAAA consecutivos o rep:AN[:mes[:DD]]') from None
    if days:
        return days
    m = DAY.fullmatch(value) if isinstance(value, str) else None
    try:
        y, month, day = m.groups()
        y, first, last = int(y), int(month or 1), int(month or 12)
        return (date(y, first, int(day or 1)),
                date(y, last, int(day or monthrange(y, last)[1])))
    except (AttributeError, ValueError):
        raise BatchError('se espera null, una fecha AAAA, AAAA-MM, AAAA-MM-DD, AAAA/AAAA consecutivos o rep:AN[:mes[:DD]]') from None


def _key(row, ref):
    _shape(row, LOC)
    key = []
    for k in LOC:
        with _at(k):
            key.append('' if row[k] is None and k in LOC[2:] else _token(row[k]))
    # Without the whole locator nothing says that two rows are one act, so each row stays alone.
    return (*key, '' if all(key) else ref)


def _record(row, wedding):
    fields = ('id','asiento','fecha','novio','novia') if wedding else ('id','asiento','fecha','persona')
    _shape(row if type(row) is not dict else {k: v for k, v in row.items() if k != 'depende_de'}, fields)
    parts = ('novio','novia') if wedding else ('persona',)
    with _at('id'):
        ref = _token(row['id'])
    with _at('fecha'):
        values = {'fecha': _date(row['fecha']),
                  'fecha_derivada': True if _derived_days(row['fecha']) else None}
    with _at('depende_de'):
        values['depende_de'] = _token(row['depende_de']) if row.get('depende_de') is not None else None
    for part in parts:
        with _at(part):
            person = _shape(row[part], PERSON)
            for f in PERSON:
                with _at(f):
                    values[part+'.'+f] = _token(person[f]) if f == 'origen' and person[f] is not None else _name(person[f])
    with _at('asiento'):
        return _key(row['asiento'], ref), ref, values


def _group(rows, wedding):
    groups, used = {}, set()
    for n, row in enumerate(_rows(rows, 1200), 1):
        with _at(f'fila {n}'):
            key, ref, values = _record(row, wedding)
            if ref in used:
                raise BatchError('id de ficha repetido')
        used.add(ref)
        refs, fields = groups.setdefault(key, ([], defaultdict(set)))
        refs.append(ref)
        for field, value in values.items():
            if value is not None:
                fields[field].add(value)
    return groups


def _ref(key, group):
    return {'asiento': {k: v or None for k, v in zip(LOC, key)}, 'fichas': sorted(group[0])}


def _span(group):
    """The days that every date of the act allows: (first, last), or None without a date."""
    spans = group[1].get('fecha')
    return (max(a for a, _ in spans), min(b for _, b in spans)) if spans else None


def _collisions(group):
    out = [k for k, vs in group[1].items() if k not in ('fecha','fecha_derivada','depende_de') and len({_plain(v) for v in vs}) > 1]
    span = _span(group)
    return sorted(out + ['fecha'] * bool(span and span[0] > span[1]))


def _mark(a, part_a, b, part_b, field):
    return _compare(a[1].get(part_a+'.'+field), b[1].get(part_b+'.'+field))


def _competes(a, part_a, b, part_b, near):
    """An act under another name, or none, still competes when origin and both parents agree. Parents that only
    may agree are enough when the name itself is missing or close."""
    accepted = (IGUAL, DUDOSO) if near else (IGUAL,)
    return all(_mark(a, part_a, b, part_b, f) in accepted for f in CORROBORATION)


def _near(name, names):
    return any(_same(name, n) != DISTINTO or _word(name.words[0], n.words[0]) for n in names)


def _years(a, b):
    return b.year - a.year - ((b.month, b.day) < (a.month, a.day))


def _chronology(b, w):
    """IGUAL when the baptism is earlier, at an age the dates allow; DUDOSO without a date; else the difference."""
    if b is None or w is None:
        return DUDOSO
    if b[0] >= w[1]:
        return 'cronologia'
    if _years(b[0], w[1]) < MARRIAGE_AGE[0] or _years(b[1], w[0]) > MARRIAGE_AGE[1]:
        return 'edad_inverosimil'
    return IGUAL


CANDIDATO, COMPETIR, INSUFICIENTE = 'candidato', 'competir', 'insuficiente'
# How each existing state reads as a verdict. A new state is insufficient until it is placed here.
_BAPTISM_VERDICT = {'compatible_pendiente_de_original': CANDIDATO,
                    'faltan_datos': COMPETIR, 'fichas_bautismales_en_conflicto': COMPETIR,
                    'nombre_bautismal_no_transcrito': COMPETIR, 'nombre_bautismal_dudoso': COMPETIR,
                    'discrepancia': INSUFICIENTE, 'nombre_bautismal_distinto': INSUFICIENTE}
_WEDDING_VERDICT = {'caras_de_boda_en_conflicto': COMPETIR, 'falta_conyuge': COMPETIR, 'conyuge_dudoso': COMPETIR,
                    'nombre_contrayente_no_transcrito': COMPETIR,
                    'nombre_contrayente_distinto': INSUFICIENTE, 'conyuge_incompatible': INSUFICIENTE,
                    'bautismo_no_aportado': INSUFICIENTE}


# The field a marriage state is about, for the states that name no list of their own.
_WEDDING_FIELD = {'falta_conyuge': {'faltan': ['conyuge']}, 'conyuge_dudoso': {'dudosos': ['conyuge']},
                  'conyuge_incompatible': {'diferencias': ['conyuge']},
                  'nombre_contrayente_distinto': {'diferencias': ['nombre']}}


def _verdict(base, dependent):
    """A record that depends on another act can only be held back: never promoted to candidate."""
    return COMPETIR if base == CANDIDATO and dependent else base


def _anchors(row, derived, dependent):
    out = {k: row.get(k) or [] for k in ('coinciden', 'diferencias', 'faltan', 'dudosos')}
    out['fechas_derivadas'] = derived
    out['depende_de_otra_acta'] = dependent
    return out


def _match(objective, weddings, baptisms, baptism_index, families):
    _shape(objective, ('id','adulto','conyuge','rol','nombres_bautismales_cotejados'))
    with _at('id'):
        key = _token(objective['id'])
    role = objective['rol']
    if role not in ('novio','novia'):
        raise BatchError('se espera novio o novia', ('rol',))
    spouse = 'novia' if role == 'novio' else 'novio'
    given = {}
    for f in ('adulto','conyuge'):
        with _at(f):
            given[f] = _name(objective[f])
            if given[f] is None:
                raise BatchError('hace falta un nombre')
    adult_name, spouse_name = given['adulto'], given['conyuge']
    aliases = {adult_name}
    with _at('nombres_bautismales_cotejados'):
        for v in _rows(objective['nombres_bautismales_cotejados'],20):
            aliases.add(_name(v))
        if None in aliases:
            raise BatchError('hace falta un nombre')
    named_baptisms = set().union(*(baptism_index.get(_plain(alias), ()) for alias in aliases))
    sources = [(baptisms[b], 'persona') for b in named_baptisms]
    sources += [(w, role) for w in weddings.values()
                if _compare({adult_name}, w[1].get(role+'.nombre')) == IGUAL
                and _compare({spouse_name}, w[1].get(spouse+'.nombre')) == IGUAL]
    sources = [s for s in sources if not _collisions(s[0])]
    output = []
    for wkey, wedding in weddings.items():
        names = wedding[1]
        subject = _compare({adult_name}, names.get(role+'.nombre'))
        partner = _compare({spouse_name}, names.get(spouse+'.nombre'))
        # Another name needs the spouse's; a doubtful or missing one competes even when the spouse is not named.
        accepted = (IGUAL, DUDOSO) if subject == DISTINTO else (IGUAL, DUDOSO, FALTA)
        kin = [(source, part) for source, part in sources
               if _competes(wedding, role, source, part, subject != DISTINTO)
               and (part == role or _chronology(_span(source), _span(wedding)) in (IGUAL, DUDOSO))
               ] if subject != IGUAL and partner in accepted else []
        if subject != IGUAL and not kin and (subject != DUDOSO or partner == DISTINTO):
            continue
        row = {'boda_indice': _ref(wkey,wedding), 'bautismos': []}
        if _collisions(wedding):
            row.update(estado='caras_de_boda_en_conflicto', campos=_collisions(wedding))
        elif subject == FALTA:
            agree = ['conyuge'] * (partner == IGUAL) + [
                f for f in CORROBORATION if any(_mark(wedding, role, source, part, f) == IGUAL for source, part in kin)]
            missing = ['nombre'] + ['conyuge'] * (partner == FALTA)
            row.update(estado='nombre_contrayente_no_transcrito', campos_coinciden=agree, campos_faltan=missing,
                       campos_dudosos=[f for f in ('conyuge', *CORROBORATION) if f not in agree + missing])
        elif subject != IGUAL:
            row.update(estado='nombre_contrayente_distinto')
        elif partner != IGUAL:
            row.update(estado={DISTINTO: 'conyuge_incompatible', DUDOSO: 'conyuge_dudoso', FALTA: 'falta_conyuge'}[partner])
        else:
            row['conyuge_coincide'] = True
            wedding_span = _span(wedding)
            if (wkey, role) not in families:
                families[wkey, role] = {b for b, baptism in baptisms.items()
                                        if _competes(wedding, role, baptism, 'persona', True)}
            for bkey in sorted(named_baptisms | families[wkey, role]):
                baptism = baptisms[bkey]
                marks = {f: _mark(wedding, role, baptism, 'persona', f) for f in CORROBORATION}
                b_names = baptism[1].get('persona.nombre', ())
                near = not b_names or any(_near(alias, b_names) for alias in aliases)
                if bkey not in named_baptisms and not ((near or all(m == IGUAL for m in marks.values())) and any(
                        _chronology(d, wedding_span) != 'cronologia' for d in baptism[1].get('fecha') or (None,))):
                    continue
                b_row = _ref(bkey,baptism)
                conflicts = _collisions(baptism)
                if conflicts:
                    b_row.update(estado='fichas_bautismales_en_conflicto', campos=conflicts, veredicto=COMPETIR,
                                 diferencias=conflicts)
                    b_row['anclas'] = _anchors(b_row, bool(baptism[1].get('fecha_derivada') or wedding[1].get('fecha_derivada')),
                                               bool(baptism[1].get('depende_de') or wedding[1].get('depende_de')))
                    row['bautismos'].append(b_row)
                    continue
                if bkey in named_baptisms:
                    marks['nombre'] = _compare(aliases, b_names)
                order = _chronology(_span(baptism), wedding_span)
                different = [k for k, m in marks.items() if m == DISTINTO]
                missing = [k for k, m in marks.items() if m == FALTA]
                doubtful = [k for k, m in marks.items() if m == DUDOSO]
                if order == DUDOSO:
                    missing.append('fecha')
                elif order != IGUAL:
                    different.append(order)
                state = ('discrepancia' if different else
                         ('faltan_datos' if missing or doubtful else 'compatible_pendiente_de_original')
                         if bkey in named_baptisms else
                         'nombre_bautismal_distinto' if not near else
                         'nombre_bautismal_dudoso' if b_names else 'nombre_bautismal_no_transcrito')
                if not b_names:
                    missing.append('nombre')
                b_row.update(estado=state, diferencias=different, faltan=missing, dudosos=doubtful,
                             coinciden=[k for k in CORROBORATION if marks[k] == IGUAL])
                derived = bool(baptism[1].get('fecha_derivada') or wedding[1].get('fecha_derivada'))
                dependent = bool(baptism[1].get('depende_de') or wedding[1].get('depende_de'))
                b_row.update(veredicto=_verdict(_BAPTISM_VERDICT.get(state, INSUFICIENTE), dependent),
                             anclas=_anchors(b_row, derived, dependent))
                row['bautismos'].append(b_row)
            row['estado'] = 'cruce_realizado' if row['bautismos'] else 'bautismo_no_aportado'
            if all(names.get(role+'.'+f) for f in CORROBORATION):
                # A local lead, not evidence of catalogue coverage or access.
                row['diana_bautismo'] = {'origen_declarado': next(iter(names[role+'.origen'])),
                                        'anterior_a': wedding_span and wedding_span[1].isoformat(),
                                        'requiere_localizar_fuente': True}
        if row['estado'] != 'cruce_realizado':
            row['veredicto'] = _WEDDING_VERDICT.get(row['estado'], INSUFICIENTE)
        row['anclas'] = _anchors({'coinciden': row.get('campos_coinciden'),
                                  'diferencias': row.get('campos') or _WEDDING_FIELD.get(row.get('estado'), {}).get('diferencias'),
                                  'faltan': row.get('campos_faltan') or _WEDDING_FIELD.get(row.get('estado'), {}).get('faltan'),
                                  'dudosos': row.get('campos_dudosos') or _WEDDING_FIELD.get(row.get('estado'), {}).get('dudosos')},
                                 bool(wedding[1].get('fecha_derivada')), bool(wedding[1].get('depende_de')))
        output.append(row)
        if len(output) > 300 or sum(len(r['bautismos']) for r in output) > 600:
            raise BatchError('demasiadas alternativas; divide el lote')
    close = sum(b['estado']=='compatible_pendiente_de_original' for r in output for b in r['bautismos'])
    uncertain = any(r['estado'] in ('caras_de_boda_en_conflicto','falta_conyuge','conyuge_dudoso','bautismo_no_aportado',
                                   'nombre_contrayente_no_transcrito','nombre_contrayente_distinto')
                    or any(b['estado'] in ('faltan_datos','fichas_bautismales_en_conflicto',
                                          'nombre_bautismal_no_transcrito','nombre_bautismal_dudoso') for b in r['bautismos'])
                    for r in output)
    state = ('ambiguo' if close>1 or (close and uncertain) else 'candidato_pendiente_de_original' if close==1 else
             'falta_boda' if not output else 'sin_cruce_suficiente')
    candidates = sum(b.get('veredicto') == CANDIDATO for r in output for b in r['bautismos'])
    competing = any(r.get('veredicto') == COMPETIR or any(b.get('veredicto') == COMPETIR for b in r['bautismos'])
                    for r in output)
    verdict = (CANDIDATO if state == 'candidato_pendiente_de_original' and candidates == 1 else
               COMPETIR if state in ('ambiguo', 'candidato_pendiente_de_original') or competing else INSUFICIENTE)
    anchors = {'bodas': len(output), 'bautismos_candidatos': candidates,
               'bautismos_que_compiten': sum(b.get('veredicto') == COMPETIR for r in output for b in r['bautismos']),
               'fechas_derivadas': any(r['anclas']['fechas_derivadas'] or any(
                   b['anclas']['fechas_derivadas'] for b in r['bautismos']) for r in output),
               'depende_de_otra_acta': any(r['anclas']['depende_de_otra_acta'] or any(
                   b['anclas']['depende_de_otra_acta'] for b in r['bautismos']) for r in output)}
    return {'objetivo':key, 'estado':state, 'veredicto':verdict, 'anclas':anchors, 'cruces_compatibles':close,
            'bodas':output}


def cross(data):
    _shape(data, ('schema_version','objetivos','bodas','bautismos'))
    if type(data['schema_version']) is not int or data['schema_version'] != 1:
        raise BatchError('se espera 1', ('schema_version',))
    with _at('bodas'):
        weddings = _group(data['bodas'], True)
    with _at('bautismos'):
        baptisms = _group(data['bautismos'], False)
    wedding_ids = {i for g in weddings.values() for i in g[0]}
    baptism_ids = {i for g in baptisms.values() for i in g[0]}
    for part, groups in (('bodas', weddings), ('bautismos', baptisms)):
        for group in groups.values():
            for d in group[1].get('depende_de', ()):
                if d not in wedding_ids | baptism_ids:
                    raise BatchError('depende_de no corresponde a ningún id del lote', (part, 'depende_de'))
                if d in group[0]:
                    raise BatchError('depende_de apunta al propio acta; debe ser otra', (part, 'depende_de'))
                if d in wedding_ids and d in baptism_ids:
                    raise BatchError('depende_de no es inequívoco: el id está en bodas y en bautismos',
                                     (part, 'depende_de'))
    b_idx, families = defaultdict(set), {}
    for key, group in baptisms.items():
        for value in group[1].get('persona.nombre', ()):
            b_idx[_plain(value)].add(key)
    out, seen = [], set()
    with _at('objetivos'):
        for n, objective in enumerate(_rows(data['objetivos'],50), 1):
            with _at(f'fila {n}'):
                hit = _match(objective, weddings, baptisms, b_idx, families)
                if hit['objetivo'] in seen:
                    raise BatchError('id de objetivo repetido')
            seen.add(hit['objetivo'])
            out.append(hit)
    return {'schema_version': 1, 'solo_uso_privado': True, 'requiere_cotejo_del_original': True,
            'confirma_filiacion': False, 'resultados': out}


def arguments(parser):
    parser.allow_abbrev = False
    parser.add_argument('lote', help='private JSON of transcribed marriage and baptism index entries')


def run(args):
    try:
        with Path(args.lote).open('rb') as f:
            raw = f.read(LIMIT+1)
        if len(raw) > LIMIT:
            raise BatchError(f'el fichero pasa de {LIMIT // 1024} KiB; divide el lote')
        report = cross(json.loads(raw.decode('utf-8-sig'),object_pairs_hook=_pairs))
    except OSError:
        problem = 'no se puede leer el fichero'
    except BatchError as e:
        problem = str(e)
    except UnicodeDecodeError:
        problem = 'el fichero no está en UTF-8'
    except json.JSONDecodeError as e:
        problem = f'JSON no válido en la línea {e.lineno}, columna {e.colno}'
    except (ValueError, RecursionError):
        problem = 'JSON no válido'
    else:
        problem = None
    if problem:
        print('gwt-check cruza-boda-bautismo: lote no válido: '+problem,file=sys.stderr)
        return 2
    print(json.dumps(report,ensure_ascii=False))
    return 0
