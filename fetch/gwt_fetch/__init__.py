"""gwt-fetch: pull archive images and text without a browser."""
import sys
from pathlib import Path

__version__ = "0.1.0"

# Some steps of this package reach for a sibling tool (gwt_gate for the request pace, gwt_core for its notes,
# gwt_rawstore for images, gwt_fscache for the cache). From a checkout, off the path, that only fails mid-run,
# with a ModuleNotFoundError after the work has started. Ask for the siblings here, so no PYTHONPATH is needed.
# From an installed wheel the folders are not beside the package and this does nothing.
for _sibling in ("gate", "core", "rawstore", "fscache"):
    _path = Path(__file__).resolve().parents[2] / _sibling
    if _path.is_dir() and str(_path) not in sys.path:
        sys.path.insert(0, str(_path))
