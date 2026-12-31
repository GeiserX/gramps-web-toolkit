"""gwt-mcp runs the toolkit's own commands, so its tests need those folders importable.

CI runs each top-level folder's tests on their own, from inside the folder, so `gwt_fetch` is not on the path
unless this file puts it there. In an installed toolkit both are on the path already and this is a no-op.

The catalogue asks every console script for its own parser, so the folders holding those scripts have to be
importable too: they are the ones `pyproject.toml` lists under `dev-mode-dirs`.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FETCH = ROOT / "fetch"
if FETCH.is_dir() and str(FETCH) not in sys.path:
    sys.path.insert(0, str(FETCH))

FALLBACK = ["apply", "check", "fetch", "core", "gedcom", "ledger", "gate", "fscache", "queue", "leads", "rank",
            "feedback", "access", "cross", "batch", "importxl", "rawstore", "myheritage", "read", "books", "film",
            "graves", "dates", "acts", "report", "update", "doctor", "geocode", "dna", "lint", "corpus", "run",
            "kinship", "hypothesis", "padron", "fsindex", "trees", "novelty", "geneanet", "blog", "mcp"]


def _folders():
    try:
        import tomllib
        text = (ROOT / "pyproject.toml").read_text()
        data = tomllib.loads(text)
        return data["tool"]["hatch"]["build"]["targets"]["wheel"]["dev-mode-dirs"]
    except Exception:
        return FALLBACK


for folder in _folders():
    path = ROOT / folder
    if path.is_dir() and str(path) not in sys.path:
        sys.path.insert(0, str(path))
