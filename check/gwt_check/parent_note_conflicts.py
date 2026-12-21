"""Reconcile explicit Birth labels with explicit, scoped discards. Nothing is inferred or written."""

from collections import Counter
import re

from .dates import kind

GID = re.compile(r"[A-Z]{1,8}[0-9]{1,20}")
# Whole note, fixed vocabulary. A discussion, question, negation or quote is not a stored ruling.
RULE_FLAGS = re.IGNORECASE | re.ASCII
RULING = re.compile(r"Filiaci[oóÓ]n[ \t]+(?P<child>[A-Z]+[0-9]+)[ \t]+con[ \t]+"
                    r"(?P<first>[A-Z]+[0-9]+)(?:[ \t]+y[ \t]+(?P<second>[A-Z]+[0-9]+))?"
                    r"[ \t]*:[ \t]*descartada\.?", RULE_FLAGS)
PAIR_HYPOTHESIS = re.compile(
    r"(?:La[ \t]+)?hip[oóÓ]tesis[ \t]+(?P<first>[A-Z]+[0-9]+)[ \t]+y[ \t]+(?P<second>[A-Z]+[0-9]+)"
    r"[ \t]+como[ \t]+padres[ \t]+de[ \t]+(?P<child>[A-Z]+[0-9]+)[ \t]+queda[ \t]+descartada\.?", RULE_FLAGS)


def _lists(o, key):
    value = o.get(key)
    return value if isinstance(value, list) else []


def _visible(record):
    """Absent is the legacy default; if supplied, only literal False is visible."""
    return record.get("private", False) is False


def _visible_texts(notes, holder):
    for h in _lists(holder, "note_list"):
        n = notes.get(h) if isinstance(h, str) else None
        if not n or not _visible(n):
            continue
        t = n.get("text")
        if isinstance(t, dict):
            t = t.get("string") if _visible(t) else None
        if isinstance(t, str):
            yield t


def _known_ids(objects):
    gids = Counter(g for o in objects.values() if isinstance(g := o.get("gramps_id"), str))
    return {handle: g for handle, o in objects.items() if _visible(o)
            and isinstance(g := o.get("gramps_id"), str) and GID.fullmatch(g) and gids[g] == 1}


def _family_rulings(texts):
    """Index literal rulings by child ID, without copying any note text into the output."""
    out = {}
    for text in texts:
        note = text.strip()
        m = RULING.fullmatch(note) or PAIR_HYPOTHESIS.fullmatch(note)
        if m:
            child, first, second = m.group("child", "first", "second")
            if first != second:
                out.setdefault(child, set()).add((first, second) if second else (first,))
    return out


def parent_note_report(tree):
    o = tree.objs
    ids = _known_ids(o["people"])
    families = _known_ids(o["families"])
    rows = []
    counts = Counter({"descarte_explicito": 0, "con_cita_directa_visible": 0, "sin_cita_directa_visible": 0})
    for fh, fid in families.items():
        family = o["families"][fh]
        roles = {side: h for side in ("father", "mother") if (h := family.get(side + "_handle"))}
        if any(not isinstance(h, str) or h not in ids for h in roles.values()):
            continue
        parents = {side: ids[h] for side, h in roles.items()}
        if len(set(parents.values())) != len(parents):
            continue
        rulings = _family_rulings(_visible_texts(o["notes"], family))
        children = [r for r in _lists(family, "child_ref_list") if isinstance(r, dict) and isinstance(r.get("ref"), str)]
        ref_counts = Counter(r["ref"] for r in children)
        for ref in children:
            h = ref["ref"]
            if not _visible(ref) or h not in ids or ref_counts[h] != 1 or h in roles.values():
                continue
            child = ids[h]
            relations = {"father": ref.get("frel"), "mother": ref.get("mrel")}
            if any(isinstance(v, dict) and not _visible(v) for v in relations.values()):
                continue  # suppress the entire row and its count rather than exposing or reclassifying it
            birth = {}
            for side, value in relations.items():
                if side in parents and isinstance(value, (str, dict)) and kind(value) == "birth":
                    birth[side] = parents[side]
            if not birth:
                continue
            sides = set()
            for named in rulings.get(child, ()):
                if set(named) <= set(parents.values()):
                    sides.update(side for side, parent in birth.items() if parent in named)
            marks = [t.lstrip() for t in _visible_texts(o["notes"], ref)]
            wrong_link = any(t.startswith("[wrong link]") for t in marks)
            if sides or wrong_link:
                state = "descarte_explicito"
            elif any(isinstance(c, str) and c in o["citations"] and _visible(o["citations"][c])
                     for c in _lists(ref, "citation_list")):
                state = "con_cita_directa_visible"
            else:
                state = "sin_cita_directa_visible"
            counts[state] += 1
            rows.append({"family": fid, "child": child, "status": state,
                         "birth_sides": list(birth), "family_ruling_sides": sorted(sides),
                         "child_link_wrong_mark": wrong_link,
                         "child_link_confirmed_mark": any(t.startswith("[confirmed]") for t in marks)})
    return {"counts": dict(counts), "rows": sorted(rows, key=lambda r: (r["family"], r["child"]))}
