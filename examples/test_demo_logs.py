"""examples/demo-logs.sh, run as a test: the offline helper tools end to end with invented data."""
import os
import subprocess  # skipcq: B404 - a test that runs the repo's own demo script
from pathlib import Path

SCRIPT = Path(__file__).with_name('demo-logs.sh')


def test_demo_logs_runs_every_helper_end_to_end():
    r = subprocess.run(['bash', str(SCRIPT)], capture_output=True, text=True, timeout=300, check=False)  # skipcq: B603 - the script path is this repo's own file
    out = r.stdout[-3000:] + r.stderr[-3000:]
    assert r.returncode == 0, out
    assert 'every helper tool ran end to end' in r.stdout


def test_demo_logs_ignores_configured_ledger_dir(tmp_path):
    env = {**os.environ, 'GWT_LEDGER_DIR': str(tmp_path), 'GWT_AGENT': 'demo-lane'}
    r = subprocess.run(['bash', str(SCRIPT)], capture_output=True, text=True, timeout=300, check=False, env=env)  # skipcq: B603
    out = r.stdout[-3000:] + r.stderr[-3000:]
    assert r.returncode == 0, out
    assert list(tmp_path.iterdir()) == [], f'demo-logs wrote into GWT_LEDGER_DIR: {list(tmp_path.iterdir())}'
