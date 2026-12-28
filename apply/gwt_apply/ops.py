"""Validate a change list and apply it, one op at a time, reading before every write."""

from __future__ import annotations

import copy
import hashlib
import json
import mimetypes
import re
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .client import NAMESPACE, ApiError, Client, Retryable, Stale, Writes
from .dates import DateError, date_key, parse_date
from .merge_guard import same_day_review_required

TARGET_KINDS = {
    "person": "Person",
    "family": "Family",
    "event": "Event",
    "citation": "Citation",
    "source": "Source",
    "media": "Media",
    "place": "Place",
    "repository": "Repository",
}

# a person's other name (first_name, surnames, type, call, nick, title, suffix, date) or a place's (name, lang, date)
ALT_NAME_FIELDS = {"first_name", "surnames", "type", "call", "nick", "title", "suffix", "lang", "date", "name"}
# op -> (required fields, optional fields), on top of op/key/ruling
SPECS: dict[str, tuple[set[str], set[str]]] = {
    "add_person": (
        {"surname", "first_name"},
        {"gender", "gramps_id", "allow_namesake", "namesake_reason", "namesake_of"},
    ),
    "update_person": ({"person", "set"}, {"expect"}),
    "update_event": ({"event", "set"}, {"expect"}),
    "update_place": ({"place", "set"}, {"expect"}),
    "update_note": ({"note", "set"}, {"expect"}),
    "update_citation": ({"citation", "set"}, {"expect", "expect_source"}),
    "update_source": ({"source", "set"}, {"expect"}),
    "update_family": ({"family", "set"}, {"expect"}),
    "update_media": ({"media", "set"}, {"expect"}),
    "update_child_ref": ({"family", "child"}, {"set", "confirm_probable", "expect"}),
    "detach": ({"target", "object"}, {"expect"}),
    "fix_ref": ({"target", "list", "handle"}, {"expect"}),
    "link_event": ({"person", "event", "role"}, set()),
    "set_vital_pointer": ({"person", "vital", "event"}, set()),
    "add_event": ({"type"}, {"person", "family", "role", "date", "place", "description", "gramps_id"}),
    "add_family": (set(), {"father", "mother", "children", "type", "gramps_id", "allow_new_couple", "new_couple_reason",
                           "new_couple_of"}),
    "repair_child_backlink": ({"family", "child", "frel", "mrel"}, {"citation", "mechanical_reason"}),
    "estimated_date": ({"person", "vital", "way", "year", "rule", "events"}, set()),
    "link_child": ({"family", "child"}, {"frel", "mrel", "probable", "probable_reason"}),
    "unlink_child": ({"family", "child", "reason"}, {"drop_link_sources", "expect"}),
    "unlink_spouse": ({"family", "spouse", "reason"}, {"expect"}),
    "add_place": ({"name", "type"}, {"enclosed_by", "lat", "long", "gramps_id"}),
    "add_source": ({"title"}, {"author", "pubinfo", "abbrev", "gramps_id"}),
    "add_repository": ({"name", "type"}, {"gramps_id", "url", "address"}),
    "update_repository": ({"repository", "set"}, set()),
    "link_repository": ({"source", "repository"}, {"call_number", "media_type"}),
    "unlink_repository": ({"source", "repository"}, set()),
    "merge_repository": ({"winner", "loser"}, {"reason"}),
    "add_citation": ({"source", "page", "attach"}, {"confidence", "date", "gramps_id"}),
    "add_media": ({"file", "path", "attach"}, {"desc", "mime", "gramps_id", "rect", "force"}),
    "add_note": ({"text", "attach"}, {"type", "gramps_id"}),
    "add_transcription": ({"text", "margin_reading", "attach"}, {"gramps_id"}),
    "attach_existing": ({"object", "attach"}, {"expect", "rect"}),
    "add_tag": ({"target", "name"}, set()),
    "remove_tag": ({"target", "name"}, {"expect"}),
    "move_event": ({"event", "from", "to"}, {"role"}),
    "unlink_event": ({"event", "from"}, {"expect"}),
    "dedupe_list": ({"target", "list"}, set()),
    "set_attribute": ({"target", "type", "value"}, set()),
    "merge_person": ({"winner", "loser"}, {"use_loser", "reason"}),
    "merge_family": ({"winner", "loser"}, {"reason"}),
    "merge_event": ({"winner", "loser"}, {"reason"}),
    "merge_place": ({"winner", "loser"}, {"reason"}),
    "delete_place": ({"place", "reason", "expect_unreferenced"}, {"expect"}),
    "add_association": ({"person", "target", "relation"}, set()),
    "merge_source": ({"winner", "loser"}, {"reason"}),
    "merge_citation": ({"winner", "loser"}, {"reason"}),
    "delete": ({"object", "expect_unreferenced"}, {"expect"}),
    "reorder_refs": ({"target", "list", "ref", "position"}, set()),
    "add_alternate_name": ({"target"}, ALT_NAME_FIELDS),
    "remove_alternate_name": ({"target"}, ALT_NAME_FIELDS | {"expect"}),
    "set_external_id": ({"target", "system", "id"}, {"url"}),
}
MERGE_LISTS = [  # what Gramps' merge carries from the loser to the winner, list by list
    "alternate_names", "event_ref_list", "citation_list", "note_list", "media_list", "attribute_list",
    "address_list", "urls", "person_ref_list", "lds_ord_list", "tag_list", "parent_family_list", "family_list",
    "child_ref_list", "reporef_list", "srcattribute_list",
]
USE_LOSER = {"birth": "birth_ref_index", "death": "death_ref_index"}
ATTACHABLE = {"citation": ("Citation", "citation_list"), "media": ("Media", "media_list"),  # attach_existing
              "note": ("Note", "note_list")}
REF_OWN_LISTS = ("note_list", "citation_list", "attribute_list")  # what a MediaRef carries besides its ref
# fields that are not one line of text; every other field in SPECS is a non-blank string. A field added to SPECS
# gets that text check by default: list it here if it is not text, or in TEXT_CHECKED_BELOW if validate() checks it
# by hand further down.
NOT_TEXT = {"year", "set", "target", "object", "attach", "children", "namesake_of", "use_loser", "address",
            "allow_namesake", "new_couple_of", "allow_new_couple", "probable", "confidence", "lat", "long", "expect",
            "drop_link_sources", "from", "to", "rect", "force", "expect_unreferenced", "position", "surnames"}
TEXT_CHECKED_BELOW = {("add_repository", "name"), ("add_repository", "type"), ("link_repository", "media_type"),
                      ("add_association", "relation"), ("add_transcription", "margin_reading"),
                      ("update_child_ref", "confirm_probable"), ("add_person", "gender"),
                      ("dedupe_list", "list")}
PRIVATE = "private"  # every update_* takes it in `set`: true or false
PERSON_FIELDS = {"first_name", "surname", "gender", "call_name", "nickname", "title", "suffix", PRIVATE}
NAME_KEYS = {"call_name": "call", "nickname": "nick", "title": "title", "suffix": "suffix"}  # update_person -> Name
ADDRESS_KEYS = {"street", "locality", "city", "county", "state", "country", "postal", "phone"}
REPOSITORY_FIELDS = {"name", "type", "url", "address", PRIVATE}
EVENT_FIELDS = {"type", "date", "place", "description", PRIVATE}
PLACE_FIELDS = {"lat", "long", "enclosed_by", "name", PRIVATE}
NOTE_FIELDS = {"text", "type", PRIVATE}
CITATION_FIELDS = {"page", "confidence", "date", "source", PRIVATE}
SOURCE_FIELDS = {"title", PRIVATE}
FAMILY_FIELDS = {"type", "father", "mother", PRIVATE}
MEDIA_FIELDS = {"desc", "date", "path", "file", PRIVATE}
# the updates whose expect is an object, {field of set: the value the object has now}; a field that differs is a conflict
EXPECT_FIELDS = ("update_person", "update_event", "update_place", "update_family")
EXPECT = ("present", "absent")  # what detach, remove_tag, unlink_child, unlink_event, attach_existing and delete find before they act
# a scan or a photo is a document; these are not, and add_media refuses them unless `force` says it is meant
NOT_A_DOCUMENT = ("text/", "application/json", "message/rfc822", "application/xhtml")
DELETABLE = {**TARGET_KINDS, "note": "Note"}  # delete's object kinds
# what takes a reference to each kind off before a delete: the op that delete's conflict names
UNREFERENCE = {"Note": "detach it first", "Citation": "detach it first", "Media": "detach it first",
               "Repository": "unlink_repository it first", "Source": "merge_source, or update_citation the citations to "
               "another source first", "Place": "merge_place, or update_event and update_place them first",
               "Event": "merge_event, move_event or unlink_event first", "Person": "unlink_child, merge_person or merge_family first",
               "Family": "unlink_child or merge_family first"}
_QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')  # every string in a JSON text
FAMILYSEARCH = "_FSFTID"  # the attribute Gramps' FamilySearch support and its GEDCOM import and export use
CHILD_REF_FIELDS = {"frel", "mrel"}
CONFIRMED = "[confirmed]"  # what a [probable] mark becomes once a document settles the link
GENDER = {"F": 0, "M": 1, "U": 2}
SINGLE_VITAL = {"Birth": "birth_ref_index", "Death": "death_ref_index"}
ESTIMATED_MARK = "FECHA ESTIMADA:"  # the note an estimated_date puts on the event it dates
ESTIMATED_WAYS = ("about", "before", "after")
MECHANICAL = "mecánico:"  # how a link made without a citation says so: a note on its child_ref starting with this
PROBABLE = "[probable]"  # how a doubtful parent link is marked: a note on its child_ref starting with this
WRONG_LINK = "[wrong link]"  # how a parent link pending removal is marked, the same way
LINK_MARKS = (PROBABLE, CONFIRMED, WRONG_LINK)  # marks that only describe the link: unlink_child removes them with it
# what each target kind can carry
CARRIES = {
    "citation_list": {"Person", "Family", "Event", "Media", "Place"},
    "media_list": {"Person", "Family", "Event", "Citation", "Source", "Place"},
    "note_list": {"Person", "Family", "Event", "Citation", "Source", "Media", "Place", "Repository", "ChildRef"},
}
CARRIES["citation_list"] = CARRIES["citation_list"] | {"ChildRef", "PersonRef"}
CARRIES["note_list"] = CARRIES["note_list"] | {"PersonRef"}
# reorder_refs: list -> (class of what it holds, the kinds of object that carry it)
REORDERABLE = {"event_ref_list": ("Event", {"Person", "Family"}), "child_ref_list": ("Person", {"Family"}),
               **{lst: (ATTACHABLE[lst[:-5]][0], CARRIES[lst] - {"ChildRef", "PersonRef"}) for lst in CARRIES}}


def fold(text: str) -> str:
    """Compare names without case, accents or extra spaces: "Agüera" == "aguera"."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    bare = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(bare.casefold().split())


_GRAMPS_ID = re.compile(r"^[A-Za-z]+\d+(?:-[A-Za-z0-9]+)?$")  # I0042, or I0042-b: an import may add a suffix


def _event_fact(event: dict, field: str):
    """What merge_event compares: the whole date (modifier, quality, values, and the text of a
    text-only date), the place handle, the description. None when the event has none."""
    value = event.get(field)
    if field != "date":
        return value or None
    key, text = date_key(value), (value or {}).get("text") or ""
    if key[2] == (0, 0, 0):
        return (key, text) if text else None
    return key


def _stored(obj: dict) -> dict:
    """The object as the server keeps it, without what a read adds."""
    return {k: v for k, v in obj.items() if k not in ("_read", "_snap", "backlinks", "extended", "profile")}


def _same_part(has: str | None, asked: str) -> bool:
    """Whether a reference in the role `has` makes the event the target's in the role `asked`. Primary and Family both
    say the event is the target's own; a witness of someone else's birth has no birth of their own from it."""
    has = has or asked
    return has == asked or {has, asked} <= {"Primary", "Family"}


def _date_text(date: dict | None) -> str:
    """A stored date as a short text for a message: 1890-03-16, 1890, or its text; "no date" when empty."""
    key = date_key(date)
    if key[2] == (0, 0, 0):
        return (date or {}).get("text") or "no date"
    day, month, year = key[2][:3]
    text = "-".join([f"{year:04d}", *([f"{month:02d}"] if month else []), *([f"{day:02d}"] if month and day else [])])
    return text + (" (with a modifier or quality)" if key[0] or key[1] else "")


_LOSER_LINE = "Loser handle: "  # a line of a merge note: the handle of the object the merge took away


def _recorded_loser(note: dict | None) -> str | None:
    """The loser handle a merge note records: the last line that starts with `Loser handle: `. The merge writes it as
    the note's last line, but a person may add lines after it in Gramps Web, and those must not hide it. None for a
    note an earlier version wrote, which names the loser only by its Gramps ID."""
    lines = ((note or {}).get("text") or {}).get("string", "").splitlines()
    line = next((x for x in reversed(lines) if x.startswith(_LOSER_LINE)), None)
    if line is None:
        return None
    return line[len(_LOSER_LINE):].strip() or None


class Conflict(Exception):
    """The tree disagrees with the op in a way only a person can settle."""


def stable_handle(key: str) -> str:
    """The handle a key's object gets: same key, same handle, on every run."""
    return "gwt" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:25]


def load_change_list(path: str) -> list[dict]:
    """A JSON array, an object {"ops": [...]}, or JSONL (one op per line)."""
    text = Path(path).read_text(encoding="utf-8")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    if isinstance(data, dict):
        data = data["ops"] if "ops" in data else [data]
    if not isinstance(data, list):
        raise ValueError(f"a change list is a list of ops, got {type(data).__name__}")
    return data


def _parse_target(spec) -> tuple[str, object]:
    """{"person": "I1"} -> ("Person", "I1"); {"child_ref": {"family": F, "child": I}} -> ("ChildRef", (F, I));
    {"association": {"person": P, "target": T[, "relation": R]}} -> ("PersonRef", (P, T, R or None))."""
    if not isinstance(spec, dict) or len(spec) != 1:
        raise ValueError(f"a target is one of {sorted(TARGET_KINDS) + ['association', 'child_ref']} -> ref, got {spec!r}")
    (kind, ref), = spec.items()
    if kind == "association":
        if not isinstance(ref, dict) or not {"person", "target"} <= set(ref) <= {"person", "target", "relation"}:
            raise ValueError(f"an association target is {{\"person\": ..., \"target\": ...[, \"relation\": ...]}}, got {ref!r}")
        return "PersonRef", (ref["person"], ref["target"], ref.get("relation"))
    if kind == "child_ref":
        if not isinstance(ref, dict) or set(ref) != {"family", "child"}:
            raise ValueError(f"a child_ref target is {{\"family\": ..., \"child\": ...}}, got {ref!r}")
        return "ChildRef", (ref["family"], ref["child"])
    if kind not in TARGET_KINDS or not isinstance(ref, str) or not ref:
        raise ValueError(f"bad target {spec!r}")
    return TARGET_KINDS[kind], ref


def _tag_target(spec) -> tuple[str, str]:
    """add_tag's target: any target kind or a note ({"note": "N0001"}); a child_ref or an association has no tags."""
    if isinstance(spec, dict) and len(spec) == 1 and "note" in spec:
        if not isinstance(spec["note"], str) or not spec["note"]:
            raise ValueError(f"bad target {spec!r}")
        return "Note", spec["note"]
    cls, ref = _parse_target(spec)
    if cls in ("ChildRef", "PersonRef"):
        raise ValueError("a child_ref or an association has no tags")
    return cls, ref


def _event_owner(spec) -> tuple[str, str]:
    """move_event's from and to: {"person": "I0001"} or {"family": "F0001"}, the two kinds that list events."""
    cls, ref = _parse_target(spec)
    if cls not in ("Person", "Family"):
        raise ValueError(f"an event belongs to a person or a family, got {spec!r}")
    return cls, ref


KIND_NAME = {**{cls: kind for kind, cls in TARGET_KINDS.items()}, "ChildRef": "child_ref", "PersonRef": "association"}


def _check_carrier(cls: str, lst: str, attaching: bool) -> None:
    """Attach/detach guard: refuse a target that cannot hold this list, naming the kinds that can."""
    if cls in CARRIES[lst]:
        return
    kind, name = lst[:-5], KIND_NAME[cls]
    carriers = ", ".join(sorted(KIND_NAME[c] for c in CARRIES[lst]))
    hint = f"; a reading you cannot tie to one of these yet goes in add_note on the {name}" if (
        attaching and lst == "citation_list") else ""
    raise ValueError(f"a {cls} cannot carry a {kind}; a {kind} goes on one of: {carriers}{hint}")


def _fix_ref_list(name) -> tuple[str, str]:
    """fix_ref's list: note_list, citation_list or media_list -> (the class its handles point at, the list)."""
    for cls, lst in ATTACHABLE.values():
        if name == lst:
            return cls, lst
    raise ValueError(f"list is one of {sorted(v[1] for v in ATTACHABLE.values())}, got {name!r}")


def _parse_object(spec) -> tuple[str, str, str]:
    """attach_existing's object: {"media": "O0054"} -> ("Media", "O0054", "media_list")."""
    if not isinstance(spec, dict) or len(spec) != 1:
        raise ValueError(f"object is one of {sorted(ATTACHABLE)} -> ref, got {spec!r}")
    (kind, ref), = spec.items()
    if kind not in ATTACHABLE or not isinstance(ref, str) or not ref:
        raise ValueError(f"object is a citation, media or note, got {kind}")
    cls, lst = ATTACHABLE[kind]
    return cls, ref, lst


def _delete_object(spec) -> tuple[str, str]:
    """delete's object: {"note": "N0007"} -> ("Note", "N0007"); any target kind or a note."""
    if not isinstance(spec, dict) or len(spec) != 1:
        raise ValueError(f"object is one of {sorted(DELETABLE)} -> ref, got {spec!r}")
    (kind, ref), = spec.items()
    if kind not in DELETABLE or not isinstance(ref, str) or not ref:
        raise ValueError(f"object is one of {sorted(DELETABLE)} -> ref, got {spec!r}")
    return DELETABLE[kind], ref


PERSON_ALT = {"first_name", "surnames", "type", "call", "nick", "title", "suffix", "date"}
PLACE_ALT = {"name", "lang", "date"}
SURNAME_KEYS = {"surname", "origin", "prefix", "primary"}


def _alt_name(op: dict) -> tuple[str, str, dict]:
    """add_alternate_name / remove_alternate_name: (class, ref, the name's fields as the op gives them)."""
    cls, ref = _parse_target(op.get("target"))
    fields = {k: op[k] for k in ALT_NAME_FIELDS if k in op}
    if cls == "Person":
        if set(fields) - PERSON_ALT:
            raise ValueError(f"a person's other name takes only {sorted(PERSON_ALT)}")
        if not (fields.get("first_name") or fields.get("surnames")):
            raise ValueError("a person's other name needs first_name or surnames")
        surnames = fields.get("surnames", [])
        if not isinstance(surnames, list) or not all(
                isinstance(x, dict) and isinstance(x.get("surname"), str) and x["surname"].strip()
                and not set(x) - SURNAME_KEYS and all(isinstance(x[k], str) for k in x if k != "primary")
                and isinstance(x.get("primary", True), bool) for x in surnames):
            raise ValueError(f"surnames is a list of objects with a non-empty surname and some of {sorted(SURNAME_KEYS)}")
    elif cls == "Place":
        if set(fields) - PLACE_ALT or not fields.get("name"):
            raise ValueError(f"a place's other name needs name and takes only {sorted(PLACE_ALT)}")
    else:
        raise ValueError("an alternate name goes on a person or a place")
    if "date" in fields:
        parse_date(fields["date"])
    return cls, ref, fields


def _target_refs(spec) -> list:
    if not isinstance(spec, dict) or len(spec) != 1:
        return []
    value = next(iter(spec.values()))
    return [v for k, v in value.items() if k != "relation"] if isinstance(value, dict) else [value]


def _is_familysearch(system: str) -> bool:
    """FamilySearch however it is written: "FamilySearch", "Family Search", "family-search"."""
    return re.sub(r"[\s._-]", "", fold(system)) == "familysearch"


def _ref_list(value) -> list:
    return value if isinstance(value, list) else [value]


def _check_coords(f: dict) -> None:
    """lat and long of add_place and update_place: both or neither, numbers, in range."""
    if ("lat" in f) != ("long" in f):
        raise ValueError("lat and long go together")
    if "lat" not in f:
        return
    try:
        lat, long = float(f["lat"]), float(f["long"])
    except (TypeError, ValueError):
        raise ValueError("lat and long are numbers") from None
    if not (-90 <= lat <= 90 and -180 <= long <= 180):
        raise ValueError("lat/long out of range")


def _check_expect(op: dict) -> None:
    """expect of the EXPECT_FIELDS updates: an object holding, for fields of set, the value the object has now,
    written the way set writes it ("" for none)."""
    e, s = op["expect"], op["set"]
    if not isinstance(e, dict) or not e:
        raise ValueError("expect is an object: for each field of set it guards, the value the object has now")
    if set(e) - set(s):
        raise ValueError(f"expect takes only fields of set; {sorted(set(e) - set(s))} not in set")
    if op["op"] == "update_family" and {"father", "mother"} & set(e):
        raise ValueError("expect takes no father or mother: update_family never replaces a parent it finds")
    for k, v in e.items():
        if k == PRIVATE and not isinstance(v, bool):
            raise ValueError("expect.private is true or false")
        if k == "gender" and (not isinstance(v, str) or v not in GENDER):
            raise ValueError(f"expect.gender is one of {sorted(GENDER)}")
        if k in ("lat", "long") and (isinstance(v, bool) or not isinstance(v, (str, int, float))):
            raise ValueError(f"expect.{k} is a number, or \"\" for none")
        if k not in (PRIVATE, "lat", "long") and not isinstance(v, str):
            raise ValueError(f"expect.{k} is a text, \"\" for none")
        if k == "date":
            parse_date(v)
        if k in ("place", "enclosed_by") and v and not (v.startswith("key:") or _GRAMPS_ID.match(v)):
            raise ValueError(f"expect.{k} {v!r} is neither key:<key> nor a Gramps ID (never a handle)")


def validate(ops: list[dict]) -> list[str]:
    """Every problem with the change list, found before anything is read or written."""
    errors = []
    keys: set[str] = set()
    payloads: dict[str, str] = {}  # the op without key and ruling -> where it was first seen
    pages: dict[tuple, tuple[str, dict]] = {}  # (source, page) of an add_citation -> (where, the op that makes it)
    for i, op in enumerate(ops, 1):
        where = f"op {i}"
        if not isinstance(op, dict):
            errors.append(f"{where}: not an object")
            continue
        name = op.get("op")
        if not isinstance(name, str) or name not in SPECS:
            errors.append(f"{where}: unknown op {name!r}")
            continue
        where = f"op {i} ({name} {op.get('key')!r})"
        if not str(op.get("ruling") or "").strip():
            errors.append(f"{where}: no ruling; every change must name the decision it comes from")
        key = op.get("key")
        if not isinstance(key, str) or not key.strip():
            errors.append(f"{where}: no key")
        elif key in keys:
            errors.append(f"{where}: key used twice")
        else:
            keys.add(key)
        required, optional = SPECS[name]
        allowed = required | optional | {"op", "key", "ruling", "tag"}
        if "tag" in op:
            tags = _ref_list(op["tag"])
            if not tags or not all(isinstance(t, str) and t.strip() for t in tags):
                errors.append(f"{where}: tag is a non-empty name, or a list of them")
        missing = [f for f in required if op.get(f) in (None, "", [])]
        if name == "add_citation" and op.get("page") == "":
            missing.remove("page")  # an empty page is a real value
        if name == "add_person":
            for f in ("first_name", "surname"):
                if op.get(f) == "":
                    missing.remove(f)  # a known name part must not force a guessed other part
            if not any(isinstance(op.get(f), str) and op[f].strip() for f in ("first_name", "surname")):
                errors.append(f"{where}: first_name or surname must be non-blank")
        if missing:
            errors.append(f"{where}: missing {sorted(missing)}")
        extra = set(op) - allowed
        if extra:
            errors.append(f"{where}: unknown fields {sorted(extra)}")
        for f in sorted((required | optional) - NOT_TEXT):
            if f not in op or f in missing or (name, f) in TEXT_CHECKED_BELOW:
                continue
            if f in optional and op[f] in (None, ""):
                continue  # an optional text left "" or null means none, as older lists write it
            blank_ok = (name, f) in (("add_citation", "page"), ("add_person", "surname"), ("add_person", "first_name"))
            if not isinstance(op[f], str) or not (op[f].strip() or (blank_ok and op[f] == "")):
                errors.append(f"{where}: {f} is a non-empty text")
        for f in ("children", "attach", "namesake_of", "new_couple_of", "use_loser"):
            if f in op and not isinstance(op[f], list) and not (f.endswith("_of") and isinstance(op[f], str)):
                errors.append(f"{where}: {f} is a list of " + ("targets" if f == "attach" else "names" if
                                                                 f == "use_loser" else "Gramps IDs or key:<key>"))
                op = {k: v for k, v in op.items() if k != f}  # checked no further
        if name == "add_citation" and "confidence" in op and (
                isinstance(op["confidence"], bool) or op["confidence"] not in (0, 1, 2, 3, 4)):
            errors.append(f"{where}: confidence is a whole number 0-4")
        if name == "add_citation" and isinstance(op.get("source"), str) and isinstance(op.get("page"), str):
            first = pages.setdefault((op["source"], op["page"].strip()), (where, op))
            if first[1] is not op:
                errors += [f"{where}: {first[0]} cites the same page with {f} {theirs}; this op says {ours}. "
                           "One page text per role: give each its own page, e.g. add the role to it"
                           for f, theirs, ours in _citation_differs(first[1], op)]
        payload = json.dumps({k: v for k, v in op.items() if k not in ("key", "ruling")}, sort_keys=True)
        if payload in payloads:
            errors.append(f"{where}: the same change as {payloads[payload]}; one change, one op")
        else:
            payloads[payload] = where
        refs = [op.get(f) for f in ("person", "family", "father", "mother", "child", "spouse", "source", "place", "enclosed_by", "event",
                                    "winner", "loser", "repository", "note", "citation", "media", "ref")]
        if name.startswith("update_") and isinstance(op.get("set"), dict):  # a set value that names another object
            refs += [op["set"].get(f) for f in ("father", "mother", "source") if op["set"].get(f) is not None]
        refs += list(op.get("children") or [])
        if name == "attach_existing":
            refs += _target_refs(op.get("object"))
        if name == "add_association":
            refs.append(op.get("target"))
        refs += _ref_list(op.get("namesake_of")) if op.get("namesake_of") else []
        refs += _ref_list(op.get("new_couple_of")) if op.get("new_couple_of") else []
        for t in [op.get("target"), *(op.get("attach") or [])]:
            refs += _target_refs(t)
        if name in ("detach", "delete"):
            refs += _target_refs(op.get("object"))
        if name == "unlink_event":
            refs += _target_refs(op.get("from"))  # "event" is in the list above
        if name == "move_event":
            refs += [*_target_refs(op.get("from")), *_target_refs(op.get("to"))]  # "event" is in the list above
        for ref in refs:
            if ref is not None and not (isinstance(ref, str) and (ref.startswith("key:") or _GRAMPS_ID.match(ref))):
                errors.append(f"{where}: {ref!r} is neither key:<key> nor a Gramps ID (never a handle)")
        try:
            if "date" in op:
                parse_date(op["date"])
            if "gender" in op and (not isinstance(op["gender"], str) or op["gender"] not in GENDER):
                raise ValueError(f"gender is one of {sorted(GENDER)}")
            if name == "add_person" and op.get("allow_namesake"):
                if op["allow_namesake"] is not True:
                    raise ValueError("allow_namesake is true or absent")
                if not str(op.get("namesake_reason") or "").strip() or not op.get("namesake_of"):
                    raise ValueError(
                        "allow_namesake needs namesake_reason (why this is another person) and "
                        "namesake_of (the Gramps ID or key:<key> of each namesake you compared)"
                    )
            elif name == "add_person" and ("namesake_reason" in op or "namesake_of" in op):
                raise ValueError("namesake_reason and namesake_of go with allow_namesake: true")
            if name == "add_family" and op.get("allow_new_couple"):
                if op["allow_new_couple"] is not True:
                    raise ValueError("allow_new_couple is true or absent")
                if not (op.get("father") and op.get("mother")):
                    raise ValueError("allow_new_couple goes on a family with both a father and a mother")
                if not str(op.get("new_couple_reason") or "").strip() or not op.get("new_couple_of"):
                    raise ValueError(
                        "allow_new_couple needs new_couple_reason (why this is another couple) and "
                        "new_couple_of (the Gramps ID or key:<key> of each family you compared)"
                    )
            elif name == "add_family" and ("new_couple_reason" in op or "new_couple_of" in op):
                raise ValueError("new_couple_reason and new_couple_of go with allow_new_couple: true")
            if name == "link_child":
                if op.get("probable", True) is not True:
                    raise ValueError("probable is true or absent")
                if bool(op.get("probable")) != bool(str(op.get("probable_reason") or "").strip()):
                    raise ValueError("probable: true and probable_reason go together")
            if name == "unlink_child" and "drop_link_sources" in op and not isinstance(op["drop_link_sources"], bool):
                raise ValueError("drop_link_sources is true or false")
            if name == "add_association":
                if op.get("person") == op.get("target"):
                    raise ValueError("person and target are the same")
                if not isinstance(op.get("relation"), str) or not op["relation"].strip():
                    raise ValueError("relation is a non-empty text, e.g. DNA")
            if name == "delete_place" and op.get("expect_unreferenced") is not True:
                raise ValueError("delete_place needs expect_unreferenced: true")
            if name.startswith("merge_") and op.get("winner") == op.get("loser"):
                raise ValueError("winner and loser are the same")
            if name == "merge_person" and set(op.get("use_loser") or []) - set(USE_LOSER):
                raise ValueError(f"use_loser takes {sorted(USE_LOSER)}")
            if name == "add_transcription" and not str(op.get("margin_reading") or "").strip():
                raise ValueError("margin_reading is required: what the margins say, or 'none' once you looked")
            if name == "dedupe_list":
                cls, _ = _parse_target(op.get("target"))
                if not isinstance(op.get("list"), str) or op["list"] not in CARRIES:
                    raise ValueError(f"list is one of {sorted(CARRIES)}")
                if cls not in CARRIES[op["list"]]:
                    raise ValueError(f"a {cls} has no {op['list']}")
            if name == "add_event" and bool(op.get("person")) == bool(op.get("family")):
                raise ValueError("add_event needs exactly one of person or family")
            if name == "add_family" and not (op.get("father") or op.get("mother")):
                raise ValueError("add_family needs a father or a mother")
            if name == "update_person":
                s = op.get("set")
                if not isinstance(s, dict) or not s or set(s) - PERSON_FIELDS:
                    raise ValueError(f"set takes only {sorted(PERSON_FIELDS)}")
                if "gender" in s and (not isinstance(s["gender"], str) or s["gender"] not in GENDER):
                    raise ValueError(f"gender is one of {sorted(GENDER)}")
                for k in (*NAME_KEYS, "first_name", "surname"):  # "" clears the field
                    if k in s and not isinstance(s[k], str):
                        raise ValueError(f"{k} is a text")
                if "first_name" in s and "surname" in s and not (s["first_name"].strip() or s["surname"].strip()):
                    raise ValueError("set would leave first_name and surname both blank; keep one of them")
            if name == "update_event":
                s = op.get("set")
                if not isinstance(s, dict) or not s or set(s) - EVENT_FIELDS:
                    raise ValueError(f"set takes only {sorted(EVENT_FIELDS)}")
                if "date" in s:
                    parse_date(s["date"])
                if s.get("place") and not (isinstance(s["place"], str) and (
                        s["place"].startswith("key:") or _GRAMPS_ID.match(s["place"]))):
                    raise ValueError(f"{s['place']!r} is neither key:<key> nor a Gramps ID (never a handle)")
            if name == "link_event" and "role" in op:  # a missing role is already reported above
                if not isinstance(op["role"], str) or not op["role"].strip():
                    raise ValueError("role is a non-empty text, such as Witness")
                if op["role"].strip().casefold() in ("primary", "family"):
                    raise ValueError(f"{op['role']} is the role of the event's own person or family: use add_event")

            if name == "add_tag" and "name" in op and not (isinstance(op["name"], str) and op["name"].strip()):
                raise ValueError("name is the non-empty name of the tag")
            if name == "update_place":
                s = op.get("set")
                if not isinstance(s, dict) or not s or set(s) - PLACE_FIELDS:
                    raise ValueError(f"set takes only {sorted(PLACE_FIELDS)}")
                if not (s.get("lat") == "" and s.get("long") == ""):  # "" for both clears the point
                    _check_coords(s)
                if "enclosed_by" in s and not (isinstance(s["enclosed_by"], str) and (
                        s["enclosed_by"].startswith("key:") or _GRAMPS_ID.match(s["enclosed_by"]))):
                    raise ValueError(f"{s['enclosed_by']!r} is neither key:<key> nor a Gramps ID (never a handle)")
                if s.get("enclosed_by") == op.get("place"):
                    raise ValueError("a place cannot enclose itself")
                if "name" in s and not (isinstance(s["name"], str) and s["name"].strip()):
                    raise ValueError("name is a non-empty string")
            if name.startswith("update_") and isinstance(op.get("set"), dict) and PRIVATE in op["set"] and not isinstance(
                    op["set"][PRIVATE], bool):
                raise ValueError("private is true or false")
            if name == "update_note":
                f = op.get("set")
                if not isinstance(f, dict) or not f or set(f) - NOTE_FIELDS:
                    raise ValueError(f"set takes only {sorted(NOTE_FIELDS)}")
                for k in set(f) - {PRIVATE}:
                    if not isinstance(f[k], str) or not f[k].strip():
                        raise ValueError(f"{k} is a non-empty text")
                if "text" in f and not isinstance(op.get("expect"), str):
                    raise ValueError("changing the text needs expect: the text the note has now, so a note that "
                                     "changed since you read it is a conflict and not overwritten")
                if "text" not in f and "expect" in op:
                    raise ValueError("expect goes with set.text")
            if name == "update_citation":
                f = op.get("set")
                if not isinstance(f, dict) or not f or set(f) - CITATION_FIELDS:
                    raise ValueError(f"set takes only {sorted(CITATION_FIELDS)}")
                if "page" in f and not (isinstance(f["page"], str) and f["page"].strip()):
                    raise ValueError("page is a non-empty text")
                if "page" in f and not isinstance(op.get("expect"), str):
                    raise ValueError("changing the page needs expect: the page the citation has now")
                if "page" not in f and "expect" in op:
                    raise ValueError("expect goes with set.page")
                if "confidence" in f and f["confidence"] not in (0, 1, 2, 3, 4):
                    raise ValueError("confidence is 0-4")
                if "date" in f:
                    parse_date(f["date"])
                if "source" in f and not isinstance(f["source"], str):
                    raise ValueError("source is a Gramps ID or key:<key>: a citation always cites a source")
                if ("source" in f) != isinstance(op.get("expect_source"), str):
                    raise ValueError("moving a citation to another source needs expect_source: the Gramps ID of the "
                                     "source it has now (and expect_source goes only with set.source)")
            if name == "update_source":
                f = op.get("set")
                if not isinstance(f, dict) or not f or set(f) - SOURCE_FIELDS:
                    raise ValueError(f"set takes only {sorted(SOURCE_FIELDS)}")
                if "title" in f and not (isinstance(f["title"], str) and f["title"].strip()):
                    raise ValueError("title is a non-empty text")
                if ("title" in f) != isinstance(op.get("expect"), str):
                    raise ValueError("changing the title needs expect: the title the source has now "
                                     "(and expect goes only with set.title)")
            if name == "update_family":
                f = op.get("set")
                if not isinstance(f, dict) or not f or set(f) - FAMILY_FIELDS:
                    raise ValueError(f"set takes only {sorted(FAMILY_FIELDS)}")
                if "type" in f and (not isinstance(f["type"], str) or not f["type"].strip()):
                    raise ValueError("type is a non-empty text, e.g. Married")
                for role in ("father", "mother"):
                    if role in f and not isinstance(f[role], str):
                        raise ValueError(f"{role} is a Gramps ID or key:<key>: a family's parent is never taken away "
                                         "(unlink_child, or merge the two people)")
                if f.get("father") is not None and f.get("father") == f.get("mother"):
                    raise ValueError("father and mother are the same person")
            if name in EXPECT_FIELDS and "expect" in op:
                _check_expect(op)
            if name == "update_media":
                f = op.get("set")
                if not isinstance(f, dict) or not f or set(f) - MEDIA_FIELDS:
                    raise ValueError(f"set takes only {sorted(MEDIA_FIELDS)}")
                if "desc" in f and not isinstance(f["desc"], str):
                    raise ValueError("desc is a text")
                if "date" in f:
                    parse_date(f["date"])
                if "path" in f and not (isinstance(f["path"], str) and f["path"].strip()) or Path(f.get("path") or "").is_absolute():
                    raise ValueError("path is a non-empty text, relative to the tree's media folder")
                if "file" in f and not Path(str(f["file"])).is_file():
                    raise ValueError(f"file not found: {f['file']}")
                if "file" in f and "path" in f:
                    raise ValueError("the server names a replaced file itself: set path in another op")
                if ("file" in f) != bool(isinstance(op.get("expect"), str) and re.fullmatch(r"[0-9a-f]{32}", op["expect"])):
                    raise ValueError("replacing the file needs expect: the MD5 the media object has now, 32 lower-case "
                                     "hex digits (and expect goes only with set.file)")
            if name == "update_child_ref":
                f = op.get("set") or {}
                if not f and not op.get("confirm_probable"):
                    raise ValueError("give set (frel, mrel) or confirm_probable, or both")
                if not isinstance(f, dict) or set(f) - CHILD_REF_FIELDS:
                    raise ValueError(f"set takes only {sorted(CHILD_REF_FIELDS)}")
                for k in f:
                    if not isinstance(f[k], str) or not f[k].strip():
                        raise ValueError(f"{k} is a non-empty text, e.g. Birth")
                if "confirm_probable" in op and not (isinstance(op["confirm_probable"], str) and op["confirm_probable"].strip()):
                    raise ValueError("confirm_probable is the reason: the document that settles the link")
                if "expect" in op and not op.get("confirm_probable"):
                    raise ValueError("expect goes with confirm_probable")
            if name == "detach":
                cls, _ = _parse_target(op.get("target"))
                ocls, _, lst = _parse_object(op.get("object"))
                _check_carrier(cls, lst, attaching=False)
            if name == "fix_ref":
                cls, _ = _parse_target(op.get("target"))
                _fix_ref_list(op.get("list"))
                _check_carrier(cls, op["list"], attaching=False)
            if name == "set_vital_pointer" and op.get("vital") not in ("birth", "death"):
                raise ValueError("vital is birth or death")
            if name == "repair_child_backlink" and ("citation" in op) == ("mechanical_reason" in op):
                raise ValueError("repair_child_backlink takes a citation, or a mechanical_reason when there is none, not both")
            if name == "repair_child_backlink" and not (op.get("citation") or op.get("mechanical_reason")):
                raise ValueError("repair_child_backlink needs a citation or a non-empty mechanical_reason")
            if name == "estimated_date":
                if op.get("vital") not in ("birth", "death"):
                    raise ValueError("an estimated date is for the birth or the death")
                if op.get("way") not in ESTIMATED_WAYS:
                    raise ValueError("way is about, before or after")
                if not isinstance(op.get("year"), int) or isinstance(op.get("year"), bool) or not 1000 <= op["year"] <= 1950:
                    raise ValueError("year is a whole year from 1000 to 1950: an estimate never names a month or a day")
            if name in ("add_tag", "remove_tag"):
                _tag_target(op.get("target"))
            if name == "unlink_event":  # from is a person or a family
                _event_owner(op.get("from"))
            if name == "move_event" and _event_owner(op.get("from")) == _event_owner(op.get("to")):
                raise ValueError("from and to are the same")
            if name == "set_attribute" and _parse_target(op.get("target"))[0] in ("ChildRef", "PersonRef"):
                raise ValueError("a child_ref or an association has no attributes")
            if name in ("add_repository", "update_repository"):
                f = op if name == "add_repository" else op.get("set")
                if name == "update_repository" and (not isinstance(f, dict) or not f or set(f) - REPOSITORY_FIELDS):
                    raise ValueError(f"set takes only {sorted(REPOSITORY_FIELDS)}")
                if "type" in f and not (isinstance(f["type"], str) and f["type"].strip()):
                    raise ValueError("type is a non-empty string, e.g. Archive")
                if "name" in f and not (isinstance(f["name"], str) and f["name"].strip()):
                    raise ValueError("name is a non-empty string")
                if "url" in f and not re.match(r"^https?://\S+$", str(f["url"])):
                    raise ValueError("url starts with http:// or https://")
                if "address" in f and (not isinstance(f["address"], dict) or not f["address"]
                                       or set(f["address"]) - ADDRESS_KEYS):
                    raise ValueError(f"address is an object with some of {sorted(ADDRESS_KEYS)}")
            if name == "link_repository" and "media_type" in op and not (
                    isinstance(op["media_type"], str) and op["media_type"].strip()):
                raise ValueError("media_type is a non-empty string, e.g. Book")
            if name == "add_place":
                _check_coords(op)
            if name == "attach_existing":
                lst = _parse_object(op.get("object"))[2]
            elif op.get("attach") and name in ("add_citation", "add_media", "add_note", "add_transcription"):
                lst = {"add_citation": "citation_list", "add_media": "media_list", "add_note": "note_list",
                       "add_transcription": "note_list"}[name]
            for spec in (op.get("attach") or []) if name in ("attach_existing", "add_citation", "add_media",
                                                             "add_note", "add_transcription") else []:
                cls, _ = _parse_target(spec)
                _check_carrier(cls, lst, attaching=True)
            if "expect" in op and name in ("detach", "fix_ref", "remove_tag", "unlink_child", "attach_existing", "delete", "delete_place",
                                           "remove_alternate_name", "unlink_event", "unlink_spouse") and (
                    op["expect"] not in EXPECT):
                raise ValueError(f"expect is one of {list(EXPECT)}")
            if "rect" in op:
                r = op["rect"]
                if name == "attach_existing" and _parse_object(op.get("object"))[0] != "Media":
                    raise ValueError("rect goes only with a media object")
                if not (isinstance(r, list) and len(r) == 4 and all(type(v) is int and 0 <= v <= 100 for v in r)
                        and r[0] < r[2] and r[1] < r[3]):
                    raise ValueError("rect is [x1, y1, x2, y2]: whole percentages 0-100 of the image, x1 < x2, y1 < y2")
            if "force" in op and op["force"] is not True:
                raise ValueError("force is true or absent")
            if name == "delete":
                _delete_object(op.get("object"))
                if op.get("expect_unreferenced") is not True:
                    raise ValueError("expect_unreferenced: true is required: delete only takes an object nothing "
                                     "points at")
            if name == "reorder_refs":
                cls, _ = _parse_target(op.get("target"))
                if op.get("list") not in REORDERABLE:
                    raise ValueError(f"list is one of {sorted(REORDERABLE)}")
                if cls not in REORDERABLE[op["list"]][1]:
                    raise ValueError(f"a {cls} has no {op['list']}")
                if type(op.get("position")) is not int or op["position"] < 0:
                    raise ValueError("position is a whole number from 0, the first place in the list")
            if name in ("add_alternate_name", "remove_alternate_name"):
                _alt_name(op)
            if name == "set_external_id":
                if _parse_target(op.get("target"))[0] in ("ChildRef", "PersonRef", "Place"):
                    raise ValueError("an external id goes on an object with attributes, not a place or a link")
                if "url" in op and not re.match(r"^https?://\S+$", str(op["url"])):
                    raise ValueError("url starts with http:// or https://")
                if "url" in op and _parse_target(op.get("target"))[0] not in ("Person", "Repository"):
                    raise ValueError("url goes on a person or a repository")
                if _is_familysearch(str(op.get("system"))) and not re.fullmatch(
                        r"[A-Z0-9]{4}-[A-Z0-9]{2,4}", str(op.get("id")).strip().upper()):
                    raise ValueError("a FamilySearch tree id is four letters or digits, a dash and two to four more")
            if name == "add_media" and not Path(op.get("file", "")).is_file():
                raise ValueError(f"file not found: {op.get('file')}")
            if name == "add_media" and Path(op.get("path", "")).is_absolute():
                raise ValueError("path is relative to the tree's media folder")
        except (ValueError, DateError, TypeError) as exc:  # TypeError: a value of the wrong kind, e.g. a list
            errors.append(f"{where}: {exc}")
    return errors


def _citation_differs(first: dict, op: dict) -> list[tuple[str, object, object]]:
    """(field, first's value, op's value) for each field `op` sets that differs from the citation `first` makes."""
    out = []
    if "confidence" in op and op["confidence"] != first.get("confidence", 2):
        out.append(("confidence", first.get("confidence", 2), op["confidence"]))
    if op.get("date"):
        try:
            if date_key(parse_date(op["date"])) != date_key(parse_date(first.get("date"))):
                out.append(("date", first.get("date") or "no date", op["date"]))
        except DateError:
            pass  # reported as an unreadable date
    return out


@dataclass
class Result:
    key: str
    op: str
    ruling: str
    status: str = "done"  # done | skip | conflict | error
    actions: list[str] = field(default_factory=list)
    answer_lost: bool = False  # done because an earlier try's write landed, though its answer never came
    reasons: list[str] = field(default_factory=list)  # why a `done` op is not in the tree yet: missing / differs
    noop: bool = False  # a skip because the object the tree has is already as the op asks (an update, a tag)
    resumed: bool = False  # --until-done: not read in this pass, an earlier one confirmed it




# fields that hold words, never a reference: a note whose text reads "key:x" does not need the op with key x
PROSE_FIELDS = frozenset({"text", "margin_reading", "reason", "ruling", "namesake_reason", "new_couple_reason",
                          "description", "desc", "page", "title", "author", "pubinfo", "abbrev", "value", "name",
                          "first_name", "surname", "call", "nick", "suffix", "comment", "relation", "type", "file",
                          "path", "mime", "url", "system", "id", "key", "call_number", "media_type"})


def _key_refs(value, field: str | None = None) -> list[str]:
    """Every "key:NAME" an op's reference fields name, at any depth: the keys of the ops it needs."""
    if isinstance(value, str):
        return [value[4:]] if value.startswith("key:") and field not in PROSE_FIELDS else []
    if isinstance(value, dict):
        return [k for f, v in value.items() for k in _key_refs(v, f)]
    if isinstance(value, list):
        return [k for v in value for k in _key_refs(v, field)]
    return []


def _failed_needs(op: dict, failed: set[str]) -> str | None:
    """The first failed op's key that `op` names by "key:", or None when it needs none of them."""
    return next((k for k in _key_refs(op) if k in failed), None)


def _joined(*parts: str) -> str:
    """Name parts joined with one space, leaving out the empty ones."""
    return " ".join(x for x in parts if x)


def _stored_name(person: dict) -> tuple[str, str]:
    """A stored person's first name and surname, the surname list joined with spaces."""
    name = person.get("primary_name") or {}
    return name.get("first_name", ""), " ".join(s.get("surname", "") for s in name.get("surname_list") or [])


def _amended_people(ops: list[dict]) -> dict[str, set[str]]:
    """add_person key -> the identity fields (first_name, surname, gender) an update_person of the same list sets on
    that person, named as key:<key> or by the Gramps ID the add_person gives."""
    ids = {op["gramps_id"]: op["key"] for op in ops if op.get("op") == "add_person" and op.get("gramps_id")}
    out: dict[str, set[str]] = {}
    for op in ops:
        if op.get("op") != "update_person":
            continue
        ref = str(op.get("person", ""))
        key = ref[4:] if ref.startswith("key:") else ids.get(ref)
        fields = {"first_name", "surname", "gender"} & set(op.get("set") or {})
        if key and fields:
            out.setdefault(key, set()).update(fields)
    return out


def _citation_updates(ops: list[dict]) -> dict[str, list[dict]]:
    """Citation reference (`key:<key>` or Gramps ID) -> the `set` of every update_citation of the same list on it."""
    out: dict[str, list[dict]] = {}
    for op in ops:
        if op.get("op") == "update_citation":
            ref = str(op.get("citation", ""))
            if ref:
                out.setdefault(ref, []).append(op.get("set") or {})
    return out


class Applier:
    def __init__(self, client: Client, *, retries: int = 5, retry_wait: float = 30.0, lock=None, tag: str | None = None,
                 verify: bool = False, private_new: bool = False, landed: frozenset = frozenset(),
                 keymap: dict[str, str] | None = None, progress=None, tally: dict | None = None,
                 spouse_unlinks: set[str] | None = None):
        self.c = client
        # verb -> class -> writes the client carried out (planned, in a dry run); never an attempt that failed. The
        # caller can share one dict between the passes of --until-done, so a write a later pass skips still counts
        self.tally: dict[str, dict[str, int]] = {} if tally is None else tally
        # progress(done_count, total, result, held): called after every op that was read, so a long run shows where it is
        self.progress = progress
        # --continue-on-conflict: a conflict or error no longer ends the run; only the ops that name a failed op by
        # "key:" are held back, the rest go on (set by the caller, like progress)
        self.continue_on_conflict = False
        self._failed: set[str] = set()
        # op keys an earlier --apply of this same list logged as done: a removal of theirs that finds nothing has landed
        self.landed = landed
        self.verify = verify  # a Gramps ID that was merged away resolves to its winner through the merge note
        self._merges: dict[str, list[tuple[str, str]]] | None = None  # class -> (merge note text, note handle)
        self.reasons: list[str] = []
        self.lock = lock  # a TreeLock to keep fresh before every try, during --apply
        self.private_new = private_new  # every object the run creates is born private (an owner-only tree)
        self.run_tag = tag  # every object the run creates gets this tag, plus the op's own `tag`
        self._tags: dict[str, str] = {}  # tag name -> handle
        self._op_tags: list[str] = []
        self._op_key: str | None = None  # of the op that runs now
        self.retries = retries
        self.retry_wait = retry_wait
        # key -> handle of the object it ended up as; --until-done hands a pass's map to the next, so an op that is
        # not read again still tells the later ops which object it ended up as
        self.keymap: dict[str, str] = dict(keymap or {})
        self.actions: list[str] = []
        self.wrote = False
        self._reread_found = False  # set by an op whose re-read found an earlier try's write in place
        self._names: dict[tuple[str, str], str] | None = None  # (first name, surname) -> Gramps ID
        # person handle -> the associations this run adds to that person and their ops, waiting for one PUT
        self._held: dict[str, dict] = {}
        self._holding: str | None = None  # set by an add_association whose write is held
        self._flushing = False
        self._unlink_notes: dict[str, list[str]] = {}  # op key -> link marks unlink_child still has to delete
        # unlink_spouse keys that wrote and still owe the reason note; --until-done shares one set between its passes,
        # so a pass whose family readback stayed stale leaves the note owed to the next one
        self._spouse_unlinks: set[str] = set() if spouse_unlinks is None else spouse_unlinks
        self._lost = False
        # (verb, class, handle) of the writes of this op whose answer was lost: counted once if a try reads them back
        self._maybe: set[tuple[str, str, str]] = set()
        self._list_deletes: dict[tuple[str, str], tuple[int, dict]] = {}
        # (winner ID, loser ID) -> both original handles, before a person merge can combine the families
        self._family_pairs: dict[tuple[str, str], tuple[str, str]] = {}
        self._family_merges = False
        self._amended: dict[str, set[str]] = {}  # add_person key -> identity fields a later update_person of the list sets
        self._recited: dict[str, list[dict]] = {}  # add_citation key -> what each update_citation of the list sets on it
        self._merge_of: dict[str, tuple[int, dict]] = {}  # loser -> (index, merge_* op of the list that names it)
        self._merged_keys: dict[str, str] = {}  # key a rerun found merged away by this list -> the line its ops skip with
        # (class, Gramps ID) of a merge winner a rerun found merged away while that ID names another object now ->
        # the object that holds the merge note instead
        self._gone: dict[tuple[str, str], dict] = {}
        self._gone_losers: set[tuple[str, str]] = set()  # the keys of _gone found through a merge that took the ID
        # (class, Gramps ID) -> the merge ops of the list that name it as winner, until an op first names that ID
        self._winners: dict[tuple[str, str], list[dict]] = {}
        # (class, Gramps ID) -> the merge ops of the list that name it as loser, until an op first finds that ID taken
        self._losers: dict[tuple[str, str], list[dict]] = {}
        self._refs: dict[str, list[tuple[str, str]]] | None = None  # offline: handle -> the snapshot objects naming it
        client.touch = self._touch

    # -- references -------------------------------------------------------

    def resolve(self, cls: str, ref: str) -> str:
        """A handle for "key:<key>" or a Gramps ID. Never accepts a bare handle."""
        if ref.startswith("key:"):
            key = ref[4:]
            handle = self.keymap.get(key) or stable_handle(key)
            if not self.c.exists(cls, handle):
                raise Conflict(f"{ref}: no {cls} made by that key")
            return self._meant(cls, ref, handle)
        if not _GRAMPS_ID.match(ref):
            raise Conflict(f"{ref!r} is neither key:<key> nor a Gramps ID")
        handle = self.c.handle_for_gramps_id(cls, ref)
        self._read_merges_won_by(cls, ref)
        self._read_merges_lost_by(cls, ref, handle)
        holder = self._gone.get((cls, ref))
        if holder is not None:  # the list's object is gone: the one that has its Gramps ID now is another one
            if not self.verify:
                merge = "of" if (cls, ref) in self._gone_losers else "into"
                raise Conflict(f"no {cls} with Gramps ID {ref}: the note of this list's merge {merge} it is on "
                               f"{self.label(holder)} now, and that ID names another {cls.lower()}")
            self.actions.append(f"{cls} {ref} was merged into {self.label(holder)}: reading it there")
            return holder["handle"]
        if handle is None and self.verify:
            handle = self._merged_into(cls, ref)
        if handle is None:
            raise Conflict(f"no {cls} with Gramps ID {ref}")
        return self._meant(cls, ref, handle)

    def _meant(self, cls: str, ref: str, handle: str | None) -> str | None:
        """`handle`, the object `ref` names now, unless this op took `ref` for another object, or for none, before: in
        an earlier try of the list that began to write (--retry-guard), in its plan, or in an earlier pass. Someone can
        have given the Gramps ID to another object since, or made one that an add of the list now reuses, and this op
        was never about that one."""
        key = self._op_key
        if key is None:
            return handle
        if self.c.dry_run:  # a plan: the run it is for takes these over (cli._plan_on_snapshot)
            self.c.meant.setdefault((key, cls, ref), handle)
            return handle
        if (key, cls, ref) not in self.c.meant:
            self.c.meant[(key, cls, ref)] = handle
            self.c.log(event="named", cls=cls, ref=ref, handle=handle)
        before = self.c.meant[(key, cls, ref)]
        if handle is None:  # gone since, or still not there: nothing to mistake for it
            return None
        if before is None:
            if (cls, handle) in self.c.created and self.c.created[(cls, handle)] in (None, ref):  # this list actually POSTed it in an earlier try
                return None
            self.c._no_retry(f"/{NAMESPACE[cls]}/{handle}", f"{ref} named no object in an earlier try and names this one now",
                             cls=cls, ref=ref)
            self.c.diverged.add((cls, handle))
            raise Conflict(f"{ref} named no {cls} in an earlier try of this list and names {handle} now; nothing was done "
                           "to it, look at it before you run the list again")
        if before != handle:
            self.c._no_retry(f"/{NAMESPACE[cls]}/{before}",
                             f"{ref} named this object in an earlier try and names /{NAMESPACE[cls]}/{handle} now",
                             cls=cls, ref=ref)
            self.c.diverged.add((cls, before))
            raise Conflict(f"{ref} names another {cls} than in an earlier try of this list ({handle}, it was {before}); "
                           "nothing was done to either, look at both before you run the list again")
        return handle

    def _read_merges_won_by(self, cls: str, ref: str) -> None:
        """A rerun: the first op that names a merge winner of the list by its Gramps ID reads that merge first, so an
        op ahead of the merge also finds the ID gone when it names another object now (see _merge_winner). A merge
        names its own winner before it writes its note, so a merge note found here was written by an earlier run. On
        a first run no such note exists, and this reads only the list of note handles, which the merge reads anyway."""
        merges = self._winners.pop((cls, ref), [])  # popped first: _merge_winner resolves this same ID again
        try:
            for merge in merges:
                if self.c.exists("Note", stable_handle(merge["key"] + "#merge")):
                    try:
                        self._merge_winner(cls, merge)
                    except Conflict:  # the winner is gone and no one object holds the note: the op stops as before
                        pass
        except Exception:  # a failed read: the next try of the op reads these merges again
            self._winners[(cls, ref)] = merges
            raise

    def _read_merges_lost_by(self, cls: str, ref: str, handle: str | None) -> None:
        """A rerun: the first op that finds a merge loser of the list taken by an object reads that merge's note. When
        the note records another loser handle, the object is an unrelated one that got the freed Gramps ID. With one
        object holding the note the merge landed: an op that names the ID stops (--verify reads it on the holder)
        and the merge skips. With none, the op stops all the same, since the object is not the list's. On a first
        run no such note exists, and this reads only the list of note handles, which the merge reads anyway."""
        if handle is None:
            return
        merges = self._losers.pop((cls, ref), [])
        try:
            for merge in merges:
                if (cls, ref) in self._gone or not self._loser_replaced(merge, handle):
                    continue
                try:
                    holder = self._merge_winner(cls, merge)
                except Conflict:  # the winner is gone too
                    holder = None
                if holder is None or stable_handle(merge["key"] + "#merge") not in (holder.get("note_list") or []):
                    raise Conflict(f"{cls} {ref} is another {cls.lower()} than the one this list's merge "
                                   f"{merge['key']!r} took, and no one object holds the note of that merge")
                self._gone[(cls, ref)] = holder
                self._gone_losers.add((cls, ref))
        except Exception:  # a failed read: the next try of the op reads these merges again
            self._losers[(cls, ref)] = merges
            raise

    def _loser_replaced(self, merge: dict, handle: str) -> bool:
        """Whether the object with `handle`, which has the merge's loser Gramps ID, is another object than the loser
        the merge took. The merge note records the loser's handle on its last line. A note an earlier version wrote
        records none: then only an earlier --apply of this list that logged the merge as done shows the merge
        landed, so the object is not its loser. With neither, it counts as the loser, as before."""
        note = stable_handle(merge["key"] + "#merge")
        if self.c.exists("Note", note):  # on a first run: the list of note handles, which the merge reads anyway
            recorded = _recorded_loser(self.c.get("Note", note))
            if recorded is not None:
                return recorded != handle
        return merge["key"] in self.landed

    def _merged_into(self, cls: str, ref: str) -> str | None:
        """The handle of the object `ref` was merged into: the one whose note list holds the note our merge op
        wrote, `Merged <cls> <ref> ...`. Gramps moves that note on to the next winner when the winner is merged
        away too, so one lookup finds the object that holds it now. None when no object, or more than one, does."""
        if self._merges is None:
            self._merges = {}
            for n in self.c.list_all("Note", ["text"]):
                m = re.match(r"Merged (Person|Family|Event|Repository|Place|Source|Citation) (\S+?)(?::)? ", (n.get("text") or {}).get("string") or "")
                if m:
                    self._merges.setdefault(m[1], []).append((m[2], n["handle"]))
        notes = {h for loser, h in self._merges.get(cls, []) if loser == ref}
        winner = self._note_holder(cls, notes) if notes else None
        if winner is None:
            return None
        self.actions.append(f"{cls} {ref} was merged into {self.label(winner)}: reading it there")
        return winner["handle"]

    def _note_holder(self, cls: str, notes: set[str]) -> dict | None:
        """The one object of `cls` whose note list holds one of `notes`. None when no object, or more than one, does."""
        rows = [r for r in self.c.list_all(cls, ["note_list", "gramps_id"]) if notes & set(r.get("note_list") or [])]
        if len(rows) != 1:  # two holders: no way to tell which one is the winner, so the op stays a conflict
            return None
        return rows[0]

    def _merge_winner(self, cls: str, merge: dict) -> dict:
        """The winner of a merge op of the list, as a rule. When a later merge took that winner away too, Gramps
        moved this op's merge note on to the next winner with the rest of its note list, so the one object that
        holds the note now stands in for it. That holds also when the winner's Gramps ID names another object now,
        one without the note. With no such object the winner stands, or the Conflict of the missing winner."""
        note = stable_handle(merge["key"] + "#merge")
        others = self._winners.get((cls, merge["winner"]))
        if others:  # this read is the one the first op naming the winner would make: never twice
            self._winners[(cls, merge["winner"])] = [m for m in others if m is not merge]
        try:
            winner, missing = self.obj(cls, merge["winner"]), None
        except Conflict as exc:
            winner, missing = None, exc
        if winner is not None and note in (winner.get("note_list") or []):
            return winner
        holder = self._note_holder(cls, {note})  # the winner is gone or lacks the note: look for where it moved on to
        if holder is None:
            if missing is not None:
                raise missing
            return winner
        if winner is not None:  # its Gramps ID names another object now (a key: winner is its own, never another)
            self._gone[(cls, merge["winner"])] = holder
        return holder

    def obj(self, cls: str, ref: str) -> dict:
        obj = self.c.get(cls, self.resolve(cls, ref))
        assert obj is not None
        return obj

    @staticmethod
    def label(obj: dict) -> str:
        return obj.get("gramps_id") or obj["handle"]

    # -- writes, each one recorded as an action ---------------------------

    def skip_noop(self, line: str) -> None:
        """Skip an op that found the object the tree already had exactly as it asks: an update with the same values,
        a tag already on (or already off), an attribute already set. Nothing this list makes by key is involved, so
        on a list's first dry run such a skip means the tree already held the change, not that the list ran before."""
        self.actions.append(line)
        self._noop = True

    @staticmethod
    def _private(obj: dict, s: dict) -> None:
        """`private` of an update_* set: the object's own private flag."""
        if PRIVATE in s and bool(obj.get("private")) != s[PRIVATE]:
            obj["private"] = s[PRIVATE]

    def _expect(self, op: dict, obj: dict) -> None:
        """`expect` of update_person, update_event, update_place and update_family, read before anything changes, as
        update_note reads its own: a field that has neither the value the list read (expect) nor the value set gives
        it was changed since, a Conflict, so nothing is written. A field that already has the new value is a rerun
        or --verify of a landed list, never a conflict."""
        for f, read in (op.get("expect") or {}).items():
            has, shown = self._field_now(obj, f)
            if has != self._field_form(f, op["set"][f]) and has != self._field_form(f, read):
                raise Conflict(f"{obj['_class']} {self.label(obj)} no longer has {f} {read!r} (it has {shown!r}); "
                               "read it again")

    def _field_form(self, f: str, value):
        """A value of `set` or `expect` in the form _field_now compares."""
        if f == PRIVATE:
            return value
        if f == "gender":
            return GENDER[value]
        if f == "date":
            return date_key(parse_date(value))
        if f == "place":
            return self.resolve("Place", value) if value else ""
        if f == "enclosed_by":
            return [self.resolve("Place", value)] if value else []
        return str(value).strip()

    def _field_now(self, obj: dict, f: str) -> tuple[object, str]:
        """(the value a field of set has on the object now, compared with _field_form; that value as set writes it)."""
        cls = obj["_class"]
        if f == PRIVATE:
            return bool(obj.get(PRIVATE)), str(bool(obj.get(PRIVATE))).lower()
        if f == "gender":
            return obj.get("gender"), next((g for g, v in GENDER.items() if v == obj.get("gender")), "")
        if f == "date":
            return date_key(obj.get("date")), _date_text(obj.get("date"))
        if f in ("place", "enclosed_by"):
            refs = [obj.get("place") or ""] if f == "place" else [r.get("ref") for r in obj.get("placeref_list") or []]
            shown = ", ".join((self.c.get("Place", h) or {}).get("gramps_id") or h for h in refs if h)
            return (refs[0] if f == "place" else refs), shown
        if cls == "Person":
            name = obj.get("primary_name") or {}
            if f == "surname":
                surnames = name.get("surname_list") or [{}]
                value = next((x for x in surnames if x.get("primary")), surnames[0]).get("surname")
            else:
                value = name.get(NAME_KEYS.get(f, f))
        elif cls == "Place" and f == "name":
            value = (obj.get("name") or {}).get("value")
        else:  # an event's type and description, a place's lat and long, a family's type
            value = obj.get(f)
        value = str(value or "").strip()
        return value, value

    def _absent(self, op: dict, what: str) -> None:
        """A removal (detach, remove_tag, unlink_child, delete, remove_alternate_name) that finds nothing to remove.
        A conflict unless the list says it may already be gone (expect: absent): a mistyped ID must never pass as a
        skip. --verify asks whether the list landed, and there nothing left to remove is what it left; so is the
        retry of an op whose earlier try wrote and lost its answer, and the rerun of an op an earlier --apply of the
        same list logged as done."""
        if self._lost:
            self.actions.append(f"{what}: already gone")
        elif self.verify:
            self.actions.append(f"skip: {what}, as this op leaves it")
        elif op["key"] in self.landed:
            self.actions.append(f"skip: {what}: an earlier --apply of this list removed it")
        elif op.get("expect") == "absent":
            self.skip_noop(f"skip: {what} (expect: absent)")
        else:
            raise Conflict(f"{what}, so there is nothing to remove: check the IDs. If an earlier run of this list "
                           "removed it, the list has landed (see --verify); set expect: \"absent\" when it may "
                           "already be gone")

    def tag_handle(self, name: str) -> str:
        """The handle of the tag with this name, made if the tree has none."""
        if name not in self._tags:
            found = [t["handle"] for t in self.c.list_all("Tag", ["name"]) if t.get("name") == name]
            if found:
                self.c.get("Tag", found[0])  # read, so a snapshot apply checks it was not renamed since
                self._tags[name] = found[0]
            else:
                h = stable_handle("tag:" + name)
                if self.c.exists("Tag", h):  # made by a try whose answer was lost
                    self._tags[name] = h
                    return h
                self.c.create({"_class": "Tag", "handle": h, "name": name, "color": "#000000000000", "priority": 0})
                self.actions.append(f"create Tag {name!r}")
                if not self.c.dry_run and self.c.get_live("Tag", h) is None:
                    # a server that answered 201 and kept nothing: the block's objects would carry a tag that no
                    # list can filter by, and the block could no longer be found or rolled back by its tag
                    raise ApiError(f"Tag {name!r} was created but is not there when read back")
                self._tags[name] = h
        return self._tags[name]

    def create(self, obj: dict, extra: str = "") -> None:
        if self.private_new and obj.get("_class") != "Tag":
            obj["private"] = True
        if self._op_tags:
            obj["tag_list"] = [self.tag_handle(t) for t in self._op_tags]
        self.actions.append(f"create {obj['_class']}{extra}: {json.dumps(obj, ensure_ascii=False)}")
        key = (self.c.context or {}).get("key") or ""
        key = next((k for k in (key, key + "#merge") if stable_handle(k) == obj["handle"]), None)
        self.reasons.append(f"missing: {obj['_class']} " + (f"key {key}" if key else f"handle {obj['handle']}"))
        self.tallied([("create", obj["_class"], obj["handle"])], lambda: self.c.create(obj))
        self.wrote = True

    def count(self, verb: str, cls: str) -> None:
        """One write the client carried out, for the run's TALLY line."""
        self.tally.setdefault(verb, {})[cls] = self.tally.get(verb, {}).get(cls, 0) + 1

    def tallied(self, counts: list[tuple[str, str, str]], write) -> None:
        """Make one write and count it as (verb, class, handle). A write whose answer was lost may have landed:
        it is counted once, by run(), only when a later try of the op reads it back in place."""
        try:
            write()
        except Retryable:
            self._maybe.update(counts)
            raise
        for verb, cls, _ in counts:
            self.count(verb, cls)

    def merge(self, cls: str, winner: str, loser: str, body: dict | None = None) -> None:
        """Gramps merges into the winner and deletes the loser: one merge and one delete in the TALLY."""
        self.tallied([("merge", cls, loser), ("delete", cls, loser)], lambda: self.c.merge(cls, winner, loser, body))

    def _save_or_skip(self, cls, before, after, *, file_written=False):
        if after != before:
            self.save(before, after)
        elif not file_written:
            self.skip_noop(f"skip: {cls} {self.label(after)} already has those values")

    def save(self, before: dict, after: dict) -> None:
        changes = []
        for k in sorted(set(before) | set(after)):
            if k.startswith("_") or before.get(k) == after.get(k):
                continue
            old, new = json.dumps(before.get(k), ensure_ascii=False), json.dumps(after.get(k), ensure_ascii=False)
            changes.append(f"{k}: {old} -> {new}")
            self.reasons.append(f"differs: {after['_class']} {self.label(after)} {k} {old} != {new}")
        self.actions.append(f"update {after['_class']} {self.label(after)}: " + "; ".join(changes))
        self.tallied([("update", after["_class"], after["handle"])], lambda: self.c.update(after))
        self.wrote = True

    def holder(self, cls: str, ref) -> tuple[dict, dict, str]:
        """(object to PUT, dict that carries the lists, label). A child_ref lives inside its family, an
        association (PersonRef) inside its person."""
        if cls == "PersonRef":
            person = self.obj("Person", ref[0])
            person.setdefault("_class", "Person")
            target = self.resolve("Person", ref[1])
            found = [r for r in person.get("person_ref_list") or []
                     if r.get("ref") == target and (ref[2] is None or r.get("rel") == ref[2])]
            what = f"association of Person {self.label(person)} with {ref[1]}" + (f" ({ref[2]})" if ref[2] else "")
            if not found:
                raise Conflict(f"no {what}")
            if len(found) > 1:
                raise Conflict(f"more than one {what}; say which with relation")
            return person, found[0], what
        if cls != "ChildRef":
            obj = self.obj(cls, ref)
            obj.setdefault("_class", cls)
            return obj, obj, f"{cls} {self.label(obj)}"
        family = self.obj("Family", ref[0])
        family.setdefault("_class", "Family")
        child = self.resolve("Person", ref[1])
        entry = next((c for c in family.get("child_ref_list") or [] if c["ref"] == child), None)
        if entry is None:
            raise Conflict(f"{ref[1]} is not a child of Family {self.label(family)}")
        return family, entry, f"child_ref of {ref[1]} in Family {self.label(family)}"

    @staticmethod
    def _has(items: list, handle: str, rect: list | None = None) -> bool:
        """Whether a list holds the reference; with `rect`, a media reference to that region of the image."""
        if rect is not None:
            return any(isinstance(i, dict) and i.get("ref") == handle and list(i.get("rect") or []) == rect for i in items)
        return handle in [i if isinstance(i, str) else i.get("ref") for i in items]

    def attach(self, specs: list, list_name: str, handle: str, rect: list | None = None) -> None:
        for spec in specs:
            cls, ref = _parse_target(spec)
            target, carrier, label = self.holder(cls, ref)
            items = carrier.get(list_name) or []
            if self._has(items, handle, rect):
                self.actions.append(f"skip: {label} already has it in {list_name}")
                continue
            before = copy.deepcopy(target)
            new_item = handle if list_name != "media_list" else {"_class": "MediaRef", "ref": handle,
                                                                **({"rect": rect} if rect else {})}
            carrier[list_name] = [*items, new_item]
            self.save(before, target)

    # -- the loop ---------------------------------------------------------

    def run(self, ops: list[dict], resume: int = 0) -> list[Result]:
        """Plan and write `ops` in order. With `resume` n (--until-done), the first n ops are not read again: an
        earlier pass confirmed them, and they report as skip. The list is still the whole list."""
        results = []
        try:
            self._run(ops, results, resume)
        finally:  # also on an exception no op caught: what earlier ops reported as held still gets written
            self.flush(list(self._held))
            self.c.context = {}
        return results

    def _run(self, ops: list[dict], results: list[Result], resume: int = 0) -> None:
        self._family_merges = any(op["op"] == "merge_family" for op in ops)
        self._family_pairs.clear()
        self._list_deletes = {}
        self._amended = _amended_people(ops)
        self._recited = _citation_updates(ops)
        self._merge_of, self._winners, self._losers = {}, {}, {}
        for i, op in enumerate(ops):
            if op["op"] == "delete":
                self._list_deletes.setdefault(_delete_object(op["object"]), (i, op))
            elif op["op"] == "delete_place":
                self._list_deletes.setdefault(("Place", op["place"]), (i, op))
            if "loser" in op:
                self._merge_of.setdefault(op["loser"], (i, op))  # the first merge of a loser is the one that can land
                if _GRAMPS_ID.match(op["winner"]):
                    self._winners.setdefault((op["op"][6:].capitalize(), op["winner"]), []).append(op)
                if _GRAMPS_ID.match(op["loser"]):
                    self._losers.setdefault((op["op"][6:].capitalize(), op["loser"]), []).append(op)
        for index, op in enumerate(ops):
            if index < resume:
                results.append(Result(op["key"], op["op"], op["ruling"], "skip",
                                      ["not read again: an earlier pass confirmed it"], resumed=True))
                continue
            needs = _failed_needs(op, self._failed) if self.continue_on_conflict else None
            if needs:
                held_back = Result(op["key"], op["op"], op["ruling"], "error",
                                   [f"not run: needs key:{needs}, which did not land"])
                results.append(held_back)
                self.c.context = {"key": held_back.key, "op": held_back.op, "ruling": held_back.ruling}
                self._failed.add(held_back.key)
                if self.progress:
                    self.progress(index + 1, len(ops), held_back, False)
                self.c.log(event="op", status=held_back.status, actions=held_back.actions)
                continue
            res = Result(op["key"], op["op"], op["ruling"])
            self._op_tags = list(dict.fromkeys(t for t in [self.run_tag, *_ref_list(op.get("tag"))] if t))
            self.c.context = {"key": op["key"], "op": op["op"], "ruling": op["ruling"]}
            self._op_key = op["key"]
            lost: list[str] = []  # "answer lost on try N: METHOD path", across every try of this op
            self._maybe = set()
            for attempt in range(1, self.retries + 1):
                if self.lock is not None:  # every try: a slow server can make one op outlast the lock
                    self.lock.refresh()
                self.actions, self.reasons, self.wrote, self._holding = [], [], False, None
                self._noop = False
                self._reread_found = False  # every try: one op's flag never labels the next op's lost answer
                self.c.unknown_write = []
                # a dry run's plan of this try: dropped on a retry, or the next try reads it as already done
                planned = (dict(self.c.pending), set(self.c.deleted)) if self.c.dry_run else None
                self._lost = bool(lost)  # an earlier try wrote and its answer never came: an op may find its own change
                try:
                    if not self._before_landed_merge(index, op):
                        getattr(self, op["op"])(op)
                    if not self._holding:
                        self.c.settle(op["key"])
                    res.status = "done" if self.wrote else "skip"
                    res.noop = res.status == "skip" and self._noop
                    if lost and self.wrote and not self._reread_found:  # the re-read did not find the change, so this try wrote it
                        self.actions += [f"{line}; the re-read did not find it, so this try wrote it"
                                         for line in lost]
                    elif lost:
                        # an earlier try's write landed and its answer did not: this try read the change back
                        res.status, res.answer_lost = "done", True
                        for verb, cls, _ in sorted(self._maybe):  # those writes landed: count each once
                            self.count(verb, cls)
                        self.actions += [f"{line}; the re-read shows the change in place" for line in lost]
                    break
                except Retryable as exc:
                    lost += [f"answer lost on try {attempt}: {w}" for w in self.c.unknown_write]
                    if planned is not None:
                        self.c.pending, self.c.deleted = Writes(planned[0]), planned[1]
                    if attempt == self.retries:
                        res.status = "error"
                        self.actions += [f"{line}; the server may hold that write" for line in lost]
                        self.actions.append(f"error: {exc} (gave up after {attempt} tries)")
                        break
                    self.c.log(event="retry", attempt=attempt, error=str(exc))
                    time.sleep(self.retry_wait)
                except Conflict as exc:
                    lost.extend(f"answer lost on try {attempt}: {write_path}" for write_path in self.c.unknown_write)
                    res.status = "conflict"
                    self.actions += [f"{line}; the server may hold that write" for line in lost]
                    self.actions.append(f"conflict: {exc}")
                    break
                except ApiError as exc:
                    lost.extend(f"answer lost on try {attempt}: {write_path}" for write_path in self.c.unknown_write)
                    res.status = "conflict" if isinstance(exc, Stale) and exc.status == 412 else "error"
                    self.actions += [f"{line}; the server may hold that write" for line in lost]
                    self.actions.append(f"{res.status}: {exc}")
                    break
                except Exception as exc:  # a bug or an input validate() let through: stop here, never a traceback
                    lost.extend(f"answer lost on try {attempt}: {write_path}" for write_path in self.c.unknown_write)
                    res.status = "error"
                    self.actions += [f"{line}; the server may hold that write" for line in lost]
                    self.actions.append(f"error: {type(exc).__name__}: {exc}")
                    break
            res.actions, res.reasons = self.actions, self.reasons
            results.append(res)
            if self.progress is not None:
                self.progress(index + 1, len(ops), res, bool(self._holding))
            if self._holding:  # logged when the held write is made
                self._held[self._holding]["results"].append(res)
                continue
            self.c.log(event="op", status=res.status, actions=res.actions)
            if res.status in ("conflict", "error"):
                if self.continue_on_conflict:
                    self._failed.add(op["key"])
                    continue
                break

    # -- held association writes ------------------------------------------

    def _touch(self, cls: str | None, handle: str | None) -> None:
        """Before anything reads, writes or merges a person with held associations, write them."""
        if self._flushing or not self._held or cls not in (None, "Person"):
            return
        handles = list(self._held) if handle is None else [handle] if handle in self._held else []
        failed = self.flush(handles)
        if failed:
            raise ApiError(failed)

    def flush(self, handles: list[str]) -> str | None:
        """One PUT per person for the associations held for it. Every held op gets its final status here;
        returns what went wrong, or None. Each try starts from a fresh read and adds only the associations
        the person still lacks, so a try whose answer was lost is not written twice."""
        context, self._flushing, failed = self.c.context, True, None
        unknown, self.c.unknown_write = self.c.unknown_write, []  # a held write's lost answer is not the op's
        try:
            for handle in handles:
                held = self._held.pop(handle)
                results = held["results"]
                self.c.context = {"op": "add_association", "keys": [r.key for r in results]}
                error, unanswered, status = None, False, "error"
                for attempt in range(1, self.retries + 1):
                    if self.lock is not None:
                        self.lock.refresh()
                    try:
                        person = self.c.get("Person", handle)
                        if person is None:
                            raise ApiError(f"Person {held['label']} is gone")
                        person.setdefault("_class", "Person")
                        refs = person.get("person_ref_list") or []
                        have = {(r.get("ref"), r.get("rel")) for r in refs}
                        missing = [n for n in held["new"] if (n["ref"], n["rel"]) not in have]
                        if missing:
                            person["person_ref_list"] = [*refs, *missing]
                            self.c.update(person)
                        self.c.settle(*(r.key for r in results))
                        if missing or unanswered:  # now, or in the try whose answer was lost
                            self.count("update", "Person")
                        self.c.log(event="held-write", person=held["label"], held=len(held["new"]), written=len(missing))
                        break
                    except Retryable as exc:
                        unanswered = unanswered or bool(self.c.unknown_write)
                        if attempt == self.retries:
                            error = f"{exc} (gave up after {attempt} tries)"
                            break
                        self.c.log(event="retry", attempt=attempt, error=str(exc))
                        time.sleep(self.retry_wait)
                    except ApiError as exc:
                        error = str(exc)
                        if isinstance(exc, Stale) and exc.status == 412:  # as in _run: someone else's change was kept
                            status = "conflict"
                        break
                for res in results:
                    if error is not None:
                        res.status = status
                        res.actions.append(f"{status}: the one write of the {len(results)} held associations of "
                                           f"Person {held['label']} failed: {error}")
                    self.c.context = {"key": res.key, "op": res.op, "ruling": res.ruling}
                    self.c.log(event="op", status=res.status, actions=res.actions)
                if error is not None and failed is None:
                    failed = f"the held associations of Person {held['label']} were not written: {error}"
        finally:
            self.c.context, self._flushing, self.c.unknown_write = context, False, unknown
        return failed

    def _existing(self, cls: str, op: dict) -> dict | None:
        """The object an earlier run made for this key, if any."""
        handle = stable_handle(op["key"])
        obj = self.c.get(cls, handle) if self.c.exists(cls, handle) else None
        if obj is not None:
            self.keymap[op["key"]] = handle
            self.actions.append(f"skip: {cls} {self.label(obj)} already made by key {op['key']!r}")
        return obj

    def _merged_away(self, cls: str, op: dict, reuses=None) -> bool:
        """A rerun of a list that makes an object and then merges it into another with a merge op: the object is
        gone and the winner carries the note that merge wrote (or, when a later merge took the winner away too, the
        object that holds the note now). The add has landed, so it skips, and so do the merge and every op between
        them that names key:<key>. `reuses(obj)` is the add's own rule for an object of the tree it would reuse
        (None for add_person, which never reuses one)."""
        _, merge = self._merge_of.get(f"key:{op['key']}", (0, None))
        if merge is None:
            return False
        # no merge note anywhere: the merge never ran, so the add makes the object. On a first run this reads only
        # the list of note handles, which the merge reads anyway, and not the winner. An add an earlier --apply of
        # this list logged as done still reads the winner: its note list may keep the handle of a note since deleted
        if not self.c.exists("Note", stable_handle(merge["key"] + "#merge")) and op["key"] not in self.landed:
            return False
        try:
            winner = self._merge_winner(cls, merge)
        except Conflict:  # the winner is not there either, and no one object holds the note: the add makes the object
            return False
        if stable_handle(merge["key"] + "#merge") not in (winner.get("note_list") or []):
            return False
        if self._loser_left(cls, merge, reuses):  # the run stopped between the note and the merge: reuse it again
            return False
        line = f"skip: {cls} key {op['key']!r} is already merged into {self.label(winner)} by {merge['key']!r}"
        self._merged_keys[op["key"]] = line
        self.actions.append(line)
        return True

    def _loser_left(self, cls: str, merge: dict, reuses) -> bool:
        """Whether the loser the merge note names by its Gramps ID is still in the tree. An add that reused an object
        found it by its fields, not by its key, so when a run stopped between writing the note and the merge, only
        that ID shows the object is still there. The object with that ID counts only when the add would reuse it:
        once the merge freed the ID, another object can have it, and that one is not the add's. An add that made its
        object (add_person always does) is found by its key when the merge did not run. A merge an earlier --apply of
        this list logged as done has landed, even when another object has the loser's ID now, and so has one whose
        note records another loser handle than that object's."""
        if reuses is None or merge["key"] in self.landed:
            return False
        note = self.c.get("Note", stable_handle(merge["key"] + "#merge")) or {}
        m = re.match(rf"Merged {cls} (\S+?)(?::)? ", (note.get("text") or {}).get("string") or "")
        handle = self.c.handle_for_gramps_id(cls, m[1]) if m is not None else None
        if handle is not None and _recorded_loser(note) not in (None, handle):  # another object, even if alike
            return False
        return handle is not None and reuses(self.c.get(cls, handle) or {})

    def _before_landed_merge(self, index: int, op: dict) -> bool:
        """An op between an add that _merged_away skipped and its merge, naming key:<key>: it ran before that merge
        landed, since a list runs in order, so it skips. It is never sent to the winner, which kept its own values."""
        for key, line in self._merged_keys.items():
            at, _ = self._merge_of[f"key:{key}"]
            if index < at and json.dumps(f"key:{key}", ensure_ascii=False) in json.dumps(op, ensure_ascii=False):
                self.actions.append(line + ", and this op ran before that merge")
                return True
        # A direct edit predating a removal has no value to check on the surviving object.
        # Limit this to the edited object: a mention in text or a secondary reference is not proof.
        if op["op"].startswith("update_"):
            field = op["op"][7:]
            if field == "child_ref":
                field = "family"
            cls, ref = DELETABLE[field], op[field]
        elif op["op"] in ("add_tag", "remove_tag"):
            cls, ref = _tag_target(op["target"])
        elif op["op"] in ("set_attribute", "set_external_id", "dedupe_list", "reorder_refs",
                          "add_alternate_name", "remove_alternate_name"):
            cls, ref = _parse_target(op["target"])  # dedupe_list also accepts nested targets
            if not isinstance(ref, str):
                return False
        else:
            return False
        at, merge = self._merge_of.get(ref, (-1, None))
        if (index < at and merge["op"] == "merge_" + cls.lower() and self._find(cls, ref) is None
                and self._merge_done(cls, merge)):
            self.actions.append(f"skip: this edit preceded merge {merge['key']!r}")
            return True
        at, delete = self._list_deletes.get((cls, ref), (-1, None))
        if index < at and (self.verify or delete["key"] in self.landed) and self._find(cls, ref) is None:
            self.actions.append(f"skip: this edit preceded delete {delete['key']!r}")
            return True
        return False

    def _reuse(self, cls: str, candidates: list[dict], matched: str, checks, fix) -> dict | None:
        """Of the objects that match the op on `matched`, the one where every other field the op sets is the same.

        `checks(obj)` gives (field, same, theirs, ours) for each field the op sets; `fix(field)` says what to do.
        None when there is no candidate. When every candidate differs it is a Conflict: reusing one would put this
        op's fact on an object that says something else (a firm fact on a weak citation)."""
        differing = None
        for obj in candidates:
            rows = checks(obj)
            diff = next((r for r in rows if not r[1]), None)
            if diff is None:
                fields = ", ".join([matched, *(r[0] for r in rows)])
                self.actions.append(f"reused {self.label(obj)} (same {fields})")
                return obj
            differing = differing or (obj, diff)
        if differing is None:
            return None
        obj, (f, _, theirs, ours) = differing
        raise Conflict(f"{cls} {self.label(obj)} has the same {matched} with {f} {theirs}; this op says {ours}: {fix(f)}")

    def _check_gramps_id(self, cls: str, op: dict) -> None:
        if op.get("gramps_id") and self.c.handle_for_gramps_id(cls, op["gramps_id"]):
            raise Conflict(f"Gramps ID {op['gramps_id']} is taken by another {cls}")

    # -- ops --------------------------------------------------------------

    @staticmethod
    def _name_key(first: str, surname: str) -> tuple[str, str]:
        # a hyphen, dot or apostrophe is no part of the name: "Quénla-Xelmo", "Quenla Xelmo" and "D'Orvex"/"D Orvex"
        return tuple(" ".join(re.sub(r"[^\w]+", " ", fold(t)).split()) for t in (first, surname))

    def namesakes(self) -> dict[tuple[str, str], list[str]]:
        """(first name, surname) -> Gramps IDs (or key:<key> for people this run made)."""
        if self._names is None:
            self._names = {}
            for row in self.c.list_all("Person", ["primary_name", "gramps_id"]):
                name = self._name_key(*_stored_name(row))
                self._names.setdefault(name, []).append(row.get("gramps_id") or row["handle"])
        return self._names

    def _compared(self, op) -> set[str]:
        """namesake_of as written, plus the Gramps ID of each key:<key> an earlier list already made."""
        refs = set(_ref_list(op.get("namesake_of") or []))
        for ref in [r for r in refs if r.startswith("key:")]:
            person = self.c.get("Person", self.keymap.get(ref[4:]) or stable_handle(ref[4:]))
            if person:
                refs.add(person.get("gramps_id") or person["handle"])
        return refs

    def add_person(self, op):
        existing = self._existing("Person", op)
        if existing is not None:
            if op["key"] not in self.landed:
                self._same_person(existing, op)
            return
        if self._merged_away("Person", op):
            return
        self._check_gramps_id("Person", op)
        name = self._name_key(op["first_name"], op["surname"])
        same = self.namesakes().get(name, [])
        if same and not op.get("allow_namesake"):
            raise Conflict(
                f"{_joined(op['first_name'], op['surname'])} already exists as {', '.join(same)}; "
                "use that ID, or set allow_namesake with namesake_reason and namesake_of if this is another person"
            )
        unchecked = [x for x in same if x not in self._compared(op)]
        if unchecked:
            raise Conflict(
                f"{_joined(op['first_name'], op['surname'])} also exists as {', '.join(unchecked)}, "
                "which namesake_of does not name; compare with them too"
            )
        if same:
            self.actions.append(f"namesake of {', '.join(same)}, kept apart: {op['namesake_reason']}")
        h = stable_handle(op["key"])
        self.create(
            {
                "_class": "Person",
                "handle": h,
                "gramps_id": op.get("gramps_id", ""),
                "gender": GENDER[op.get("gender", "U")],
                "primary_name": {
                    "_class": "Name",
                    "type": "Birth Name",
                    "first_name": op["first_name"],
                    "surname_list": [
                        {"_class": "Surname", "surname": op["surname"], "primary": True}
                    ],
                },
            }
        )
        self.keymap[op["key"]] = h
        self._names.setdefault(name, []).append(op.get("gramps_id") or f"key:{op['key']}")

    def _same_person(self, person: dict, op: dict) -> None:
        """A key an earlier list made stands for that person only: a Conflict when the op names someone else.

        Compared: the folded first name and surname, and the gender and Gramps ID when the op gives them. A field an
        update_person of this same list sets on key:<key> is left out, since the list itself changes it."""
        first, surname = _stored_name(person)
        rows = [("first_name", fold(first) == fold(op["first_name"]), first, op["first_name"]),
                ("surname", fold(surname) == fold(op["surname"]), surname, op["surname"])]
        if "gender" in op:
            stored = next((g for g, v in GENDER.items() if v == person.get("gender")), person.get("gender"))
            rows.append(("gender", stored == op["gender"], stored, op["gender"]))
        if op.get("gramps_id"):
            rows.append(("gramps_id", person.get("gramps_id") == op["gramps_id"], person.get("gramps_id"), op["gramps_id"]))
        amended = self._amended.get(op["key"], set())
        diffs = [r for r in rows if not r[1] and r[0] not in amended]
        if diffs:
            said = "; ".join(f"{f} {theirs!r} in the tree, {ours!r} in this op" for f, _, theirs, ours in diffs)
            raise Conflict(f"key collision: {op['key']!r} already made Person {self.label(person)}, and it differs: {said}. "
                           "If it is the same person, corrected since, make this op match the tree or drop it "
                           f"(key:{op['key']} still finds the person); if it is another person, give it a new key")

    def update_person(self, op):
        person = self.obj("Person", op["person"])
        person.setdefault("_class", "Person")
        before = copy.deepcopy(person)
        self._expect(op, person)
        s = op["set"]
        if "gender" in s:
            person["gender"] = GENDER[s["gender"]]
        name = person["primary_name"]
        if "first_name" in s:
            name["first_name"] = s["first_name"]
        if "surname" in s:
            surnames = name.get("surname_list") or [{"_class": "Surname", "primary": True}]
            primary = next((x for x in surnames if x.get("primary")), surnames[0])
            primary["surname"] = s["surname"]
            name["surname_list"] = surnames
        for k, gramps in NAME_KEYS.items():
            if k in s and (name.get(gramps) or "") != s[k].strip():
                name[gramps] = s[k].strip()
        if ("first_name" in s or "surname" in s) and not any(x.strip() for x in _stored_name(person)):
            raise Conflict(f"Person {self.label(before)} would be left with no first name and no surname; keep one of them")
        self._private(person, s)
        self._save_or_skip("Person", before, person)

    def update_event(self, op):
        event = self.obj("Event", op["event"])
        event.setdefault("_class", "Event")
        before = copy.deepcopy(event)
        self._expect(op, event)
        s = op["set"]
        if "type" in s:
            event["type"] = s["type"]
        if "date" in s and date_key(event.get("date")) != date_key(parse_date(s["date"])):
            event["date"] = parse_date(s["date"])
        if "place" in s:
            event["place"] = self.resolve("Place", s["place"]) if s["place"] else ""
        if "description" in s:
            event["description"] = s["description"]
        self._private(event, s)
        self._save_or_skip("Event", before, event)

    def update_place(self, op):
        place = self.obj("Place", op["place"])
        place.setdefault("_class", "Place")
        before = copy.deepcopy(place)
        self._expect(op, place)
        s = op["set"]
        point = (str(s["lat"]), str(s["long"])) if "lat" in s else None
        if point and (place.get("lat") or "", place.get("long") or "") != point:  # a place with no point clears to a skip
            place["lat"], place["long"] = point
        if "enclosed_by" in s:
            parent = self.resolve("Place", s["enclosed_by"])
            # compared with the parent the place has now, by handle: a place already under that one parent and no
            # other is left as it is, with whatever its PlaceRef carries, so a rerun is a skip
            if [r.get("ref") for r in place.get("placeref_list") or []] != [parent]:
                self._refuse_place_loop(place, parent)
                place["placeref_list"] = [{"_class": "PlaceRef", "ref": parent}]
        if "name" in s:
            name = s["name"].strip()
            current = place.get("name") or {}
            # compared with the name the place has now: the same text is a skip; only the value changes, so the
            # PlaceName keeps its date and language
            if current.get("value") != name:
                self._refuse_place_namesake(place, name)
                place["name"] = {**current, "_class": "PlaceName", "value": name}
        self._private(place, s)
        self._save_or_skip("Place", before, place)

    def _refuse_place_namesake(self, place: dict, name: str) -> None:
        """A conflict when another place of the same type under the same parent already has that name, as add_place
        would match it: renaming would make a duplicate to merge, not a fix."""
        parent = next((r.get("ref") for r in place.get("placeref_list") or []), None)
        for row in self.c.list_all("Place", ["name", "place_type", "placeref_list", "gramps_id"]):
            if (row["handle"] != place["handle"]
                    and fold((row.get("name") or {}).get("value")) == fold(name)
                    and fold(str(row.get("place_type"))) == fold(str(place.get("place_type")))
                    and next((r.get("ref") for r in row.get("placeref_list") or []), None) == parent):
                raise Conflict(f"Place {row.get('gramps_id') or row['handle']} under the same parent is already "
                               f"called {(row.get('name') or {}).get('value')!r}; merge the two instead of renaming")

    def _refuse_place_loop(self, place: dict, parent: str) -> None:
        """A conflict when `parent` is the place itself or lies inside it, at any depth: the place would enclose
        itself. Walks every PlaceRef up from the new parent."""
        seen, todo = set(), [parent]
        while todo:
            h = todo.pop()
            if h == place["handle"]:
                p = self.c.get("Place", parent) or {}
                raise Conflict(f"Place {p.get('gramps_id') or parent} lies inside Place {self.label(place)}: "
                               "enclosing it there would make a loop")
            if h in seen:
                continue
            seen.add(h)
            todo += [r["ref"] for r in (self.c.get("Place", h) or {}).get("placeref_list") or [] if r.get("ref")]

    def add_event(self, op):
        target_cls = "Person" if op.get("person") else "Family"
        role = op.get("role") or ("Primary" if target_cls == "Person" else "Family")
        date = parse_date(op.get("date"))
        etype = op["type"]
        event = self._existing("Event", op)
        read: dict[str, dict] = {}

        def owner():  # read after the merge check: a rerun skips an event the list merged away, owner gone or not
            if "target" not in read:
                read["target"] = self.obj(target_cls, op.get("person") or op.get("family"))
                read["target"].setdefault("_class", target_cls)
            return read["target"]

        def same_date(ev):  # an event of the target this add reuses: the same type and date, and the target's own
            linked = any(r["ref"] == ev.get("handle") and _same_part(r.get("role"), role)
                         for r in owner().get("event_ref_list") or [])
            return linked and str(ev.get("type")).lower() == etype.lower() and date_key(ev.get("date")) == date_key(date)

        def reuses(ev):  # the whole rule _reuse applies: the type and date on the target, then the place and description
            if op.get("description") and (ev.get("description") or "").strip() != op["description"].strip():
                return False
            return same_date(ev) and (not op.get("place") or ev.get("place") == self.resolve("Place", op["place"]))

        if event is None and self._merged_away("Event", op, reuses):
            return
        target = owner()
        family = op.get("family") or ""
        reused = (family.startswith("key:") and target["handle"] != stable_handle(family[4:])
                  and not (target.get("father_handle") and target.get("mother_handle")))
        refs = target.get("event_ref_list") or []
        if event is None or (reused and etype.lower() == "marriage"):
            events = self.c.get_many("Event", [r["ref"] for r in refs]) if refs else []
            if reused and etype.lower() == "marriage":
                marriages = [ev for ev in events if str(ev.get("type")).lower() == "marriage"]
                matched = any(ev["handle"] == event["handle"] if event else same_date(ev) for ev in marriages)
                if marriages and not matched:
                    raise Conflict(f"Family {self.label(target)} was reused by one parent and already has a Marriage; "
                                   "identify the intended family explicitly before adding another")
        if event is None:
            roles = {r["ref"]: r.get("role") for r in refs}
            same = []
            for ev in events:
                if str(ev.get("type")).lower() != etype.lower():
                    continue
                if same_date(ev):
                    same.append(ev)
                    continue
                if etype in SINGLE_VITAL and role == "Primary" and roles.get(ev["handle"]) == "Primary":
                    raise Conflict(
                        f"{target_cls} {self.label(target)} already has a {etype} with another date "
                        f"(Event {self.label(ev)}); fix that event instead of adding a second one"
                    )
            place = self.resolve("Place", op["place"]) if op.get("place") and same else None

            def checks(ev):
                rows = []
                if op.get("place"):
                    p = self.c.get("Place", ev["place"]) if ev.get("place") and ev["place"] != place else None
                    shown = (p or {}).get("gramps_id") or ("none" if not ev.get("place") else op["place"])
                    rows.append(("place", ev.get("place") == place, shown, op["place"]))
                if op.get("description"):
                    theirs = (ev.get("description") or "").strip()
                    rows.append(("description", theirs == op["description"].strip(), repr(theirs), repr(op["description"])))
                return rows

            ev = self._reuse(
                "Event", same, f"type and date on {target_cls} {self.label(target)}", checks,
                lambda f: f"if it is that event, correct it with update_event; if it is another {etype}, give this op "
                          "its date so the two can be told apart")
            if ev is not None:
                self.keymap[op["key"]] = ev["handle"]
                return
            self._check_gramps_id("Event", op)
            h = stable_handle(op["key"])
            place = self.resolve("Place", op["place"]) if op.get("place") else ""
            self.create(
                {
                    "_class": "Event",
                    "handle": h,
                    "gramps_id": op.get("gramps_id", ""),
                    "type": etype,
                    "date": date,
                    "place": place,
                    "description": op.get("description", ""),
                }
            )
            self.keymap[op["key"]] = h
            event = {"handle": h}
        # link (also finishes a run that crashed between create and link)
        refs = target.get("event_ref_list") or []
        roles = [r.get("role") for r in refs if r["ref"] == event["handle"]]
        if any(_same_part(r, role) for r in roles):
            self.actions.append(f"skip: {target_cls} {self.label(target)} already links it")
            return
        if roles:  # as a witness, say: the event is there, and it is not the one this op means
            raise Conflict(f"{target_cls} {self.label(target)} already lists this {etype} in the role {roles[0]!r}, not "
                           f"{role!r}; unlink_event it first if that is wrong, or give this op another key")
        before = copy.deepcopy(target)
        target["event_ref_list"] = [*refs, {"_class": "EventRef", "ref": event["handle"], "role": role}]
        index_key = SINGLE_VITAL.get(etype)
        if target_cls == "Person" and index_key and role == "Primary" and target.get(index_key, -1) == -1:
            target[index_key] = len(refs)
        self.save(before, target)

    def link_event(self, op):
        """A person takes part in an event the tree already has, in a role (a witness of a marriage): the event
        reference on the person, nothing else. The event is never edited."""
        person = self.obj("Person", op["person"])
        event = self.obj("Event", op["event"])
        person.setdefault("_class", "Person")
        refs = person.get("event_ref_list") or []
        for r in refs:
            if r["ref"] == event["handle"]:
                if r.get("role") == op["role"]:
                    self.actions.append(f"skip: Person {self.label(person)} already has {event.get('gramps_id')} as {op['role']}")
                    return
                raise Conflict(f"{self.label(person)} already has {event.get('gramps_id')} in the role {r.get('role')!r}; "
                               "not changed")
        before = copy.deepcopy(person)
        person["event_ref_list"] = [*refs, {"_class": "EventRef", "ref": event["handle"], "role": op["role"]}]
        self.save(before, person)

    def set_vital_pointer(self, op):
        """Point a person's birth_ref_index or death_ref_index at an event the person already lists as Primary,
        for the person whose pointer reads -1 although the event is there. No event is added, moved or edited."""
        person = self.obj("Person", op["person"])
        event = self.obj("Event", op["event"])
        person.setdefault("_class", "Person")
        etype, key = ("Birth", "birth_ref_index") if op["vital"] == "birth" else ("Death", "death_ref_index")
        refs = person.get("event_ref_list") or []
        where = [n for n, r in enumerate(refs) if r.get("ref") == event["handle"]]
        who = f"Person {self.label(person)}"
        if str(event.get("type")) != etype:
            raise Conflict(f"{event.get('gramps_id')} is a {event.get('type')} event, not a {etype}")
        if not where:
            raise Conflict(f"{who} does not list {event.get('gramps_id')}: add it first, this op adds nothing")
        if len(where) > 1:
            raise Conflict(f"{who} lists {event.get('gramps_id')} {len(where)} times; dedupe it first")
        if refs[where[0]].get("role") != "Primary":
            raise Conflict(f"{who} is not the Primary of {event.get('gramps_id')}: a pointer goes only to a Primary event")
        if person.get(key) == where[0]:
            self.skip_noop(f"skip: {who} already points its {key} at {event.get('gramps_id')}")
            return
        before = copy.deepcopy(person)
        person[key] = where[0]
        self.actions.append(f"{key} of {who}: {before.get(key, -1)} -> {where[0]} ({event.get('gramps_id')})")
        self.save(before, person)

    def add_family(self, op):
        family = self._existing("Family", op)
        parents: dict = {}  # role -> handle, read once

        def parent_of(role):  # read after the merge check: a rerun skips a family the list merged away, parents or not
            if role not in parents:
                parents[role] = self.resolve("Person", op[role]) if op.get(role) else None
            return parents[role]

        def same_parents(fam):  # the family of the tree this add reuses
            return ((fam.get("father_handle") or None) == parent_of("father")
                    and (fam.get("mother_handle") or None) == parent_of("mother"))

        if family is None and self._merged_away("Family", op, same_parents):
            return
        father, mother = parent_of("father"), parent_of("mother")
        children = [self.resolve("Person", c) for c in op.get("children") or []]
        if family is None:
            parent = self.c.get("Person", father or mother)
            fams = self.c.get_many("Family", parent.get("family_list") or [])
            for fam in fams:
                if same_parents(fam):
                    family = fam
                    self.keymap[op["key"]] = fam["handle"]
                    self.actions.append(f"skip: these parents already have Family {self.label(fam)}")
                    break
        if family is None:
            self._check_gramps_id("Family", op)
            h = stable_handle(op["key"])
            self.create(
                {
                    "_class": "Family",
                    "handle": h,
                    "gramps_id": op.get("gramps_id", ""),
                    "father_handle": father,
                    "mother_handle": mother,
                    "type": op.get("type", "Unknown"),
                    "child_ref_list": [
                        {"_class": "ChildRef", "ref": c, "frel": "Birth", "mrel": "Birth"} for c in children
                    ],
                }
            )
            self.keymap[op["key"]] = h
            return
        for child in children:
            self._link_child(family["handle"], child, "Birth", "Birth")

    def _link_child(self, family_handle: str, child: str, frel: str, mrel: str):
        family = self.c.get("Family", family_handle)
        family.setdefault("_class", "Family")
        refs = family.get("child_ref_list") or []
        if any(r["ref"] == child for r in refs):
            self.actions.append(f"skip: Family {self.label(family)} already has that child")
            return
        before = copy.deepcopy(family)
        family["child_ref_list"] = [*refs, {"_class": "ChildRef", "ref": child, "frel": frel, "mrel": mrel}]
        self.save(before, family)

    def add_association(self, op):
        """A PersonRef from person to target with this relation; Gramps Web's DNA view reads relation "DNA".

        The write is held: every association the run adds to one person goes in a single PUT, made at the end
        of the run or as soon as anything else reads, writes or merges that person. A PUT rewrites the whole
        person, so one per association made a list of n associations cost n rewrites of a growing person.
        """
        target = self.resolve("Person", op["target"])
        handle = self.resolve("Person", op["person"])
        held = self._held.get(handle)
        person = held["person"] if held else self.c.get("Person", handle)
        refs = person.get("person_ref_list") or []
        if any(r.get("ref") == target and r.get("rel") == op["relation"] for r in refs):
            self.actions.append(f"skip: Person {self.label(person)} already has a {op['relation']} association with {op['target']}")
            return
        new = {"_class": "PersonRef", "ref": target, "rel": op["relation"], "citation_list": [], "note_list": [], "private": False}
        if held is None:
            held = self._held[handle] = {"person": person, "label": self.label(person), "new": [], "results": []}
        person["person_ref_list"] = [*refs, new]
        held["new"].append(new)
        self.actions.append(f"update Person {held['label']}: person_ref_list +{json.dumps([new], ensure_ascii=False)} "
                            "(one write with the other associations of this person)")
        self.reasons.append(f"missing: Person {held['label']} {op['relation']} association with {op['target']}")
        self.wrote = True
        self._holding = handle

    def repair_child_backlink(self, op):
        """Repair only a missing family-side child ref with an existing citation, in one Family PUT.

        This is not permission to infer parentage: the person must already list this parent family,
        and both relationship kinds must be explicit in the reviewed operation.
        """
        family = self.obj("Family", op["family"])
        person = self.obj("Person", op["child"])
        fam, child = family["handle"], person["handle"]
        mech = None if op.get("citation") else stable_handle(op["key"] + "#mechanical")
        citation = None if mech else self.resolve("Citation", op["citation"])
        if fam not in (person.get("parent_family_list") or []):
            raise Conflict("repair_child_backlink requires the person's existing parent-family link")
        refs = family.get("child_ref_list") or []
        existing = [r for r in refs if r.get("ref") == child]
        if existing:
            if (len(existing) == 1 and existing[0].get("frel") == op["frel"]
                    and existing[0].get("mrel") == op["mrel"]
                    and (citation in (existing[0].get("citation_list") or []) if citation
                         else mech in (existing[0].get("note_list") or []))):
                self.skip_noop("skip: family-side link and its " + ("citation" if citation else "mechanical note") + " already present")
                return
            raise Conflict("family-side child ref already exists with different relations or citation; review it")
        family.setdefault("_class", "Family")
        before = copy.deepcopy(family)
        if mech:
            text = f"{MECHANICAL} {op['mechanical_reason'].strip()}"
            if self.c.exists("Note", mech):  # a previous attempt may have stopped just before the Family PUT
                saved = self.c.get("Note", mech) or {}
                if (saved.get("text") or {}).get("string") != text:
                    raise Conflict("mechanical note already exists with a different reason")
            else:
                self.create({"_class": "Note", "handle": mech, "gramps_id": "", "type": "Research", "format": 0,
                             "text": {"_class": "StyledText", "string": text, "tags": []}})
        family["child_ref_list"] = [*refs, {"_class": "ChildRef", "ref": child,
            "frel": op["frel"], "mrel": op["mrel"], "citation_list": [citation] if citation else [],
            "note_list": [mech] if mech else [], "private": False}]
        # The API may remove the person's older reciprocal link when reverting this Family PUT.
        # Record the side effect obligation, not a synthetic Person PUT that never happened.
        old_context = self.c.context
        self.c.context = {**old_context, "preserve_parent_link": {"child": child, "family": fam}}
        try:
            self.save(before, family)
        finally:
            self.c.context = old_context

    def estimated_date(self, op):
        """Give a deceased person's empty birth or death a year that a rule estimated, marked as an estimate.

        The date is `about`, `before` or `after` a year, quality estimated, never a month or a day. A note on the
        event says the rule and the events it came from, and nothing is cited: an estimate is not an act. A vital
        event that already has any date is left alone. Without a vital event the op makes one and links it.
        """
        etype = "Birth" if op["vital"] == "birth" else "Death"
        index_key = SINGLE_VITAL[etype]
        person = self.obj("Person", op["person"])
        person.setdefault("_class", "Person")
        if person.get("private"):
            raise Conflict(f"Person {self.label(person)} is private: no estimated date is written for it")
        refs = person.get("event_ref_list") or []
        # These reads can become the body of a PUT. Keep the full preimage for the pre-write check.
        events = [self.c.get("Event", r["ref"]) for r in refs]
        if any(ev is None for ev in events):
            raise Conflict("a listed event is missing, repair the reference before estimating a date")
        roles = {r["ref"]: r.get("role") for r in refs}
        kinds = {str(ev.get("type")).lower() for ev in events if roles.get(ev["handle"]) == "Primary"}
        if op["year"] > 1900 and not kinds & {"death", "burial", "cremation"}:
            raise Conflict(f"Person {self.label(person)} has no death, burial or cremation and the year is after 1900: "
                           "a person who may be living gets no estimate")
        own = [ev for ev in events if str(ev.get("type")).lower() == etype.lower()
               and roles.get(ev["handle"]) == "Primary"]
        if any(_event_fact(ev, "date") for ev in own):
            self.skip_noop(f"skip: Person {self.label(person)} already has a {etype} date; it is never overwritten")
            return
        if len(own) > 1:
            raise Conflict(f"Person {self.label(person)} has {len(own)} Primary {etype} events with no date: review them")
        date = parse_date(f"est {op['way']} {op['year']}")
        text = f"{ESTIMATED_MARK} regla {op['rule'].strip()}, eventos {op['events'].strip()}"
        note = stable_handle(op["key"] + "#estimated")
        note_obj = {"_class": "Note", "handle": note, "gramps_id": "", "type": "Research", "format": 0,
                    "text": {"_class": "StyledText", "string": text, "tags": []}}
        # a try that made the note and stopped before the event: a corrected op under the same key must not
        # reuse that note, which names the old rule and events
        if self.c.exists("Note", note) and ((self.c.get("Note", note) or {}).get("text") or {}).get("string") != text:
            raise Conflict("the key already names an estimate note with another rule or events; give this "
                           "estimate its own key")
        if own:
            event = own[0]
            event.setdefault("_class", "Event")
            before = copy.deepcopy(event)
            if not self.c.exists("Note", note):
                self.create(note_obj)
            event["date"] = date
            if note not in (event.get("note_list") or []):
                event["note_list"] = [*(event.get("note_list") or []), note]
            self.save(before, event)
            return
        handle = stable_handle(op["key"])
        if self.c.exists("Event", handle):
            saved = self.c.get("Event", handle) or {}
            if (saved.get("type") != etype or date_key(saved.get("date")) != date_key(date)
                    or note not in (saved.get("note_list") or []) or not self.c.exists("Note", note)):
                raise Conflict("the key already names a different event, review the estimate")
        else:
            if not self.c.exists("Note", note):
                self.create(note_obj)
            self.create({"_class": "Event", "handle": handle, "gramps_id": "", "type": etype, "date": date,
                         "place": "", "description": "", "note_list": [note]})
        before = copy.deepcopy(person)
        person["event_ref_list"] = [*refs, {"_class": "EventRef", "ref": handle, "role": "Primary"}]
        if person.get(index_key, -1) == -1:
            person[index_key] = len(refs)
        self.save(before, person)

    def link_child(self, op):
        family = self.resolve("Family", op["family"])
        child = self.resolve("Person", op["child"])
        self._link_child(family, child, op.get("frel", "Birth"), op.get("mrel", "Birth"))
        if op.get("probable"):
            # the mark lives on the link itself: a Research note "[probable] <reason>" on the child_ref
            self.add_note(
                {
                    "key": op["key"] + "#probable",
                    "type": "Research",
                    "text": f"{PROBABLE} {op['probable_reason'].strip()}",
                    "attach": [{"child_ref": {"family": op["family"], "child": op["child"]}}],
                },
                marker=PROBABLE,
            )

    def unlink_child(self, op):
        """Take a child out of a family: the ChildRef off the family, then the family off the child's parent
        families, then the reason on the child as a Research note "[unlinked from Family F] <reason>". Nobody is
        deleted, the family neither. A mark on the link ([probable], [confirmed], [wrong link]) that nothing else
        holds goes with it; any other note or citation on the link is a conflict, or with drop_link_sources an
        orphan. The family goes first, so --revert, newest write first, restores the child after its family."""
        family = self.obj("Family", op["family"])
        family.setdefault("_class", "Family")
        child = self.obj("Person", op["child"])
        fam, kid = family["handle"], child["handle"]
        flabel, clabel = self.label(family), self.label(child)
        entry = next((r for r in family.get("child_ref_list") or [] if r.get("ref") == kid), None)
        listed = fam in (child.get("parent_family_list") or [])
        retry = op["key"] in self._unlink_notes  # an earlier try of this op wrote, and its answer was lost
        if entry is None and not listed and not retry:
            self._absent(op, f"Person {clabel} is not a child of Family {flabel}")
            return
        drop, other = [], []  # every check before the first write: a conflict leaves the server as it was
        if entry is not None:
            rest = json.dumps({**{k: v for k, v in family.items() if not k.startswith("_")},  # not _read: a copy
                               "child_ref_list": [r for r in family["child_ref_list"] if r is not entry]})
            notes = {n["handle"]: n for n in self.c.get_many("Note", entry.get("note_list") or [])}
            for h in entry.get("note_list") or []:
                n = notes.get(h)
                text = ((n or {}).get("text") or {}).get("string") or ""
                if n and text.startswith(LINK_MARKS) and h not in rest and self._referrers("Note", h) == {("family", fam)}:  # empty: the server named no holder
                    drop.append(n)
                else:
                    other.append(f"Note {self.label(n) if n else h}")
            cits = {c["handle"]: c for c in self.c.get_many("Citation", entry.get("citation_list") or [])}
            other += [f"Citation {self.label(cits[h]) if h in cits else h}" for h in entry.get("citation_list") or []]
        if other and not op.get("drop_link_sources"):
            raise Conflict(f"the link of Person {clabel} to Family {flabel} carries {', '.join(other)}, which would be "
                           "lost with it; move them first, or set drop_link_sources: true to detach them (they stay in "
                           "the tree as orphans gwt-check lists)")
        marks = self._unlink_notes.setdefault(op["key"], [])
        marks += [n["handle"] for n in drop if n["handle"] not in marks]
        if entry is not None:
            before = copy.deepcopy(family)
            family["child_ref_list"] = [r for r in family["child_ref_list"] if r is not entry]
            self.save(before, family)
            if other:
                self.actions.append(f"detached from the link, left in the tree: {', '.join(other)}")
            if not listed and not retry:
                self.actions.append(f"the tree was inconsistent: Person {clabel} did not list Family {flabel} as a "
                                    "parent family; fixed the family's side only")
        self.add_note({"key": op["key"] + "#unlinked", "type": "Research",
                       "text": f"[unlinked from Family {flabel}] {op['reason'].strip()}",
                       "attach": [{"person": op["child"]}]})
        child = self.c.get("Person", kid)  # again: the note went on it, and the family write may have changed it
        child.setdefault("_class", "Person")
        if fam in (child.get("parent_family_list") or []):
            before = copy.deepcopy(child)
            child["parent_family_list"] = [h for h in child["parent_family_list"] if h != fam]
            self.save(before, child)
            if entry is None and not retry:
                self.actions.append(f"the tree was inconsistent: Family {flabel} did not list Person {clabel} as a "
                                    "child; fixed the person's side only")
        elif listed:
            self.actions.append(f"Person {clabel} no longer lists Family {flabel}: the server took it off with the family")
        for h in marks:
            self._drop_mark(h)
        del self._unlink_notes[op["key"]]
        if entry is not None and not (family.get("father_handle") or family.get("mother_handle")
                                      or family.get("child_ref_list")):
            self.actions.append(f"warning: Family {flabel} now has no father, no mother and no children; it is not "
                                "deleted")

    def unlink_spouse(self, op):
        """Take a spouse out of a family: the father or mother handle off the family, then the family off the
        person's own families, then the reason on the person as a Research note "[unlinked as spouse from Family F]
        <reason>". Nobody is deleted, the family neither, and the children stay. A family that lists events
        (a marriage describes this very couple) is a conflict: unlink_event or move_event them first. The family
        goes first, so --revert, newest write first, restores the spouse after its family."""
        family = self.obj("Family", op["family"])
        family.setdefault("_class", "Family")
        person = self.obj("Person", op["spouse"])
        fam, who = family["handle"], person["handle"]
        flabel, plabel = self.label(family), self.label(person)
        role = next((r for r in ("father", "mother") if family.get(r + "_handle") == who), None)
        listed = fam in (person.get("family_list") or [])
        retry = op["key"] in self._spouse_unlinks  # an earlier try removed the link, and its answer was lost
        cut = self.c.spouse_cuts.get(op["key"])
        if cut and cut != (fam, who):
            raise Conflict("the earlier spouse unlink named different objects; check the IDs")
        retry = retry or cut or (self.verify and op.get("expect") != "absent")
        if role is None and not listed and not retry:
            self._absent(op, f"Person {plabel} is not a spouse of Family {flabel}")
            return
        events = family.get("event_ref_list") if role is not None or listed else []
        if events:
            names = [self.label(e) if e else r["ref"] for r in events for e in [self.c.get("Event", r["ref"])]]
            raise Conflict(f"Family {flabel} lists {', '.join(names)}, which describe this couple; "
                           "unlink_event or move_event them first")
        note_key = op["key"] + "#unlinked"
        text = f"[unlinked as spouse from Family {flabel}] {op['reason'].strip()}"
        handle = stable_handle(note_key)
        if self.c.exists("Note", handle):
            note = self.c.get("Note", handle) or {}
            if (note.get("text") or {}).get("string") != text:
                raise Conflict(f"the reason note for unlinking Person {plabel} from Family {flabel} differs")
        self._spouse_unlinks.add(op["key"])  # before the first write: the reason note is owed from here on
        if role is not None:
            before = copy.deepcopy(family)
            family[role + "_handle"] = None
            self.save(before, family)
            if not listed:
                self.actions.append(f"the tree was inconsistent: Person {plabel} did not list Family {flabel}; "
                                    "fixed the family's side only")
        self.add_note({"key": note_key, "type": "Research", "text": text,
                       "attach": [{"person": op["spouse"]}]})
        person = self.c.get("Person", who)  # again: the note went on it
        person.setdefault("_class", "Person")
        if fam in (person.get("family_list") or []):
            before = copy.deepcopy(person)
            person["family_list"] = [h for h in person["family_list"] if h != fam]
            self.save(before, person)
            if role is None:
                self.actions.append(f"the tree was inconsistent: Family {flabel} did not name Person {plabel} as a "
                                    "parent; fixed the person's side only")
        self._spouse_unlinks.discard(op["key"])
        if role is not None and not (family.get("father_handle") or family.get("mother_handle")
                                     or family.get("child_ref_list")):
            self.actions.append(f"warning: Family {flabel} now has no father, no mother and no children; it is not "
                                "deleted")

    def _live_before_delete(self, cls: str, obj: dict) -> dict | None:
        """The object as the server has it right before the run deletes it, with its backlinks, or None when it is
        gone. The plan may have read it from a snapshot: an edit made since then would go with the object, and the
        log would keep the old text, so that is a Conflict. After a live read the op starts over from the edit, but not
        once a DELETE was sent: what the first try meant to delete is what any later try may delete."""
        live = self.c.get_live(cls, obj["handle"], backlinks=True)
        if live is None:
            return None
        key, state = (cls, obj["handle"]), self.c.tried_state(cls, live)
        if key in self.c.doomed and state not in self.c.doomed[key][0]:  # a lost DELETE is sent again for the same object only
            self.c._no_retry(f"/{NAMESPACE[cls]}/{obj['handle']}", "someone changed the object after an earlier try to delete it")
            self.c.diverged.add(key)
            raise Conflict(f"{cls} {self.label(live)}: someone changed it after an earlier try to delete it; their change "
                           "was kept and it was not deleted, look at it before you run the list again")
        if self.c._update_state(live) != self.c._update_state(json.loads(obj["_read"])):
            if "_snap" in obj:
                raise Conflict(f"{cls} {self.label(live)} changed since the snapshot, nothing was deleted; "
                               "look at it and take a new snapshot")
            raise Retryable(f"delete {cls} {obj['handle']}: changed since read")
        live.setdefault("_class", cls)
        self.c.checked[key] = state
        return live

    def _referrers(self, cls: str, handle: str, live: dict | None = None) -> set[tuple[str, str]]:
        """(lower-case class, handle) of every object that holds this one: the server's backlinks (`live` is the
        object just read with them), or on an offline snapshot a search of the snapshot and this run's planned writes."""
        if not self.c.offline:
            links = (live or self.c.get_live(cls, handle, backlinks=True) or {}).get("backlinks") or {}
            return {(k, h) for k, hs in links.items() for h in hs or []}
        if self._refs is None:  # once per run: a handle, not a substring of one, and no scan of the tree per call
            snap = self.c.snapshot or {}
            known = {h for rows in snap.values() for h in rows}
            self._refs = {}
            for c, rows in snap.items():
                for h, o in rows.items():
                    for s in set(_QUOTED.findall(json.dumps(o))) & known:
                        self._refs.setdefault(s, []).append((c, h))
        quoted = json.dumps(handle)
        found = {k for k in self._refs.get(handle, []) if k not in self.c.pending}
        found |= {k for k, o in self.c.pending.items() if quoted in json.dumps(o)}
        return {(c.lower(), h) for c, h in found if h != handle and (c, h) not in self.c.deleted}

    def _drop_mark(self, handle: str) -> None:
        """Delete a link mark unlink_child took off its link, unless something has taken it up since."""
        if not self.c.exists("Note", handle):
            return
        note = self.c.get("Note", handle)
        kept = None
        if not self.c.dry_run:  # a dry run's family write is only planned, so the server still names the family
            live = self._live_before_delete("Note", note)
            if live is None:
                return
            kept = _stored(live)
            held = self._referrers("Note", handle, live)
            if held:
                self.actions.append(f"kept Note {self.label(note)}: still held by "
                                    + ", ".join(f"{c} {h}" for c, h in sorted(held)))
                return
        self.actions.append(f"delete Note {self.label(note)}: {((note.get('text') or {}).get('string') or '')!r}")
        self.reasons.append(f"missing: delete Note {self.label(note)}")
        self.tallied([("delete", "Note", handle)], lambda: self.c.remove("Note", handle, record=kept))
        self.wrote = True

    def update_note(self, op):
        """Correct a note the tree has. A new text needs `expect`, the text it has now: a note someone changed
        since you read it is a Conflict, never overwritten. The old text stays in the log line."""
        self._update_note(self.obj("Note", op["note"]), op["set"], op.get("expect"))

    def _update_note(self, note: dict, s: dict, expect: str | None) -> None:
        note.setdefault("_class", "Note")
        before = copy.deepcopy(note)
        text = (note.get("text") or {}).get("string") or ""
        if "text" in s and text != s["text"]:
            if text != expect:
                raise Conflict(f"Note {self.label(note)} no longer reads as expected (it reads {text[:80]!r}...); read it again")
            note["text"] = {**(note.get("text") or {"_class": "StyledText"}), "string": s["text"], "tags": []}
        if "type" in s:
            note["type"] = s["type"]
        self._private(note, s)
        self._save_or_skip("Note", before, note)

    def update_citation(self, op):
        cit = self.obj("Citation", op["citation"])
        cit.setdefault("_class", "Citation")
        before = copy.deepcopy(cit)
        s = op["set"]
        if "page" in s and (cit.get("page") or "").strip() != s["page"].strip():
            if (cit.get("page") or "").strip() != op["expect"].strip():
                raise Conflict(f"Citation {self.label(cit)} no longer has the page {op['expect']!r} (it has {cit.get('page')!r})")
            cit["page"] = s["page"].strip()
        if "confidence" in s:
            cit["confidence"] = int(s["confidence"])
        if "date" in s and date_key(cit.get("date")) != date_key(parse_date(s["date"])):
            cit["date"] = parse_date(s["date"])
        if "source" in s:  # moves the citation, page and all, to another source
            new = self.resolve("Source", s["source"])
            if cit.get("source_handle") != new:
                if cit.get("source_handle") != self.resolve("Source", op["expect_source"]):
                    now = self.c.get("Source", cit.get("source_handle") or "") or {}
                    raise Conflict(f"Citation {self.label(cit)} is no longer on Source {op['expect_source']} (it is on "
                                   f"{now.get('gramps_id') or cit.get('source_handle')}); read it again")
                cit["source_handle"] = new
        self._private(cit, s)
        self._save_or_skip("Citation", before, cit)

    def update_source(self, op):
        """Correct a source's title. `expect` is the title it has now: a source renamed since you read it is a
        Conflict, never overwritten, and so is a title another source with the same author and publication info
        already has. Everything else on the source, its citations included, stays."""
        source = self.obj("Source", op["source"])
        source.setdefault("_class", "Source")
        before = copy.deepcopy(source)
        new, now = (op["set"].get("title") or "").strip(), (source.get("title") or "").strip()
        self._private(source, op["set"])
        if "title" in op["set"] and now != new:
            if now != op["expect"].strip():
                raise Conflict(f"Source {self.label(source)} no longer has the title {op['expect']!r} (it has {now!r})")
            # a source whose own update has no confirmed outcome may carry the title it was sent, though reads
            # (the cached list, even a fresh one) still show its old title
            maybe = [b for (c, h), b in self.c.unconfirmed.items() if c == "Source"]
            for row in [*self.c.list_all("Source", ["title", "author", "pubinfo", "gramps_id"]), *maybe]:
                if (row["handle"] != source["handle"] and (row.get("title") or "").strip() == new
                        and all((row.get(f) or "").strip() == (source.get(f) or "").strip() for f in ("author", "pubinfo"))):
                    raise Conflict(f"Source {row.get('gramps_id') or row['handle']} already has the title {new!r} with "
                                   "the same author and publication info; they may be one source")
            source["title"] = new
        self._save_or_skip("Source", before, source)

    def update_family(self, op):
        """Type, private, and a father or mother for a family that has none: a parent it already has is never
        replaced (merge the two people, or unlink), and a couple another family already has is a conflict."""
        family = self.obj("Family", op["family"])
        family.setdefault("_class", "Family")
        before = copy.deepcopy(family)
        self._expect(op, family)
        s = op["set"]
        if "type" in s:
            family["type"] = s["type"]
        for role in ("father", "mother"):
            if role not in s:
                continue
            person = self.resolve("Person", s[role])
            other = "mother" if role == "father" else "father"
            if person == family.get(f"{other}_handle") or person in {r.get("ref") for r in family.get("child_ref_list") or []}:
                raise Conflict(f"{s[role]} is already the {other} or a child of Family {self.label(family)}; not "
                               f"made its {role}")
            now = family.get(f"{role}_handle") or None
            if now not in (None, person):
                p = self.c.get("Person", now) or {}
                raise Conflict(f"Family {self.label(family)} already has a {role}, {p.get('gramps_id') or now}; merge "
                               "the two people with merge_person if they are one, a family is never given another parent")
            family[f"{role}_handle"] = person
        couple = (family.get("father_handle") or None, family.get("mother_handle") or None)
        if couple != (before.get("father_handle") or None, before.get("mother_handle") or None) and all(couple):
            for fam in self.c.get_many("Family", (self.c.get("Person", couple[0]) or {}).get("family_list") or []):
                if fam["handle"] != family["handle"] and (fam.get("father_handle"), fam.get("mother_handle")) == couple:
                    raise Conflict(f"Family {self.label(fam)} already has these parents; merge the two families with "
                                   "merge_family instead")
        self._private(family, s)
        self._save_or_skip("Family", before, family)

    def update_child_ref(self, op):
        """Change a parent link's relation (frel, mrel), and/or settle a [probable] link: its mark becomes
        "[confirmed] <reason> (was: <the old reason>)", so the history of the doubt stays on the link."""
        family, entry, label = self.holder("ChildRef", (op["family"], op["child"]))
        before = copy.deepcopy(family)
        for k, v in (op.get("set") or {}).items():
            entry[k] = v
        reason = (op.get("confirm_probable") or "").strip()
        marked = []
        if reason:  # every check before the first write: a conflict leaves the server as it was
            notes = self.c.get_many("Note", entry.get("note_list") or [])
            marked = [n for n in notes if ((n.get("text") or {}).get("string") or "").startswith(PROBABLE)]
            done = [n for n in notes if ((n.get("text") or {}).get("string") or "").startswith(CONFIRMED)]
            if not marked and not done:
                raise Conflict(f"{label} has no [probable] note to confirm")
            if len(marked) > 1:
                raise Conflict(f"{label} has more than one [probable] note")
            if marked and "expect" in op and marked[0]["text"]["string"] != op["expect"]:
                raise Conflict(f"the [probable] note of {label} no longer reads as expected "
                               f"(it reads {marked[0]['text']['string'][:80]!r}...)")
            if not marked:
                self.actions.append(f"skip: {label} is already confirmed (Note {self.label(done[0])})")
        if family != before:
            self.save(before, family)
        elif not marked:
            if not reason:
                self.skip_noop(f"skip: {label} already has those relations")
            return
        if marked:
            cur = marked[0]["text"]["string"]
            old = cur[len(PROBABLE):].strip()
            # by handle: a note made earlier in this list has no Gramps ID this run knows
            note = self.c.get("Note", marked[0]["handle"])
            self._update_note(note, {"text": f"{CONFIRMED} {reason} (was: {PROBABLE} {old})"}, cur)

    def detach(self, op):
        """Take a note, citation or media reference off a target. The object stays in the tree (an orphan
        that gwt-check lists), so nothing is lost and attach_existing can put it back."""
        ocls, oref, lst = _parse_object(op["object"])
        if (ocls, oref) in self._list_deletes and self._find(ocls, oref) is None:
            # detach, then delete: once the list has landed, the object is gone, so there is nothing to detach
            self._absent(op, f"{ocls} {oref} is gone (a delete op of this list takes it)")
            return
        handle = self.resolve(ocls, oref)
        cls, ref = _parse_target(op["target"])
        target, carrier, label = self.holder(cls, ref)
        items = carrier.get(lst) or []
        keep = [i for i in items if (i if isinstance(i, str) else i.get("ref")) != handle]
        if len(keep) == len(items):
            self._absent(op, f"{label} does not have {oref} in {lst}")
            return
        for i in items:
            if isinstance(i, dict) and i.get("ref") == handle and (i.get("rect") or any(i.get(o) for o in REF_OWN_LISTS)):
                raise Conflict(f"{label}: its reference to {oref} carries a region, notes, citations or attributes "
                               "that attach_existing cannot put back; not detached")
        before = copy.deepcopy(target)
        carrier[lst] = keep
        self.save(before, target)

    def fix_ref(self, op):
        """Take a dangling reference off a target: a handle in its note, citation or media list that no object has any
        more (the object was deleted while the reference stayed). It is the one place a bare handle is allowed, since
        there is no Gramps ID left to name. A handle whose object is still there is a conflict: that is a detach."""
        ocls, lst = _fix_ref_list(op["list"])
        handle = op["handle"].strip()
        if self.c.exists(ocls, handle):
            raise Conflict(f"{ocls} handle {handle} is not dangling, its object is in the tree: use detach")
        cls, ref = _parse_target(op["target"])
        target, carrier, label = self.holder(cls, ref)
        items = carrier.get(lst) or []
        keep = [i for i in items if (i if isinstance(i, str) else i.get("ref")) != handle]
        if len(keep) == len(items):
            self._absent(op, f"{label} does not have the handle {handle} in {lst}")
            return
        before = copy.deepcopy(target)
        carrier[lst] = keep
        self.actions.append(f"dropped the dangling {ocls.lower()} handle {handle} from {lst} of {label}")
        self.save(before, target)

    def add_place(self, op):
        name = op["name"].strip()

        def same_place(row, parent):  # the place of the tree this add reuses: the same name, type and parent place
            row_parent = next((r.get("ref") for r in row.get("placeref_list") or []), None)
            return (
                fold((row.get("name") or {}).get("value")) == fold(name)
                and fold(str(row.get("place_type"))) == fold(op["type"])
                and row_parent == parent
            )

        def parent_of():
            return self.resolve("Place", op["enclosed_by"]) if op.get("enclosed_by") else None

        if self._existing("Place", op) or self._merged_away("Place", op, lambda row: same_place(row, parent_of())):
            return
        parent = parent_of()
        for row in self.c.list_all("Place", ["name", "place_type", "placeref_list", "gramps_id"]):
            if same_place(row, parent):
                self.keymap[op["key"]] = row["handle"]
                self.actions.append(
                    f"skip: Place {row.get('gramps_id') or row['handle']} "
                    f"{(row.get('name') or {}).get('value')!r} ({row.get('place_type')}) matches {name!r}"
                )
                return
        self._check_gramps_id("Place", op)
        h = stable_handle(op["key"])
        obj = {
            "_class": "Place",
            "handle": h,
            "gramps_id": op.get("gramps_id", ""),
            "name": {"_class": "PlaceName", "value": name},
            "place_type": op["type"],
            "placeref_list": [{"_class": "PlaceRef", "ref": parent}] if parent else [],
        }
        if "lat" in op:
            obj["lat"], obj["long"] = str(op["lat"]), str(op["long"])
        self.create(obj)
        self.keymap[op["key"]] = h

    def add_source(self, op):
        title = op["title"].strip()

        def same_title(row):  # a source of the tree this add reuses, when its author and publication info agree
            return (row.get("title") or "").strip() == title

        def checks(row):
            return [(f, (row.get(f) or "").strip() == op[f].strip(), repr(row.get(f) or ""), repr(op[f]))
                    for f in ("author", "pubinfo") if op.get(f)]

        def reuses(row):  # the whole rule _reuse applies: the title, then every other field the op sets
            return same_title(row) and all(r[1] for r in checks(row))

        if self._existing("Source", op) or self._merged_away("Source", op, reuses):
            return
        rows = [r for r in self.c.list_all("Source", ["title", "author", "pubinfo", "gramps_id"]) if same_title(r)]

        found = self._reuse("Source", rows, "title", checks,
                            lambda f: f"if it is that source, set its {f} in Gramps and rerun; if it is another "
                                      "source, give it a title that tells them apart")
        if found is not None:
            self.keymap[op["key"]] = found["handle"]
            return
        self._check_gramps_id("Source", op)
        h = stable_handle(op["key"])
        obj = {"_class": "Source", "handle": h, "gramps_id": op.get("gramps_id", ""), "title": title}
        for f in ("author", "pubinfo", "abbrev"):
            if op.get(f):
                obj[f] = op[f]
        self.create(obj)
        self.keymap[op["key"]] = h

    @staticmethod
    def _repo_fields(obj: dict, f: dict) -> None:
        """Put url and address on a repository: a url already there is kept, the first address is completed."""
        if "url" in f and not any(u.get("path") == f["url"] for u in obj.get("urls") or []):
            obj["urls"] = [*(obj.get("urls") or []), {"_class": "Url", "path": f["url"], "type": "Web Link", "desc": ""}]
        if "address" in f:
            addrs = obj.get("address_list") or []
            if not addrs:
                addrs = [{"_class": "Address"}]
            addrs[0] = {**addrs[0], **f["address"]}
            obj["address_list"] = addrs

    def add_repository(self, op):
        name = op["name"].strip()

        def same_name(row):  # the repository of the tree this add reuses
            return fold(row.get("name") or "") == fold(name)

        if self._existing("Repository", op) or self._merged_away("Repository", op, same_name):
            return
        for row in self.c.list_all("Repository", ["name", "gramps_id"]):
            if same_name(row):
                self.keymap[op["key"]] = row["handle"]
                self.actions.append(f"skip: Repository {row.get('gramps_id') or row['handle']} has that name")
                return
        self._check_gramps_id("Repository", op)
        h = stable_handle(op["key"])
        obj = {"_class": "Repository", "handle": h, "gramps_id": op.get("gramps_id", ""), "name": name, "type": op["type"]}
        self._repo_fields(obj, op)
        self.create(obj)
        self.keymap[op["key"]] = h

    def update_repository(self, op):
        repo = self.obj("Repository", op["repository"])
        repo.setdefault("_class", "Repository")
        before = copy.deepcopy(repo)
        s = op["set"]
        if "name" in s:
            new = s["name"].strip()
            for row in self.c.list_all("Repository", ["name", "gramps_id"]):
                if row["handle"] != repo["handle"] and fold(row.get("name") or "") == fold(new):
                    raise Conflict(f"Repository {row.get('gramps_id') or row['handle']} already has the name {new!r}; "
                                   "merge them with merge_repository")
            repo["name"] = new
        if "type" in s:
            repo["type"] = s["type"]
        self._repo_fields(repo, s)
        self._private(repo, s)
        self._save_or_skip("Repository", before, repo)

    def link_repository(self, op):
        source = self.obj("Source", op["source"])
        repo = self.resolve("Repository", op["repository"])
        source.setdefault("_class", "Source")
        before = copy.deepcopy(source)
        refs = source.setdefault("reporef_list", [])
        wanted = {k: op[k] for k in ("call_number", "media_type") if k in op}
        for r in refs:
            if r.get("ref") == repo:
                r.update({k: v for k, v in wanted.items() if r.get(k) != v})
                if source == before:
                    self.actions.append(f"skip: Source {self.label(source)} already lists that repository")
                    return
                self.save(before, source)
                return
        refs.append({"_class": "RepoRef", "ref": repo, "call_number": "", **wanted})
        self.save(before, source)

    def unlink_repository(self, op):
        source = self.obj("Source", op["source"])
        repo = self.resolve("Repository", op["repository"])
        source.setdefault("_class", "Source")
        before = copy.deepcopy(source)
        source["reporef_list"] = [r for r in source.get("reporef_list") or [] if r.get("ref") != repo]
        if source == before:
            self.actions.append(f"skip: Source {self.label(source)} does not list that repository")
            return
        self.save(before, source)

    def merge_repository(self, op):
        """Sources move from the loser to the winner, then the loser goes. Only sources point at a repository, so
        there is no merge call to lean on: the references are moved here, one source at a time."""
        if self._merge_done("Repository", op):
            return
        winner, loser = self.obj("Repository", op["winner"]), self.obj("Repository", op["loser"])
        for o in (winner, loser):
            o.setdefault("_class", "Repository")
        if winner["handle"] == loser["handle"]:
            raise Conflict("winner and loser are the same repository")
        cites = [row["handle"] for row in self.c.list_all("Source", ["reporef_list", "gramps_id"])
                 if any(r.get("ref") == loser["handle"] for r in row.get("reporef_list") or [])]
        if not self.c.dry_run:  # the list may come from a snapshot: a source that cites the loser since then moves too
            live = self._live_before_delete("Repository", loser)
            if live is None:
                raise Conflict(f"Repository {self.label(loser)} was deleted since it was read; nothing was merged")
            late = sorted(h for c, h in self._referrers("Repository", loser["handle"], live)
                          if c == "source" and h not in cites)
            self.c.stale |= {("Source", h) for h in late}
            cites += late
        self._merge_note(op, "Repository", f"Repository {self.label(loser)} ({loser.get('name', '')})", loser["handle"])
        winner = self.obj("Repository", op["winner"])
        winner.setdefault("_class", "Repository")
        before = copy.deepcopy(winner)
        for u in loser.get("urls") or []:
            if not any(x.get("path") == u.get("path") for x in winner.get("urls") or []):
                winner["urls"] = [*(winner.get("urls") or []), u]
        for a in loser.get("address_list") or []:
            if a not in (winner.get("address_list") or []):
                winner["address_list"] = [*(winner.get("address_list") or []), a]
        for n in loser.get("note_list") or []:
            if n not in (winner.get("note_list") or []):
                winner["note_list"] = [*(winner.get("note_list") or []), n]
        if winner != before:
            self.save(before, winner)
        for handle in cites:
            src = self.c.get("Source", handle)
            src.setdefault("_class", "Source")
            b = copy.deepcopy(src)
            out = []
            for r in src.get("reporef_list") or []:
                if r.get("ref") != loser["handle"]:
                    out.append(r)
                    continue
                twin = next((x for x in src["reporef_list"] if x.get("ref") == winner["handle"]), None)
                if twin is None:
                    out.append({**r, "ref": winner["handle"]})
                else:  # the source already lists the winner: keep what the loser's entry knew that the winner's lacks
                    for k in ("call_number", "media_type"):
                        if r.get(k) and not twin.get(k):
                            twin[k] = r[k]
                    notes = twin.get("note_list") or []
                    twin["note_list"] = notes + [n for n in r.get("note_list") or [] if n not in notes]
            src["reporef_list"] = out
            self.save(b, src)
        gone = None  # the loser as it is deleted, for the log
        if not self.c.dry_run:
            live = self._live_before_delete("Repository", loser)
            gone = _stored(live) if live else None
            left = self._referrers("Repository", loser["handle"], live) if live else set()
            left -= {("note", self.merge_note_handle(op))}
            if left:  # someone cited it while its sources moved
                raise Conflict(f"Repository {self.label(loser)} is still referenced by "
                               + ", ".join(f"{c} {h}" for c, h in sorted(left)) + "; it was not deleted, run the list again")
        self.actions.append(f"delete Repository {self.label(loser)}")
        self.reasons.append(f"missing: merge Repository {self.label(loser)} into {self.label(winner)}")
        self.tallied([("delete", "Repository", loser["handle"])], lambda: self.c.remove("Repository", loser["handle"], record=gone))
        self.wrote = True

    def add_citation(self, op):
        page = op["page"].strip()
        cit = self._existing("Citation", op)
        read: dict[str, str] = {}

        def source_of():  # read after the merge check: a rerun skips a citation the list merged away, source or not
            if "source" not in read:
                read["source"] = self.resolve("Source", op["source"])
            return read["source"]

        def same_page(row):  # a citation of the tree this add reuses, when its confidence and date agree
            return row.get("source_handle") == source_of() and (row.get("page") or "").strip() == page

        def checks(row):
            out = []
            if "confidence" in op:
                theirs = row.get("confidence")
                theirs = 2 if theirs is None else theirs
                out.append(("confidence", theirs == op["confidence"], theirs, op["confidence"]))
            if op.get("date"):
                out.append(("date", date_key(row.get("date")) == date_key(parse_date(op["date"])),
                            _date_text(row.get("date")), op["date"]))
            return out

        def reuses(row):  # the whole rule _reuse applies: the source and page, then the confidence and date
            return same_page(row) and all(r[1] for r in checks(row))

        if cit is None and self._merged_away("Citation", op, reuses):
            return
        if op["key"] not in self.landed and cit is not None:
            self._same_citation(cit, op, source_of())
        source = source_of()
        handle = cit["handle"] if cit else None
        if handle is None:
            rows = self.c.citations_on_page(source, page, ["source_handle", "page", "confidence", "date", "gramps_id"])

            def fix(f):
                return (f"{'raise it' if f == 'confidence' else 'correct it'} with update_citation, or give this "
                        "role its own page")

            found = self._reuse("Citation", rows, "source and page", checks, fix)
            if found is not None:
                handle = found["handle"]
                self.keymap[op["key"]] = handle
        if handle is None:
            self._check_gramps_id("Citation", op)
            handle = stable_handle(op["key"])
            self.create(
                {
                    "_class": "Citation",
                    "handle": handle,
                    "gramps_id": op.get("gramps_id", ""),
                    "source_handle": source,
                    "page": page,
                    "confidence": int(op.get("confidence", 2)),
                    "date": parse_date(op.get("date")),
                }
            )
            self.keymap[op["key"]] = handle
        self.attach(op["attach"], "citation_list", handle)

    def _same_citation(self, cit: dict, op: dict, source: str) -> None:
        """A key an earlier list made stands for one source and page: a Conflict when the op names another, which would
        hang the first act's citation on the second. A source or page an update_citation of this same list sets on that
        citation fits too, since the list itself changes it."""
        sets = list(self._recited.get(f"key:{op['key']}", ()))
        cit_gid = cit.get("gramps_id") or ""
        if cit_gid:
            sets.extend(self._recited.get(cit_gid, ()))
        page, now = op["page"].strip(), (cit.get("page") or "").strip()
        cites = cit.get("source_handle") or ""
        diffs = []
        if cites != source and not any(self._may_be_source(s["source"], cites) for s in sets if "source" in s):
            shown = (self.c.get("Source", cites) or {}).get("gramps_id") or cites
            diffs.append(f"source {shown!r} in the tree, {op['source']!r} in this op")
        if now != page and now not in [s["page"].strip() for s in sets if "page" in s]:
            diffs.append(f"page {now!r} in the tree, {page!r} in this op")
        if not diffs:
            return
        raise Conflict(f"key collision: {op['key']!r} already made Citation {self.label(cit)}, and it differs: "
                       f"{'; '.join(diffs)}. If it is the same citation, corrected since, make this op match the tree; "
                       "if it is another one, give it a new key")

    def _may_be_source(self, ref: str, handle: str) -> bool:
        """Whether `ref`, the source an update_citation further down sets, is `handle`, or names no source at this
        point: an op further down can still find it, and a merge of the list can have taken it away."""
        if ref.startswith("key:"):
            found = self.keymap.get(ref[4:]) or stable_handle(ref[4:])
        else:
            found = self.c.handle_for_gramps_id("Source", ref)
            self._read_merges_won_by("Source", ref)
            self._read_merges_lost_by("Source", ref, found)
            holder = self._gone.get(("Source", ref))
            if holder is not None:
                return holder["handle"] == handle
            if found is None:
                merged = self._merged_into("Source", ref)
                return merged == handle if merged is not None else True
        return found == handle or not self.c.exists("Source", found)

    def add_media(self, op):
        data = Path(op["file"]).read_bytes()
        checksum = hashlib.md5(data).hexdigest()
        mime = op.get("mime") or mimetypes.guess_type(op["file"])[0]
        if not mime:
            raise Conflict(f"cannot tell the MIME type of {op['file']}; set mime")
        if mime.startswith(NOT_A_DOCUMENT) and not op.get("force"):
            raise Conflict(f"{op['file']} is {mime}, not a scan or a photo: a transcript goes in add_transcription, a "
                           "web page or a mail is read and cited, not stored; set force: true if it is meant")
        media = self._existing("Media", op)
        handle = media["handle"] if media else None
        if media is not None and media.get("checksum") != checksum:
            raise Conflict(f"Media {self.label(media)} made by this key holds another file")
        if handle is None:
            for row in self.c.list_all("Media", ["checksum", "gramps_id", "path"]):
                if row.get("checksum") == checksum:
                    handle = row["handle"]
                    self.keymap[op["key"]] = handle
                    self.actions.append(
                        f"skip: Media {row.get('gramps_id') or handle} has the same checksum ({row.get('path')})"
                    )
                    break
            else:
                self._check_gramps_id("Media", op)
                handle = stable_handle(op["key"])
                self.create(
                    {
                        "_class": "Media",
                        "handle": handle,
                        "gramps_id": op.get("gramps_id", ""),
                        "path": op["path"],
                        "checksum": checksum,
                        "mime": mime,
                        "desc": op.get("desc", ""),
                    }
                )
                self.keymap[op["key"]] = handle
                media = {"handle": handle}
        if media is not None:
            # ours: make sure the file is stored, also after a crash right after create
            outcome = self.c.upload_missing_file(handle, data, mime)
            self.actions.append(f"file: {outcome}")
            if outcome == "uploaded":
                self.wrote = True
        self.attach(op["attach"], "media_list", handle, op.get("rect"))

    def add_note(self, op, marker: str | None = None):
        """A note on each target; with `marker`, any note on a target that starts with it counts as this one."""
        text = op["text"]
        note = self._existing("Note", op)
        handle = note["handle"] if note else None
        if handle is None:
            for spec in op["attach"]:
                cls, ref = _parse_target(spec)
                _, carrier, label = self.holder(cls, ref)
                notes = self.c.get_many("Note", carrier.get("note_list") or [])
                for n in notes:
                    found = (n.get("text") or {}).get("string") or ""
                    if marker and found.startswith(marker):  # the mark itself, whatever its reason says
                        handle = n["handle"]
                        self.keymap[op["key"]] = handle
                        self.actions.append(f"skip: {label} already has that mark as Note {self.label(n)}")
                        break
                if handle:
                    break
                same = [n for n in notes if ((n.get("text") or {}).get("string") or "") == text]
                found = self._reuse(
                    "Note", same, f"text on {label}",
                    lambda n: [("type", str(n.get("type")).lower() == op["type"].lower(), n.get("type"), op["type"])]
                    if op.get("type") else [],
                    lambda f: "if it is that note, correct it with update_note; if not, give this one its own text")
                if found is not None:
                    handle = found["handle"]
                    self.keymap[op["key"]] = handle
                    break
        if handle is None:
            self._check_gramps_id("Note", op)
            handle = stable_handle(op["key"])
            self.create(
                {
                    "_class": "Note",
                    "handle": handle,
                    "gramps_id": op.get("gramps_id", ""),
                    "type": op.get("type", "General"),
                    "format": 0,
                    "text": {"_class": "StyledText", "string": text, "tags": []},
                }
            )
            self.keymap[op["key"]] = handle
        self.attach(op["attach"], "note_list", handle)

    def add_transcription(self, op):
        """A transcript as a Transcript note, never as media; the margin reading is part of the text.

        `margin_reading` is required: what the margins of the page say (annotations, later notes,
        corrections), or the word "none" once you have looked. A transcript made without looking at the
        margin is how a legitimate-looking entry ends up with the wrong person.
        """
        reading = str(op["margin_reading"]).strip()
        text = f"{op['text'].rstrip()}\n\nMargin reading: {reading}"
        self.add_note(
            {"op": "add_note", "key": op["key"], "ruling": op["ruling"], "type": "Transcript",
             "text": text, "attach": op["attach"], "gramps_id": op.get("gramps_id", "")}
        )

    def attach_existing(self, op):
        """Link a citation, media object or note the tree already has to more targets.

        For what an import left with no reference at all (orphans) and for a document that belongs
        to a second person: add_citation, add_media and add_note only make new objects.
        """
        cls, ref, lst = _parse_object(op["object"])
        handle = self.resolve(cls, ref)
        # every check before the first write; a link this list made on an earlier --apply of it is no surprise
        if op.get("expect") == "absent" and not (self.verify or self._lost or op["key"] in self.landed):
            for spec in op["attach"]:
                _, carrier, label = self.holder(*_parse_target(spec))
                if self._has(carrier.get(lst) or [], handle, op.get("rect")):
                    raise Conflict(f"{label} already has {ref} in {lst}, and expect: \"absent\" says it has not: "
                                   "check the IDs")
        self.attach(op["attach"], lst, handle, op.get("rect"))

    def add_tag(self, op):
        """Put a tag (made if the tree has none) on an object the tree already has: a research mark such as
        `Hypothesis`. Nothing else on the object changes."""
        cls, ref = _tag_target(op["target"])
        target = self.obj(cls, ref)
        target.setdefault("_class", cls)
        handle = self.tag_handle(op["name"].strip())
        if handle in (target.get("tag_list") or []):
            self.skip_noop(f"skip: {cls} {self.label(target)} already has the tag {op['name'].strip()!r}")
            return
        before = copy.deepcopy(target)
        target["tag_list"] = [*(target.get("tag_list") or []), handle]
        self.save(before, target)

    def remove_tag(self, op):
        """Take one tag off an object the tree already has: a weak mark once the fact is proven. The tag itself
        stays in the tree, and so does everything else on the object. A name the tree has no tag for is a conflict
        (a typo would otherwise pass as a skip); so is an object without the tag, unless expect: absent."""
        cls, ref = _tag_target(op["target"])
        target = self.obj(cls, ref)
        target.setdefault("_class", cls)
        name = op["name"].strip()
        handles = {t["handle"] for t in self.c.list_all("Tag", ["name"]) if t.get("name") == name}
        if not handles:
            raise Conflict(f"the tree has no tag {name!r}; check the name")
        for h in handles:
            self.c.get("Tag", h)  # read, so a snapshot apply checks it was not renamed since
        tags = target.get("tag_list") or []
        keep = [h for h in tags if h not in handles]
        if len(keep) == len(tags):
            self._absent(op, f"{cls} {self.label(target)} does not have the tag {name!r}")
            return
        before = copy.deepcopy(target)
        target["tag_list"] = keep
        self.save(before, target)

    def _reindex(self, person: dict, old_refs: list) -> None:
        """birth_ref_index and death_ref_index point at the same event after event_ref_list changed. When that
        event left the list, they point at the first other Primary event of that type the person still lists, and
        become -1 only when there is none."""
        refs = person.get("event_ref_list") or []
        for etype, key in SINGLE_VITAL.items():
            i = person.get(key, -1)
            h = old_refs[i].get("ref") if isinstance(i, int) and 0 <= i < len(old_refs) else None
            new = next((n for n, r in enumerate(refs) if r.get("ref") == h), -1) if h else -1
            if h and new == -1:  # the indexed event left: another Primary one of that type takes its place
                prim = [(n, r["ref"]) for n, r in enumerate(refs) if r.get("role") == "Primary" and r.get("ref")]
                types = {e["handle"]: str(e.get("type")) for e in self.c.get_many("Event", [h for _, h in prim])} if prim else {}
                new = next((n for n, rh in prim if types.get(rh) == etype), -1)
            if key in person or new != -1:
                person[key] = new

    def move_event(self, op):
        """Move an event reference, citations, notes and all, from one person or family to another. Two writes:
        the new owner gets it first, then the old one loses it, so a failure in between leaves the event on both,
        never on neither. A rerun that finds that state, with the same reference on both, finishes the move. The
        role is `role` when given; otherwise it stays, except that a move between a person and a family swaps
        Primary and Family, the role each kind of owner gives its own events."""
        handle = self.resolve("Event", op["event"])
        (scls, sref), (dcls, dref) = _event_owner(op["from"]), _event_owner(op["to"])
        src, dst = self.obj(scls, sref), self.obj(dcls, dref)
        src.setdefault("_class", scls)
        dst.setdefault("_class", dcls)
        if (scls, src["handle"]) == (dcls, dst["handle"]):
            raise Conflict(f"from and to are both {scls} {self.label(src)}")
        what = f"Event {op['event']}"
        mine = [r for r in src.get("event_ref_list") or [] if r.get("ref") == handle]
        theirs = [r for r in dst.get("event_ref_list") or [] if r.get("ref") == handle]
        if not mine:
            if theirs:
                self.actions.append(f"skip: {what} is already on {dcls} {self.label(dst)} and not on {scls} {self.label(src)}")
                return
            raise Conflict(f"{scls} {self.label(src)} does not list {what}")
        if len(mine) > 1:
            raise Conflict(f"{scls} {self.label(src)} lists {what} {len(mine)} times; dedupe it first")
        ref = {k: v for k, v in mine[0].items() if k != "_class"}
        if op.get("role"):
            ref["role"] = op["role"]
        elif scls != dcls:
            ref["role"] = {"Primary": "Family", "Family": "Primary"}.get(ref.get("role"), ref.get("role"))
        if theirs:
            if [{k: v for k, v in r.items() if k != "_class"} for r in theirs] != [ref]:
                raise Conflict(f"{dcls} {self.label(dst)} already lists {what} with another reference (role "
                               f"{theirs[0].get('role')!r}); not moved")
            self._reread_found = True  # the new owner's write is in place, whichever try made it
            self.actions.append(f"{what} is already on {dcls} {self.label(dst)} with the same reference; finishing "
                                f"the move by taking it off {scls} {self.label(src)}")
        else:
            before, old = copy.deepcopy(dst), list(dst.get("event_ref_list") or [])
            dst["event_ref_list"] = [*old, {"_class": "EventRef", **ref}]
            index_key = SINGLE_VITAL.get(str((self.c.get("Event", handle) or {}).get("type")))
            if dcls == "Person" and index_key and ref.get("role") == "Primary":
                etype = next(t for t, k in SINGLE_VITAL.items() if k == index_key)
                prim = [r["ref"] for r in old if r.get("role") == "Primary" and r.get("ref")]
                for ev in self.c.get_many("Event", prim) if prim else []:
                    if str(ev.get("type")) == etype:  # the same rule as add_event: one birth and one death
                        raise Conflict(f"Person {self.label(dst)} already has a Primary {etype} (Event "
                                       f"{self.label(ev)}); merge the two with merge_event, or move that one off first")
                if dst.get(index_key, -1) == -1:  # appended last, so the indexes it has keep their events
                    dst[index_key] = len(old)
            self.save(before, dst)
        before, old = copy.deepcopy(src), list(src.get("event_ref_list") or [])
        src["event_ref_list"] = [r for r in old if r.get("ref") != handle]
        if scls == "Person":
            self._reindex(src, old)
        try:
            self.save(before, src)
        except Exception:
            self.actions.append(f"warning: {what} is now on both {scls} {self.label(src)} and {dcls} "
                                f"{self.label(dst)}: taking it off {scls} {self.label(src)} failed; a rerun "
                                "finishes the move")
            raise

    def unlink_event(self, op):
        """Take an event reference off a person or a family and leave the event in the tree. The event keeps its
        date, place, citations and notes, so nothing is lost: gwt-check lists it as an event nobody owns, and
        move_event or link_event can give it to someone else. It is the way to say "this baptism is not this
        person's" without deleting the record. The reference's own citations, notes and attributes go with it, so
        a reference that carries any is a conflict: move them first. A person's birth_ref_index and death_ref_index
        keep pointing at the same events; one that pointed at the event that left moves to the next Primary event
        of that type, or becomes -1."""
        handle = self.resolve("Event", op["event"])
        cls, ref = _event_owner(op["from"])
        owner = self.obj(cls, ref)
        owner.setdefault("_class", cls)
        what = f"Event {op['event']}"
        mine = [r for r in owner.get("event_ref_list") or [] if r.get("ref") == handle]
        if not mine:
            self._absent(op, f"{cls} {self.label(owner)} does not list {what}")
            return
        if len(mine) >= 2:
            raise Conflict(f"{cls} {self.label(owner)} lists {what} {len(mine)} times; dedupe it first")
        carried = [k for k in REF_OWN_LISTS if mine[0].get(k)]
        if carried:
            raise Conflict(f"{cls} {self.label(owner)}: its reference to {what} carries {', '.join(carried)} that "
                           "unlink_event would lose; move them first, or use delete")
        before, old = copy.deepcopy(owner), list(owner.get("event_ref_list") or [])
        owner["event_ref_list"] = [r for r in old if r.get("ref") != handle]
        if cls == "Person":
            self._reindex(owner, old)
        self.save(before, owner)
        self.actions.append(f"{what} is now on no {cls.lower()} of this run, left in the tree")

    def dedupe_list(self, op):
        """Keep the first of each repeated reference in one list: the same citation twice on a person."""
        cls, ref = _parse_target(op["target"])
        target, carrier, label = self.holder(cls, ref)
        name = op["list"]
        items = carrier.get(name) or []
        seen, kept = {}, []
        for i in items:
            # the same identity as gwt-check's repeated-ref: a media ref is its media plus its region
            ident = i if isinstance(i, str) else (i.get("ref"), repr(i.get("rect")))
            first = seen.get(ident)
            if first is None:
                seen[ident] = i
                kept.append(i)
                continue
            for own in REF_OWN_LISTS if isinstance(i, dict) else ():
                if [x for x in i.get(own) or [] if x not in (first.get(own) or [])]:
                    raise Conflict(f"{label}: a repeated {name} entry {ident[0]} carries a {own} the first one "
                                   f"lacks, so dropping it would lose that")
        if len(kept) == len(items):
            self.actions.append(f"skip: {label} has no repeated entry in {name}")
            return
        before = copy.deepcopy(target)
        carrier[name] = kept
        self.save(before, target)

    def set_attribute(self, op):
        cls, ref = _parse_target(op["target"])
        if cls == "Place":
            raise Conflict("places have no attributes")
        target = self.obj(cls, ref)
        target.setdefault("_class", cls)
        attr_cls = "SrcAttribute" if cls in ("Citation", "Source") else "Attribute"
        attrs = target.get("attribute_list") or []
        before = copy.deepcopy(target)
        for a in attrs:
            if str(a.get("type")) == op["type"]:
                if a.get("value") == op["value"]:
                    self.skip_noop(f"skip: {cls} {self.label(target)} already has {op['type']}={op['value']!r}")
                    return
                a["value"] = op["value"]
                break
        else:
            attrs.append({"_class": attr_cls, "type": op["type"], "value": op["value"]})
        target["attribute_list"] = attrs
        self.save(before, target)

    # -- merges -----------------------------------------------------------

    def _matching_families(self, winner, loser):
        """Record the exact families that would have the same parents after this person merge.
        The server can combine them in that same request, leaving no family merge note."""
        pairs = {}
        if not self._family_merges:
            return pairs
        partners = {}
        for person in (winner, loser):
            for handle in person.get("family_list") or []:
                family = self.c.get("Family", handle) or {}
                for role, other in (("father_handle", "mother_handle"), ("mother_handle", "father_handle")):
                    if family.get(role) != person["handle"] or not family.get(other):
                        continue
                    partner = (role, family[other])
                    if person is winner:
                        partners[partner] = family
                    elif partner in partners:
                        kept = partners[partner]
                        pairs[self.label(kept), self.label(family)] = (kept["handle"], handle)
        return pairs

    def _merge_note(self, op, cls: str, loser_label: str, loser: str, pairs=None):
        """The note on the winner that says what was merged into it, written before the merge itself. Its last line
        is the loser's handle: once the merge frees the loser's Gramps ID another object can get it, and only the
        handle tells a rerun that this object is not the loser."""
        reason = f" {op['reason'].strip()}" if str(op.get("reason") or "").strip() else ""
        families = "".join(f"Family pair: {a} {b} {h} {k}\n" for (a, b), (h, k) in sorted((pairs or {}).items()))
        self.add_note(
            {
                "key": op["key"] + "#merge",
                "type": "Research",
                "text": f"Merged {loser_label} into this {cls.lower()} (ruling {op['ruling']}).{reason}\n"
                        f"{families}"
                        f"{_LOSER_LINE}{loser}",
                "attach": [{cls.lower(): op["winner"]}],
            }
        )

    def _show_merge(self, winner: dict, loser: dict) -> None:
        """The dry-run diff of a merge: what moves to the winner, and every family that points at the loser."""
        cls = winner["_class"]
        moved = []
        for lst in MERGE_LISTS:
            have = winner.get(lst) or []
            new = [x for x in loser.get(lst) or [] if x not in have]
            if new:
                moved.append(f"{lst} +{json.dumps(new, ensure_ascii=False)}")
        if cls == "Person":
            moved.insert(0, f"alternate_names +[{json.dumps(loser.get('primary_name'), ensure_ascii=False)}] (the loser's name)")
            if loser.get("gramps_id"):
                moved.append(f'attribute_list +[Merged Gramps ID = {loser["gramps_id"]}]')
        self.actions.append(f"merge {cls} {self.label(loser)} into {self.label(winner)}: " + "; ".join(moved or ["nothing to move"]))
        self.reasons.append(f"missing: merge {cls} {self.label(loser)} into {self.label(winner)}")
        if cls == "Person":
            for fh in loser.get("family_list") or []:
                fam = self.c.get("Family", fh) or {}
                role = "father" if fam.get("father_handle") == loser["handle"] else "mother"
                self.actions.append(f"  Family {self.label(fam) if fam else fh}: {role} {self.label(loser)} -> {self.label(winner)}")
            for fh in loser.get("parent_family_list") or []:
                fam = self.c.get("Family", fh) or {}
                self.actions.append(f"  Family {self.label(fam) if fam else fh}: child {self.label(loser)} -> {self.label(winner)}")
            partners = {}
            for fh in (winner.get("family_list") or []) + (loser.get("family_list") or []):
                fam = self.c.get("Family", fh) or {}
                other = {fam.get("father_handle"), fam.get("mother_handle")} - {winner["handle"], loser["handle"], None}
                key = tuple(sorted(other))
                if key in partners and partners[key][0] != fh:
                    self.actions.append(
                        f"  Family {self.label(fam) if fam else fh} merges into Family {partners[key][1]}: the same partner"
                    )
                partners.setdefault(key, (fh, self.label(fam) if fam else fh))
        else:
            for ref in loser.get("child_ref_list") or []:
                kid = self.c.get("Person", ref["ref"])
                self.actions.append(
                    f"  Person {self.label(kid) if kid else ref['ref']}: parent family {self.label(loser)} -> {self.label(winner)}"
                )
        self.actions.append(f"delete {cls} {self.label(loser)}")

    def merge_note_handle(self, op) -> str:
        return stable_handle(op["key"] + "#merge")

    def _merge_done(self, cls: str, op) -> bool:
        """A rerun: the loser is gone and the winner carries this op's merge note. A winner a later merge took away,
        or whose Gramps ID names another object now, is read on the object that holds the note now."""
        ref, replaced = op["loser"], False
        pair = self._family_pairs.get((op["winner"], ref)) if cls == "Family" else None
        if ref.startswith("key:"):
            present = self.c.exists(cls, self.keymap.get(ref[4:]) or stable_handle(ref[4:]))
        else:  # an ID a rerun found merged away by this list is gone, even when another object has it now
            handle = None if (cls, ref) in self._gone else self.c.handle_for_gramps_id(cls, ref)
            # the object with the loser's ID is not the loser the note records: the merge freed the ID, and an
            # unrelated object got it after the run
            replaced = handle is not None and self._loser_replaced(op, handle)
            present = handle is not None and not replaced
            if pair and present and (pair[1] != handle or self.c.handle_for_gramps_id(cls, op["winner"]) != pair[0]):
                raise Conflict("a family ID now names a different family than at the person merge")
        if present:
            return False
        note = stable_handle(op["key"] + "#merge")
        winner = self._merge_winner(cls, op)
        now = f", and {ref} names another {cls.lower()} now" if replaced else ""
        if note in (winner.get("note_list") or []):
            if cls == "Person" and self._family_merges:
                text = ((self.c.get("Note", note) or {}).get("text") or {}).get("string") or ""
                for a, b, h, k in re.findall(r"^Family pair: (\S+) (\S+) (\S+) (\S+)$", text, re.MULTILINE):
                    self._family_pairs[a, b] = (h, k)
                    self.c.unsure.add(("Family", k))
            self.c.merge_landed(cls, winner["handle"])  # a try of this run whose answer was lost did it
            self.actions.append(f"skip: {cls} {op['loser']} is already merged into {self.label(winner)}{now}")
            return True
        if cls == "Family" and not replaced:
            recorded = any(a.get("type") == "Merged Gramps ID" and a.get("value") == ref
                           for a in winner.get("attribute_list") or [])
            # The pair predicts the merge. The surviving family must also record receiving the loser.
            if recorded and (not pair or pair[0] == winner["handle"]):
                self.actions.append(f"skip: Gramps already combined Family {ref} with {self.label(winner)}")
                return True
        if replaced:
            raise Conflict(f"{cls} {ref} is another {cls.lower()} than the one this merge took, and "
                           f"{self.label(winner)} has no note of this merge")
        raise Conflict(f"no {cls} {op['loser']}, and {self.label(winner)} has no note of this merge")

    def _before_this_merge(self, op, winner, loser):
        """The winner as the review guard judged it on this merge's first try. A try that wrote its merge note can
        have copied the loser's use_loser vitals onto the winner before its merge failed; those shared events are
        this op's own work, not evidence that the two are namesakes."""
        if self.merge_note_handle(op) not in (winner.get("note_list") or []):
            return winner
        refs = loser.get("event_ref_list") or []
        copied = {refs[i]["ref"] for i in (loser.get(USE_LOSER[v], -1) for v in op.get("use_loser") or [])
                  if 0 <= i < len(refs)}
        return {**winner, "event_ref_list": [r for r in winner.get("event_ref_list") or [] if r.get("ref") not in copied]}

    def merge_person(self, op):
        if self._merge_done("Person", op):
            return
        winner, loser = self.obj("Person", op["winner"]), self.obj("Person", op["loser"])
        if same_day_review_required(self.c, self._before_this_merge(op, winner, loser), loser, self._name_key):
            raise Conflict(f"Person {self.label(winner)} and {self.label(loser)}: "
                           "same-day namesake merge requires review; this does not establish distinct identities")
        for o in (winner, loser):
            o.setdefault("_class", "Person")
        if winner["handle"] == loser["handle"]:  # a key: of an earlier list can name the winner itself
            raise Conflict("winner and loser are the same person")
        name = loser.get("primary_name") or {}
        label = f"Person {self.label(loser)} ({name.get('first_name', '')} " + " ".join(
            s.get("surname", "") for s in name.get("surname_list") or []) + ")"
        pairs = self._matching_families(winner, loser)
        self._merge_note(op, "Person", label, loser["handle"], pairs)
        # the loser's vitals go on the winner before the merge, so a rerun after a crash finds them there
        for vital in op.get("use_loser") or []:
            idx = loser.get(USE_LOSER[vital], -1)
            if idx < 0:
                self.actions.append(f"skip: Person {self.label(loser)} has no {vital} to keep")
                continue
            ref = loser["event_ref_list"][idx]
            before = self.obj("Person", op["winner"])
            before.setdefault("_class", "Person")
            after = copy.deepcopy(before)
            refs = after["event_ref_list"] = list(after.get("event_ref_list") or [])
            if not any(r["ref"] == ref["ref"] for r in refs):
                refs.append(ref)
            after[USE_LOSER[vital]] = next(i for i, r in enumerate(refs) if r["ref"] == ref["ref"])
            self.save(before, after)
        winner = self.obj("Person", op["winner"])
        winner.setdefault("_class", "Person")
        self._show_merge(winner, loser)
        self.merge("Person", winner["handle"], loser["handle"], {"family_merger": True})
        self._family_pairs.update(pairs)
        if pairs and not self.c.dry_run:
            # A cached ID or snapshot can still list a family consumed by family_merger.
            self.c.unsure.update(("Family", h) for h in loser.get("family_list") or [])
        self.wrote = True

    def merge_event(self, op):
        """Two events that are one fact: a death in two citations, a birth entered twice.

        Gramps' own event merge: the loser's citations, notes, media and attributes go to the winner,
        every person and family that listed the loser lists the winner, and the loser is deleted. It
        never picks a fact: a different type, date, place or description, or one the loser has and the
        winner lacks, is a conflict (correct one with update_event first). So is a person or family
        that lists both events in different roles, which Gramps would leave listing the winner twice.
        """
        if self._merge_done("Event", op):
            return
        winner, loser = self.obj("Event", op["winner"]), self.obj("Event", op["loser"])
        for o in (winner, loser):
            o.setdefault("_class", "Event")
        if winner["handle"] == loser["handle"]:  # an add_event of the list that reused the winner: the merge would delete it
            raise Conflict("winner and loser are the same event")
        if winner.get("type") != loser.get("type"):
            raise Conflict(f"Event {self.label(winner)} is a {winner.get('type')}, {self.label(loser)} a {loser.get('type')}")
        for field in ("date", "place", "description"):
            w, l_ = _event_fact(winner, field), _event_fact(loser, field)
            if l_ is not None and w != l_:
                raise Conflict(
                    f"Event {self.label(winner)} and {self.label(loser)} differ in {field}"
                    + ("" if w is not None else f" ({self.label(winner)} has none, the merge would lose it)")
                    + "; correct one with update_event first"
                )
        holders = []
        for cls in ("Person", "Family"):
            for row in self.c.list_all(cls, ["event_ref_list", "gramps_id"]):
                refs = row.get("event_ref_list") or []
                lost = [repr(r.get("role")) for r in refs if r.get("ref") == loser["handle"]]
                kept = [repr(r.get("role")) for r in refs if r.get("ref") == winner["handle"]]
                if not lost:
                    continue
                if kept and set(kept) != set(lost):
                    raise Conflict(f"{cls} {self.label(row)} lists Event {self.label(winner)} and {self.label(loser)} "
                                   "in different roles; correct its event references first")
                holders.append(f"  {cls} {self.label(row)}: " + (
                    f"already lists {self.label(winner)}, drops {self.label(loser)}" if kept
                    else f"lists {self.label(winner)} instead of {self.label(loser)}"))
        self._merge_note(op, "Event", f"Event {self.label(loser)}", loser["handle"])
        winner = self.obj("Event", op["winner"])
        winner.setdefault("_class", "Event")
        self._show_merge(winner, loser)
        delete = self.actions.pop()
        self.actions += holders + [delete]
        self.merge("Event", winner["handle"], loser["handle"])
        self.wrote = True

    def _citations_moving(self, winner, loser):
        holders = []
        for row in self.c.list_all("Citation", ["source_handle", "gramps_id", "page"]):
            if row.get("source_handle") == loser["handle"]:
                page = f" ({row['page']})" if row.get("page") else ""
                holders.append(f"  Citation {self.label(row)}{page}: cites {self.label(winner)} instead of {self.label(loser)}")
        return holders

    def merge_place(self, op):
        from .place_ops import merge_place
        merge_place(self, op, Conflict, fold, self._referrers, self._merge_done, self._merge_note, self._show_merge)

    def delete_place(self, op):
        from .place_ops import delete_place
        delete_place(self, op, Conflict, self._referrers)

    def merge_source(self, op):
        """Two sources that are one register entered twice: the loser's citations cite the winner, then the loser goes.

        The winner keeps its title, author and publication info. The note records the loser's title.
        The dry run names every citation that will move.
        """
        self._merge_simple("Source", op, lambda o: f" ({o.get('title') or ''})", self._citations_moving)

    def merge_family(self, op):
        if self._merge_done("Family", op):
            return
        winner, loser = self.obj("Family", op["winner"]), self.obj("Family", op["loser"])
        if winner["handle"] == loser["handle"]:  # an add_family of the list that reused the winner: the merge would delete it
            raise Conflict("winner and loser are the same family")
        body = {}
        for role in ("father", "mother"):
            # a dry run leaves the families as they were: read each parent as this list's person merges leave it
            w, l_ = (self.c._merged_source(h) for h in (winner.get(f"{role}_handle"), loser.get(f"{role}_handle")))
            if w and l_ and w != l_:
                raise Conflict(
                    f"Family {self.label(winner)} and {self.label(loser)} have different {role}s; "
                    "merge those two people first with merge_person"
                )
            if l_ and not w:
                body[f"phoenix_{role}_handle"] = l_  # keep the only one there is
        self._merge_note(op, "Family", f"Family {self.label(loser)}", loser["handle"])
        winner = self.obj("Family", op["winner"])
        winner.setdefault("_class", "Family")
        loser.setdefault("_class", "Family")
        self._show_merge(winner, loser)
        self.merge("Family", winner["handle"], loser["handle"], body)
        self.wrote = True

    def _merge_simple(self, cls: str, op, describe, prepare) -> None:
        """Merge sources or citations. Before writing the note, prepare may refuse a
        lossy merge or return the references to show before the deletion."""
        if self._merge_done(cls, op):
            return
        winner, loser = self.obj(cls, op["winner"]), self.obj(cls, op["loser"])
        for o in (winner, loser):
            o.setdefault("_class", cls)
        if winner["handle"] == loser["handle"]:
            raise Conflict(f"winner and loser are the same {cls.lower()}")
        holders = prepare(winner, loser)
        self._merge_note(op, cls, f"{cls} {self.label(loser)}{describe(loser)}", loser["handle"])
        winner = self.obj(cls, op["winner"])
        winner.setdefault("_class", cls)
        self._show_merge(winner, loser)
        if holders:
            self.actions[-1:-1] = holders  # The delete line stays last.
        self.merge(cls, winner["handle"], loser["handle"])
        self.wrote = True

    def merge_citation(self, op):
        """Two citations of one page: every object that cites the loser cites the winner. A different source,
        page, confidence or date is a conflict: the merge keeps only the winner's."""
        def refuse(w, l_):
            if w.get("source_handle") != l_.get("source_handle"):
                raise Conflict(f"Citation {self.label(w)} and {self.label(l_)} cite different sources; merge the "
                               "sources first, or move one with update_citation")
            for f, same in (("page", (w.get("page") or "").strip() == (l_.get("page") or "").strip()),
                            ("confidence", w.get("confidence", 2) == l_.get("confidence", 2)),
                            ("date", date_key(w.get("date")) == date_key(l_.get("date")))):
                if not same:
                    raise Conflict(f"Citation {self.label(w)} and {self.label(l_)} differ in {f}; the merge keeps only "
                                   "the winner's, so correct one with update_citation first")
        self._merge_simple("Citation", op, lambda o: f" ({o.get('page') or ''})", refuse)

    # -- deletes, order, names, ids, media ---------------------------------

    def _find(self, cls: str, ref: str) -> str | None:
        """The handle of key:<key> or a Gramps ID, or None when the tree has no such object."""
        if ref.startswith("key:"):
            handle = self.keymap.get(ref[4:]) or stable_handle(ref[4:])
            return self._meant(cls, ref, handle if self.c.exists(cls, handle) else None)
        handle = self.c.handle_for_gramps_id(cls, ref)
        if handle is None:
            return self._meant(cls, ref, None)
        # A deletion must also check whether a merge freed this ID. Verification must not delete
        # the holder in its plan when the original object is gone.
        return handle if self.resolve(cls, ref) == handle else None

    def _holders(self, cls: str, handle: str, live: dict | None = None) -> set[tuple[str, str]]:
        """What points at the object now: the server's backlinks, less what a dry run of this list has already
        planned to take off or delete."""
        out = set()
        for c, h in self._referrers(cls, handle, live):
            key = next(((k, h) for k in NAMESPACE_CLASSES if k.lower() == c), (c, h))
            if h == handle or key in self.c.deleted:
                continue
            if key in self.c.pending and json.dumps(handle) not in json.dumps(self.c.pending[key]):
                continue
            out.add((c, h))
        return out

    def delete(self, op):
        """Delete an object nothing points at: an orphan note, a duplicate place emptied by hand, an empty family.
        Anything that still points at it is a conflict that names it (detach it first); `expect_unreferenced: true`
        says so in the list. The whole object goes in the log, so --revert makes it again."""
        cls, ref = _delete_object(op["object"])
        handle = self._find(cls, ref)
        if handle is None:
            self._absent(op, f"the tree has no {cls} {ref}")
            return
        obj = self.c.get(cls, handle)
        live = None if self.c.dry_run else self._live_before_delete(cls, obj)
        if live is None and not self.c.dry_run:
            self._absent(op, f"the tree has no {cls} {ref}")
            return
        obj = live or obj  # the log keeps what is deleted, not what the snapshot held
        obj.setdefault("_class", cls)
        held = self._holders(cls, handle, live)
        if held:
            names = []
            for c, h in sorted(held)[:5]:
                rcls = next((k for k in NAMESPACE_CLASSES if k.lower() == c), None)
                names.append(f"{c} {((self.c.get(rcls, h) if rcls else None) or {}).get('gramps_id') or h}")
            shown = ", ".join(names) + (f" and {len(held) - 5} more" if len(held) > 5 else "")
            raise Conflict(f"{cls} {self.label(obj)} is still referenced by {shown}; {UNREFERENCE[cls]}, nothing was "
                           "deleted")
        kept = _stored(obj)
        self.actions.append(f"delete {cls} {self.label(obj)}: {json.dumps(kept, ensure_ascii=False)}")
        self.reasons.append(f"missing: delete {cls} {self.label(obj)}")
        self.tallied([("delete", cls, handle)], lambda: self.c.remove(cls, handle, record=kept))
        self.wrote = True

    def reorder_refs(self, op):
        """Move one reference to `position` (0 is first) in a list: a person's events, a family's children, the
        citations of an event. The rest keep their order, and a person's birth and death keep their events."""
        cls, ref = _parse_target(op["target"])
        target, carrier, label = self.holder(cls, ref)
        name, pos = op["list"], op["position"]
        handle = self.resolve(REORDERABLE[name][0], op["ref"])
        items = list(carrier.get(name) or [])
        at = [i for i, x in enumerate(items) if (x if isinstance(x, str) else x.get("ref")) == handle]
        if not at:
            raise Conflict(f"{label} has no {op['ref']} in {name}")
        if len(at) > 1:
            raise Conflict(f"{label} lists {op['ref']} {len(at)} times in {name}; dedupe_list first")
        if pos >= len(items):
            raise Conflict(f"{name} of {label} has {len(items)} entries; position {pos} is past its end")
        if at[0] == pos:
            self.skip_noop(f"skip: {op['ref']} is already at position {pos} in {name} of {label}")
            return
        before, old = copy.deepcopy(target), list(items)
        items.insert(pos, items.pop(at[0]))
        carrier[name] = items
        if cls == "Person" and name == "event_ref_list":
            self._reindex(target, old)
        self.save(before, target)

    @staticmethod
    def _alt_matches(name: dict, cls: str, f: dict) -> bool:
        """Whether a stored other name has every field the op gives (text without case or accents)."""
        if cls == "Place":
            return (fold(name.get("value")) == fold(f["name"]) and ("lang" not in f or name.get("lang") == f["lang"])
                    and ("date" not in f or date_key(name.get("date")) == date_key(parse_date(f["date"]))))
        for k in ("first_name", "call", "nick", "title", "suffix", "type"):
            if k in f and fold(str(name.get(k) or "")) != fold(f[k]):
                return False
        if "surnames" in f:
            have = [(fold(s.get("surname")), fold(str(s.get("origintype") or ""))) for s in name.get("surname_list") or []]
            want = [(fold(s["surname"]), fold(s.get("origin", ""))) for s in f["surnames"]]
            if [h[0] for h in have] != [w[0] for w in want] or any(
                    w[1] and h[1] != w[1] for h, w in zip(have, want)):
                return False
        return "date" not in f or date_key(name.get("date")) == date_key(parse_date(f["date"]))

    def add_alternate_name(self, op):
        """Another name for a person (a married name, a spelling in another record) or a place (its name in another
        language, or before a renaming). One the person or place already has, by the fields given, is a skip."""
        cls, ref, f = _alt_name(op)
        obj = self.obj(cls, ref)
        obj.setdefault("_class", cls)
        lst = "alternate_names" if cls == "Person" else "alt_names"
        names = obj.get(lst) or []
        if any(self._alt_matches(n, cls, f) for n in names):
            self.skip_noop(f"skip: {cls} {self.label(obj)} already has that other name")
            return
        if cls == "Person" and self._alt_matches(obj.get("primary_name") or {}, cls, {"first_name": "", "surnames": [], **f}):
            raise Conflict(f"Person {self.label(obj)} has that name as its primary name; an other name the same as it "
                           "is a duplicate")
        if cls == "Place":
            new = {"_class": "PlaceName", "value": f["name"].strip(), "lang": f.get("lang", "")}
        else:
            new = {"_class": "Name", "type": f.get("type", "Also Known As"), "first_name": f.get("first_name", "").strip(),
                   "surname_list": [{"_class": "Surname", "surname": s["surname"].strip(), "prefix": s.get("prefix", ""),
                                     "primary": s.get("primary", i == 0), "origintype": s.get("origin", "")}
                                    for i, s in enumerate(f.get("surnames", []))],
                   **{k: f[k].strip() for k in ("call", "nick", "title", "suffix") if k in f}}
        if "date" in f:
            new["date"] = parse_date(f["date"])
        before = copy.deepcopy(obj)
        obj[lst] = [*names, new]
        self.save(before, obj)

    def remove_alternate_name(self, op):
        """Take one other name off a person or a place, found by the fields given. More than one match is a
        conflict (give more fields); none follows the removal rule of expect."""
        cls, ref, f = _alt_name(op)
        obj = self.obj(cls, ref)
        obj.setdefault("_class", cls)
        lst = "alternate_names" if cls == "Person" else "alt_names"
        names = obj.get(lst) or []
        found = [n for n in names if self._alt_matches(n, cls, f)]
        if len(found) > 1:
            raise Conflict(f"{cls} {self.label(obj)} has {len(found)} other names that match; give more fields")
        if not found:
            self._absent(op, f"{cls} {self.label(obj)} has no other name that matches")
            return
        before = copy.deepcopy(obj)
        obj[lst] = [n for n in names if n is not found[0]]
        self.save(before, obj)

    def set_external_id(self, op):
        """The id an outside tree gives this person or record. FamilySearch's goes in the attribute _FSFTID, where
        Gramps' FamilySearch support and its GEDCOM export read it; any other system in an attribute "<system> ID", and with `url` a link on
        a person or repository too. Another id of the same system already there is a conflict, never replaced."""
        cls, ref = _parse_target(op["target"])
        target = self.obj(cls, ref)
        target.setdefault("_class", cls)
        system, value = op["system"].strip(), op["id"].strip()
        atype = FAMILYSEARCH if _is_familysearch(system) else f"{system} ID"
        if atype == FAMILYSEARCH:
            value = value.upper()
        before = copy.deepcopy(target)
        attrs = target.get("attribute_list") or []
        other = [a.get("value") for a in attrs if str(a.get("type")) == atype and a.get("value") != value]
        if other:
            raise Conflict(f"{cls} {self.label(target)} already has {atype} = {other[0]!r}; check which is right "
                           "(set_attribute replaces it)")
        if not any(str(a.get("type")) == atype for a in attrs):
            attr_cls = "SrcAttribute" if cls in ("Citation", "Source") else "Attribute"
            target["attribute_list"] = [*attrs, {"_class": attr_cls, "type": atype, "value": value}]
        if op.get("url") and not any(u.get("path") == op["url"] for u in target.get("urls") or []):
            target["urls"] = [*(target.get("urls") or []), {"_class": "Url", "path": op["url"], "type": "Web Home",
                                                            "desc": f"{system} {value}"}]
        if target == before:
            self.skip_noop(f"skip: {cls} {self.label(target)} already has {atype} = {value!r}")
            return
        self.save(before, target)

    def update_media(self, op):
        """Description, date, path, private, and the file itself. A new file needs `expect`, the MD5 the media
        object has now: the server checks it too (If-Match), so a file someone replaced since is a conflict. The
        server stores the new file under its own name and sets path and MIME type."""
        media = self.obj("Media", op["media"])
        media.setdefault("_class", "Media")
        s, label = op["set"], self.label(media)
        if "file" in s:
            data = Path(s["file"]).read_bytes()
            new = hashlib.md5(data).hexdigest()
            mime = mimetypes.guess_type(s["file"])[0]
            if not mime:
                raise Conflict(f"cannot tell the MIME type of {s['file']}")
            if media.get("checksum") != new:
                if media.get("checksum") != op["expect"]:
                    raise Conflict(f"Media {label} no longer holds the file with MD5 {op['expect']} (it holds "
                                   f"{media.get('checksum')}); read it again")
                outcome = self.c.replace_file(media["handle"], data, mime, op["expect"])
                self.actions.append(f"file: {outcome} (MD5 {op['expect']} -> {new})")
                self.reasons.append(f"differs: Media {label} checksum {op['expect']!r} != {new!r}")
                self.wrote = True
                if not self.c.dry_run:
                    media = self.c.get("Media", media["handle"])
                    media.setdefault("_class", "Media")
        before = copy.deepcopy(media)
        if "desc" in s:
            media["desc"] = s["desc"]
        if "path" in s:
            media["path"] = s["path"].strip()
        if "date" in s and date_key(media.get("date")) != date_key(parse_date(s["date"])):
            media["date"] = parse_date(s["date"])
        self._private(media, s)
        self._save_or_skip("Media", before, media, file_written=self.wrote)


NAMESPACE_CLASSES = ("Person", "Family", "Event", "Place", "Citation", "Source", "Repository", "Media", "Note", "Tag")


def ops_table() -> dict[str, dict[str, list[str]]]:
    """Every op with its required and optional fields; `key` and `ruling` go on every op, and so may `tag`."""
    return {name: {"required": sorted(req), "optional": sorted(opt | {"tag"})} for name, (req, opt) in sorted(SPECS.items())}
