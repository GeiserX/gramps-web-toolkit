"""The public source sheets stay in step with the shipped registry."""
import os
import unittest

import gwt_ledger as L

DOC = os.path.join(os.path.dirname(__file__), '..', 'docs', 'source-sheets.md')


def sheet_rows():
    """The (id, kind) pairs of the sheet's summary table."""
    with open(DOC, encoding='utf-8') as f:
        for line in f:
            if line.startswith('| `'):
                cells = [c.strip() for c in line.split('|')]
                yield cells[1].strip('`'), cells[2]


class SourceSheets(unittest.TestCase):
    def test_sheet_ids_are_registry_ids_with_the_same_kind(self):
        reg = L.load_registry()
        rows = list(sheet_rows())
        self.assertTrue(rows, 'no sheet rows found; is the summary table intact?')
        for sid, kind in rows:
            self.assertEqual(reg.lookup(sid), sid, f'{sid}: not a canonical id of the registry')
            row = reg.row(sid)
            self.assertIsNotNone(row, f'{sid}: no registry row')
            self.assertEqual(row.get('kind'), kind, f'{sid}: sheet kind differs from the registry')

    def test_every_sheet_id_has_a_public_reference(self):
        with open(DOC, encoding='utf-8') as f:
            text = f.read()
        for sid, _kind in sheet_rows():
            self.assertIn('## %s' % sid, text, f'{sid}: no sheet section')
            section = text.split('## %s' % sid, 1)[1].split('\n## ', 1)[0]
            self.assertIn('http', section, f'{sid}: no public reference in its sheet')


if __name__ == '__main__':
    unittest.main()
