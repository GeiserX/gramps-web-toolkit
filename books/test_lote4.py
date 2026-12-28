import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import gwt_books as B


class LogPosition(unittest.TestCase):
    def test_log_is_accepted_after_the_command(self):
        with tempfile.TemporaryDirectory() as d:
            log = str(Path(d, 'l.tsv'))
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                B.main(['add', '--log', log, '--book', 'demo', '--image', '1', '--date', '1800'])
                out = io.StringIO()
                with redirect_stdout(out):
                    B.main(['--log', log, 'books'])
            self.assertIn('demo', out.getvalue())

    def test_the_command_help_says_so(self):
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit):
            B.main(['next', '--help'])
        self.assertIn('accepted here or before the command', ' '.join(out.getvalue().split()))


if __name__ == '__main__':
    unittest.main()
