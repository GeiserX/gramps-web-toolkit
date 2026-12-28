"""gwt-acts: the opening date of an act against the date of its body. Invented dates."""
import unittest

import gwt_acts as A


class OpeningDate(unittest.TestCase):
    def test_two_months_are_reported_and_a_coarser_one_that_agrees_is_not(self):
        warning = A.date_drift({'opening_date': '1735-12', 'date_iso': '1735-11-03'})
        self.assertIn('differs from date_iso 1735-11-03', warning[0])
        self.assertEqual(A.date_drift({'opening_date': '1735-11', 'date_iso': '1735-11-03'}), [])
        self.assertEqual(A.date_drift({'date_iso': '1735-11-03'}), [])
        self.assertIn('not a date', A.date_drift({'opening_date': 'dec', 'date_iso': '1735'})[0])


if __name__ == '__main__':
    unittest.main()
