"""No page may promise a Python older than the one pyproject.toml requires."""
from pathlib import Path
import re
import tomllib

import ratchet

ROOT = Path(__file__).resolve().parents[1]
CLAIM = re.compile(r"python[\s*_`]*(?:versions?\s+)?(?:>=|≥)?[\s*_`]*(\d+)\.(\d+)", re.I)

# Pages that still name an older Python.
KNOWN_OLD = [("docs/fscache.md", "3.8"), ("docs/gate.md", "3.8"), ("docs/import-excel.md", "3.8"),
             ("docs/ledger.md", "3.8"), ("docs/queue.md", "3.8"), ("docs/rawstore.md", "3.9")]


def old_claims(text, floor):
    return [f"{major}.{minor}" for major, minor in CLAIM.findall(text) if (int(major), int(minor)) < floor]


def required():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return tuple(map(int, re.fullmatch(r">=(\d+)\.(\d+)", config["project"]["requires-python"]).groups()))


def test_no_page_names_a_python_below_the_required_one():
    # CHANGELOG.md is history: an old version there is a fact, not a promise.
    pages = [p for p in [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md")] if p.name != "CHANGELOG.md"]
    assert len(pages) > 100, "the scan lost the docs"
    found = [(p.relative_to(ROOT).as_posix(), version)
             for p in pages for version in old_claims(p.read_text(encoding="utf-8"), required())]
    diff = ratchet.compare(found, KNOWN_OLD, "KNOWN_OLD")
    assert not diff, diff


def test_every_spelling_of_an_old_version_is_read():
    for text in ("Python 3.8", "Python 3.8+", "Python >= 3.10", "Python ≥3.9", "Python\n3.8", "Python 2.7", "python 3.8", "PYTHON 3.8", "python3.9 -m venv",
                 "**Python** 3.8", "Python `3.8`", "Python version 3.8", "python>=3.10"):
        assert old_claims(text, (3, 11)), text
    assert old_claims("Python 3.11, python3.12, Python 3.12+ and Python 3.20", (3, 11)) == []


def test_the_list_can_only_shrink():
    assert ratchet.compare(["a", "b"], ["a", "b"], "L") == ""
    assert ratchet.compare(["a", "a"], ["a"], "L") == "NEW: a"
    assert ratchet.compare(["a"], ["a", "b"], "L") == "FIXED, remove it from L: b"
