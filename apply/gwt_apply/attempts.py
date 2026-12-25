"""Writes an earlier run of a list tried and never saw confirmed, read back from its log.

A run that is killed, or gives up on a busy server, forgets what its last write was about. Its log does not: the line
before every PUT holds the object as it was and as it was sent, and the line before a DELETE holds the object. The next
try of the same list starts from these, so it neither writes over nor deletes what someone changed in between. The log
also says which object each reference of the list meant: a Gramps ID can name another object by the next try."""

from __future__ import annotations

from .client import CLS_OF_NAMESPACE, Client
from .lock import LOCK_HANDLE


def _object(path: str) -> tuple[str, str] | None:
    parts = [p for p in str(path or "").split("/") if p]
    known = len(parts) == 2 and parts[0] in CLS_OF_NAMESPACE and parts[1] != LOCK_HANDLE
    return (CLS_OF_NAMESPACE[parts[0]], parts[1]) if known else None


def _answered(e: dict) -> bool:
    """Whether the server's answer in a request line leaves no doubt: it refused a write, or the object is deleted.
    `busy` is what the client made of the whole answer; the line keeps only the start of the text."""
    status = e.get("status")
    if status is None or e.get("busy") is not False:
        return False
    return 400 <= status < 500 or (e["method"] == "DELETE" and status == 200)


def unsettled(entries) -> tuple[dict, dict, dict]:
    """(`Client.tried`, `Client.doomed`, `Client.meant`) as the runs that wrote `entries`, oldest first, left them. An
    attempt is settled when a read or the server's answer decided it, when its op ended as done or skipped, or when a
    `no-retry` line handed the object to a person: whoever runs the list again after that has been told to look at it.
    What a reference meant counts from a run that began to write, and stays until such a line names the reference."""
    tried: dict = {}
    doomed: dict = {}
    meant: dict = {}
    named: dict = {}  # of the run being read, while it has not begun to write
    writes = False
    for e in entries:
        if e.get("dry_run"):
            continue
        key, event = _object(e.get("path")), e.get("event")
        ops = frozenset(e.get("keys") or [e.get("key")])
        if event == "start":
            named, writes = {}, False
        elif event == "named":
            (meant if writes else named).setdefault((e.get("key"), e.get("cls"), e.get("ref")), e.get("handle"))
        elif event == "write-begins":
            meant, writes = {**named, **meant}, True
        elif event == "op" and e.get("status") in ("done", "skip"):
            for kept in (tried, doomed):
                for k in [k for k, (_, theirs) in kept.items() if theirs & ops]:
                    del kept[k]
        if key is None:
            continue
        if event == "no-retry":
            tried.pop(key, None)
            doomed.pop(key, None)
            meant = {k: h for k, h in meant.items() if k[1:] != (e.get("cls"), e.get("ref"))}
        elif event == "update-readback" and e.get("state") == "verified":
            tried.pop(key, None)
            if key in doomed and isinstance(e.get("after"), dict):  # the run itself changed what it is to delete
                doomed[key] = ([Client.tried_state(key[0], e["after"])], doomed[key][1])
        elif e.get("method") in ("PUT", "DELETE") and _answered(e):  # each answer settles its own kind of write
            (tried if e["method"] == "PUT" else doomed).pop(key, None)
        elif event == "update-preimage" and isinstance(e.get("before"), dict) and isinstance(e.get("intended"), dict):
            tried[key] = ([Client.tried_state(key[0], e[k]) for k in ("before", "intended")], ops)
            if key in doomed:
                doomed[key][0].append(tried[key][0][1])
        elif event == "delete-preimage" and isinstance(e.get("object"), dict):
            doomed.setdefault(key, ([Client.tried_state(key[0], e["object"])], ops))
    return tried, doomed, meant
