"""Which mutant rows a pull request runs: the ones the changed paths can affect.

The runner lives in .github/scripts/, which run_tests.py never scans, so the tests live here: the package's own
run is what kills a mutant of the runner."""
import importlib.util
import sys
import tempfile
import types
import unittest
from pathlib import Path

_REAL_TOMLLIB = sys.modules.get('tomllib')
if _REAL_TOMLLIB is None:  # the runner reads a pyproject.toml with tomllib (3.11+); an older Python lacks it
    sys.modules['tomllib'] = types.ModuleType('tomllib')
_spec = importlib.util.spec_from_file_location(
    'run_tests_scope', Path(__file__).resolve().parents[1] / '.github' / 'scripts' / 'run_tests.py')
runner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runner)
if _REAL_TOMLLIB is None:
    del sys.modules['tomllib']

ROW_A = 'alpha.py | VALUE = 1 | VALUE = 2 | the first guard'
ROW_B = 'beta.py | NAME = "a" | NAME = "b" | the second guard'


class Scope(unittest.TestCase):
    """A toy repository: one package, two modules, a test that names alpha, two rows."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = Path(self.dir.name)
        (self.root / 'one' / 'mutants.d').mkdir(parents=True)
        (self.root / 'one' / 'alpha.py').write_text('VALUE = 1\n')
        (self.root / 'one' / 'beta.py').write_text('from alpha import VALUE\n\nNAME = "a"\n')
        (self.root / 'one' / 'test_one.py').write_text('import alpha\n\ndef test_value():\n    assert alpha.VALUE\n')
        (self.root / 'one' / 'mutants.d' / 'one.txt').write_text(ROW_A + '\n' + ROW_B + '\n')
        self.saved = runner.ROOT
        runner.ROOT = self.root
        self.addCleanup(setattr, runner, 'ROOT', self.saved)

    def rows(self, *changed):
        return {n for _listing, n in runner.changed_rows(['one'], set(changed))}

    def test_a_changed_module_brings_its_own_row_and_the_rows_of_what_imports_it(self):
        self.assertEqual(self.rows('one/alpha.py'), {1, 2})  # beta.py imports alpha, so its guard is near too

    def test_a_changed_module_nothing_imports_brings_only_its_own_row(self):
        self.assertEqual(self.rows('one/beta.py'), {2})

    def test_a_changed_listing_brings_its_rows(self):
        self.assertEqual(self.rows('one/mutants.d/one.txt'), {1, 2})

    def test_a_target_that_imports_a_changed_module_is_run(self):
        self.assertEqual(runner.importers('one', {'one/alpha.py', 'one/beta.py'}, {'one/alpha.py'}),
                         {'one/beta.py'})

    def test_an_edited_test_that_names_no_target_runs_them_all(self):
        (self.root / 'one' / 'test_three.py').write_text('def test_placeholder():\n    assert True\n')
        self.assertEqual(runner.less_guarded('one', {'one/alpha.py', 'one/beta.py'}, {'one/test_three.py'}),
                         {'one/alpha.py', 'one/beta.py'})

    def test_an_edited_test_narrows_to_the_target_it_names_and_the_ones_no_test_names(self):
        (self.root / 'one' / 'test_two.py').write_text('import beta\n\ndef test_name():\n    assert beta.NAME\n')
        self.assertEqual(runner.less_guarded('one', {'one/alpha.py', 'one/beta.py'}, {'one/test_one.py'}),
                         {'one/alpha.py'})

    def test_an_edited_test_also_covers_the_target_no_test_names(self):
        self.assertEqual(runner.less_guarded('one', {'one/alpha.py', 'one/beta.py'}, {'one/test_one.py'}),
                         {'one/alpha.py', 'one/beta.py'})

    def test_a_change_that_touches_no_test_takes_nothing_away(self):
        self.assertEqual(runner.less_guarded('one', {'one/alpha.py', 'one/beta.py'}, {'one/alpha.py'}), set())

    def test_a_root_pytest_config_change_runs_every_row(self):
        self.assertTrue(runner.root_pytest_changed({'conftest.py'}))
        self.assertTrue(runner.root_pytest_changed({'pytest.ini'}))
        self.assertFalse(runner.root_pytest_changed({'one/conftest.py', 'one/alpha.py'}))
        self.assertEqual(self.rows('conftest.py'), {1, 2})

    def test_without_a_base_every_row_runs_and_with_one_only_the_selected(self):
        rows = [('listing', 1), ('listing', 2)]
        self.assertEqual(runner.scoped_rows(rows, None), rows)
        self.assertEqual(runner.scoped_rows(rows, {('listing', 2)}), [('listing', 2)])


if __name__ == '__main__':
    unittest.main()
