"""Shared pure-Python helpers for the novelty tools.

Kept free of locale loading so importing `fold` or `split_doubt` never triggers
another tool's locale validation.
"""
import re
import sys
from pathlib import Path

try:
    from gwt_folding import lower_spaces
except ModuleNotFoundError:  # Running from a checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
    from gwt_folding import lower_spaces

DOUBT_TAIL = re.compile(r'\s*(\([^)]*\)|\?)\s*$')


def required_words(load_locale):
    """Bind the tool's lazy locale lookup without reading any tables at import time."""
    def _req(code, key):
        words = load_locale(code)['novelty'][key]
        if not words:
            raise ValueError(f'locale {code!r} has empty novelty.{key}')
        return words
    return _req


def fold(text):
    return lower_spaces(str(text or ''))


def split_doubt(name):
    """(clean, doubtful): a trailing (note) or ?, or an unreadable letter _, marks a doubtful
    reading. The mark is not part of the name for grouping; an unreadable letter stays in the
    key (T_var is not Zorvalo)."""
    doubtful = False
    n = (name or '').strip()
    while True:
        m = DOUBT_TAIL.search(n)
        if not m:
            break
        doubtful = True
        n = n[:m.start()].strip()
    if '_' in n:
        doubtful = True
    return n, doubtful
