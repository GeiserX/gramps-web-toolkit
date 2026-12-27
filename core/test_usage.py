"""The notes the toolkit leaves while it is used: what it writes, and that a state directory that cannot be
written never changes what the command does. Invented book names and years."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gwt_core import usage


class Notes(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='gwt-usage-')
        self.env = mock.patch.dict(os.environ, {'GWT_STATE_DIR': self.dir})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def lines(self, name):
        return Path(self.dir, name).read_text(encoding='utf-8').splitlines()

    def test_a_catalogue_that_disagrees_with_the_readings_is_noted_with_its_years_and_images(self):
        usage.catalogue('Zorvalo 3 item 11', '1743-1746', '1743-1750', [290], 'ark:/1')
        row = self.lines('catalogue.tsv')[0].split('\t')
        self.assertEqual(row[1:], ['span', 'Zorvalo 3 item 11', '1743-1746', '1743-1750', '290', 'ark:/1'])

    def test_a_failure_and_a_timing_are_noted_without_the_data_it_worked_on(self):
        usage.problem('gwt-books next', 'bad date')
        usage.timing('gwt-books next', 0.25)
        self.assertEqual(self.lines('problems.tsv')[0].split('\t')[1:], ['gwt-books next', 'bad date'])
        row = self.lines('usage.tsv')[0].split('\t')
        self.assertEqual(row[1], 'gwt-books next')
        self.assertEqual(row[2], '0.250')

    def test_a_state_directory_that_cannot_be_written_never_raises(self):
        with mock.patch('os.open', side_effect=OSError('read-only')):  # the note opens its file with os.open, mode 0600
            usage.catalogue('Quirell 1', '1700-1701', '1700-1702')
            usage.problem('gwt-books books', 'boom')
            usage.timing('gwt-books books', 0.1)

    def test_a_command_being_timed_is_noted_and_a_failure_is_noted_too(self):
        with self.assertRaises(SystemExit):
            with usage.timed('gwt-books status'):
                raise SystemExit('the log is not a log')
        self.assertEqual(self.lines('problems.tsv')[0].split('\t')[1:],
                         ['gwt-books status', 'SystemExit'], 'the type of the failure, never its message')
        self.assertEqual(len(self.lines('usage.tsv')), 1)

    def test_a_command_that_ends_well_is_timed_and_not_a_failure(self):
        with usage.timed('gwt-books books'):
            pass
        self.assertEqual(len(self.lines('usage.tsv')), 1)
        self.assertFalse(Path(self.dir, 'problems.tsv').exists(), 'nothing failed')
