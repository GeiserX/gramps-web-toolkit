"""Pre-flight duplicate pass: every new person who looks like someone already there, before any write.

A new person is flagged when another person (in the tree, or made by another op of the list) has:

- the same first name and surname (a namesake), or
- the same first given name and first surname, and a birth or baptism year within two years,
  a parent in common, or a spouse in common.

unless the op says `allow_namesake` with a `namesake_reason` and names that person in `namesake_of`.

A new family with both parents is flagged when another couple (a tree family with both parents, or another
`add_family` of the list) looks like the same pair: each spouse has the same given names and shares a surname word
with one of the other couple, either way round. Waiving each parent as a namesake does not waive the couple; the op
says `allow_new_couple` with a `new_couple_reason` and names that family in `new_couple_of`.
Names are compared without case, accents or extra spaces.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property

from .dates import DateError, parse_date
from .ops import _ref_list, fold, stable_handle

BIRTHLIKE = {"birth", "baptism", "christening"}


@dataclass
class Who:
    ref: str  # Gramps ID, or key:<key> for a person an op makes
    first: str
    surname: str
    handle: str = ""
    years: set[int] = field(default_factory=set)
    parents: set[str] = field(default_factory=set)
    spouses: set[str] = field(default_factory=set)
    parent_families: set[str] = field(default_factory=set)
    linked_siblings: set[str] = field(default_factory=set)

    @cached_property  # a pass compares each person many times, and never renames one
    def full(self) -> tuple[str, str]:
        return (fold(self.first), fold(self.surname))

    @cached_property
    def loose(self) -> tuple[str, str]:
        first, sur = (part.split() for part in self.full)
        return (first[0] if first else "", sur[0] if sur else "")

    def label(self) -> str:
        return f"{self.ref} ({' '.join(x for x in (self.first, self.surname) if x)}{', ' + '/'.join(map(str, sorted(self.years))) if self.years else ''})"


def _year(date) -> int | None:
    if isinstance(date, str):
        try:
            date = parse_date(date)
        except DateError:
            return None
    if not isinstance(date, dict):
        return None
    val = date.get("dateval") or []
    return val[2] if len(val) > 2 and val[2] else None


@dataclass
class Couple:
    ref: str  # Gramps ID, or key:<key> for a family an op makes
    father: Who
    mother: Who
    handles: tuple[str, str] = ("", "")  # the parents' handles (father, mother); for an op, the ones the apply gives them
    handle: str = ""


# words of a surname that say nothing about the family on their own
PARTICLES = {"de", "del", "la", "las", "los", "y", "e", "i", "da", "das", "do", "dos", "di", "van", "von", "der", "den"}


def _same_spouse(a: Who, b: Who) -> bool:
    if not a.full[0] == b.full[0] != "":
        return False
    return bool((set(a.full[1].split()) & set(b.full[1].split())) - PARTICLES)


def _same_couple(a: Couple, b: Couple) -> bool:
    return ((_same_spouse(a.father, b.father) and _same_spouse(a.mother, b.mother))
            or (_same_spouse(a.father, b.mother) and _same_spouse(a.mother, b.father)))


class CoupleIndex:
    """The couples seen so far, so a new one is compared with the few that can match it and not with every couple."""

    def __init__(self, couples=()):
        self.handles: set[tuple[str, str]] = set()  # the parents' handles of every couple
        self._by_first: dict[str, list[Couple]] = {}  # folded given names of either spouse -> couples
        for c in couples:
            self.add(c)

    def add(self, couple: Couple) -> None:
        self.handles.add(couple.handles)
        for first in {couple.father.full[0], couple.mother.full[0]}:
            self._by_first.setdefault(first, []).append(couple)

    def near(self, couple: Couple) -> list[Couple]:
        """Every couple `_same_couple` can accept for this one (one spouse has the father's given names), in the order
        they were added."""
        return self._by_first.get(couple.father.full[0], [])


def tree_people(client, ops=()) -> tuple[list[Who], dict[str, set[str]], list[Couple]]:
    """Everyone in the tree, with birth years, parents and spouses, each family's parents, and every family with
    both parents, from three list reads."""
    people = client.list_all("Person", ["primary_name", "gramps_id", "event_ref_list", "parent_family_list", "family_list"])
    events = {e["handle"]: e for e in client.list_all("Event", ["type", "date"])}
    families = {f["handle"]: f for f in client.list_all("Family", ["father_handle", "mother_handle", "gramps_id"])}
    ids = {p["handle"]: p.get("gramps_id") or p["handle"] for p in people}
    family_parents = {
        f.get("gramps_id") or h: {ids[x] for x in (f.get("father_handle"), f.get("mother_handle")) if x in ids}
        for h, f in families.items()
    }
    # Match add_family: its own handle wins, otherwise reuse a listed family with those exact parent roles.
    handles = {gid: h for h, gid in ids.items()}
    listed = {p["handle"]: p.get("family_list") or [] for p in people}
    aliases: dict[str, set[str]] = {}
    for op in ops:
        if op["op"] != "add_family":
            continue
        handle = stable_handle(op["key"])
        if handle not in families:
            father, mother = (op.get(role) or "" for role in ("father", "mother"))
            parents = tuple(stable_handle(r[4:]) if r.startswith("key:") else handles.get(r, r) for r in (father, mother))
            matches = [h for h in listed.get(parents[0] or parents[1], []) if h in families
                       and (families[h].get("father_handle") or "", families[h].get("mother_handle") or "") == parents]
            if len(matches) != 1:
                continue
            handle = matches[0]
        aliases.setdefault(handle, set()).add("key:" + op["key"])
    out = []
    for p in people:
        n = p.get("primary_name") or {}
        surname = " ".join(s.get("surname", "") for s in n.get("surname_list") or [])
        who = Who(ids[p["handle"]], n.get("first_name", ""), surname, handle=p["handle"])
        for ref in p.get("event_ref_list") or []:
            ev = events.get(ref.get("ref"))
            if ev and str(ev.get("type")).lower() in BIRTHLIKE and ref.get("role", "Primary") == "Primary":
                y = _year(ev.get("date"))
                if y:
                    who.years.add(y)
        for fh in p.get("parent_family_list") or []:
            fam = families.get(fh) or {}
            who.parent_families.add(fam.get("gramps_id") or fh)
            who.parent_families.update(aliases.get(fh, ()))
            who.parents |= {ids[h] for h in (fam.get("father_handle"), fam.get("mother_handle")) if h in ids}
        for fh in p.get("family_list") or []:
            fam = families.get(fh) or {}
            who.spouses |= {ids[h] for h in (fam.get("father_handle"), fam.get("mother_handle")) if h in ids} - {who.ref}
        out.append(who)
    by_handle = {w.handle: w for w in out}
    couples = [Couple(f.get("gramps_id") or h, by_handle[f["father_handle"]], by_handle[f["mother_handle"]],
                      (f["father_handle"], f["mother_handle"]), h)
               for h, f in families.items() if f.get("father_handle") in by_handle and f.get("mother_handle") in by_handle]
    return out, family_parents, couples


def list_people(ops: list[dict], family_parents: dict[str, set[str]]) -> dict[str, Who]:
    """The people the list makes, keyed by key:<key>, with what the list says about them.

    `family_parents` maps a family reference (Gramps ID) to its parents' Gramps IDs, for link_child.
    """
    new = {f"key:{op['key']}": Who(f"key:{op['key']}", op["first_name"], op["surname"])
           for op in ops if op["op"] == "add_person"}
    fams = dict(family_parents)
    for op in ops:
        if op["op"] == "add_family":
            parents = {op[r] for r in ("father", "mother") if op.get(r)}
            fams[f"key:{op['key']}"] = parents
            for kid in op.get("children") or []:
                if kid in new:
                    new[kid].parents |= parents
            for r in parents:
                if r in new:
                    new[r].spouses |= parents - {r}
    for op in ops:
        if op["op"] == "add_event" and op.get("person") in new and str(op["type"]).lower() in BIRTHLIKE:
            if op.get("role", "Primary") == "Primary":
                y = _year(op.get("date"))
                if y:
                    new[op["person"]].years.add(y)
        if op["op"] == "link_child" and op["child"] in new:
            new[op["child"]].parents |= fams.get(op["family"], set())
    return new


def _alike(a: Who, b: Who) -> str | None:
    if a.full == b.full:
        return "same name"
    if a.loose != b.loose or not all(a.loose):
        return None
    if any(abs(x - y) <= 2 for x in a.years for y in b.years):
        return "same first name and first surname, born within two years"
    if a.parents & b.parents and b.ref not in a.linked_siblings:
        return "same first name and first surname, a parent in common"
    if a.spouses & b.spouses:
        return "same first name and first surname, a spouse in common"
    return None


def preflight(ops: list[dict], client) -> list[str]:
    """Every likely duplicate the list would create, as one message each. Reads only."""
    if not any(op["op"] == "add_person" or (op["op"] == "add_family" and op.get("father") and op.get("mother"))
               for op in ops):
        return []
    tree, family_parents, couples = tree_people(client, ops)
    # Keep IDs for parents an earlier run made, even when their ops are in this list.
    parent_ids = {w.handle: w.ref for w in tree}
    # people an earlier run of this list already made are the ops themselves, not duplicates of them
    made = {stable_handle(op["key"]) for op in ops if op["op"] == "add_person"}
    existing = {w.ref: w for w in tree}
    tree = [w for w in tree if w.handle not in made]
    ids = {w.ref for w in tree}
    new = list_people(ops, family_parents)

    def tree_id(r):
        return parent_ids.get(stable_handle(r[4:]), r) if r.startswith("key:") else r

    for who in new.values():
        who.parents = {tree_id(r) for r in who.parents}
    # The first pass can itself supply the shared parent that would block the next pass.
    children = {}
    for op in ops:
        if op["op"] == "add_family":
            children["key:" + op["key"]] = set(op.get("children") or [])
        elif op["op"] == "link_child":
            children.setdefault(op["family"], set()).add(op["child"])
    for family, group in children.items():
        present = {r: existing[tree_id(r)] for r in group if tree_id(r) in existing}
        for ref in present.keys() & new.keys():
            stored = present[ref]
            if not stored.parents & new[ref].parents:
                continue
            for other, sibling in present.items():
                shared = stored.parent_families & sibling.parent_families
                if family in shared:
                    new[ref].linked_siblings.add(other if other in new else sibling.ref)
    return _person_pass(ops, tree, ids, new) + _couple_pass(ops, tree, couples, new)


def _person_pass(ops: list[dict], tree: list[Who], ids: set[str], new: dict[str, Who]) -> list[str]:
    by_loose: dict[tuple[str, str], list[Who]] = {}
    for w in tree:
        by_loose.setdefault(w.loose, []).append(w)
    problems = []
    by_key = {f"key:{op['key']}": op for op in ops if op["op"] == "add_person"}
    seen: dict[tuple[str, str], list[Who]] = {}  # earlier new people by loose name (same full name, same loose)
    for ref, who in new.items():
        op = by_key[ref]
        compared = set(_ref_list(op.get("namesake_of") or [])) if op.get("allow_namesake") else set()
        # key:<key> of a person an earlier list made: that person is in the tree under its own Gramps ID
        compared |= {stable_handle(r[4:]) for r in compared if r.startswith("key:")}
        candidates = by_loose.get(who.loose, []) + seen.get(who.loose, [])
        for other in candidates:
            why = _alike(who, other)
            if why is None or other.ref in compared or other.handle in compared:
                continue
            if other.ref in new and ref in set(_ref_list(by_key[other.ref].get("namesake_of") or [])):
                continue  # the earlier op already says these two are different people
            where = "in the tree" if other.ref in ids else "made by another op"
            problems.append(f"op {op['key']!r}: {who.label()} looks like {other.label()} {where} ({why}); "
                            "use that person, or set allow_namesake with namesake_reason and namesake_of naming them")
        seen.setdefault(who.loose, []).append(who)
    return problems


def _couple_pass(ops: list[dict], tree: list[Who], couples: list[Couple], new: dict[str, Who]) -> list[str]:
    """Every add_family with both parents whose couple looks like a couple already there, or made earlier in the list."""
    people = {w.ref: w for w in tree} | {w.handle: w for w in tree} | new
    namesake_of = {f"key:{op['key']}": set(_ref_list(op.get("namesake_of") or []))
                   for op in ops if op["op"] == "add_person" and op.get("allow_namesake")}
    in_tree = {c.handle for c in couples}
    by_key = {f"key:{op['key']}": op for op in ops if op["op"] == "add_family"}
    # a family an earlier run of this list made is in the tree under stable_handle(key): it is still that op
    made = {stable_handle(k[4:]): k for k in by_key}
    problems = []
    seen = CoupleIndex(couples)  # and each couple an op of the list makes, once it was compared
    for op in ops:
        if op["op"] != "add_family" or not (op.get("father") and op.get("mother")):
            continue
        if stable_handle(op["key"]) in in_tree:
            continue  # an earlier run of this list made this family: the apply skips the op
        sides = []
        for r in (op["father"], op["mother"]):
            who = people.get(r) or (people.get(stable_handle(r[4:])) if r.startswith("key:") else None)
            sides.append(who)
        if None in sides:
            continue  # a parent nobody can find: the apply reports it
        # the handles the apply gives these parents: a person an op makes gets stable_handle(key)
        pair = tuple(w.handle or stable_handle(r[4:]) for r, w in zip((op["father"], op["mother"]), sides))
        if pair in seen.handles:
            continue  # these very parents already have a family, in the tree or from an earlier op: the apply reuses it
        mine = Couple(f"key:{op['key']}", sides[0], sides[1], pair)
        compared = set(_ref_list(op.get("new_couple_of") or [])) if op.get("allow_new_couple") else set()
        compared |= {stable_handle(r[4:]) for r in compared if r.startswith("key:")}
        for other in seen.near(mine):
            if other.ref in compared or (other.handle and other.handle in compared):
                continue
            earlier = made.get(other.handle) if other.handle else other.ref
            if earlier and mine.ref in set(_ref_list(by_key[earlier].get("new_couple_of") or [])):
                continue  # the earlier op already says these are two couples
            if not _same_couple(mine, other):
                continue
            where = "in the tree" if other.handle else "made by another op"
            waived = [w.ref for w in sides if namesake_of.get(w.ref, set()) & {other.father.ref, other.mother.ref}]
            note = (f"; allow_namesake on {', '.join(waived)} keeps the person apart, not the couple" if waived else "")
            problems.append(f"op {op['key']!r}: the couple {mine.father.label()} x {mine.mother.label()} looks like "
                            f"family {other.ref} ({other.father.label()} x {other.mother.label()}) {where}{note}; "
                            "use that family, or set allow_new_couple with new_couple_reason and new_couple_of "
                            "naming it")
        seen.add(mine)
    return problems
