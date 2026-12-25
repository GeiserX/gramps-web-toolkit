"""The tracked Beads config is public: the maintainer's sync remote stays in local, untracked settings."""
import re
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[1] / ".beads" / "config.yaml"
SYNC_KEY = re.compile(r"""\s*["']?sync(\.remote)?["']?\s*:""")  # `sync.remote: x`, or a `sync:` block holding it


def test_beads_config_names_no_private_remote():
    lines = CONFIG.read_text(encoding="utf-8").splitlines()
    assert lines
    # line numbers only: the text of a bad line must not reach a public CI log
    assert [n for n, line in enumerate(lines, 1) if SYNC_KEY.match(line)] == [], "sync remote set at these lines"
    assert [n for n, line in enumerate(lines, 1) if "ssh://" in line.lower()] == [], "ssh:// address at these lines"
