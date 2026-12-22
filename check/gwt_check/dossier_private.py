"""Count exact roster coverage without producing private dossiers; plan only countersigned cases."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import re

from . import documents as D, next_documents as N
from .dossier_audit import access_conflicts, global_uncertainty


def _utc(value):
    if not isinstance(value, str):
        raise ValueError('missing cut')
    parsed = datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    if parsed.strftime('%Y-%m-%dT%H:%M:%SZ') != value:
        raise ValueError('invalid cut')
    return parsed


def _coverage(tree, ids, root, reviewed):
    people, families, events, attached = D._catalog(tree, reviewed, True)
    root_matches = [p for p in people.values() if p['gramps_id'] == root]
    if len(root_matches) != 1:
        raise ValueError('invalid audit root')
    roster = set(ids)
    selected = {h: p for h, p in people.items() if p['gramps_id'] in roster}
    couples = {}
    held_families = 0
    for h, family in families.items():
        a, b = (family.get(k) for k in ('father_handle', 'mother_handle'))
        if not (isinstance(a, str) and isinstance(b, str) and a in selected and b in selected):
            continue
        back = [selected[p].get('family_list') for p in (a, b)]
        if a == b or not all(isinstance(refs, list) and refs.count(h) == 1 for refs in back):
            held_families += 1
            continue
        couples[h] = family
    own = [D._group(events, attached, p, D.PERSON, 'primary', reviewed, True) for p in selected.values()]
    weddings = [D._group(events, attached, f, ('matrimonio',), 'family', reviewed, True) for f in couples.values()]
    out = D._aggregate(own, weddings, {'personas_en_denominador': len(own),
                       'familias_en_denominador': len(weddings)}, False, attached, 0, 0)
    out['alcance_declarado'] = 'padron_explicito; matrimonios_de_parejas_reciprocas_con_ambos_en_padron'
    out['poblacion'].update(padron=len(ids), no_resueltas_en_el_volcado=len(ids)-len(own),
                            parejas_con_reciprocidad_indeterminada=held_families)
    return out, {p['gramps_id'] for p in selected.values()}


def _bridge_admitted(case):
    return (case.bridge_basis != 'shared_evidence_only'
            and (case.kind == 'reviewed_bridge') == (case.bridge_basis == 'specific_reviewed_target'))


def _certified(cases, receipts, eligible, visible, external, passes, historical, cut):
    if passes is None:
        if cut is not None:
            raise ValueError('missing paired review')
        return {'estado': 'no_cotejada', 'preguntas_recibidas': len(cases)}, [], []
    if not isinstance(passes, dict) or set(passes) != {'corte_utc', 'casos'} or cut != passes['corte_utc']:
        raise ValueError('cut mismatch')
    _utc(cut)
    if any(re.fullmatch(r'Q[0-9]{1,12}', c.key) is None for c in cases):
        raise ValueError('expected opaque case keys')
    if not isinstance(passes['casos'], list):
        raise ValueError('invalid certification')
    by_key, verified = {c.key: c for c in cases}, {}
    for rec in passes['casos']:
        keys = {'caso', 'coordinacion', 'custodia', 'ambito', 'opcion', 'reserva'}
        if not isinstance(rec, dict) or set(rec) not in (keys, keys | {'historial_sin_solape'}):
            raise ValueError('invalid review row')
        key, opt = rec['caso'], rec['opcion']
        if (not N._valid_token(key) or key not in by_key or key in verified
                or rec['coordinacion'] != 'vigente_admitida' or rec['custodia'] != 'cotejada'
                or rec['ambito'] not in ('directo_cotejado','vinculo_por_probar','colateral')
                or rec['reserva'] not in ('libre_cotejada','reservada','indeterminada')
                or type(opt) is not int or not 1 <= opt <= len(by_key[key].options)):
            raise ValueError('invalid reviewed case')
        scoped = rec.get('historial_sin_solape', [])
        if (not isinstance(scoped, list) or not all(isinstance(v, str) and v in historical for v in scoped)
                or len(set(scoped)) != len(scoped)):
            raise ValueError('unknown historical review')
        verified[key] = rec
    reads = defaultdict(set)
    for read in receipts:
        # Only explicitly countersigned questions provide a reusable cross-case receipt.
        review = verified.get(read.case)
        case = by_key[read.case]
        if (review and case.privacy_cleared and case.disposition == 'admitted'
                and case.options[review['opcion']-1].act == read.act):
            reads[read.act].add(read.status)
    reserved = {by_key[key].options[review['opcion']-1].act for key, review in verified.items()
                if review['reserva'] != 'libre_cotejada'}
    uncertain = {N.Act(**x['acta']) for x in external if 'acta' in x}
    people_uncertain = {p for x in external if 'acta' not in x for p in x['personas']}
    # A personal issue can hold the selected exact act across verified links,
    # but cannot spread through an alternate route or an unverified association.
    for key, review in verified.items():
        case = by_key[key]
        if (case.subject in people_uncertain and case.subject in eligible and case.subject in visible
                and case.disposition == 'admitted' and case.privacy_cleared
                and review['ambito'] == 'directo_cotejado' and _bridge_admitted(case)):
            uncertain.add(case.options[review['opcion']-1].act)
    pending_history = {key for key, review in verified.items()
                       if set(review.get('historial_sin_solape', ())) != historical}
    unresolved_global = global_uncertainty(external)
    conflicts = access_conflicts(cases)
    def rank(key):
        c = by_key[key]
        return (c.kind != 'missing_parent', key)
    jobs, held = {}, []
    for key in sorted(by_key, key=rank):
        c, review = by_key[key], verified.get(key)
        reason = None
        if review is None:
            reason = 'sin_doble_cotejo'
        elif c.disposition != 'admitted' or not c.privacy_cleared or c.subject not in eligible:
            reason = 'retencion_previa_o_ficha_indeterminada'
        elif c.subject not in visible:
            reason = 'ficha_no_disponible'
        elif review['ambito'] != 'directo_cotejado':
            reason = 'alcance_no_cotejado_como_directo'
        elif review['reserva'] != 'libre_cotejada':
            reason = 'reserva_no_disponible'
        elif not _bridge_admitted(c):
            reason = 'puente_no_cotejado'
        else:
            route = c.options[review['opcion']-1]
            if route.act in conflicts:
                reason = 'acceso_en_conflicto_entre_preguntas'
            elif route.access != 'open_verified' or {r.access for r in c.options if r.act == route.act} != {'open_verified'}:
                reason = 'acceso_no_cotejado'
            elif route.act in reserved:
                reason = 'reserva_no_disponible'
            elif reads[route.act] & {'found','firm_negative'}:
                reason = 'conciliar_lectura_previa'
            elif route.act in uncertain or c.subject in people_uncertain or unresolved_global:
                reason = 'conciliar_evidencia_fuera_del_volcado'
            elif key in pending_history:
                reason = 'historial_sin_cotejar_para_asiento'
            else:
                jobs.setdefault(route.act, []).append({'caso': key, 'opcion': review['opcion']})
        if reason:
            held.append({'caso': key, 'motivo': reason})
    status = ('bloqueada_por_incertidumbre_global' if unresolved_global else
              'pendiente_cotejo_historial' if pending_history else
              'vacia_sin_preguntas_certificadas' if not verified else 'cotejada_en_corte_declarado')
    counts = {'estado':status,
              'corte_utc': cut, 'preguntas_recibidas': len(cases), 'con_doble_cotejo': len(verified),
              'preguntas_en_cola': sum(map(len,jobs.values())), 'asientos_en_cola': len(jobs),
              'preguntas_con_historial_pendiente': len(pending_history),
              'preguntas_retenidas': len(held), 'retenidas_por_motivo': dict(Counter(h['motivo'] for h in held))}
    return counts, [{'preguntas': group} for group in jobs.values()], held


def run(tree, ids, root, reviewed, cases, receipts, external, passes, historical, *, cut, counts_only, evidence_supplied, visible_ids):
    coverage, eligible = _coverage(tree, ids, root, reviewed)
    visible = visible_ids(tree) if passes is not None else set()
    summary, queue, held = _certified(cases, receipts, eligible, visible, external, passes, historical, cut)
    if counts_only:
        return {'cobertura': coverage, 'evidencia_exacta_aportada': evidence_supplied,
                'desfases_historicos_de_cobertura':len(historical),
                'evidencia_por_conciliar': {'total':len(external),
                    'por_motivo':dict(Counter(i['motivo'] for i in external)),
                    'fichas_afectadas':len({p for i in external for p in i['personas']})}, 'cola': summary}
    return {'solo_uso_privado': True, 'no_reserva_ni_autoriza_lectura': True, 'resumen': summary,
            'cola': queue, 'retenidas': held}
