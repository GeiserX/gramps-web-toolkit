import csv
import io
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout

import gwt_estimated_batch as B
import gwt_report as R
from test_estimated_years import Tree


class AgeSource(unittest.TestCase):
    def test_json_and_csv_cite_the_burial_that_supplied_age_not_the_cited_death(self):
        t = Tree()
        t.ev('d', 'Death', 1860, cited=True)
        t.ev('b', 'Burial', 1861, age='65')
        t.T['events']['b']['gramps_id'] = 'E-BURIAL'
        t.cite()
        t.person('x', ['d', 'b'])
        with tempfile.TemporaryDirectory() as folder:
            dump = Path(folder) / 'dump.json'
            dump.write_text(json.dumps({k: list(v.values()) for k, v in t.T.items()}))
            outputs = []
            for flags in ([], ['--csv-dir', folder]):
                with redirect_stdout(io.StringIO()) as stream:
                    self.assertEqual(R.main(['estimated-batch', str(dump), *flags]), 0)
                outputs.append(stream.getvalue())
            self.assertEqual(outputs[0], outputs[1])
            row, = json.loads(outputs[0])['rows']
            self.assertEqual((row['rule'], row['birth_year'], row['sources']), ('age-in-act', 1796, ['E-BURIAL']))
            with (Path(folder) / 'lote-001.csv').open(newline='') as file:
                exported, = csv.DictReader(file)
            self.assertEqual((exported['regla'], exported['anio_estimado'], exported['id_evento']),
                             ('age-in-act', '1796', 'E-BURIAL'))

    def test_age_rule_keeps_reference_order_and_the_selected_event_handle(self):
        t = Tree()
        t.ev('b', 'Burial', 1861, age='65')
        t.ev('d', 'Death', 1860, cited=True, age='65')
        t.person('x', ['b', 'd'])
        row, = B.report(t.T, 'high')['rows']
        self.assertEqual((row['birth_year'], row['sources']), (1796, ['b']))
        t.T['people']['x']['event_ref_list'].reverse()
        row, = B.report(t.T, 'high')['rows']
        self.assertEqual((row['birth_year'], row['sources']), (1795, ['d']))

    def test_an_uncited_death_does_not_get_exported_merely_because_burial_supports_the_estimate(self):
        t = Tree()
        t.ev('d', 'Death', 1860)
        t.ev('b', 'Burial', 1861, cited=True, age='65')
        t.cite()
        t.person('x', ['d', 'b'])
        rows = B.report(t.T)['rows']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['sources'], ['b'])
        self.assertEqual(B.server_rows(t.T, rows), [])

    def test_age_without_a_date_does_not_borrow_a_date_or_change_fallback(self):
        t = Tree()
        t.ev('d', 'Death', age='50')
        t.ev('b', 'Burial', 1861, age='65')
        t.person('x', ['d', 'b'])
        row, = B.report(t.T)['rows']
        self.assertEqual((row['rule'], row['birth_year'], row['sources']), ('event-25', 1836, ['b']))

    def test_baptism_still_beats_an_age_and_private_people_stay_out(self):
        t = Tree()
        t.ev('d', 'Death', 1860, cited=True, age='65')
        t.ev('b', 'Baptism', 1797)
        t.person('x', ['d', 'b'])
        row, = B.report(t.T)['rows']
        self.assertEqual((row['rule'], row['birth_year'], row['sources']), ('baptism', 1797, ['b']))
        t.T['people']['x']['private'] = True
        self.assertEqual(B.report(t.T)['rows'], [])
