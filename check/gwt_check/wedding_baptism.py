"""Cruce privado y reproducible de registros ya transcritos de boda y bautismo."""
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import re
import sys
import unicodedata

LIMIT = 512 * 1024
LOC = ('archivo', 'parroquia', 'libro', 'folio', 'asiento')
CORROBORATION = ('origen', 'padre', 'madre')
PERSON = ('nombre', *CORROBORATION)
TOKEN = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}')
VOWELS = str.maketrans('áéíóú', 'aeiou')


def _shape(row, fields):
    if type(row) is not dict or set(row) != set(fields):
        raise ValueError('estructura')
    return row


def _pairs(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('duplicado')
    return obj


def _token(value):
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise ValueError('identificador')
    return value


def _name(value):
    if value is None:
        return None
    if not isinstance(value, str) or not 0 < len(value) <= 140 or any(unicodedata.category(c)[0] == 'C' for c in value):
        raise ValueError('nombre')
    normalized = ' '.join(unicodedata.normalize('NFC', value).casefold().translate(VOWELS).split())
    if not normalized or not any(c.isalpha() for c in normalized):
        raise ValueError('nombre')
    return normalized


def _rows(value, limit):
    if type(value) is not list or len(value) > limit:
        raise ValueError('lista')
    return value


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
        raise ValueError('fecha')
    return date.fromisoformat(value)


def _key(row):
    return tuple(_token(_shape(row, LOC)[k]) for k in LOC)


def _record(row, wedding):
    fields = ('id','asiento','fecha','novio','novia') if wedding else ('id','asiento','fecha','persona')
    _shape(row, fields)
    parts = ('novio','novia') if wedding else ('persona',)
    values = {'fecha': _date(row['fecha'])}
    for part in parts:
        person = _shape(row[part], PERSON)
        for f in PERSON:
            values[part+'.'+f] = _token(person[f]) if f == 'origen' and person[f] is not None else _name(person[f])
    return _key(row['asiento']), _token(row['id']), values


def _group(rows, wedding):
    groups, used = {}, set()
    for row in _rows(rows, 1200):
        key, ref, values = _record(row, wedding)
        if ref in used:
            raise ValueError('ficha repetida')
        used.add(ref)
        refs, fields = groups.setdefault(key, ([], defaultdict(set)))
        refs.append(ref)
        for field, value in values.items():
            if value is not None:
                fields[field].add(value)
    return groups


def _ref(key, group):
    return {'asiento': dict(zip(LOC,key)), 'fichas': sorted(group[0])}


def _field(group, key):
    values = group[1].get(key, ())
    return next(iter(values)) if len(values) == 1 else None


def _collisions(group):
    return sorted(k for k, vs in group[1].items() if len(vs) > 1)


def _profile(group, part):
    values = tuple(_field(group, part+'.'+f) for f in CORROBORATION)
    return values if None not in values else None


def _has_profile(group, part, profiles):
    # A compatible value within a disputed field can still block uniqueness.
    # It cannot make this incomplete or internally conflicting row a positive hit.
    return any(all(v in group[1].get(part+'.'+f, ()) for f, v in zip(CORROBORATION, profile))
               for profile in profiles)


def _match(objective, weddings, baptisms, baptism_index, unnamed_baptisms):
    _shape(objective, ('id','adulto','conyuge','rol','nombres_bautismales_cotejados'))
    key, role = _token(objective['id']), objective['rol']
    if role not in ('novio','novia'):
        raise ValueError('rol')
    spouse = 'novia' if role == 'novio' else 'novio'
    adult_name, spouse_name = (_name(objective[f]) for f in ('adulto','conyuge'))
    aliases = {_name(v) for v in _rows(objective['nombres_bautismales_cotejados'],20)} | {adult_name}
    if None in aliases or spouse_name is None:
        raise ValueError('contrayentes')
    named_baptisms = set().union(*(baptism_index.get(alias, ()) for alias in aliases))
    profiles = {_profile(baptisms[b], 'persona') for b in named_baptisms if not _collisions(baptisms[b])}
    profiles.update(_profile(w, role) for w in weddings.values()
                    if adult_name in w[1].get(role+'.nombre', ()) and spouse_name in w[1].get(spouse+'.nombre', ())
                    and not _collisions(w))
    profiles.discard(None)
    output = []
    for wkey, wedding in weddings.items():
        names = wedding[1]
        subject_names = names.get(role+'.nombre', ())
        spouses = names.get(spouse+'.nombre', ())
        unnamed = not subject_names and spouse_name in spouses and _has_profile(wedding, role, profiles)
        if adult_name not in subject_names and not unnamed:
            continue
        row = {'boda_indice': _ref(wkey,wedding), 'bautismos': []}
        if _collisions(wedding):
            row.update(estado='caras_de_boda_en_conflicto', campos=_collisions(wedding))
        elif unnamed:
            row.update(estado='nombre_contrayente_no_transcrito',
                       campos_coinciden=['conyuge', *CORROBORATION], campos_faltan=['nombre'])
        elif spouse_name not in spouses:
            row.update(estado='conyuge_incompatible' if spouses else 'falta_conyuge')
        else:
            row['conyuge_coincide'] = True
            comparable = {f: _field(wedding,role+'.'+f) for f in CORROBORATION}
            profile = _profile(wedding, role)
            wedding_date = _field(wedding,'fecha')
            possible_unnamed = {b for b in unnamed_baptisms if profile is not None
                                and _has_profile(baptisms[b], 'persona', (profile,))
                                and any(d < wedding_date for d in baptisms[b][1]['fecha'])}
            hits = named_baptisms | possible_unnamed
            for bkey in sorted(hits):
                baptism = baptisms[bkey]
                b_row = _ref(bkey,baptism)
                conflicts = _collisions(baptism)
                if conflicts:
                    b_row.update(estado='fichas_bautismales_en_conflicto', campos=conflicts)
                elif bkey in possible_unnamed:
                    b_row.update(estado='nombre_bautismal_no_transcrito', diferencias=[],
                                 faltan=['nombre'], coinciden=list(CORROBORATION))
                else:
                    other = {k: _field(baptism,'persona.'+k) for k in comparable}
                    different = [k for k in comparable if comparable[k] is not None and other[k] is not None and comparable[k] != other[k]]
                    missing = [k for k in comparable if comparable[k] is None or other[k] is None]
                    if _field(baptism,'fecha') >= _field(wedding,'fecha'):
                        different.append('cronologia')
                    state = 'discrepancia' if different else 'faltan_datos' if missing else 'compatible_pendiente_de_original'
                    b_row.update(estado=state, diferencias=different, faltan=missing,
                                 coinciden=[k for k in comparable if k not in different and k not in missing])
                row['bautismos'].append(b_row)
            row['estado'] = 'cruce_realizado' if row['bautismos'] else 'bautismo_no_aportado'
            if not any(v is None for v in comparable.values()):
                # A local lead, not evidence of catalogue coverage or access.
                row['diana_bautismo'] = {'origen_declarado': comparable['origen'],
                                        'anterior_a': _field(wedding,'fecha').isoformat(),
                                        'requiere_localizar_fuente': True}
        output.append(row)
        if len(output) > 300 or sum(len(r['bautismos']) for r in output) > 600:
            raise ValueError('demasiadas alternativas; dividir la selección')
    close = sum(b['estado']=='compatible_pendiente_de_original' for r in output for b in r['bautismos'])
    uncertain = any(r['estado'] in ('caras_de_boda_en_conflicto','falta_conyuge','bautismo_no_aportado',
                                   'nombre_contrayente_no_transcrito')
                    or any(b['estado'] in ('faltan_datos','fichas_bautismales_en_conflicto',
                                          'nombre_bautismal_no_transcrito') for b in r['bautismos'])
                    for r in output)
    state = ('ambiguo' if close>1 or (close and uncertain) else 'candidato_pendiente_de_original' if close==1 else
             'falta_boda' if not output else 'sin_cruce_suficiente')
    return {'objetivo':key, 'estado':state, 'cruces_compatibles':close, 'bodas':output}


def cross(data):
    _shape(data, ('schema_version','objetivos','bodas','bautismos'))
    if type(data['schema_version']) is not int or data['schema_version'] != 1:
        raise ValueError('versión')
    weddings, baptisms = _group(data['bodas'], True), _group(data['bautismos'], False)
    b_idx = defaultdict(set)
    unnamed_baptisms = set()
    for key, group in baptisms.items():
        names = group[1].get('persona.nombre', ())
        if not names:
            unnamed_baptisms.add(key)
        for value in names:
            b_idx[value].add(key)
    out, seen = [], set()
    for objective in _rows(data['objetivos'],50):
        hit = _match(objective, weddings, baptisms, b_idx, unnamed_baptisms)
        if hit['objetivo'] in seen:
            raise ValueError('objetivo repetido')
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
            raise ValueError('tamaño')
        report = cross(json.loads(raw.decode('utf-8'),object_pairs_hook=_pairs))
    except (OSError, ValueError, TypeError, RecursionError):
        print('gwt-check cruza-boda-bautismo: lote privado no válido',file=sys.stderr)
        return 2
    print(json.dumps(report,ensure_ascii=False))
    return 0
