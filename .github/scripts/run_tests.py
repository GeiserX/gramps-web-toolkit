#!/usr/bin/env python3
"""Run every package's tests, or check that its tests catch the mutations it lists.

A package is a top-level folder with Python tests (a test_*.py file or a tests/ folder
anywhere below it). For each one this runs `python -m pytest -q` inside the folder, then
`<pkg>/ci-extra.sh` when it exists, and prints one ok/FAIL line. A folder that ships a
tool (a `gwt-*` wrapper or a pyproject.toml) and has no Python tests fails, unless
UNTESTED names it with the reason.

With --mutants, every row of `<pkg>/mutants.txt` and of each `<pkg>/mutants.d/*.txt` (one file
per part, so parallel changes never edit the same list) is applied to a scratch copy of the
repository (tests may import sibling packages) and the package's tests run there; a
mutant the tests still pass "survived" and fails the run. Before its first mutant, each
package's tests run once on an unmutated copy: if they fail there, every kill would be
false, so the package fails the run instead. A row is `file | exact text | replacement |
why`; the text must occur exactly once.

Usage:
  python3 .github/scripts/run_tests.py [--only PKG[,PKG...]]
  python3 .github/scripts/run_tests.py --mutants [--only PKG[,PKG...]] [--shard I/N] [--base REF]
  python3 .github/scripts/run_tests.py --rows [--only PKG[,PKG...]]

--shard I/N runs every Nth mutant from the Ith on, so N machines share one run and each row runs once.
--base REF runs only the rows that the changes since REF can affect (see changed_rows), files not yet in git included.
Without it every row runs.
--rows checks the targets without running tests. A timeout during mutation testing fails the run.
Standard library only.
"""
import argparse
import ast
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIN_PYTHON = (3, 11)  # pyproject.toml requires-python; tomllib and fromisoformat behave differently below it

# folders that ship a tool but have no Python tests, and why that is acceptable
UNTESTED = {
    "ocr-bench": "a benchmark harness run by hand against sample scans; it has no pass/fail to test",
    "spanish-poller": "a Node tool; `node --test` runs in its own CI job",
}

PYTEST = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
MUTANT_TIMEOUT = 300  # seconds the tests may take on one mutant (run/ has ~79 subprocess tests, ~170s on CI); a hung mutant is stopped, not waited for


def _skip(p):
    return any(part in ("node_modules", "__pycache__", ".pytest_cache") for part in p.parts)


def has_tests(pkg):
    for p in pkg.rglob("*"):
        if _skip(p):
            continue
        if p.is_file() and re.fullmatch(r"test_.*\.py", p.name):
            return True
        if p.is_dir() and p.name == "tests" and any(p.glob("*.py")):
            return True
    return False


def ships_tool(pkg):
    return (pkg / "pyproject.toml").is_file() or any(p.is_file() for p in pkg.glob("gwt-*"))


def scan():
    """(tested packages, error lines) over the top-level folders."""
    tested, errors = [], []
    for d in sorted(ROOT.iterdir()):
        if not d.is_dir() or d.name.startswith("."):
            continue
        if has_tests(d):
            if d.name in UNTESTED:
                errors.append(f"FAIL {d.name}: has tests now; remove it from UNTESTED in {Path(__file__).name}")
            tested.append(d.name)
        elif ships_tool(d) and d.name not in UNTESTED:
            errors.append(f"FAIL {d.name}: ships a tool but has no tests; add tests, "
                          f"or list it in UNTESTED in {Path(__file__).name} with the reason")
    for name in sorted(set(UNTESTED) - {d.name for d in ROOT.iterdir() if d.is_dir()}):
        errors.append(f"FAIL {name}: listed in UNTESTED but the folder is gone; remove the entry")
    return tested, errors


def summary(out):
    lines = [ln for ln in out.strip().splitlines() if ln.strip()]
    return lines[-1].strip("= ") if lines else "(no output)"


def run_tests(pkgs):
    failed = 0
    for name in pkgs:
        pkg = ROOT / name
        r = subprocess.run(PYTEST, cwd=pkg, capture_output=True, text=True)
        out, ok, what = r.stdout + r.stderr, r.returncode == 0, summary(r.stdout + r.stderr)
        extra = pkg / "ci-extra.sh"
        if ok and extra.is_file():
            e = subprocess.run(["bash", extra.name], cwd=pkg, capture_output=True, text=True)
            out += e.stdout + e.stderr
            ok = e.returncode == 0
            what += ", ci-extra.sh " + ("ok" if ok else f"exit {e.returncode}")
        print(f"{'ok  ' if ok else 'FAIL'} {name:<16} {what}", flush=True)
        if not ok:
            failed += 1
            print(out.rstrip() + "\n", flush=True)
    return failed


def read_mutants(path):
    rows = []
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = [p.strip() for p in line.split(" | ", 3)]
        if len(parts) != 4 or not all(parts[:2]) or not parts[3]:
            raise ValueError(f"{path}:{n}: want `file | exact text | replacement | why`")
        rows.append((n, *parts))
    return rows


def mutant_listings(pkg):
    """<pkg>/mutants.txt, then <pkg>/mutants.d/*.txt by name; a row's file is relative to the package either way."""
    main = [pkg / "mutants.txt"] if (pkg / "mutants.txt").is_file() else []
    return main + sorted(p for p in (pkg / "mutants.d").glob("*.txt") if p.is_file())


COPY_IGNORE = shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", "site", ".venv", "venv", "node_modules")


def _copy_repo(tmp):
    """Copy the whole repository into tmp, so a package's tests can reach its siblings."""
    root = Path(tmp) / "repo"
    shutil.copytree(ROOT, root, ignore=COPY_IGNORE)
    return root


def _control(name):
    """Run the package's tests once on an unmutated copy of the repository."""
    with tempfile.TemporaryDirectory() as tmp:
        return subprocess.run(PYTEST + ["-x"], cwd=_copy_repo(tmp) / name, capture_output=True, text=True,
                              env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})


def row_problems(pkgs):
    """Report invalid listings, missing targets and ambiguous replacements before running pytest."""
    problems = []
    for name in pkgs:
        for listing in mutant_listings(ROOT / name):
            try:
                rows = read_mutants(listing)
            except ValueError as exc:
                problems.append(str(exc))
                continue
            for n, file, text, _repl, _why in rows:
                target = ROOT / name / file
                if Path(file).is_absolute() or not target.resolve().is_relative_to(ROOT.resolve()):
                    problems.append(f"{listing.relative_to(ROOT)}:{n}: target outside the repository: {file}")
                    continue
                hits = target.read_text().count(text) if target.is_file() else 0
                if hits != 1:
                    where = f"{listing.relative_to(ROOT)}:{n} ({file})"
                    problems.append(f"{where}: the text occurs {hits} times in {file}, want exactly once: {text}")
    return problems


def _run_limited(cmd, cwd, env, limit):
    """Run cmd and return the finished process, or None if it ran past `limit` seconds. The whole process group is
    stopped, because a mutant that hangs the tests can leave child processes that keep the output pipes open."""
    if os.name != "posix":
        try:
            return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=limit)
        except subprocess.TimeoutExpired as _timeout:
            return None
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            start_new_session=True)
    try:
        out, err = proc.communicate(timeout=limit)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.communicate()
        return None
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


def shard(text):
    """'2/4' -> (2, 4); argparse reports the ValueError."""
    i, n = map(int, text.split("/"))
    if not 1 <= i <= n:
        raise ValueError(text)
    return i, n


def _git(*args):
    """git's output; a git error stops the run, because an empty answer would read as "nothing changed"."""
    return subprocess.run(["git", "-C", str(ROOT), *args], stdout=subprocess.PIPE, text=True, check=True).stdout


def _git_bytes(*args):
    """git's raw bytes output; preserves check=True without failing UTF-8 decoding on historical blobs."""
    return subprocess.run(["git", "-C", str(ROOT), *args], stdout=subprocess.PIPE, check=True).stdout


def _changes(fork):
    """{path: whether the file was there at `fork`} for every changed file. A file git does not track yet counts as added,
    and --no-renames gives a moved file as one removed and one added."""
    fields = _git("diff", "--name-status", "--no-renames", "-z", fork).split("\0")[:-1]
    changed = {path: status != "A" for status, path in zip(fields[::2], fields[1::2])}
    for path in _git("ls-files", "--others", "--exclude-standard", "-z").split("\0")[:-1]:
        changed.setdefault(path, False)
    return changed


PYTEST_CONFIG = {"conftest.py", "pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "tox.ini", "setup.cfg", "pyproject.toml"}


def _module_name(path):
    """The importable leaf name of a file: a package initializer is imported by its folder name."""
    p = Path(path)
    return p.parent.name if p.name == "__init__.py" else p.stem


def _pytest_toml(data):
    """The [tool.pytest] table of a pyproject.toml, or a fresh sentinel if the file cannot be parsed."""
    try:
        text = data.decode("utf-8") if isinstance(data, bytes) else data
        return tomllib.loads(text).get("tool", {}).get("pytest")
    except (UnicodeDecodeError, tomllib.TOMLDecodeError, AttributeError):
        return object()


def _root_pytest_changed(changed, fork):
    """Whether a repository-root pytest config changed in a way that can affect every package's tests."""
    for path, old in changed.items():
        if "/" in path or path not in PYTEST_CONFIG:
            continue
        if path != "pyproject.toml":
            return True
        cur = _pytest_toml((ROOT / path).read_bytes()) if (ROOT / path).exists() else None
        prev = _pytest_toml(_git_bytes("show", f"{fork}:{path}")) if old else None
        if cur != prev:
            return True
    return False


def _less_guarded(name, targets, changed, fork):
    """Which of `targets`, the files that the rows of package `name` change, its tests may guard less after this change.

    An edited test counts for the files it names, and for the files that no test of the package names: a test can reach
    those through a command. All targets count when an edited test names none of them, when a file that no row changes is
    edited (a helper, a fixture, a module without rows), and when a pytest config file (conftest.py, pytest.ini,
    .pytest.ini, pytest.toml, .pytest.toml, tox.ini, setup.cfg, pyproject.toml) is new or edited, because nothing says
    which rows it affects. A new test or data file takes nothing away from the tests that were there."""
    own = {path: old for path, old in changed.items() if path.startswith(f"{name}/")}
    edited = {path for path, old in own.items() if old and re.fullmatch(r"test_.*\.py", Path(path).name)}
    known = targets.union(edited)
    if any((Path(path).name in PYTEST_CONFIG or (old and path not in known))
           and not path.startswith((f"{name}/mutants.txt", f"{name}/mutants.d/")) for path, old in own.items()):
        return targets
    if not edited:
        return set()
    stems = {_module_name(target) for target in targets}

    def named(text):
        return {stem for stem in stems if re.search(rf"\b{re.escape(stem)}\b", text)}

    texts = {path: _git_bytes("show", f"{fork}:{path}").decode("utf-8", errors="replace") for path in edited}
    cur_texts = {path: ((ROOT / path).read_bytes().decode("utf-8", errors="replace") if (ROOT / path).exists() else "")
                 for path in edited}
    hits = [named(Path(path).stem.removeprefix("test_") + "\n" + texts[path] + "\n" + cur_texts[path]) for path in edited]
    if not all(hits):
        return targets
    for test in (ROOT / name).rglob("test_*.py"):  # with the edited ones, the tests as they were at `fork`
        path = test.relative_to(ROOT).as_posix()
        if path not in changed and not _skip(test):
            texts[path] = test.read_bytes().decode("utf-8", errors="replace")
    affected = set().union(*hits, stems - named("\n".join(texts.values())))
    return {target for target in targets if _module_name(target) in affected}


def _importers(name, targets, changed):
    """The `targets` that import a changed target of package `name` directly, by module or package name."""
    moved = {_module_name(path) for path in targets & changed.keys() if path.startswith(f"{name}/")}
    found = set()
    for target in targets if moved else ():
        if target.endswith(".py"):
            for node in ast.walk(ast.parse((ROOT / target).read_bytes())):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    names = [alias.name for alias in node.names] + [getattr(node, "module", None) or ""]
                    parts = {part for n in names for part in n.split(".") if part}
                    if getattr(node, "level", 0):
                        for parent in Path(target).parents[node.level - 1:]:
                            pos = parent.as_posix()
                            if pos == name or pos.startswith(f"{name}/"):
                                parts.add(parent.name)
                    if moved & parts:
                        found.add(target)
    return found


def changed_rows(pkgs, base):
    """The {(listing, line number)} of the rows that the changes since `base` left the common history can affect:
    a new or edited row; a row whose target file changed, whichever package lists it; a row whose target imports a
    changed file of the same package; a row that the package's tests may guard less now (see _less_guarded); and every
    row in the repository when a root pytest config changed."""
    fork = _git("merge-base", base, "HEAD").strip()
    changed = _changes(fork)
    root_cfg = _root_pytest_changed(changed, fork)
    new, near = set(), set()
    by_pkg = []
    for name in pkgs:
        rows = []
        for listing in mutant_listings(ROOT / name):
            rel = listing.relative_to(ROOT).as_posix()
            lines = listing.read_text().splitlines()
            before = set(lines)
            if rel in changed:
                before = set(_git("show", f"{fork}:{rel}").splitlines()) if changed[rel] else set()
            for n, file, _text, _repl, _why in read_mutants(listing):
                rows.append(((listing, n), (ROOT / name / file).resolve().relative_to(ROOT.resolve()).as_posix()))
                if lines[n - 1] not in before:
                    new.add((listing, n))
        by_pkg.append((name, rows))
    all_targets = {target for _name, rows in by_pkg for _row, target in rows}
    imported = set()
    if not root_cfg:
        for pkg in {Path(target).parts[0] for target in all_targets if len(Path(target).parts) > 1}:
            pkg_targets = {target for target in all_targets if target.startswith(f"{pkg}/")}
            imported.update(_importers(pkg, pkg_targets, changed))
    for name, rows in by_pkg:
        targets = {target for _row, target in rows}
        affected = targets if root_cfg else {*changed, *_less_guarded(name, targets, changed, fork), *imported}
        near.update(row for row, target in rows if target in affected)
    print(f"{len(changed)} files changed since {base}: {len(new)} new rows and {len(near - new)} rows near the change", flush=True)
    return new.union(near)


def _annotate(text):
    """Show `text` as an error on the GitHub checks page, which reads workflow commands from both output streams. It goes
    to stderr, so the report on stdout stays the same everywhere. Folding the text leaves no CR or LF to escape."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print("::error::" + " ".join(text.split()).replace("%", "%25"), file=sys.stderr, flush=True)


def run_mutants(pkgs, part=(1, 1), base=None):
    total = killed = seen = 0
    problems = row_problems(pkgs)
    if problems:  # a row that cannot apply fails the run now, not after the 20 minutes of mutants before it
        for p in problems:
            print(f"FAIL {p}", flush=True)
            _annotate(f"FAIL {p}")
        print(f"{len(problems)} mutants rows cannot apply; no mutant was run")
        return len(problems)
    wanted = changed_rows(pkgs, base) if base is not None else None
    for name in pkgs:
        listings = mutant_listings(ROOT / name)
        if not listings:
            continue
        try:
            rows = [(listing, *row) for listing in listings for row in read_mutants(listing)]
        except ValueError as exc:
            problems.append(str(exc))
            continue
        if wanted is not None:
            rows = [row for row in rows if row[:2] in wanted]
        mine = [row for k, row in enumerate(rows, seen) if k % part[1] == part[0] - 1]
        seen += len(rows)
        if not mine:
            continue
        control = _control(name)
        if control.returncode != 0:
            problems.append(f"{name}: the tests fail on an unmutated copy, so no mutant can be counted as killed:\n"
                            f"{summary(control.stdout + control.stderr)}")
            continue
        for listing, n, file, text, repl, why in mine:
            where = f"{listing.relative_to(ROOT)}:{n} ({file})"
            with tempfile.TemporaryDirectory() as tmp:
                copy = _copy_repo(tmp) / name
                target = copy / file
                src = target.read_text() if target.is_file() else None
                hits = src.count(text) if src is not None else 0
                if hits != 1:
                    problems.append(f"{where}: the text occurs {hits} times in {file}, want exactly once: {text}")
                    continue
                target.write_text(src.replace(text, repl))
                r = _run_limited(PYTEST + ["-x"], copy, {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, MUTANT_TIMEOUT)
            if r is None:
                problems.append(f"{where}: the tests ran longer than {MUTANT_TIMEOUT}s on this mutant and were stopped; "
                                f"it probably makes them run without end: {why}")
                continue
            total += 1
            if r.returncode == 0:
                print(f"SURVIVED {where}: {why}", flush=True)
                _annotate(f"SURVIVED {where}: {why}")
            elif r.returncode == 1:
                killed += 1
                print(f"killed   {where}", flush=True)
            else:
                problems.append(f"{where}: pytest exit {r.returncode}, not a test failure:\n{summary(r.stdout + r.stderr)}")
    for p in problems:
        print(f"FAIL {p}", flush=True)
        _annotate(f"FAIL {p}")
    print(f"{total} mutants, {killed} killed")
    return (total - killed) + len(problems)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--only", action="append", default=[], metavar="PKG",
                    help="run only these packages (comma-separated or repeated)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--mutants", action="store_true", help="apply each <pkg>/mutants.txt row and fail if tests still pass")
    mode.add_argument("--rows", action="store_true",
                    help="only check that every mutants row can apply (file exists, text occurs once); runs no test")
    ap.add_argument("--shard", type=shard, metavar="I/N", help="with --mutants: run only part I of N")
    ap.add_argument("--base", metavar="REF", help="with --mutants: run only the rows the changes since REF can affect")
    args = ap.parse_args(argv)
    if args.shard and not args.mutants:
        ap.error("--shard needs --mutants")
    if args.base is not None and not args.mutants:
        ap.error("--base needs --mutants")
    if sys.version_info < MIN_PYTHON:  # below it, tests fail with errors that look like bugs in the repo
        print("FAIL: Python %d.%d or newer is needed (this is %d.%d); on an older Python some tests fail or cannot be collected"
              % (MIN_PYTHON + sys.version_info[:2]))
        return 1
    tested, errors = scan()
    if not tested:
        print("FAIL: found no tested packages; the scan itself is broken")
        return 1
    only = [p for arg in args.only for p in arg.split(",") if p.strip()]
    selected = [p for p in tested if not only or p in only]
    if args.mutants:
        return 1 if run_mutants(selected, args.shard or (1, 1), args.base) else 0
    unknown = sorted(set(only) - set(tested))
    if unknown:
        print(f"FAIL: no tested package named {', '.join(unknown)}; packages: {', '.join(tested)}")
        return 1
    for e in errors:
        print(e)
    if args.rows:
        problems = row_problems(selected)
        for p in problems:
            print(f"FAIL {p}")
        if errors or problems:
            print(f"{len(problems)} invalid mutation rows, {len(errors)} package errors")
            return 1
        print("all mutation rows apply")
        return 0
    failed = run_tests(selected)
    return 1 if failed or errors else 0


if __name__ == "__main__":
    sys.exit(main())
