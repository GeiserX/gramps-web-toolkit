"""Tests for the gwt dispatcher. Run: cd core && python3 -m pytest -q"""
import contextlib
import io
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
for sub in ("apply", "check", "fetch", "film", "ledger", "gate", "fscache", "queue", "leads", "rank", "importxl",
            "rawstore", "myheritage", "read", "report", "acts", "doctor", "hypothesis", "padron", "fsindex", "access"):
    sys.path.insert(0, os.path.join(ROOT, sub))

from gwt_core import cli, version  # noqa: E402


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    # Python 3.14 names an argparse program "python3 -m pytest" when __main__ was started with -m; the dispatcher
    # sets sys.argv[0] to "gwt-<tool>", which is what these tests read back, so hide that spec for the call
    main_module = sys.modules.get("__main__")
    spec = getattr(main_module, "__spec__", None)
    main_module.__spec__ = None
    # The dispatcher writes a warning on stderr when the checkout it runs from is behind origin/main. That
    # says something about the copy the tests happen to run in, not about the dispatcher, and a branch one
    # commit behind main would otherwise fail every test that reads stderr. The warning keeps its own tests
    # in test_stalecopy.py, so it is answered here and left alone.
    stale = cli._stale_line
    cli._stale_line = lambda: ""
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(argv)
            except SystemExit as e:
                code = e.code
    finally:
        cli._stale_line = stale
        main_module.__spec__ = spec
    return code, out.getvalue(), err.getvalue()


class Dispatcher(unittest.TestCase):
    def test_no_args_lists_every_tool(self):
        code, out, _ = run([])
        self.assertEqual(code, 0)
        for name in cli.TOOLS:
            self.assertIn("  " + name + " ", out)

    @unittest.skipUnless(os.path.exists(os.path.join(ROOT, ".git")), "needs a git checkout")
    def test_version(self):
        code, out, _ = run(["--version"])
        self.assertEqual((code, out.strip()), (0, "gwt " + version()))
        self.assertNotEqual(version(), "unknown")

    @unittest.skipUnless(os.path.exists(os.path.join(ROOT, ".git")), "needs a git checkout")
    def test_checkout_version_comes_from_git(self):
        # Run from a clone with nothing installed: the version names the commit, as hatch-vcs does in a build.
        import subprocess
        from importlib import metadata
        from unittest import mock
        vmod = sys.modules["gwt_core.version"]
        sha = subprocess.run(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"],
                             capture_output=True, text=True, check=True).stdout.strip()
        with mock.patch.object(vmod.metadata, "version", side_effect=metadata.PackageNotFoundError):
            v = vmod.version()
        exact = subprocess.run(["git", "-C", ROOT, "describe", "--tags", "--exact-match", "--match", "v[0-9]*"],
                               capture_output=True, text=True)
        if exact.returncode == 0:
            self.assertEqual(v, exact.stdout.strip()[1:])
        else:
            self.assertRegex(v, r"^\d+\.\d+(\.\d+)?\.dev\d+\+g[0-9a-f]+$")
            self.assertIn("+g" + sha, v)

    def test_checkout_version_after_a_tag(self):
        from unittest import mock
        vmod = sys.modules["gwt_core.version"]
        for described, want in (("v0.2.0-0-gabc1234", "0.2.0"), ("v0.2.0-5-gabc1234", "0.2.1.dev5+gabc1234")):
            with mock.patch.object(vmod, "_git", return_value=described):
                self.assertEqual(vmod._from_git(), want)

    def test_unknown_tool_is_an_error(self):
        code, _, err = run(["nope"])
        self.assertEqual(code, 2)
        self.assertIn("unknown tool 'nope'", err)

    def test_every_tool_answers_help(self):
        for name in cli.TOOLS:
            code, out, _ = run([name, "--help"])
            self.assertEqual(code, 0, name)
            self.assertIn("usage: gwt-" + name, out.replace("\n", " "), name)

    def test_prefixed_console_scripts_supply_the_missing_aliases(self):
        from importlib.metadata import EntryPoint

        entries = [EntryPoint('gwt-film', 'gwt_film:main', 'console_scripts'),
                   EntryPoint('gwt-other', 'gwt_other:main', 'other'),
                   EntryPoint('foreign', 'foreign:main', 'console_scripts'),
                   EntryPoint('gwt', 'gwt_core.cli:main', 'console_scripts')]
        self.assertEqual(cli._prefixed(entries), {'film': entries[0]})
        code, out, err = run(['film', '--help'])
        self.assertEqual((code, err), (0, ''))
        self.assertIn('usage: gwt-film', out)
        for name in ('film', 'viewmap', 'lease'):
            self.assertIn('  ' + name + ' ', run([])[1])

    def test_console_fallback_uses_a_wrapper_argv_and_restores_it(self):
        from types import SimpleNamespace

        original = sys.argv
        def target():
            self.assertEqual(sys.argv, ['gwt-fixture', 'one', 'two'])
            raise SystemExit(7)

        with self.assertRaises(SystemExit) as stopped:
            cli.run_console(SimpleNamespace(name='gwt-fixture', load=lambda: target), ['one', 'two'])
        self.assertEqual(stopped.exception.code, 7)
        self.assertIs(sys.argv, original)

    def test_access_ready_help_uses_the_packaged_access_command(self):
        code, out, err = run(["access", "ready", "--help"])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("usage: gwt-access ready", out)
        for option in ("--coverage", "--queue", "--evidence", "--targets"):
            self.assertIn(option, out)

    def test_one_tool_does_not_import_the_others(self):
        saved = {m: v for m, v in sys.modules.items() if m.startswith("gwt_")}
        self.addCleanup(lambda: (
            [sys.modules.pop(m) for m in [m for m in sys.modules if m.startswith("gwt_")]],
            sys.modules.update(saved)))
        for mod in [m for m in sys.modules if m.startswith("gwt_") and m != "gwt_core" and not m.startswith("gwt_core.")]:
            del sys.modules[mod]
        run(["ledger", "--help"])
        loaded = {m.split(".")[0] for m in sys.modules if m.startswith("gwt_")} - {"gwt_core"}
        self.assertEqual(loaded, {"gwt_ledger"})
        self.assertNotIn("playwright", sys.modules)


if __name__ == "__main__":
    unittest.main()


def test_surname_clusters_unified_command_is_registered_and_invocable(capsys):
    from gwt_core.cli import TOOLS, main
    assert TOOLS['surname-clusters'][0] == 'gwt_fetch.surname_clusters'
    import pytest
    with pytest.raises(SystemExit) as exc:
        main(['surname-clusters', '--help'])
    assert exc.value.code == 0
    assert 'gwt-surname-clusters' in capsys.readouterr().out


def test_dispatcher_delays_version_dependencies_until_version_is_needed():
    import json
    import subprocess
    code = '''
import json, sys
sys.path.insert(0, sys.argv[1])
from gwt_core import cli, version
vmod = sys.modules['gwt_core.version']
before = sorted(n for n in ('importlib.metadata','subprocess') if n in sys.modules)
metadata = vmod.metadata
metadata.version = lambda dist: '9.8.7' if dist == 'gramps-web-toolkit' else None
installed = version()
after = sorted(n for n in ('importlib.metadata','subprocess') if n in sys.modules)
print(json.dumps([before, installed, after]))
'''
    p = subprocess.run([sys.executable, '-I', '-c', code, HERE], capture_output=True, text=True, check=True)
    assert json.loads(p.stdout) == [[], '9.8.7', ['importlib.metadata']]
