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
  python3 .github/scripts/run_tests.py [--only PKG[,PKG...]] [--shard I/N]
  python3 .github/scripts/run_tests.py --mutants [--only PKG[,PKG...]] [--shard I/N]
  python3 .github/scripts/run_tests.py --mutants --changed-files FILE [--budget SECONDS]
  python3 .github/scripts/run_tests.py --mutants --base REF [--budget SECONDS]
  python3 .github/scripts/run_tests.py --rows [--only PKG[,PKG...]]

--changed-files FILE (one repository-relative path per line, as `git diff --name-only` prints) keeps only
the rows that those paths can affect (see changed_rows: a row whose target file changed, a row whose target
imports a changed file of the same package, a row in a changed listing, a row that the package's tests may
guard less now, and every row when a root pytest config changed); --base REF takes the same paths from
`git diff REF...HEAD` plus the files git does not track yet. --budget SECONDS stops starting new mutants
after that long and says how many were left, without failing. A pull request uses both; the full list
still runs on main (nightly), so a skipped row is late, never lost.

--shard I/N runs every Nth selected item from the Ith - the packages of a plain run, or the
mutant rows with --mutants - using the same checkout and filters for all shards, so the shards
together are the whole run, each item once. It cannot be combined with --budget: a budget skips
rows, and a row skipped in one shard is a row nobody ran.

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
import time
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
MUTANT_TIMEOUT = 120  # seconds the tests may take on one mutant; a mutant that stops the tests from ending is named, not waited for


def _annotate(text):
    """Say why a job is red in a place that needs no log to read: a GitHub annotation.

    The mutants job runs for twenty minutes and its log is only readable with repository admin, so a red job
    used to say nothing to whoever opened the pull request. An annotation is public on the check run, and it
    cannot carry a newline, so the text is folded onto one line."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    print("::error::" + " ".join(str(text).split()), flush=True)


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
    """Every row of every listing, whether or not this run would reach it: a listing that cannot be read, a target
    file that is missing, or a text that does not occur exactly once. Nothing runs, so it answers in a second."""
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
                hits = target.read_text().count(text) if target.is_file() else 0
                if hits != 1:
                    where = f"{listing.relative_to(ROOT)}:{n} ({file})"
                    problems.append(f"{where}: the text occurs {hits} times in {file}, want exactly once: {text}")
    return problems


def _run_limited(cmd, cwd, env, limit):
    """Run cmd and return the finished process, or None if it ran past `limit` seconds. The whole process group is
    stopped, because a mutant that hangs the tests can leave child processes that keep the output pipes open."""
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
    """Convert a one-based I/N into a part and total for argparse."""
    i, n = map(int, text.split('/'))
    if not 1 <= i <= n:
        raise ValueError(text)
    return i, n


def pick_shard(items, part):
    """The items of one shard: every Nth from the Ith, so the shards together are the whole list, each item once.

    Round-robin rather than a contiguous block, because the list is alphabetical: a block would put the heavy
    packages of one half of the alphabet in one shard and leave another with nothing to do."""
    i, n = part
    return [item for index, item in enumerate(items) if index % n == i - 1]


def _module_name(path):
    """The importable leaf name of a file: a package initializer is imported by its folder name."""
    p = Path(path)
    return p.parent.name if p.name == "__init__.py" else p.stem


PYTEST_CONFIG = {"conftest.py", "pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "tox.ini", "setup.cfg"}


def root_pytest_changed(changed):
    """Whether a repository-root pytest config changed, which can affect every package's tests."""
    return any("/" not in path and Path(path).name in PYTEST_CONFIG for path in changed)


def less_guarded(name, targets, changed):
    """Which of `targets`, the files that the rows of package `name` change, its tests may guard less after this change.

    All targets count when a file that no row of the package changes is edited (a test, a helper, a fixture, a pytest
    config), because nothing says which rows it reaches. A changed test alone narrows to the targets it names by module,
    plus the targets no test of the package names: a test can reach those through a command."""
    own = {path for path in changed if path.startswith(f"{name}/")}
    edited = {path for path in own if re.fullmatch(r"test_.*\.py", Path(path).name)}
    if any(path not in targets and path not in edited
           and not path.startswith((f"{name}/mutants.txt", f"{name}/mutants.d/")) for path in own):
        return targets
    if not edited:
        return set()
    stems = {_module_name(target) for target in targets}

    def named(text):
        return {stem for stem in stems if re.search(rf"\b{re.escape(stem)}\b", text)}

    texts = {path: ((ROOT / path).read_bytes().decode("utf-8", errors="replace") if (ROOT / path).exists() else "")
             for path in edited}
    hits = [named(Path(path).stem.removeprefix("test_") + "\n" + texts[path]) for path in edited]
    if not all(hits):
        return targets
    for test in (ROOT / name).rglob("test_*.py"):
        path = test.relative_to(ROOT).as_posix()
        if path not in changed and not _skip(test):
            texts[path] = test.read_bytes().decode("utf-8", errors="replace")
    affected = set().union(*hits, stems - named("\n".join(texts.values())))
    return {target for target in targets if _module_name(target) in affected}


def importers(name, targets, changed):
    """The `targets` that import a changed target of package `name` directly, by module or package name."""
    moved = {_module_name(path) for path in targets & changed if path.startswith(f"{name}/")}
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


def changed_rows(pkgs, changed):
    """The {(listing, line number)} of the rows a change to `changed` (repository-relative paths) can affect: a row
    whose target file changed, whichever package lists it; a row whose target imports a changed file of the same
    package; a row that the package's tests may guard less now (see less_guarded); a row in a changed listing; and
    every row in the repository when a root pytest config changed."""
    changed = set(changed)
    root_cfg = root_pytest_changed(changed)
    near = set()
    by_pkg = []
    for name in pkgs:
        rows = []
        for listing in mutant_listings(ROOT / name):
            for n, file, _text, _repl, _why in read_mutants(listing):
                rows.append(((listing, n), (ROOT / name / file).resolve().relative_to(ROOT.resolve()).as_posix()))
        by_pkg.append((name, rows))
    all_targets = {target for _name, rows in by_pkg for _row, target in rows}
    imported = set()
    if not root_cfg:
        for pkg in {Path(target).parts[0] for target in all_targets if len(Path(target).parts) > 1}:
            imported.update(importers(pkg, {t for t in all_targets if t.startswith(f"{pkg}/")}, changed))
    for name, rows in by_pkg:
        targets = {target for _row, target in rows}
        listings = {listing.relative_to(ROOT).as_posix() for listing in mutant_listings(ROOT / name)}
        affected = targets if root_cfg else {*changed, *less_guarded(name, targets, changed), *imported}
        near.update(row for row, target in rows if target in affected)
        near.update(row for row, _target in rows if row[0].relative_to(ROOT).as_posix() in changed)
    print(f"{len(changed)} files changed: {len(near)} rows near the change", flush=True)
    return near


def git_changes(base):
    """The repository-relative paths that differ between `base` and HEAD, with a file git does not track yet counted."""
    out = subprocess.run(["git", "-C", str(ROOT), "diff", "--name-only", "--no-renames", f"{base}...HEAD"],
                         stdout=subprocess.PIPE, text=True, check=True).stdout.split()
    out += subprocess.run(["git", "-C", str(ROOT), "ls-files", "--others", "--exclude-standard"],
                          stdout=subprocess.PIPE, text=True, check=True).stdout.split()
    return set(out)


def scoped_rows(rows, wanted):
    """The rows a run keeps: every one when no --base was given, only the selected ones otherwise."""
    return rows if wanted is None else [row for row in rows if (row[0], row[1]) in wanted]


def run_mutants(pkgs, changed=None, budget=None, part=(1, 1)):
    total = killed = skipped = offset = 0
    problems = row_problems(pkgs)
    if problems:  # a row that cannot apply fails the run now, not after the 20 minutes of mutants before it
        for p in problems:
            print(f"FAIL {p}", flush=True)
        print(f"{len(problems)} mutants rows cannot apply; no mutant was run")
        return len(problems)
    wanted = changed_rows(pkgs, changed) if changed is not None else None
    started = time.monotonic()
    for name in pkgs:
        listings = mutant_listings(ROOT / name)
        if not listings:
            continue
        try:
            rows = [(listing, *row) for listing in listings for row in read_mutants(listing)]
        except ValueError as exc:
            problems.append(str(exc))
            continue
        rows = scoped_rows(rows, wanted)
        mine = [row for i, row in enumerate(rows, offset) if i % part[1] == part[0] - 1]
        offset += len(rows)
        if not mine:
            continue
        control = _control(name)
        if control.returncode != 0:
            problems.append(f"{name}: the tests fail on an unmutated copy, so no mutant can be counted as killed:\n"
                            f"{summary(control.stdout + control.stderr)}")
            continue
        for i, (listing, n, file, text, repl, why) in enumerate(mine):
            if budget is not None and time.monotonic() - started > budget:
                skipped += len(mine) - i
                print(f"budget of {budget}s reached: {name}: {len(mine) - i} mutants not run here (the nightly run on main covers them)", flush=True)
                break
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
    print(f"{total} mutants, {killed} killed" + (f", {skipped} skipped for time" if skipped else ""))
    return (total - killed) + len(problems)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--only", action="append", default=[], metavar="PKG",
                    help="run only these packages (comma-separated or repeated)")
    ap.add_argument("--mutants", action="store_true", help="apply each <pkg>/mutants.txt row and fail if tests still pass")
    ap.add_argument("--rows", action="store_true",
                    help="only check that every mutants row can apply (file exists, text occurs once); runs no test")
    ap.add_argument("--changed-files", metavar="FILE", help="with --mutants: only the rows that the paths in FILE can affect")
    ap.add_argument("--base", metavar="REF", help="with --mutants: the same, with the paths taken from git diff REF...HEAD")
    ap.add_argument("--budget", type=int, metavar="SECONDS", help="with --mutants: stop starting new mutants after this long")
    ap.add_argument("--shard", type=shard, metavar="I/N",
                    help="run only part I of N: the packages of a plain run, or the mutant rows with --mutants")
    args = ap.parse_args(argv)
    if args.shard is not None and (args.rows or args.budget is not None):
        ap.error("--shard cannot be combined with --rows or --budget")
    if sys.version_info < MIN_PYTHON:  # below it, tests fail with errors that look like bugs in the repo
        print("FAIL: Python %d.%d or newer is needed (this is %d.%d); on an older Python some tests fail or cannot be collected"
              % (MIN_PYTHON + sys.version_info[:2]))
        return 1
    tested, errors = scan()
    if not tested:
        print("FAIL: found no tested packages; the scan itself is broken")
        return 1
    only = [p for arg in args.only for p in arg.split(",") if p.strip()]
    if args.rows:
        problems = row_problems([p for p in tested if not only or p in only])
        for p in problems:
            print(f"FAIL {p}")
        print(f"{len(problems)} mutants rows cannot apply" if problems else "all mutants rows apply")
        return 1 if problems else 0
    if args.mutants:
        pkgs = [p for p in tested if not only or p in only]
        if args.changed_files and args.base:
            ap.error("--changed-files and --base cannot be combined")
        changed = None
        if args.changed_files:
            changed = {l.strip() for l in Path(args.changed_files).read_text().splitlines() if l.strip()}
        elif args.base:
            changed = git_changes(args.base)
        return 1 if run_mutants(pkgs, changed, args.budget, args.shard or (1, 1)) else 0
    unknown = sorted(set(only) - set(tested))
    if unknown:
        print(f"FAIL: no tested package named {', '.join(unknown)}; packages: {', '.join(tested)}")
        return 1
    for e in errors:
        print(e)
    chosen = pick_shard([p for p in tested if not only or p in only], args.shard or (1, 1))
    if args.shard:  # the log of one shard says what it was asked to run, not only what it found
        print(f"shard {args.shard[0]}/{args.shard[1]}: {len(chosen)} package(s) of this run", flush=True)
    failed = run_tests(chosen)
    return 1 if failed or errors else 0


if __name__ == "__main__":
    sys.exit(main())
