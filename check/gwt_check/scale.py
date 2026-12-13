"""Run every offline command on an invented tree and, when given, on a real dump, side by side.

    python -m gwt_check.scale --people 20000 [--real dump.json.gz]

Prints command names, seconds, peak memory and exit codes. Child output can include private tree data.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time

from .synth import positive

CRASHED = 70  # a child that raised: neither a clean run (0) nor findings (1)
COMMANDS = (["check", "--limit", "0"], ["repos"], ["fill-places"], ["links"], ["cites"], ["republican"])


def run(cmd: list[str], tree: str) -> tuple[str, float, int, int]:
    """One command in a child process: its own peak memory comes from a wrapper, not from the family."""
    # An uncaught exception would exit 1, the code for findings: it exits CRASHED instead, and its traceback, which
    # can quote the tree, is never printed.
    code = ("import resource,runpy,sys;sys.argv=['gwt_check']+sys.argv[1:]\n"
            "import atexit;atexit.register(lambda: sys.stderr.write('PEAK_KB=%d\\n'%resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))\n"
            "try:\n    runpy.run_module('gwt_check',run_name='__main__')\n"
            f"except Exception:\n    sys.exit({CRASHED})\n")
    start = time.monotonic()
    r = subprocess.run([sys.executable, "-c", code, cmd[0], tree, *cmd[1:]], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    secs = time.monotonic() - start
    peak = 0
    for line in r.stderr.splitlines():
        if line.startswith("PEAK_KB="):
            peak = int(line[8:]) // (1024 ** 2 if sys.platform == "darwin" else 1024)
    return cmd[0], secs, peak, r.returncode


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--people", type=positive, default=20000)
    ap.add_argument("--real", help="a real dump, read only; same commands, results beside the invented tree")
    a = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        synth = os.path.join(tmp, "synth.json.gz")
        # written by a child, so this process stays small: a child inherits its parent's peak memory
        subprocess.run([sys.executable, "-m", "gwt_check.synth", str(a.people), synth], check=True,
                       capture_output=True)
        trees = [("invented", synth)] + ([("real", a.real)] if a.real else [])
        print(f"{'tree':9} {'command':12} {'sec':>6} {'MB':>5} exit")
        bad = 0
        for cmd in COMMANDS:
            for label, path in trees:
                name, secs, peak, rc = run(cmd, path)
                bad += rc not in (0, 1)  # 1 is findings; negative means terminated by a signal
                print(f"{label:9} {name:12} {secs:6.1f} {peak:5d} {rc:4d}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
