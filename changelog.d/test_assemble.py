import io, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch
import assemble as A

LOG = """# Changelog

## [Unreleased]

### Added

- old added

### Fixed

- old fixed

## [1.0.0] - 2026-01-01

### Added

- released
"""


def setup(files, log=LOG):
    root = tempfile.mkdtemp()
    folder = os.path.join(root, 'changelog.d')
    os.mkdir(folder)
    for name, text in files.items():
        with open(os.path.join(folder, name), 'w', encoding='utf-8') as fh:
            fh.write(text)
    path = os.path.join(root, 'CHANGELOG.md')
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(log)
    return folder, path


def run(folder, path, *extra):
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(io.StringIO()):
        code = A.main(['--changelog', path, '--dir', folder, *extra])
    return code, out.getvalue()


class AssembleTest(unittest.TestCase):
    def test_a_bullet_goes_at_the_end_of_its_heading_only_in_unreleased(self):
        folder, path = setup({'x.added.md': 'new thing\n'})
        _, out = run(folder, path)
        self.assertIn('- old added\n- new thing\n\n### Fixed', out)
        self.assertEqual(out.count('new thing'), 1)
        self.assertIn('- released\n', out)

    def test_a_dash_is_not_doubled_and_lines_are_joined(self):
        folder, path = setup({'x.fixed.md': '- one\n  two\n'})
        self.assertIn('- old fixed\n- one two\n', run(folder, path)[1])

    def test_a_missing_heading_is_created_before_the_next_release(self):
        folder, path = setup({'x.changed.md': 'c'})
        _, out = run(folder, path)
        self.assertIn('### Changed\n\n- c\n\n## [1.0.0]', out)

    def test_change_lists_heading(self):
        folder, path = setup({'x.change-lists.md': 'op refused'})
        self.assertIn('### Change lists\n\n- op refused', run(folder, path)[1])

    def test_two_fragments_of_one_kind_keep_name_order(self):
        folder, path = setup({'b.added.md': 'bb', 'a.added.md': 'aa'})
        self.assertIn('- old added\n- aa\n- bb\n', run(folder, path)[1])

    def test_dots_in_the_name_are_fine(self):
        folder, path = setup({'gwt.sheet.v2.added.md': 'dots'})
        self.assertIn('- dots', run(folder, path)[1])

    def test_write_rewrites_and_deletes_the_fragments_but_not_the_readme(self):
        folder, path = setup({'x.added.md': 'new', 'README.md': 'keep'})
        code, out = run(folder, path, '--write')
        self.assertEqual((code, out), (0, ''))
        self.assertEqual(sorted(os.listdir(folder)), ['README.md'])
        with open(path, encoding='utf-8') as fh:
            self.assertIn('- new', fh.read())

    def test_without_write_nothing_changes(self):
        folder, path = setup({'x.added.md': 'new'})
        run(folder, path)
        self.assertEqual(os.listdir(folder), ['x.added.md'])
        with open(path, encoding='utf-8') as fh:
            self.assertEqual(fh.read(), LOG)

    def test_bad_names_empty_fragments_and_no_unreleased_exit_2(self):
        for files in ({'x.md': 'a'}, {'x.bogus.md': 'a'}, {'x.added.md': ' \n'}):
            folder, path = setup(files)
            with self.assertRaises(SystemExit) as caught:
                run(folder, path)
            self.assertEqual(caught.exception.code, 2)
        folder, path = setup({'x.added.md': 'a'}, log='# Changelog\n')
        with self.assertRaises(SystemExit) as caught:
            run(folder, path)
        self.assertEqual(caught.exception.code, 2)

    def test_a_write_that_fails_keeps_every_fragment_and_a_retry_adds_each_bullet_once(self):
        folder, path = setup({'a.added.md': 'one', 'b.added.md': 'two'})
        real = os.rename

        def rename(src, dst):
            if src.endswith('b.added.md'):
                raise PermissionError('invented: fragment folder is read-only')
            return real(src, dst)

        with patch.object(A.os, 'rename', side_effect=rename), self.assertRaises(SystemExit) as caught:
            run(folder, path, '--write')
        self.assertEqual(caught.exception.code, 2)
        self.assertEqual(sorted(os.listdir(folder)), ['a.added.md', 'b.added.md'])
        with open(path, encoding='utf-8') as fh:
            self.assertEqual(fh.read(), LOG)
        with patch.object(A.os, 'replace', side_effect=OSError('invented: disk full')), \
                self.assertRaises(SystemExit):
            run(folder, path, '--write')
        self.assertEqual(sorted(os.listdir(folder)), ['a.added.md', 'b.added.md'])
        self.assertEqual(sorted(os.listdir(os.path.dirname(path))), ['CHANGELOG.md', 'changelog.d'])
        self.assertEqual(run(folder, path, '--write')[0], 0)
        self.assertEqual(run(folder, path, '--write')[0], 0)  # nothing left: a second run adds nothing
        with open(path, encoding='utf-8') as fh:
            text = fh.read()
        self.assertEqual((text.count('- one'), text.count('- two')), (1, 1))
        self.assertEqual(os.listdir(folder), [])

    def test_a_leading_minus_that_is_part_of_the_text_stays(self):
        folder, path = setup({'x.changed.md': '-10% memory use\n', 'y.fixed.md': '-\tfixed\n'})
        out = run(folder, path)[1]
        self.assertIn('- -10% memory use\n', out)
        self.assertIn('- old fixed\n- fixed\n', out)
        folder, path = setup({'x.added.md': ' - \n'})
        with self.assertRaises(SystemExit) as caught:
            run(folder, path)
        self.assertEqual(caught.exception.code, 2)

    def test_an_interrupted_write_is_named_and_nothing_is_written_until_it_is_fixed(self):
        log = LOG.replace('- old added', '- old added\n- one')
        folder, path = setup({'a.added.md.consumed': 'one', 'b.added.md.consumed': 'two', 'c.added.md': 'three'},
                             log=log + '\n- two\n')  # "two" only in an older release: not proof it was added
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as caught:
            A.main(['--changelog', path, '--dir', folder, '--write'])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn('a.added.md.consumed: its bullet is in the changelog; delete it', err.getvalue())
        self.assertIn('b.added.md.consumed: its bullet is not in the changelog; rename it to b.added.md',
                      err.getvalue())
        self.assertEqual(sorted(os.listdir(folder)), ['a.added.md.consumed', 'b.added.md.consumed', 'c.added.md'])
        with open(path, encoding='utf-8') as fh:
            self.assertEqual(fh.read(), log + '\n- two\n')

    def test_write_holds_the_folder_lock_from_the_first_read_to_the_last_delete(self):
        folder, path = setup({'x.added.md': 'new'})
        held = []

        def check(src, dst):  # a second --write would block on the lock the first one holds here
            probe = os.open(folder, os.O_RDONLY)
            try:
                A.fcntl.flock(probe, A.fcntl.LOCK_EX | A.fcntl.LOCK_NB)
                held.append(False)
            except BlockingIOError:
                held.append(True)
            finally:
                os.close(probe)
            return real(src, dst)

        real = os.rename
        with patch.object(A.os, 'rename', side_effect=check):
            self.assertEqual(run(folder, path, '--write')[0], 0)
        self.assertEqual(held, [True])
        probe = os.open(folder, os.O_RDONLY)  # released at the end
        A.fcntl.flock(probe, A.fcntl.LOCK_EX | A.fcntl.LOCK_NB)
        os.close(probe)


if __name__ == '__main__':
    unittest.main()
