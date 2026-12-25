"""Writes an earlier run of a list tried and never saw confirmed, read back from its log.

A run that is killed, or gives up on a busy server, forgets what its last write was about. Its log does not: the line
before every PUT holds the object as it was and as it was sent, and the line before a DELETE holds the object. The next
try of the same list starts from these, so it neither writes over nor deletes what someone changed in between."""

from __future__ import annotations

from .client import CLS_OF_NAMESPACE, Client
from .lock import LOCK_HANDLE


def _object(path: str) -> tuple[str, str] | None:
    parts = [p for p in str(path or "").split("/") if p]
    known = len(parts) == 2 and parts[0] in CLS_OF_NAMESPACE and parts[1] != LOCK_HANDLE
    return (CLS_OF_NAMESPACE[parts[0]], parts[1]) if known else None


def _answered(e: dict) -> bool:
    """Whether the server's answer in a request line leaves no doubt: it refused a write, or the object is deleted."""
    status = e.get("status")
    if status is None or "database is locked" in str(e.get("error")).lower():
        return False
    return 400 <= status < 500 or (e["method"] == "DELETE" and status == 200)


def unsettled(entries) -> tuple[dict, dict]:
    """(`Client.tried`, `Client.doomed`) as the runs that wrote `entries`, oldest first, left them. An attempt is
    settled when a read or the server's answer decided it, when its op ended as done or skipped, or when a `no-retry` line handed the object
    to a person: whoever runs the list again after that has been told to look at it."""
    tried: dict = {}
    doomed: dict = {}
    for e in entries:
        if e.get("dry_run"):
            continue
        key, event = _object(e.get("path")), e.get("event")
        ops = frozenset(e.get("keys") or [e.get("key")])
        if event == "op" and e.get("status") in ("done", "skip"):
            for kept in (tried, doomed):
                for k in [k for k, (_, theirs) in kept.items() if theirs & ops]:
                    del kept[k]
        elif key is None:
            continue
        elif event == "no-retry" or (event == "update-readback" and e.get("state") == "verified") \
                or (e.get("method") in ("PUT", "DELETE") and _answered(e)):
            tried.pop(key, None)
            doomed.pop(key, None)
        elif event == "update-preimage" and isinstance(e.get("before"), dict) and isinstance(e.get("intended"), dict):
            tried[key] = ([Client.tried_state(key[0], e[k]) for k in ("before", "intended")], ops)
        elif event == "delete-preimage" and isinstance(e.get("object"), dict):
            doomed.setdefault(key, (Client.tried_state(key[0], e["object"]), ops))
    return tried, doomed
