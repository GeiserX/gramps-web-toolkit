"""gwt-brief: the field notes of a tool, and the warning about a copy behind main. Every note here is invented."""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gwt_core import brief


def write(rows):
    path = os.path.join(tempfile.mkdtemp(), 'field-notes.tsv')
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('tool\tnote\n')
        for tool, note in rows:
            fh.write(f'{tool}\t{note}\n')
    return path


class BriefTest(unittest.TestCase):
    def run_brief(self, *argv, notes_path=None):
        original = brief.notes
        if notes_path:
            brief.notes = lambda path=notes_path: original(path)
        self.addCleanup(setattr, brief, 'notes', original)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = brief.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_the_notes_of_the_named_tool_only(self):
        path = write([('fan', 'a fan note'), ('books', 'a books note')])
        code, out, err = self.run_brief('--tool', 'fan', '--no-stale', notes_path=path)
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), 'fan\ta fan note')

    def test_no_tool_prints_every_note(self):
        path = write([('fan', 'a fan note'), ('books', 'a books note')])
        code, out, err = self.run_brief('--no-stale', notes_path=path)
        self.assertEqual(code, 0)
        self.assertEqual(len(out.strip().splitlines()), 2)

    def test_a_tool_with_no_notes_is_an_error_and_says_so(self):
        path = write([('fan', 'a fan note')])
        code, out, err = self.run_brief('--tool', 'nope', '--no-stale', notes_path=path)
        self.assertEqual(code, 2)
        self.assertIn('no field notes for nope', err)

    def test_no_notes_at_all_is_not_success(self):
        code, out, err = self.run_brief('--no-stale', notes_path=write([]))
        self.assertEqual(code, 1)

    def test_the_warning_about_a_stale_copy_comes_first(self):
        path = write([('fan', 'a fan note')])
        original = brief.stale_line
        brief.stale_line = lambda start=None: 'gwt: this copy is 3 commit(s) behind origin/main'
        self.addCleanup(setattr, brief, 'stale_line', original)
        code, out, err = self.run_brief(notes_path=path)
        self.assertEqual(code, 0)
        self.assertIn('3 commit(s) behind origin/main', err)

    def test_no_stale_does_not_even_ask(self):
        path = write([('fan', 'a fan note')])

        def boom(start=None):
            raise AssertionError('it must not be asked')

        original = brief.stale_line
        brief.stale_line = boom
        self.addCleanup(setattr, brief, 'stale_line', original)
        code, out, err = self.run_brief('--no-stale', notes_path=path)
        self.assertEqual(code, 0)
        self.assertEqual(err, '')

    def test_a_row_with_a_note_but_no_tool_is_skipped(self):
        path = os.path.join(tempfile.mkdtemp(), 'field-notes.tsv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('tool\tnote\n\ta note with no tool\nfan\ta fan note\n')
        self.assertEqual(brief.notes(path), [('fan', 'a fan note')])

    def test_the_shipped_notes_name_a_tool_and_a_note(self):
        rows = brief.notes()
        self.assertTrue(rows)
        for tool, note in rows:
            self.assertTrue(tool and note)


if __name__ == '__main__':
    unittest.main()
