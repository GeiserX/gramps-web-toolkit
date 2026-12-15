"""Shared pure-Python helpers for the novelty tools.

Kept free of locale loading so importing `fold` or `split_doubt` never triggers
another tool's locale validation.
"""
import re
import unicodedata

DOUBT_TAIL = re.compile(r'\s*(\([^)]*\)|\?)\s*$')


def fold(text):
    """Lower case, no accents, single spaces: 'José  Zorvalo' and 'jose zorvalo' are one person."""
    s = unicodedata.normalize('NFKD', str(text or ''))
    return ' '.join(''.join(c for c in s if not unicodedata.combining(c)).lower().split())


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
