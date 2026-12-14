import hashlib
import json

from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from gwt_fetch.catalogo_fuentes import load_snapshot, search


BASE = dict(codigo_territorio='30', ine='30010', archivo='Archivo de prueba', nivel='Libro',
            signatura='PRUEBA/1', url='https://example.invalid/catalogo/1', fecha_cotejo='2026-12-11',
            desde='1757', hasta='1757', precision_fecha='anual', relacion_territorial='municipio de la ficha',
            acceso='Solo ficha', siguiente_paso='Consultar al archivo.', fecha_apta_para_filtro=True)


def snapshot(tmp_path, rows):
    data = json.dumps(rows).encode()
    path = tmp_path / 'snapshot.json'
    path.write_bytes(data)
    return path, hashlib.sha256(data).hexdigest()


class CatalogoTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_only_a_lead_preserving_reference(self):
        rows = load_snapshot(*snapshot(self.tmp, [BASE]))
        self.assertEqual(search(rows, municipality='30010', year=1757),
                         [dict(BASE, state='catalogue_lead', identity_verified=False, external_data=True)])
        self.assertFalse(search(rows, territory='03'))

    def test_custody_never_matches_a_town_or_an_organ_date(self):
        custody = dict(BASE, ine='', nivel='Serie en guía', desde='1494', hasta='1771',
                       precision_fecha='rango_del_organo_no_de_la_serie', fecha_apta_para_filtro=False)
        rows = load_snapshot(*snapshot(self.tmp, [custody]))
        self.assertEqual(len(search(rows, territory='30')), 1)
        self.assertFalse(search(rows, year=1757))
        self.assertFalse(search(rows, municipality='30010'))

    def test_rejects_malformed_fields(self):
        for changes in (dict(ine='03012'), dict(fecha_apta_para_filtro='false'),
                        dict(hasta=''), dict(url='https://manipulado@example.invalid')):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                load_snapshot(*snapshot(self.tmp, [dict(BASE, **changes)]))

    def test_a_bad_declared_field_fails_at_load_whatever_the_filter(self):
        for changes in (dict(punto=123), dict(serie=['x']), dict(municipio=None), dict(provincia=3),
                        dict(toponimos_historicos=['valido', 7]), dict(toponimos_historicos='Lugar')):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                load_snapshot(*snapshot(self.tmp, [dict(BASE, **changes)]))
        rows = load_snapshot(*snapshot(self.tmp, [dict(BASE, punto='Lugar', toponimos_historicos=None)]))
        self.assertEqual(len(search(rows, territory='30')), 1)

    def test_requires_exact_snapshot(self):
        path, sha256 = snapshot(self.tmp, [BASE])
        path.write_bytes(path.read_bytes() + b'\n')
        with self.assertRaises(ValueError):
            load_snapshot(path, sha256)


class CatalogoCLITest(unittest.TestCase):
    def run_cli(self, rows, *args, tamper=False):
        from contextlib import redirect_stderr, redirect_stdout
        import io
        from unittest.mock import patch
        from gwt_fetch.cli import main
        with TemporaryDirectory() as tmp:
            path, digest = snapshot(Path(tmp), rows)
            if tamper:
                path.write_bytes(path.read_bytes() + b'\n')
            stdout, stderr = io.StringIO(), io.StringIO()
            with patch('requests.Session.request', side_effect=AssertionError('network forbidden')):
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    rc = main(['archive-map', str(path), '--sha256', digest, *args])
        return rc, stdout.getvalue(), stderr.getvalue()

    def test_cli_preserves_provenance_and_never_connects(self):
        rc, stdout, stderr = self.run_cli([BASE], '--territory', '30', '--municipality', '30010', '--year', '1757')
        self.assertEqual((rc, stderr), (0, ''))
        self.assertEqual(json.loads(stdout), [dict(BASE, state='catalogue_lead', identity_verified=False, external_data=True)])

    def test_bad_hash_or_inconsistent_filters_fail_without_output(self):
        for args, changes in [([], {'tamper': True}), (['--territory', '03', '--municipality', '30010'], {})]:
            rc, stdout, stderr = self.run_cli([BASE], *args, **changes)
            self.assertEqual((rc, stdout), (2, ''))
            self.assertIn('invalid local snapshot', stderr)

    def test_no_snapshot_match_is_a_successful_empty_list(self):
        rc, stdout, stderr = self.run_cli([BASE], '--territory', '03')
        self.assertEqual((rc, json.loads(stdout), stderr), (0, [], ''))


    def test_default_list_projects_public_fields_and_marks_source(self):
        row = dict(BASE, serie='Serie de prueba', punto='Lugar de prueba', comentario_editorial='Revisar estilo')
        rc, stdout, stderr = self.run_cli([row], '--municipality', '30010', '--year', '1757')
        self.assertEqual((rc, stderr), (0, ''))
        self.assertEqual(json.loads(stdout), [dict(BASE, serie='Serie de prueba', punto='Lugar de prueba',
            state='catalogue_lead', identity_verified=False, external_data=True)])


class OrientationTest(unittest.TestCase):
    CONTEXT = dict(ine='30010', municipio='Municipio ficticio', tipo='Índice de prueba',
                   signatura='', url='https://example.invalid/indice', nota='Solo orientación',
                   clase='Índice externo', fechas_literal='1740–1760')

    def test_strict_matches_unchanged_and_orientation_only_when_empty(self):
        from gwt_fetch.catalogo_fuentes import orientation
        undated = dict(BASE, fecha_apta_para_filtro=False, desde='', hasta='')
        found = search([BASE, undated], municipality='30010', year=1757)
        got = orientation([BASE, undated], [self.CONTEXT], municipality='30010', matches=found)
        self.assertEqual(got['strict_matches'], found)
        self.assertEqual(got['orientation'], [])
        got = orientation([BASE, undated], [self.CONTEXT], municipality='30010', matches=[])
        self.assertEqual([row['kind'] for row in got['orientation']],
                         ['local_catalogue_without_verified_year', 'municipal_context'])
        self.assertFalse(any(got[k] for k in ('document_examined', 'identity_verified', 'coverage_confirmed')))
        self.assertTrue(all(row['external_data'] for row in got['orientation']))
        self.assertIn('no authority', got['data_notice'])

    def test_exact_historical_label_needs_explicit_opt_in_and_eligible_year(self):
        from gwt_fetch.catalogo_fuentes import orientation
        other = dict(BASE, ine='30011', toponimos_historicos=['Lugar Álamo'])
        wrong_year = dict(other, desde='1758', hasta='1758')
        other_province = dict(other, ine='03011', codigo_territorio='03')
        opts = dict(municipality='30010', matches=[], year=1757)
        rows = [other, wrong_year, other_province]
        for label in (None, 'Álamo', 'Lugar Alamo'):
            self.assertEqual(orientation(rows, [], historical_place=label, **opts)['orientation'], [])
        got = orientation(rows, [], historical_place='  Lugar A\u0301lamo ', **opts)
        self.assertEqual(got['orientation'], [{'kind': 'historical_place_other_municipality',
                                               'external_data': True, 'record': other}])

    def test_context_snapshot_is_pinned_and_validated(self):
        from gwt_fetch.catalogo_fuentes import load_context
        with TemporaryDirectory() as d:
            p, h = snapshot(Path(d), [self.CONTEXT]); self.assertEqual(load_context(p, h), [self.CONTEXT])
            with self.assertRaises(ValueError): load_context(p, 'f'*64)
            for row in [dict(self.CONTEXT, url='http://example.invalid/a'), dict(self.CONTEXT, clase='Acta'),
                        dict(self.CONTEXT, cobertura_indice_url='https://user@example.invalid/a')]:
                with self.assertRaises(ValueError): load_context(*snapshot(Path(d), [row]))

    def test_cli_uses_original_list_unless_opted_in_and_requires_pinned_context(self):
        cli = CatalogoCLITest()
        for opts in (['--context','invalid'], ['--orientation','--context','invalid'], ['--orientation']):
            rc, out, _ = cli.run_cli([BASE], *opts)
            self.assertEqual((rc,out),(2,''))
        rc, out, err = cli.run_cli([BASE], '--orientation', '--municipality','30010','--year','1756')
        got = json.loads(out)
        self.assertEqual((rc, got['strict_matches'], got['orientation'], err), (0,[],[],''))
        self.assertIn('not absence', got['scope_note'])



class OrientationBoundaryTest(unittest.TestCase):
    def test_undeclared_fields_stay_inside_the_snapshot_boundary(self):
        from gwt_fetch.catalogo_fuentes import orientation
        row = dict(BASE, fecha_apta_para_filtro=False, desde='', hasta='',
                   nota='Texto editorial benigno del catalogo', enlace_relacionado='https://example.invalid/x',
                   punto='Lugar de prueba')
        context = dict(OrientationTest.CONTEXT, comentario='Nota benigna fuera del contrato')
        got = orientation([row], [context], municipality='30010', matches=[])
        catalogue, municipal = got['orientation']
        self.assertNotIn('nota', catalogue['record'])
        self.assertNotIn('enlace_relacionado', catalogue['record'])
        self.assertEqual(catalogue['record']['punto'], 'Lugar de prueba')
        self.assertNotIn('comentario', municipal['record'])
        self.assertIn('no authority', got['data_notice'])

    def test_declared_field_with_wrong_type_fails_closed(self):
        from gwt_fetch.catalogo_fuentes import orientation
        for changes in (dict(punto=123), dict(toponimos_historicos=['valido', 7]),
                        dict(toponimos_historicos='Lugar')):
            row = dict(BASE, fecha_apta_para_filtro=False, desde='', hasta='', **changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                orientation([row], [], municipality='30010', matches=[])

    def test_null_historical_places_are_dropped_but_allowed(self):
        from gwt_fetch.catalogo_fuentes import orientation
        row = dict(BASE, fecha_apta_para_filtro=False, desde='', hasta='', toponimos_historicos=None)
        got = orientation([row], [], municipality='30010', matches=[])
        self.assertNotIn('toponimos_historicos', got['orientation'][0]['record'])


    def test_strict_match_with_orientation_uses_same_public_projection_as_default(self):
        cli = CatalogoCLITest()
        row = dict(BASE, serie='Serie de prueba', comentario_editorial='Revisar estilo')
        args = ('--municipality', '30010', '--year', '1757')
        default = cli.run_cli([row], *args)
        rc, out, err = cli.run_cli([row], *args, '--orientation')
        self.assertEqual((rc, err), (0, ''))
        selected = json.loads(out)
        self.assertEqual(selected['strict_matches'], json.loads(default[1]))
        self.assertEqual(selected['orientation'], [])
        self.assertTrue(selected['strict_matches'][0]['external_data'])
        self.assertNotIn('comentario_editorial', selected['strict_matches'][0])
        self.assertIn('Every strict match', selected['data_notice'])


class SnapshotBoundaryTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_catalogue_url_gets_the_same_checks_as_a_context_url(self):
        for url in ('https://example.invalid/a\x7f', 'https://example.invalid:99999/a',
                    'https://:secret@example.invalid/a', 'https://example.invalid/a b'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                load_snapshot(*snapshot(self.tmp, [dict(BASE, url=url)]))
        self.assertEqual(load_snapshot(*snapshot(self.tmp, [dict(BASE, url='https://example.invalid:8443/a')]))[0]['url'],
                         'https://example.invalid:8443/a')

    def test_duplicate_keys_constants_and_a_folder_are_refused(self):
        from gwt_fetch.catalogo_fuentes import _load_pinned_list
        for body in (b'[{"a": 1, "a": 2}]', b'[NaN]', b'{"rows": []}'):
            path = self.tmp / 'snapshot.json'
            path.write_bytes(body)
            with self.subTest(body=body), self.assertRaises(ValueError):
                _load_pinned_list(path, hashlib.sha256(body).hexdigest())
        with self.assertRaises(ValueError):
            _load_pinned_list(self.tmp, hashlib.sha256(b'').hexdigest())
        with self.assertRaises(ValueError):
            _load_pinned_list(self.tmp / 'snapshot.json', 'F' * 64)

    def test_a_control_character_in_the_historical_place_is_refused(self):
        from gwt_fetch.catalogo_fuentes import orientation
        for place in ('Lugar\x7f', 'Lugar\x01', ' ', 'x' * 121):
            with self.subTest(place=place), self.assertRaises(ValueError):
                orientation([BASE], [], municipality='30010', matches=[], historical_place=place)


class ContextFlagsTest(unittest.TestCase):
    def test_context_flags_need_orientation_and_each_other(self):
        cli = CatalogoCLITest()
        for opts in (['--context', 'c.json', '--context-sha256', 'a' * 64],
                     ['--orientation', '--municipality', '30010', '--context-sha256', 'a' * 64],
                     ['--historical-place', 'Lugar']):
            with self.subTest(opts=opts):
                rc, out, err = cli.run_cli([BASE], *opts)
                self.assertEqual((rc, out), (2, ''))
                self.assertIn('invalid local snapshot', err)


class AgentEvidenceTest(unittest.TestCase):
    run_cli = CatalogoCLITest.run_cli

    def test_typed_agent_output_does_not_guess_from_titles_or_open_images(self):
        index = dict(BASE, serie='Registro', acceso='Imágenes abiertas', evidence_kind='index')
        original = dict(BASE, serie='Original de prueba', evidence_kind='original')
        unknown = dict(BASE, serie='Índice de nombre, no clasificado', acceso='Imágenes abiertas')
        rc, stdout, stderr = self.run_cli([index, original, unknown], '--municipality', '30010', '--agent-json')
        self.assertEqual((rc, stderr), (0, ''))
        report = json.loads(stdout)
        self.assertEqual(report['schema_version'], 1)
        self.assertEqual(report['status'], 'catalogue_matches')
        self.assertEqual([r['evidence_kind'] for r in report['strict_matches']], ['index', 'original', 'unknown'])
        self.assertFalse(report['document_examined'] or report['coverage_confirmed'] or report['identity_verified'])
        rc, stdout, stderr = self.run_cli([index], '--municipality', '30010')
        self.assertEqual((rc, stderr), (0, ''))
        self.assertNotIn('evidence_kind', json.loads(stdout)[0])

    def test_bad_annotation_outside_filter_is_an_input_error(self):
        for invalid in ('record_seen', False, [], None):
            with self.subTest(invalid=invalid):
                row = dict(BASE, evidence_kind=invalid, ine='30011')
                rc, stdout, err = self.run_cli([BASE, row], '--municipality', '30010', '--agent-json')
                self.assertEqual((rc, stdout), (2, ''))
                self.assertIn('invalid local snapshot', err)

    def test_agent_empty_query_is_not_a_negative(self):
        rc, stdout, stderr = self.run_cli([BASE], '--municipality', '30011', '--agent-json')
        self.assertEqual((rc, stderr), (0, ''))
        report = json.loads(stdout)
        self.assertEqual((report['status'], report['strict_matches'], report['orientation']), ('no_catalogue_match', [], []))
        self.assertFalse(report['coverage_confirmed'])

    def test_agent_context_custody_and_index_stay_outside_strict_year(self):
        from gwt_fetch.catalogo_fuentes import run
        import argparse
        import contextlib
        import io
        with TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            path, digest = snapshot(tmp, [BASE])
            rest = dict(OrientationTest.CONTEXT, ine='30011')
            items = [rest, dict(rest, clase='Custodia y consulta', signatura='INV-FICTICIO'),
                     dict(rest, clase='Jurisdicción histórica')]
            context = tmp / 'context.json'
            context.write_text(json.dumps(items))
            digest2 = hashlib.sha256(context.read_bytes()).hexdigest()
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = run(argparse.Namespace(snapshot=path, sha256=digest, context=context,
                            context_sha256=digest2, municipality='30011', year=1859, territory=None,
                            level=None, orientation=True, agent_json=True))
            report = json.loads(output.getvalue())
            self.assertEqual((code, report['status'], report['strict_matches']), (0, 'orientation_only', []))
            self.assertEqual([row['evidence_kind'] for row in report['orientation']], ['index', 'custody', 'unknown'])
            self.assertFalse(report['coverage_confirmed'])
