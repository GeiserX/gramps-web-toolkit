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
