"""One number check for the film tools: ASCII digits only."""
import unittest
from gwt_digits import ascii_digits


class Digits(unittest.TestCase):
    def test_a_plain_number_is_a_number(self):
        self.assertTrue(ascii_digits('0'))
        self.assertTrue(ascii_digits('1781'))

    def test_a_superscript_is_not_a_number(self):
        # str.isdigit() says yes and int() raises: an image number never looks like this
        self.assertTrue('²'.isdigit())
        self.assertFalse(ascii_digits('²'))

    def test_digits_of_another_script_are_not_a_number(self):
        # int() takes them, which turns an Arabic-Indic image number into a different one without saying so
        self.assertTrue('١٢٣'.isdigit())
        self.assertFalse(ascii_digits('١٢٣'))

    def test_empty_and_mixed_are_not_numbers(self):
        for value in ('', '  ', '12a', 'a12', '1.2', None, 12):
            self.assertFalse(ascii_digits(value), value)
