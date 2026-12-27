"""gwt-queue report --limit: 0 or more, checked before the queue is read. The people are invented."""
import contextlib
import io
import os
import tempfile
import unittest

import gwt_queue as Q


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = Q.main(list(argv))
        except SystemExit as stop:
            code = stop.code
    return code, out.getvalue(), err.getvalue()


class ReportLimit(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, 'queue.tsv')
        for n in range(3):
            self.assertEqual(run('--queue', self.path, 'add', '--person', f'Invented Person {n}', '--kind', 'sweep',
                                 '--source', 'example', '--query', f'invented {n}')[0], 0)

    def report(self, *extra):
        code, out, err = run('--queue', self.path, 'report', *extra)
        return code, [line.split('\t')[0] for line in out.splitlines()], err

    def test_a_negative_limit_exits_2_and_prints_nothing(self):
        for value in ('-1', '-3'):
            code, lines, err = self.report('--limit', value)
            self.assertEqual((code, lines), (2, []))
            self.assertIn(f'argument --limit: must be 0 or more, not {value}', err)

    def test_zero_prints_the_counts_only(self):
        self.assertEqual(self.report('--limit', '0'), (0, ['due', '...', 'waiting', 'failed'], ''))

    def test_a_positive_limit_and_the_default_list_the_tasks(self):
        self.assertEqual(self.report('--limit', '2')[1], ['due', 'q1', 'q2', '...', 'waiting', 'failed'])
        self.assertEqual(self.report()[1], ['due', 'q1', 'q2', 'q3', 'waiting', 'failed'])


if __name__ == '__main__':
    unittest.main()
