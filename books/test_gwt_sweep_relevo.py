"""gwt-sweep relevo: the handoff between readers, from the sweep state and the log. Every book is invented."""
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO

import gwt_sweep as S

LOG_HEADER = 'book\timage\tdate\tnote\tseen\n'


class RelevoTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.state = os.path.join(self._dir.name, 'barrido.json')
        self.log = os.path.join(self._dir.name, 'libros.tsv')
        with open(self.log, 'w', encoding='utf-8') as fh:
            fh.write(LOG_HEADER + 'DEMO-1\t1\t1688-01-15\t-\t\n' + 'DEMO-1\t10\t1692-03-02\tbautismos\t\n')

    def tearDown(self):
        self._dir.cleanup()

    def sweep(self, done, total=40, first=1):
        with open(self.state, 'w', encoding='utf-8') as fh:
            json.dump({'books': {'DEMO-1': {'total': total, 'first': first, 'done': done}}, 'pause': None}, fh)

    def run_relevo(self, *argv):
        out = StringIO()
        with redirect_stdout(out):
            S.main(['--state', self.state, 'relevo', '--book', 'DEMO-1', '--log', self.log, *argv])
        return out.getvalue()

    def test_it_says_the_last_view_what_is_missing_and_what_not_to_repeat(self):
        self.sweep(list(range(1, 11)) + [14])
        out = self.run_relevo()
        self.assertIn('11 of 40 views done (1-40)', out)
        self.assertIn('last view read: 10 (1692-03-02), acts: bautismos', out)
        self.assertIn('already read, do not repeat: 1 = 1688-01-15 (-); 10 = 1692-03-02 (bautismos)', out)
        self.assertIn('still to read: 11-13,15-40', out)

    def test_a_dated_view_not_yet_read_is_not_in_the_do_not_repeat_list(self):
        self.sweep(list(range(1, 10)))  # 10 has a date but the sweep has not marked it read
        out = self.run_relevo()
        self.assertIn('already read, do not repeat: 1 = 1688-01-15 (-)', out)
        self.assertNotIn('10 = 1692-03-02 (bautismos)', out.split('already read')[1].split('\n')[0])

    def test_dated_views_the_sweep_has_not_read_are_never_called_read(self):
        self.sweep([2, 3])
        with open(self.log, 'w', encoding='utf-8') as fh:
            fh.write(LOG_HEADER + 'DEMO-1\t10\t1692-03-02\tbautismos\t\n' + 'DEMO-1\t20\t1693-01-05\t-\t\n')
        out = self.run_relevo()
        self.assertIn('no dated view has been marked read yet', out)
        self.assertNotIn('last view read', out)
        self.assertNotIn('do not repeat', out)

    def test_the_last_view_read_is_the_last_one_marked_read(self):
        self.sweep(list(range(1, 10)))
        out = self.run_relevo()
        self.assertIn('last view read: 1 (1688-01-15)', out)
        self.assertNotIn('last view read: 10', out)

    def test_with_a_target_it_says_which_window_is_left(self):
        self.sweep(list(range(1, 11)))
        out = self.run_relevo('--target', '1695-06-01')
        self.assertIn('window for 1695-06-01: 11-40', out)

    def test_a_book_with_no_dated_view_says_where_to_start(self):
        self.sweep([1, 2])
        with open(self.log, 'w', encoding='utf-8') as fh:
            fh.write(LOG_HEADER)
        out = self.run_relevo()
        self.assertIn('no view of this book has a date yet', out)
        self.assertIn('still to read: 3-40', out)

    def test_a_book_with_no_sweep_state_says_how_to_start_one(self):
        out = StringIO()
        with redirect_stdout(out):
            S.main(['--state', self.state, 'relevo', '--book', 'DEMO-2', '--log', self.log])
        self.assertIn('no sweep state for this book', out.getvalue())

    def test_nothing_left_says_nothing(self):
        self.sweep(list(range(1, 41)))
        self.assertIn('still to read: nothing', self.run_relevo())


if __name__ == '__main__':
    unittest.main()
