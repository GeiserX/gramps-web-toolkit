"""Tree rules: what a change list may do to which people, read from the list and a snapshot only.

    scope    every person and family an op touches is a blood relative of a root, or the spouse of one
    protect  no new events, dates, places, links or attachments on protected people, and no new text that
             names one of them near a life-event word
    living   no exact date, place, quote or marriage on a person who may be living, and no quote on a citation
             or source that reaches one; no identity number in any new text
    overlap  no object another open list touches; no update repeated from an applied list
    weak     an op that makes a weak claim carries the weak tag; a tag on an op that makes nothing is inert
    quarantine  a new person who shares a name with one already known, and a new couple already in a family,
             must say so (allow_namesake, allow_new_couple) with the reason and the objects they repeat
    keys     a key another list already uses for different content, and a key without the batch prefix
    birth    one Birth event per person: a second reading goes on a citation, never a second Birth
    count    no new text that counts what the tree holds («the tree has 40 people named ...»)
    sourced  opt-in: every act event of a configured type cites a resolvable source with a page
"""
from __future__ import annotations

import json
import re
from collections import deque

from gwt_apply import dates
from gwt_apply.ops import stable_handle
from gwt_core.rules import LIVING_YEARS, LOCALES, DateError, find_ids, fold, load_locale, possibly_living, read_date

from .framework import (MERGED, PROBABLE, Mutant, NothingToCheck, Rule, attach_targets, creates, refs, tags_of,
                        text_of, texts)

UPDATED = {"update_person": "Person", "update_family": "Family"}  # update_event has its own codes
LINEAGE = {"", "Birth", "Unknown", "Adopted"}  # parent links that carry blood; Stepchild, Foster, Sponsored do not
BARE_NUMBER = re.compile(r"[(\[]?\d+[)\].;:!?]?")  # no comma: «acta 5,» names a record, it counts nothing
QUOTE = re.compile(r"«([^»]+)»|“([^”]+)”|\"([^\"]+)\"")
QUOTE_WORDS = 4  # « » also mark titles and names; a quoted span this many words or longer reads as a quotation


def _quotes(text):
    return any(len(next(g for g in m.groups() if g).split()) >= QUOTE_WORDS for m in QUOTE.finditer(text))


# The word "tree" in each locale of gwt_core; [count] words in lint.toml replaces it
TREE_WORDS = ["tree", "árbol", "arbre", "albero", "árvore", "stammbaum", "baum", "stamboom", "zuhaitz", "árbore",
              "arbor"]


def _first_gid(ctx):
    return min(ctx.tree.gids["Person"]) if ctx.tree.gids["Person"] else None


def _people(view, cls, ref, families_as_spouses=True, stored_keys=False):
    """(person handles, family handles, unknown) one reference touches. An event touches its owners; a
    child_ref its child and family; an association its person. Places, sources, notes, citations and media
    are not people: they touch nobody. `unknown` is the ref when neither the tree nor the list has it."""
    if cls == "ChildRef":
        fam, child = ref
        p, f, u = _people(view, "Person", child, stored_keys=stored_keys)
        p2, f2, u2 = _people(view, "Family", fam, families_as_spouses, stored_keys=stored_keys)
        return p + p2, f + f2, u or u2
    if cls == "Association":
        return _people(view, "Person", ref[0], stored_keys=stored_keys)
    if cls not in ("Person", "Family", "Event"):
        return [], [], None
    h = _stored_or_made(view, cls, ref) if stored_keys else view.resolve(ref, cls)
    if h is None:
        return [], [], ref
    if cls == "Person":
        return [h], [], None
    if cls == "Family":
        return (view.spouses(h) if families_as_spouses else []), [h], None
    people, fams = view.event_owners(h)
    return list(people) + [s for f in fams for s in view.spouses(f)], list(fams), None


def _ymd(date) -> str:
    """A snapshot date object as YYYY-MM-DD (its own text when it has one)."""
    if not isinstance(date, dict):
        return str(date or "")
    day, mon, year = (list(date.get("dateval") or []) + [0, 0, 0])[:3]
    return date.get("text") or f"{year:04d}-{mon:02d}-{day:02d}"


def _exact(text) -> bool:
    """Whether a date (as written in a list, or a snapshot's date object) has a day."""
    if isinstance(text, dict):
        return bool((text.get("dateval") or [0])[0])
    try:
        d = read_date(text)
    except DateError:
        return False
    return bool(d["dateval"][0])


class Scope(Rule):
    name = "scope"
    codes = {"scope-out": "touches a person or family outside the roots' blood relatives and their spouses",
             "scope-unknown": "names a person, family or event that neither the snapshot nor the list has"}

    @staticmethod
    def reach(view, roots) -> tuple[dict, set]:
        """({person handle: path from a root}, family handles in scope). Blood: the roots' ancestors and every
        descendant of those, through birth, adoptive or unknown parent links only; then their spouses."""
        def kids_link(fam, h, cr):
            f = view.families.get(fam) or {}
            return text_of(cr.get("frel") if h == f.get("father_handle") else cr.get("mrel"))

        anc, q = {}, deque((r, view.gid(r)) for r in roots)
        while q:
            h, path = q.popleft()
            if h in anc or h not in view.people:
                continue
            anc[h] = path
            for fam in view.people[h].get("parent_family_list") or []:
                f = view.families.get(fam) or {}
                cr = next((c for c in f.get("child_ref_list") or [] if c.get("ref") == h), {})
                for side, rel in (("father", "frel"), ("mother", "mrel")):
                    p = f.get(side + "_handle")
                    if p and text_of(cr.get(rel)) in LINEAGE:
                        q.append((p, f"{path} > {side} {view.gid(p)}"))
        blood, q = {}, deque(anc.items())
        while q:
            h, path = q.popleft()
            if h in blood or h not in view.people:
                continue
            blood[h] = path
            for fam in view.people[h].get("family_list") or []:
                for cr in (view.families.get(fam) or {}).get("child_ref_list") or []:
                    if kids_link(fam, h, cr) in LINEAGE and cr.get("ref") not in blood:
                        q.append((cr.get("ref"), f"{path} > child {view.gid(cr.get('ref'))}"))
        reach = dict(blood)
        fams = set()
        for h, path in blood.items():
            for fam in view.people[h].get("family_list") or []:
                fams.add(fam)
                for s in view.spouses(fam):
                    if s not in reach:
                        reach[s] = f"{path} > spouse {view.gid(s)}"
        return reach, fams

    def check(self, ctx):
        roots = [str(r) for r in ctx.section("scope").get("roots") or []]
        if not roots:
            raise NothingToCheck("no roots: give --root or [scope] roots")
        view = ctx.view
        handles = [view.resolve(r, "Person") for r in roots]
        missing = [r for r, h in zip(roots, handles) if h is None]
        if missing:
            raise NothingToCheck(f"root {', '.join(missing)} is not in the snapshot")
        reach, fams = self.reach(view, handles)
        out, seen = [], set()
        for op in ctx.ops:
            for cls, ref in refs(op):
                people, families, unknown = _people(view, cls, ref, families_as_spouses=False)
                if unknown is not None:
                    out.append(self.finding("scope-unknown", op, f"{cls} {unknown} is in neither the snapshot "
                                            "nor this list, so its place in the family cannot be checked",
                                            "export a fresh snapshot, or use the Gramps ID it has now"))
                for h in people:
                    if h in reach:
                        if h not in seen:
                            seen.add(h)
                            out.append(f"{view.label(h)}: {reach[h]}")
                    else:
                        out.append(self.finding("scope-out", op, f"{view.label(h)} is not a blood relative of "
                                                f"{', '.join(roots)} or the spouse of one"))
                for f in families:
                    if f not in fams:
                        out.append(self.finding("scope-out", op, f"family {view.gid(f)} has no parent who is a "
                                                f"blood relative of {', '.join(roots)}"))
        return _dedupe(out)

    def mutate(self, ctx):
        op = {"op": "add_person", "key": "lint-prove-scope", "ruling": "prove", "first_name": "Prove",
              "surname": "Stranger", "_line": len(ctx.ops) + 1}
        return Mutant(ctx.ops + [op], "scope-out")


def _dedupe(out):
    seen, res = set(), []
    for x in out:
        k = x if isinstance(x, str) else (x.code, x.key, x.message)
        if k not in seen:
            seen.add(k)
            res.append(x)
    return res


def _life_words(locales) -> set[str]:
    words = set()
    for code in locales:
        for ws in load_locale(code)["events"].values():
            words |= {fold(w) for w in ws}
    return words


def _mentions(text, names, words, window=8) -> bool:
    """Whether the text names someone in `names` (a Gramps ID, or a first name followed within four words by
    a surname word) with a life-event word at most `window` words away."""
    toks = fold(text).split()
    life = [i for i, t in enumerate(toks) if t in words]
    if not life:
        return False
    for gid, first, sur in names:
        hits = [i for i, t in enumerate(toks) if t == gid]
        if first and sur:
            hits += [i for i, t in enumerate(toks) if t == first and sur & set(toks[i + 1:i + 5])]
        if any(abs(i - j) <= window for i in hits for j in life):
            return True
    return False


def _changed(view, ref, s) -> list[str]:
    """The fields of an update_event's `set` that differ from what the event has, compared as gwt-apply compares
    them before it skips the op as a no-op: a date by what it means, a place by the place it names."""
    ev = view.events.get(view.resolve(ref, "Event")) or {}
    out = []
    for k, v in s.items():
        if k == "date":
            try:
                same = dates.date_key(ev.get("date")) == dates.date_key(dates.parse_date(v))
            except dates.DateError:  # gwt-apply refuses the op: nothing to call a no-op
                same = False
        elif k == "place":
            same = (view.resolve(v, "Place") if v else None) == (ev.get("place") or None)
        elif k in ("type", "description"):
            same = text_of(ev.get(k)) == v
        else:
            same = False
        if not same:
            out.append(k)
    return out


class Protect(Rule):
    name = "protect"
    codes = {"protect-event": "adds or moves an event onto a protected person or their family",
             "protect-date": "changes the date of a protected person's event",
             "protect-place": "changes the place of a protected person's event",
             "protect-link": "adds a parent or child link to a protected person",
             "protect-attach": "attaches a note, citation, media, attribute or association to a protected person",
             "protect-update": "updates or merges a protected person, their family or their event",
             "protect-text": "new text names a protected person near a life-event word",
             "protect-unknown": "a protected Gramps ID is not in the snapshot"}

    def check(self, ctx):
        sec = ctx.section("protect")
        ids = [str(i) for i in sec.get("ids") or []]
        if not ids:
            raise NothingToCheck("no protected people: give --protect or [protect] ids")
        view = ctx.view
        out = []
        prot = set()
        for i in ids:
            h = view.resolve(i, "Person")
            if h is None:
                out.append(self.finding("protect-unknown", {"key": "", "_line": 0},
                                        f"protected {i} is not in the snapshot, so nothing protects them",
                                        "check the ID, or export a fresh snapshot"))
            else:
                prot.add(h)
        fams = {f for h in prot for f in view.people[h].get("family_list") or []}
        names = []
        for h in prot:
            n = view.people[h].get("primary_name") or {}
            sur = " ".join(s.get("surname") or "" for s in n.get("surname_list") or [])
            first = fold(n.get("first_name") or "").split()
            names.append((fold(view.gid(h)), first[0] if first else "", set(fold(sur).split())))
        words = _life_words(sec.get("locales") or LOCALES)

        def hit(cls, ref):
            people, families, _ = _people(view, cls, ref, families_as_spouses=False)
            who = [h for h in people if h in prot] + [f for f in families if f in fams]
            return [view.label(h) if h in view.people else f"family {view.gid(h)}" for h in who]

        for op in ctx.ops:
            kind = op["op"]
            if kind in ("add_event", "move_event", "adopt_event"):
                owners = [("Person", op.get("person")), ("Family", op.get("family"))] \
                    if kind in ("add_event", "adopt_event") else attach_targets({"to": op.get("to")})
                for who in (w for cls, ref in owners if ref for w in hit(cls, ref)):
                    out.append(self.finding("protect-event", op, f"adds an event to protected {who}"))
            elif kind == "update_event":
                s = _changed(view, op.get("event"), op.get("set") if isinstance(op.get("set"), dict) else {})
                for who in hit("Event", op.get("event")) if s else []:
                    code = "protect-date" if "date" in s else "protect-place" if "place" in s else "protect-event"
                    out.append(self.finding(code, op, f"changes event {op.get('event')} of protected {who}"))
            elif kind in ("link_child", "unlink_child", "add_family", "update_child_ref"):
                cands = [("Person", op.get(f)) for f in ("child", "father", "mother")] + \
                        [("Person", c) for c in op.get("children") or []] + [("Family", op.get("family"))]
                for who in (w for cls, ref in cands if isinstance(ref, str) for w in hit(cls, ref)):
                    out.append(self.finding("protect-link", op, f"changes the family links of protected {who}"))
            elif kind in UPDATED or kind in MERGED:
                cands = [(UPDATED[kind], op.get(UPDATED[kind].lower()))] if kind in UPDATED else \
                        [(MERGED[kind], op.get(f)) for f in ("winner", "loser")]
                for who in (w for cls, ref in cands if isinstance(ref, str) for w in hit(cls, ref)):
                    out.append(self.finding("protect-update", op, f"{kind} changes protected {who}"))
            if kind not in ("add_event", "move_event", "update_event", "add_tag", "remove_tag", "detach"):
                targets = attach_targets(op) + ([("Person", op.get("person"))] if kind == "add_association" else [])
                for who in (w for cls, ref in targets for w in hit(cls, ref)):
                    out.append(self.finding("protect-attach", op, f"attaches to protected {who}"))
            for t in texts(op):
                if _mentions(t, names, words):
                    out.append(self.finding("protect-text", op, "new text names a protected person near a "
                                            "life-event word", "leave them out of the text"))
        return _dedupe(out)

    def mutate(self, ctx):
        ids = [i for i in ctx.section("protect").get("ids") or [] if ctx.view.resolve(i, "Person")]
        if not ids:
            return None
        op = {"op": "add_event", "key": "lint-prove-protect", "ruling": "prove", "type": "Residence",
              "person": ids[0], "date": "1950", "_line": len(ctx.ops) + 1}
        return Mutant(ctx.ops + [op], "protect-event")


def _stored_or_made(view, cls, ref, aliases=None):
    """view.resolve, and also an object an earlier list made or a snapshot object reused by this list."""
    if aliases and (cls, ref) in aliases:
        return aliases[cls, ref]
    h = view.resolve(ref, cls)
    if isinstance(ref, str) and ref.startswith("key:"):
        made = stable_handle(ref[4:])
        if made in view.tree.handles[cls]:
            return made
    if h is None and isinstance(ref, str) and ref in view.tree.handles[cls]:
        return ref
    return h


def _cited(obj) -> set[str]:
    """Every citation handle in an object, at any depth: its own, and those on its names, attributes and links."""
    out, todo = set(), [obj]
    while todo:
        x = todo.pop()
        if isinstance(x, dict):
            out |= {h for h in x.get("citation_list") or [] if isinstance(h, str)}
            todo += x.values()
        elif isinstance(x, list):
            todo += x
    return out


class _Citers:
    """What each citation and source hangs on, in the snapshot and through the links the list adds."""

    def __init__(self, view, ops):
        self.view = view
        self.aliases = self._build_aliases(view, ops)
        self.on = {}  # citation handle -> [(class, ref)] of what cites it
        self.of = {}  # source handle -> the citations of it
        self.extra_owners = {}  # event handle -> [(class, ref)] added by link_event or move_event
        for cls, objs in (("Person", view.people), ("Family", view.families), ("Event", view.events)):
            for h, o in objs.items():
                for c in _cited(o):
                    self.on.setdefault(c, []).append((cls, view.gid(h)))
        for f in view.families.values():
            for cr in f.get("child_ref_list") or []:
                for c in _cited(cr):
                    self.on.setdefault(c, []).append(("Person", view.gid(cr.get("ref"))))
        for h, c in view.tree.handles["Citation"].items():
            self.of.setdefault(c.get("source_handle"), []).append(h)
        for op in ops:
            kind, s = op["op"], op.get("set") if isinstance(op.get("set"), dict) else {}
            if kind == "add_citation":
                self._add(f"key:{op.get('key')}", attach_targets(op), op.get("source"))
            elif kind == "attach_existing" and isinstance(op.get("object"), dict):
                self._add(op["object"].get("citation"), attach_targets(op))
            elif kind == "update_citation":
                self._add(op.get("citation"), [], s.get("source"))
            elif kind == "repair_child_backlink":
                self._add(op.get("citation"), [("ChildRef", (op.get("family"), op.get("child")))])
            elif kind == "link_event":
                eh = _stored_or_made(view, "Event", op.get("event"))
                if eh and op.get("person"):
                    self.extra_owners.setdefault(eh, []).append(("Person", op["person"]))
            elif kind == "adopt_event":
                eh = _stored_or_made(view, "Event", op.get("event"))
                who = ("Person", op.get("person")) if op.get("person") else ("Family", op.get("family"))
                if eh and who[1]:
                    self.extra_owners.setdefault(eh, []).append(who)
            elif kind == "move_event":
                eh = _stored_or_made(view, "Event", op.get("event"))
                dsts = attach_targets({"to": op.get("to")})
                if eh and dsts:
                    self.extra_owners.setdefault(eh, []).extend(dsts)
                    for scls, sref in attach_targets({"to": op.get("from")}):
                        sh = _stored_or_made(view, scls, sref)
                        src = (view.people if scls == "Person" else view.families).get(sh)
                        for r in (src or {}).get("event_ref_list") or []:
                            if r.get("ref") == eh:
                                for c in _cited(r):
                                    self.on.setdefault(c, []).extend(dsts)

    @staticmethod
    def _build_aliases(view, ops) -> dict[tuple[str, str], str]:
        """Map keys of add_source / add_citation ops that gwt-apply reuses to their snapshot handles."""
        aliases: dict[tuple[str, str], str] = {}
        for op in ops:
            if op["op"] == "add_source" and op.get("key"):
                k = f"key:{op['key']}"
                made = stable_handle(op["key"])
                if made in view.tree.handles["Source"]:
                    aliases[("Source", k)] = made
                    continue
                title = (op.get("title") or "").strip()
                matches = [
                    h for h, row in view.tree.handles["Source"].items()
                    if (row.get("title") or "").strip() == title
                    and all((row.get(f) or "").strip() == op[f].strip() for f in ("author", "pubinfo") if op.get(f))
                ]
                if len(matches) == 1:
                    aliases[("Source", k)] = matches[0]
        for op in ops:
            if op["op"] == "add_citation" and op.get("key"):
                k = f"key:{op['key']}"
                made = stable_handle(op["key"])
                if made in view.tree.handles["Citation"]:
                    aliases[("Citation", k)] = made
                    continue
                src = _stored_or_made(view, "Source", op.get("source"), aliases)
                page = (op.get("page") or "").strip()
                want_date = None
                if op.get("date"):
                    try:
                        want_date = dates.date_key(dates.parse_date(op["date"]))
                    except dates.DateError:
                        want_date = None
                matches = [
                    h for h, row in view.tree.handles["Citation"].items()
                    if row.get("source_handle") == src and (row.get("page") or "").strip() == page
                    and (op.get("confidence") is None or int(row.get("confidence", 2)) == int(op["confidence"]))
                    and (want_date is None or dates.date_key(row.get("date")) == want_date)
                ]
                if len(matches) == 1:
                    aliases[("Citation", k)] = matches[0]
        return aliases

    def _add(self, citation, targets, source=None):
        c = _stored_or_made(self.view, "Citation", citation, self.aliases)
        src = _stored_or_made(self.view, "Source", source, self.aliases)
        if c:
            self.on.setdefault(c, []).extend(targets)
            if src:
                self.of.setdefault(src, []).append(c)

    def reach(self, cls, ref) -> list:
        """(class, ref) of what a citation, or any citation of a source, hangs on."""
        h = _stored_or_made(self.view, cls, ref, self.aliases)
        cits = [] if h is None else [h] if cls == "Citation" else self.of.get(h, [])
        targets = [t for c in cits for t in self.on.get(c, [])]
        extra = []
        for tcls, tref in targets:
            if tcls == "Event":
                eh = _stored_or_made(self.view, "Event", tref)
                if eh in self.extra_owners:
                    extra.extend(self.extra_owners[eh])
        return targets + extra


class Living(Rule):
    name = "living"
    codes = {"living-date": "an exact date (with a day) on an event of someone who may be living",
             "living-place": "a place on an event of someone who may be living",
             "living-quote": "a quotation or transcript attached to someone who may be living, or to a citation or source "
                             "that reaches one",
             "living-marriage": "a marriage of someone who may be living",
             "living-id": "an identity number (DNI, NIE, NIR, codice fiscale, SSN) in new text"}

    def check(self, ctx):
        sec = ctx.section("living")
        view = ctx.view
        if not ctx.tree.handles["Person"]:
            raise NothingToCheck("the snapshot has no people")
        years, this_year = int(sec.get("years") or LIVING_YEARS), sec.get("this_year")
        cache = {}

        def living(h):
            if h not in cache:
                cache[h] = possibly_living(view.people[h], view.index, years=years, this_year=this_year)
            return cache[h]

        def alive(pairs):
            out = []
            for cls, ref in pairs:
                people, _, _ = _people(view, cls, ref, stored_keys=True)
                out += [f"{view.label(h)} ({living(h)[1]})" for h in people if living(h)[0]]
            return list(dict.fromkeys(out))

        out, citers, reached = [], None, {}
        for op in ctx.ops:
            kind = op["op"]
            s = op.get("set") if isinstance(op.get("set"), dict) else {}
            if kind in ("add_event", "update_event", "move_event", "adopt_event"):
                ev = view.events.get(view.resolve(op.get("event"), "Event")) or {} \
                    if kind in ("move_event", "adopt_event") else {}
                owners = [("Person", op.get("person")), ("Family", op.get("family"))] \
                    if kind in ("add_event", "adopt_event") \
                    else attach_targets({"to": op.get("to")}) if kind == "move_event" else [("Event", op.get("event"))]
                who = alive([(c, r) for c, r in owners if isinstance(r, str)])
                date = op.get("date") if kind == "add_event" else s.get("date") if kind == "update_event" \
                    else ev.get("date")
                place = op.get("place") if kind == "add_event" else s.get("place") if kind == "update_event" \
                    else ev.get("place")
                etype = op.get("type") if kind == "add_event" else s.get("type") if kind == "update_event" \
                    else text_of(ev.get("type"))
                if kind in ("move_event", "adopt_event"):  # an event of the tree: say its date and place as written
                    shown_date, shown_place = _ymd(date), (view.tree.handles["Place"].get(place) or {}).get("gramps_id")
                else:
                    shown_date, shown_place = date, place
                for w in who:
                    if date and _exact(date):
                        out.append(self.finding("living-date", op, f"exact date {shown_date} for {w}",
                                                "give the year only"))
                    if place:
                        out.append(self.finding("living-place", op, f"place {shown_place or place} for {w}",
                                                "leave the place out"))
                    if etype == "Marriage":
                        out.append(self.finding("living-marriage", op, f"a marriage of {w}"))
            if kind in ("add_note", "add_transcription", "update_note"):
                text = op.get("text") if kind != "update_note" else s.get("text")
                ntype = op.get("type") if kind != "update_note" else self._note_type(view, ctx.ops, op)
                if (isinstance(text, str) and (kind == "add_transcription" or ntype == "Transcript" or _quotes(text))) \
                        or (kind == "update_note" and ntype == "Transcript" and "type" in s):
                    targets = attach_targets(op) if kind != "update_note" else self._note_owners(view, op.get("note"))
                    if kind == "update_note":
                        targets = targets + self._list_note_owners(view, ctx.ops, op.get("note"))
                    direct = alive(targets)
                    for w in direct:
                        out.append(self.finding("living-quote", op, f"a quotation attached to {w}",
                                                "summarise it without the quotation"))
                    for cls, ref in targets:
                        if cls not in ("Citation", "Source"):
                            continue
                        citers = citers or _Citers(view, ctx.ops)  # reads the whole tree: only when a list needs it
                        if (cls, ref) not in reached:
                            reached[cls, ref] = alive(citers.reach(cls, ref))
                        for w in reached[cls, ref]:
                            if w not in direct:
                                out.append(self.finding("living-quote", op, f"a quotation attached to {cls.lower()} "
                                                        f"{ref}, which reaches {w}",
                                                        "summarise it without the quotation"))
            for t in texts(op):
                for kind_, number in find_ids(t):
                    out.append(self.finding("living-id", op, f"a {kind_} number ({number[:3]}...) in new text",
                                            "leave it out; if it must stay, mark the note private"))
        return _dedupe(out)

    @staticmethod
    def _note_owners(view, ref):
        h = _stored_or_made(view, "Note", ref)
        if not h:
            return []
        held = {"Person": view.people, "Family": view.families, "Event": view.events,
                "Citation": view.tree.handles["Citation"], "Source": view.tree.handles["Source"]}
        return [(cls, o.get("gramps_id")) for cls, objs in held.items() for o in objs.values()
                if h in (o.get("note_list") or [])]

    @staticmethod
    def _list_note_owners(view, ops, ref):
        """Owners a note is attached to by add_note, add_transcription or attach_existing in this list."""
        h = _stored_or_made(view, "Note", ref)
        if not h:
            return []
        out = []
        for op in ops:
            kind = op["op"]
            if kind in ("add_note", "add_transcription") and _stored_or_made(view, "Note", f"key:{op.get('key')}") == h:
                out.extend(attach_targets(op))
            elif kind == "attach_existing" and isinstance(op.get("object"), dict) \
                    and _stored_or_made(view, "Note", op["object"].get("note")) == h:
                out.extend(attach_targets(op))
        return out

    @staticmethod
    def _note_type(view, ops, op) -> str:
        """Effective note type for update_note: set.type if given, else stored or earlier same-list type."""
        s = op.get("set") if isinstance(op.get("set"), dict) else {}
        if "type" in s and isinstance(s["type"], str):
            return s["type"]
        h = _stored_or_made(view, "Note", op.get("note"))
        stored = view.tree.handles["Note"].get(h) if h else None
        ntype = text_of(stored.get("type")) if stored else ""
        for prior in ops:
            if prior is op:
                break
            pkind = prior["op"]
            if pkind in ("add_note", "add_transcription") and _stored_or_made(view, "Note", f"key:{prior.get('key')}") == h:
                ntype = "Transcript" if pkind == "add_transcription" else (prior.get("type") or "")
            elif pkind == "update_note" and _stored_or_made(view, "Note", prior.get("note")) == h:
                ps = prior.get("set") if isinstance(prior.get("set"), dict) else {}
                if isinstance(ps.get("type"), str):
                    ntype = ps["type"]
        return ntype

    def mutate(self, ctx):
        person = {"op": "add_person", "key": "lint-prove-living", "ruling": "prove", "first_name": "Prove",
                  "surname": "Living", "_line": len(ctx.ops) + 1}
        birth = {"op": "add_event", "key": "lint-prove-living-birth", "ruling": "prove", "type": "Birth",
                 "person": "key:lint-prove-living", "date": "2001-05-04", "_line": len(ctx.ops) + 2}
        return Mutant(ctx.ops + [person, birth], "living-date")


OVERLAP_KINDS = ("Person", "Family", "Event", "Note", "Citation", "Media")
REPEATABLE = ("set_attribute", "add_tag", "remove_tag")


def _touched(op) -> set[str]:
    """The Gramps IDs an op touches, places, sources and repositories left out (lists share those freely)."""
    out = set()
    for cls, ref in refs(op):
        for r in (ref if cls == "ChildRef" else (ref,) if cls in OVERLAP_KINDS else ()):
            if isinstance(r, str) and not r.startswith("key:"):
                out.add(r)
    return out


def _same(op) -> str:
    return json.dumps({k: v for k, v in op.items() if k not in ("key", "ruling", "tag", "_line")}, sort_keys=True,
                      ensure_ascii=False)


class Overlap(Rule):
    name = "overlap"
    codes = {"overlap-open": "touches an object another open list touches",
             "overlap-applied": "repeats an update an applied list already made"}

    def check(self, ctx):
        sec = ctx.section("overlap")
        if not sec.get("open") and not sec.get("applied"):
            raise NothingToCheck("no lists to compare with: give --open DIR or --applied DIR")
        out = []
        others = ctx.open_lists(sec["open"]) if sec.get("open") else {}
        for name, ops in others.items():
            theirs = set().union(*(_touched(o) for o in ops)) if ops else set()
            for op in ctx.ops:
                both = _touched(op) & theirs
                if both:
                    out.append(self.finding("overlap-open", op, f"{', '.join(sorted(both))} also in open list {name}",
                                            "apply one list first, then rebase the other on a fresh snapshot"))
        if sec.get("applied"):
            from .framework import read_lists
            done = {_same(o): name for name, ops in read_lists(sec["applied"], skip=ctx.path).items() for o in ops
                    if o["op"].startswith("update_") or o["op"] in REPEATABLE}
            for op in ctx.ops:
                if (op["op"].startswith("update_") or op["op"] in REPEATABLE) and _same(op) in done:
                    out.append(self.finding("overlap-applied", op, f"the same {op['op']} is in applied list "
                                            f"{done[_same(op)]}", "drop it: the tree already has it"))
        return out

    def mutate(self, ctx):
        """Tag an object one of your open lists touches; with no open list that touches anything, no mutant."""
        folder = ctx.section("overlap").get("open")
        theirs = sorted({g for ops in (ctx.open_lists(folder) if folder else {}).values() for op in ops
                         for g in _touched(op)})
        cls, gid = next(((c, g) for g in theirs for c, h in ctx.tree.gids.items()
                         if g in h and c in ("Person", "Family", "Event", "Citation", "Media")), (None, None))
        if not gid:
            return None
        mine = {"op": "add_tag", "key": "lint-prove-overlap", "ruling": "prove", "target": {cls.lower(): gid},
                "name": "prove", "_line": len(ctx.ops) + 1}
        return Mutant(ctx.ops + [mine], "overlap-open")


class Weak(Rule):
    name = "weak"
    codes = {"weak-untagged": "a weak claim (namesake, confidence 0-1, machine index) without the weak tag",
             "weak-inert-tag": "a `tag` on an op that makes no object, so it tags nothing"}

    def check(self, ctx):
        sec = ctx.section("weak")
        names = sec.get("tag") or []
        names = [names] if isinstance(names, str) else names
        if not names:
            raise NothingToCheck("no weak tag: give --weak-tag or [weak] tag")
        tag, folded = names[0], [fold(n) for n in names]

        def weak(name):  # like gwt-report: a tag whose folded name holds a weak tag's folded name
            return isinstance(name, str) and any(w and w in fold(name) for w in folded)
        machine = {str(s) for s in sec.get("machine_sources") or []}
        view = ctx.view
        tagged = {(c, r) for op in ctx.ops if op["op"] == "add_tag" and weak(op.get("name"))
                  for c, r in attach_targets(op)}
        marked = set()  # child_refs (family, child) with a [probable] mark in the list
        for op in ctx.ops:
            if op["op"] == "link_child" and op.get("probable"):
                marked.add((op.get("family"), op.get("child")))
            if op["op"] == "add_note" and str(op.get("text") or "").startswith(PROBABLE):
                marked |= {r for c, r in attach_targets(op) if c == "ChildRef"}

        def has_tag(cls, ref):
            if (cls, ref) in tagged:
                return True
            h = view.resolve(ref, cls)
            obj = view.tree.handles.get(cls, {}).get(h) or {}
            return any(weak(view.tree.tag_names.get(t)) for t in obj.get("tag_list") or [])

        def probable(fam, child):
            if (fam, child) in marked:
                return True
            f = view.tree.handles["Family"].get(view.resolve(fam, "Family")) or {}
            c = view.resolve(child, "Person")
            notes = view.tree.handles["Note"]
            return any(text_of((notes.get(n) or {}).get("text")).startswith(PROBABLE)
                       for cr in f.get("child_ref_list") or [] if cr.get("ref") == c for n in cr.get("note_list") or [])

        out = []
        for op in ctx.ops:
            kind, own = op["op"], any(weak(t) for t in tags_of(op))
            if tags_of(op) and not creates(op):
                out.append(self.finding("weak-inert-tag", op, f"{kind} makes no object, so its tag "
                                        f"{', '.join(tags_of(op))} lands nowhere", "use an add_tag op"))
            why, obj = None, None
            if kind == "add_person" and op.get("allow_namesake"):
                why, obj = "a namesake kept apart", ("Person", f"key:{op.get('key')}")
            elif kind == "add_citation" and (_low(op.get("confidence")) or str(op.get("source")) in machine):
                why, obj = "a weak citation", ("Citation", f"key:{op.get('key')}")
                refs_ = attach_targets(op)
                if refs_ and all(c == "ChildRef" and probable(*r) for c, r in refs_):
                    continue
            elif kind == "update_citation" and _low((op.get("set") or {}).get("confidence")
                                                    if isinstance(op.get("set"), dict) else None):
                why, obj = "a citation lowered to confidence 0-1", ("Citation", op.get("citation"))
                own = False
            if why and not own and not has_tag(*obj):
                out.append(self.finding("weak-untagged", op, f"{why} without the tag {tag}",
                                        f"add \"tag\": \"{tag}\"" if creates(op) else f"add an add_tag op ({tag})"))
        return out

    def mutate(self, ctx):
        op = {"op": "add_person", "key": "lint-prove-weak", "ruling": "prove", "first_name": "Prove",
              "surname": "Weak", "allow_namesake": True, "namesake_reason": "prove", "namesake_of": [],
              "_line": len(ctx.ops) + 1}
        return Mutant(ctx.ops + [op], "weak-untagged")


def _low(conf) -> bool:
    """Confidence 0 or 1 as gwt-apply reads it: it accepts 1.0 and true and stores int(...)."""
    return isinstance(conf, (int, float)) and conf in (0, 1)


class Count(Rule):
    name = "count"
    codes = {"count-in-text": "new text counts what the tree holds, which goes stale as soon as another list lands"}

    def check(self, ctx):
        words = {fold(w) for w in ctx.section("count").get("words") or TREE_WORDS}
        out = []
        for op in ctx.ops:
            for t in texts(op):
                raw = t.split()
                # whole words only, so Baumann or Treeside is no tree; a number only when it stands alone, so the
                # digits of 12-03-1850 or of an ID are no count
                trees = [i for i, w in enumerate(raw) if words & set(fold(w).split())]
                nums = [i for i, w in enumerate(raw) if BARE_NUMBER.fullmatch(w)
                        and not (len(w.strip("()[].,;:!?")) == 4 and 1000 <= int(w.strip("()[].,;:!?")) < 2200)]
                near = [(i, j) for i in trees for j in nums if abs(i - j) <= 8]
                if near:
                    i, j = min(near, key=lambda p: abs(p[0] - p[1]))
                    span = " ".join(raw[min(i, j):max(i, j) + 1])
                    out.append(self.finding("count-in-text", op, f"counts what the tree holds: {span!r}",
                                            "write what the record says, or name the dated snapshot"))
        return out

    def mutate(self, ctx):
        gid = _first_gid(ctx)
        if not gid:
            return None
        word = (ctx.section("count").get("words") or TREE_WORDS)[0]
        op = {"op": "add_note", "key": "lint-prove-count", "ruling": "prove", "type": "Research",
              "text": f"The {word} has 12 people with this surname.", "attach": [{"person": gid}],
              "_line": len(ctx.ops) + 1}
        return Mutant(ctx.ops + [op], "count-in-text")


def _person_name(p) -> str:
    n = p.get("primary_name") or {}
    return fold(" ".join([n.get("first_name") or ""] + [s.get("surname") or "" for s in n.get("surname_list") or []]))


def _ids(v) -> list[str]:
    return [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, str) and x]


class Quarantine(Rule):
    name = "quarantine"
    codes = {"quarantine-namesake": "a new person with the name of one already known, without allow_namesake",
             "quarantine-namesake-incomplete": "allow_namesake whose namesake_of names nobody with that name",
             "quarantine-couple": "a new family for a couple that already has one, without allow_new_couple",
             "quarantine-couple-incomplete": "allow_new_couple whose new_couple_of names no family of that couple"}

    def check(self, ctx):
        known: dict[str, list[str]] = {}
        for p in ctx.tree.handles["Person"].values():
            known.setdefault(_person_name(p), []).append(p.get("gramps_id") or p["handle"])
        pairs: dict[tuple, list[str]] = {}
        for f in ctx.tree.handles["Family"].values():
            if f.get("father_handle") and f.get("mother_handle"):
                pairs.setdefault((f["father_handle"], f["mother_handle"]), []).append(f.get("gramps_id") or f["handle"])
        out = []
        for op in ctx.ops:
            if op["op"] == "add_person":
                name = fold(f"{op.get('first_name') or ''} {op.get('surname') or ''}")
                same = list(known.get(name, [])) if name else []
                if same and not op.get("allow_namesake"):
                    out.append(self.finding("quarantine-namesake", op, f"{name!r} is already in the tree as "
                                            f"{', '.join(same)}", "if it is another person, add allow_namesake, "
                                            "namesake_of and namesake_reason; if it is the same, link instead"))
                elif same and not set(_ids(op.get("namesake_of"))) & set(same):
                    out.append(self.finding("quarantine-namesake-incomplete", op, f"namesake_of names none of {', '.join(same)}, the people who share this name"))
                if name and op.get("key"):
                    known.setdefault(name, []).append(f"key:{op['key']}")
            elif op["op"] == "add_family":
                f, m = (ctx.view.resolve(op.get(k), "Person") for k in ("father", "mother"))
                same = pairs.get((f, m), []) if f and m else []
                if same and not op.get("allow_new_couple"):
                    out.append(self.finding("quarantine-couple", op, f"this couple already has {', '.join(same)}",
                                            "link children to it, or add allow_new_couple, new_couple_of and "
                                            "new_couple_reason"))
                elif same and not set(_ids(op.get("new_couple_of"))) & set(same):
                    out.append(self.finding("quarantine-couple-incomplete", op, f"new_couple_of names none of {', '.join(same)}, the families this couple already has"))
                if f and m:
                    pairs.setdefault((f, m), []).append(f"key:{op.get('key')}")
        return out

    def mutate(self, ctx):
        """Add the first person who has a name again, with no flag."""
        for p in ctx.tree.handles["Person"].values():
            n = p.get("primary_name") or {}
            sur = " ".join(s.get("surname") or "" for s in n.get("surname_list") or [])
            if fold(f"{n.get('first_name') or ''} {sur}"):
                break
        else:
            return None
        op = {"op": "add_person", "key": "lint-prove-quarantine", "ruling": "prove",
              "first_name": n.get("first_name") or "", "surname": sur, "_line": len(ctx.ops) + 1}
        return Mutant(ctx.ops + [op], "quarantine-namesake")


class Keys(Rule):
    name = "keys"
    codes = {"keys-reused": "a key another list already uses for different content",
             "keys-prefix": "a key without the batch prefix"}

    def check(self, ctx):
        sec = ctx.section("keys")
        prefix = sec.get("prefix") or ""
        if not (sec.get("open") or sec.get("applied") or prefix):
            raise NothingToCheck("nothing to compare with: give [keys] open, applied or prefix")
        from .framework import read_lists
        theirs: dict[str, tuple[str, str]] = {}
        for folder, loader in ((sec.get("open"), ctx.open_lists), (sec.get("applied"),
                                lambda d: read_lists(d, skip=ctx.path))):
            for name, ops in (loader(folder) if folder else {}).items():
                for o in ops:
                    if o.get("key"):
                        theirs.setdefault(o["key"], (name, _same(o)))
        out = []
        for op in ctx.ops:
            key = op.get("key")
            if not isinstance(key, str):
                continue
            if prefix and not key.startswith(prefix):
                out.append(self.finding("keys-prefix", op, f"key does not start with {prefix!r}",
                                        f"rename it {prefix}{key}"))
            if key in theirs and theirs[key][1] != _same(op):
                out.append(self.finding("keys-reused", op, f"key is already used in {theirs[key][0]} for "
                                        "different content", "give the new op its own key, with the batch prefix"))
        return out

    def mutate(self, ctx):
        sec = ctx.section("keys")
        if sec.get("prefix"):
            op = {"op": "add_tag", "key": "lint-prove-keys-" + "z", "ruling": "prove", "name": "prove",
                  "target": {"person": "I1"}, "_line": len(ctx.ops) + 1}
            if not op["key"].startswith(sec["prefix"]):
                return Mutant(ctx.ops + [op], "keys-prefix")
        from .framework import read_lists
        for folder, loader in ((sec.get("open"), ctx.open_lists), (sec.get("applied"),
                                lambda d: read_lists(d, skip=ctx.path))):
            for ops in (loader(folder) if folder else {}).values():
                for o in ops:
                    if o.get("key"):
                        mine = {"op": "add_tag", "key": o["key"], "ruling": "prove", "name": "prove-keys",
                                "target": {"person": "I1"}, "_line": len(ctx.ops) + 1}
                        if _same(mine) != _same(o):
                            return Mutant(ctx.ops + [mine], "keys-reused")
        return None


class Birth(Rule):
    name = "birth"
    codes = {"birth-second": "a second Birth event for a person who has one; put the other reading on a citation "
                             "of the first and a note about the discrepancy"}

    def check(self, ctx):
        view, out = ctx.view, []
        for op in ctx.ops:
            if op["op"] != "add_event" or text_of(op.get("type")) != "Birth" or not op.get("key"):
                continue
            owner = view.resolve(op.get("person"), "Person")
            person = view.people.get(owner)
            if not person:
                continue
            births = [r.get("ref") for r in person.get("event_ref_list") or []
                      if text_of((view.events.get(r.get("ref")) or {}).get("type")) == "Birth"
                      and (r.get("role") or "Primary") in ("Primary", "")]
            if len(births) > 1 and births[0] != f"key:{op['key']}":
                out.append(self.finding("birth-second", op, f"{view.label(owner)} already has a Birth event "
                                        f"({view.gid(births[0])})", "cite the other reading on the existing Birth "
                                        "and add a discrepancy note"))
        return out

    def mutate(self, ctx):
        """Give the first person who has a Birth another one."""
        for gid, h in ctx.tree.gids["Person"].items():
            if any(text_of((ctx.view.events.get(r.get("ref")) or {}).get("type")) == "Birth"
                   for r in ctx.view.people[h].get("event_ref_list") or []):
                op = {"op": "add_event", "key": "lint-prove-birth", "ruling": "prove", "type": "Birth",
                      "person": gid, "_line": len(ctx.ops) + 1}
                return Mutant(ctx.ops + [op], "birth-second")
        return None


class Sourced(Rule):
    """Opt-in: an act event (a type the team configures) is only as good as the citation that finds it again.
    Off without [sourced] types, so old lists, secondary data and events of other types are never blocked;
    an op carrying the weak tag is the weak rule's business, not this one's."""

    name = "sourced"
    codes = {"sourced-missing": "an act event added without a citation linked to it in the list",
             "sourced-citation": "the citation it links is neither in the tree nor added by the list",
             "sourced-source": "its citation names no source, or one neither in the tree nor added by the list",
             "sourced-page": "its citation has an empty page"}

    def _types(self, ctx):
        t = ctx.section("sourced").get("types")
        return [t] if isinstance(t, str) else t or []

    def check(self, ctx):
        types = self._types(ctx)
        if not types:
            raise NothingToCheck("no acta types: give [sourced] types")
        wnames = ctx.section("weak").get("tag") or []
        wnames = [wnames] if isinstance(wnames, str) else wnames
        wfolded = [fold(n) for n in wnames]

        def is_weak(op):
            return any(w and w in fold(t) for t in tags_of(op) for w in wfolded)

        view = ctx.view
        cited = {}
        for op in ctx.ops:
            if op["op"] == "add_citation":
                for cls, ref in attach_targets(op):
                    if cls == "Event":
                        cited.setdefault(ref, []).append(("new", op, None))
            elif op["op"] == "attach_existing":
                spec = op.get("object")
                if isinstance(spec, dict) and len(spec) == 1 and "citation" in spec:
                    for cls, ref in attach_targets(op):
                        if cls == "Event":
                            cited.setdefault(ref, []).append(("linked", op, spec["citation"]))
        new_citations = {f"key:{op['key']}": op for op in ctx.ops if op["op"] == "add_citation" and op.get("key")}
        out = []
        for op in ctx.ops:
            if op["op"] != "add_event" or text_of(op.get("type")) not in types or not op.get("key") or is_weak(op):
                continue
            person = view.resolve(op.get("person"), "Person")
            fam = view.resolve(op.get("family"), "Family")
            what = f"{text_of(op.get('type'))} of " + (view.label(person) if person else
                                                       (view.gid(fam) if fam else "the tree"))
            attached = cited.get(f"key:{op['key']}") or []
            if not attached:
                out.append(self.finding("sourced-missing", op, f"{what} cites no record",
                                        "add_citation with the act's source and page"))
                continue
            seen = set()
            for kind, c, ref in attached:
                if kind == "new":
                    if c.get("key") in seen:
                        continue
                    seen.add(c.get("key"))
                if kind == "linked":
                    h = view.resolve(ref, "Citation")
                    if h is None:
                        out.append(self.finding("sourced-citation", c,
                                                f"the citation it links ({ref}) is neither in the tree nor added by the list",
                                                "link an existing citation or add it with add_citation"))
                        continue
                    if h in view.tree.handles["Citation"]:
                        ent = view.tree.handles["Citation"][h]
                        gid = ent.get("gramps_id") or ref
                        if not ent.get("source_handle") or ent["source_handle"] not in view.tree.handles["Source"]:
                            out.append(self.finding("sourced-source", c, f"citation {gid} has no source in the tree",
                                                    "link a citation whose source is in the tree"))
                        if not str(ent.get("page") or "").strip():
                            out.append(self.finding("sourced-page", c, f"citation {gid} has an empty page",
                                                    "the folio, act number or image the act is on"))
                        continue
                    c = new_citations.get(h)
                    if c is None or c.get("key") in seen:  # key:<key> of an op that is not an add_citation,
                        continue                             # or a citation this event already validated
                    seen.add(c.get("key"))
                src = c.get("source")
                if not isinstance(src, str) or not src.strip():
                    out.append(self.finding("sourced-source", c, "the citation names no source",
                                            "cite the book or register the act is in"))
                elif view.resolve(src, "Source") is None:
                    out.append(self.finding("sourced-source", c,
                                            f"source {src} is neither in the tree nor added by the list",
                                            "add_source it in the list or cite a source the tree has"))
                if not str(c.get("page") or "").strip():
                    out.append(self.finding("sourced-page", c, "the citation has an empty page",
                                            "the folio, act number or image the act is on"))
        return out

    def mutate(self, ctx):
        """Add an uncited act event of the first configured type to the first person the snapshot has."""
        types = self._types(ctx)
        gid = next(iter(ctx.tree.gids["Person"]), None)
        if not types or not gid:
            return None
        op = {"op": "add_event", "key": "lint-prove-sourced", "ruling": "prove", "type": types[0],
              "person": gid, "_line": len(ctx.ops) + 1}
        return Mutant(ctx.ops + [op], "sourced-missing")


RULES = [Scope, Protect, Living, Overlap, Weak, Count, Quarantine, Keys, Birth, Sourced]
