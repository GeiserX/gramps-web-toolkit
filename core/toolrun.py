"""Test helper: run a console script of pyproject.toml from this checkout, without installing anything.

Each call is its own process with the checkout's folders first on the path, no GWT_* setting and an empty home, so a
result never depends on the machine it runs on."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
CONFIG = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
SCRIPTS = {name: target for name, target in CONFIG["project"]["scripts"].items() if name != "gwt"}
FOLDERS = [os.path.normpath(ROOT / d) for d in CONFIG["tool"]["hatch"]["build"]["targets"]["wheel"]["dev-mode-dirs"]]

RUN = """
import importlib, sys
module, func = sys.argv[1].split(":")
sys.argv = sys.argv[2:]
sys.exit(getattr(importlib.import_module(module), func)())
"""

# One process per tool asks the tool and every subcommand for --help: a process per page takes six times longer. The
# options come from the argparse parser that answers, never from the text, where a sentence may name another option.
HELP = """
import argparse, contextlib, importlib, io, json, re, sys
module, func = sys.argv[1].split(":")
name, extra = sys.argv[2], json.loads(sys.argv[3])
main = getattr(importlib.import_module(module), func)
asked = []
print_help = argparse.ArgumentParser.print_help
def note(parser, file=None):
    asked.append(parser)
    print_help(parser, file)
argparse.ArgumentParser.print_help = note
pages, todo = {}, [[]] + extra
while todo:
    path = todo.pop()
    asked.clear()
    out = io.StringIO()
    sys.argv = [name, *path, "--help"]
    with contextlib.redirect_stdout(out):
        try:
            code = main()
        except SystemExit as stop:
            code = stop.code
    if code:
        sys.exit("%s --help: exit %s" % (" ".join([name, *path]), code))
    text = out.getvalue()
    if len(asked) > 1 or not asked and "--" in text:  # a hand-written help is fine only while it has no options
        sys.exit("%s --help: answered by %d parsers, not one" % (" ".join([name, *path]), len(asked)))
    actions = asked[0]._option_string_actions if asked else {}
    long = {o[2:]: a.nargs != 0 for o, a in actions.items() if o.startswith("--")}
    pages[" ".join([name, *path])] = {"flags": sorted(long), "values": sorted(o for o in long if long[o])}
    # argparse writes the subcommands as {a,b,c} followed by `...`, sometimes on the next line
    usage = text.split("\\n\\n", 1)[0]
    for group in re.finditer(r"\\{([a-z0-9][a-z0-9,-]*)\\}(?=\\s*\\.\\.\\.)", usage):
        todo += [path + [sub] for sub in group[1].split(",")]
print(json.dumps(pages))
"""


def _python(code, args, home, cwd=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GWT_")}
    env.update(PYTHONPATH=os.pathsep.join(FOLDERS), PYTHONDONTWRITEBYTECODE="1", COLUMNS="200", HOME=str(home))
    return subprocess.run([sys.executable, "-c", code, *args], capture_output=True, text=True, env=env, cwd=cwd or home,
                          stdin=subprocess.DEVNULL, timeout=60)


def run(name, args, home):
    """The finished process of `name args...`, run inside `home`."""
    return _python(RUN, [SCRIPTS[name], name, *args], home)


def options(name, home, extra=()):
    """{'gwt-tool sub': {flags, values}} for the tool and every subcommand: its long options, and those that take a
    value. `extra` adds paths no usage line lists."""
    done = _python(HELP, [SCRIPTS[name], name, json.dumps(list(extra))], home)
    if done.returncode:
        raise AssertionError(f"{name}: {done.stderr[-400:]}")
    return json.loads(done.stdout)
