---
title: "Check that every gwt command resolves: install doctor"
description: "Check offline that each gramps-web-toolkit command points to a real module and function, and that the packaging settings agree with each other."
---

# Install doctor

`doctor/gwt_install_doctor.py` is an offline, read-only diagnostic of how this
toolkit is packaged. It answers: will each `[project.scripts]` console script
resolve to a real module and function, and is the packaging config consistent?

```
python3 doctor/gwt_install_doctor.py [--root DIR] [--json] [--strict]
```

Exit codes: `0` ok, `1` errors (or warnings with `--strict`), `2` for unusable input or a missing TOML parser, and `3` for an internal error.

## What it does

- The toolkit requires Python 3.11 or newer. The doctor uses the standard
  library’s `tomllib`. When run directly without it, the doctor reports
  `toml-parser-unavailable` and exits 2. Its summary counts that as one
  `unknown`, not as an error.
- For each console script, resolves the module through the wheel `packages`,
  `force-include` map, and `dev-mode-dirs`, then parses the file with `ast`
  and looks for a binding of the target name. Nothing is imported or run.
- Checks that wheel package directories exist, force-include sources exist,
  dev-mode dirs exist, and the readme / license files exist.
- Warns when a script is reachable only through editable-install dirs (`dev-only`).
- Looks up optional tools and the console scripts on `PATH` with `shutil.which`.
- Checks source paths against the checkout root and destinations against the wheel root.

## What it deliberately does not do

No network, subprocess, shell, installs, credential reads, or writes. Because
it never imports anything, it cannot know whether an optional extra (such as
`mh` → `playwright`) is installed. Those are reported as `installed: "unknown"`,
along with which scripts statically import the extra's packages.
PATH results are informational only.

## Output

Human summary by default; `--json` emits the full report: `scripts`
(status and issues per script), `packaging`, `extras`, `tools`, `summary`, `ok`.
The doctor reports `error`, `warning` or `unknown` for individual issues.
A conditional binding, dynamic lookup or unresolved attribute can produce
`unknown` even when the command exits 0. Check `status` and the issue list
for details. Optional dependency installation is reported separately.

## Limits

Static analysis cannot confirm callability. The doctor recognizes namespace
packages and files or directories mapped by `force-include`. For example,
`pkg.mod:main` resolves through `pkg/mod/__init__.py` or `pkg/mod.py`, in the
order Python takes them, and a module `pkg/mod.py` hides a namespace directory
`pkg/mod/`. A name bound only in a branch, after `and` or `or`, in a
comprehension or by a `case` pattern counts as conditional, so it is `unknown`.
`imported_by_scripts` matches a requirement's name to the import name, so an
extra whose package imports under another name (Pillow imports as `PIL`) lists
no script. A
`force-include` directory mapped to `/` puts its contents at the wheel root.
Module files are parsed as Python reads them, so a UTF-8 BOM or a coding
declaration is fine.

## Tests

Run `python3 -m unittest doctor/test_install_doctor.py` from the checkout.
The tests use synthetic temporary directories.
