"""Stone dates that are not in one of the three plain forms still give their year. Invented dates."""
import unittest

import gwt_graves as G


class WrittenDates(unittest.TestCase):
    def test_a_date_with_a_qualifier_gives_its_year(self):
        for text in ('c. 1815', 'ca 1815', 'abt 1815', 'about 1815', 'circa 1815', 'bef. 1815', 'hacia 1815',
                     'vers 1815', 'c.1815'):
            with self.subTest(text=text):
                self.assertEqual(G.parse_date(text), '1815')

    def test_a_date_written_in_words_gives_its_year(self):
        for text in ('Jan 18, 1815', 'January 18, 1815', '18 de enero de 1815', '18 février 1815', 'août 1815',
                     '18th of March 1815', 'le 3 décembre 1815'):
            with self.subTest(text=text):
                self.assertEqual(G.parse_date(text), '1815')

    def test_a_month_with_an_accent_is_still_a_month(self):
        self.assertEqual(G.parse_date('18 décembre 1815'), '1815-12-18')
        self.assertEqual(G.parse_date('décembre 1815'), '1815')

    def test_the_plain_forms_are_read_as_before(self):
        self.assertEqual(G.parse_date('18 Jan 1815'), '1815-01-18')
        self.assertEqual(G.parse_date('18 ene. 1815'), '1815-01-18')
        self.assertEqual(G.parse_date('Jan 1815'), '1815')
        self.assertEqual(G.parse_date('1815'), '1815')
        self.assertEqual(G.parse_date('1920-8-4'), '1920-08-04')
        self.assertEqual(G.parse_date('31 Feb 1815'), '1815')
        self.assertEqual(G.parse_date('18 Xxx 1815'), '1815')
        self.assertEqual(G.parse_date('18 Jan 1815 (aged 53)'), '1815-01-18')

    def test_numbers_that_are_not_a_date_give_nothing(self):
        for text in ('45/13/1773', '13/45/1773', '18-01-1815', '18.01.1815', '1815 1816', '18151', '181', '0'):
            with self.subTest(text=text):
                self.assertEqual(G.parse_date(text), '')

    def test_two_years_are_not_one_date(self):
        for text in ('1815-1820', '1815–1820', 'between 1815 and 1820', '1815 or 1816', 'c. 1815/16', 'abt 1815-20',
                     'Jan 1815 - Feb 1816'):
            with self.subTest(text=text):
                self.assertEqual(G.parse_date(text), '')

    def test_a_long_number_beside_the_year_is_not_a_day(self):
        self.assertEqual(G.parse_date('plot 204, 1815'), '')
        self.assertEqual(G.parse_date('ref 20415 of 1815'), '')

    def test_words_with_no_year_give_nothing(self):
        for text in ('unknown', 'Jan 18', 'c.', ''):
            with self.subTest(text=text):
                self.assertEqual(G.parse_date(text), '')


if __name__ == '__main__':
    unittest.main()
