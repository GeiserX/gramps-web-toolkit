"""Tests for gwt_core.doccheck on an invented docs folder, and on the real docs. Run: cd core && python3 -m pytest -q"""
import os
import sys
import tempfile
import tomllib
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from gwt_core import doccheck  # noqa: E402


class MissingCommandsTest(unittest.TestCase):
    def check(self, text, known=('gwt-real',)):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'page.md'), 'w', encoding='utf-8') as fh:
                fh.write(text)
            return doccheck.missing_commands(d, set(known))

    def test_known_command_passes(self):
        self.assertEqual(self.check('Run gwt-real now.\n'), {})

    def test_unknown_command_is_reported_with_its_line(self):
        self.assertEqual(self.check('one\nRun gwt-ghost now.\n'), {'gwt-ghost': ['page.md:2']})

    def test_longer_name_is_not_taken_for_a_known_prefix(self):
        self.assertEqual(self.check('gwt-real-extra\n'), {'gwt-real-extra': ['page.md:1']})

    def test_hyphenated_name_is_read_whole(self):
        self.assertEqual(self.check('gwt-two-words and gwt-real.\n', ('gwt-two-words', 'gwt-real')), {})

    def test_anchor_path_and_format_tag_are_skipped(self):
        text = '[a](x.md#gwt-ghost-section) novelty/gwt-ghost {"format": "gwt-ghost/1"}\n'
        self.assertEqual(self.check(text), {})

    def test_name_in_a_word_is_skipped(self):
        self.assertEqual(self.check('xgwt-ghost\n'), {})

    def test_a_wrapper_file_counts(self):
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, 'tool'))
            open(os.path.join(d, 'tool', 'gwt-wrapped'), 'w').close()
            self.assertEqual(doccheck.known_commands(['gwt-script'], d), {'gwt-script', 'gwt-wrapped'})


class RealDocsTest(unittest.TestCase):
    def test_every_command_the_docs_name_exists(self):
        with open(os.path.join(ROOT, 'pyproject.toml'), 'rb') as fh:
            scripts = tomllib.load(fh)['project']['scripts']
        known = doccheck.known_commands(scripts, ROOT)
        self.assertEqual(doccheck.missing_commands(os.path.join(ROOT, 'docs'), known), {})


if __name__ == '__main__':
    unittest.main()
