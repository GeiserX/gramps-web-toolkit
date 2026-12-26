#!/usr/bin/env bash
# Builds the wheel, installs it into a clean venv with the checkout off sys.path, and runs every tool
# from it: `gwt --version`, `gwt <tool> --help` and `gwt-<tool> --help` for each, and `gwt check selftest`.
# A tool file missing from the wheel fails here, not on a user's machine.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
# First the cheap half: every package folder of the repo must be wired into pyproject (or exempt
# with a reason there). The venv checks below learn the tool list from pyproject itself, so a
# folder missing from pyproject would pass them green without ever being checked.
python3 "$root/.github/scripts/check_wheel_sweep.py" "$root"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
python3 -m pip wheel --no-deps -q -w "$work/dist" "$root"
python3 -m venv "$work/venv"
"$work/venv/bin/pip" install -q "$work"/dist/*.whl
cd "$work"
bin="$work/venv/bin"
"$bin/gwt" --version
tools=$("$bin/python" - "$work/venv" "$root/pyproject.toml" <<'PY'
import importlib, os, sys
try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11 outside CI
    import tomli as tomllib
from gwt_core.cli import TOOLS, console_aliases
import gwt_reader
# gwt_mh_browser loads only on a real `gwt mh` run (not on --help), so it is listed by name here, and
# gwt_reader (the shape gwt-mh and gwt-read share) with every gwt-read source module its registry names
venv = os.path.realpath(sys.argv[1])   # macOS: mktemp gives /var/..., Python reports /private/var/...
with open(sys.argv[2], "rb") as fh:
    scripts = tomllib.load(fh)["project"]["scripts"]
# every entry point's module too: a script whose module is not force-included installs and then fails
for mod in [m.split(":")[0] for m in scripts.values()] + [m for m, _ in TOOLS.values()] + ["gwt_mh", "gwt_mh_browser", "gwt_reader"] + list(gwt_reader.SOURCE_MODULES):
    f = os.path.realpath(importlib.import_module(mod).__file__)
    if not f.startswith(venv + os.sep):
        sys.exit(f"{mod} loaded from {f}, not from the installed wheel")
# Expected aliases come from the project's declared scripts, not the dispatcher.
expected = {name[4:] for name in scripts if name.startswith("gwt-")}
actual = set(TOOLS) | console_aliases().keys()
if actual != expected:
    sys.exit(f"wheel alias mismatch: missing {sorted(expected - actual)}; extra {sorted(actual - expected)}")
print(" ".join(sorted(expected)))
PY
)
scripts=$("$bin/python" - "$root/pyproject.toml" <<'PY'
import sys
try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11 outside CI
    import tomli as tomllib
with open(sys.argv[1], "rb") as fh:
    print(" ".join(sorted(tomllib.load(fh)["project"]["scripts"])))
PY
)
sources=$("$bin/python" -c 'import gwt_read; print(" ".join(gwt_read.sources()))')
for t in $tools; do
  "$bin/gwt" "$t" --help >/dev/null
  "$bin/gwt-$t" --help >/dev/null
  echo "ok   gwt $t --help, gwt-$t --help"
done
for s in $scripts; do
  [ "$s" = gwt ] && continue
  case " $tools " in *" ${s#gwt-} "*) continue;; esac   # already answered --help through gwt above
  "$bin/$s" --help >/dev/null
  echo "ok   $s --help"
done
for s in $sources; do
  "$bin/gwt" read "$s" --help >/dev/null
  echo "ok   gwt read $s --help"
done
"$bin/python" -m unittest discover -s "$root/.github/scripts" -p test_check_installed_audit.py
"$bin/python" "$root/.github/scripts/check_installed_audit.py" "$bin" "$root/pyproject.toml"
"$bin/python" -c "from gwt_core import rules; [rules.load_locale(c) for c in rules.LOCALES]; print('ok   locales', *rules.LOCALES)"
