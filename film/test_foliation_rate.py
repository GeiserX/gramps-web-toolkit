"""gwt-film: a book that does not show one folio per image. Invented anchors."""
import unittest

import gwt_film as F


class Rate(unittest.TestCase):
    def test_a_regular_book_is_silent(self):
        self.assertIsNone(F.foliation_warning([(1, 'r', 5), (21, 'r', 25), (41, 'r', 45)]))

    def test_a_changing_rate_is_reported(self):
        warning = F.foliation_warning([(1, 'r', 1), (41, 'r', 11), (69, 'r', 21)])
        self.assertIn('4.0 between f.1 and f.41', warning)
        self.assertIn('2.8 between f.41 and f.69', warning)

    def test_extrapolation_uses_the_measured_rate(self):
        found = F.candidates([(1, 'r', 1), (41, 'r', 11)], 81, 'r')
        self.assertEqual(found[0][0], 21)
        self.assertIn('4.0 folios per image', found[0][1])


if __name__ == '__main__':
    unittest.main()
