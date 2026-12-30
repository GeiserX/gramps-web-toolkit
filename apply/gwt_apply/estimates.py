"""The estimates a load leaves behind: the directs whose own act is missing, turned into the ops that write them.

A direct loaded from someone else's act (a child's baptism, a marriage) has no act of their own, so the tree has no
date for them and the fan stays white. The report modules already derive a year for each of them from the events
that do exist, with the rule written down; this turns those rows into `estimated_date` ops, so the same batch that
loads the person also writes the estimate, marked as an estimate and with its evidence named.
"""

from __future__ import annotations

RULING = "estimación automática al cargar"  # what the op's ruling says: this year is a rule's guess, not an act


def tree_from(objects: dict, classes: dict[str, str]) -> dict:
    """The shape the report modules read: one map per class keyed by handle, plus the Gramps id index. `classes`
    maps a Gramps class name to the dump's list name (`{"Person": "people", ...}`), so an apply snapshot and a dump
    both go in."""
    import gwt_report as R  # shipped with the wheel as a top-level module, like the two below

    # a dump keys its lists by name ("people"), an apply snapshot by class ("Person"): both go in
    T = {t: {o["handle"]: o for o in (objects.get(cls) if objects.get(cls) is not None else objects.get(t)) or []}
         for cls, t in classes.items()}
    T["_by_id"] = R.ids_index(T)
    T["_taken"] = ""
    T["_tree"] = ""
    return T


def rows(objects: dict, classes: dict[str, str], root: str, *, max_generation: int = 12) -> list[dict]:
    """One row per direct ancestor of `root`, birth and death, as `gwt report estimated-years` gives them. Private
    people are included: a long-deceased direct marked private is dated like any other (see estimated_date)."""
    import gwt_estimated_years as Y

    T = tree_from(objects, classes)
    return Y.report(T, R.person_handle(T, root), max_generation, include_private=True)["people"]


def ops(objects: dict, classes: dict[str, str], root: str, *, ref_of=None,
        max_generation: int = 12) -> list[dict]:
    """`estimated_date` ops for every direct whose birth or death is missing and a rule can bound.

    `ref_of(gramps_id)` says how the op names that person: the Gramps id for someone already in the tree, and
    `key:<key>` for someone the same batch creates. A person it returns None for is left out, because nothing can
    name them yet.
    """
    import gwt_estimated_batch as B
    import gwt_estimated_years as Y
    import gwt_report as R

    T = tree_from(objects, classes)
    ref_of = ref_of or (lambda gid: gid)
    out = []
    for row in Y.report(T, R.person_handle(T, root), max_generation, include_private=True)["people"]:
        person = T["people"].get(T["_by_id"].get(row["person"], (None, None))[1])
        if person is None:
            continue
        ref = ref_of(row["person"])
        if ref is None:
            continue
        for kind in ("birth", "death"):
            entry = row.get(kind) or {}
            if entry.get("cls") != "estimated":
                continue
            out.append({"op": "estimated_date", "key": f"est-{row['person']}-{kind}", "ruling": RULING,
                        "person": ref, "vital": kind, "way": "about", "year": entry["year"],
                        "rule": entry["rule"], "events": ", ".join(B.sources(T, person, entry["rule"]))})
    return out
