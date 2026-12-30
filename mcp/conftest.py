"""gwt-mcp runs the toolkit's own commands, so its tests need that folder importable.

CI runs each top-level folder's tests on their own, from inside the folder, so `gwt_fetch` is not on the path
unless this file puts it there. In an installed toolkit both are on the path already and this is a no-op.
"""
import sys
from pathlib import Path

FETCH = Path(__file__).resolve().parent.parent / "fetch"
if FETCH.is_dir() and str(FETCH) not in sys.path:
    sys.path.insert(0, str(FETCH))
