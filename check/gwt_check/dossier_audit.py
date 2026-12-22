"""Private review projection of ficha, without querying or scheduling archival work."""
from collections import Counter, defaultdict
import json
import re

from . import documents as D
from . import next_documents as N

MAX_PEOPLE = 10000
STATES = ('original_cotejado', 'indice', 'pista', 'no_verificada', 'sin_cita', 'sin_evento')


def _shape(obj, keys):
    if not isinstance(obj, dict) or set(obj) != set(keys.split()):
        raise ValueError('invalid audit data')
    return obj


def _act(obj):
    act = N.Act(**_shape(obj, 'source unit locator entry kind'))
    N._validate_act(act)
    return act


def load(path, digest, root, valid_id, *, allow_passes=False):
    text = D._unpack(D._bounded_input(path, D.MANIFEST_LIMIT), D.MANIFEST_LIMIT).decode('utf-8')
    D._check_depth(text)
    data = json.loads(text, object_pairs_hook=D._no_duplicate_keys)
    if not isinstance(data, dict):
        raise ValueError('invalid audit selection')
    external = data.pop('evidencias_por_conciliar', [])
    passes = data.pop('pase_doble', None) if allow_passes else None
    historical = data.pop('desfases_cobertura', []) if allow_passes else []
    if not isinstance(historical, list):
        raise ValueError('invalid historical coverage list')
    historical_hashes = set()
    for row in historical:
        _shape(row, 'manifiesto_sha256 volcado_historico_sha256')
        key, origin = (row[k] for k in ('manifiesto_sha256', 'volcado_historico_sha256'))
        if (not all(isinstance(v, str) and re.fullmatch(r'[0-9a-f]{64}', v) for v in (key, origin))
                or key in historical_hashes or origin == digest):
            raise ValueError('invalid historical provenance')
        historical_hashes.add(key)
    _shape(data, 'dump_sha256 raiz personas casos lecturas')
    ids, raw_cases, raw_reads = (data[k] for k in ('personas', 'casos', 'lecturas'))
    if data['dump_sha256'] != digest or data['raiz'] != root or not all(
            isinstance(arr, list) for arr in (ids, raw_cases, raw_reads)):
        raise ValueError('invalid audit selection')
    if not 1 <= len(ids) <= MAX_PEOPLE or not all(valid_id(i) for i in ids) or len(set(ids)) != len(ids):
        raise ValueError('invalid or duplicate selected person')
    selected, known, cases, reads = set(ids), {}, [], []
    for obj in raw_cases:
        values = _shape(obj, 'key subject kind disposition privacy_cleared options bridge_basis')
        key, subject, options = (values[k] for k in ('key', 'subject', 'options'))
        if (not N._valid_token(key) or key in known or not isinstance(subject, str) or subject not in selected
                or not isinstance(options, list) or type(values['privacy_cleared']) is not bool
                or values['kind'] not in N.KINDS or values['disposition'] not in ('admitted', 'hold', 'insufficient')
                or values['bridge_basis'] not in (None, 'specific_reviewed_target', 'shared_evidence_only')):
            raise ValueError('invalid audit case')
        routes = []
        for route in options:
            route = _shape(route, 'act role access')
            if route['role'] not in N.ROLES or route['access'] not in N.ACCESS:
                raise ValueError('invalid audit route')
            routes.append(N.Route(_act(route['act']), route['role'], route['access']))
        known[key] = {route.act for route in routes}
        cases.append(N.Case(**{**values, 'options': tuple(routes)}))
    seen = set()
    for obj in raw_reads:
        obj = _shape(obj, 'case act status')
        rec = N.Receipt(obj['case'], _act(obj['act']), obj['status'])
        if (not N._valid_token(rec.case) or rec.act not in known.get(rec.case, ())
                or rec.status not in N.READINGS or rec in seen):
            raise ValueError('invalid audit receipt')
        seen.add(rec)
        reads.append(rec)
    if not isinstance(external, list):
        raise ValueError('invalid evidence reconciliation list')
    external_keys = set()
    for row in external:
        _shape(row, 'clave personas motivo acta' if isinstance(row, dict) and 'acta' in row else 'clave personas motivo')
        if 'acta' in row:
            _act(row['acta'])
        key, people, reason = (row[k] for k in ('clave', 'personas', 'motivo'))
        if (not N._valid_token(key) or key in external_keys or not isinstance(people, list)
                or not all(isinstance(p, str) and p in selected for p in people) or len(set(people)) != len(people)
                or reason not in ('posterior_al_volcado', 'manifiesto_de_otro_volcado', 'sin_enlace_verificado')):
            raise ValueError('invalid pending evidence')
        external_keys.add(key)
    return ids, tuple(cases), tuple(reads), external, passes, historical_hashes


def access_conflicts(cases):
    # An access status is scoped to an exact, normalized Act, not to its question
    # or genealogical role. The current schema cannot prove a distinct access scope.
    by_act = defaultdict(lambda: (set(), set()))
    for case in cases:
        if case.disposition != 'admitted' or not case.privacy_cleared:
            continue
        for route in case.options:
            keys, states = by_act[route.act]
            keys.add(case.key)
            states.add(route.access)
    return {act for act, (keys, states) in by_act.items() if len(keys) > 1 and len(states) > 1}


def global_uncertainty(external):
    return any('acta' not in row and not row['personas'] for row in external)


def _queue(tree, root, visibility, cases, receipts, external, *, unresolved_global):
    visible, held = [], {}
    by_case = {c.key: c for c in cases}
    for c in cases:
        if visibility.get(c.subject) is None:
            held[c.key] = 'ficha_no_disponible'
        elif visibility[c.subject] not in ('raiz', 'directo'):
            held[c.key] = 'sin_alcance_directo_confirmado'
        else:
            visible.append(c)
    conflicts = access_conflicts(cases)
    if visible:
        active, deferred = N.select(tree, root, tuple(visible), receipts)
        for key, reason in deferred:
            if reason == 'no_verified_open_unread_document' and any(r.act in conflicts for r in by_case[key].options):
                reason = 'acceso_en_conflicto_entre_preguntas'
            held[key] = reason
    else:
        active = []
    # A prior read of this exact entry elsewhere is a reconciliation case, not a new opening.
    # The receipt never promotes another case to original nor turns a negative into a fact.
    visible_keys = {c.key for c in visible if c.privacy_cleared and c.disposition == 'admitted'}
    done = {r.act for r in receipts if r.case in visible_keys and r.status in ('found', 'firm_negative')}
    uncertain_acts = {_act(r['acta']) for r in external if 'acta' in r}
    uncertain_people = {p for r in external if 'acta' not in r for p in r['personas']}
    jobs = {}
    for key, act, role in sorted(active, key=lambda row: by_case[row[0]].kind != 'missing_parent'):
        if act in done:
            held[key] = 'cotejar_lectura_previa_del_mismo_asiento'
            continue
        if act in uncertain_acts or by_case[key].subject in uncertain_people or unresolved_global:
            held[key] = 'conciliar_evidencia_fuera_del_volcado'
            continue
        if act in conflicts:
            held[key] = 'acceso_en_conflicto_entre_preguntas'
            continue
        options = by_case[key].options
        route_number = next(n for n, r in enumerate(options, 1)
                            if (r.act, r.role, r.access) == (act, role, 'open_verified'))
        jobs.setdefault(act, []).append({'caso': key, 'persona': by_case[key].subject, 'opcion': route_number})
    return list(jobs.values()), [dict(caso=k, persona=by_case[k].subject, motivo=v) for k, v in sorted(held.items())]


def project(ficha, tree, cases, receipts, external, *, evidence_supplied):
    slots, owners, cards, visibility = {}, {}, [], {}
    for row in ficha['personas']:
        pid = row['id']
        exposure = row['estado'] == 'disponible'
        visibility[pid] = row['parentesco_registrado'] if exposure else None
        if not exposure:
            cards.append({'id': pid, 'estado': 'no_disponible'})
            continue
        personal, families = row['documentos'], []
        for f in row['familias']:
            fid = f['id']
            marriage = f['documentos']['matrimonio']
            if fid in slots and slots[fid] != marriage:
                raise ValueError('inconsistent registered family')
            slots[fid] = marriage
            owners.setdefault(fid, []).append(pid)
            families.append(fid)
        counts = Counter(item['estado'] for group in (*personal.values(), *(slots[f] for f in families)) for item in group)
        cards.append({'id': pid, 'estado': row['estado'], 'parentesco_registrado': visibility[pid],
                      'estados': dict(counts), 'documentos_propios': personal, 'parejas': families})
    unresolved_global = global_uncertainty(external)
    jobs, held = _queue(tree, ficha['raiz'], visibility, cases, receipts, external, unresolved_global=unresolved_global)
    overall = Counter(item['estado'] for card in cards for entries in card.get('documentos_propios', {}).values()
                      for item in entries)
    overall.update(item['estado'] for entries in slots.values() for item in entries)
    missing = sum(v is None for v in visibility.values())
    return {'schema_version': 1, 'solo_uso_privado': True, 'raiz': ficha['raiz'],
            'alcance': 'criba_de_instantanea_no_lectura_de_actas; parentesco_registrado_no_prueba_filiacion; sin_evento_no_prueba_ausencia_de_acta',
            'totales': {'seleccionadas': len(cards), 'disponibles': len(cards)-missing, 'no_disponibles': missing,
                        'fichas_con_alguna_casilla_no_cotejada': sum(any(k != 'original_cotejado' for k in c.get('estados', {})) for c in cards),
                        'estados_documentales': {k: overall[k] for k in STATES}, 'preguntas_recibidas': len(cases),
                        'preguntas_retenidas': len(held), 'preguntas_en_cola': sum(map(len, jobs)), 'asientos_en_cola': len(jobs)},
            'evidencia_exacta_aportada': evidence_supplied,
            'evidencias_por_conciliar': {'total': len(external),
                                         'fichas_afectadas': len({p for r in external for p in r['personas']}),
                                         'por_motivo': dict(Counter(r['motivo'] for r in external)),
                                         'pendientes': [{k: v for k, v in r.items() if k != 'acta'} for r in external]},
            'personas': cards, 'parejas': [{'id': f, 'fichas': owners[f], 'matrimonio': s} for f,s in slots.items()],
            'cola_no_operativa': True,
            'cola_estado': 'bloqueada_por_incertidumbre_global' if unresolved_global else 'criba_no_cotejada',
            'cola': [{'preguntas': group} for group in jobs], 'retenidas': held}
