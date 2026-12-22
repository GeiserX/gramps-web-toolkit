"""Synthetic regression cases for holds shared by questions, not by folio."""
from dataclasses import replace

import pytest

from gwt_check.dossier_private import _certified
from gwt_check.next_documents import Act, Case, Route

CUT = '2026-01-01T00:00:00Z'
PEOPLE = {'I101', 'I102', 'I103', 'I104'}


def _setup():
    a, b, c = (Act('S101', 'invented-volume', 'invented-folio', f'entry-{v}', 'marriage') for v in 'ABC')
    def question(key, person, kind, *acts):
        return Case(key, person, kind, 'admitted', True,
                    tuple(Route(act, 'own_original', 'open_verified') for act in acts))
    questions = [question('Q9', 'I101', 'missing_parent', a, c),
                 question('Q1', 'I102', 'warning', a), question('Q2', 'I103', 'warning', b),
                 question('Q3', 'I104', 'warning', c)]
    rows = [dict(caso=q.key, coordinacion='vigente_admitida', custodia='cotejada',
                 ambito='directo_cotejado', opcion=1, reserva='libre_cotejada') for q in questions]
    return questions, rows


def _run(questions, rows, external=(), historical=frozenset(), *, visible=None, eligible=None):
    return _certified(questions, [], PEOPLE if eligible is None else eligible,
                      PEOPLE if visible is None else visible, external,
                      dict(corte_utc=CUT, casos=rows), historical, CUT)


def _keys(queue):
    return [[question['caso'] for question in seat['preguntas']] for seat in queue]


def _uncertain(people):
    return [dict(clave='invented-pending', personas=people, motivo='sin_enlace_verificado')]


def test_personal_hold_stops_the_selected_exact_act_but_not_the_alternate_or_the_folio():
    q, rows = _setup()
    assert _keys(_run(q, rows)[1]) == [['Q9', 'Q1'], ['Q2'], ['Q3']]
    for ordered in (rows, rows[::-1]):
        summary, queue, held = _run(q, ordered, _uncertain(['I101']))
        assert _keys(queue) == [['Q2'], ['Q3']]
        assert summary['asientos_en_cola'] == 2
        assert {x['caso']: x['motivo'] for x in held} == {
            'Q9': 'conciliar_evidencia_fuera_del_volcado', 'Q1': 'conciliar_evidencia_fuera_del_volcado'}


@pytest.mark.parametrize('limitation', ['no_review', 'not_visible', 'not_eligible', 'scope', 'privacy', 'disposition'])
def test_unverified_association_does_not_extend_a_personal_hold_to_another_question(limitation):
    q, rows = _setup()
    visible = eligible = PEOPLE
    if limitation == 'no_review': rows = rows[1:]
    if limitation == 'not_visible': visible = PEOPLE - {'I101'}
    if limitation == 'not_eligible': eligible = PEOPLE - {'I101'}
    if limitation == 'scope': rows[0]['ambito'] = 'vinculo_por_probar'
    if limitation == 'privacy': q[0] = replace(q[0], privacy_cleared=False)
    if limitation == 'disposition': q[0] = replace(q[0], disposition='hold')
    _, queue, _ = _run(q, rows, _uncertain(['I101']), visible=visible, eligible=eligible)
    assert _keys(queue) == [['Q1'], ['Q2'], ['Q3']]


def test_reservation_keeps_its_reason_but_not_a_false_clear_historical_status():
    q, rows = _setup()
    historical = {'a' * 64, 'b' * 64}
    for row in rows[1:]:
        row['historial_sin_solape'] = sorted(historical)
    rows[0]['reserva'] = 'reservada'
    summary, queue, held = _run(q, rows, historical=historical)
    assert _keys(queue) == [['Q2'], ['Q3']]
    assert summary['estado'] == 'pendiente_cotejo_historial'
    assert summary['preguntas_con_historial_pendiente'] == 1
    assert next(h['motivo'] for h in held if h['caso'] == 'Q9') == 'reserva_no_disponible'
    global_summary, global_queue, _ = _run(q, rows, _uncertain([]), historical)
    assert not global_queue and global_summary['estado'] == 'bloqueada_por_incertidumbre_global'
    assert global_summary['preguntas_con_historial_pendiente'] == 1
    empty_summary, empty_queue, _ = _run(q, [], historical=historical)
    assert not empty_queue and empty_summary['estado'] == 'vacia_sin_preguntas_certificadas'
    assert empty_summary['preguntas_con_historial_pendiente'] == 0
    rows[0]['historial_sin_solape'] = sorted(historical)
    reviewed, _, _ = _run(q, rows, historical=historical)
    assert reviewed['estado'] == 'cotejada_en_corte_declarado'
    assert reviewed['preguntas_con_historial_pendiente'] == 0


@pytest.mark.parametrize(('kind', 'basis'), [('reviewed_bridge', 'shared_evidence_only'),
                                            ('reviewed_bridge', None),
                                            ('warning', 'specific_reviewed_target')])
def test_uncorroborated_bridge_does_not_extend_personal_hold(kind, basis):
    q, rows = _setup()
    q[0] = replace(q[0], kind=kind, bridge_basis=basis)
    _, queue, held = _run(q, rows, _uncertain(['I101']))
    assert _keys(queue) == [['Q1'], ['Q2'], ['Q3']]
    assert {h['caso']: h['motivo'] for h in held} == {'Q9': 'puente_no_cotejado'}


def test_specific_reviewed_bridge_extends_personal_hold_only_to_its_selected_act():
    q, rows = _setup()
    q[0] = replace(q[0], kind='reviewed_bridge', bridge_basis='specific_reviewed_target')
    _, queue, held = _run(q, rows)
    assert not held and _keys(queue) == [['Q1', 'Q9'], ['Q2'], ['Q3']]
    _, queue, held = _run(q, rows, _uncertain(['I101']))
    assert _keys(queue) == [['Q2'], ['Q3']]
    assert {h['caso']: h['motivo'] for h in held} == {
        'Q1': 'conciliar_evidencia_fuera_del_volcado', 'Q9': 'conciliar_evidencia_fuera_del_volcado'}
