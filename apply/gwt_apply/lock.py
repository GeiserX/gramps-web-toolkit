"""One --apply per tree at a time: a lock note inside the tree itself, so it holds across machines.

The lock is a private note with a fixed handle. Creating it is the test-and-set: the server refuses
a second object with the same handle. It says who holds it and until when; the holder pushes that
time forward while it works and deletes the note when it stops while its lease still has margin. A
holder that died leaves a note that expires. From Gramps Web API 3.26.0 the next run then takes it
over in one step: a PUT that puts its own name in the note, with If-Match, so of two runs that saw
the same expired note the server lets one through; and a release whose lease is expired or near
expiry never calls DELETE there (it leaves an expired note for takeover or expires a nearly-expired
one with a fenced PUT). An older server has no such step, and a delete followed by a create would
let the second run delete the first one's new lock, so there an expired lock needs --break-lock.
"""

from __future__ import annotations

import json
import math
import os
import socket
import time
from datetime import datetime, timezone

from .client import ApiError, Client, NoStrongEtag, Retryable, Stale
from .ops import stable_handle

LOCK_HANDLE = stable_handle("gwt-apply-lock")
LOCK_ID = "GWTLOCK"
# Below this remaining lease on a conditional-takeover server, release() never calls unconditional DELETE.
_DELETE_MARGIN = 60.0


class LockHeld(Exception):
    """Another apply holds the tree."""


def _now() -> float:
    return time.time()


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


def read_lock(client: Client) -> dict | None:
    note = client.get_live("Note", LOCK_HANDLE)  # never from a snapshot
    if note is None:
        return None
    try:
        info = json.loads((note.get("text") or {}).get("string") or "{}")
    except json.JSONDecodeError:
        info = {}
    info["_note"] = note
    return info


class TreeLock:
    def __init__(self, client: Client, run_id: str, *, ttl: float = 900.0, retries: int = 5, retry_wait: float = 30.0):
        self.c = client
        self.run_id = run_id
        self.ttl = ttl
        self.expires = 0.0
        self.retries = retries
        self.retry_wait = retry_wait

    def _busy(self, fn):
        """Run fn, waiting and trying again while the server says it is busy ("database is locked")."""
        for attempt in range(1, self.retries + 1):
            try:
                return fn()
            except Retryable:
                if attempt == self.retries:
                    raise
                time.sleep(self.retry_wait)

    def _note(self, expires: float) -> dict:
        info = {
            "tool": "gwt-apply",
            "run": self.run_id,
            "host": socket.gethostname(),
            "pid": os.getpid(),
            "user": self.c.username,
            "expires": _iso(expires),
            "expires_ts": expires,
        }
        return {
            "_class": "Note",
            "handle": LOCK_HANDLE,
            "gramps_id": LOCK_ID,
            "type": "General",
            "private": True,
            "format": 0,
            "text": {"_class": "StyledText", "string": json.dumps(info), "tags": []},
        }

    def wait_free(self, wait: float, *, poll: float = 10.0, say=None) -> bool:
        """Wait up to `wait` seconds for another apply's live lock to go. True when the tree is free (or the lock is
        ours, or has expired); False when the time is up with a live lock still there. Takes nothing and writes nothing:
        acquire() makes the real test-and-set afterwards, so two waiters never both think the tree is free."""
        end = _now() + wait
        while True:
            held = self._busy(lambda: read_lock(self.c))
            if held is None or held.get("run") == self.run_id:
                return True
            left = float(held.get("expires_ts") or 0) - _now()
            if left <= 0:
                return True
            if _now() >= end:
                return False  # time is up
            if say is not None:
                say(f"waiting for run {held.get('run')} on {held.get('host')} (pid {held.get('pid')}); about "
                    f"{math.ceil(left)} seconds left on its lease, waiting at most {math.ceil(end - _now())} more")
            time.sleep(max(0.0, min(poll, end - _now(), left)))

    def acquire(self, *, break_lock: bool = False) -> str | None:
        """Take the lock. Returns a line about a lock taken over, or None. Raises LockHeld."""
        return self._busy(lambda: self._acquire(break_lock))

    def _acquire(self, break_lock: bool) -> str | None:
        taken_over = None
        held = read_lock(self.c)
        if held is not None and held.get("run") == self.run_id:
            self.expires = float(held.get("expires_ts") or 0)
            return None  # an earlier try made it, but its answer was lost
        if held is not None:
            now = _now()
            alive = float(held.get("expires_ts") or 0) > now
            who = f"run {held.get('run')} on {held.get('host')} (pid {held.get('pid')}), expires {held.get('expires')}"
            if alive and not break_lock:
                remaining = math.ceil(float(held.get("expires_ts") or 0) - now)
                raise LockHeld(f"another apply holds this tree: {who}; about {remaining} seconds left on its lease; wait, "
                               f"or pass --break-lock once you have checked on {held.get('host')} that it stopped "
                               "(a PID alone proves nothing)")
            taken_over = f"took over the lock of {who}"
            if self.c._sends_if_match():
                try:
                    self._replace(held)
                    return taken_over
                except NoStrongEtag:
                    pass  # final pre-write read lacked a strong ETag: follow the refusal / --break-lock path
            if not break_lock:
                raise LockHeld(f"the lock of {who} has expired, but this server cannot hand it over in one step (that "
                               "needs Gramps Web API 3.26.0 or later and a strong ETag), so two applies could both take "
                               f"it; check on {held.get('host')} that the run stopped (a PID alone proves nothing), then "
                               "run one apply with --break-lock")
            self.c.delete("Note", LOCK_HANDLE)
        expires = _now() + self.ttl
        try:
            self.c.create(self._note(expires))
        except Retryable:
            raise
        except ApiError as exc:
            held = read_lock(self.c)
            raise LockHeld(f"another apply took the lock first: run {held and held.get('run')}") from exc
        self._check_mine()
        self.expires = expires
        return taken_over

    def _check_mine(self) -> None:
        mine = read_lock(self.c)
        if mine is None or mine.get("run") != self.run_id:
            raise LockHeld(f"another apply took the lock first: run {mine and mine.get('run')}")

    def _write_over(self, held: dict, expires: float, *, require_strong_etag: bool = False) -> None:
        """Put our name and `expires` in the note as it was read; Stale, NoStrongEtag or Retryable on refusal."""
        self.c.update({**held["_note"], "_class": "Note", "text": self._note(expires)["text"]},
                      require_strong_etag=require_strong_etag)

    def _replace(self, held: dict) -> None:
        """Take over the note `held` in one conditional PUT. Raises LockHeld if another apply was first; the note is
        never deleted here, so the loser cannot remove the winner's lock."""
        expires = _now() + self.ttl
        try:
            self._write_over(held, expires, require_strong_etag=True)
        except NoStrongEtag:
            raise
        except ApiError as exc:
            now = read_lock(self.c)
            if now is None:
                raise Retryable("the lock note was deleted during the takeover") from exc  # free now: try again
            if now.get("run") == self.run_id:
                self.expires = expires
                return  # our PUT landed, but its answer was lost
            if (now.get("run"), now.get("expires_ts")) == (held.get("run"), held.get("expires_ts")):
                raise  # nobody took it: the server was busy or refused the write
            raise LockHeld(f"another apply took or renewed the lock first: run {now.get('run')}") from exc
        self._check_mine()
        self.expires = expires

    def refresh(self) -> None:
        """Push the expiry forward when half of it is gone. Raises LockHeld if the lock is no longer ours."""
        if self.expires - _now() > self.ttl / 2:
            return
        self._busy(self._refresh)

    def _refresh(self) -> None:
        held = read_lock(self.c)
        if held is None or held.get("run") != self.run_id:
            raise LockHeld(f"lost the lock (now held by run {held and held.get('run')}); stopping")
        expires = _now() + self.ttl
        try:
            self._write_over(held, expires)
        except Stale as exc:
            raise LockHeld("lost the lock (another apply took it during a refresh); stopping") from exc
        self.expires = expires

    def release(self) -> None:
        def go():
            held = read_lock(self.c)
            if held is None or held.get("run") != self.run_id:
                return
            left = float(held.get("expires_ts") or 0) - _now()
            margin = min(_DELETE_MARGIN, self.ttl / 2)
            if left <= margin and self.c._sends_if_match():
                if left > 0:
                    # fenced by If-Match on the final pre-write read: a successor's lock stays on 412 (Stale)
                    self._write_over(held, _now(), require_strong_etag=True)
                return  # expired or near expiry on a conditional-takeover server: never send an unfenced DELETE
            self.c.delete("Note", LOCK_HANDLE)

        try:
            self._busy(go)
        except (LockHeld, ApiError):
            return  # cleanup never masks the run's result or skips restoring signal handlers
