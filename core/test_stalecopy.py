"""The warning about a copy that is behind main, on throwaway git repositories and offline."""
import io
import os
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gwt_core import cli, stalecopy


def git(repo, *args):
    done = subprocess.run(('git', '-C', str(repo), '-c', 'user.name=Demo', '-c', 'user.email=demo@example.invalid', *args),
                          capture_output=True, text=True)
    if done.returncode:
        raise AssertionError(done.stderr)
    return done.stdout.strip()


class StaleCopyTest(unittest.TestCase):
    def repo(self, commits=2):
        path = tempfile.mkdtemp()
        git(path, 'init', '-q')
        ids = []
        for n in range(commits):
            with open(os.path.join(path, f'f{n}.txt'), 'w', encoding='utf-8') as fh:
                fh.write(str(n))
            git(path, 'add', '.')
            git(path, 'commit', '-q', '-m', f'c{n}')
            ids.append(git(path, 'rev-parse', 'HEAD'))
        return path, ids

    def test_a_wheel_has_nothing_to_say(self):
        plain = tempfile.mkdtemp()
        self.assertIsNone(stalecopy.checkout(os.path.join(plain, 'x.py')))
        self.assertEqual(stalecopy.line(os.path.join(plain, 'x.py')), '')

    def test_a_copy_that_is_current_says_nothing(self):
        path, ids = self.repo()
        git(path, 'update-ref', 'refs/remotes/origin/main', ids[-1])
        self.assertEqual(stalecopy.line(os.path.join(path, 'x.py')), '')
        self.assertEqual(stalecopy.state(path)['state'], 'current')

    def test_a_copy_behind_main_says_how_far_and_both_commits(self):
        path, ids = self.repo()
        git(path, 'update-ref', 'refs/remotes/origin/main', ids[-1])
        git(path, 'reset', '-q', '--hard', ids[0])
        line = stalecopy.line(os.path.join(path, 'x.py'))
        self.assertIn('1 commit(s) behind origin/main', line)
        self.assertIn(ids[-1][:7], line)
        self.assertIn('git pull --ff-only', line)
        self.assertEqual(stalecopy.state(path)['behind'], 1)

    def test_a_copy_with_no_remote_says_it_cannot_tell(self):
        path, _ = self.repo(commits=1)
        line = stalecopy.line(os.path.join(path, 'x.py'))
        self.assertIn('no origin/main to compare with', line)
        self.assertIn('cannot tell', line)

    def test_a_copy_ahead_of_main_is_current(self):
        path, ids = self.repo()
        git(path, 'update-ref', 'refs/remotes/origin/main', ids[0])
        self.assertEqual(stalecopy.line(os.path.join(path, 'x.py')), '')

    def test_the_checkout_is_found_from_a_file_inside_it(self):
        path, ids = self.repo()
        git(path, 'update-ref', 'refs/remotes/origin/main', ids[-1])
        nested = Path(path) / 'core' / 'gwt_core'
        nested.mkdir(parents=True)
        self.assertEqual(stalecopy.checkout(nested / 'cli.py'), Path(path).resolve())


class DispatcherWarningTest(unittest.TestCase):
    def test_the_warning_is_printed_before_the_tool_runs(self):
        fake = types.ModuleType('gwt_fake_tool')
        fake.main = lambda argv: 0
        sys.modules['gwt_fake_tool'] = fake
        self.addCleanup(sys.modules.pop, 'gwt_fake_tool', None)
        cli.TOOLS['fake'] = ('gwt_fake_tool', 'a tool that only exists in this test')
        self.addCleanup(cli.TOOLS.pop, 'fake', None)
        original = cli._stale_line
        cli._stale_line = lambda: 'gwt: this copy is 2 commit(s) behind origin/main'
        self.addCleanup(setattr, cli, '_stale_line', original)
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = cli.main(['fake'])
        self.assertEqual(code, 0)
        self.assertIn('2 commit(s) behind origin/main', err.getvalue())

    def test_a_warning_that_breaks_does_not_break_the_tool(self):
        import gwt_core.stalecopy as mod

        def boom(start=None):
            raise RuntimeError('git is not here')

        original = mod.line
        mod.line = boom
        try:
            self.assertEqual(cli._stale_line(), '')
        finally:
            mod.line = original


if __name__ == '__main__':
    unittest.main()
