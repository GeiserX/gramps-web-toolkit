---
title: "Contributor guide: run the tests and build the docs"
description: "Run the test suites and mutation checks, register a new tool, build the documentation site, and follow the rules for a change and a release."
---

# Development

Each folder is one tool with its own tests. A change touches one folder, its page under `docs/`, and its line in the README when the tool's one-line summary changes.

## Run the tests

```sh
python3 -m pip install requests pytest pillow
python3 .github/scripts/run_tests.py              # every package
python3 .github/scripts/run_tests.py --only apply # one package (comma-separate several)
python3 .github/scripts/run_tests.py --shard 1/4  # the first quarter, as one CI runner runs it
(cd spanish-poller && node --test)
```

Run the script from the repository root rather than running `pytest` across the whole checkout: packages can contain test files with the same module name (for example, `apply/tests/test_act.py` and `check/tests/test_act.py`). Pillow is a test dependency because Check exercises downloads with generated images.

`run_tests.py` finds every top-level folder with Python tests (a `test_*.py` file or a `tests/` folder), runs `python -m pytest -q` inside it, then the folder's `ci-extra.sh` when there is one (`check/ci-extra.sh` runs the `gwt-check` self-test), and prints one `ok` or `FAIL` line per package. Run it with Python 3.11 or newer, as `pyproject.toml` requires: on an older Python the script stops with one line saying so, instead of letting tests fail in ways that look like bugs in the repo (some need `tomllib`, and `fromisoformat` reads offsets differently). A new tool needs no CI edit: give its folder tests and CI runs them. A folder that ships a tool (a `gwt-*` wrapper or a `pyproject.toml`) with no tests fails the run, unless `UNTESTED` in the script names it with the reason.

CI splits that run over four runners with `--shard I/4`: every package still runs, each on exactly one shard, so the wall time is a quarter of the run and nothing is skipped. The check the merge gate reads is still named `python`, and it is green only when all four shards ran and passed.

### Persistent virtualenvs

The test and docs virtualenvs live outside the clone, under `~/workspace/gwt-venvs/`, so they survive a VM
restart. Virtualenvs in `/tmp` do not: they are wiped with every restart and have to be recreated. The docs
venv needs Python 3.11 or newer (zensical 0.1.x); use the same Python the CI uses.

```sh
python3 -m venv ~/workspace/gwt-venvs/pytest
~/workspace/gwt-venvs/pytest/bin/pip install 'pytest==9.2.0' 'requests==2.34.2' pillow
python3 -m venv ~/workspace/gwt-venvs/zensical
~/workspace/gwt-venvs/zensical/bin/pip install -r docs/requirements-docs.txt # zensical==0.1.4
```

Use them by their full path instead of `python3 -m`:

```sh
~/workspace/gwt-venvs/pytest/bin/python .github/scripts/run_tests.py
~/workspace/gwt-venvs/zensical/bin/zensical build --clean --strict
```

Verify a venv after creating or repairing it: `~/workspace/gwt-venvs/pytest/bin/pytest --version` (9.2.0) and one
package run, e.g. `(cd core && ~/workspace/gwt-venvs/pytest/bin/python -m pytest -q test_doccheck.py)` (a
self-contained test file; the dispatcher tests need every package on the path, which only run_tests.py sets up);
`~/workspace/gwt-venvs/zensical/bin/zensical --version` (0.1.4) and a `zensical build --clean --strict` on a
scratch copy of the tree, never in the worktree itself, since the build writes `site/`. To repair a broken venv,
delete its folder and recreate it with the commands above. Never copy a venv from another location: the paths
baked into it point at the old one.

CI runs the same script on every pull request ([ci.yml](https://github.com/HALCONDEORO/gramps-web-toolkit/blob/main/.github/workflows/ci.yml)), and `node --test` for `spanish-poller` in its own job.

CI also builds the package in a `wheel` job: `.github/scripts/check_wheel.sh` installs the wheel into a clean virtualenv outside the clone and runs `gwt --version`, `gwt <tool> --help` and `gwt-<tool> --help` for every tool, then `gwt check selftest`. A new Python tool needs its module in the wheel config and its `gwt-<tool>` line in `[project.scripts]` of the root `pyproject.toml`. The dispatcher picks up that script automatically; a row in `TOOLS` in `core/gwt_core/cli.py` is optional for a custom description or launcher. CI derives its expected alias list from `[project.scripts]` and checks both spellings from the installed wheel. The `wheel` job starts with `.github/scripts/check_wheel_sweep.py`: every folder holding `gwt_*.py` modules, `gwt-*` launcher files or a `gwt_*` subpackage (a directory with `__init__.py`, the layout lint uses) must be in `dev-mode-dirs`, every module and subpackage must reach the wheel and every launcher must have a script entry or a row in `TOOLS`, so miss any of them and the `wheel` job fails before it even builds. A launcher without the executable bit still counts and gets a warning. A folder that must stay out of the distribution goes in the sweep's exemption lists, with the reason; an exemption whose reason is empty fails the sweep.

No test needs a Gramps Web server or a FamilySearch or MyHeritage account. The `apply` tests run against an in-process fake of the Gramps Web API, and the `gwt-mh` tests read invented fixture pages.

## Mutants: prove a test can fail

A test that passes whether or not its guard is there protects nothing. `<pkg>/mutants.txt` lists guards with the mutation that removes each one:

```text
gwt_apply/ops.py | if name == "merge_person" and set(op.get("use_loser") or []) - set(USE_LOSER): | if False: | validate refuses an unknown use_loser vital
```

The four fields are the file (relative to the package), the exact text to replace (it must occur exactly once), the replacement, and what the guard protects. `python3 .github/scripts/run_tests.py --mutants [--only PKG]` copies the package to a scratch folder once per row, applies the replacement, and runs the package's tests there. The run fails when a mutant survives (the tests still pass), or when a row's text is not found. `python3 .github/scripts/run_tests.py --rows [--only PKG]` runs only that check and no test, so a row can be verified before pushing. Before any mutant runs, every row of every listing is checked once, in about a second: its file must exist and its text must occur exactly once. This covers rows a pull request would not reach within its 20 minutes, so new code that repeats a line some row targets fails at once, not after the mutants before it.

Rows can also go in `<pkg>/mutants.d/*.txt`, same format, read after `mutants.txt` in name order; a new gwt-read source puts its rows in `read/mutants.d/<id>.txt`, so changes made at the same time never edit one file. When you add a guard, add its row and a test that fails with the row applied. A pull request runs only the rows its changes can affect: `--changed-files` receives the paths `git diff` prints and the runner keeps the rows whose target file changed, a row whose target imports a changed file of the same package, the rows of a changed listing, every row of a package whose test or helper changed, and every row in the repository when a root pytest config changed. `--base REF` takes that path list from `git diff REF...HEAD` instead. CI runs those rows over four runners with `--mutants --shard I/4`: every selected row still runs, each on exactly one shard, so the split replaces the twenty-minute budget rather than adding to it (a budget stops starting rows and names the ones it left; the split runs them all, a quarter per runner). The check the merge gate reads is still named `mutants`, and it is green only when all four shards ran and passed. The full list runs every night on `main` and on demand (Actions, CI, Run workflow), also over the four shards; a surviving mutant there fails that run. `--shard I/N` cannot be combined with `--budget`, on purpose: a row skipped in one shard is a row nobody ran. The tests get 120 seconds on each mutant. A mutant that keeps them running (for example one that removes a stop condition) is stopped with its whole process group, named in the log as a problem, and the run goes on; it fails the run, but it no longer hangs the job.

## Releases and the changelog

The version comes from git tags (hatch-vcs): a `v0.2.0` tag builds 0.2.0, and a commit after it builds `0.2.1.devN+g<sha>`. `gwt --version` in a clone prints the same shape, read from git. Pushing a `v*` tag runs [release.yml](https://github.com/HALCONDEORO/gramps-web-toolkit/blob/main/.github/workflows/release.yml): it builds the sdist and wheel, publishes them to PyPI through trusted publishing, and creates the GitHub release from the tag's section of [CHANGELOG.md](https://github.com/HALCONDEORO/gramps-web-toolkit/blob/main/CHANGELOG.md). It stops before publishing when that section is missing or has no `### Change lists` heading. A manual run of the workflow is a dry run that publishes a dev build to TestPyPI only. To release, rename `## [Unreleased]` to `## [X.Y.Z] - YYYY-MM-DD`, merge that, then tag the merge commit and push the tag.

Every pull request that changes how an existing change list behaves (an op newly refused, a newly required field, a different skip or duplicate rule, a different default, in `gwt-apply` or in what `gwt-import-excel` writes) adds a line under `### Change lists` in the Unreleased section of `CHANGELOG.md`. Other user-facing changes go under Added, Changed or Fixed. To avoid two pull requests editing the same line, a change may instead be one file in `changelog.d/` (`<name>.added.md`, `.changed.md`, `.fixed.md` or `.change-lists.md`); `python3 changelog.d/assemble.py --write` moves the fragments into the Unreleased section before a release (see `changelog.d/README.md`).

## Build this site

```sh
python3 -m pip install -r docs/requirements-docs.txt
python3 -m zensical serve                          # http://127.0.0.1:8000, rebuilds on save
python3 -m zensical build --clean --strict         # the build CI runs
python3 -I .github/scripts/site-check.py site      # the check CI runs after it
```

The site is built with [Zensical](https://zensical.org/) from `docs/` and `zensical.toml`. The strict build fails on a broken link, a link to a missing heading, a link that leaves `docs/`, or a link to an excluded file (a capitalised `.md`); link a file outside `docs/` by its GitHub URL. `site-check.py` fails on what the build lets through: a page left out of the nav, a nav entry for a missing file, a missing image, a link rooted at `/`. A push to `main` that changes the docs publishes the site.

## Rules for a change

- Every change reaches `main` through a pull request with green CI. Commits follow [Conventional Commits](https://www.conventionalcommits.org).
- No private data. Examples and test data are invented: no real people's names from anyone's tree, no real case numbers, tree ids, hostnames, IP addresses, accounts or email addresses. Public records, such as a Gaceta page or a published parish entry, are fine with their source.
- Never commit a secret, a certificate or a configuration file with credentials.
- A new trap goes into [Hard-won lessons](hard-won.md): what happened, why, and the rule.
- A block by a site means stop. A page or recipe never advises changing network route, browser profile or user agent to get past a block, never solves a captcha by program, and never loops over a site in a browser to download. It says: stop, wait hours, resume one request at a time with the cache, and tell the person who decides.

Security problems go through the [security policy](https://github.com/HALCONDEORO/gramps-web-toolkit/blob/main/SECURITY.md), never a public issue. The toolkit is licensed [GPL-3.0-or-later](https://github.com/HALCONDEORO/gramps-web-toolkit/blob/main/LICENSE).

### Functional checks from the installed wheel

The wheel job checks imports and help across entry points. Separately it reports
fixture coverage of the actual `gwt-check` rule registry and executes five
local functional cases from the wheel: the Check self-test, Ledger's treatment of
partial catalogue coverage, and Mailcheck's duplicate-reference stop despite a
changed subject, plus writing and rereading an invented Ledger in a temporary
folder. An inventory maps each entry point to its packaging probe and lists only
the functional modes exercised here; dispatcher aliases and read sources stay
separate from console entry points. A rule without a corresponding planted fixture or a failed
functional case fails this job. The self-test must exit zero and emit exactly
one final successful summary with the exact fixture count and zero problems. The other help probes are not functional tests.
The report records that live Gramps audits, real writes and emails do not run here.

### Preserve critical guide prose

`site-check.py` also checks the Toolkit guide sections listed in its
`GUIDE_CRITICAL_FIELDS` contract when the guide appears in the configured nav.
Each named heading anchor must still occur in its declared section. Entries
need nonempty distinct titles and anchors and each required access label needs
a value in article prose. A label that appears only in a table, template or collapsed
section does not satisfy that check. Ordinary tables remain allowed. If a configured entry moves, is renamed or removed intentionally, update the
anchor contract with the guide so reviewers can see the change. The check inspects structure, not CSS or font
size; it does not replace a mobile viewport review when changing a layout.

Run the independent local structural tests with Python 3.11 or later:

```sh
python3 .github/scripts/test_site_check_guide_fields.py
```

A tool that needs `tomllib` run on Python 3.10 or older says that it needs 3.11 and how to run it, instead of a `ModuleNotFoundError`.
