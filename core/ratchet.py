"""Test helper: compare what a guard finds with the exceptions it knows about.

The list of exceptions can only shrink. A finding that is not listed fails, and so does an entry whose finding is gone,
so whoever fixes one also removes its entry."""
from collections import Counter


def compare(found, known, listing):
    """'' when `found` is exactly `known`, else one line per difference. `listing` names the list to edit."""
    found, known = Counter(found), Counter(known)
    new = [f"NEW: {item}" for item in sorted((found - known).elements(), key=str)]
    gone = [f"FIXED, remove it from {listing}: {item}" for item in sorted((known - found).elements(), key=str)]
    return "\n".join(new + gone)
