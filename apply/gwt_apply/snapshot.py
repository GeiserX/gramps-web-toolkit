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
import sys
from datetime import datetime, timezone

from .client import NAMESPACE, ApiError, Client
from .lock import LOCK_HANDLE

FORMAT = "gwt-apply-snapshot/1"
PAGE = 500
CHUNK = 100  # handles per read of changed objects


def save(client: Client, path: str) -> dict[str, int]:
    """Read every object of the tree, page by page, into a new gzip file. Returns counts per class."""
    started = datetime.now(timezone.utc)
    objects: dict[str, list[dict]] = {}
    for cls, ns in NAMESPACE.items():
        rows: list[dict] = []
        page = 1
        while True:
            # one line per page before it is read: a read that hangs names the page it hangs on
            print(f"snapshot: GET /{ns}/ page {page} ({len(rows)} {cls} so far)", file=sys.stderr, flush=True)
            r = client._request("GET", f"/{ns}/", params={"page": page, "pagesize": PAGE})
            if r.status_code != 200:
                raise ApiError(f"GET {cls} page {page}: HTTP {r.status_code}", r.status_code)
            batch = r.json()
            rows += batch
            if len(batch) < PAGE:
                break
            page += 1
        objects[cls] = rows
    _write(path, client.tree, datetime.now(timezone.utc), objects, started)
    return {cls: len(rows) for cls, rows in objects.items()}


def refresh(client: Client, old: dict, path: str) -> dict[str, tuple[int, int, int]]:
    """A new snapshot from an older one of the same tree, reading only what changed since: one list of
    `change` stamps per class, then every object whose stamp moved or that is new. The result holds what a
    full `save` would. Returns, per class, (objects, objects read, objects deleted since)."""
    if old.get("tree") != client.tree:
        raise ValueError(f"the snapshot is of tree {old.get('tree')!r}, the login is in {client.tree!r}")
    taken = datetime.now(timezone.utc)  # before the first read: anything changed later is read or caught later
    objects: dict[str, list[dict]] = {}
    counts = {}
    for cls, ns in NAMESPACE.items():
        print(f"snapshot: GET /{ns}/ change stamps", file=sys.stderr, flush=True)
        r = client._request("GET", f"/{ns}/", params={"keys": "handle,change"})
        if r.status_code != 200:
            raise ApiError(f"GET {cls} list: HTTP {r.status_code}", r.status_code)
        now = {row["handle"]: row.get("change") for row in r.json()}
        then = {o["handle"]: o for o in old["objects"].get(cls, [])}
        stale = [h for h, change in now.items() if h not in then or then[h].get("change") != change]
        fresh: dict[str, dict] = {}
        for i in range(0, len(stale), CHUNK):
            r = client._request("GET", f"/{ns}/", params={"handles": ",".join(stale[i:i + CHUNK])})
            if r.status_code != 200:
                raise ApiError(f"GET {cls} by handles: HTTP {r.status_code}", r.status_code)
            fresh.update((o["handle"], o) for o in r.json())
        # a stale object the second read did not return was deleted in between
        objects[cls] = [fresh[h] if h in fresh else then[h] for h in now if h in fresh or h not in stale]
        counts[cls] = (len(objects[cls]), len(fresh), len(set(then) - set(now)))
    _write(path, client.tree, taken, objects, taken)
    return counts


def _write(path: str, tree: str | None, taken: datetime, objects: dict[str, list[dict]], started: datetime) -> None:
    # read_started: Unix time the read began, as in a gwt-check dump, so `gwt-check --from` need not guess it
    data = {"format": FORMAT, "tree": tree, "taken": taken.isoformat(timespec="seconds"),
            "read_started": int(started.timestamp()), "objects": objects}
    with gzip.open(path, "xt", encoding="utf-8") as fh:  # never over another snapshot
        json.dump(data, fh, ensure_ascii=False)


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
    return {"format": FORMAT, "tree": dump["tree"], "taken": _dump_time(dump),
            "objects": {cls: objects.get(ns) or [] for cls, ns in NAMESPACE.items()}}


def _rows(rows) -> bool:
    return isinstance(rows, list) and all(isinstance(o, dict) and isinstance(o.get("handle"), str) for o in rows)


def _dump_time(dump: dict) -> str:
    """When the dump was read, for the header line only: read_started, the moment gwt-check began reading, as
    gwt-check itself takes it; else dumped_at; else unknown."""
    started = dump.get("read_started")
    if isinstance(started, (int, float)) and not isinstance(started, bool):
        try:
            return datetime.fromtimestamp(started, timezone.utc).isoformat(timespec="seconds")
        except (OverflowError, OSError, ValueError):  # out of range or NaN: fall back to dumped_at
            pass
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
    problems = []
    for cls in sorted(set(touched) | planner.listed):
        r = client._request("GET", f"/{NAMESPACE[cls]}/", params={"keys": "handle,change,gramps_id"})
        if r.status_code != 200:
            raise ApiError(f"GET {cls} list: HTTP {r.status_code}", r.status_code)
        # the apply's own lock note is not a change to the tree
        now = {row["handle"]: row for row in r.json() if row["handle"] != LOCK_HANDLE}
        then = {o["handle"]: o for o in objects.get(cls, []) if o["handle"] != LOCK_HANDLE}
        for h in sorted(touched.get(cls, ())):
            a, b = then.get(h), now.get(h)
            label = f"{cls} {(b or a or {}).get('gramps_id') or h}"
            if a is None and b is not None:
                problems.append(f"{label} was made after the snapshot")
            elif a is not None and b is None:
                problems.append(f"{label} was deleted after the snapshot")
            elif a is not None and a.get("change") != b.get("change"):
                problems.append(f"{label} changed after the snapshot")
        if cls in planner.listed:
            added = set(now) - set(then)
            gone = set(then) - set(now)
            if added or gone:
                problems.append(
                    f"{len(added)} {cls} object(s) added and {len(gone)} deleted after the snapshot, "
                    f"and the plan searched every {cls}"
                )
    return problems
