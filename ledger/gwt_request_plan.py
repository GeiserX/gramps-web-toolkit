"""Offline inventory of missing acts, possible sources and checked prior requests. Never sends anything."""
import argparse
import csv
import datetime
import io
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import gwt_mailcheck as M


ID = re.compile(r'[^\W_][\w.-]{0,127}')
ADDRESS = re.compile(r'[^\s@<>,;]+@[^\s@<>,;]+\.[^\s@<>,;]+')
COLUMNS = ('key', 'custodian', 'to', 'route', 'reference', 'reviewed_through')
REFERENCE_KINDS = ('', 'act', 'index', 'unit')
ROUTES = ('mail', 'wait', 'review', 'blocked')
KINDS = ('birth', 'death', 'marriage')
RELATIONSHIP_STATUS = 'relationship_status'
HYPOTHESIS = 'hypothesis_unconfirmed'


def positive(value):
    return type(value) is int and value > 0


def valid_id(value):
    return isinstance(value, str) and ID.fullmatch(value) is not None


def valid_message_id(value):
    return isinstance(value, str) and bool(value) and value.isprintable() and not any(c.isspace() for c in value)


def text(value):
    return value.strip() if isinstance(value, str) else ''


def input_list(obj, name):
    rows = obj.get(name)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError(f'missing or invalid {name} list in missing-acts output')
    return rows


def gap_rows(gaps):
    if not isinstance(gaps, dict) or type(gaps.get('schema_version')) is not int or gaps['schema_version'] != 1:
        raise ValueError('expected a gwt report missing-acts schema_version 1 file')
    people, couples = input_list(gaps, 'people'), input_list(gaps, 'couples')
    marked = RELATIONSHIP_STATUS in gaps
    if marked and gaps[RELATIONSHIP_STATUS] != HYPOTHESIS:
        raise ValueError('invalid inventory relationship status')
    for entries in (people, couples):
        for entry in entries:
            if ((marked and entry.get(RELATIONSHIP_STATUS) != HYPOTHESIS)
                    or (not marked and RELATIONSHIP_STATUS in entry)):
                raise ValueError('inconsistent inventory relationship status')
    rows = {}
    for person in people:
        gid, missing = person.get('person'), person.get('missing')
        if not valid_id(gid) or not isinstance(missing, list) or not missing \
                or any(kind not in KINDS[:2] for kind in missing):
            raise ValueError('invalid person or event kind in missing-acts output')
        for kind in missing:
            key = f'{kind}:{gid}'
            if key in rows:
                raise ValueError('duplicate person/act in missing-acts output')
            row = {'key': key, 'kind': kind}
            if person.get('priority') in ('link-unproven', 'dead-end', 'other-act'):
                row['priority'] = person['priority']
            if positive(person.get('generation')):
                row['generation'] = person['generation']
            rows[key] = row
    for couple in couples:
        pair, slot = couple.get('couple'), couple.get('child_slot')
        if not isinstance(pair, list) or len(pair) not in (1, 2) or not all(map(valid_id, pair)) \
                or not positive(slot) or couple.get('missing') != ['marriage']:
            raise ValueError('invalid marriage row in missing-acts output')
        complete = len(set(pair)) == 2
        key = 'marriage:' + ('+'.join(sorted(pair)) if complete else f'slot-{slot}')
        if key in rows:
            rows[key]['child_slots'] = sorted(set(rows[key]['child_slots'] + [slot]))
        else:
            rows[key] = {'key': key, 'kind': 'marriage', 'child_slots': [slot], 'complete_pair': complete}
    if marked:
        for row in rows.values():
            row[RELATIONSHIP_STATUS] = HYPOTHESIS
    return rows


def load_cases(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        data = csv.DictReader(stream, delimiter='\t', strict=True)
        fields = sorted(data.fieldnames or [])
        if fields not in (sorted(COLUMNS), sorted((*COLUMNS, 'reference_kind'))):
            raise ValueError('cases TSV needs these columns: ' + ', '.join(COLUMNS) + '; optional: reference_kind')
        rows = {}
        for row in data:
            if None in row or None in row.values():
                raise ValueError(f'malformed cases TSV at line {data.line_num}')
            key = row['key'].strip()
            case = {n: row[n].strip() for n in COLUMNS[1:]}
            case['reference_kind'] = row.get('reference_kind', '').strip()
            if case['reference_kind'] not in REFERENCE_KINDS:
                raise ValueError(f'invalid reference kind at line {data.line_num}')
            if not key or key in rows or case['route'] not in ROUTES:
                raise ValueError(f'invalid or duplicate case at line {data.line_num}')
            if case['to'] and not ADDRESS.fullmatch(case['to']):
                raise ValueError(f'invalid verified email at line {data.line_num}')
            if case['reviewed_through'] and M.parse_day(case['reviewed_through']) is None:
                raise ValueError(f'invalid review date at line {data.line_num}')
            rows[key] = case
        return rows


def history_columns(names):
    if any(not name.strip() for name in names):
        raise ValueError('blank sent-mail column')
    keys = [M.fold(name).replace(' ', '_') for name in names]
    normalized = [M.COLUMNS.get(key, key) for key in keys]
    if len(set(normalized)) != len(normalized):
        raise ValueError('ambiguous sent-mail columns')
    return normalized


def validate_table_quotes(data, delimiter):
    """Unlike csv.reader(strict=True), reject quotes inside a bare field."""
    state = 'start'
    for char in data:
        if state == 'quoted':
            if char == '"':
                state = 'closed'
        elif char == delimiter or char in '\r\n':
            state = 'start'
        elif char == '"' and state in ('start', 'closed'):
            state = 'quoted'  # initial quote, or a doubled quote inside the field
        elif char == '"' or state == 'closed':
            raise ValueError('invalid sent-mail table quoting')
        else:
            state = 'bare'
    if state == 'quoted':
        raise ValueError('unclosed sent-mail table quote')


def valid_act_topic(topic):
    if not topic.startswith('acta/'):
        return True
    kind, _, person = topic.removeprefix('acta/').partition(':')
    if kind in ('birth', 'death'):
        return valid_id(person)
    left, _, right = person.partition('+')
    return kind == 'marriage' and valid_id(left) and valid_id(right) and left < right


def table_history(data):
    header_text = data.partition('\n')[0]
    delimiter = '\t' if '\t' in header_text else ','
    validate_table_quotes(data=data, delimiter=delimiter)
    reader = csv.reader(io.StringIO(data, newline=''), delimiter=delimiter, strict=True)
    fields = history_columns(next(reader, []))
    if not {'to', 'subject', 'id', 'date'} <= set(fields):
        raise ValueError('sent-mail table needs destination, subject, message id and date columns')
    for row in reader:
        if not row:
            continue
        if len(row) != len(fields):
            raise ValueError(f'sent-mail row width differs from header at line {reader.line_num}')
        entry = dict(zip(fields, row))
        # Only visible ASCII cell padding is allowed. Never strip tabs, line
        # breaks or other control characters before validating the identifier.
        entry['id'] = entry['id'].strip(' ')
        yield entry


def json_history_object(pairs):
    keys = history_columns([key for key, _ in pairs])
    return dict(zip(keys, (value for _, value in pairs)))


def read_history(data):
    if not data.strip():
        raise ValueError('empty sent-mail file; supply a header or an explicit empty JSON list')
    head = data.lstrip()[0]
    options = {'object_pairs_hook': json_history_object}
    if head == '[':
        return json.loads(data, **options)
    if head == '{':
        try:
            return [json.loads(data, **options)]
        except json.JSONDecodeError as error:
            if error.msg != 'Extra data':
                raise
        return [json.loads(line, **options) for line in data.splitlines() if line.strip()]
    return list(table_history(data))


def load_history(paths):
    if not paths:
        return None
    history = []
    for index, path in enumerate(paths, 1):
        try:
            rows = read_history(path.read_text(encoding='utf-8-sig'))
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError('sent-mail row must be an object')
                addresses = M.addresses(row.get('to', ''))
                if not addresses or not all(map(ADDRESS.fullmatch, addresses)) or not valid_message_id(row.get('id')) \
                        or not isinstance(row.get('date'), str) or M.parse_day(row['date']) is None \
                        or ('topic' in row and not isinstance(row['topic'], str)):
                    raise ValueError('sent-mail row without a usable destination, id, date or topic')
                if not valid_act_topic(text(row.get('topic'))):
                    raise ValueError('invalid reserved act tag')
            history.extend(rows)
        except (OSError, ValueError, csv.Error):
            raise ValueError(f'unreadable or malformed sent-mail file #{index}; no plan produced') from None
    return history


def lead_kind(gap):
    if gap == 'branch-end' or gap.startswith(('birth-', 'link-')):
        return 'birth'
    if gap.startswith('death-'):
        return 'death'
    return None


def load_hints(path):
    hints = defaultdict(list)
    with path.open(encoding='utf-8') as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict) or not valid_id(row.get('person')) or not text(row.get('gap')):
                raise ValueError('expected JSONL from gwt-leads --format json')
            kind = lead_kind(row['gap'])
            if kind:
                key = f"{kind}:{row['person']}"
                also = row.get('also', [])
                if not isinstance(also, list):
                    raise ValueError('invalid catalogue alternatives')
                for hint in [row.get('where'), *also]:
                    if isinstance(hint, dict) and text(hint.get('archive')):
                        result = {n: text(hint.get(n)) for n in ('archive', 'series', 'access') if text(hint.get(n))}
                        if result not in hints[key]:
                            hints[key].append(result)
    return dict(hints)


def history_for(history):
    exact = defaultdict(set)
    for mail in history or []:
        topic = text(mail.get('topic'))
        if topic.startswith('acta/'):
            day = M.parse_day(mail['date']).isoformat()
            exact[topic.removeprefix('acta/')].add((mail['id'], day))
    return exact


def status(row, case, history, related, exact, later, as_of):
    if row.get('complete_pair') is False:
        return 'unresolved-couple'
    if exact:
        return 'already-requested'
    if later:
        return 'unverified-history'
    route = case.get('route')
    if route in ('wait', 'review', 'blocked'):
        return route
    if route != 'mail' or not (case.get('custodian') and case.get('to')):
        return 'unverified-route'
    reference_kind = case.get('reference_kind')
    if case.get('reference') and reference_kind in ('index', 'unit'):
        return reference_kind + '-only'
    if not case.get('reference') or reference_kind != 'act':
        return 'unverified-reference'
    through = M.parse_day(case.get('reviewed_through'))
    if history is None or through != as_of or any(M.parse_day(mail['date']) > through for mail in related):
        return 'unverified-history'
    return 'candidate-for-review'


def plan(gaps, cases, history, hints, as_of):
    rows = gap_rows(gaps)
    if set(cases) - set(rows):
        raise ValueError('case keys not in the current missing-acts report; review before joining')
    exact_by_key = history_for(history)
    for key, row in rows.items():
        case = cases.get(key, {})
        to = case.get('to')
        related = [mail for mail in history or [] if to and M.same_archive(to, mail['to'])]
        matches = exact_by_key.get(key, ()) if row.get('complete_pair') is not False else ()
        exact = [pair for pair in matches if pair[1] <= as_of.isoformat()]
        later = len(matches) > len(exact)
        row['status'] = status(row, case, history, related, exact, later, as_of)
        row.update({n: case[n] for n in ('custodian', 'route', 'reference', 'reference_kind', 'reviewed_through')
                    if case.get(n)})
        row['sent'] = [{'id': mid, 'date': day} for mid, day in sorted(exact, key=lambda pair: (pair[1], pair[0]))]
        row['related_count'] = len({mail['id'] for mail in related})
        if hints.get(key):
            row['catalogue_hints'] = hints[key]
    return list(rows.values())


def chile_alternative_routes():
    """Public route references, not a plan for a named case."""
    routes = [
        {
            'id': 'otro-ejemplar', 'fuente_ledger': 'registro-civil-cl-orientacion', 'respaldo_publico': 'marco_historico',
            'referencias': [
                {'tipo': 'ley_historica_articulos_2_6_12', 'url': 'https://www.bcn.cl/leychile/navegar?idNorma=266290'},
                {'tipo': 'descripcion_del_fondo_historico', 'url': 'https://www.monumentos.gob.cl/monumentos/monumentos-historicos/documentos-emitidos-entre-los-anos-1885-y-1981-contenidos-en-el'},
                {'tipo': 'orientacion_institucional', 'url': 'https://www.chileatiende.gob.cl/fichas/110439-consultas-reclamos-felicitaciones-o-sugerencias-ante-el-servicio-de-registro-civil-e-identificacion'},
            ],
            'que_aporta': 'Posible localizador de otro ejemplar de la misma inscripción. La ley de 1884 preveía tres ejemplares.',
            'comprobar_antes': ['tipo, año y circunscripción del libro', 'inscripción, no confundir con libro, folio o imagen',
                                'supervivencia del ejemplar, custodia y signatura actuales', 'consulta previa, acceso y autorización'],
            'limites': ['la distribución histórica no demuestra conservación ni custodia actuales',
                        'no asignar A/B a un tomo regido por la ley de 1884',
                        'otro ejemplar no constituye una inscripción independiente'],
        },
        {
            'id': 'primera-filiacion', 'fuente_ledger': 'registro-civil-cl-orientacion',
            'respaldo_publico': 'existencia_descrita_en_sentencia',
            'referencias': [
                {'tipo': 'sentencia_considerando_cuarto', 'url': 'https://www.pjud.cl/prensa-y-comunicaciones/getRulingNew/68909'},
                {'tipo': 'orientacion_institucional', 'url': 'https://www.chileatiende.gob.cl/fichas/110439-consultas-reclamos-felicitaciones-o-sugerencias-ante-el-servicio-de-registro-civil-e-identificacion'},
            ],
            'que_aporta': 'Si hay expediente de identificación, puede orientar hacia la inscripción de nacimiento.',
            'comprobar_antes': ['si podría existir expediente de identificación', 'quién puede pedirlo y con qué acreditación',
                                'canal, coste vigente y si es posible desde el extranjero'],
            'limites': ['la sentencia no es un formulario ni confirma elegibilidad o acceso remoto',
                        'no sustituye la inscripción literal ni prueba por sí solo parentesco',
                        'no usar Transparencia como vía alternativa para obtener el documento'],
        },
        {
            'id': 'sepultacion-sara-braun', 'fuente_ledger': 'cementerio-sara-braun-orientacion',
            'respaldo_publico': 'tramite_publicado_por_prestador',
            'referencias': [{'tipo': 'ficha_del_certificado_de_sepultacion', 'url': 'https://cementeriosarabraun.cl/certificados/'}],
            'que_aporta': 'Si corresponde al caso, documenta fecha y lugar de entierro y orienta la búsqueda de defunción.',
            'comprobar_antes': ['indicio de entierro en ese cementerio', 'identidad y requisitos de quien solicita o retira',
                                'canal permitido y si admite solicitud y entrega a distancia'],
            'limites': ['no confirma que el entierro conste', 'fecha de entierro no es fecha de defunción',
                        'no proporciona por sí solo acta de defunción ni filiación'],
        },
    ]
    for route in routes:
        route.update(estado_del_caso='no_verificado', tipo_hallazgo_ledger='texto',
                     acredita_parentesco=False, abre_tramite=False)
    return {'schema_version': 1, 'scope': 'referencias publicas; planificacion local sin envio', 'vias': routes}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ['--chile-routes']:
        if len(argv) != 1:
            print('gwt-request-plan --chile-routes: no acepta otros argumentos', file=sys.stderr)
            return 2
        print(json.dumps(chile_alternative_routes(), ensure_ascii=False, indent=2))
        return 0
    parser = argparse.ArgumentParser(description=__doc__, prog='gwt-request-plan')
    parser.epilog = '--chile-routes: lista las referencias públicas de Chile sin leer un volcado.'
    parser.add_argument('missing_acts', type=Path, help='JSON from gwt report missing-acts (keep private)')
    parser.add_argument('--leads', type=Path, help='optional catalogue hints from gwt-leads --format json')
    parser.add_argument('--cases', type=Path, help='local reviewed cases TSV; never put it in the repository')
    parser.add_argument('--sent', type=Path, action='append', help='local sent-mail export; repeat for several files')
    parser.add_argument('--as-of', default=datetime.date.today().isoformat(), help='review date; defaults to today')
    parser.add_argument('--counts-only', action='store_true', help='show status counts without individual records')
    args = parser.parse_args(argv)
    try:
        as_of = M.parse_day(args.as_of)
        if as_of is None:
            raise ValueError('invalid --as-of date')
        gaps = json.loads(args.missing_acts.read_text(encoding='utf-8'))
        cases = load_cases(args.cases) if args.cases else {}
        hints = load_hints(args.leads) if args.leads else {}
        history = load_history(args.sent)
        rows = plan(gaps, cases, history, hints, as_of)
    except OSError:
        print('gwt-request-plan: an input could not be read; no plan produced', file=sys.stderr)
        return 2
    except (ValueError, csv.Error) as error:
        print(f'gwt-request-plan: {error}', file=sys.stderr)
        return 2
    result = {'schema_version': 1, 'as_of': as_of.isoformat()}
    if RELATIONSHIP_STATUS in gaps:
        result[RELATIONSHIP_STATUS] = HYPOTHESIS
    if args.counts_only:
        result.update(total=len(rows), by_status=dict(sorted(Counter(row['status'] for row in rows).items())))
    else:
        result.update(scope='local review only; nothing sent', requests=rows)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
