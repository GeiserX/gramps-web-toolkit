import io
import json
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from gwt_check.surname_audit import _mark, report
from gwt_check.tree import BadInput, Tree, TYPES


def person(h, i, surname, *, child=(), family=(), events=(), **extra):
    return dict(handle=h, gramps_id=i, primary_name={'surname_list': [{'surname': surname}]},
                parent_family_list=list(child), family_list=list(family), event_ref_list=list(events), **extra)


def child(h, frel='Birth', mrel='Birth'):
    return dict(ref=h, frel=frel, mrel=mrel)


def family(h, i, dad, mom, kids, **extra):
    return dict(handle=h, gramps_id=i, father_handle=dad, mother_handle=mom, child_ref_list=kids, **extra)


def ref(h, role='Primary', **extra):
    return dict(ref=h, role=role, **extra)


def fixture():
    t = {x: [] for x in TYPES}
    t['people'] = [person('r', 'I0001', 'Zorvalo', child=('f', 'adopt'), events=(ref('e2'),)),
                   person('a', 'I0002', '*', child=('g',), family=('f',), events=(ref('e1'),)),
                   person('b', 'I0003', 'Brineda [?]', child=('j',), family=('f',)),
                   person('c', 'I0004', '', family=('g', 'j')),
                   person('d', 'I0005', '', family=('adopt',)),
                   person('p', 'I0006', '', family=('j',), private=True),
                   person('u', 'I0007', '', child=(), family=())]
    t['families'] = [family('f', 'F0001', 'a', 'b', [child('r')], event_ref_list=[ref('e3', 'Family')]),
                     family('g', 'F0002', 'c', 'u', [child('a')]),
                     family('j', 'F0003', 'c', 'p', [child('b')]),
                     family('adopt', 'F0004', 'd', None, [child('r', 'Adopted')])]
    t['events'] = [dict(handle='e1', gramps_id='E0001', type='Baptism', citation_list=['ca']),
                   dict(handle='e2', gramps_id='E0002', type='Birth', citation_list=['cb']),
                   dict(handle='e3', gramps_id='E0003', type='Marriage', citation_list=['cx'])]
    t['sources'] = [dict(handle='s', gramps_id='S0001', title='Fictitious register')]
    t['citations'] = [dict(handle=h, gramps_id=i, source_handle='s') for h, i in
                      [('ca','C0001'),('cb','C0002'),('cx','C0003')]]
    return t


class SurnamesTest(unittest.TestCase):
    def test_classifier_keeps_tokens_separate_from_names_and_doubt(self):
        for text, want in [(' ', 'vacio'), ('N. N.', 'marcador'), ('N', 'marcador'), ('[inconnu]', 'marcador'), ('[?]', 'marcador'), ('***', 'marcador'),
                           ('XX', 'marcador'), ('[desconocido]', 'marcador'), ('Almarzo (dudoso)', 'duda_explicita'),
                           ('Brineda?', 'duda_explicita'), ('Brin*', 'duda_explicita'), ('Quirell [alias]', 'usable'), ('de la Cruz', 'usable')]:
            with self.subTest(text=text):
                self.assertEqual(_mark(text), want)

    def test_birth_scope_privacy_and_collapse(self):
        out = report(Tree(fixture()), 'I0001')
        self.assertEqual((out['directos_sin_raiz'], out['posiciones_con_raiz']), (4, 6))
        self.assertEqual(out['omitidos_por_privacidad_o_identidad'], 1)
        self.assertEqual((out['sin_apellido_aprovechable'], out['con_duda_explicita']), (2, 1))
        cases = {x['id']: x for x in out['casos']}
        self.assertEqual(set(cases), {'I0002', 'I0003', 'I0004'})
        self.assertEqual(cases['I0004']['sosa'], [4, 6])
        self.assertEqual(cases['I0004']['ramas_sosa'], [4, 6])
        self.assertEqual(out['por_generacion'], [
            {'grupo': 1, 'personas': 2, 'estados': {'duda_explicita': 1, 'marcador': 1}},
            {'grupo': 2, 'personas': 1, 'estados': {'vacio': 1}},
        ])
        self.assertEqual(cases['I0004']['pieza_candidata']['via'], 'hijo_birth_de_la_linea')

    def test_cited_route_is_review_not_proof_and_private_path_does_not_leak(self):
        cut = fixture()
        cases = {r['id']: r['pieza_candidata'] for r in report(Tree(cut), 'I0001')['casos']}
        self.assertEqual(cases['I0002'], {'acto':'bautismo','via':'propio','evento':'E0001',
                                       'estado':'cita_por_cotejar','citas':['C0001']})
        self.assertEqual(cases['I0003']['evento'], 'E0003')
        cut['citations'][0]['private'] = True
        cut['families'][0]['event_ref_list'][0]['private'] = True
        cut['people'][0]['event_ref_list'][0]['private'] = True
        result = {r['id']: r['pieza_candidata'] for r in report(Tree(cut), 'I0001')['casos']}
        self.assertEqual(result['I0002']['estado'], 'acto_en_ficha_por_buscar')
        self.assertEqual(result['I0003']['estado'], 'sin_localizador')
        self.assertNotIn('C0001', repr(result))
        self.assertNotIn('E0002', repr(result))

    def test_competing_side_is_not_missing_surname_or_unrelated(self):
        cut = fixture()
        cut['families'][-1]['child_ref_list'][0]['frel'] = 'Birth'
        out = report(Tree(cut), 'I0001')
        self.assertEqual(out['lados_birth_en_conflicto'], 1)
        self.assertNotIn('I0002', {r['id'] for r in out['casos']})
        self.assertIn('I0003', {r['id'] for r in out['casos']})
        self.assertEqual(next(r for r in out['casos'] if r['id'] == 'I0004')['sosa'], [6])

    def test_refuses_partial_or_duplicate_root(self):
        with self.assertRaises(BadInput):
            report(Tree(fixture(), partial=True), 'I0001')
        cut = fixture()
        cut['people'].append(person('dup', 'I0001', 'Almarzo'))
        with self.assertRaises(BadInput):
            report(Tree(cut), 'I0001')

    def test_cli_reports_json_and_keeps_malformed_data_out_of_diagnostics(self):
        from gwt_check.cli import main
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / 'fiction.json'
            source.write_text(json.dumps({'objects': fixture()}))
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(['apellidos-directos', str(source), '--raiz', 'I0001']), 0)
            self.assertEqual(json.loads(out.getvalue())['sin_apellido_aprovechable'], 2)
            source.write_text('{"raw-unsafe-fixture":')
            with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(['apellidos-directos', str(source), '--raiz', 'I0001']), 2)
            self.assertFalse(out.getvalue())
            self.assertNotIn('raw-unsafe-fixture', err.getvalue())

    def test_alternates_and_unscoped_text_do_not_make_belonging_to_the_subject(self):
        cut = fixture()
        cut['people'][1]['alternate_names'] = [{'surname_list': [{'surname': 'Almarzo'}]}]
        cut['people'][3]['primary_name']['surname_list'].append({'surname':'Quirell', 'private': True})
        cases = {r['id']: r for r in report(Tree(cut), 'I0001')['casos']}
        self.assertEqual(cases['I0002']['estado'], 'marcador')
        self.assertNotIn('I0004', cases)
        self.assertNotIn('Quirell', repr(cases))

    def test_local_aggregate_counts_hidden_without_emitting_any_rows(self):
        from unittest.mock import patch
        cut = fixture()
        for p in cut['people']:
            p['private'] = True
            p['primary_name']['private'] = True
        tree = Tree(cut)
        visible = report(tree, 'I0001')
        self.assertEqual((visible['sin_apellido_aprovechable'], visible['con_duda_explicita']), (0, 0))
        self.assertEqual(visible['omitidos_por_privacidad_o_identidad'], 4)
        with patch('gwt_check.surname_audit._catalog', side_effect=AssertionError('no document lookup')):
            private = report(tree, 'I0001', private_counts=True)
        self.assertEqual(private['directos_sin_raiz'], 4)
        self.assertEqual(private['estados'], {'vacio': 2, 'marcador': 1, 'duda_explicita': 1})
        self.assertEqual(private['omitidos_por_privacidad_o_identidad'], 0)
        self.assertFalse(private['autorizacion_verificada_por_comando'])
        self.assertFalse({'casos', 'raiz', 'sosa', 'pieza_candidata'} & private.keys())
        self.assertNotRegex(json.dumps(private), r'[ICE][0-9]{4}|Brineda|Quirell|Zorvalo')
        self.assertEqual(private['por_generacion'][1]['personas'], 2)
        cut['people'][1]['private'] = 'true'
        rejected = report(Tree(cut), 'I0001', private_counts=True)
        self.assertEqual(rejected['estados']['marcador'], 0)
        self.assertEqual(rejected['omitidos_por_privacidad_o_identidad'], 1)

    def test_private_flags_require_both_and_never_echo_arguments_or_bad_data(self):
        from gwt_check.cli import main
        both = ['--estadisticas-privadas', '--volcado-autorizado']
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / 'nonreportable-private-filename.json'
            source.write_text(json.dumps({'objects': fixture()}))
            base = ['apellidos-directos', str(source), '--raiz', 'I0001']
            for flags in ([both[0]], [both[1]], both + ['--extra-private-value'],
                          ['--estadisticas-priv', '--volcado-autorizado']):
                with self.subTest(flags=flags), redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                    try:
                        code = main(base + flags)
                    except SystemExit as exc:
                        code = exc.code
                    self.assertEqual(code, 2)
                    self.assertFalse(out.getvalue())
                    self.assertNotIn('extra-private-value', err.getvalue())
                    self.assertNotIn('nonreportable', err.getvalue())
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(base + both), 0)
                result = json.loads(out.getvalue())
            self.assertEqual(result['modo'], 'estadisticas_privadas')
            self.assertNotIn('casos', result)

    def test_excludes_routes_supported_only_by_a_private_family_or_child_ref(self):
        for object_path in ('family', 'link'):
            for flag in (True, 'true', None, 1):
                with self.subTest(object_path=object_path, flag=flag):
                    cut = fixture()
                    row = cut['families'][0]
                    (row if object_path == 'family' else row['child_ref_list'][0])['private'] = flag
                    visible = report(Tree(cut), 'I0001')
                    self.assertEqual(visible['casos'], [])
                    self.assertEqual(visible['por_generacion'], [])
                    self.assertEqual(visible['por_rama_sosa'], [])
                    self.assertEqual(visible['directos_sin_raiz'], 4)
                    self.assertEqual(visible['omitidos_por_privacidad_o_identidad'], 4)

    def test_collapse_shows_only_public_positions_but_hidden_competitor_never_promotes(self):
        cut = fixture()
        cut['families'][1]['child_ref_list'][0]['private'] = True
        out = report(Tree(cut), 'I0001')
        c = next(r for r in out['casos'] if r['id'] == 'I0004')
        self.assertEqual(c['sosa'], [6])
        self.assertEqual(c['ramas_sosa'], [6])
        self.assertNotEqual(c['pieza_candidata'].get('evento'), 'E0001')
        cut['families'][-1]['child_ref_list'][0]['frel'] = 'Birth'
        cut['families'][-1]['private'] = True
        out = report(Tree(cut), 'I0001')
        self.assertEqual(out['lados_birth_en_conflicto'], 1)
        self.assertNotIn('I0002', {r['id'] for r in out['casos']})

    def test_event_associated_to_private_record_or_via_private_ref_is_not_a_candidate(self):
        for carrier in ('person', 'family', 'link'):
            with self.subTest(carrier=carrier):
                cut = fixture()
                if carrier == 'person':
                    cut['people'][-1]['private'] = True
                    cut['people'][-1]['event_ref_list'] = [ref('e1')]
                elif carrier == 'family':
                    cut['families'][-1]['private'] = True
                    cut['families'][-1]['event_ref_list'] = [ref('e1')]
                else:
                    cut['people'][-1]['event_ref_list'] = [ref('e1', private='no')]
                out = report(Tree(cut), 'I0001')
                self.assertNotIn('E0001', repr(out))
                self.assertNotIn('C0001', repr(out))
                self.assertIn('I0002', {r['id'] for r in out['casos']})

    def test_visible_witness_rejects_non_list_or_invalid_family_backlinks_at_both_ends(self):
        for label, idx, h in [('parent_family_list', 0, 'f'), ('family_list', 1, 'f')]:
            for malformed in ({h: True}, h, [h, None], [h, ''], [h, ' padded ']):
                with self.subTest(label=label, malformed=malformed):
                    cut = fixture()
                    cut['people'][idx][label] = malformed
                    visible = report(Tree(cut), 'I0001')
                    if label == 'parent_family_list':
                        self.assertFalse(visible['casos'])
                    else:
                        self.assertNotIn('I0002', {r['id'] for r in visible['casos']})
                        collapsed = next(r for r in visible['casos'] if r['id'] == 'I0004')
                        self.assertEqual(collapsed['sosa'], [6])

    def test_malformed_or_private_role_on_alternate_link_suppresses_shared_event(self):
        for role in ({'unexpected': 'primary'}, {'string': 7}, {'string':'Primary', 'private':True}, 7, ''):
            with self.subTest(role=role):
                cut = fixture()
                cut['people'][-1]['event_ref_list'] = [ref('e1', role)]
                out = report(Tree(cut), 'I0001')
                self.assertNotIn('E0001', repr(out))
                self.assertNotIn('C0001', repr(out))
        cut = fixture()
        cut['people'][-1]['event_ref_list'] = [ref('e1', {'string': 'Witness'})]
        out = report(Tree(cut), 'I0001')
        self.assertIn('E0001', repr(out))

    def test_private_typed_birth_relation_withholds_only_its_side(self):
        for label, target, other in [('frel','I0002','I0003'), ('mrel','I0003','I0002')]:
            for flag in (True, 'no', 0, None, False):
                with self.subTest(label=label, flag=flag):
                    cut = fixture()
                    cut['families'][0]['child_ref_list'][0][label] = {'string':'Birth', 'private':flag}
                    view = report(Tree(cut), 'I0001')
                    ids = {r['id'] for r in view['casos']}
                    self.assertEqual(target in ids, flag is False)
                    self.assertIn(other, ids)
                    self.assertEqual(view['directos_sin_raiz'], 4)
                    self.assertEqual(view['lados_birth_en_conflicto'], 0)

    def test_candidate_marriage_requires_two_visible_reciprocal_partners(self):
        for other_links in ({'f': True}, 'f', ['f', ''], ['wrong'], []):
            with self.subTest(links=other_links):
                cut = fixture()
                cut['people'][1]['family_list'] = other_links
                cases = {r['id']: r['pieza_candidata'] for r in report(Tree(cut), 'I0001')['casos']}
                self.assertIn('I0003', cases)
                self.assertNotIn('E0003', repr(cases))
                self.assertNotIn('C0003', repr(cases))
