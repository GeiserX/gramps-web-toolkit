from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import unittest
from unittest.mock import patch

import gwt_leads as L


URL = 'https://www.chileatiende.gob.cl/fichas/4682'
ARGV = ['archives', 'chile-marriage']


def row(**changes):
    return dict(dict(archive='Registro Civil e Identificación', names=['chile', 'chili'],
                     match_level='country', record_types=frozenset({'marriage'}),
                     access='browser', url=URL), **changes)


class ChileMarriageReferenceTest(unittest.TestCase):
    def test_shipped_reference_is_a_manual_hint_without_network_or_tree(self):
        with (redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err,
              patch('socket.socket', side_effect=AssertionError('network')),
              patch('socket.getaddrinfo', side_effect=AssertionError('DNS')),
              patch.object(L, 'load', side_effect=AssertionError('tree'))):
            code = L.main(ARGV)
        self.assertEqual((code, err.getvalue()), (0, ''))
        self.assertEqual(json.loads(out.getvalue()), {
            'country': 'CL', 'record_type': 'marriage', 'archive': 'Registro Civil e Identificación',
            'kind': 'official_reference', 'access': 'browser', 'url': URL,
            'manual_only': True, 'online': False, 'historical_availability': 'unverified',
        })

    def test_exact_reference_rejects_absence_ambiguity_and_mixed_records(self):
        for rows in ([], [row(archive='Otro archivo')], [row(), row()],
                     [row(record_types={'birth'})], [row(record_types={'marriage', 'birth'})]):
            with self.subTest(rows=rows), self.assertRaises(L.BadInput):
                L.chile_marriage_reference(rows)

    def test_rejects_unexpected_url_country_or_access(self):
        for changes in (dict(url=URL + '?record=Example'), dict(url='http' + URL[5:]),
                        dict(url='https://www.chileatiende.gob.cl/fichas/679'),
                        dict(access='online'), dict(match_level='region'), dict(names=['argentina'])):
            with self.subTest(changes=changes), self.assertRaises(L.BadInput):
                L.chile_marriage_reference([row(**changes)])

    def test_bad_catalogue_and_extraneous_args_emit_no_reference_or_private_input(self):
        for args, rows in ((ARGV, []), (ARGV + ['--name', 'Invented sensitive value'], [row()]),
                           (ARGV + ['--help', 'Invented sensitive value'], [row()])):
            with (self.subTest(args=args), patch.object(L, 'read_catalogue', return_value=rows) as read,
                  redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err):
                try:
                    code = L.main(args)
                except SystemExit as exc:
                    code = exc.code
                self.assertEqual(code, 2)
                self.assertEqual(out.getvalue(), '')
                self.assertNotIn('Invented sensitive value', err.getvalue())
                if args != ARGV:
                    read.assert_not_called()

    def test_marriage_stays_out_of_the_automatic_gap_catalogue(self):
        tree = {'places': {'x': {'handle': 'x', 'name': {'value': 'Chile'}}}}
        event = {'type': {'string': 'Marriage'}, 'place': 'x', 'date': {'dateval': [0, 0, 1900, False]}}
        self.assertEqual(L.catalogue_hints(tree, event, {}, L.load_catalogue('builtin:cl')), ([], []))
