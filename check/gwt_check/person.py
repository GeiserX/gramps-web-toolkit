"""`gwt-check find` and `gwt-check show`: look a person up in a dump in one call. Read-only, offline.

`find` takes a surname, a first name and surname, or a Gramps ID, and lists who matches, with accents, case and
the old b/v and i/y spellings folded. `show` prints one person with parents, spouses, children, events with place
and citation count, and the first words of each note. The CLI supplies either a saved dump or a live read.
"""

from __future__ import annotations

import re

from .checks import norm
from .tree import Tree


def _text(v) -> str:
    return v.get("string", "") if isinstance(v, dict) else (v or "")


def name_of(p: dict) -> str:
    n = p.get("primary_name") or {}
    sur = " ".join(s.get("surname") or "" for s in n.get("surname_list") or []).strip()
    return " ".join(x for x in ((n.get("first_name") or "").strip(), sur) if x)


# Gramps calendar numbers; any other date is shown in Gregorian numbers only when its calendar is 0
CALENDARS = {1: "Julian", 2: "Hebrew", 3: "French Republican", 4: "Persian", 5: "Islamic", 6: "Swedish"}


def _ymd(day, month, year) -> str:
    return "-".join([f"{year:04d}"] + ([f"{month:02d}"] + ([f"{day:02d}"] if day else []) if month else []))


def date_of(e: dict) -> str:
    """The stored date as written, or its parts: quality, modifier, both ends of a range and a calendar other
    than Gregorian are kept, so an estimate, a range or a Republican year never reads as a plain Gregorian date."""
    d = e.get("date") or {}
    if d.get("text"):
        return d["text"]
    val = d.get("dateval") or []
    if len(val) >= 3 and val[2]:
        out = {1: "est. ", 2: "calc. "}.get(d.get("quality"), "")
        out += {1: "before ", 2: "after ", 3: "about ", 4: "between ", 5: "from ", 7: "from ", 8: "to "}.get(
            d.get("modifier"), "")
        out += _ymd(val[0], val[1], val[2])
        if d.get("modifier") in (4, 5) and len(val) >= 7:
            out += (" and " if d.get("modifier") == 4 else " to ") + (_ymd(val[4], val[5], val[6]) if val[6] else "?")
        if d.get("calendar"):
            out += f" ({CALENDARS.get(d['calendar'], 'calendar ' + str(d['calendar']))})"
        return out
    return ""


def _place(tree: Tree, e: dict) -> str:
    pl = tree.objs["places"].get(e.get("place") or "")
    if not pl:
        return ""
    return (pl.get("name") or {}).get("value") or pl.get("title") or ""


def _vital(tree: Tree, p: dict, kind: str) -> str:
    for r in p.get("event_ref_list") or []:
        e = tree.objs["events"].get(r.get("ref"))
        if e and _text(e.get("type")) == kind and (_text(r.get("role")) or "Primary") == "Primary":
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


def _cite_rows(tree: Tree, clist) -> list[dict]:
    """The local citation rows of one handle list: id, source title and page."""
    rows = []
    for ch in clist or []:
        c = tree.objs["citations"].get(ch)
        if not c:
            continue
        src = tree.objs["sources"].get(c.get("source_handle") or "") or {}
        rows.append({"id": c.get("gramps_id"), "source": src.get("title") or "",
                     "page": c.get("page") or ""})
    return rows


_SAFE_LOCATOR = re.compile(r"^(?:acta|folio|imagen|p[aá]gina|vista)\s+\d+(?:\s*-\s*\d+)?$", re.IGNORECASE)
# Locators allow a short prefix and digits. A structure or free text in an ID stays out.
_SAFE_ID = re.compile(r"^[A-Za-z]{1,4}\d{4,}$")


def _hidden(o) -> bool:
    """A record stays out unless it is a dict whose private mark is absent or exactly boolean false:
    any other mark, empty or malformed ("yes", 1, "", null), closes it, and a non-dict is unverifiable."""
    if not isinstance(o, dict):
        return True
    if "private" not in o:
        return False
    return o["private"] is not False


def _locator_page(page) -> str:
    """Return a page only when it is one short locator, never free text."""
    if not isinstance(page, str):
        return ""
    page = " ".join(page.split())
    return page if _SAFE_LOCATOR.fullmatch(page) else ""


def _clean_id(value) -> str:
    """A Gramps ID only when it is one short locator-like token; anything else (structure, free text) is empty."""
    return value if isinstance(value, str) and _SAFE_ID.fullmatch(value) else ""


def _locator_rows(tree: Tree, clist) -> list[dict]:
    """The transferable locators of one handle list: citation id, source id and a strict page locator.
    Malformed references are skipped, never fatal, so valid public rows still come out."""
    rows = []
    if not isinstance(clist, list):  # a malformed container publishes no association
        return rows
    for ch in clist:
        if not isinstance(ch, str):  # a malformed reference is unverifiable: hide it
            continue
        c = tree.objs["citations"].get(ch)
        if _hidden(c):
            continue
        sh = c.get("source_handle")
        src = tree.objs["sources"].get(sh) if isinstance(sh, str) else None
        if _hidden(src):
            continue
        row = {"id": _clean_id(c.get("gramps_id")), "source": _clean_id(src.get("gramps_id"))}
        page = _locator_page(c.get("page"))
        if page:
            row["page"] = page
        if row["id"] and row["source"]:
            rows.append(row)
    return rows


def locators(tree: Tree, gid: str) -> dict | None:
    """One person's transferable citation locators, with no notes, titles, confidence or private objects.
    Privacy follows the repo rule (an object or sub-reference marked private is hidden) for every link the
    output walks: a private person is reported like a missing one, a private person-to-event link or private
    event is left out, private citations and sources never appear, and an event without locators is omitted:
    the output never hints that a private record exists.
    The input is NOT schema-validated beyond the top-level dump shape: a private mark closes the record
    unless it is absent or exactly boolean false (empty or malformed marks hide), and a malformed reference
    is omitted without interrupting the valid public rows. When in doubt the record stays out."""
    p = tree.by_gid("people", gid)
    if not p or _hidden(p):
        return None
    pid = _clean_id(p.get("gramps_id"))
    if not pid:  # an unverifiable person id publishes nothing
        return None
    events = []
    erl = p.get("event_ref_list")
    if not isinstance(erl, list):  # a malformed container publishes no association
        erl = []
    for r in erl:
        if not isinstance(r, dict) or _hidden(r):  # a private or unverifiable link hides the event
            continue
        ref = r.get("ref")
        if not isinstance(ref, str):
            continue
        e = tree.objs["events"].get(ref)
        if _hidden(e):
            continue
        eid = _clean_id(e.get("gramps_id"))
        if not eid:
            continue
        rows = _locator_rows(tree, e.get("citation_list"))
        if rows:
            events.append({"id": eid, "citation_rows": rows})
    return {"id": pid, "events": events,
            "citation_rows": _locator_rows(tree, p.get("citation_list"))}


def show(tree: Tree, gid: str, include_cites: bool = False) -> dict | None:
    p = tree.by_gid("people", gid)
    if not p:
        return None
    events = []
    for r in p.get("event_ref_list") or []:
        e = tree.objs["events"].get(r.get("ref"))
        if e:
            row = {"id": e.get("gramps_id"), "type": _text(e.get("type")), "date": date_of(e),
                   "place": _place(tree, e), "citations": len(e.get("citation_list") or []),
                   "role": _text(r.get("role")) or "Primary"}
            if include_cites:
                row["citation_rows"] = _cite_rows(tree, e.get("citation_list"))
            events.append(row)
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
    out = {"id": p.get("gramps_id"), "name": name_of(p), "gender": p.get("gender"), "events": events,
           "parents": parents, "families": spouses, "citations": len(p.get("citation_list") or []),
           "notes": notes}
    if include_cites:
        out["citation_rows"] = _cite_rows(tree, p.get("citation_list"))
    return out


def print_find(rows: list[dict]) -> None:
    for r in rows:
        par = f"  parents: {'; '.join(r['parents'])}" if r["parents"] else ""
        print(f"{r['id']:8} {r['name']}  b. {r['birth'] or '?'}  d. {r['death'] or '?'}{par}")
    print(f"{len(rows)} found")


def _print_cites(rows: list[dict], indent: str) -> None:
    for cr in rows:
        print(f"{indent}cite {cr['id']}: {cr['source']}, {cr['page']}")


def _print_locator_rows(rows: list[dict], indent: str) -> None:
    for cr in rows:
        page = f" page {cr['page']}" if cr.get("page") else ""
        print(f"{indent}cite {cr['id']} source {cr['source']}{page}")


def print_locators(r: dict) -> None:
    print(r["id"])
    for e in r["events"]:
        print(f"  event {e['id']}")
        _print_locator_rows(e["citation_rows"], "    ")
    _print_locator_rows(r["citation_rows"], "  ")


def print_show(r: dict) -> None:
    print(f"{r['id']} {r['name']}")
    for e in r["events"]:
        print(f"  {e['type']:10} {e['date'] or '?':12} {e['place']}  [{e['citations']} citation(s)]"
              + ("" if e["role"] == "Primary" else f"  ({e['role']})"))
        _print_cites(e.get("citation_rows") or [], "    ")
    for f in r["parents"]:
        print(f"  parents {f['family']}: " + ", ".join(f"{x['id']} {x['name']}" for x in (f["father"], f["mother"]) if x))
    for f in r["families"]:
        s = f["spouse"]
        print(f"  family {f['family']}: with " + (f"{s['id']} {s['name']}" if s else "unknown"))
        for k in f["children"]:
            print(f"    child {k['id']} {k['name']}")
    for n in r["notes"]:
        print(f"  note {n['id']}: {n['start']}")
    _print_cites(r.get("citation_rows") or [], "  ")
