import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_an_old_python_is_told_what_to_run():
    for module in ("gwt_core.rules", "gwt_lint.cli"):
        code = f"import sys; sys.modules['tomllib'] = None; import {module}"
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                              env={"PYTHONPATH": f"{ROOT / 'core'}:{ROOT / 'lint'}"})
        assert done.returncode == 1
        assert "needs Python 3.11 or newer" in done.stderr
        assert "Traceback" not in done.stderr
