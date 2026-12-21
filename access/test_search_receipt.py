import contextlib
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import gwt_access as tool

# Source checkouts and installed wheels both use the existing negative judge.
KINSHIP = Path(__file__).resolve().parents[1] / 'kinship'
if KINSHIP.is_dir():
    sys.path.insert(0, str(KINSHIP))


class ReceiptTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cov = self.root / 'private-source.tsv'
        self.cut = self.root / 'private-observation.json'
        self.data = {'schema_version': 1, 'checked': '2031-01-20',
                     'scope': {'archive': 'Portal-A', 'dataset': 'private-edition', 'version': None,
                               'parish': 'Invented Village', 'record_type': 'burial', 'year_from': 1724, 'year_to': 1726},
                     'index': {'state': 'zero', 'control': 'unverified'},
                     'original': {'state': 'not-opened', 'location': None, 'reading_date': None, 'negative': None}}
        self.location = {'archive': 'Portal-A', 'parish': 'Invented Village', 'record_type': 'burial',
                         'year_from': 1724, 'year_to': 1725, 'register': 'tomo-ficticio'}
        self.rows = [('Portal-B', 'Invented Village', 'burial', '1724', '1726', 'online', 'private-ref', '2031-01-10'),
                     ('Portal-A', 'Invented Village', 'burial', '1725', '1726', 'restricted', 'private-ref', '2031-01-15'),
                     ('Portal-A', 'Invented Village', 'burial', '1726', '1726', 'online', 'private-ref2', '2031-01-16')]

    def run_cli(self, *extra):
        self.cut.write_text(json.dumps(self.data), encoding='utf-8')
        self.cov.write_text('\t'.join(tool.COVERAGE_COLS)+'\n' + '\n'.join('\t'.join(r) for r in self.rows)+'\n',
                            encoding='utf-8')
        before = [p.read_bytes() for p in (self.cov, self.cut)]
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            try:
                code = tool.main(['search-receipt', '--coverage', str(self.cov), '--observation', str(self.cut), *extra])
            except SystemExit as failure:
                code = failure.code
        self.assertEqual(before, [p.read_bytes() for p in (self.cov, self.cut)])
        self.assertCountEqual(list(self.root.iterdir()), [self.cov, self.cut])
        return code, out.getvalue(), err.getvalue()

    def test_zero_unverified_does_not_borrow_coverage_from_other_archive_or_become_negative(self):
        code, output, err = self.run_cli()
        self.assertEqual((code, err), (0, ''))
        receipt = json.loads(output)
        self.assertEqual(receipt['index_assessment'], 'zero-coverage-unverified')
        self.assertEqual(receipt['coverage_years'], [
            {'year': 1724, 'status': 'unknown', 'checked_dates': []},
            {'year': 1725, 'status': 'restricted', 'checked_dates': ['2031-01-15']},
            {'year': 1726, 'status': 'conflict', 'checked_dates': ['2031-01-15', '2031-01-16']}])
        self.assertEqual(receipt['original_state'], 'not-opened')
        self.assertIsNone(receipt['original_negative_quality'])
        self.assertIsNone(receipt['record_absent'])
        for private in ('Portal-A','private-edition','Invented Village','private-ref',str(self.cov)):
            self.assertNotIn(private, output + err)

    def test_index_control_only_upgrades_the_index_observation(self):
        self.data['index']['control'] = 'same-scope-verified'
        self.data['original'].update(state='opened', location=self.location)
        result = json.loads(self.run_cli()[1])
        self.assertEqual(result['index_assessment'], 'zero-index-only')
        self.assertEqual(result['original_state'], 'opened')
        self.assertIsNone(result['original_negative_quality'])
        self.assertIsNone(result['record_absent'])

    def test_explicit_original_reading_uses_existing_negative_quality_with_exact_ranges(self):
        assessment = dict(registro='tomo-ficticio', rango='ims 1-2', rango_leido='ims 1-2',
                          metodo='lectura manual', variantes='Apellidos ficticios', actos_leidos='si',
                          sin_error='2', fecha='2031-01-20', no_cubierto='', resultado='no aparece')
        self.data['original'] = {'state': 'opened', 'location': self.location, 'reading_date': None,
                                 'negative': {'location': deepcopy(self.location), 'row': assessment}}
        self.assertEqual(self.run_cli()[0], 2)
        self.data['original'].update(state='read', reading_date='2031-01-20')
        self.assertEqual(json.loads(self.run_cli()[1])['original_negative_quality'], 'firm-for-declared-range')
        assessment['rango_leido'] = 'ims 2-3'
        self.assertEqual(json.loads(self.run_cli()[1])['original_negative_quality'], 'partial-for-declared-range')
        assessment['rango_leido'] = 'ims 1-2'
        assessment['fecha'] = '2031-01-21'
        self.assertEqual(self.run_cli()[0], 2)
        assessment['fecha'] = '2031-01-19'
        self.assertEqual(self.run_cli()[0], 2)
        self.data['original']['reading_date'] = assessment['fecha']
        self.assertEqual(self.run_cli()[0], 0)
        assessment['registro'] = 'other-private-register'
        self.assertEqual(self.run_cli()[0], 2)
        assessment['registro'] = self.location['register']
        self.data['original']['negative']['location']['archive'] = 'Portal-B'
        self.assertEqual(self.run_cli()[0], 2)
        self.data['original']['negative']['location'] = deepcopy(self.location)
        del assessment['rango_leido']
        self.assertEqual(self.run_cli()[0], 2)

    def test_located_identifies_the_original_but_does_not_assert_access_or_reading(self):
        self.data['original'].update(state='located', location=self.location)
        code, out, err = self.run_cli()
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(json.loads(out)['original_state'], 'located')
        self.assertIsNone(json.loads(out)['original_negative_quality'])
        self.assertNotIn(self.location['register'], out)
        self.data['original']['reading_date'] = '2031-01-20'
        self.assertEqual(self.run_cli()[0], 2)
        self.data['original']['reading_date'] = None
        self.data['original']['location'] = None
        self.assertEqual(self.run_cli()[0], 2)

    def test_location_must_match_the_declared_place_type_and_span(self):
        self.data['original'].update(state='read', location=self.location, reading_date='2031-01-18')
        for key, value in [('archive', ''), ('parish', 'Other Village'),
                           ('record_type', 'marriages'), ('year_from', 1723), ('year_to', 1905),
                           ('year_to', 1723), ('year_from', True)]:
            with self.subTest(key=key, value=value):
                self.data['original']['location'] = dict(self.location, **{key: value})
                self.assertEqual(self.run_cli(), (2, '', 'gwt-access search-receipt: invalid or unreadable input\n'))

    def test_index_and_original_can_have_separate_provenance(self):
        other = dict(self.location, archive='Fictional-Original-Custodian')
        self.data['original'].update(state='located', location=other)
        code, out, err = self.run_cli()
        self.assertEqual((code, err), (0, ''))
        result = json.loads(out)
        self.assertEqual(result['original_state'], 'located')
        self.assertEqual(result['coverage_years'][0]['status'], 'unknown')
        self.assertNotIn(other['archive'], out)
        row = dict(registro=other['register'], rango='ims 1-2', rango_leido='ims 1-2',
                   metodo='lectura manual', variantes='Apellidos ficticios', actos_leidos='si',
                   sin_error='2', fecha='2031-01-18', no_cubierto='', resultado='no aparece')
        self.data['original'].update(state='read', reading_date=row['fecha'],
                                     negative={'location': deepcopy(other), 'row': row})
        self.assertEqual(json.loads(self.run_cli()[1])['original_negative_quality'], 'firm-for-declared-range')
        self.data['original']['negative']['location']['archive'] = self.data['scope']['archive']
        self.assertEqual(self.run_cli(), (2, '', 'gwt-access search-receipt: invalid or unreadable input\n'))

    def test_unopened_or_blocked_material_cannot_have_negative_or_succeeded_control(self):
        self.data['original']['negative'] = {}
        self.assertEqual(self.run_cli(), (2, '', 'gwt-access search-receipt: invalid or unreadable input\n'))
        self.data['original']['negative'] = None
        self.data['index'] = {'state': 'blocked', 'control': 'same-scope-verified'}
        self.assertEqual(self.run_cli()[0], 2)

    def test_unusable_source_date_or_scope_is_not_echoed(self):
        self.assertEqual(self.run_cli('--fictional-private-marker'),
                         (2, '', 'gwt-access search-receipt: invalid arguments\n'))
        self.data['checked'] = '2031-02-31'
        self.assertEqual(self.run_cli()[0], 2)
        self.data['checked'] = '2031-01-20'
        self.data['scope']['year_from'] = True
        self.assertEqual(self.run_cli()[0], 2)
