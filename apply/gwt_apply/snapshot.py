"""A snapshot of a whole tree, so a dry run needs no server and an apply reads nothing it already has.

    gwt-apply --save-snapshot tree.json.gz              # read every object once, a few minutes
    gwt-apply changes.jsonl --snapshot tree.json.gz     # dry run, offline, seconds
    gwt-apply changes.jsonl --snapshot tree.json.gz --apply
    gwt-apply --save-snapshot after.json.gz --since tree.json.gz   # only what changed since, seconds

Before an apply on a snapshot writes anything, it plans the whole list offline and asks the server
for the `change` stamp of every object of every class the plan looked at. It refuses when an object
the plan read or would write changed, appeared or went away since the snapshot, or when a class the
plan searched (names, places, sources, citations, media) has objects added or removed since then.
"""

from __future__ import annotations

import gzip
import json
import os
import sys
from datetime import datetime, timezone

from .client import NAMESPACE, ApiError, Client
from .lock import LOCK_HANDLE

FORMAT = "gwt-apply-snapshot/1"
PAGE = 500
CHUNK = 100  # handles per read of changed objects
PASSES = 10  # rounds of stamp lists before a read of a tree that never stops changing gives up
STAMP_SLACK = 2  # s: a change stamp has 1 s resolution, and the read start is floored to the second
READ_MARGIN = 3600  # s: how long before `taken` a snapshot without `read_started` is taken to have begun its read


def _get(client: Client, cls: str, what: str, params: dict) -> list[dict]:
    r = client._request("GET", f"/{NAMESPACE[cls]}/", params=params)
    if r.status_code != 200:
        raise ApiError(f"GET {cls} {what}: HTTP {r.status_code}", r.status_code)
    return r.json()


def save(client: Client, path: str) -> dict[str, int]:
    """Read every object of the tree, page by page, into a new gzip file. Returns counts per class.

    A write during the read shifts the pages, so an object can come twice or not at all: `_settle` compares the
    pages with the tree and puts that right before anything is written."""
    started = datetime.now(timezone.utc)
    objects: dict[str, dict[str, dict]] = {}
    for cls, ns in NAMESPACE.items():
        rows = objects[cls] = {}
        page = 1
        while True:
            # one line per page before it is read: a read that hangs names the page it hangs on
            print(f"snapshot: GET /{ns}/ page {page} ({len(rows)} {cls} so far)", file=sys.stderr, flush=True)
            batch = _get(client, cls, f"page {page}", {"page": page, "pagesize": PAGE})
            rows.update((o["handle"], o) for o in batch)
            if len(batch) < PAGE:
                break
            page += 1
    since = int(started.timestamp()) - STAMP_SLACK
    _settle(client, objects, since, since)
    _write(path, client.tree, datetime.now(timezone.utc), _lists(objects), started)
    return {cls: len(rows) for cls, rows in objects.items()}


def refresh(client: Client, old: dict, path: str) -> dict[str, tuple[int, int, int]]:
    """A new snapshot from an older one of the same tree, reading only what may have changed since (`_pass`). The
    result holds what a full `save` would. Returns, per class, (objects, objects read, objects deleted since)."""
    if old.get("tree") != client.tree:
        raise ValueError(f"the snapshot is of tree {old.get('tree')!r}, the login is in {client.tree!r}")
    taken = datetime.now(timezone.utc)  # before the first read: anything changed later is read or caught later
    objects = {cls: {o["handle"]: o for o in old["objects"].get(cls, [])} for cls in NAMESPACE}
    then = {cls: set(rows) for cls, rows in objects.items()}
    read = _settle(client, objects, _reread_from(old), int(taken.timestamp()) - STAMP_SLACK)
    _write(path, client.tree, taken, _lists(objects), taken)
    return {cls: (len(rows), len(read[cls] & set(rows)), len(then[cls] - set(rows))) for cls, rows in objects.items()}


def _lists(objects: dict[str, dict[str, dict]]) -> dict[str, list[dict]]:
    return {cls: list(rows.values()) for cls, rows in objects.items()}


def _settle(client: Client, objects: dict[str, dict[str, dict]], since: int, started: int) -> dict[str, set[str]]:
    """Make `objects` ({class: {handle: object}}) match the live tree, pass after pass, until a pass finds nothing
    moved. The first pass reads again what is stamped at or after `since`, the later ones at or after `started`,
    when this read began. Returns the handles read, per class."""
    read: dict[str, set[str]] = {cls: set() for cls in NAMESPACE}
    for _ in range(PASSES):
        moved = _pass(client, objects, since, read)
        if not moved:
            return read
        since = started
    raise ApiError(f"the tree kept changing: {moved} object(s) still moving after {PASSES} passes; "
                   "no snapshot was written, take it when nothing else writes to the tree")


def _pass(client: Client, objects: dict[str, dict[str, dict]], since: int, read: dict[str, set[str]]) -> int:
    """One list of `change` stamps per class (a single request, so one view of that class), then a read of every
    object that is missing or whose stamp moved, and out with the ones that are gone. As in `gwt-check`, two kinds
    of write are looked for though their stamp may say nothing moved: a second write in the same second (every
    object stamped at or after `since` is read again), and a family write, which also edits its members' family
    lists (the people a changed family names, or who name it, are read again). Returns how many objects differed."""
    moved = 0
    families: set[str] = set()  # changed or gone
    members: set[str] = set()
    for cls, ns in NAMESPACE.items():
        print(f"snapshot: GET /{ns}/ change stamps", file=sys.stderr, flush=True)
        now = {row["handle"]: row.get("change") for row in _get(client, cls, "list", {"keys": "handle,change"})}
        have = objects[cls]
        gone = [h for h in have if h not in now]
        stale = [h for h, change in now.items()
                 if h not in have or have[h].get("change") != change or (change or 0) >= since]
        if cls == "Family":
            families = {*gone, *stale}
            members |= _members(have, families)
        moved += len(gone) + _reread(client, cls, stale, have, read)
        objects[cls] = {h: have[h] for h in now if h in have}  # in the server's order, without the gone
        if cls == "Family":
            members |= _members(objects[cls], families)
    people = objects["Person"]
    for h, person in people.items():
        named = (person.get("family_list") or []) + (person.get("parent_family_list") or [])
        # a family can change or go after its people were paged and before it was: only their lists still name it
        if any(f in families or f not in objects["Family"] for f in named):
            members.add(h)
    return moved + _reread(client, "Person", [h for h in people if h in members], people, read)


def _members(have: dict[str, dict], families: set[str]) -> set[str]:
    """Handles of the father, mother and children of `families`."""
    out = set()
    for fam in (have[h] for h in families if h in have):
        out |= {fam.get("father_handle"), fam.get("mother_handle")}
        out |= {ref.get("ref") for ref in fam.get("child_ref_list") or []}
    return out


def _reread(client: Client, cls: str, handles: list[str], have: dict[str, dict], read: dict[str, set[str]]) -> int:
    """Read `handles` again into `have`; returns how many came back different. One that does not come back was
    deleted since the stamps were listed."""
    moved = 0
    for i in range(0, len(handles), CHUNK):
        part = handles[i:i + CHUNK]
        fresh = {o["handle"]: o for o in _get(client, cls, "by handles", {"handles": ",".join(part)})}
        read[cls].update(fresh)
        for h in part:
            moved += have.get(h) != fresh.get(h)
            if h in fresh:
                have[h] = fresh[h]
            else:
                have.pop(h, None)
    return moved


def _reread_from(old: dict) -> int:
    """The stamp from which an older snapshot may hold a version written over within the same second: when its read
    began. One that does not say is taken to have begun READ_MARGIN before it was taken; with no time at all,
    everything is read again."""
    began = _read_began(old)
    if began is not None:
        return int(began.timestamp()) - STAMP_SLACK
    try:
        return int(datetime.fromisoformat(old["taken"]).timestamp()) - READ_MARGIN
    except (KeyError, TypeError, ValueError):
        return 0


def _write(path: str, tree: str | None, taken: datetime, objects: dict[str, list[dict]], started: datetime) -> None:
    # read_started: Unix time the read began, as in a gwt-check dump, so `gwt-check --from` need not guess it
    data = {"format": FORMAT, "tree": tree, "taken": taken.isoformat(timespec="seconds"),
            "read_started": int(started.timestamp()), "objects": objects}
    # json.dumps, not json.dump: only the first uses the C encoder, several times faster on a whole tree
    raw = json.dumps(data, ensure_ascii=False).encode()
    # O_EXCL: never over another snapshot. 0600: it holds the whole tree, private records and living people included
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as out, gzip.GzipFile(filename="", mode="wb", fileobj=out) as fh:
        fh.write(raw)


_PREFIX = {"Person": "I", "Family": "F", "Event": "E", "Place": "P", "Citation": "C", "Source": "S",
           "Repository": "R", "Media": "O", "Note": "N"}


# merges whose dry run writes what the server's merge moves (place_ops._simulate): only their loser can go
SIMULATED_MERGES = {"Place"}


def overlay(snap: dict, pending: dict, deleted: set, merges=()) -> dict[str, list[dict]]:
    """The snapshot's objects as a dry run would leave them: every planned write in place, every object a merge
    removed gone. An object the plan creates has no Gramps ID yet (the server gives it one), so it gets a
    stand-in, a letter and 9 and six digits, that no real tree reaches, so the checks can name it.

    A planned merge of any other class is refused: the dry run does not move the loser's children, events or
    the references to it, so an overlay without the loser would hold references to an object that is gone."""
    unsimulated = sorted({cls for cls, _, _ in merges if cls not in SIMULATED_MERGES})
    if unsimulated:
        raise ValueError(f"the plan merges {', '.join(unsimulated)} objects, and a dry run does not move what a "
                         "merge moves; leave out --save-overlay for this list, or check the tree after the merge")
    out: dict[str, dict[str, dict]] = {cls: {o["handle"]: o for o in rows} for cls, rows in snap["objects"].items()}
    for (cls, handle), obj in pending.items():
        out.setdefault(cls, {})[handle] = obj
    for cls, handle in deleted:
        out.get(cls, {}).pop(handle, None)
    # a family written by the plan: the server also puts it in its members' lists, so the overlay does the same
    people = out.get("Person", {})
    for (cls, handle) in pending:
        fam = out.get("Family", {}).get(handle) if cls == "Family" else None
        if fam is None:
            continue
        for who in (fam.get("father_handle"), fam.get("mother_handle")):
            if who in people and handle not in people[who].get("family_list", []):
                people[who] = {**people[who], "family_list": [*people[who].get("family_list", []), handle]}
        for ref in fam.get("child_ref_list", []):
            kid = ref.get("ref")
            if kid in people and handle not in people[kid].get("parent_family_list", []):
                people[kid] = {**people[kid], "parent_family_list": [*people[kid].get("parent_family_list", []), handle]}
    n = 0
    taken = {o.get("gramps_id") for rows in out.values() for o in rows.values()}  # a stand-in never repeats a real ID
    for cls, rows in out.items():
        for obj in rows.values():
            if cls in _PREFIX and not obj.get("gramps_id"):
                n += 1
                while f"{_PREFIX[cls]}9{n:06d}" in taken:
                    n += 1
                obj = rows[obj["handle"]] = {**obj, "gramps_id": f"{_PREFIX[cls]}9{n:06d}"}
    return {cls: list(rows.values()) for cls, rows in out.items()}


def save_overlay(path: str, snap: dict, pending: dict, deleted: set, merges=()) -> dict[str, int]:
    """Write `overlay` as a snapshot file (never over another). Returns counts per class."""
    objects = overlay(snap, pending, deleted, merges)
    now = datetime.now(timezone.utc)
    _write(path, snap.get("tree"), now, objects, now)
    return {cls: len(rows) for cls, rows in objects.items()}


def load(path: str) -> dict:
    """A snapshot, or a `gwt-check` dump (`gwt-check dump`, `check --save-dump`), gzip or plain JSON.

    A dump holds the same objects, as the API returns them, under the API's type names; it becomes a snapshot
    taken when the dump was written."""
    with open(path, "rb") as fh:
        raw = fh.read()
    try:
        data = json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
    except (OSError, EOFError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path} is neither a gwt-apply snapshot nor a gwt-check dump ({exc})") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path} is neither a gwt-apply snapshot nor a gwt-check dump")
    if data.get("format") == FORMAT:
        return data
    if "format" not in data and isinstance(data.get("objects"), dict):
        return _from_dump(path, data)
    raise ValueError(f"{path} is neither a gwt-apply snapshot nor a gwt-check dump")


def _from_dump(path: str, dump: dict) -> dict:
    objects = dump["objects"]
    missing = [ns for ns in NAMESPACE.values() if ns != "tags" and objects.get(ns) is None]
    if missing:
        raise ValueError(f"{path}: a gwt-check dump without {', '.join(missing)}; take a new one")
    bad = [ns for ns in NAMESPACE.values() if objects.get(ns) is not None and not _rows(objects[ns])]
    if bad:
        raise ValueError(f"{path}: a gwt-check dump whose {', '.join(bad)} is not a list of objects with handles; "
                         "take a new one")
    if not dump.get("tree"):
        raise ValueError(f"{path}: a gwt-check dump that records no tree; take a new one")
    return {"format": FORMAT, "tree": dump["tree"], "taken": _dump_time(dump), "read_started": dump.get("read_started"),
            "objects": {cls: objects.get(ns) or [] for cls, ns in NAMESPACE.items()}}


def _rows(rows) -> bool:
    return isinstance(rows, list) and all(isinstance(o, dict) and isinstance(o.get("handle"), str) for o in rows)


def _read_began(data: dict) -> datetime | None:
    started = data.get("read_started")
    if isinstance(started, (int, float)) and not isinstance(started, bool):
        try:
            return datetime.fromtimestamp(started, timezone.utc)
        except (OverflowError, OSError, ValueError):  # out of range or NaN: fall back to dumped_at
            pass
    return None


def _dump_time(dump: dict) -> str:
    """When the dump was read, for the header line: read_started, the moment gwt-check began reading, as
    gwt-check itself takes it; else dumped_at; else unknown."""
    began = _read_began(dump)
    if began is not None:
        return began.isoformat(timespec="seconds")
    try:
        return datetime.fromisoformat(dump["dumped_at"]).isoformat(timespec="seconds")
    except (KeyError, TypeError, ValueError):
        return "unknown"


def check(client: Client, snap: dict, planner: Client) -> list[str]:
    """What changed on the server since the snapshot, among what the plan made by `planner` relies on."""
    objects = snap["objects"]
    touched: dict[str, set[str]] = {}
    for cls, h in planner.reads | set(planner.pending):
        touched.setdefault(cls, set()).add(h)
    named: dict[str, dict[str, str | None]] = {}
    for (cls, gid), h in planner.named.items():
        named.setdefault(cls, {})[gid] = h
    problems = []
    for cls in sorted(set(touched) | set(named) | planner.listed):
        r = client._request("GET", f"/{NAMESPACE[cls]}/", params={"keys": "handle,change,gramps_id"})
        if r.status_code != 200:
            raise ApiError(f"GET {cls} list: HTTP {r.status_code}", r.status_code)
        # the apply's own lock note is not a change to the tree
        now = {row["handle"]: row for row in r.json() if row["handle"] != LOCK_HANDLE}
        then = {o["handle"]: o for o in objects.get(cls, []) if o["handle"] != LOCK_HANDLE}
        said = set()  # one line per object, whatever the plan did with it
        for h in sorted(touched.get(cls, ())):
            a, b = then.get(h), now.get(h)
            if a is None and b is None:
                continue
            label = f"{cls} {(b or a).get('gramps_id') or h}"
            if a is None:
                problems.append(f"{label} was made after the snapshot")
            elif b is None:
                problems.append(f"{label} was deleted after the snapshot")
            elif a.get("gramps_id") != b.get("gramps_id"):  # `change` counts seconds, so the same stamp proves nothing
                problems.append(f"{cls} {a.get('gramps_id') or h} has another Gramps ID since the snapshot")
            elif a.get("change") != b.get("change"):
                problems.append(f"{label} changed after the snapshot")
            else:
                continue
            said.add(h)
        # an object the plan only named by its Gramps ID: the ID must still mean the same object, or still be free
        holders = {row.get("gramps_id"): h for h, row in now.items()}
        for gid, h in sorted(named.get(cls, {}).items()):
            if h in said:
                continue
            if h is None and gid in holders:
                if f"{cls} {gid} was made after the snapshot" not in problems:  # the plan can also know it by its handle
                    problems.append(f"{cls} {gid} was made after the snapshot")
            elif h is not None and h not in now:
                problems.append(f"{cls} {gid} was deleted after the snapshot")
            elif h is not None and now[h].get("gramps_id") != gid:
                problems.append(f"{cls} {gid} has another Gramps ID since the snapshot")
        if cls in planner.listed:
            added = set(now) - set(then)
            gone = set(then) - set(now)
            if added or gone:
                problems.append(
                    f"{len(added)} {cls} object(s) added and {len(gone)} deleted after the snapshot, "
                    f"and the plan searched every {cls}"
                )
    return problems
