"""What a write leaves attached to nothing: the orphans `check` reports, read as a difference.

An act saved and attached to nobody is invisible in every ficha: nothing points at it, so no view of the tree shows
it and only a whole-tree scan finds it. `new_loose` answers the one question a write path can act on: which objects
does the tree have now, attached to nothing, that it did not have before.
"""

from __future__ import annotations

from .checks import Findings, collect_references, orphan_checks, citation_marked_unattributed
from .tree import APPLY_CLASSES, Tree


def _tree(objects: dict) -> Tree:
    """A tree from an object map keyed by Gramps class (a gwt-apply snapshot) or by dump type."""
    if any(cls in objects for cls in APPLY_CLASSES):
        objects = {t: objects.get(cls) for cls, t in APPLY_CLASSES.items()}
    return Tree(objects, source="the tree a write leaves")


def loose(objects: dict) -> dict[tuple[str, str], dict]:
    """Every object attached to nothing, and every citation whose own page or note says nobody decided, keyed by
    (check, key) so two trees compare."""
    tree = _tree(objects)
    out = Findings()
    referenced = collect_references(tree, out)
    orphan_checks(tree.objs, out, referenced)
    citation_marked_unattributed(tree.objs, out, {})
    return {(f["check"], f["key"]): f for f in out.items}


def new_loose(before: dict, after: dict) -> list[dict]:
    """The findings `after` has and `before` did not: a citation, note, media object or event the write leaves with
    nothing pointing at it, or a citation it leaves marked unattributed or pending. A batch that leaves one of these
    is the case the 1806 marriage was: the act is in the tree, no ficha shows it, and the next reader has no reason
    to look. Nothing here links anything; the run that gets these stops and the reader decides."""
    was = loose(before)
    return [finding for key, finding in sorted(loose(after).items()) if key not in was]
