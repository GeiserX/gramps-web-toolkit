"""What one package may import from another, and the values two packages must both hold.

gwt-apply and gwt-check also run from a copy of their own folder, so neither may need the shared core. The price is a
few values written twice; the tests below keep the two copies equal."""
import ast
import importlib
from pathlib import Path
import re
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


CORE = re.compile(r"(?<![\w-])gwt_core(?![\w-])")
LOADERS = ("importlib", "imp", "runpy", "pkgutil")


def core_imports(source, name="<test>"):
    """The lines that import the core, or that could: any text that names it, whatever function it is given to, and any
    import made from a name this scan cannot read. A docstring is not code, so it may name the core."""
    tree = ast.parse(source, name)
    prose = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)}
    lines = set()
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
            loader = any(n.split(".")[0] in LOADERS and n != "importlib.metadata" for n in names)
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""] if not node.level else []
            loader = bool(names) and names[0].split(".")[0] in LOADERS and names[0] != "importlib.metadata"
        else:
            loader = isinstance(node, ast.Name) and node.id in ("__import__", "exec", "eval")
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in prose:
                names = [node.value]
        if loader or any(CORE.search(n) for n in names):
            lines.add(node.lineno)
    return sorted(lines)


@pytest.mark.parametrize("package", ["apply/gwt_apply", "check/gwt_check"])
def test_a_standalone_package_never_imports_the_core(package):
    files = sorted((ROOT / package).rglob("*.py"))
    assert len(files) > 5, "the scan found no package"
    bad = [f"{path.relative_to(ROOT)}:{line}" for path in files
           for line in core_imports(path.read_text(encoding="utf-8"), str(path))]
    assert bad == [], f"{package} must run without gwt_core"


@pytest.mark.parametrize("source", [
    "import gwt_core", "import os, gwt_core.rules as r", "from gwt_core import rules", "from gwt_core.rules import fold",
    "def f():\n    from gwt_core import rules", "import core.gwt_core", "m = load('gwt_core.rules')",
    "import importlib\nimportlib.import_module('gwt_core.rules')", "__import__('gwt_core')",
    "import importlib as il\nil.import_module('gwt_' + 'core')", "import importlib\nimportlib.import_module(name='gwt_core')",
    "from importlib import import_module as load\nload('gwt_' + 'core')", "import importlib.util as u", "exec(text)",
    "import runpy\nrunpy.run_module(name)"])
def test_every_way_to_import_the_core_is_seen(source):
    assert core_imports(source)


def test_a_similar_name_is_not_the_core():
    assert core_imports("import gwt_core_extra\nfrom . import gwt_core\nx = 'my-gwt_core'") == []
    assert core_imports("from importlib.metadata import version\ndef f():\n    'Runs without gwt_core.'") == []


LOAD_ALL = """
import importlib, pathlib, sys
class Watch:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] == "gwt_core":
            sys.exit("asked for " + name)
sys.meta_path.insert(0, Watch())
folder = pathlib.Path(sys.argv[1])
sys.path.insert(0, str(folder.parent))
count = 0
for path in sorted(folder.rglob("*.py")):
    parts = path.relative_to(folder.parent).with_suffix("").parts
    if parts[-1] != "__main__":
        importlib.import_module(".".join(parts[:-1] if parts[-1] == "__init__" else parts))
        count += 1
print(count)
"""


@pytest.mark.parametrize("package", ["apply/gwt_apply", "check/gwt_check"])
def test_every_module_of_a_standalone_package_loads_without_asking_for_the_core(package):
    # The real import, so no way of writing it can hide. The scan above also covers the imports inside a function.
    done = subprocess.run([sys.executable, "-B", "-c", LOAD_ALL, str(ROOT / package)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-400:]
    assert int(done.stdout.split()[-1]) > 5, "the scan found no package"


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
