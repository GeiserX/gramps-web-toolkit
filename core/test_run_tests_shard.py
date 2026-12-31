"""Which packages one shard of the plain test run takes: every Nth, so the shards together are the whole run.

The runner lives in .github/scripts/, which run_tests.py never scans, so the tests live here: the package's own
run is what kills a mutant of the runner.
"""
import importlib.util
import sys
import types
import unittest
from pathlib import Path

_REAL_TOMLLIB = sys.modules.get('tomllib')
if _REAL_TOMLLIB is None:  # the runner reads a pyproject.toml with tomllib (3.11+); an older Python lacks it
    sys.modules['tomllib'] = types.ModuleType('tomllib')
_spec = importlib.util.spec_from_file_location(
    'run_tests_shard', Path(__file__).resolve().parents[1] / '.github' / 'scripts' / 'run_tests.py')
runner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runner)
if _REAL_TOMLLIB is None:
    del sys.modules['tomllib']

PACKAGES = ['acts', 'apply', 'batch', 'books', 'core', 'fetch', 'gate', 'ledger', 'queue', 'read', 'trees']


class PickShard(unittest.TestCase):
    def test_the_shards_together_are_the_whole_list_once(self):
        """The one thing a shard must never do: lose a package, or run one twice."""
        for total in (1, 2, 3, 4, 7):
            joined = [pkg for part in range(1, total + 1) for pkg in runner.pick_shard(PACKAGES, (part, total))]
            self.assertEqual(sorted(joined), sorted(PACKAGES), f'{total} shard(s)')
            self.assertEqual(len(joined), len(PACKAGES), f'{total} shard(s) ran a package twice')

    def test_a_shard_is_every_nth_item_from_the_ith(self):
        self.assertEqual(runner.pick_shard(PACKAGES, (1, 2)), PACKAGES[0::2])
        self.assertEqual(runner.pick_shard(PACKAGES, (2, 2)), PACKAGES[1::2])
        self.assertEqual(runner.pick_shard(PACKAGES, (3, 4)), PACKAGES[2::4])

    def test_a_single_shard_is_the_whole_list(self):
        self.assertEqual(runner.pick_shard(PACKAGES, (1, 1)), PACKAGES)

    def test_an_empty_list_gives_empty_shards(self):
        self.assertEqual([runner.pick_shard([], (i, 4)) for i in range(1, 5)], [[], [], [], []])


class ThePlainRunTakesAShard(unittest.TestCase):
    def setUp(self):
        self.ran = []
        self._real = (runner.scan, runner.run_tests, runner.run_mutants)
        # the runner refuses to start below the Python its packages need; that guard is not what these test
        self._min_python, runner.MIN_PYTHON = runner.MIN_PYTHON, (3, 0)
        runner.scan = lambda: (PACKAGES, [])
        runner.run_tests = lambda pkgs: (self.ran.append(list(pkgs)), 0)[1]
        runner.run_mutants = lambda *a, **k: 0

    def tearDown(self):
        runner.scan, runner.run_tests, runner.run_mutants = self._real
        runner.MIN_PYTHON = self._min_python

    def test_a_shard_runs_only_its_packages(self):
        self.assertEqual(runner.main(['--shard', '2/3']), 0)
        self.assertEqual(self.ran, [runner.pick_shard(PACKAGES, (2, 3))])

    def test_without_a_shard_every_package_runs(self):
        self.assertEqual(runner.main([]), 0)
        self.assertEqual(self.ran, [PACKAGES])

    def test_only_and_a_shard_compose(self):
        """`--only` picks the packages; the shard is a part of what is left, never a part of the whole list."""
        self.assertEqual(runner.main(['--only', 'read,fetch,core', '--shard', '2/2']), 0)
        self.assertEqual(self.ran, [runner.pick_shard(['read', 'fetch', 'core'], (2, 2))])

    def test_a_shard_with_rows_or_a_budget_is_refused(self):
        """A budget skips rows and a shard divides them: together they would hide a row nobody ran."""
        for argv in (['--rows', '--shard', '1/2'], ['--mutants', '--shard', '1/2', '--budget', '60']):
            with self.assertRaises(SystemExit) as caught:
                runner.main(argv)
            self.assertEqual(caught.exception.code, 2, argv)

    def test_a_bad_shard_is_refused(self):
        for text in ('0/2', '3/2', 'x/2'):
            with self.assertRaises((SystemExit, ValueError)):
                runner.main(['--shard', text])


if __name__ == '__main__':
    unittest.main()
