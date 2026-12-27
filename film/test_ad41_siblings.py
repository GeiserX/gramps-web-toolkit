"""The tools find their siblings from a checkout, without a PYTHONPATH. Every path here is this repository's."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def run_from_elsewhere(script, *args):
    """Run a tool from a folder that is not the repository, with no PYTHONPATH at all: the case that failed."""
    env = {key: value for key, value in os.environ.items() if key != 'PYTHONPATH'}
    return subprocess.run([sys.executable, str(REPO / script), *args], cwd=tempfile.mkdtemp(), env=env,
                          capture_output=True, text=True)


class SiblingsTest(unittest.TestCase):
    def test_ad41_answers_help_without_a_pythonpath(self):
        done = run_from_elsewhere('film/gwt_ad41.py', '--help')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('gwt-ad41', done.stdout)

    def test_fetch_answers_help_without_a_pythonpath(self):
        done = run_from_elsewhere('fetch/gwt-fetch', '--help')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('gwt-fetch', done.stdout)

    def test_importing_the_fetch_package_makes_its_siblings_importable(self):
        code = ('import sys; sys.path.insert(0, %r); import gwt_fetch, gwt_gate, gwt_core; print("ok")'
                % str(REPO / 'fetch'))
        env = {key: value for key, value in os.environ.items() if key != 'PYTHONPATH'}
        done = subprocess.run([sys.executable, '-c', code], cwd=tempfile.mkdtemp(), env=env,
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), 'ok')


if __name__ == '__main__':
    unittest.main()
