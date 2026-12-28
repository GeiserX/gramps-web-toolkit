"""A partial dump: the people, families or objects asked for, or changed since a date, with what they point at."""

from __future__ import annotations

from datetime import datetime

from .tree import TYPES, BadInput

FAMILY_MEMBERS = ("father_handle", "mother_handle")


def parse_since(text: str) -> int:
    """YYYY-MM-DD (local midnight) or an ISO date and time, as Unix seconds."""
    try:
        return int(datetime.fromisoformat(text).timestamp())
    except ValueError:
        raise BadInput(f"--since {text!r}: not a date (YYYY-MM-DD or ISO date and time)") from None


def parse_only(text: str) -> list[str]:
    """Gramps IDs separated by commas or spaces; @FILE reads them from a file."""
    if text.startswith("@"):
        try:
            with open(text[1:], encoding="utf-8") as fh:
                text = fh.read()
        except OSError as exc:
            raise BadInput(f"--only {text}: {exc}") from exc
    ids = text.replace(",", " ").split()
    if not ids:
        raise BadInput("--only names no id")
    return ids


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from _strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from _strings(child)


def select(objects: dict, only: list[str] | None = None, since: int | None = None) -> dict:
    """{type: [object]} with the seeds (ids in `only`, or changed at or after `since`), the families of a seed person,
    the members of those families (not their other families), and every other object any of them points at."""
    index = {o["handle"]: (t, o) for t in TYPES for o in objects.get(t) or []}
    seeds = set()
    if only:
        found = {o.get("gramps_id"): h for h, (_, o) in index.items() if o.get("gramps_id") in set(only)}
        missing = [i for i in only if i not in found]
        if missing:
            raise BadInput("--only: not in the tree: " + ", ".join(missing))
        seeds.update(found.values())
    if since is not None:
        seeds.update(h for h, (_, o) in index.items() if (o.get("change") or 0) >= since)

    families = {h for h in seeds if index[h][0] == "families"}
    for handle in seeds:
        kind, obj = index[handle]
        if kind == "people":
            families.update((obj.get("family_list") or []) + (obj.get("parent_family_list") or []))
    keep = seeds | {h for h in families if h in index}
    for handle in families & keep:
        family = index[handle][1]
        members = [family.get(k) for k in FAMILY_MEMBERS] + [r.get("ref") for r in family.get("child_ref_list") or []]
        keep.update(h for h in members if h in index)

    queue = list(keep)
    while queue:
        for value in _strings(index[queue.pop()][1]):
            hit = index.get(value)
            # people and families are chosen above: following them would pull in the whole tree
            if hit and value not in keep and hit[0] not in ("people", "families"):
                keep.add(value)
                queue.append(value)
    return {t: [o for o in objects.get(t) or [] if o["handle"] in keep] for t in TYPES}
