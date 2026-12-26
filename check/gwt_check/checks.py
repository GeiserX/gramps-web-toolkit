"""Whole-tree checks. Each finding is (check, key, detail); the key is stable across runs."""

from __future__ import annotations

import datetime
import re
import unicodedata
from collections import defaultdict
from functools import cached_property
from typing import NamedTuple

from . import dates, homonyms
from .dates import type_label
from .media import media_checks
from .tree import Tree

# list of handles -> type they point at
HANDLE_LISTS = {
    "citation_list": "citations",
    "note_list": "notes",
    "family_list": "families",
    "parent_family_list": "families",
    "tag_list": "tags",
}
# list of {"ref": handle, ...} -> type they point at
REF_LISTS = {
    "event_ref_list": "events",
    "child_ref_list": "people",
    "person_ref_list": "people",
    "media_list": "media",
    "placeref_list": "places",
    "reporef_list": "repositories",
}
# single handle -> type
SCALARS = {
    "father_handle": "people",
    "mother_handle": "people",
    "source_handle": "sources",
    "place": "places",
    "famc": "families",
}
# what makes two refs in one list "the same ref twice"
REF_IDENTITY = {
    "event_ref_list": ("ref", "role"),
    "media_list": ("ref", "rect"),
    "person_ref_list": ("ref", "rel"),
}
SKIP_KEYS = {"text", "extended", "profile", "backlinks", "date"}
VITAL = {"Birth", "Death", "Baptism", "Burial", "Marriage"}
# left out when one name is compared with another (after norm(), so «y» is already «i»)
PARTICLES = {"de", "del", "la", "las", "los", "i", "e"}


class _Check(NamedTuple):
    text: str
    info: bool = False  # Reported without failing the run.


_CHECK_DEFS = {
    "same-act-person": _Check("distinct people with compatible names and the same exact primary individual act; review only", info=True),
    "same-person-event": _Check("same person with matching stored event type, date, place and role; review only", info=True),
    "same-person-citation": _Check("same owner on one person with matching citation source, literal page and date; review only", info=True),
    "orphan-event": _Check("event no person or family refers to"),
    "orphan-citation": _Check("citation nothing refers to"),
    "orphan-note": _Check("note nothing refers to"),
    "orphan-media": _Check("media object nothing refers to"),
    "orphan-repository": _Check("repository no source lists"),
    "dangling-ref": _Check("reference to an object that does not exist"),
    "place-not-place": _Check("a place field that holds something other than a place"),
    "citation-no-source": _Check("citation without a source"),
    "event-type-description": _Check("stored event type differs from an explicit description heading; review original, no automatic correction", info=True),
    "birth-death-pointer": _Check("birth or death pointer wrong, out of range or missing"),
    "repeated-ref": _Check("the same reference twice in one list"),
    "family-backlink": _Check("person and family disagree about who is in it"),
    "empty-family": _Check("family with no father, mother or child"),
    "dup-couple": _Check("two families with the same father and mother"),
    "dup-couple-names": _Check("two families whose couples have the same two names"),
    "homonym-couple": _Check("two couples with the same groom's surname and bride's given name but a different "
                             "groom's given name, their dates no more than 25 years apart; possible homonymous "
                             "couples confused, review only", info=True),
    "homonym-birth-gap": _Check("two people with the same name whose possible birth dates are more than 10 years apart; "
                                "not a safe merge candidate", info=True),
    "dup-person-birth": _Check("two people with the same name and a birth or baptism in the same year"),
    "dup-person-relative": _Check("two people with the same name and a parent, spouse or child of the same name"),
    "dup-person-fuzzy": _Check("two people whose names differ by an extra given name or surname, born within 2 years "
                               "or with a parent, spouse or child of the same name"),
    "dup-vital-event": _Check("one person or family with two vital events of one type"),
    "living-media-sensitive": _Check("media of a possibly living person, not marked private, whose path, description or "
                                     "attributes look like an ID document, passport or home address"),
    "dup-repository": _Check("two repositories with the same name, compared like people's names"),
    "dup-media": _Check("two media objects with the same file: the same checksum"),
    "dup-citation": _Check("two citations of one source with the same page text, ignoring case and spacing", info=True),
    "dup-source-ark": _Check("two sources that name the same archive ark (in the title, abbreviation, publication "
                             "info, a note or an attribute), written as `ark:/NAAN/id` or `ark NAAN/id`", info=True),
    "date-modifier-note": _Check("opposite before/after assertions at the same boundary in an event date or its "
                                 "event/citation notes; review only, no corrections"),
    "date-false-precision": _Check("an event date that hedges twice (`about` and `estimated`) or marks a date with a day "
                                   "as `estimated`, so it reads as more exact than the source made it", info=True),
    "private": _Check("object or sub-reference marked private"),
    "place-no-coords": _Check("place used by an event without coordinates"),
    "place-vs-description": _Check("an event whose description names another place of the tree and not its own place "
                                   "(or one enclosing it), not as a name of someone on the event or as where someone is "
                                   "from or lives", info=True),
    "surname-marker": _Check("surname with a « [ » marker"),
    "note-marker-no-tag": _Check("note whose text says «hipótesis» or «homónimo» but lacks the tag of that name, in a "
                                 "tree that has such a tag", info=True),
    "missing-object": _Check("object of the earlier tree that is gone"),
    "ahnentafel-lost": _Check("Ahnentafel number of the earlier tree that is gone"),
    "ahnentafel-changed": _Check("Ahnentafel number that now holds another person"),
    "ahnentafel-truncated": _Check("pedigree too large to compare whole; only the generations named were compared"),
    "unconnected": _Check("family component with no family link to the root's component (or the largest one)", info=True),
    "event-order": _Check("a person's own dates in an impossible order: death before birth or baptism, baptism before "
                          "birth, burial before death"),
    "child-before-parent": _Check("child born before a parent"),
    "baptism-after-child": _Check("a parent's own baptism after the birth of a child; review only, an adult convert is possible", info=True),
    "shared-baptism-spouses": _Check("both spouses of a family with the same Baptism event, or the same exact day and place; review only", info=True),
    "child-after-parent-death": _Check("child born after the mother's death, or more than 300 days after the father's"),
    "marriage-before-birth": _Check("marriage before a spouse was born"),
    "marriage-after-death": _Check("marriage after a spouse's death"),
    "own-ancestor": _Check("a person who is their own ancestor"),
    "parent-age": _Check("mother under 14 or over 52, or father under 14 or over 85, at a child's birth", info=True),
    "marriage-age": _Check("bride under 12 or groom under 14 at the marriage", info=True),
    "sibling-spacing": _Check("two children of one mother born less than 240 days apart, not twins", info=True),
    "lifespan": _Check("a life of more than 105 years", info=True),
    "death-age-mismatch": _Check("the age a death event states in its description, an age attribute or a note does not "
                                 "fit the birth and death dates; old acts often state ages loosely, review only", info=True),
    "marriage-age-mismatch": _Check("an age a marriage event states in its description, an age attribute or a note fits "
                                    "neither spouse's birth dates; old acts often state ages loosely, review only", info=True),
    "media-non-viewable": _Check("media Gramps Web shows only as an icon: text, JSON, HTML, mail or an archive"),
    "media-file-missing": _Check("media object whose file the server does not have"),
    "media-tiny": _Check("image whose longer side is under 200 px (with --download)"),
    "media-uniform": _Check("image that is mostly one tone: blank, grey or a failed scan (with --download)", info=True),
    "media-dup-page": _Check("two different files of nearly the same image on one citation (with --download)", info=True),
}

CHECKS = {name: check.text for name, check in _CHECK_DEFS.items()}
INFO_CHECKS = {name for name, check in _CHECK_DEFS.items() if check.info}

# words in a note that a tag of the same stem is meant to mark; matched without accents, whole word
NOTE_MARKERS = ("hipotesis", "homonimo")
# a marker with one of these words within three words after it («hipótesis descartada») or before it
# («queda descartada la hipótesis») was discarded or replaced and no longer needs its tag. A «no», «ni»,
# «sin» or «nada» between them denies the discard: «hipótesis no descartada» is still open. All in one sentence
_DISCARD = r"(?:descartad|refutad|superad|sustituid|desmentid)[oa]s?"
_SEP = r"[^\w.;:!?]+"                      # the words must sit in one sentence
_GAP = rf"(?:(?!(?:no|ni|sin|nada)\b)\w+{_SEP}){{0,3}}"
NOTE_DISCARDED_AFTER = re.compile(rf"{_SEP}{_GAP}{_DISCARD}\b")
NOTE_DISCARDED_BEFORE = re.compile(rf"\b{_DISCARD}{_SEP}{_GAP}$")

# place-vs-description: a place named as where a person comes from or lives, not where the event happened.
# Words that open such a phrase («natural de», «vecino del lugar de», «domicilié à»), compared by their start
# («vecino», «domiciliado»; never «vecindad» or «domicilio», as in «murió en su domicilio de X»)
ORIGIN_WORDS = ("natural", "vecino", "vecina", "vezino", "vezina", "residente", "domicilie", "domiciliad",
                "demeurant", "originaire", "habitant")
# words that may stand between such a word, or a «de» that opens the clause, and the place name
ORIGIN_FILLER = {"de", "del", "d", "la", "el", "l", "lugar", "villa", "ciudad", "commune", "en", "a", "au"}
# marks after which a «de» opens a clause («Juan, de Otropueblo»); a dot is not one, it may end «parr.» or «Sra.»
ORIGIN_CLAUSE_BREAK = {",", ";", ":", "(", "«", "»", '"', "“", "”"}

# limits of the dated checks
POSTHUMOUS_DAYS = 300                       # a child can be born this long after the father's death
PARENT_AGE = {"mother": (14, 52), "father": (14, 85)}
MARRIAGE_AGE = {0: 12, 1: 14}               # by gender; canon law allowed girls 12 and boys 14 until 1917
TWIN_DAYS = 1
MIN_SPACING = 240
MAX_LIFESPAN = 105
# child_ref relations whose parent is taken as the biological one
BIOLOGICAL = {"", "birth", "unknown"}


# What gives away an identity document or a home address. Metadata only: the check cannot read pixels.
# Spanish first. Another country adds its ID number as a function to ID_NUMBERS (with its check digit, so
# a dated file name does not match) and its words to ID_WORDS.
def spanish_id(text: str) -> bool:
    """A DNI (8 digits) or NIE (X, Y or Z and 7 digits) whose check letter is right."""
    for m in re.finditer(r"(?<![A-Za-z0-9])([XYZ]\d{7}|\d{8})([A-Z])(?![A-Za-z0-9])", text, re.I):
        n = m.group(1).upper()
        n = str("XYZ".index(n[0])) + n[1:] if n[0] in "XYZ" else n
        if "TRWAGMYFPDXBNJZSQVHLCKE"[int(n) % 23] == m.group(2).upper():
            return True
    return False


ID_NUMBERS = (spanish_id,)
ID_WORDS = re.compile(r"\b(?:pasaporte|passport|domicilio|empadronamiento|carnet de identidad|identity card|"
                      r"id card|carte d.identite|home address)\b|(?<![\w/])c/ ?[A-Za-z]", re.I)
SENSITIVE_PATTERNS = (
    ("id number", lambda s: any(f(s) for f in ID_NUMBERS)),
    ("id or address word", ID_WORDS.search),
)
# Include the boundary year because a year alone cannot establish an exact age.
LIVING_YEARS = 110


def sensitive_kind(*texts: str) -> str:
    """Name the first kind of sensitive text found, never the text itself."""
    for text in texts:
        flat = "".join(c for c in unicodedata.normalize("NFD", text or "") if unicodedata.category(c) != "Mn")
        for kind, found in SENSITIVE_PATTERNS:
            if found(flat):
                return kind
    return ""


def norm(s: str) -> str:
    """Lowercase, no accents, b/v and i/y folded, a doubled s read as one, the particle «de» dropped."""
    s = "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")
    s = f" {' '.join(s.split())} ".replace(" de ", " ").replace("y", "i").replace("b", "v").replace("ss", "s")
    return " ".join(s.split())


def _birth_bound(date: dict) -> int | None:
    """Latest possible year, 0 for undated and None for a dated birth with no upper bound."""
    values = date.get("dateval") or []
    first = values[2] if len(values) >= 3 else 0
    if date.get("modifier") in (2, 7) and first:  # after, from
        return None
    if date.get("modifier") in (4, 5):  # range, span
        if len(values) < 7 or not values[6]:
            return None if first else 0
        return max(first or 0, values[6])
    return first or 0


def possibly_living(p: dict, events: dict, this_year: int, *, undated: bool = True) -> bool:
    """No death or burial of their own, and a birth or baptism of their own at most LIVING_YEARS calendar years ago. A person
    with no dated birth or baptism counts only when `undated` is true. Their own events only: a godparent at a
    2001 baptism was not born in 2001."""
    own = [events.get(r.get("ref")) for r in p.get("event_ref_list", []) if type_label(r.get("role")) == "Primary"]
    if any(e and type_label(e.get("type")) in ("Death", "Burial") for e in own):
        return False
    years = [_birth_bound(e.get("date") or {}) for e in own
             if e and type_label(e.get("type")) in ("Birth", "Baptism")]
    bounds = [y for y in years if y]
    if bounds:
        return min(bounds) >= this_year - LIVING_YEARS
    if None in years:
        return True
    return undated


def person_name(p: dict) -> str:
    n = p.get("primary_name") or {}
    return norm(" ".join([n.get("first_name", "")] + [s.get("surname", "") for s in n.get("surname_list", [])]))


class Findings:
    def __init__(self):
        self.items: list[dict] = []
        self._seen: set[tuple[str, str]] = set()

    def add(self, check: str, key: str, detail: str = "") -> None:
        if (check, key) not in self._seen:
            self._seen.add((check, key))
            self.items.append({"check": check, "key": key, "detail": detail})


def id_order(gid: str) -> tuple:
    """Gramps IDs in numeric order: I9001 before I10000. The ID itself breaks a tie (O01 and O001), so a finding key
    does not depend on the order the dump lists the objects in."""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", gid)], gid


def family_components(T: dict, root: str | None = None):
    """Family components: people joined by a family as father, mother or child. Godparents, witnesses and
    associations do not join anyone, and people in no family are left out: they are not a batch. A person's own
    family_list does not count, only the family record, so a one-sided pointer joins no one.

    Returns (comp, comps, lowest, main, fam_member): the component of each person in a family, the people of each
    component, each component's lowest Gramps ID in id_order (its key), the main component (the `root` person's, else
    the largest, the lowest key on a tie; None when no one is in a family) and one member of each family."""
    P, F = T["people"], T["families"]
    parent: dict[str, str] = {}

    def find(h: str) -> str:
        while parent[h] != h:
            parent[h] = parent[parent[h]]
            h = parent[h]
        return h

    fam_member: dict[str, str] = {}
    for f in F.values():
        members = [f.get("father_handle"), f.get("mother_handle")]
        members += [r.get("ref") for r in f.get("child_ref_list") or [] if isinstance(r, dict)]
        members = [m for m in members if m in P]
        for m in members:
            parent.setdefault(m, m)
        for m in members[1:]:
            parent[find(m)] = find(members[0])
        if members:
            fam_member[f["handle"]] = members[0]
    comp = {h: find(h) for h in parent}
    comps: dict[str, list[str]] = defaultdict(list)
    for h, c in comp.items():
        comps[c].append(h)
    lowest = {c: min((P[h].get("gramps_id") or h for h in hs), key=id_order) for c, hs in comps.items()}
    root_h = next((h for h, p in P.items() if p.get("gramps_id") == root), None) if root else None
    main = comp[root_h] if root_h in comp else (
        min(comps, key=lambda c: (-len(comps[c]), id_order(lowest[c]))) if comps else None)
    return comp, comps, lowest, main, fam_member


# `ark:/12345/abc123` or the written-out `ark 12345/abc123`. The id is the whole run of characters up to a space or a
# `/` (a view or a path follows a `/`), less a closing stop or bracket. It is taken only when it is at least 8 letters
# or digits, joined by single `-`, `.`, `_`, `=`, `~`, `*`, `+`, `@` or `$`. Anything else (`--`, `%2D`, a stray mark)
# is not read as an ark at all, and is never cut down to a prefix that could match another ark.
_ARK = re.compile(r"\bark(?::/?|\s+)(\d{4,9})/([^\s/]+)", re.I)
_ARK_ID = re.compile(r"[A-Za-z0-9]{8,}(?:[-._=~*+@$][A-Za-z0-9]+)*")


def source_arks(src: dict, notes: dict) -> set[tuple[str, str]]:
    """The archive arks a source names, by its own text, its attributes and its notes."""
    texts = [src.get("title") or "", src.get("abbrev") or "", src.get("pubinfo") or ""]
    texts += [str(a.get("value") or "") for a in src.get("attribute_list", [])]
    for h in src.get("note_list", []):
        t = (notes.get(h) or {}).get("text")
        texts.append(t.get("string", "") if isinstance(t, dict) else str(t or ""))
    out = set()
    for m in _ARK.finditer("\n".join(texts)):
        name = m[2].rstrip(".,;:!?)]}'\"")
        if _ARK_ID.fullmatch(name):
            out.add((m[1], name.lower()))
    return out


def source_ark_checks(T: dict, out: Findings, in_scope) -> None:
    """One register entered as two sources: the same archive ark in both. Sources made one per act can share a
    register on purpose, so this is for information only."""
    by_ark: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for src in T["sources"].values():
        for ark in sorted(source_arks(src, T["notes"])):
            by_ark[ark].append(src)
    # one finding per set of sources, naming every ark they share: two findings with one key would keep only the first
    by_group: dict[str, list[str]] = defaultdict(list)
    for (naan, name), ss in sorted(by_ark.items()):
        if len(ss) > 1 and any(in_scope("sources", x["handle"]) for x in ss):
            key = ",".join(sorted((x.get("gramps_id") or x["handle"] for x in ss), key=id_order))
            by_group[key].append(f"ark {naan}/{name}")
    for key, arks in by_group.items():
        out.add("dup-source-ark", key, "; ".join(arks))


def date_precision_checks(T: dict, out: Findings, in_scope) -> None:
    """A date copied from a table or computed from an age: "about" and "estimated" together hedge twice, and an
    "estimated" date that still has a day claims a precision nobody read. For information only."""
    for e in T["events"].values():
        dt = e.get("date") or {}
        if dt.get("quality") != 1 or not in_scope("events", e["handle"]):
            continue
        v = dt.get("dateval") or [0, 0, 0, False]
        if dt.get("modifier") == 3:
            out.add("date-false-precision", e.get("gramps_id") or e["handle"], "about and estimated together")
        elif v[0]:
            out.add("date-false-precision", e.get("gramps_id") or e["handle"], "estimated, yet it names a day")


def hygiene_checks(T: dict, out: Findings, in_scope) -> None:
    """The checks for information only that read sources and dates; one call in `run_checks`."""
    source_ark_checks(T, out, in_scope)
    date_precision_checks(T, out, in_scope)
    homonyms.install(T, out, in_scope, person_name, id_order)


# Deliberately narrow headings, not a general classifier or a translation engine.
# Only a leading kind, optionally following one comma-separated place, is evidence here.
_EVENT_HEADINGS = {
    "Birth": ("birth", "naissance", "nacimiento"),
    "Baptism": ("baptism", "bapteme", "bautismo"),
    "Marriage": ("marriage", "mariage", "matrimonio"),
    "Burial": ("burial", "sepulture", "entierro", "sepultura"),
    "Death": ("death", "deces", "defuncion"),
}
_HEADING_TYPES = {word: kind for kind, words in _EVENT_HEADINGS.items() for word in words}
_HEADING_WORD = re.compile(r"\b(?:" + "|".join(_HEADING_TYPES) + r")\b")
_UNCERTAIN_HEADING = re.compile(r"\b(?:no|not|non|pas|sin|sans|possible|possibly|probable|probably|maybe|perhaps|uncertain|uncertainly|probablemente|posible|posiblemente|hipotetico|hipotetica|douteux|douteuse|incertain|incertaine|peut|hypothese|hipotesis)\b|[?]")


def event_description_checks(T, out, in_scope):
    """One review-only row per event, however many people refer to it. Never infers a fact."""
    owners = defaultdict(set)
    scoped = set()
    for ns in ("people", "families"):
        for obj in T[ns].values():
            for ref in obj.get("event_ref_list") or []:
                handle = ref.get("ref")
                owners[handle].add(obj.get("gramps_id") or obj["handle"])
                if in_scope(ns, obj["handle"]):
                    scoped.add(handle)
    for handle, event in T["events"].items():
        if not (in_scope("events", handle) or handle in scoped):
            continue
        text = "".join(c for c in unicodedata.normalize("NFKD", event.get("description") or "").casefold()
                       if not unicodedata.combining(c))
        if _UNCERTAIN_HEADING.search(text):
            continue
        candidates = {_HEADING_TYPES[m.group()] for m in _HEADING_WORD.finditer(text)}
        if len(candidates) != 1:
            continue
        first = next((m for part in text.split(",", 1) if (m := _HEADING_WORD.match(part.lstrip()))), None)
        kind = _HEADING_TYPES[first.group()] if first else None
        stored = type_label(event.get("type"))
        if not kind or stored not in _EVENT_HEADINGS or kind == stored:
            continue
        out.add("event-type-description", event.get("gramps_id") or handle,
                f"stored {stored}; description heading {kind}; owners: "
                f"{','.join(sorted(owners[handle])) or '(unreferenced)'}. "
                "Review the cited original and current object before changing type or vital pointers; "
                "description is only a clue, nothing changed")


def check_vital_pointers(T, out):
    # birth and death pointers
    E = T["events"]
    for p in T["people"].values():
        erl = p.get("event_ref_list", [])
        for field, typ in (("birth_ref_index", "Birth"), ("death_ref_index", "Death")):
            i = p.get(field, -1)
            primaries = [r for r in erl if type_label(r.get("role")) == "Primary"
                         and type_label(E.get(r.get("ref"), {}).get("type")) == typ]
            gid = p.get("gramps_id")
            if i == -1:
                if primaries:
                    out.add("birth-death-pointer", f"{gid} {field}", f"Primary {typ} but the pointer is -1")
            elif type(i) is not int or not 0 <= i < len(erl):
                out.add("birth-death-pointer", f"{gid} {field}", f"{i} is out of range")
            else:
                r = erl[i]
                e = E.get(r.get("ref"))
                fallbacks = ({"Baptism", "Christening", "Stillbirth"} if typ == "Birth" else
                             {"Burial", "Cremation", "Cause Of Death", "Probate", "Stillbirth"})
                accepted = {typ} if primaries else {typ}.union(fallbacks)
                if not e or type_label(e.get("type")) not in accepted or type_label(r.get("role")) != "Primary":
                    got = f"{e.get('gramps_id')} {e.get('type')} {r.get('role')}" if e else "a missing event"
                    out.add("birth-death-pointer", f"{gid} {field}", f"points at {got}")


class _Refs:
    """What the reference walk shares: the tree, the findings, and the handles found referenced, by type."""

    def __init__(self, tree: Tree, out: Findings):
        self.tree = tree
        self.T = tree.objs
        self.out = out
        self.referenced: dict[str, set] = defaultdict(set)


def _label(T: dict, t: str, h: str) -> str:
    return T[t][h].get("gramps_id") or h if h in T[t] else h


def _mark_ref(w: _Refs, owner: str, p: str, t: str, h) -> None:
    if h in w.T[t]:
        w.referenced[t].add(h)
    else:
        w.out.add("dangling-ref", f"{owner} {p} -> {t} {h}")


def _walk_handle_list(w: _Refs, owner: str, p: str, k: str, v: list) -> None:
    t = HANDLE_LISTS[k]
    if t == "tags" and not w.tree.has_tags:
        return
    seen = set()
    for h in v:
        if h in seen:
            w.out.add("repeated-ref", f"{owner} {p} {_label(w.T, t, h)}")
        seen.add(h)
        _mark_ref(w, owner, p, t, h)


def _walk_ref_list(w: _Refs, owner: str, p: str, k: str, v: list) -> None:
    t = REF_LISTS[k]
    ident = REF_IDENTITY.get(k, ("ref",))
    seen = set()
    for r in v:
        if not isinstance(r, dict):
            continue
        h = r.get("ref")
        sig = tuple(repr(r.get(f)) for f in ident)
        if sig in seen:
            w.out.add("repeated-ref", f"{owner} {p} {_label(w.T, t, h)}")
        seen.add(sig)
        _mark_ref(w, owner, p, t, h)
        _walk(w, r, owner, f"{p}[{_label(w.T, t, h)}]")


def _walk_scalar(w: _Refs, owner: str, p: str, k: str, v) -> None:
    t = SCALARS[k]
    if not v:
        if k == "source_handle":
            w.out.add("citation-no-source", owner)
    elif v in w.T[t]:
        w.referenced[t].add(v)
    elif k == "place":
        other = next((tt for tt in w.T if v in w.T[tt]), None)
        w.out.add("place-not-place", f"{owner} {p}", f"holds {other or 'nothing'} {v}")
    else:
        w.out.add("dangling-ref", f"{owner} {p} -> {t} {v}")


def _walk_item(w: _Refs, owner: str, p: str, k: str, v) -> None:
    if k in HANDLE_LISTS and isinstance(v, list):
        _walk_handle_list(w, owner, p, k, v)
    elif k in REF_LISTS and isinstance(v, list):
        _walk_ref_list(w, owner, p, k, v)
    elif k in SCALARS:
        _walk_scalar(w, owner, p, k, v)
    elif k not in SKIP_KEYS and isinstance(v, (dict, list)):
        _walk(w, v, owner, p)


def _walk(w: _Refs, x, owner: str, path: str) -> None:
    if isinstance(x, list):
        for y in x:
            _walk(w, y, owner, path)
        return
    if not isinstance(x, dict):
        return
    if x.get("private") is True:
        w.out.add("private", f"{owner} {path or '(object)'}")
    for k, v in x.items():
        _walk_item(w, owner, f"{path}.{k}" if path else k, k, v)


def collect_references(tree: Tree, out: Findings) -> dict[str, set]:
    """Walk every object: private, repeated, dangling and misplaced references. Returns the referenced handles."""
    w = _Refs(tree, out)
    for objs in w.T.values():
        for o in objs.values():
            _walk(w, o, o.get("gramps_id") or o["handle"], "")
    return w.referenced


_ORPHAN_TYPES = (("events", "orphan-event"), ("citations", "orphan-citation"),
                 ("notes", "orphan-note"), ("media", "orphan-media"), ("repositories", "orphan-repository"))


def _event_owners(T: dict) -> set[str]:
    owners: set[str] = set()
    for t in ("people", "families"):
        for o in T[t].values():
            owners.update(r.get("ref") for r in o.get("event_ref_list", []))
    return owners


def orphan_checks(T: dict, out: Findings, referenced: dict[str, set]) -> None:
    # orphans: an event must hang from a person or a family, not only from a citation's backlink
    event_owner = _event_owners(T)
    for t, check in _ORPHAN_TYPES:
        owners = event_owner if t == "events" else referenced[t]
        for h, o in T[t].items():
            if h not in owners:
                out.add(check, o.get("gramps_id") or h)


def repository_info(T: dict, info: dict) -> None:
    # repositories: where each source is kept. A source is linked only when its repository is certain, so a
    # source without one is counted, not a finding; a tree with no repository at all does not use them.
    if T["repositories"]:
        info["sources without repository"] = sum(1 for o in T["sources"].values() if not o.get("reporef_list"))


def dup_media_checks(T: dict, out: Findings, in_scope) -> None:
    # the same file entered twice: Gramps keeps an md5 checksum per media object, the same identity gwt-apply's
    # add_media uses to skip a file already in the tree. Empty means the file was never read: nothing to compare
    by_checksum: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for h, o in T["media"].items():
        if o.get("checksum"):
            by_checksum[o["checksum"]].append((h, o.get("gramps_id") or h))
    for group in by_checksum.values():
        if len(group) > 1 and any(in_scope("media", h) for h, _ in group):
            out.add("dup-media", ",".join(sorted((i for _, i in group), key=id_order)), "same checksum")


def dup_repository_checks(T: dict, out: Findings) -> None:
    by_name: dict[str, list[str]] = defaultdict(list)
    for h, o in T["repositories"].items():
        if norm(o.get("name") or ""):
            by_name[norm(o["name"])].append(o.get("gramps_id") or h)
    for ids in by_name.values():
        if len(ids) > 1:
            out.add("dup-repository", ",".join(sorted(ids)))


def dup_citation_checks(T: dict, out: Findings, in_scope) -> None:
    # citations of one record entered twice: same source, same page. Not folded further (no b/v, no accents),
    # since "folio 12v" and "folio 12" are different pages
    by_page: dict[tuple, list[dict]] = defaultdict(list)
    for c in T["citations"].values():
        if not isinstance(c.get("page"), str):
            continue
        page = " ".join(c["page"].casefold().split())
        if page and c.get("source_handle"):
            by_page[(c["source_handle"], page)].append(c)
    for cs in by_page.values():
        if len(cs) > 1 and any(in_scope("citations", c["handle"]) for c in cs):
            out.add("dup-citation", ",".join(sorted((c.get("gramps_id") or c["handle"] for c in cs), key=id_order)))


def _family_parent_links(T: dict, out: Findings, f: dict) -> None:
    P = T["people"]
    fid = f.get("gramps_id")
    for k in ("father_handle", "mother_handle"):
        h = f.get(k)
        if h in P and f["handle"] not in P[h].get("family_list", []):
            out.add("family-backlink", f"{fid} {k} {_label(T, 'people', h)}", "missing from the person's family_list")


def _family_child_links(T: dict, out: Findings, f: dict) -> None:
    P = T["people"]
    fid = f.get("gramps_id")
    for c in f.get("child_ref_list", []):
        h = c.get("ref")
        if h in P and f["handle"] not in P[h].get("parent_family_list", []):
            out.add("family-backlink", f"{fid} child {_label(T, 'people', h)}", "missing from the person's parent_family_list")


def _family_side_backlinks(T: dict, out: Findings, f: dict) -> None:
    _family_parent_links(T, out, f)
    _family_child_links(T, out, f)
    if not f.get("father_handle") and not f.get("mother_handle") and not f.get("child_ref_list"):
        out.add("empty-family", f.get("gramps_id"))


def _person_side_backlinks(T: dict, out: Findings, p: dict) -> None:
    F = T["families"]
    pid = p.get("gramps_id")
    for fh in p.get("family_list", []):
        f = F.get(fh)
        if f and p["handle"] not in (f.get("father_handle"), f.get("mother_handle")):
            out.add("family-backlink", f"{pid} family_list {f.get('gramps_id')}", "not the father or mother there")
    for fh in p.get("parent_family_list", []):
        f = F.get(fh)
        if f and p["handle"] not in [c.get("ref") for c in f.get("child_ref_list", [])]:
            out.add("family-backlink", f"{pid} parent_family_list {f.get('gramps_id')}", "no child_ref there")


def family_backlink_checks(T: dict, out: Findings) -> None:
    # person <-> family, both ways
    for f in T["families"].values():
        _family_side_backlinks(T, out, f)
    for p in T["people"].values():
        _person_side_backlinks(T, out, p)


def _couples(T: dict) -> tuple[dict, dict]:
    P = T["people"]
    by_handles: dict[tuple, list] = defaultdict(list)
    by_names: dict[tuple, list] = defaultdict(list)
    for f in T["families"].values():
        a, b = f.get("father_handle"), f.get("mother_handle")
        if a in P and b in P:
            by_handles[(a, b)].append(f)
            by_names[(person_name(P[a]), person_name(P[b]))].append(f)
    return by_handles, by_names


def couple_checks(T: dict, out: Findings, in_scope) -> None:
    by_handles, by_names = _couples(T)
    for fs in by_handles.values():
        if len(fs) > 1:  # exact, so whole tree like the structural checks
            out.add("dup-couple", ",".join(sorted(f["gramps_id"] for f in fs)))
    for (na, nb), fs in by_names.items():
        if not na.strip() or not nb.strip():
            continue
        distinct = {(f["father_handle"], f["mother_handle"]) for f in fs}
        if len(distinct) > 1 and any(in_scope("families", f["handle"]) for f in fs):
            out.add("dup-couple-names", ",".join(sorted(f["gramps_id"] for f in fs)), f"{na} × {nb}")
    _homonym_couples(T, out, in_scope)


def _gregorian_year(date: dict) -> int | None:
    """The Gregorian year a date stands for, so dates in two calendars compare. A Gregorian date keeps its stored
    year; another calendar is converted through `dates.span`, and a date it cannot convert gives None: an unknown
    year, never the stored number read as Gregorian."""
    dv = date.get("dateval") or [0, 0, 0]
    if not date.get("calendar"):
        return dv[2] or None
    s = dates.span(date)
    if s is None or s.lo <= -dates.FAR or s.hi >= dates.FAR:
        return None
    return datetime.date.fromordinal((s.lo + s.hi) // 2).year


def _couple_years(T: dict, f: dict) -> set[int]:
    """The Gregorian years a family is dated by: its marriages and its children's births and baptisms."""
    E = T["events"]
    ys = set()
    for r in f.get("event_ref_list", []):
        e = E.get(r.get("ref"))
        if e and dates.kind(e.get("type")) in dates.MARRIAGE:
            ys.add(_gregorian_year(e.get("date") or {}))
    for c in f.get("child_ref_list", []):
        ch = T["people"].get(c.get("ref") if isinstance(c, dict) else None)
        if ch:
            ys.update(_gregorian_year(d) for d in _birth_dates(E, ch))
    ys.discard(None)
    return ys


def _homonym_couples(T: dict, out: Findings, in_scope) -> None:
    """Same groom's surname and bride's given name, a different groom: two couples a merge confused.

    Bucketed by (a groom's surname token, the bride's given name), so a tree where everyone shares one
    surname still only compares the couples that can match.
    """
    P = T["people"]
    buckets: dict[tuple, list] = defaultdict(list)
    for f in T["families"].values():
        if f.get("father_handle") not in P or f.get("mother_handle") not in P:
            continue
        ga, sa = _name_parts(P[f["father_handle"]])
        gba, _ = _name_parts(P[f["mother_handle"]])
        if not ga or not sa or not gba:
            continue
        for t in sa:
            buckets[(t, gba)].append((f, ga))
    names = {h: person_name(p) for h, p in P.items()}
    for cand in buckets.values():
        if len(cand) < 2:
            continue
        years = {id(f): _couple_years(T, f) for f, _ in cand}
        for i, (fa, ga) in enumerate(cand):
            for fb, gb in cand[i + 1:]:
                if (fa["father_handle"], fa["mother_handle"]) == (fb["father_handle"], fb["mother_handle"]):
                    continue
                if not gb or ga & gb:
                    continue
                ya, yb = years[id(fa)], years[id(fb)]
                if ya and yb and min(abs(x - y) for x in ya for y in yb) > 25:
                    continue
                if not any(in_scope("families", f["handle"]) for f in (fa, fb)):
                    continue
                key = ",".join(sorted(f["gramps_id"] for f in (fa, fb)))
                out.add("homonym-couple", key,
                        f"{names[fa['father_handle']]} x {names[fa['mother_handle']]} and "
                        f"{names[fb['father_handle']]} x {names[fb['mother_handle']]}: same "
                        f"groom surname and bride given name, a different groom")


# people with the same name
def _birth_dates(E: dict, p: dict) -> list[dict]:
    """The dates of a person's Primary Birth and Baptism events that name a year, plain or "about" only:
    "before 1800" says nothing about 1800."""
    got = []
    for r in p.get("event_ref_list", []):
        e = E.get(r.get("ref"))
        if not e or type_label(r.get("role")) != "Primary" or type_label(e.get("type")) not in ("Birth", "Baptism"):
            continue
        d = e.get("date") or {}
        if d.get("modifier", 0) in (0, 3) and (d.get("dateval") or [0, 0, 0])[2]:
            got.append(d)
    return got


def _births(E: dict, p: dict) -> set[tuple[int, int, int]]:
    return {(dv[2], dv[1], dv[0]) for dv in (d["dateval"] for d in _birth_dates(E, p))}


def _compatible(xs, ys) -> bool:
    return any(x[0] == y[0] and (not x[1] or not y[1] or x[1] == y[1]) and (not x[2] or not y[2] or x[2] == y[2])
               for x in xs for y in ys)


def _parent_names(T: dict, p: dict) -> set:
    P, F = T["people"], T["families"]
    got: set = set()
    for fh in p.get("parent_family_list", []):
        f = F.get(fh) or {}
        got |= {person_name(P[h]) for h in (f.get("father_handle"), f.get("mother_handle")) if h in P}
    return got


def _spouse_names(T: dict, p: dict) -> set:
    P, F = T["people"], T["families"]
    got: set = set()
    for fh in p.get("family_list", []):
        f = F.get(fh) or {}
        got |= {person_name(P[h]) for h in (f.get("father_handle"), f.get("mother_handle"))
                if h in P and h != p["handle"]}
    return got


def _child_names(T: dict, p: dict) -> set:
    P, F = T["people"], T["families"]
    got: set = set()
    for fh in p.get("family_list", []):
        f = F.get(fh) or {}
        got |= {person_name(P[c.get("ref")]) for c in f.get("child_ref_list", []) if c.get("ref") in P}
    return got


def _kin(T: dict, p: dict) -> tuple[set, set, set]:
    return (_parent_names(T, p) - {""}, _spouse_names(T, p) - {""}, _child_names(T, p) - {""})


def _parent_handles(T: dict, p: dict) -> set:
    P, F = T["people"], T["families"]
    out_: set = set()
    for fh in p.get("parent_family_list", []):
        f = F.get(fh) or {}
        out_ |= {h for h in (f.get("father_handle"), f.get("mother_handle")) if h in P}
    return out_


def _parent_and_child(T: dict, a: str, b: str) -> bool:
    """A person is never their own parent: a father and a son with one name are two people."""
    P = T["people"]
    return a in _parent_handles(T, P[b]) or b in _parent_handles(T, P[a])


def _kin_why(pp: set, pq: set, sp: set, sq: set, _cp: set, _cq: set) -> str:
    return "same parent" if pp & pq else "same spouse" if sp & sq else "same child"


def _years_differ(bp: set, bq: set):
    return bp and bq and not ({x[0] for x in bp} & {x[0] for x in bq})


def _births_apart(T: dict, p: dict, q: dict) -> bool:
    a = homonyms._homonym_birth_span(p, T['events'])
    b = homonyms._homonym_birth_span(q, T['events'])
    return bool(a and b) and (a.hi < b.lo or b.hi < a.lo)


def _same_name_pair(T: dict, out: Findings, n: str, facts: dict, p: dict, q: dict) -> None:
    bp, pp, sp, cp = facts[p["handle"]]
    bq, pq, sq, cq = facts[q["handle"]]
    pair = ",".join(sorted((p.get("gramps_id") or p["handle"], q.get("gramps_id") or q["handle"])))
    if bp and bq and _compatible(bp, bq):
        out.add("dup-person-birth", pair, n)
    # a shared relative proves nothing when one is the other's parent; a shared birth date still does
    if (pp & pq or sp & sq or cp & cq) and not _years_differ(bp, bq) \
            and not _parent_and_child(T, p["handle"], q["handle"]) and not _births_apart(T, p, q):
        out.add("dup-person-relative", pair, f"{n}, {_kin_why(pp, pq, sp, sq, cp, cq)}")


def _name_groups(P: dict) -> dict[str, list]:
    names: dict[str, list] = defaultdict(list)
    for p in P.values():
        n = person_name(p)
        if len(n.split()) >= 2:  # a lone first name matches half the tree
            names[n].append(p)
    return names


def same_name_checks(T: dict, out: Findings, in_scope) -> None:
    E = T["events"]
    for n, group in _name_groups(T["people"]).items():
        if len(group) < 2 or not any(in_scope("people", p["handle"]) for p in group):
            continue
        facts = {p["handle"]: (_births(E, p), *_kin(T, p)) for p in group}
        # Both hints require a common year when both people have years. Keep undated
        # people in the comparison, and visit each pair once even with several births.
        by_year = defaultdict(set)
        undated = set()
        for i, p in enumerate(group):
            years = {y for y, _, _ in facts[p["handle"]][0]}
            if years:
                previous = undated.union(*(by_year[y] for y in years))
                for y in years:
                    by_year[y].add(i)
            else:
                previous = range(i)
                undated.add(i)
            for j in previous:
                q = group[j]
                if in_scope("people", p["handle"]) or in_scope("people", q["handle"]):
                    _same_name_pair(T, out, n, facts, q, p)


# the same person written with an extra given name or surname: «Vicente» and «Miguel Vicente»
def _tokens(s: str) -> frozenset:
    return frozenset(t for t in norm(s).split() if t not in PARTICLES)


def _name_parts(p: dict) -> tuple[frozenset, frozenset]:
    n = p.get("primary_name") or {}
    surnames = " ".join(s.get("surname", "") for s in n.get("surname_list", []))
    return _tokens(n.get("first_name", "")), _tokens(surnames)


def _name_index(P: dict) -> tuple[dict, dict, dict]:
    # Index distinct spellings. Exact matches already have their own check.
    groups = defaultdict(list)
    for h, p in P.items():
        g, s = _name_parts(p)
        if g and s:
            groups[g, s].append(h)
    by_surname = defaultdict(list)
    by_given = defaultdict(list)
    for g, s in groups:
        for t in s:
            by_surname[t].append((g, s))
        for t in g:
            by_given[t].append((g, s))
    return groups, by_surname, by_given


class _NameSets:
    """The distinct word sets of one side of the spellings (all given names, or all surnames). A village has thousands
    of spellings and few of these, so the sets related to one are worked out once."""

    def __init__(self, sides):
        self.beside = defaultdict(set)  # word set -> the word sets found on the other side of it
        for words, other in sides:
            self.beside[words].add(other)
        self._by_word = defaultdict(list)
        for words in self.beside:
            for w in words:
                self._by_word[w].append(words)
        self._related = {}

    def cost(self, words: frozenset) -> int:
        """How many sets `related` looks at for these words."""
        return sum(len(self._by_word[w]) for w in words)

    def related(self, words: frozenset) -> set:
        """The sets that hold these words or that these words hold, themselves included."""
        if words not in self._related:
            self._related[words] = {o for w in words for o in self._by_word[w] if words <= o or o <= words}
        return self._related[words]


SHORT_WALK = 32  # spellings compared one by one without asking whether the name sets would be quicker


class _Spellings:
    """Every distinct (given names, surnames) of the tree, to find the ones that may be the same person."""

    def __init__(self, groups: dict, by_surname: dict, by_given: dict):
        self.groups, self.by_surname, self.by_given = groups, by_surname, by_given

    # Made at the first long walk: a tree of rare names never needs them.
    given = cached_property(lambda self: _NameSets(self.groups))
    surnames = cached_property(lambda self: _NameSets((s, g) for g, s in self.groups))
    place = cached_property(lambda self: {pair: n for n, pair in enumerate(self.groups)})

    def candidates(self, g: frozenset, s: frozenset) -> set:
        # A match shares a surname and a given name. Walk the shorter index.
        by_s, by_g = sum(len(self.by_surname[t]) for t in s), sum(len(self.by_given[t]) for t in g)
        words, index = (s, self.by_surname) if by_s <= by_g else (g, self.by_given)
        walk = min(by_s, by_g)
        if walk <= SHORT_WALK or walk <= self.given.cost(g) + self.surnames.cost(s):  # a rare name: nothing to gain
            return {pair for t in words for pair in index[t] if _fuzzy_related(g, s, *pair)}
        if words is s:
            found = [(gc, sc) for sc in self.surnames.related(s) for gc in self.given.related(g) & self.surnames.beside[sc]]
        else:
            found = [(gc, sc) for gc in self.given.related(g) for sc in self.surnames.related(s) & self.given.beside[gc]]
        # In the order of the walk above: two people with one Gramps ID share a finding, and the first one words it.
        side, order = (1 if words is s else 0), list(words)
        found.sort(key=lambda pair: (next(n for n, t in enumerate(order) if t in pair[side]), self.place[pair]))
        return {pair for pair in found if pair != (g, s)}


def _fact(T: dict, facts: dict, h: str) -> tuple:
    if h not in facts:
        P = T["people"]
        facts[h] = ({x[0] for x in _births(T["events"], P[h])}, *_kin(T, P[h]))
    return facts[h]


def _parents_by_name(T: dict, h: str) -> dict[str, set]:
    P, F = T["people"], T["families"]
    got: dict[str, set] = defaultdict(set)
    for fh in P[h].get("parent_family_list", []):
        f = F.get(fh) or {}
        for x in (f.get("father_handle"), f.get("mother_handle")):
            if x in P:
                got[person_name(P[x])].add(x)
    return got


def _is_birth_child(c: dict, h: str) -> bool:
    return c.get("ref") == h and dates.kind(c.get("frel")) in BIOLOGICAL \
        and dates.kind(c.get("mrel")) in BIOLOGICAL


def _parent_pair_names(P: dict, f: dict) -> tuple[str, str] | None:
    fa, mo = (person_name(P[x]) if x in P else ""
              for x in (f.get("father_handle"), f.get("mother_handle")))
    return (fa, mo) if fa and mo else None


def _birth_parents(T: dict, h: str) -> tuple[str, str] | None:
    """Names of the father and mother of the first family the person is a birth child of, both named."""
    P, F = T["people"], T["families"]
    for fh in P[h].get("parent_family_list", []):
        f = F.get(fh) or {}
        for c in f.get("child_ref_list", []):
            if _is_birth_child(c, h):
                return _parent_pair_names(P, f)
    return None


def _touched(T: dict, in_scope, h: str) -> bool:
    """In scope, or in a family that is: an old person the run gave a new spouse or parents."""
    p = T["people"][h]
    return in_scope("people", h) or any(
        in_scope("families", fh) for fh in p.get("family_list", []) + p.get("parent_family_list", []))


def _fuzzy_related(g: frozenset, s: frozenset, gc: frozenset, sc: frozenset) -> bool:
    if (g, s) == (gc, sc):
        return False
    return (g <= gc or gc <= g) and (s <= sc or sc <= s)


def _fuzzy_why(T: dict, facts: dict, h: str, c: str) -> str | None:
    yp, pp, sp, cp = _fact(T, facts, h)
    yq, pq, sq, cq = _fact(T, facts, c)
    near = any(abs(a - b) <= 2 for a in yp for b in yq)
    # siblings share their parents: a parent counts only when each side has its own copy of them
    if pp & pq:
        ph, qh = _parents_by_name(T, h), _parents_by_name(T, c)
        pp = {n for n in pp & pq if ph[n] != qh[n]}
    kin_shared = (pp & pq or sp & sq or cp & cq) and not _parent_and_child(T, h, c)
    if near or (kin_shared and not (yp and yq) and not _births_apart(T, T["people"][h], T["people"][c])):
        return "birth within 2 years" if near else _kin_why(pp, pq, sp, sq, cp, cq)
    return None


def _fuzzy_pair(T: dict, out: Findings, facts: dict, skipped: set, h: str, c: str) -> None:
    why = _fuzzy_why(T, facts, h, c)
    if why is None:
        return
    P = T["people"]
    pair = ",".join(sorted((P[h]["gramps_id"], P[c]["gramps_id"])))
    # namesakes: each has a father and a mother, and both differ by name, so two people
    bh, bc = _birth_parents(T, h), _birth_parents(T, c)
    if bh and bc and bh[0] != bc[0] and bh[1] != bc[1]:
        skipped.add(pair)
        return
    out.add("dup-person-fuzzy", pair, f"{person_name(P[h])} / {person_name(P[c])}, {why}")


def fuzzy_person_checks(T: dict, out: Findings, in_scope, info: dict) -> None:
    groups, by_surname, by_given = _name_index(T["people"])
    spellings = _Spellings(groups, by_surname, by_given)
    facts: dict[str, tuple] = {}
    skipped: set[str] = set()
    touched = {h for h in T["people"] if _touched(T, in_scope, h)}
    for (g, s), members in groups.items():
        scoped = [h for h in members if h in touched]
        if not scoped:
            continue
        for candidate in spellings.candidates(g, s):
            for h in scoped:
                for c in groups[candidate]:
                    if c not in touched or h < c:
                        _fuzzy_pair(T, out, facts, skipped, h, c)
    info["dup-person-fuzzy skipped, parents differ by name"] = sorted(skipped, key=id_order)


def _vital_by_type(E: dict, o: dict, role: str) -> dict[str, list]:
    by_type: dict[str, list] = defaultdict(list)
    for r in o.get("event_ref_list", []):
        e = E.get(r.get("ref"))
        typ = type_label(e.get("type")) if e else ""
        if typ in VITAL and type_label(r.get("role")) == role:
            by_type[typ].append(e)
    return by_type


def dup_vital_event_checks(T: dict, out: Findings, in_scope) -> None:
    # two vital events of one type on one person or family
    E = T["events"]
    for t, role in (("people", "Primary"), ("families", "Family")):
        for o in T[t].values():
            for typ, es in _vital_by_type(E, o, role).items():
                if len(es) > 1 and (in_scope(t, o["handle"]) or any(in_scope("events", e["handle"]) for e in es)):
                    ids = ",".join(sorted(e["gramps_id"] for e in es))
                    out.add("dup-vital-event", f"{o['gramps_id']} {typ} {ids}")


def place_coord_checks(T: dict, out: Findings) -> None:
    # places and events
    used = {e.get("place") for e in T["events"].values() if e.get("place") in T["places"]}
    for h in used:
        pl = T["places"][h]
        if not (str(pl.get("lat") or "").strip() and str(pl.get("long") or "").strip()):
            out.add("place-no-coords", pl.get("gramps_id") or h)


# an event whose description names a place of the tree, but not the one it points at
def chain_names(T: dict, h: str) -> set[str]:
    """The place's own name and the names of every place that encloses it, by every placeref."""
    seen: set[str] = set()
    names: set[str] = set()
    todo = [h]
    while todo:
        h = todo.pop()
        if h in seen or h not in T["places"]:
            continue
        seen.add(h)
        pl = T["places"][h]
        names.add(norm(re.sub(r"[^\w]+", " ", (pl.get("name") or {}).get("value") or "")))
        todo += [r.get("ref") for r in pl.get("placeref_list") or []]
    return names - {""}


def named_places(T: dict) -> dict[str, str]:
    """The folded name of every place whose name is long enough to look for in a description."""
    place_words = {}
    for h, pl in T["places"].items():
        n = norm(re.sub(r"[^\w]+", " ", (pl.get("name") or {}).get("value") or ""))
        if len(n) >= 4:
            place_words[h] = n
    return place_words


def places_by_name(T: dict) -> tuple[dict[str, list[str]], set[int]]:
    """The places under each folded name, and how many words those names have, so a description looks up its own
    words instead of trying every place of the tree."""
    by_name: dict[str, list[str]] = defaultdict(list)
    for h, n in named_places(T).items():
        by_name[n].append(h)
    return by_name, {len(n.split()) for n in by_name}


def described_places(by_name: dict[str, list[str]], lengths: set[int], words: list) -> dict[str, str]:
    """The folded name of every place that the description names, as whole words in a row."""
    folded = [w for w, _ in words]
    runs = {" ".join(folded[i:i + k]) for k in lengths for i in range(len(folded) - k + 1)}
    return {h: n for n in runs if n in by_name for h in by_name[n]}


def place_label(T: dict, h: str) -> str:
    """The place as the tree writes it, with its ID, so a person can find it (norm folds the name)."""
    return f"{(T['places'][h].get('name') or {}).get('value')} ({_label(T, 'places', h)})"


def event_holders(T: dict) -> dict[str, list]:
    # who is on each event: the people who point at it, and both spouses of a family that points at it
    on_event: dict[str, list] = defaultdict(list)
    for p in T["people"].values():
        for r in p.get("event_ref_list") or []:
            on_event[r.get("ref")].append(p)
    for f in T["families"].values():
        for r in f.get("event_ref_list") or []:
            on_event[r.get("ref")] += [T["people"][x] for x in (f.get("father_handle"), f.get("mother_handle"))
                                       if x in T["people"]]
    return on_event


def own_names(on_event: dict[str, list], h: str) -> set[str]:
    """Every given name and surname of the people on the event, whole and word by word, folded."""
    names: set[str] = set()
    for p in on_event.get(h, []):
        n = p.get("primary_name") or {}
        for part in [n.get("first_name") or ""] + [s.get("surname") or "" for s in n.get("surname_list", [])]:
            part = norm(re.sub(r"[^\w]+", " ", part))
            names |= {part, *part.split()}
    return names - {""}


def _words_before(raw: list[str], i: int) -> tuple[list[str], str | None]:
    before, stop = [], None
    for t in reversed(raw[:i]):
        if t in ("'", "’"):
            continue
        if not t[0].isalnum():
            stop = t
            break
        before.insert(0, t)
    return before, stop


def origin(raw: list[str], i: int) -> bool:
    """The words before raw[i], back to the last punctuation, name a person's origin or home: «natural de»,
    «vecino del lugar de», «domicilié à», or a clause that opens with «de» («Juan, de Otropueblo»)."""
    before, stop = _words_before(raw, i)
    k = len(before)
    while k and before[k - 1] in ORIGIN_FILLER:
        k -= 1
    if k == len(before):
        return False
    return ((k == 0 and before[0] in ("de", "del", "d") and (stop is None or stop in ORIGIN_CLAUSE_BREAK))
            or (k > 0 and before[k - 1].startswith(ORIGIN_WORDS)))


def as_event_place(n: str, words: list, raw: list[str], residence: bool) -> bool:
    """Some match of n is not a person's origin or home."""
    ns = n.split()
    return any([w for w, _ in words[j:j + len(ns)]] == ns and (residence or not origin(raw, words[j][1]))
               for j in range(len(words)))


def _description_words(e: dict) -> tuple[list[str], list, str]:
    text = "".join(c for c in unicodedata.normalize("NFD", (e.get("description") or "").lower())
                   if unicodedata.category(c) != "Mn")
    raw = re.findall(r"[^\W_]+|[^\w\s]", text)
    # each folded word with the position of its raw word, so a match can look at the words before it
    words = [(w, i) for i, t in enumerate(raw) if t[0].isalnum() for w in [norm(t)] if w]
    desc = " ".join(w for w, _ in words)
    return raw, words, desc


def _place_hits(place_words: dict, own: set, people: set, words: list, raw: list[str],
                residence: bool) -> dict[str, str]:
    # a name that is a given name or surname of someone on the event is that person, not a place
    hits = {oh: n for oh, n in place_words.items()
            if n not in own and n not in people and as_event_place(n, words, raw, residence)}
    # a name inside a longer one that also matched («Otropueblo» in «Parroquia de Otropueblo») adds nothing
    hits = {oh: n for oh, n in hits.items() if not any(f" {n} " in f" {m} " and n != m for m in hits.values())}
    return hits


def _event_place_check(T: dict, out: Findings, in_scope, by_name: dict, lengths: set, on_event: dict,
                       e: dict) -> None:
    h = e.get("place")
    raw, words, desc = _description_words(e)
    if h not in T["places"] or not desc or not in_scope("events", e["handle"]):
        return
    own = chain_names(T, h)
    padded = f" {desc} "
    if any(f" {n} " in padded for n in own):
        return
    people = own_names(on_event, e["handle"])
    # on a residence, where someone lives («vecino de X») is the event's own place
    residence = type_label(e.get("type")) == "Residence"
    hits = _place_hits(described_places(by_name, lengths, words), own, people, words, raw, residence)
    if hits:
        out.add("place-vs-description", e["gramps_id"],
                f"place {place_label(T, h)}, description names {', '.join(sorted(place_label(T, oh) for oh in hits))}")


def place_vs_description_checks(T: dict, out: Findings, in_scope) -> None:
    by_name, lengths = places_by_name(T)
    on_event = event_holders(T)
    for e in T["events"].values():
        _event_place_check(T, out, in_scope, by_name, lengths, on_event, e)


def event_place_info(T: dict, info: dict, scope, in_scope) -> None:
    no_place = [e for e in T["events"].values() if not e.get("place")]
    info["events without place"] = len(no_place)
    if scope is not None:
        info["events without place, in scope"] = sorted(
            e["gramps_id"] for e in no_place if in_scope("events", e["handle"]))


def _sensitive_media(T: dict, out: Findings, in_scope, p: dict) -> None:
    for r in p["media_list"]:
        m = T["media"].get(r.get("ref"))
        if not m or r.get("private") or m.get("private"):  # already private: nothing left to fix
            continue
        if not (in_scope("people", p["handle"]) or in_scope("media", m["handle"])):
            continue
        attrs = [str(a.get("value", "")) for a in m.get("attribute_list", [])]
        kind = sensitive_kind(m.get("path", ""), m.get("desc", ""), *attrs)
        if kind:
            out.add("living-media-sensitive", f"{p['gramps_id']} {m['gramps_id']}", kind)


def living_media_checks(T: dict, out: Findings, in_scope) -> None:
    # media of a possibly living person that looks like an ID document or an address
    this_year = datetime.date.today().year
    for p in T["people"].values():
        if not p.get("media_list") or p.get("private"):
            continue
        if not possibly_living(p, T["events"], this_year):
            continue
        _sensitive_media(T, out, in_scope, p)


def surname_marker_checks(T: dict, out: Findings) -> None:
    # placeholder markers in surnames
    for p in T["people"].values():
        for n in [p.get("primary_name") or {}] + (p.get("alternate_names") or []):
            for s in n.get("surname_list", []):
                if "[" in (s.get("surname") or ""):
                    out.add("surname-marker", f"{p['gramps_id']} {s['surname']}")


def _fold_text(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def _note_text(n: dict) -> str:
    text = n.get("text")
    return text.get("string", "") if isinstance(text, dict) else str(text or "")


def _marker_open(word: re.Pattern, text: str) -> bool:
    # each mention counts on its own: one discarded hypothesis does not hide another still open
    if any(not NOTE_DISCARDED_AFTER.match(text, m.end())
           and not NOTE_DISCARDED_BEFORE.search(text[:m.start()]) for m in word.finditer(text)):
        return True
    return False


def _note_marker_stem(T: dict, out: Findings, in_scope, tag_names: dict[str, str], stem: str) -> None:
    word = re.compile(rf"\b{stem}s?\b")
    wanted = {h for h, name in tag_names.items() if word.search(name)}
    if not wanted:
        return
    for n in T["notes"].values():
        if not in_scope("notes", n["handle"]) or wanted & set(n.get("tag_list") or []):
            continue
        text = _fold_text(_note_text(n))
        if _marker_open(word, text):
            out.add("note-marker-no-tag", f"{n['gramps_id']} {stem}")


def note_marker_checks(T: dict, out: Findings, in_scope) -> None:
    # a note that announces a hypothesis or a namesake but carries no such tag. Only where the tree already
    # has a tag of that name: a tree that does not use the convention is not blamed for it
    tag_names = {h: _fold_text(t.get("name") or "") for h, t in T["tags"].items()}
    for stem in NOTE_MARKERS:
        _note_marker_stem(T, out, in_scope, tag_names, stem)


def unconnected_checks(T: dict, out: Findings, scope, root: str | None) -> None:
    comp, comps, lowest, main, fam_member = family_components(T, root)
    if len(comps) <= 1:
        return
    hit = set(comps) if scope is None else (
        {comp[h] for t, h in scope if t == "people" and h in comp}
        | {comp[fam_member[h]] for t, h in scope if t == "families" and h in fam_member})
    for c in sorted(hit - {main}, key=lambda c: id_order(lowest[c])):
        ids = sorted((_label(T, "people", h) for h in comps[c]), key=id_order)
        out.add("unconnected", lowest[c],
                f"{len(ids)} people: {', '.join(ids[:5])}{', ...' if len(ids) > 5 else ''}; "
                f"main component ({lowest[main]}) has {len(comps[main])}")


def sort_findings(out: Findings) -> None:
    # the same tree gives the same report: checks keep their order, keys inside one check go in ID order
    first = {c: i for i, c in enumerate(dict.fromkeys(f["check"] for f in out.items))}
    out.items.sort(key=lambda i: (first[i["check"]], id_order(i["key"])))


def run_checks(tree: Tree, scope: set[tuple[str, str]] | None = None,
               root: str | None = None) -> tuple[list[dict], dict]:
    """Structural checks over the whole tree; duplicate checks need one object of each pair in scope.

    `scope` is the set of (type, handle) a run created or changed; None means every object.
    `root` is the Gramps ID whose family component is the main one; None means the largest.
    """
    T = tree.objs
    out = Findings()
    info: dict = {}
    in_scope = (lambda t, h: True) if scope is None else (lambda t, h: (t, h) in scope)
    referenced = collect_references(tree, out)
    orphan_checks(T, out, referenced)
    repository_info(T, info)
    dup_media_checks(T, out, in_scope)
    dup_repository_checks(T, out)
    dup_citation_checks(T, out, in_scope)

    from .event_duplicates import check_person_duplicates
    check_person_duplicates(T, out, in_scope)
    from .act_duplicates import check_same_act_people
    check_same_act_people(T, out, in_scope)
    hygiene_checks(T, out, in_scope)
    from .modifier_notes import check_modifier_notes
    check_modifier_notes(T, out, in_scope)

    event_description_checks(T, out, in_scope)
    check_vital_pointers(T, out)
    family_backlink_checks(T, out)
    couple_checks(T, out, in_scope)
    same_name_checks(T, out, in_scope)
    fuzzy_person_checks(T, out, in_scope, info)
    dup_vital_event_checks(T, out, in_scope)
    place_coord_checks(T, out)
    place_vs_description_checks(T, out, in_scope)
    event_place_info(T, info, scope, in_scope)
    living_media_checks(T, out, in_scope)
    surname_marker_checks(T, out)
    note_marker_checks(T, out, in_scope)
    unconnected_checks(T, out, scope, root)
    media_checks(T, tree.media_status, out, in_scope, info,
                 lambda t, h: _label(T, t, h), id_order)
    dated_checks(T, out, info)
    sort_findings(out)
    return out.items, info


def dated_checks(T: dict, out: Findings, info: dict) -> None:
    """Dates that contradict each other. Whole tree, like the structural checks.

    Every date is an interval (dates.span); a finding needs the intervals to be disjoint, so a vague date only
    widens what is allowed. The detail says `firm` when every date behind it is a plain day, month or year.
    A person with no Birth event is taken as born up to a year before their baptism (an infant baptism).
    """
    vit, unread = _vitals(T)
    _own_event_checks(T, out, vit)
    _parent_child_checks(T, out, vit)
    _baptism_checks(T, out, vit)
    _marriage_checks(T, out, vit)
    _spacing_checks(T, out, vit)
    _death_age_checks(T, out, vit)
    _marriage_age_stated_checks(T, out, vit)
    _ancestor_checks(T, out)
    info["dates not read"] = unread


def _gid(T: dict, t: str, h: str) -> str:
    return (T[t].get(h) or {}).get("gramps_id") or h


def _pick_events(E: dict, p: dict, types: set, pointer: str | None) -> list:
    """The person's Primary events of these types, the pointed-at one first."""
    refs = [r for r in p.get("event_ref_list", []) if type_label(r.get("role")) == "Primary"]
    events = [E.get(r.get("ref")) for r in refs]
    events = [e for e in events if e and dates.kind(e.get("type")) in types]
    i = p.get(pointer, -1) if pointer else -1
    erl = p.get("event_ref_list", [])
    pointed = E.get(erl[i].get("ref")) if type(i) is int and 0 <= i < len(erl) else None
    if pointed in events:
        events.remove(pointed)
        events.insert(0, pointed)
    return events


def _pick(E: dict, p: dict, types: set, pointer: str | None) -> tuple:
    """((event, span) or None, number of unreadable dates passed over): the first readable event."""
    unread = 0
    for e in _pick_events(E, p, types, pointer):
        s = dates.span(e.get("date"))
        if s:
            return (e, s), unread
        d = e.get("date") or {}
        if any((d.get("dateval") or [])[:3]) or d.get("text"):
            unread += 1
    return None, unread


def _vitals(T: dict) -> tuple[dict, int]:
    """({handle: {birth, baptism, death, burial: (event, span)}}, dates not read)."""
    specs = (("birth", dates.BIRTH, "birth_ref_index"), ("baptism", dates.BAPTISM, None),
             ("death", dates.DEATH, "death_ref_index"), ("burial", dates.BURIAL, None))
    vit: dict[str, dict] = {}
    unread = 0
    for h, p in T["people"].items():
        vit[h] = {}
        for name, types, pointer in specs:
            got, n = _pick(T["events"], p, types, pointer)
            unread += n
            if got:
                vit[h][name] = got
    return vit, unread


def _ev(kind_: str, pair) -> str:
    e, s = pair
    return f"{kind_} {e.get('gramps_id')} {s.text}"


def _firm(*spans) -> str:
    return "firm" if all(s.firm for s in spans) else "soft"


def _born(vit: dict, h: str):
    """(label, span) of a birth: the Birth event, else the baptism as its upper bound."""
    v = vit.get(h, {})
    if "birth" in v:
        return _ev("Birth", v["birth"]), v["birth"][1]
    if "baptism" in v:
        return _ev("Baptism", v["baptism"]), dates.birth_from_baptism(v["baptism"][1])
    return None


def _died(vit: dict, h: str):
    """(label, span) of a death: the Death event, else the burial, which bounds it from above."""
    v = vit.get(h, {})
    if "death" in v:
        return _ev("Death", v["death"]), v["death"][1]
    if "burial" in v:
        return _ev("Burial", v["burial"]), v["burial"][1]
    return None


def _event_order(out: Findings, pid: str, v: dict) -> None:
    order = (("birth", "baptism"), ("birth", "death"), ("baptism", "death"), ("death", "burial"))
    for first, then in order:
        if first in v and then in v and v[then][1].hi < v[first][1].lo:
            a, b = v[first], v[then]
            out.add("event-order", f"{pid} {a[0].get('gramps_id')} {b[0].get('gramps_id')}",
                    f"{_ev(then.capitalize(), b)} is before {_ev(first.capitalize(), a)} ({_firm(a[1], b[1])})")


def _lifespan(out: Findings, pid: str, v: dict) -> None:
    start = v.get("birth") or v.get("baptism")
    end = v.get("death") or v.get("burial")
    if start and end:
        least, _ = dates.years_between(start[1], end[1])
        if least > MAX_LIFESPAN:
            out.add("lifespan", pid, f"at least {least:.0f} years: {_ev('from', start)} to {_ev('to', end)} "
                                     f"({_firm(start[1], end[1])})")


# A stated age is read only beside a year/month/day word or in an attribute that names the age,
# so a year or a page number in the same text never counts.
_AGE_YEARS = re.compile(r"\b(\d{1,3})\s*(?:años|anos|ans|jahre|years?)\b", re.I)
# months, weeks and days: an age under one year, never a number of years
_UNDER_A_YEAR = r"(?:meses|mes|mois|monate|monat|months?|semanas|semaines|wochen|weeks?|días|dias|jours|tage|days?)"
_AGE_AGED = re.compile(r"\b(?:aged?|âgé|âgée|agee|agé|edad)\D{0,8}(\d{1,3})\b(?!\s*" + _UNDER_A_YEAR + r"\b)", re.I)
_AGE_BABY = re.compile(r"\b\d{1,2}\s*" + _UNDER_A_YEAR + r"\b", re.I)
AGE_TOLERANCE = 1  # years; acts often give the age loosely or count the running year of life


def _age_attribute(a: dict) -> bool:
    """An attribute whose type names the age (such as «Edad»); a «Concession: 30 ans» is not an age."""
    return any(w in norm(type_label(a.get("type"))).split() for w in ("edad", "age", "alter"))


def _age_texts(T: dict, e: dict) -> str:
    """Description, the values of attributes that name the age, and notes of the event, one blob."""
    texts = [str(e.get("description") or "")]
    texts += [str(a.get("value") or "") for a in e.get("attribute_list", []) if _age_attribute(a)]
    for h in e.get("note_list", []):
        t = (T["notes"].get(h) or {}).get("text")
        texts.append(t.get("string", "") if isinstance(t, dict) else str(t or ""))
    return "\n".join(texts)


def _stated_ages(T: dict, e: dict) -> list[int]:
    """Every age an event states, in whole years (a baby aged months or days reads as 0).

    An attribute that names the age (such as «Edad») comes first; then the description, the attribute
    values and the notes, beside a year word or «aged»/«âgé».
    """
    ages = []
    for a in e.get("attribute_list", []):
        value = str(a.get("value") or "").strip()
        if re.fullmatch(r"\d{1,3}", value) and _age_attribute(a):
            ages.append(int(value))
    blob = _age_texts(T, e)
    for pat in (_AGE_YEARS, _AGE_AGED):
        ages += [int(m.group(1)) for m in pat.finditer(blob)]
    if not ages and _AGE_BABY.search(blob):
        ages.append(0)
    return ages


def _stated_age(T: dict, e: dict) -> int | None:
    """The age a death event states, in whole years (a baby aged months or days reads as 0), or None."""
    ages = _stated_ages(T, e)
    return ages[0] if ages else None


def _death_age_checks(T: dict, out: Findings, vit: dict) -> None:
    """The age a death record states against the birth and death dates."""
    for h, v in vit.items():
        born = _born(vit, h)
        if "death" not in v or not born:
            continue
        stated = _stated_age(T, v["death"][0])
        if stated is None:
            continue
        least, most = dates.years_between(born[1], v["death"][1])
        if least - AGE_TOLERANCE <= stated <= most + AGE_TOLERANCE:
            continue
        out.add("death-age-mismatch", _gid(T, "people", h),
                f"{_ev('Death', v['death'])} says {stated} but the dates give {least:.1f} to {most:.1f}: "
                f"{born[0]} ({_firm(born[1], v['death'][1])})")


def _marriage_age_event(T: dict, out: Findings, vit: dict, fid: str, f: dict, e: dict, mar) -> None:
    """One marriage event: each age it states must fit at least one spouse."""
    stated = _stated_ages(T, e)
    if not stated:
        return
    spouses = []
    for role, ph in (("father", f.get("father_handle")), ("mother", f.get("mother_handle"))):
        if ph not in T["people"]:
            return  # a stated age may be the spouse's who is missing or not in the dump
        born = _born(vit, ph)
        if not born:
            return  # a stated age may be the other spouse's, whose dates are not in the tree
        least, most = dates.years_between(born[1], mar)
        spouses.append((role, least, most, born[1]))
    for age in stated:
        if any(least - AGE_TOLERANCE <= age <= most + AGE_TOLERANCE for _, least, most, _ in spouses):
            continue
        desc = "; ".join(f"{role} {least:.1f} to {most:.1f}" for role, least, most, _ in spouses)
        out.add("marriage-age-mismatch", f"{fid} {e.get('gramps_id')} {age}",
                f"Marriage {e.get('gramps_id')} {mar.text} says {age} but the spouses were {desc} "
                f"({_firm(mar, *(s[3] for s in spouses))})")


def _marriage_age_stated_checks(T: dict, out: Findings, vit: dict) -> None:
    """The ages a marriage record states against the spouses' births."""
    for fh, f in T["families"].items():
        fid = f.get("gramps_id") or fh
        for r in f.get("event_ref_list", []):
            e = T["events"].get(r.get("ref"))
            mar = e and dates.kind(e.get("type")) in dates.MARRIAGE and dates.span(e.get("date"))
            if mar:
                _marriage_age_event(T, out, vit, fid, f, e, mar)


def _own_event_checks(T: dict, out: Findings, vit: dict) -> None:
    """A person's own events."""
    for h, v in vit.items():
        pid = _gid(T, "people", h)
        _event_order(out, pid, v)
        _lifespan(out, pid, v)


def _parent_age(out: Findings, key: str, role: str, pb, cb) -> None:
    young, old = PARENT_AGE[role]
    least, most = dates.years_between(pb[1], cb[1])
    if most < young:
        out.add("parent-age", key, f"{role} at most {most:.1f} at the birth: {role} {pb[0]}, "
                                   f"child {cb[0]} ({_firm(cb[1], pb[1])})")
    elif least > old:
        out.add("parent-age", key, f"{role} at least {least:.1f} at the birth: {role} {pb[0]}, "
                                   f"child {cb[0]} ({_firm(cb[1], pb[1])})")


def _child_findings(out: Findings, key: str, role: str, pb, pd, cb) -> None:
    if pb and cb[1].hi < pb[1].lo:
        out.add("child-before-parent", key, f"child {cb[0]} is before {role} {pb[0]} ({_firm(cb[1], pb[1])})")
    elif pb:
        _parent_age(out, key, role, pb, cb)
    if pd and cb[1].lo > pd[1].hi + (POSTHUMOUS_DAYS if role == "father" else 0):
        out.add("child-after-parent-death", key,
                f"child {cb[0]} is after {role} {pd[0]} ({_firm(cb[1], pd[1])})")


def _parent_children(T: dict, out: Findings, vit: dict, fid: str, role: str, ph: str, f: dict) -> None:
    pb, pd = _born(vit, ph), _died(vit, ph)
    pg = _gid(T, "people", ph)
    for c in f.get("child_ref_list", []):
        ch = c.get("ref") if isinstance(c, dict) else None
        cb = _born(vit, ch) if ch in T["people"] else None
        if not cb or dates.kind(c.get("frel" if role == "father" else "mrel")) not in BIOLOGICAL:
            continue
        _child_findings(out, f"{fid} {pg} {_gid(T, 'people', ch)}", role, pb, pd, cb)


def _baptism_checks(T: dict, out: Findings, vit: dict) -> None:
    """A parent baptised after a child was born, and two spouses holding one baptism."""
    for fh, f in T["families"].items():
        fid = f.get("gramps_id") or fh
        parents = [(role, ph) for role, ph in (("father", f.get("father_handle")), ("mother", f.get("mother_handle")))
                   if ph in T["people"]]
        for role, ph in parents:
            bap = vit.get(ph, {}).get("baptism")
            if not bap:
                continue
            for c in f.get("child_ref_list", []):
                ch = c.get("ref") if isinstance(c, dict) else None
                cb = _born(vit, ch) if ch in T["people"] else None
                if cb and dates.kind(c.get("frel" if role == "father" else "mrel")) in BIOLOGICAL and cb[1].hi < bap[1].lo:
                    out.add("baptism-after-child", f"{fid} {_gid(T, 'people', ph)} {_gid(T, 'people', ch)}",
                            f"{role} {_ev('Baptism', bap)} is after child {cb[0]} ({_firm(bap[1], cb[1])})")
        if len(parents) == 2:
            key = f"{fid} {_gid(T, 'people', parents[0][1])} {_gid(T, 'people', parents[1][1])}"
            # one event held by both, dated or not: compared by handle before any date is read
            fa, mo = ({e["handle"] for e in _pick_events(T["events"], T["people"][ph], dates.BAPTISM, None)
                       if e.get("handle")} for _, ph in parents)
            a, b = (vit.get(ph, {}).get("baptism") for _, ph in parents)
            if a and b and _same_baptism(a, b):
                out.add("shared-baptism-spouses", key,
                        f"father {_ev('Baptism', a)} and mother {_ev('Baptism', b)} are the same event "
                        f"or the same day and place")
            elif fa & mo:
                shared = ",".join(sorted(_gid(T, "events", h) for h in fa & mo))
                out.add("shared-baptism-spouses", key, f"father and mother hold the same Baptism {shared}")


def _same_baptism(a, b) -> bool:
    """One event, or an exact day on both with the same place."""
    ea, eb = a[0], b[0]
    if ea.get("handle") and ea.get("handle") == eb.get("handle"):
        return True
    day = a[1].firm and b[1].firm and a[1].lo == a[1].hi == b[1].lo == b[1].hi
    return bool(day and ea.get("place") and ea.get("place") == eb.get("place"))


def _parent_child_checks(T: dict, out: Findings, vit: dict) -> None:
    """Parents and children."""
    for fh, f in T["families"].items():
        fid = f.get("gramps_id") or fh
        for role, ph in (("father", f.get("father_handle")), ("mother", f.get("mother_handle"))):
            if ph in T["people"]:
                _parent_children(T, out, vit, fid, role, ph, f)


def _marriage_findings(out: Findings, key: str, ml: str, role: str, mar, pb, pd, gender) -> None:
    if pd and mar.lo > pd[1].hi:
        out.add("marriage-after-death", key, f"{ml} is after {role} {pd[0]} ({_firm(mar, pd[1])})")
    if pb and mar.hi < pb[1].lo:
        out.add("marriage-before-birth", key, f"{ml} is before {role} {pb[0]} ({_firm(mar, pb[1])})")
    elif pb:
        least_age = MARRIAGE_AGE.get(gender, min(MARRIAGE_AGE.values()))
        _, most = dates.years_between(pb[1], mar)
        if most < least_age:
            out.add("marriage-age", key, f"{role} at most {most:.1f} at {ml}, {pb[0]} "
                                         f"({_firm(mar, pb[1])})")


def _marriage_spouses(T: dict, out: Findings, vit: dict, fid: str, e: dict, mar, f: dict) -> None:
    ml = _ev("Marriage", (e, mar))
    for role, ph in (("father", f.get("father_handle")), ("mother", f.get("mother_handle"))):
        if ph not in T["people"]:
            continue
        key = f"{fid} {e.get('gramps_id')} {_gid(T, 'people', ph)}"
        _marriage_findings(out, key, ml, role, mar, _born(vit, ph), _died(vit, ph),
                           T["people"][ph].get("gender"))


def _marriage_checks(T: dict, out: Findings, vit: dict) -> None:
    """Marriages against the spouses' births and deaths."""
    for fh, f in T["families"].items():
        fid = f.get("gramps_id") or fh
        for r in f.get("event_ref_list", []):
            e = T["events"].get(r.get("ref"))
            mar = e and dates.kind(e.get("type")) in dates.MARRIAGE and dates.span(e.get("date"))
            if mar:
                _marriage_spouses(T, out, vit, fid, e, mar, f)


def _exact_births(T: dict, vit: dict) -> dict:
    """{mother: {child: birth}}: Birth events with an exact day, by birth."""
    kids: dict[str, dict] = defaultdict(dict)
    for f in T["families"].values():
        mh = f.get("mother_handle")
        if mh not in T["people"]:
            continue
        for c in f.get("child_ref_list", []):
            ch = c.get("ref") if isinstance(c, dict) else None
            b = vit.get(ch, {}).get("birth")
            if b and b[1].firm and b[1].lo == b[1].hi and dates.kind(c.get("mrel")) in BIOLOGICAL:
                kids[mh][ch] = b
    return kids


def _spacing_pairs(T: dict, out: Findings, mh: str, got: dict) -> None:
    rows = sorted(got.items(), key=lambda x: x[1][1].lo)
    for i, (a, ba) in enumerate(rows):
        for b, bb in rows[i + 1:]:
            gap = bb[1].lo - ba[1].lo
            if gap >= MIN_SPACING:
                break
            if gap > TWIN_DAYS:
                pair = sorted((_gid(T, "people", a), _gid(T, "people", b)), key=id_order)
                out.add("sibling-spacing", f"{_gid(T, 'people', mh)} {','.join(pair)}",
                        f"{gap} days apart: {_ev('Birth', ba)}, {_ev('Birth', bb)}")


def _spacing_checks(T: dict, out: Findings, vit: dict) -> None:
    """Children of one mother too close together."""
    for mh, got in _exact_births(T, vit).items():
        _spacing_pairs(T, out, mh, got)


def _parent_map(T: dict) -> dict:
    parents: dict[str, list] = defaultdict(list)
    for f in T["families"].values():
        for c in f.get("child_ref_list", []):
            ch = c.get("ref") if isinstance(c, dict) else None
            for par in (f.get("father_handle"), f.get("mother_handle")):
                if ch in T["people"] and par in T["people"] and par not in parents[ch]:
                    parents[ch].append(par)
    return parents


def _walk_up(T: dict, out: Findings, parents: dict, state: dict, start: str) -> None:
    """Depth-first walk up the parents from `start`, without recursion."""
    path, pos, stack = [start], {start: 0}, [iter(sorted(parents[start]))]
    state[start] = 1
    while stack:
        nxt = next(stack[-1], None)
        if nxt is None:
            state[path[-1]] = 2
            del pos[path.pop()]
            stack.pop()
        elif state.get(nxt) == 1:
            cyc = [_gid(T, "people", x) for x in path[pos[nxt]:]]
            out.add("own-ancestor", ",".join(sorted(set(cyc), key=id_order)),
                    " -> ".join(cyc + [cyc[0]]) + " (each the child of the next)")
        elif nxt not in state:
            state[nxt] = 1
            pos[nxt] = len(path)
            path.append(nxt)
            stack.append(iter(sorted(parents.get(nxt, ()))))


def _ancestor_checks(T: dict, out: Findings) -> None:
    """A person who is their own ancestor."""
    parents = _parent_map(T)
    state: dict[str, int] = {}  # 1 on the current path, 2 done
    for start in sorted(parents):
        if start not in state:
            _walk_up(T, out, parents, state, start)
