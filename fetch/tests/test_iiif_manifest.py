"""Shared ordering is independent of any archive, HTTP client, or access policy."""
import unittest

from gwt_fetch.iiif_manifest import ordered_canvases


class ManifestOrderTest(unittest.TestCase):
    def test_presentation_2_and_3_preserve_original_rows_and_order(self):
        rows = [{'label': 'folio 88', 'private': True}, {'label': 'unnumbered'}]
        p2 = {'sequences': [{'canvases': rows}]}
        self.assertEqual(ordered_canvases(p2, require_one_sequence=True), (2, rows))
        self.assertIs(ordered_canvases(p2)[1], rows)
        self.assertEqual(ordered_canvases({'items': rows}), (3, rows))

    def test_start_and_nested_ranges_do_not_change_the_presentation_3_ordinal(self):
        root = 'https://fixtures.example.invalid/folio'
        rows = [
            {'id': f'{root}/canvas/{i}', 'type': 'Canvas', 'label': {'none': [label]}}
            for i, label in enumerate(('Cubierta', 'Sin foliar', '8v'), start=1)
        ]
        first, second, third = [{'id': row['id'], 'type': 'Canvas'} for row in rows]
        doc = {'id': f'{root}/manifest', 'type': 'Manifest', 'items': rows,
               'start': third,
               'structures': [{'id': f'{root}/range/1', 'type': 'Range',
                               'items': [third, {'id': f'{root}/range/2', 'type': 'Range',
                                                 'items': [second, first]}]}]}
        major, ordered = ordered_canvases(doc)
        self.assertEqual(major, 3)
        self.assertEqual([row['id'] for row in ordered], [first['id'], second['id'], third['id']])
        self.assertEqual(ordered[2]['label'], {'none': ['8v']})

    def test_strict_sequence_rejects_ambiguity_without_changing_legacy(self):
        rows = [{'id': 'first'}]
        p2 = {'sequences': [{'canvases': rows}, {'canvases': [{'id': 'second'}]}]}
        self.assertEqual(ordered_canvases(p2), (2, rows))
        self.assertEqual(ordered_canvases({'sequences': []}), (2, []))
        for bad in (p2['sequences'], [], None, 'seq', [None], {'canvases': rows}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ordered_canvases({'sequences': bad}, require_one_sequence=True)
