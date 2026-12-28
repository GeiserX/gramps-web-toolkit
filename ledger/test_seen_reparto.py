"""gwt-ledger seen and reparto. Lanes and identifiers are invented."""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

import gwt_ledger as L


class SeenAndReparto(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, 'l.tsv')
        open(self.path, 'w').close()

    def run_ledger(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = L.main(['--ledger', self.path, *argv])
        return code, out.getvalue(), err.getvalue()

    def mark(self, reader, first, last, date):
        return self.run_ledger('mark', '--ark', 'DEMO-A', '--image-from', str(first), '--image-to', str(last),
                               '--reader', reader, '--date', date, '--result', 'negative', '--ref', 'DEMO-ref')

    def seen(self, reader, image):
        return self.run_ledger('seen', '--ark', 'DEMO-A', '--image', str(image), '--reader', reader,
                               '--date', '2026-03-10')

    def test_a_view_another_lane_read_this_week_is_warned_about(self):
        self.mark('uno', 1, 5, '2026-03-08')
        code, _, err = self.seen('dos', 3)
        self.assertEqual(code, 0)
        self.assertIn('uno read images 1-5 on 2026-03-08', err)
        self.assertEqual(self.seen('uno', 3)[0], 1)   # its own reading is not news
        self.assertEqual(self.seen('dos', 6)[0], 1)

    def test_an_old_reading_is_not_this_week(self):
        self.mark('uno', 1, 5, '2026-02-01')
        self.assertEqual(self.seen('dos', 3)[0], 1)

    def test_reparto_shares_only_what_nobody_read_and_says_how_to_report(self):
        self.mark('uno', 1, 4, '2026-03-08')
        code, out, _ = self.run_ledger('reparto', '--ark', 'DEMO-A', '--total', '9', '--readers', 'a,b')
        self.assertEqual(code, 0)
        self.assertIn('a: 5-7', out)
        self.assertIn('b: 8-9', out)
        self.assertIn('gwt-ledger mark --ark DEMO-A --image-from 5 --image-to 7 --reader a', out)
        self.assertEqual(self.run_ledger('reparto', '--ark', 'DEMO-A', '--total', '4', '--readers', 'a')[0], 1)


if __name__ == '__main__':
    unittest.main()
