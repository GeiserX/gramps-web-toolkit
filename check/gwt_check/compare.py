"""Two trees side by side: what went missing, what changed, what is new, and the Ahnentafel."""

from __future__ import annotations

from collections import deque

from .checks import BIOLOGICAL
from .dates import kind
from .tree import Tree

MAX_GENERATIONS = 60  # deeper than any real pedigree; stops a loop where someone is their own ancestor
MAX_POSITIONS = 100_000  # pedigree collapse doubles positions per generation; past the cap, say so


def diff(old: Tree, new: Tree, scope: set[tuple[str, str]] | None = None) -> tuple[list[dict], dict]:
    """Objects of `old` gone from `new` are findings. Changed and new objects are counted.

    With `scope`, changed and new objects are counted only when in scope; missing ones always count.
    """
    findings, info = [], {"missing": {}, "changed": {}, "new": {}}
    for t in new.objs:
        if t == "tags" and not (old.has_tags and new.has_tags):
            continue
        o, n = old.objs[t], new.objs[t]
        keep = (lambda h: True) if scope is None else (lambda h: (t, h) in scope)
        missing = sorted(o[h].get("gramps_id") or h for h in o.keys() - n.keys())
        changed = sorted(n[h].get("gramps_id") or h for h in o.keys() & n.keys()
                         if o[h].get("change") != n[h].get("change") and keep(h))
        added = sorted(n[h].get("gramps_id") or h for h in n.keys() - o.keys() if keep(h))
        for gid in missing:
            findings.append({"check": "missing-object", "key": f"{t} {gid}", "detail": ""})
        info["missing"][t] = len(missing)
        info["changed"][t] = changed
        info["new"][t] = added
    last = max(((o.get("change") or 0, o.get("gramps_id")) for objs in new.objs.values() for o in objs.values()),
               default=None)
    info["last change"] = {"change": last[0], "gramps_id": last[1]} if last else None
    return findings, info


class Ahnentafel(dict):
    """Ahnentafel number -> handle. `complete_depth` is None when every reachable position is
    present, else the last generation fully expanded before MAX_POSITIONS stopped the walk."""
    complete_depth: int | None = None


def _line_parents(tree: Tree, h: str, relations: Tree) -> tuple[str | None, str | None]:
    """(father, mother) a person's direct line goes through, each side read on its own.

    The first Birth link of each side wins, whatever the order of the families. A side with none keeps a link that
    states no relation (empty or Unknown), but only in the family the line already goes through: the first one with
    a Birth link, else the first with such a link. So a second husband with no relation written is not taken for the
    father of a child whose birth family names only the mother. Any other relation (Adopted, Stepchild, Foster,
    Sponsored, a custom one) is never followed, even when it is the only family.
    """
    P, F = tree.objs["people"], tree.objs["families"]
    # Gramps XML omits frel/mrel only when they are Birth, so a backup link absent from the newer dump defaults to Birth
    missing = {} if relations is tree else {"frel": "Birth", "mrel": "Birth"}
    families = []  # one {side: (parent, relation)} per parent family, with the links that may be followed
    for fh in P[h].get("parent_family_list") or []:
        f = F.get(fh) or {}
        own = next((c for c in f.get("child_ref_list") or [] if c.get("ref") == h), {})
        if "frel" in own or "mrel" in own or relations is tree:
            ref = own
        else:
            stated = relations.objs["families"].get(fh) or {}
            ref = next((c for c in stated.get("child_ref_list") or [] if c.get("ref") == h), missing)
        links = {side: (f.get(side), kind(ref.get(rel)))
                 for side, rel in (("father_handle", "frel"), ("mother_handle", "mrel"))}
        families.append({side: x for side, x in links.items() if x[0] in P and x[1] in BIOLOGICAL})
    born = [{side: x for side, (x, rel) in links.items() if rel == "birth"} for links in families]
    main = next((links for links, b in zip(families, born) if b), None) or next(filter(None, families), {})

    def parent(side: str) -> str | None:
        return next((b[side] for b in born if side in b), None) or main.get(side, (None,))[0]

    return parent("father_handle"), parent("mother_handle")


def ahnentafel(tree: Tree, root_gid: str, relations: Tree | None = None) -> Ahnentafel:
    """Ahnentafel number -> handle, following each person's parents by birth (`_line_parents`).

    `relations` is the tree to read the child relations from when `tree` is a backup, which has none.

    Breadth-first so a MAX_POSITIONS stop leaves a clean prefix of generations: every position
    up to complete_depth is present, deeper ones may be missing. Pedigree collapse keeps one
    entry per position (the same person legitimately holds many numbers), so a collapsed
    pedigree grows exponentially in generations and only the cap keeps the walk bounded.
    """
    P = tree.objs["people"]
    root = next((h for h, p in P.items() if p.get("gramps_id") == root_gid), None)
    out: Ahnentafel = Ahnentafel()
    if root is None:
        return out
    todo = deque([(1, root, 0)])
    while todo:
        n, h, depth = todo.popleft()
        if len(out) >= MAX_POSITIONS:
            out.complete_depth = depth - 1
            break
        out[n] = h
        if depth >= MAX_GENERATIONS:
            continue
        father, mother = _line_parents(tree, h, relations or tree)
        if father:
            todo.append((2 * n, father, depth + 1))
        if mother:
            todo.append((2 * n + 1, mother, depth + 1))
    return out


def compare_ahnentafel(old: Tree, new: Tree, root_gid: str) -> tuple[list[dict], dict]:
    a, b = ahnentafel(old, root_gid, new if old.partial else None), ahnentafel(new, root_gid)
    if not b:
        return [{"check": "ahnentafel-lost", "key": f"root {root_gid}", "detail": "not in the tree"}], {}
    gid = lambda tree, h: tree.objs["people"][h].get("gramps_id") or h  # noqa: E731
    gen = lambda n: n.bit_length() - 1  # noqa: E731
    # a truncated side was only walked up to its complete_depth: nothing deeper may be
    # reported lost or changed, and the truncation itself must be a finding, never silent
    limit = min((d for d in (a.complete_depth, b.complete_depth) if d is not None), default=None)
    findings = []
    if limit is not None:
        findings.append({"check": "ahnentafel-truncated", "key": f"root {root_gid}",
                         "detail": f"over {MAX_POSITIONS} positions; compared up to generation {limit}"})
    for n in sorted(a):
        if limit is not None and gen(n) > limit:
            continue
        if n not in b:
            findings.append({"check": "ahnentafel-lost", "key": f"{n} {gid(old, a[n])}", "detail": ""})
        elif a[n] != b[n]:
            findings.append({"check": "ahnentafel-changed", "key": f"{n} {gid(old, a[n])}",
                             "detail": f"now {gid(new, b[n])}"})
    info = {
        "before": {"numbers": len(a), "people": len(set(a.values()))},
        "after": {"numbers": len(b), "people": len(set(b.values()))},
        "new numbers": {n: gid(new, b[n]) for n in sorted(b.keys() - a.keys())
                        if limit is None or gen(n) <= limit},
    }
    if limit is not None:
        info["compared up to generation"] = limit
    return findings, info
