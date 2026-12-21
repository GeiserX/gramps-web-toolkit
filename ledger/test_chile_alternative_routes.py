from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from itertools import product
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlparse

import gwt_ledger as ledger
import gwt_request_plan as plan


class ChileAlternativeRoutesTests(unittest.TestCase):
    def test_mode_does_not_read_case_files_or_use_network(self):
        with (patch('builtins.open', side_effect=AssertionError('open')),
              patch.object(Path, 'read_text', side_effect=AssertionError('read_text')),
              patch('socket.create_connection', side_effect=AssertionError('socket')),
              redirect_stdout(StringIO()) as output):
            self.assertEqual(plan.main(['--chile-routes']), 0)
        result = json.loads(output.getvalue())
        self.assertNotIn('requests', result)
        self.assertEqual(result['schema_version'], 1)
        self.assertEqual(len(result['vias']), 3)
        for route in result['vias']:
            self.assertEqual((route['estado_del_caso'], route['tipo_hallazgo_ledger']), ('no_verificado', 'texto'))
            self.assertIs(route['abre_tramite'], False)
            self.assertIs(route['acredita_parentesco'], False)
            self.assertTrue(route['comprobar_antes'])

    def test_positional_case_is_rejected_without_echo(self):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(plan.main(['--chile-routes', 'I9188-synthetic.json']), 2)
        self.assertEqual(out.getvalue(), '')
        self.assertNotIn('I9188', err.getvalue())
        self.assertIn('no acepta otros argumentos', err.getvalue())

    def test_public_evidence_levels_are_separate_and_use_documented_sources(self):
        routes = {r['id']: r for r in plan.chile_alternative_routes()['vias']}
        expectations = {
            'otro-ejemplar': ('marco_historico', 'www.bcn.cl', 'conservación ni custodia', 'no asignar A/B'),
            'primera-filiacion': ('existencia_descrita_en_sentencia', 'www.pjud.cl', 'elegibilidad o acceso remoto', 'inscripción literal'),
            'sepultacion-sara-braun': ('tramite_publicado_por_prestador', 'cementeriosarabraun.cl', 'no confirma que el entierro conste', 'no es fecha de defunción'),
        }
        self.assertEqual(set(routes), set(expectations))
        for key, (level, domain, limit1, limit2) in expectations.items():
            with self.subTest(route=key):
                row = routes[key]
                self.assertEqual(row['respaldo_publico'], level)
                self.assertEqual(urlparse(row['referencias'][0]['url']).netloc, domain)
                self.assertTrue(all(urlparse(ref['url']).scheme == 'https' for ref in row['referencias']))
                self.assertIn(limit1, ' '.join(row['limites']))
                self.assertIn(limit2, ' '.join(row['limites']))

    def test_sources_resolve_in_ledger_without_implied_coverage(self):
        reg = ledger.load_registry()
        self.assertEqual(reg.lookup('srcei-orientacion'), 'registro-civil-cl-orientacion')
        for route in plan.chile_alternative_routes()['vias']:
            sid = route['fuente_ledger']
            self.assertEqual(reg.lookup(sid), sid)
            row = reg.row(sid)
            self.assertEqual((row['country'], row['kind'], row['from'], row['to']), ('CL', 'catalogue', '', ''))

    def test_reuse_ledger_indicio_cannot_convert_into_primary_proof(self):
        route = plan.chile_alternative_routes()['vias'][0]
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'synthetic.tsv'
            base = ['--ledger', str(target), 'finding']
            with redirect_stdout(StringIO()) as created:
                self.assertEqual(ledger.main(base + ['add', '--person', 'I9188', '--source', route['fuente_ledger'],
                                 '--finding', 'otro-ejemplar: fixture sintética', '--source-type', route['tipo_hallazgo_ledger']]), 0)
            with redirect_stderr(StringIO()) as errors:
                self.assertEqual(ledger.main(base + ['set-estado', '--id', created.getvalue().strip(), '--estado',
                                                     'confirmado', '--evidence', 'synthetic-note.txt']), 2)
            self.assertIn('orientation findings cannot be confirmed', errors.getvalue())
            with redirect_stdout(StringIO()) as listed:
                self.assertEqual(ledger.main(base + ['list', '--person', 'I9188', '--estado', 'indicio']), 0)
            self.assertIn('\ttexto\tindicio\t', listed.getvalue())
            self.assertFalse((target.parent / 'requests.tsv').exists())

    def test_registry_resolves_every_recognized_suffix_chain_from_the_same_base(self):
        reg = ledger.load_registry()
        for source, alias in (('registro-civil-cl-orientacion', 'srcei-orientacion'),
                              ('cementerio-sara-braun-orientacion', 'sara-braun-orientacion')):
            for spelling in (source, alias):
                for depth in range(4):
                    for seq in product(ledger.SUFFIXES, repeat=depth):
                        ending = ''.join('-' + suffix for suffix in seq)
                        value = spelling + ending
                        self.assertEqual(reg.lookup(value), source + ending)
                        self.assertEqual(reg.lookup(value, base_only=True), source)
                        self.assertEqual(ledger.orientation_finding_source(reg, value), source)
        self.assertEqual(reg.lookup('fs-followup-verify'), 'familysearch-followup-verify')
        self.assertEqual(reg.lookup('fs-followup-verify', base_only=True), 'familysearch')
        self.assertIsNone(ledger.orientation_finding_source(reg, 'fs-followup-verify'))
        self.assertIsNone(reg.lookup('srcei-orientacion-verify-other', base_only=True))
        # Explicit registered IDs ending in a task word are separate sources, not a generated variant.
        primary = 'ejemplo-archivo-verify'
        self.assertIsNone(reg._add(dict(id=primary, aliases='ejemplo-acta', country='CL', kind='image',
                                       **{'from': '', 'to': ''})))
        self.assertEqual(reg.lookup('ejemplo-acta-sweep-followup', base_only=True), primary)
        self.assertIsNone(ledger.orientation_finding_source(reg, 'ejemplo-acta-sweep-followup'))

    def cli_finding(self, folder, args):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            code = ledger.main(['--ledger', str(folder / 'ledger.tsv'), 'finding', *args])
        return code, out.getvalue(), err.getvalue()

    def test_both_orientation_sources_reject_primary_type_and_keep_dedupe_across_aliases(self):
        for source, alias in (('registro-civil-cl-orientacion', 'srcei-orientacion'),
                              ('cementerio-sara-braun-orientacion', 'sara-braun-orientacion')):
            with self.subTest(source=source), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                command = ['add', '--person', 'I9189', '--finding', 'ficha de orientación sintética']
                for spelling in (source, alias, alias + '-followup', source + '-verify-sweep',
                                 alias + '-sweep-verify-followup-verify'):
                    code, out, error = self.cli_finding(folder, command + ['--source', spelling,
                                                            '--source-type', 'acta', '--evidence', 'private-example.pdf'])
                    self.assertEqual((code, out), (2, ''))
                    self.assertIn('only accept --source-type texto', error)
                    self.assertFalse((folder / 'findings.tsv').exists())
                code, out, _ = self.cli_finding(folder, command + ['--source', alias + '-verify-verify'])
                self.assertEqual(code, 0)
                fid = out.strip()
                stored = ledger.read_rows(folder / 'findings.tsv', ledger.FINDING_COLUMNS)
                self.assertEqual([(r['source'], r['source_type']) for r in stored], [(source, 'texto')])
                code, out, _ = self.cli_finding(folder, ['list', '--person', 'I9189'])
                self.assertEqual(code, 0)
                self.assertIn(f'\t{source}\ttexto\tindicio\t', out)
                code, _, error = self.cli_finding(folder, command + ['--source', source, '--source-type', 'texto'])
                self.assertEqual(code, 2)
                self.assertIn(f'already recorded as {fid}', error)
                # An older row carrying the alias must not change its stable ID or get a duplicate.
                file = folder / 'findings.tsv'
                historical = alias + '-followup-sweep-verify'
                alias_id = ledger.finding_id('i9189', historical, 'ficha de orientación sintética')
                file.write_text(file.read_text().replace(f'\t{source}\t', f'\t{historical}\t').replace(fid, alias_id))
                states = folder / 'findings-states.tsv'
                states.write_text(states.read_text().replace(fid, alias_id))
                code, _, error = self.cli_finding(folder, command + ['--source', source])
                self.assertEqual(code, 2)
                self.assertIn(f'already recorded as {alias_id}', error)

    def test_editing_type_or_state_does_not_upgrade_either_orientation_source(self):
        for source in ('registro-civil-cl-orientacion', 'cementerio-sara-braun-orientacion'):
            with self.subTest(source=source), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                code, out, _ = self.cli_finding(folder, ['add', '--person', 'I9189', '--source', source,
                                             '--finding', 'ficha de orientación sintética'])
                self.assertEqual(code, 0)
                fid = out.strip()
                file = folder / 'findings.tsv'
                file.write_text(file.read_text().replace('\ttexto\t', '\tacta\t')
                                .replace(f'\t{source}\t', f'\t{source}-verify-followup-sweep\t'))
                states = folder / 'findings-states.tsv'
                with states.open('a') as f:
                    f.write(f'{fid}\tconfirmado\t2000-01-01\tfixture\t\tfalso-localizador.pdf\n')
                before = states.read_bytes()
                code, _, error = self.cli_finding(folder, ['set-estado', '--id', fid, '--estado', 'confirmado',
                                                          '--evidence', 'sigue-siendo-orientacion.pdf'])
                self.assertEqual(code, 2)
                self.assertIn('orientation findings cannot be confirmed', error)
                code, listed, _ = self.cli_finding(folder, ['list', '--estado', 'confirmado'])
                self.assertEqual(code, 0)
                self.assertNotIn(fid, listed)
                code, listed, _ = self.cli_finding(folder, ['list', '--estado', 'indicio', '--sin-evidencia', '--no-acta'])
                self.assertEqual(code, 0)
                self.assertIn(fid, listed)
                self.assertNotIn('falso-localizador', listed)
                self.assertEqual(states.read_bytes(), before)

    def test_actual_separate_primary_source_still_allows_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            code, out, _ = self.cli_finding(folder, ['add', '--person', 'I9189', '--source', 'familysearch',
                                      '--finding', 'acta ficticia cotejada para regresión', '--source-type', 'acta'])
            self.assertEqual(code, 0)
            fid = out.strip()
            code, _, _ = self.cli_finding(folder, ['set-estado', '--id', fid, '--estado', 'confirmado',
                                                  '--evidence', 'acta-sintetica.pdf'])
            self.assertEqual(code, 0)
            code, listed, _ = self.cli_finding(folder, ['list', '--estado', 'confirmado'])
            self.assertEqual(code, 0)
            self.assertIn('\tfamilysearch\tacta\tconfirmado\t', listed)

    def test_manual_synthetic_request_uses_existing_due_without_turning_into_act(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'synthetic.tsv'
            base = ['--ledger', str(target), 'request']
            with redirect_stdout(StringIO()) as created:
                self.assertEqual(ledger.main(base + ['add', '--person', 'I9188', '--archive', 'Archivo de Ejemplo',
                                 '--channel', 'form', '--thread', 'synthetic-case', '--sent', '2000-01-01',
                                 '--status', 'sent', '--next-date', '2000-02-02',
                                 '--note', 'otro-ejemplar: consulta de orientación']), 0)
            self.assertEqual(created.getvalue().strip(), 'rq-1')
            with redirect_stdout(StringIO()) as early:
                self.assertEqual(ledger.main(base + ['due', '--on', '2000-02-01']), 0)
            with redirect_stdout(StringIO()) as due:
                self.assertEqual(ledger.main(base + ['due', '--on', '2000-02-02']), 0)
            self.assertNotIn('rq-1', early.getvalue())
            self.assertIn('rq-1', due.getvalue())
            self.assertFalse(target.exists())

    def test_standard_missing_acts_still_uses_existing_request_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'gaps.json'
            path.write_text(json.dumps({'schema_version': 1, 'people': [], 'couples': []}))
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(plan.main([str(path)]), 0)
        self.assertEqual(json.loads(output.getvalue())['requests'], [])
