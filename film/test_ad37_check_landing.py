import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

import gwt_ad37 as gwt


def locator(view, register='abc123xyz456'):
    return {'register': register, 'view': view}


class LandingTest(unittest.TestCase):
    def run_cli(self, expected, observed, observation='direct-link', *extra):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder) / 'fixture-private-marker.json'
            f.write_text(json.dumps(dict(expected=expected, observed=observed, observation=observation)),
                         encoding='utf-8')
            before = f.read_bytes(), f.stat().st_ino
            with (contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err):
                try:
                    code = gwt.main(['check-landing', str(f), *extra])
                except SystemExit as exc:
                    code = exc.code
            self.assertEqual((f.read_bytes(), f.stat().st_ino), before)
            self.assertEqual(list(f.parent.iterdir()), [f])
        return code, out.getvalue(), err.getvalue()

    def test_mismatched_view_even_on_correct_register(self):
        self.assertEqual(self.run_cli(locator(28), locator(3)), (1, 'different-view\n', ''))
        self.assertEqual(self.run_cli(locator(28), locator(28)), (0, 'same-view\n', ''))

    def test_same_ordinal_in_a_different_register_does_not_match(self):
        self.assertEqual(self.run_cli(locator(28), locator(28, 'abc123xyz459')), (1, 'different-register\n', ''))

    def test_a_manual_jump_or_catalogue_only_does_not_verify_initial_view(self):
        for observation, seen in [('manual-jump', locator(28)), ('catalogue-only', locator(28)), ('direct-link', None)]:
            with self.subTest(observation=observation):
                self.assertEqual(self.run_cli(locator(28), seen, observation), (1, 'landing-unverified\n', ''))

    def test_rejects_non_numeric_or_zero_based_ordinals_without_echo(self):
        for candidate in (0, True, 'fixture-private-marker', -1, 28.0):
            with self.subTest(value=candidate):
                self.assertEqual(self.run_cli(locator(28), locator(candidate)),
                                 (2, '', 'gwt-ad37 check-landing: invalid or unreadable input\n'))

    def test_invalid_arguments_are_generic(self):
        self.assertEqual(self.run_cli(locator(28), locator(28), 'direct-link', '--fixture-private-marker'),
                         (2, '', 'gwt-ad37 check-landing: invalid arguments\n'))

    def test_duplicate_definition_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder) / 'fixture-private-marker.json'
            f.write_text('{"expected":{"register":"abc123xyz456","view":3,"view":28},'
                         '"observed":{"register":"abc123xyz456","view":28},"observation":"direct-link"}',
                         encoding='utf-8')
            with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(gwt.main(['check-landing', str(f)]), 2)
            self.assertEqual(out.getvalue(), '')
            self.assertEqual(err.getvalue(), 'gwt-ad37 check-landing: invalid or unreadable input\n')
