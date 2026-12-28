import tempfile
import unittest
from pathlib import Path

import gwt_act_packet as A


class NameStates(unittest.TestCase):
    def check(self, **extra):
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'i.jpg').write_bytes(b'\xff\xd8\xff image')
            Path(d, 'c.jpg').write_bytes(b'\xff\xd8\xff crop')
            row = dict(person='I0001', date='1850', type='birth', image='i.jpg', crop='c.jpg',
                       reading_1='Ana Demo', reader_1='a', reading_2='Ana Demo', reader_2='b', **extra)
            return A.check_row(row, d)

    def test_an_illegible_surname_is_recorded_and_makes_the_act_uncertain(self):
        record = self.check(given_state='legible', surname_state='Illegible', review='approved', reviewer='c')
        self.assertEqual(record['surname_state'], 'illegible')
        self.assertNotIn('given_state', record)
        self.assertTrue(record['uncertain'])
        self.assertIn('surname_illegible', record['warnings'])
        self.assertIn('approval_ignored_conflict_or_uncertain', record['warnings'])

    def test_no_state_changes_nothing(self):
        record = self.check()
        self.assertEqual((record['uncertain'], record['warnings']), (False, ''))

    def test_an_unknown_state_is_refused(self):
        with self.assertRaises(A.PacketError):
            self.check(surname_state='maybe')

    def test_the_columns_are_accepted_in_the_header(self):
        A._check_header(A.REQUIRED + ['given_state', 'surname_state'])


if __name__ == '__main__':
    unittest.main()
