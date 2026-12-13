"""Execute the synthetic offline demonstration under CI."""
import subprocess
import sys
from pathlib import Path


def test_demo_succeeds():
    demo = Path(__file__).with_name("demo_pagination_audit.py")
    usage = [line for line in demo.read_text(encoding="utf-8").splitlines() if line.startswith("Usage:")]
    assert usage and " -I " not in usage[0], usage
    result = subprocess.run([sys.executable, str(demo)], capture_output=True, text=True, timeout=30, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not result.stderr, result.stderr
