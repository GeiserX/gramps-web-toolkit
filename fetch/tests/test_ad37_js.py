"""The in-page snippet: what it asks, what it refuses, and what it never does (invented data)."""
import contextlib
import io
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from gwt_fetch import ad37_js as J

ARK = 'abc123xyz456'


class Snippet(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def test_the_snippet_asks_the_two_addresses_of_this_archive_and_nothing_else(self):
        text = J.snippet(ARK)
        hosts = set(re.findall(r'https?://([^/\'"` ]+)', text))
        self.assertEqual(hosts, {'archives.touraine.fr'})
        self.assertIn("?arkName=${ARK}${extra}&group=0", text)
        self.assertIn("&start=${start}&end=${end}", text)
        self.assertIn(ARK, text)

    def test_the_snippet_walks_the_rest_of_the_views_in_ranges_of_fifteen(self):
        text = J.snippet(ARK)
        self.assertIn('start += 15', text)
        self.assertIn('Math.min(start + 15 - 1, total - 1)', text)

    def test_the_snippet_runs_in_the_page_and_never_handles_a_cookie(self):
        text = J.snippet(ARK)
        self.assertIn("credentials: 'same-origin'", text)
        for forbidden in ('document.cookie', 'localStorage', 'User-Agent', 'XMLHttpRequest'):
            self.assertNotIn(forbidden, text)

    def test_the_snippet_stops_at_the_first_refusal(self):
        text = J.snippet(ARK)
        self.assertIn('para aqui, sin reintentar', text)
        self.assertNotIn('setTimeout', text)
        self.assertNotIn('while (', text)

    def test_a_malformed_ark_is_refused(self):
        for bad in ('', 'corto', 'a' * 13, 'abc-123xyz45'):
            with self.assertRaises(ValueError):
                J.snippet(bad)

    def test_run_prints_the_snippet_and_writes_it_when_asked(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(J.run(ARK), 0)
        self.assertIn(ARK, out.getvalue())
        path = Path(self.dir.name) / 'snippet.js'
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(J.run(ARK, path), 0)
        self.assertEqual(path.read_text(encoding='utf-8'), J.snippet(ARK))

    def test_run_refuses_a_bad_ark_with_exit_two(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(J.run('corto'), 2)
        self.assertIn('12 letters and digits', err.getvalue())
