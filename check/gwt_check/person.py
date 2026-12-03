"""`gwt-check find` and `gwt-check show`: look a person up in a dump in one call. Read-only, offline.

`find` takes a surname, a first name and surname, or a Gramps ID, and lists who matches, with accents, case and
the old b/v and i/y spellings folded. `show` prints one person with parents, spouses, children, events with place
and citation count, and the first words of each note. Both read the dump; neither touches a server.
"""

from __future__ import annotations

from .checks import norm
from .tree import Tree


def _text(v) -> str:
    return v.get("string", "") if isinstance(v, dict) else (v or "")


def name_of(p: dict) -> str:
    n = p.get("primary_name") or {}
    sur = " ".join(s.get("surname") or "" for s in n.get("surname_list") or []).strip()
    return " ".join(x for x in ((n.get("first_name") or "").strip(), sur) if x)


def date_of(e: dict) -> str:
    d = e.get("date") or {}
    if d.get("text"):
        return d["text"]
    val = d.get("dateval") or []
    if len(val) >= 3 and val[2]:
        day, month, year = val[0], val[1], val[2]
        mod = {1: "before ", 2: "after ", 3: "about "}.get(d.get("modifier"), "")
        return mod + "-".join([f"{year:04d}"] + ([f"{month:02d}"] + ([f"{day:02d}"] if day else []) if month else []))
    return ""


def _place(tree: Tree, e: dict) -> str:
    pl = tree.objs["places"].get(e.get("place") or "")
    if not pl:
        return ""
    return (pl.get("name") or {}).get("value") or pl.get("title") or ""


def _vital(tree: Tree, p: dict, kind: str) -> str:
    for r in p.get("event_ref_list") or []:
        e = tree.objs["events"].get(r.get("ref"))
        if e and _text(e.get("type")) == kind and (r.get("role") or "Primary") in ("Primary", ""):
            return date_of(e)
    return ""


def find(tree: Tree, term: str, limit: int = 30) -> list[dict]:
    """People whose name holds every word of `term` (folded), or whose Gramps ID is `term`."""
    term = term.strip()
    words = norm(term).split()
    out = []
    for p in tree.objs["people"].values():
        hit = p.get("gramps_id") == term or (words and all(w in norm(name_of(p)).split() for w in words))
        if hit:
            out.append({"id": p.get("gramps_id") or p["handle"], "name": name_of(p), "birth": _vital(tree, p, "Birth"),
                        "death": _vital(tree, p, "Death"), "parents": _parents(tree, p)})
    out.sort(key=lambda r: (norm(r["name"]), r["id"]))
    return out[:limit]


def _label(tree: Tree, handle) -> dict | None:
    p = tree.objs["people"].get(handle or "")
    return {"id": p.get("gramps_id") or handle, "name": name_of(p)} if p else None


def _parents(tree: Tree, p: dict) -> list[str]:
    out = []
    for fh in p.get("parent_family_list") or []:
        f = tree.objs["families"].get(fh) or {}
        for role in ("father_handle", "mother_handle"):
            lab = _label(tree, f.get(role))
            if lab:
                out.append(f"{lab['id']} {lab['name']}")
    return out


def show(tree: Tree, gid: str) -> dict | None:
    p = tree.by_gid("people", gid)
    if not p:
        return None
    events = []
    for r in p.get("event_ref_list") or []:
        e = tree.objs["events"].get(r.get("ref"))
        if e:
            events.append({"id": e.get("gramps_id"), "type": _text(e.get("type")), "date": date_of(e),
                           "place": _place(tree, e), "citations": len(e.get("citation_list") or []),
                           "role": r.get("role") or "Primary"})
    parents = []
    for fh in p.get("parent_family_list") or []:
        f = tree.objs["families"].get(fh) or {}
        parents.append({"family": f.get("gramps_id"), "father": _label(tree, f.get("father_handle")),
                        "mother": _label(tree, f.get("mother_handle"))})
    spouses = []
    for fh in p.get("family_list") or []:
        f = tree.objs["families"].get(fh) or {}
        other = f.get("mother_handle") if f.get("father_handle") == p["handle"] else f.get("father_handle")
        kids = [_label(tree, c.get("ref")) for c in f.get("child_ref_list") or []]
        spouses.append({"family": f.get("gramps_id"), "spouse": _label(tree, other),
                        "children": [k for k in kids if k]})
    notes = []
    for nh in p.get("note_list") or []:
        n = tree.objs["notes"].get(nh) or {}
        t = _text((n.get("text") or {}).get("string") if isinstance(n.get("text"), dict) else n.get("text"))
        notes.append({"id": n.get("gramps_id"), "start": " ".join(t.split())[:120]})
    return {"id": p.get("gramps_id"), "name": name_of(p), "gender": p.get("gender"), "events": events,
            "parents": parents, "families": spouses, "citations": len(p.get("citation_list") or []), "notes": notes}


def print_find(rows: list[dict]) -> None:
    for r in rows:
        par = f"  parents: {'; '.join(r['parents'])}" if r["parents"] else ""
        print(f"{r['id']:8} {r['name']}  b. {r['birth'] or '?'}  d. {r['death'] or '?'}{par}")
    print(f"{len(rows)} found")


def print_show(r: dict) -> None:
    print(f"{r['id']} {r['name']}")
    for e in r["events"]:
        print(f"  {e['type']:10} {e['date'] or '?':12} {e['place']}  [{e['citations']} citation(s)]"
              + ("" if e["role"] == "Primary" else f"  ({e['role']})"))
    for f in r["parents"]:
        print(f"  parents {f['family']}: " + ", ".join(f"{x['id']} {x['name']}" for x in (f["father"], f["mother"]) if x))
    for f in r["families"]:
        s = f["spouse"]
        print(f"  family {f['family']}: with " + (f"{s['id']} {s['name']}" if s else "unknown"))
        for k in f["children"]:
            print(f"    child {k['id']} {k['name']}")
    for n in r["notes"]:
        print(f"  note {n['id']}: {n['start']}")
