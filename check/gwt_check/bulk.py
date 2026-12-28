"""Bulk work from a dump, written as gwt-apply change lists: tags to merge or delete, and dated events that have no
citation. Nothing here touches the tree: gwt-apply dry-runs the list, logs every write (the trace) and can revert it."""
from __future__ import annotations

from .tree import BadInput, Tree

KINDS = {"people": "person", "families": "family", "events": "event", "places": "place", "citations": "citation",
         "sources": "source", "media": "media", "notes": "note", "repositories": "repository"}
MODIFIERS = {0: "", 1: "before ", 2: "after ", 3: "about "}
ESTIMATED = 1  # Gramps date quality


def tag_uses(tree: Tree) -> dict[str, list[tuple[str, str]]]:
    """Tag name -> [(kind, Gramps ID)] of everything that carries it."""
    names = {h: t.get("name") or "" for h, t in tree.objs.get("tags", {}).items()}
    uses: dict[str, list[tuple[str, str]]] = {name: [] for name in names.values()}
    for plural, kind in KINDS.items():
        for obj in tree.objs.get(plural, {}).values():
            for h in obj.get("tag_list") or []:
                if h in names:
                    uses[names[h]].append((kind, obj.get("gramps_id") or ""))
    return {name: sorted(rows) for name, rows in uses.items()}


def tag_changes(tree: Tree, names: list[str], into: str | None, ruling: str) -> tuple[list[dict], list[tuple]]:
    """(change list, trace rows) that merges the tags `names` into `into`, or deletes them when `into` is None."""
    uses = tag_uses(tree)
    missing = [n for n in names if n not in uses]
    if missing:
        raise BadInput(f"the dump has no tag {', '.join(map(repr, missing[:5]))}; nothing written")
    names = [n for n in dict.fromkeys(names) if n != into]
    if not names:
        raise BadInput("no tag to work on")
    ops: list[dict] = []
    trace: list[tuple] = []
    added = set(uses.get(into, [])) if into else set()
    for name in names:
        for kind, gid in uses[name]:
            if not gid:
                raise BadInput(f"an object with the tag {name!r} has no Gramps ID; nothing written")
            target = {kind: gid}
            if into and (kind, gid) not in added:
                added.add((kind, gid))
                ops.append({"op": "add_tag", "target": target, "name": into})
            ops.append({"op": "remove_tag", "target": target, "name": name})
            trace.append((name, into or "", kind, gid))
    ops += [{"op": "delete_tag", "name": name, "expect_unreferenced": True} for name in names]
    return [{**op, "key": f"tags-{n}", "ruling": ruling} for n, op in enumerate(ops, 1)], trace


def date_text(date: dict) -> str | None:
    """The date the way a change list writes it, without quality; None when it cannot be written back safely."""
    val = date.get("dateval") or []
    if date.get("calendar") or date.get("newyear") or date.get("quality") or len(val) not in (4, 8):
        return None

    def ymd(day, month, year, slash):
        if slash or not year or (day and not month):
            return None
        return f"{year:04d}" + (f"-{month:02d}" if month else "") + (f"-{day:02d}" if day else "")

    first = ymd(*val[:4])
    modifier = date.get("modifier") or 0
    if first is None:
        return None
    if modifier in MODIFIERS and len(val) == 4:
        return MODIFIERS[modifier] + first
    second = ymd(*val[4:]) if len(val) == 8 else None
    if modifier in (4, 5) and second:
        return f"between {first} and {second}" if modifier == 4 else f"from {first} to {second}"
    return None


def uncited(tree: Tree) -> list[dict]:
    """Every event with a date and no citation, with what would happen to it."""
    rows = []
    for event in tree.objs.get("events", {}).values():
        date = event.get("date") or {}
        val = date.get("dateval") or []
        if event.get("citation_list") or not (any(val[:3]) or date.get("text")):
            continue
        text = date_text(date)
        rows.append({"event": event.get("gramps_id") or "", "type": str(event.get("type") or ""),
                     "date": text or date.get("text") or "-".join(str(n) for n in val[2::-1] if n),
                     "quality": date.get("quality") or 0, "markable": bool(text) and bool(event.get("gramps_id"))})
    return sorted(rows, key=lambda r: r["event"])


def estimate_changes(rows: list[dict], note: str, ruling: str) -> list[dict]:
    """update_event to estimated, and a note on the event saying where the date comes from."""
    ops = []
    for row in rows:
        if not row["markable"]:
            continue
        gid = row["event"]
        date = "estimated " + row["date"]
        ops.append({"op": "update_event", "key": f"est-{gid}", "ruling": ruling, "event": gid,
                    "set": {"date": date}, "expect": {"date": row["date"]}})
        ops.append({"op": "add_note", "key": f"est-note-{gid}", "ruling": ruling, "text": note,
                    "attach": [{"event": gid}]})
    return ops
