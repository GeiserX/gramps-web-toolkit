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

    def test_strict_sequence_rejects_ambiguity_without_changing_legacy(self):
        rows = [{'id': 'first'}]
        p2 = {'sequences': [{'canvases': rows}, {'canvases': [{'id': 'second'}]}]}
        self.assertEqual(ordered_canvases(p2), (2, rows))
        self.assertEqual(ordered_canvases({'sequences': []}), (2, []))
        for bad in (p2['sequences'], [], None, 'seq', [None], {'canvases': rows}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ordered_canvases({'sequences': bad}, require_one_sequence=True)
