"""Tests for gwt_core.doccheck on an invented docs folder, and on the real docs. Run: cd core && python3 -m pytest -q"""
from concurrent.futures import ThreadPoolExecutor
import os
import re
import sys
import tempfile
import tomllib
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from gwt_core import doccheck  # noqa: E402
import ratchet  # noqa: E402
import toolrun  # noqa: E402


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

    def test_nested_page_keeps_its_relative_path(self):
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, "sources"))
            make_docs(d, {"sources/demo.md": "Run gwt-missing"})
            self.assertEqual(doccheck.missing_commands(d, set()), {"gwt-missing": ["sources/demo.md:1"]})

    def test_a_wrapper_file_counts(self):
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, 'tool'))
            open(os.path.join(d, 'tool', 'gwt-wrapped'), 'w').close()
            self.assertEqual(doccheck.known_commands(['gwt-script'], d), {'gwt-script', 'gwt-wrapped'})


# Examples that name an option the tool does not have, by page. Shorthand in a sentence, not commands to paste.
KNOWN_EXAMPLES = [
    ('fsindex.md', '--table is not an option of `gwt-fulltext`'),
    ('negative.md', '--variants-basic is not an option of `gwt-fulltext`'),
    ('rawstore.md', '--out is not an option of `gwt-fetch`'),
    ('rawstore.md', '--rawstore is not an option of `gwt-fetch`'),
    ('rawstore.md', '--rawstore is not an option of `gwt-fetch`'),
    ('vocab.md', '--acts is not an option of `gwt-books`'),
]
# Subcommands no usage line lists: `archives probe` answers only as the pair, and the rest are named in the description.
EXTRA_PATHS = {'gwt-leads': [['archives', 'probe']], 'gwt-import-gedcom': [['audit'], ['count'], ['split'], ['export']]}


def poller_options(source):
    """What toolrun.options gives, for the one command that is not Python: read from the code of its parseArgs."""
    parser = re.search(r'^function parseArgs\(.*?^}', source, re.S | re.M)[0]
    flags = set(re.findall(r"k === '--([\w-]+)'", parser))
    values = set(re.findall(r"k === '--([\w-]+)'\) a\.\w+ = argv\[\+\+i\]", parser))
    return {'gwt-spanish-poller': {'flags': flags, 'values': values}}


def help_map():
    """(flags, value flags) of every tool and subcommand, keyed (tool, *subcommand), from their own parsers."""
    with tempfile.TemporaryDirectory() as home, ThreadPoolExecutor(8) as pool:
        pages = {}
        for tool in pool.map(lambda name: toolrun.options(name, home, EXTRA_PATHS.get(name, ())), toolrun.SCRIPTS):
            pages.update(tool)
    with open(os.path.join(ROOT, 'spanish-poller', 'gwt_spanish_poller.js'), encoding='utf-8') as fh:
        pages.update(poller_options(fh.read()))
    return tuple({tuple(k.split()): set(v[part]) for k, v in pages.items()} for part in ('flags', 'values'))


class RealDocsTest(unittest.TestCase):
    def test_examples_use_real_flags_for_every_tool(self):
        # Ask the tools for help only. Never execute a command copied from a page.
        flags, values = help_map()
        # A wrapper with no Python behind it counts too: a new one fails here until its options are read.
        self.assertEqual({path[0] for path in flags}, doccheck.known_commands(toolrun.SCRIPTS, ROOT))
        self.assertEqual(flags[('gwt-spanish-poller',)], {'config', 'only', 'dump', 'help'})
        self.assertEqual(values[('gwt-spanish-poller',)], {'config', 'only', 'dump'})
        self.assertGreater(sum(len(path) > 1 for path in flags), 200, 'the walk lost the subcommands')
        docs = os.path.join(ROOT, 'docs')
        problems = doccheck.example_problems(docs, doccheck.known_commands(toolrun.SCRIPTS, ROOT), flags, values)
        found = [(page, p.split(': ', 1)[1].split(' :: ')[0]) for page, ps in problems.items() for p in ps]
        diff = ratchet.compare(found, KNOWN_EXAMPLES, 'KNOWN_EXAMPLES')
        self.assertFalse(diff, f'{diff}\n{problems}')

    def test_every_command_the_docs_name_exists(self):
        with open(os.path.join(ROOT, 'pyproject.toml'), 'rb') as fh:
            scripts = tomllib.load(fh)['project']['scripts']
        known = doccheck.known_commands(scripts, ROOT)
        self.assertEqual(doccheck.missing_commands(os.path.join(ROOT, 'docs'), known), {})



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
        with tempfile.TemporaryDirectory() as d:
            make_docs(d, {'guia.md': text})
            return doccheck.example_problems(d, KNOWN, HELP, VALUES)

    def test_unknown_flag_after_positional_argument(self):
        got = self.problems('`gwt-who file.json --bogus`')
        self.assertIn('--bogus is not an option', got['guia.md'][0])

    def test_tilde_and_longer_fences(self):
        got = self.problems('~~~sh\ngwt-who --bad\n~~~\n````sh\n```\ngwt-who --bad\n````')
        self.assertEqual([p.split(':')[0] for p in got['guia.md']], ['2', '6'])

    def test_continuation_reports_the_start_line(self):
        got = self.problems('```sh\ngwt-who data ' + chr(92) + '\n  --bogus\n```')
        self.assertTrue(got['guia.md'][0].startswith('2: --bogus'))

    def test_normalize_every_pipeline_stage(self):
        for cmd in ('gwt who', 'acts/gwt-who'):
            got = self.problems(f'`cat input | {cmd} file --bogus`')
            self.assertIn('--bogus is not an option', got['guia.md'][0])

    def test_quoted_comment_marker_and_pipe_are_data(self):
        for value in ('#draft', '|', 'name#1'):
            got = self.problems(f"`gwt-who --rows '{value}' --bogus`")
            self.assertIn('--bogus is not an option', got['guia.md'][0])

    def test_tool_name_as_filename_does_not_dispatch(self):
        self.assertEqual(self.problems('`gwt-who leads --surname Name`'), {})
        self.assertIn('--format is not an option', self.problems('`gwt-who leads --format json`')['guia.md'][0])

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

    def test_an_optional_part_of_a_usage_line_is_checked(self):
        self.assertEqual(self.problems('`gwt-access [--map FILE] set [--user NAME]`'), {})
        got = self.problems('`gwt-access [--map FILE] set [--user NAME] [--bogus]`')
        self.assertIn('--bogus is not an option of `gwt-access set`', got['guia.md'][0])

    def test_placeholders_and_log_lines_are_skipped(self):
        self.assertEqual(self.problems('`gwt-* --json`\n`gwt-run: done`'), {})

    def test_pipeline_stages_are_checked_on_their_own(self):
        got = self.problems('`gwt-leads --json | gwt-acts who --rows h.tsv`')
        self.assertEqual(got, {})

    def test_chained_commands_are_checked_on_their_own(self):
        for sep in ('&&', ';', '||'):
            self.assertEqual(self.problems(f'`gwt-leads --json {sep} gwt-acts who --rows h.tsv`'), {})
            got = self.problems(f'`gwt-leads --json {sep} gwt-acts who --bogus`')
            self.assertIn('--bogus is not an option', got['guia.md'][0])

    def test_redirections_are_not_separators(self):
        for redir in ('2>&1', '>&2', '&>log.txt'):
            self.assertEqual(self.problems(f'`gwt-leads --json {redir}`'), {})
            got = self.problems(f'`gwt-leads --json {redir} --bogus`')
            self.assertIn('--bogus is not an option', got['guia.md'][0])

    def test_quoted_separators_are_data(self):
        for value in ('a;b', 'a && b'):
            got = self.problems(f"`gwt-who --rows '{value}' --bogus`")
            self.assertIn('--bogus is not an option', got['guia.md'][0])

    def test_a_flag_that_does_not_exist_is_named_with_line_and_command(self):
        got = self.problems('Texto.\n\n```sh\ngwt-acts who --bogus h.tsv\n```\n')
        self.assertIn('4: --bogus is not an option of `gwt-who` :: gwt-acts who --bogus h.tsv',
                      got['guia.md'])

    def test_a_shell_comment_ends_the_command(self):
        got = self.problems('`gwt-leads --json # --bogus no cuenta`')
        self.assertEqual(got, {})


if __name__ == '__main__':
    unittest.main()
