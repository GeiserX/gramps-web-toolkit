import contextlib
import io
import json
import unittest
from unittest.mock import patch

import gwt_leads as leads


class ChileHistoricalPlacesTests(unittest.TestCase):
    command = ['archives', 'chile-historical-places']

    def test_cli_prints_manual_offline_reference_without_tree_or_network(self):
        output = io.StringIO()
        with patch('builtins.open', side_effect=AssertionError('read')), \
             patch('socket.create_connection', side_effect=AssertionError('connect')), \
             patch.object(leads, 'place_hints_main', side_effect=AssertionError('place-hints')), \
             contextlib.redirect_stdout(output):
            self.assertEqual(leads.main(self.command), 0)
        result = json.loads(output.getvalue())
        self.assertIs(result['manual_only'], True)
        self.assertIs(result['online'], False)
        self.assertIs(result['rewrites_places'], False)

    def test_ancud_preserves_original_label_and_rename_date(self):
        row, *_ = leads.chile_historical_places_reference()['names']
        self.assertEqual({key: row[key] for key in ('label', 'place', 'kind', 'date_kind', 'date')},
                         {'label': 'San Carlos de Chiloé', 'place': 'Ancud', 'kind': 'renaming',
                          'date_kind': 'renamed_on', 'date': '1834-07-04'})
        self.assertEqual(row['sources'], ['https://www.ancud.cl/historia-de-ancud/',
                         'https://coleccion.bcentral.cl/contenido/-/detalle/plaza-de-san-carlos-de-chilo-c3-a9'])
        self.assertNotIn('end_date', row)

    def test_magallanes_is_only_resolved_in_the_exact_decree_label(self):
        _, city, bare = leads.chile_historical_places_reference()['names']
        self.assertEqual((city['label'], city['place'], city['kind'], city['date_kind'], city['date']),
                         ('Magallanes (Punta Arenas)', 'Punta Arenas', 'decree_city_label',
                          'decree_effective_from', '1928-02-01'))
        self.assertEqual((bare['label'], bare['kind'], bare['place']), ('Magallanes', 'ambiguous', None))
        self.assertNotIn('date', bare)
        self.assertEqual(city['sources'], ['https://www.bcn.cl/leychile/navegar?idNorma=5656'])

    def test_administrative_reference_is_not_a_current_jurisdiction(self):
        (row,) = leads.chile_historical_places_reference()['jurisdictions']
        self.assertEqual((row['label'], row['capital'], row['departments']),
                         ('Provincia de Chiloé', 'Puerto Montt', ['Llanquihue', 'Ancud', 'Castro']))
        self.assertEqual((row['date_kind'], row['date'], row['end_date']),
                         ('decree_effective_from', '1928-02-01', None))
        self.assertIn('no jurisdicción parroquial ni cobertura', row['note'])
        self.assertEqual(row['sources'], ['https://www.bcn.cl/leychile/navegar?idNorma=5656'])

    def test_cli_does_not_echo_extra_arguments(self):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            self.assertEqual(leads.main(self.command + ['Almarzo']), 2)
        self.assertEqual(output.getvalue(), '')
        self.assertEqual(errors.getvalue(), 'gwt-leads archives chile-historical-places: no acepta argumentos\n')
