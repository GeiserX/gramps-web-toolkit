"""Adapter: raw Gramps objects (persons, families, optional events and tags)
-> the graph gwt_kinship expects. Read-only; never talks to the server.

export = {"records": [raw persons], "families": [raw families],
          "events": [raw events], "tags": [{"handle","name"}]}"""

VERIFIED_TAGS = {"verificado", "verificado-zoom", "verified"}


def _year(ev):
    return (ev.get("date", {}).get("dateval") or [0, 0, 0, False])[2] or None


def to_graph(export, verified_tags=VERIFIED_TAGS):
    tags = {t["handle"]: t["name"] for t in export.get("tags", [])}
    events = {e["handle"]: e for e in export.get("events", [])}
    by_handle, people, families = {}, {}, {}
    for p in export.get("records", []):
        by_handle[p["handle"]] = p["gramps_id"]
    for f in export.get("families", []):
        fid = f["gramps_id"]
        verified = any(tags.get(t) in verified_tags for t in f.get("tag_list", []))
        families[fid] = {
            "father": by_handle.get(f.get("father_handle")),
            "mother": by_handle.get(f.get("mother_handle")),
            "children": [by_handle[c["ref"]] for c in f.get("child_ref_list", []) if c["ref"] in by_handle],
            "verified": verified,
            "_handle": f["handle"]}
    fam_by_handle = {v["_handle"]: k for k, v in families.items()}
    for p in export.get("records", []):
        n = p.get("primary_name", {})
        sn = ((n.get("surname_list") or [{}])[0]).get("surname", "")
        refs = p.get("event_ref_list", [])

        def yr(idx):
            if idx is None or idx < 0 or idx >= len(refs):
                return None
            ev = events.get(refs[idx]["ref"])
            return _year(ev) if ev else None
        pf = [fam_by_handle[h] for h in p.get("parent_family_list", []) if h in fam_by_handle]
        people[p["gramps_id"]] = {
            "name": (n.get("first_name", "") + " " + sn).strip(),
            "birth": yr(p.get("birth_ref_index")),
            "death": yr(p.get("death_ref_index")),
            "parents": (pf if len(pf) > 1 else pf[0]) if pf else None}
    return people, families
