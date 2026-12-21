import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

import gwt_landing as app


MANIFEST = 'https://archive.example.invalid/iiif/manifest-a'


def field(view='https://archive.example.invalid/iiif/canvas-a', unit=MANIFEST):
    return dict(manifest_id=unit, canvas_id=view)


def evidence(expected, observed, kind='direct-link'):
    return dict(expected=expected, observed=observed, observation=kind)


class LandingProfilesTest(unittest.TestCase):
    def run_cli(self, profile, doc, *extra):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / 'private-marker.json'
            p.write_text(json.dumps(doc), encoding='utf-8')
            before = p.read_bytes(), p.stat().st_ino
            with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                try:
                    rc = app.main([profile, str(p), *extra])
                except SystemExit as exc:
                    rc = exc.code
            self.assertEqual((p.read_bytes(), p.stat().st_ino), before)
            self.assertEqual(list(p.parent.iterdir()), [p])
            return rc, out.getvalue(), err.getvalue()

    def test_both_profiles_emit_the_same_contract(self):
        inputs = {'touraine': (dict(register='abc123xyz456', view=34), dict(register='abc123xyz456', view=13),
                               dict(register='abc123xyz789', view=34)),
                  'iiif': (field(), field('canvas-b'), field(unit='https://archive.example.invalid/iiif/manifest-b'))}
        for kind, (expected, other, another) in inputs.items():
            with self.subTest(profile=kind):
                self.assertEqual(self.run_cli(kind, evidence(expected, expected)), (0, 'same-view\n', ''))
                self.assertEqual(self.run_cli(kind, evidence(expected, other)), (1, 'different-view\n', ''))
                self.assertEqual(self.run_cli(kind, evidence(expected, another)), (1, 'different-register\n', ''))
                for provenance in ('manual-jump', 'catalogue-only'):
                    self.assertEqual(self.run_cli(kind, evidence(expected, expected, provenance)),
                                     (1, 'landing-unverified\n', ''))
                self.assertEqual(self.run_cli(kind, evidence(expected, None)), (1, 'landing-unverified\n', ''))

    def test_iiif_uses_exact_canvas_id_and_does_not_guess_from_position(self):
        self.assertEqual(self.run_cli('iiif', evidence(field('canvas-a'), field('canvas-a'))), (0, 'same-view\n', ''))
        self.assertEqual(self.run_cli('iiif', evidence(field('Canvas-A'), field('canvas-a'))),
                         (1, 'different-view\n', ''))
        self.assertEqual(self.run_cli('iiif', evidence(field(), field(MANIFEST + '/1'))),
                         (1, 'different-view\n', ''))
        self.assertEqual(self.run_cli('iiif', evidence(field(), field(1)))[0], 2)

    def test_invalid_or_credentialled_url_does_not_echo_values(self):
        for bad in ('https://sensitive-label@example.invalid/view', '../canvas', 'file:///somewhere',
                    'https://example.invalid:99999/loc', 'https://example.invalid/view\n'):
            with self.subTest(field=bad):
                self.assertEqual(self.run_cli('iiif', evidence(field(), field(bad))),
                                 (2, '', 'gwt-landing: invalid or unreadable observation\n'))
        self.assertEqual(self.run_cli('iiif', evidence(field(), field()), '--private-marker'),
                         (2, '', 'gwt-landing: invalid arguments\n'))

    def test_cross_profile_forms_do_not_match(self):
        data = evidence(dict(register='abc123xyz456', view=1), field())
        self.assertEqual(self.run_cli('iiif', data)[0], 2)
        self.assertEqual(self.run_cli('touraine', data)[0], 2)
