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


def make_docs(d, files):
    import os
    for name, text in files.items():
        with open(os.path.join(d, name), 'w', encoding='utf-8') as fh:
            fh.write(text)
    return d


HELP = {('gwt-leads',): {'json', 'format', 'kinds'},
        ('gwt-leads', 'archives', 'probe'): {'url', 'timeout'},
        ('gwt-acts',): {'rows'},
        ('gwt-who',): {'rows', 'surname'},
        ('gwt-access',): {'map'},
        ('gwt-access', 'set'): {'user'}}
VALUES = {('gwt-access',): {'map'}, ('gwt-leads',): {'format', 'kinds'}}
KNOWN = {'gwt-leads', 'gwt-acts', 'gwt-who', 'gwt-access'}


class ExampleProblems(unittest.TestCase):
    def problems(self, text):
        d = make_docs(tempfile.mkdtemp(), {'guia.md': text})
        return doccheck.example_problems(d, KNOWN, HELP, VALUES)

    def test_a_clone_path_is_the_same_tool(self):
        self.assertEqual(self.problems('`leads/gwt-leads --json`'), {})

    def test_a_flag_after_the_subcommand_must_be_the_subcommands(self):
        got = self.problems('`gwt-leads archives probe --json`')
        self.assertTrue(any('--json is not an option' in p for p in got['guia.md']))
        self.assertEqual(self.problems('`gwt-leads archives probe --url https://ejemplo.invalid`'), {})

    def test_a_tool_level_option_before_the_subcommand(self):
        self.assertEqual(self.problems('`gwt-access --map access.tsv set --user Ana`'), {})

    def test_a_dispatch_to_another_tool(self):
        self.assertEqual(self.problems('`gwt-acts who --rows h.tsv`'), {})

    def test_a_two_word_dispatch_answers_only_as_a_pair(self):
        got = self.problems('`gwt-leads archives list --url x`')
        self.assertTrue(got.get('guia.md'), got)

    def test_a_value_flags_value_is_never_a_subcommand(self):
        self.assertEqual(self.problems('`gwt-leads --format queue`'), {})

    def test_a_command_after_double_dash_is_positional(self):
        self.assertEqual(self.problems('`gwt-leads --json -- --kinds`'), {})

    def test_placeholders_and_log_lines_are_skipped(self):
        self.assertEqual(self.problems('`gwt-* --json`\n`gwt-run: done`'), {})

    def test_pipeline_stages_are_checked_on_their_own(self):
        got = self.problems('`gwt-leads --json | gwt-acts who --rows h.tsv`')
        self.assertEqual(got, {})

    def test_a_flag_that_does_not_exist_is_named_with_line_and_command(self):
        got = self.problems('Texto.\n\n```sh\ngwt-acts who --bogus h.tsv\n```\n')
        self.assertIn('4: --bogus is not an option of `gwt-who` :: gwt-acts who --bogus h.tsv',
                      got['guia.md'])

    def test_a_shell_comment_ends_the_command(self):
        got = self.problems('`gwt-leads --json # --bogus no cuenta`')
        self.assertEqual(got, {})
