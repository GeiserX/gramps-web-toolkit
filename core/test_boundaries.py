"""What one package may import from another, and the values two packages must both hold.

gwt-apply and gwt-check also run from a copy of their own folder, so neither may need the shared core. The price is a
few values written twice; the tests below keep the two copies equal."""
import ast
import importlib
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


def imports_of(source, name="<test>"):
    """[(line, module)] for each import statement, and each import_module() or __import__() of a literal name."""
    found = []
    for node in ast.walk(ast.parse(source, name)):
        if isinstance(node, ast.Import):
            found += [(node.lineno, alias.name) for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            found.append((node.lineno, node.module))
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
            called = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if called in ("import_module", "__import__"):
                found.append((node.lineno, str(node.args[0].value)))
    return found


def core_imports(source, name="<test>"):
    return [line for line, module in imports_of(source, name) if module.split(".")[0] == "gwt_core"]


@pytest.mark.parametrize("package", ["apply/gwt_apply", "check/gwt_check"])
def test_a_standalone_package_never_imports_the_core(package):
    files = sorted((ROOT / package).rglob("*.py"))
    assert len(files) > 5, "the scan found no package"
    bad = [f"{path.relative_to(ROOT)}:{line}" for path in files
           for line in core_imports(path.read_text(encoding="utf-8"), str(path))]
    assert bad == [], f"{package} must run without gwt_core"


@pytest.mark.parametrize("source", [
    "import gwt_core", "import os, gwt_core.rules as r", "from gwt_core import rules", "from gwt_core.rules import fold",
    "def f():\n    from gwt_core import rules", "import importlib\nimportlib.import_module('gwt_core.rules')",
    "__import__('gwt_core')"])
def test_every_way_to_import_the_core_is_seen(source):
    assert core_imports(source)


def test_a_similar_name_is_not_the_core():
    assert core_imports("import gwt_core_extra\nfrom . import gwt_core\nx = 'gwt_core'") == []


def module(folder, name):
    path = str(ROOT / folder)
    if path not in sys.path:
        sys.path.insert(0, path)
    return importlib.import_module(name)


def test_the_queue_and_the_ledger_use_the_same_result_words():
    queue, ledger = module("queue", "gwt_queue"), module("ledger", "gwt_ledger")
    assert queue.RESULTS == ledger.RESULTS
    assert queue.SEARCHED == ledger.SEARCHED


def test_the_check_knows_the_lock_the_apply_writes():
    lock, tree = module("apply", "gwt_apply.lock"), module("check", "gwt_check.tree")
    assert tree.APPLY_LOCK == lock.LOCK_HANDLE


def test_a_dump_and_a_snapshot_read_a_moving_tree_the_same_way():
    snapshot = module("apply", "gwt_apply.snapshot")
    cli, tree = module("check", "gwt_check.cli"), module("check", "gwt_check.tree")
    assert (cli.PASSES, cli.STAMP_SLACK, tree.READ_MARGIN) == (snapshot.PASSES, snapshot.STAMP_SLACK, snapshot.READ_MARGIN)
