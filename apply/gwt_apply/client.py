"""Gramps Web REST client: login, reads with an overlay for dry-run, logged writes."""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import math
import os
import re
import time
import urllib.parse
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import requests

from . import version
from .dates import date_key

# the Gramps Web maintainer asks every API client to say who it is
USER_AGENT = f"gramps-web-toolkit/{version()} (gwt-apply; +https://github.com/GeiserX/gramps-web-toolkit)"

# Gramps class -> REST namespace
NAMESPACE = {
    "Person": "people",
    "Family": "families",
    "Event": "events",
    "Place": "places",
    "Citation": "citations",
    "Source": "sources",
    "Repository": "repositories",
    "Media": "media",
    "Note": "notes",
    "Tag": "tags",
}
CLS_OF_NAMESPACE = {ns: cls for cls, ns in NAMESPACE.items()}


class ApiError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class Retryable(ApiError):
    """The server was busy ("database is locked", 5xx): rerun the whole op."""


class Stale(ApiError):
    """An object changed on the server since it was read, from the snapshot or right before its PUT."""


class NoStrongEtag(ApiError):
    """A conditional write asked for a strong ETag, and the pre-write read had none."""


def _if_match(etag: str | None) -> str | None:
    """A GET's ETag as `If-Match` wants it: without the ":gzip" (or ":br"...) a compressed response adds inside the
    quotes, which PUT refuses before Gramps Web API 3.27.1. The quotes and a weak "W/" stay. None without an ETag."""
    return re.sub(r':(?:gzip|br|deflate|zstd)("?)$', r"\1", (etag or "").strip()) or None


def _etag_is_object_hash(version_text: Any) -> bool:
    """Whether this Gramps Web API answers a plain GET with the hash PUT compares If-Match with: 3.26.0 and later."""
    m = re.match(r"(\d+)\.(\d+)", str(version_text or ""))
    return bool(m) and (int(m[1]), int(m[2])) >= (3, 26)


def _new_gramps_id(r, body) -> str | None:
    """The Gramps ID the server gave the object a POST /objects/ made, from its answer (or the one we sent)."""
    try:
        made = {e.get("handle"): (e.get("new") or {}).get("gramps_id") for e in r.json() if e.get("type") == "add"}
    except (ValueError, AttributeError, TypeError):
        made = {}
    first = body[0] if isinstance(body, list) and body else {}
    return made.get(first.get("handle")) or first.get("gramps_id") or None


def api_base(url: str) -> str:
    """GWT_URL -> the API root. The site address and the API address (ending in /api) both work."""
    url = url.strip().rstrip("/")
    return (url[: -len("/api")] if url.endswith("/api") else url) + "/api"


def url_problem(url: str) -> str | None:
    """Why GWT_URL cannot be used, or None."""
    parts = urllib.parse.urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return f"GWT_URL must be an http:// or https:// address, such as https://gramps.example.org; got {url!r}"
    return None


REDIRECTS = 5  # hops one login or write may take on its own server
RETRY_AFTER_MAX = 3600.0  # s: the longest wait a Retry-After header can ask for


def _retry_after(value: str | None, default: float) -> float:
    """Seconds a Retry-After header asks to wait, from its number of seconds or its HTTP date, never negative and at
    most RETRY_AFTER_MAX. `default` when the header is missing or cannot be read."""
    text = str(value or "").strip()
    try:
        wait = float(text)
    except ValueError:
        try:
            when = parsedate_to_datetime(text)
            wait = (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp() - time.time()
        except (TypeError, ValueError, IndexError, OverflowError):
            return default
    return min(max(wait, 0.0), RETRY_AFTER_MAX) if math.isfinite(wait) else default


PORTS = {"http": 80, "https": 443}  # what an address without a port means


def _same_server(url: str, target: str) -> bool:
    """Whether a login or a write sent to `url` may follow a redirect to `target`: the same scheme, host and port, or
    the same host going from http to https on the standard ports. Never another host, and never back to http."""
    try:
        a, b = urllib.parse.urlsplit(url), urllib.parse.urlsplit(target)
        ports = tuple(PORTS.get(x.scheme) if x.port is None else x.port for x in (a, b))
    except ValueError:
        return False
    if not a.hostname or a.hostname != b.hostname:
        return False
    if a.scheme == b.scheme:
        return ports[0] == ports[1]
    return (a.scheme, b.scheme) == ("http", "https") and ports == (80, 443)


def jwt_claims(token: str) -> dict:
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


# Gramps Web completes every written dict that names its _class with the empty values of that class
# (gramps_webapi/api/util.py complete_gramps_object_dict), so an item written bare reads back whole. Each list
# here gets those empty values on both sides of a readback comparison; a value that is set still has to match.
REF_DEFAULTS = {
    "placeref_list": {"date": None},
    "reporef_list": {"private": False, "note_list": []},
    "media_list": {"private": False, "attribute_list": [], "citation_list": [], "note_list": [], "rect": None},
    "alternate_names": {"private": False, "date": None, "citation_list": [], "note_list": [],
                        "call": "", "nick": "", "suffix": "", "title": "",
                        "group_as": "", "sort_as": 0, "display_as": 0, "famnick": ""},
    "alt_names": {"date": None},
    "event_ref_list": {"attribute_list": [], "citation_list": [], "note_list": [], "private": False},
    "child_ref_list": {"citation_list": [], "note_list": [], "private": False},
    "attribute_list": {"private": False, "citation_list": [], "note_list": []},  # an Attribute; a SrcAttribute has no lists
}
# the same for a list inside an item of one of the lists above: the Surnames of an alternate name
NESTED_DEFAULTS = {("alternate_names", "surname_list"): {"prefix": "", "origintype": "", "connector": ""}}


def _canonical_date(date: dict) -> dict:
    """A Date by what it means (`date_key`), without what the server derives from it: the sort value, the year, an unset
    format, and the display text it renders for a date with values ("before 1717"). A date with no values keeps its text,
    the only thing it says. The new-year day and the dual-year flag in `dateval` move the date, so they stay."""
    modifier, quality, values, calendar, text = date_key(date)
    row = {k: v for k, v in date.items() if k not in ("sortval", "year", "text", "newyear", "format")}
    row.update(modifier=modifier, quality=quality, calendar=calendar)
    if not any(values):
        text = date.get("text") or ""
    if text:
        row["text"] = text
    if date.get("newyear"):
        row["newyear"] = date["newyear"]
    if date.get("format") is not None:
        row["format"] = date["format"]
    return row


def _empty_date(value) -> bool:
    """The Date Gramps gives a name or reference written without one: no calendar, modifier, quality, value or text."""
    return isinstance(value, dict) and not any(value.get(k) for k in ("calendar", "modifier", "quality", "text",
                                                                        "sortval", "newyear")) \
        and not any(value.get("dateval") or [])


def _canonical_ref(ref: dict) -> dict:
    """Empty values the server writes differently from how they were sent: a missing region reads back as [] (the
    API's emitter turns None into []), a missing date as an empty Date."""
    if ref.get("rect") == []:
        ref["rect"] = None
    if _empty_date(ref.get("date")):
        ref["date"] = None
    return ref


def _page(obj: dict) -> str | None:
    """The page as add_citation compares it, or None when the tree holds something that is not text: no op names that."""
    page = obj.get("page") or ""
    return page.strip() if isinstance(page, str) else None


class Writes(dict):
    """(class, handle) -> object, as this run wrote or planned it, with an index of what a long list looks up at every
    op: a Gramps ID, and the citations on one page of a source. An object in here is replaced, never edited in place."""

    def __init__(self, objs=()):
        super().__init__()
        self._place: dict[tuple[str, str], int] = {}
        self._added = 0
        self._index: dict[tuple, set[tuple[str, str]]] = {}  # what is looked up -> the keys of the objects that have it
        for key, obj in dict(objs).items():
            self[key] = obj

    @staticmethod
    def _looked_up(key: tuple[str, str], obj: dict) -> list[tuple]:
        by_id = ("id", key[0], obj.get("gramps_id"))
        return [by_id, ("page", obj.get("source_handle"), _page(obj))] if key[0] == "Citation" else [by_id]

    def __setitem__(self, key, obj):
        if key in self:
            self._forget(key)
        else:
            self._added += 1
            self._place[key] = self._added
        super().__setitem__(key, obj)
        for what in self._looked_up(key, obj):
            self._index.setdefault(what, set()).add(key)

    def pop(self, key, *default):
        if key in self:
            self._forget(key)
        return super().pop(key, *default)

    def _forget(self, key) -> None:
        for what in self._looked_up(key, self[key]):
            self._index[what].discard(key)

    def place(self, key: tuple[str, str]) -> int:
        """Where the key stands in the order of the dict."""
        return self._place[key]

    def with_id(self, cls: str, gramps_id: str) -> str | None:
        """The handle of the first object of a class with this Gramps ID."""
        first = min(self._index.get(("id", cls, gramps_id), ()), key=self.place, default=None)
        return first and first[1]

    def on_page(self, source: str, page: str) -> set[tuple[str, str]]:
        """The keys of the citations of a source on a page."""
        return self._index.get(("page", source, page), set())


class Client:
    """One tree, one login. In dry-run every write lands in `self.pending` instead."""

    def __init__(
        self,
        url: str,
        username: str,
        password: str,
        *,
        tree: str | None = None,
        token: str | None = None,
        dry_run: bool = True,
        log_path: str | None = None,
        session: Any = None,
    ):
        self.base = api_base(url)
        self.username = username
        self._password = password
        # a persistent Gramps Web access token of scope "sync": exchanged for a JWT instead of the password
        self._sync_token = token
        self.expected_tree = tree
        self.dry_run = dry_run
        self.session = session or requests.Session()
        self.token: str | None = None
        self.tree: str | None = None
        self.pending = Writes()
        # Run-wide indexes, each read once. They stay true for the run because the tree's lock keeps other
        # appliers out and this client adds its own writes to them; a GET still reads every object it changes.
        self._ids: dict[str, dict[str, str]] = {}  # class -> Gramps ID -> handle
        self._handles: dict[str, set[str]] = {}  # class -> every handle
        self._lists: dict[tuple[str, tuple], list[dict]] = {}  # (class, keys) -> rows from the server
        self._cited: tuple[list, dict, dict] | None = None  # `citations_on_page`: a list, its rows by source, and by page
        self.written = Writes()  # what this run created or changed, for the indexes
        # updates whose outcome is unknown (the PUT may have landed, the readback could not confirm it): the body
        # sent, which the tree may hold now though every read so far shows the object as it was
        self.unconfirmed: dict[tuple[str, str], dict] = {}
        # updates whose lost answer was followed by a read showing neither the old nor the sent object, or by no
        # read at all: someone else may have written it, so no later pass may write it again
        self.diverged: set[tuple[str, str]] = set()
        # A PUT or a DELETE that no read or answer confirmed yet, with the keys of the ops it was for: the states the
        # object may be in when nobody else touched it. Any other state is someone's change, and a retry keeps it.
        self.tried: dict[tuple[str, str], tuple[list[dict], frozenset]] = {}
        self.doomed: dict[tuple[str, str], tuple[list[dict], frozenset]] = {}
        # (op key, class, reference) -> the handle an op took it for, in this run or in an earlier one of the list;
        # None when no object had it
        self.meant: dict[tuple[str, str, str], str | None] = {}
        self.created: dict[tuple[str, str], str | None] = {}  # (class, handle) -> gramps_id created by this list
        # Successful family PUTs from an interrupted unlink, before the reason note was attached.
        self.spouse_cuts: dict[str, tuple[str, str]] = {}
        self.checked: dict[tuple[str, str], dict] = {}  # what the look right before a delete found
        self._etags: dict[tuple[str, str], str | None] = {}  # the If-Match value of each object's last plain GET
        self._conditional: bool | None = None  # whether the server's ETags work as If-Match; asked before the first PUT
        self.unsure: set[tuple[str, str]] = set()  # creates with no answer: the server may have them
        # "METHOD path" of each write with no clear answer (timeout, dropped connection, 5xx, "database is
        # locked"): the server may have done it. The applier empties it before every try of an op.
        self.unknown_write: list[str] = []
        # With a snapshot, reads come from it, except for objects this run wrote (or made the server change)
        self.snapshot: dict[str, dict[str, dict]] | None = None
        self.offline = False  # a dry run on a snapshot: no server at all
        self.stale: set[tuple[str, str]] = set()
        # Seconds waited before each extra read after a PUT: a GET right after the PUT can still serve
        # the pre-write state, so one stale read is not yet a mismatch. Tests set this to zeros.
        self.readback_waits: tuple[float, ...] = (0.4, 1.0, 2.0)
        self.repointed: dict[str, str] = {}  # loser source or person -> winner, from this run's merges (also in a dry run)
        self.unanswered_merges: dict[tuple[str, str], str] = {}  # (class, loser) -> winner of a merge with no answer
        self.reads: set[tuple[str, str]] = set()  # every object the run read, for the snapshot check
        # (class, Gramps ID) -> the handle the run took it for, None when no object had it, for the snapshot check
        self.named: dict[tuple[str, str], str | None] = {}
        self.listed: set[str] = set()  # every class the run searched as a whole
        self.deleted: set[tuple[str, str]] = set()  # objects a merge removed
        self.merges: list[tuple[str, str, str]] = []  # (class, winner, loser) of every merge this run made or planned
        self.unsnapped: set[str] = set()  # classes a merge changed all over: read from the server from then on
        # "x": a log file is never appended to or overwritten; each run writes its own. It is opened once the
        # login went through (or an offline snapshot is loaded), with a `start` line of `run_info` and the tree;
        # lines before that wait in `_pending_log`, so a run that never logs in leaves no file.
        self._log_path = log_path
        self._log = None
        self._log_durable = False
        self._log_ready = False
        self._pending_log: list[dict] = []
        self.run_info: dict = {}
        self.context: dict = {}  # op key and ruling, stamped on every log line
        # called with (class, handle) before an object is read, written or merged, and with (class, None) when a
        # whole class may change: the applier writes what it holds for that object first
        self.touch = None
        self._last_login = 0.0
        self._write_begun = False  # whether the log already says that a write to the tree may have begun

    # -- plumbing ---------------------------------------------------------

    def _stamp(self, entry: dict) -> dict:
        return {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "dry_run": self.dry_run, **entry}

    def _write(self, entry: dict) -> None:
        self._log.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self._log.flush()
        # A successful read has no recovery obligation. Sync the preimage before every PUT
        # and persist writes and their outcomes without waiting for a disk flush on every GET.
        if entry.get("method") != "GET" and not entry.get("dry_run"):
            os.fsync(self._log.fileno())
        if not self._log_durable:
            self._fsync_dir(os.path.dirname(os.path.abspath(self._log_path)))
            self._log_durable = True

    @staticmethod
    def _fsync_dir(path: str) -> None:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def _ensure_log_parent(self) -> None:
        # Persist every directory entry in a newly made path, not just the file contents.
        parent = os.path.dirname(os.path.abspath(self._log_path))
        chain = []
        while not os.path.exists(parent):
            chain.append(parent)
            parent = os.path.dirname(parent)
        for directory in reversed(chain):
            os.makedirs(directory, mode=0o700, exist_ok=True)
        chain.append(parent)
        for directory in chain:  # child first, through the existing root anchor
            self._fsync_dir(directory)

    def log(self, **entry):
        if not self._log_path:
            return
        entry = self._stamp({**self.context, **entry})
        if self._log is None:
            self._pending_log.append(entry)
            self._open_log()
        else:
            self._write(entry)

    def _open_log(self) -> None:
        """Once the run is in: open the log with its `start` line, then the lines held back until now."""
        if not self._log_path or self._log is not None or not self._log_ready:
            return
        self._ensure_log_parent()
        fd = os.open(self._log_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        self._log = os.fdopen(fd, "w", encoding="utf-8")
        self._write(self._stamp({"event": "start", **self.run_info, "tree": self.tree}))
        for entry in self._pending_log:
            self._write(entry)
        self._pending_log = []

    def end_log(self, **end) -> None:
        """The `end` line, then close. Nothing if the run never got in."""
        self._open_log()
        if self._log is None:
            return
        self._write(self._stamp({"event": "end", **end}))
        self._log.close()
        self._log = None

    def _send(self, method: str, url: str, **kw):
        """One HTTP request. A GET follows redirects: requests takes the token off when the host changes. A login or a
        write follows a 307 or 308 on its own server only (`_same_server`), because its body holds the password or
        the tree's data, and every other redirect is refused with nothing sent on."""
        if method == "GET":
            return self.session.request(method, url, **kw)
        for _ in range(REDIRECTS + 1):
            r = self.session.request(method, url, allow_redirects=False, **kw)
            if r.status_code not in (301, 302, 303, 307, 308):
                return r
            target = urllib.parse.urljoin(url, r.headers.get("Location") or "")
            if r.status_code not in (307, 308) or not _same_server(url, target):
                break
            url = target
            kw.pop("params", None)  # the Location is the whole address, its query included
        where = "/".join(target.split("/")[:3])
        self.log(method=method, path=urllib.parse.urlsplit(url).path, status=r.status_code, error="redirect refused")
        raise ApiError(f"the server answered {method} with a redirect to {where} (HTTP {r.status_code}); a login or a "
                       "write is not sent on, so this one did nothing: set GWT_URL to the server's final address",
                       r.status_code)

    @staticmethod
    def _is_lock(path: str, body: Any = None) -> bool:
        """Whether a request is about the tree lock's own note, which is no part of the tree's data."""
        from .lock import LOCK_HANDLE
        return LOCK_HANDLE in path or (path == "/objects/" and isinstance(body, list)
                                       and any(o.get("handle") == LOCK_HANDLE for o in body))

    def _write_begins(self, path: str, body: Any = None) -> None:
        """Say in the log, before the first write to the tree is sent, that the tree may no longer be what the snapshot
        holds: true from here on whatever happens to the answer, or to this process."""
        if not self._write_begun and path != "/backups/" and not self._is_lock(path, body):
            self.log(event="write-begins", path=path)
            self._write_begun = True

    def _no_retry(self, path: str, why: str, **what) -> None:
        """Say in the log that this write must not be tried again without a person looking at the object. gwt-run reads
        it from there, so it also holds when the run is killed before it reports."""
        if not self._is_lock(path):  # the lock has its own rules
            self.log(event="no-retry", path=path, why=why, **what)

    def login(self):
        # the server rate-limits logins (429): space them out and wait when told to
        for attempt in range(1, 7):
            wait = 1.1 - (time.monotonic() - self._last_login)
            if wait > 0:
                time.sleep(wait)
            self._last_login = time.monotonic()
            # the sync endpoint answers no refresh token: a 401 later on exchanges the token again
            if self._sync_token:
                path, body = "/token/sync/", {"token": self._sync_token}
            else:
                path, body = "/token/", {"username": self.username, "password": self._password}
            try:
                r = self._send("POST", self.base + path, json=body, headers={"User-Agent": USER_AGENT}, timeout=60)
            except (requests.ConnectionError, requests.Timeout) as exc:
                self.log(method="POST", path=path, status=None, error=type(exc).__name__)
                raise Retryable(f"login: {type(exc).__name__}") from exc
            self.log(method="POST", path=path, status=r.status_code)
            if r.status_code != 429:
                break
            time.sleep(_retry_after(r.headers.get("Retry-After"), 5 * attempt))
        if r.status_code != 200:
            raise ApiError(f"login failed: HTTP {r.status_code}", r.status_code)
        self.token = r.json()["access_token"]
        self.tree = jwt_claims(self.token).get("tree")
        if self.expected_tree and self.tree != self.expected_tree:
            msg = f"login landed in tree {self.tree!r}, expected {self.expected_tree!r}"
            # a refusal worth keeping: the log (under the expected tree) holds the start, this line and the end
            self._log_ready = True
            self.log(event="refused", reason="tree", problems=[msg])
            raise ApiError(msg)
        self._log_ready = True
        self._open_log()

    def use_snapshot(self, data: dict, *, offline: bool = False) -> None:
        self.snapshot = {cls: {o["handle"]: o for o in rows} for cls, rows in data["objects"].items()}
        self.offline = offline
        if offline:
            self.tree = data.get("tree")
            self._log_ready = True
            self._open_log()

    def _snapped(self, cls: str, handle: str) -> bool:
        return self.snapshot is not None and cls not in self.unsnapped and (cls, handle) not in self.stale

    def _request(self, method: str, path: str, *, write: bool = False, record: dict | None = None, **kw):
        if self.offline:
            raise ApiError(f"{method} {path}: a dry run on a snapshot does not reach the server")
        if self.token is None:
            self.login()
        if method != "GET":
            self._write_begins(path, kw.get("json"))
        for attempt in (1, 2):
            headers = dict(kw.pop("headers", {}) or {})
            headers["Authorization"] = f"Bearer {self.token}"
            headers["User-Agent"] = USER_AGENT
            try:
                r = self._send(method, self.base + path, headers=headers, timeout=120, **kw)
            except (requests.ConnectionError, requests.Timeout) as exc:
                # the write may or may not have happened: the op starts over from fresh reads. The body goes in the
                # log line, so a revert can tell whether the server holds it.
                entry = {"method": method, "path": path, "status": None, "error": f"{type(exc).__name__}: {exc}"[:500],
                         **({"object": record} if record is not None else {})}
                if write and "json" in kw:
                    entry["body"] = kw["json"]
                self.log(**entry)
                if write:
                    self.unknown_write.append(f"{method} {path}")
                raise Retryable(f"{method} {path}: {type(exc).__name__}") from exc
            kw["headers"] = {k: v for k, v in headers.items() if k != "Authorization"}
            if r.status_code == 401 and attempt == 1:
                self.login()
                continue
            break
        busy = r.status_code >= 500 or "database is locked" in r.text[:2000].lower()
        entry = {"method": method, "path": path, "status": r.status_code, **({"object": record} if record is not None else {})}
        if write and "json" in kw:
            entry["body"] = kw["json"]
            if method == "POST" and path == "/objects/" and r.status_code == 201:
                entry["gramps_id"] = _new_gramps_id(r, kw["json"])
        if method != "GET":
            entry["busy"] = busy  # the next try goes by this: `error` may be cut before the words that say so
        if r.status_code >= 400:
            entry["error"] = r.text[:500]
        self.log(**entry)
        if busy:
            if write:
                self.unknown_write.append(f"{method} {path}")
            raise Retryable(f"{method} {path}: HTTP {r.status_code}", r.status_code)
        return r

    # -- reads ------------------------------------------------------------

    def _touched(self, cls: str | None, handle: str | None) -> None:
        if self.touch is not None:
            self.touch(cls, handle)

    def get(self, cls: str, handle: str) -> dict | None:
        """The object, or None. `_read` keeps what the server sent, for the check in `update`."""
        self._touched(cls, handle)
        if (cls, handle) in self.deleted:
            return None
        if (cls, handle) in self.pending:
            return copy.deepcopy(self.pending[(cls, handle)])
        self.reads.add((cls, handle))
        if self._snapped(cls, handle):
            obj = self.snapshot.get(cls, {}).get(handle)
            if obj is None:
                return None
            obj = copy.deepcopy(obj)
            obj["_read"] = json.dumps(obj, sort_keys=True)  # full preimage, including same-second edits
            obj["_snap"] = obj.get("change")  # what `update` compares with the server
            return obj
        return self.get_live(cls, handle)

    def get_live(self, cls: str, handle: str, *, backlinks: bool = False) -> dict | None:
        """The object as the server has it now. With `backlinks`, also what points at it ({class: [handles]})."""
        self._touched(cls, handle)
        if backlinks:
            r = self._request("GET", f"/{NAMESPACE[cls]}/{handle}", params={"backlinks": "true"})
        else:
            r = self._request("GET", f"/{NAMESPACE[cls]}/{handle}")
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise ApiError(f"GET {cls} {handle}: HTTP {r.status_code}", r.status_code)
        if not backlinks:  # with any query parameter the ETag is not the object's hash, and PUT would refuse it
            self._etags[(cls, handle)] = _if_match(r.headers.get("ETag"))
        obj = r.json()
        obj["_read"] = json.dumps(r.json(), sort_keys=True)
        return obj

    def _index(self, cls: str) -> dict[str, str]:
        """Gramps ID -> handle for a whole class, from one read the first time it is needed."""
        if cls not in self._ids:
            if self.snapshot is not None:
                rows = list(self.snapshot.get(cls, {}).values())
            else:
                r = self._request("GET", f"/{NAMESPACE[cls]}/", params={"keys": "handle,gramps_id"})
                if r.status_code != 200:
                    raise ApiError(f"GET {cls} list: HTTP {r.status_code}", r.status_code)
                rows = r.json()
            self._ids[cls] = {row["gramps_id"]: row["handle"] for row in rows if row.get("gramps_id")}
            self._handles[cls] = {row["handle"] for row in rows}
            for (c, h), obj in self.written.items():
                if c == cls:
                    self._remember(cls, h, obj)
        return self._ids[cls]

    def _remember(self, cls: str, handle: str, obj: dict) -> None:
        if cls in self._ids:
            self._handles[cls].add(handle)
            if obj.get("gramps_id"):
                self._ids[cls][obj["gramps_id"]] = handle

    def handle_for_gramps_id(self, cls: str, gramps_id: str) -> str | None:
        planned = self.pending.with_id(cls, gramps_id)
        if planned is not None:
            return planned
        handle = self._index(cls).get(gramps_id)
        self.named[(cls, gramps_id)] = handle
        if handle is None or (cls, handle) in self.deleted:
            return None
        if (cls, handle) in self.unsure and not self.exists(cls, handle):  # merged away by a lost request
            return None
        return handle

    def exists(self, cls: str, handle: str) -> bool:
        """Whether the object is there, without reading it."""
        if (cls, handle) in self.pending:
            return True
        if (cls, handle) in self.deleted:
            return False
        self.reads.add((cls, handle))
        if (cls, handle) in self.unsure:
            return self.get(cls, handle) is not None
        self._index(cls)
        return handle in self._handles[cls]

    def get_many(self, cls: str, handles: list[str]) -> list[dict]:
        for h in handles:
            self._touched(cls, h)
        handles = [h for h in handles if (cls, h) not in self.deleted]
        out = [copy.deepcopy(self.pending[(cls, h)]) for h in handles if (cls, h) in self.pending]
        rest = [h for h in handles if (cls, h) not in self.pending]
        self.reads |= {(cls, h) for h in rest}
        if self.snapshot is not None:
            out += [copy.deepcopy(self.snapshot.get(cls, {})[h]) for h in rest
                    if self._snapped(cls, h) and h in self.snapshot.get(cls, {})]
            rest = [h for h in rest if not self._snapped(cls, h)]
        if rest:
            r = self._request(
                "GET", f"/{NAMESPACE[cls]}/", params={"handles": ",".join(rest)}
            )
            if r.status_code != 200:
                raise ApiError(f"GET {cls} list: HTTP {r.status_code}", r.status_code)
            out += r.json()
        return out

    def live_reader(self) -> Client:
        """Share the signed-in session, but no snapshot, planned changes or cached lists with a verification."""
        reader = Client(self.base, self.username, self._password, tree=self.tree, token=self._sync_token,
                        dry_run=True, session=self.session)
        reader.token, reader.tree = self.token, self.tree
        reader.log = lambda **entry: self.log(dry_run=True, **reader.context, **entry)
        return reader

    def _read_list(self, cls: str, keys: list[str]) -> list[dict]:
        """One class's list with only `keys`: from the snapshot when there is one, else from the server."""
        if self.snapshot is not None and cls not in self.unsnapped:
            return [{k: o.get(k) for k in ["handle", *keys]} for o in self.snapshot.get(cls, {}).values()]
        r = self._request("GET", f"/{NAMESPACE[cls]}/", params={"keys": ",".join(["handle", *keys])})
        if r.status_code != 200:
            raise ApiError(f"GET {cls} list: HTTP {r.status_code}", r.status_code)
        return r.json()

    def _with_my_writes(self, cls: str, keys: list[str], listed: list[dict]) -> list[dict]:
        mine = {h: obj for (c, h), obj in {**self.written, **self.pending}.items() if c == cls and (c, h) not in self.deleted}
        rows = [row for row in listed if row["handle"] not in mine and (cls, row["handle"]) not in self.deleted]
        return rows + [{k: obj.get(k) for k in ["handle", *keys]} for h, obj in mine.items()]

    def _listed(self, cls: str, keys: list[str]) -> list[dict]:
        """Every object of a class with only `keys`, as the first read of the run gave it."""
        cache = (cls, tuple(keys))
        self.listed.add(cls)
        if "person_ref_list" in keys:
            self._touched(cls, None)
        if cache not in self._lists:
            self._lists[cache] = self._read_list(cls, keys)
        return self._lists[cache]

    def list_all(self, cls: str, keys: list[str]) -> list[dict]:
        """Every object of a class with only `keys`, read once per run, with this run's writes on top."""
        rows = self._with_my_writes(cls, keys, self._listed(cls, keys))
        if cls == "Citation" and "source_handle" in keys and self.repointed:
            rows = [{**row, "source_handle": self._merged_source(row.get("source_handle"))} for row in rows]
        return rows

    def citations_on_page(self, source: str, page: str, keys: list[str]) -> list[dict]:
        """The rows of `list_all("Citation", keys)` that cite one page of one source, in the same order. Found in an
        index: a list with a thousand add_citation ops would otherwise walk every citation of the tree each time."""
        listed = self._listed("Citation", keys)
        if self._cited is None or self._cited[0] is not listed:
            by_source: dict[str | None, list] = {}
            for n, row in enumerate(listed):
                by_source.setdefault(row.get("source_handle"), []).append((n, row))
            self._cited = (listed, by_source, {})
        _, by_source, by_page = self._cited
        found: list[tuple[tuple[int, int], dict]] = []  # (place in `list_all`, row)
        # the source itself, and each one this run merged into it: those citations still name the loser
        for src in [s for s in dict.fromkeys([source, *self.repointed]) if self._merged_source(s) == source]:
            if src not in by_page:
                by_page[src] = {}
                for n, row in by_source.get(src, ()):
                    by_page[src].setdefault(_page(row), []).append((n, row))
            for n, row in by_page[src].get(page, ()):
                key = ("Citation", row["handle"])
                if key not in self.written and key not in self.pending and key not in self.deleted:
                    found.append(((0, n), row))
            for objs in (self.written, self.pending):
                for key in objs.on_page(src, page):
                    if key in self.deleted or (objs is self.written and key in self.pending):
                        continue
                    place = (1, self.written.place(key)) if key in self.written else (2, objs.place(key))
                    found.append((place, {k: objs[key].get(k) for k in ["handle", *keys]}))
        rows = [row for _, row in sorted(found, key=lambda f: f[0])]
        return [{**row, "source_handle": source} for row in rows] if self.repointed else rows

    def _merged_source(self, handle: str | None) -> str | None:
        """The source a citation cites once this run's source merges are done, chained merges included. A dry run
        merges nothing on the server, and a list read before a real merge still holds the old handles."""
        seen = set()
        while handle in self.repointed and handle not in seen:
            seen.add(handle)
            handle = self.repointed[handle]
        return handle

    # -- writes -----------------------------------------------------------

    def create(self, obj: dict) -> None:
        """POST /api/objects/ with one new object (always a deterministic handle)."""
        cls = obj["_class"]
        if self.dry_run:
            self.pending[(cls, obj["handle"])] = copy.deepcopy(obj)
            self.log(method="POST", path="/objects/", body=[obj], planned=True)
            return
        self.unsure.add((cls, obj["handle"]))
        self.created.setdefault((cls, obj["handle"]), None)
        self._wrote(cls, obj)  # before the request: if its answer is lost, the retry reads the server
        r = self._request("POST", "/objects/", write=True, json=[obj])
        if r.status_code != 201:
            if not (r.status_code >= 500 or "database is locked" in r.text[:2000].lower()):
                self.created.pop((cls, obj["handle"]), None)
            raise ApiError(f"create {cls}: HTTP {r.status_code} {r.text[:300]}", r.status_code)
        self.unsure.discard((cls, obj["handle"]))
        self.created[(cls, obj["handle"])] = _new_gramps_id(r, [obj])
        self.written[(cls, obj["handle"])] = copy.deepcopy(obj)
        self._remember(cls, obj["handle"], obj)

    def _wrote(self, cls: str, obj: dict) -> None:
        """Objects this write changed on the server are read from it from now on, not from the snapshot."""
        self.stale.add((cls, obj["handle"]))
        if cls == "Family":  # the server keeps the members' family lists in step
            members = [obj.get("father_handle"), obj.get("mother_handle")]
            members += [r.get("ref") for r in obj.get("child_ref_list") or []]
            self.stale |= {("Person", h) for h in members if h}

    def _readback(self, cls: str, handle: str, body: dict, path: str) -> dict | None:
        """The object as the server has it after the PUT, re-read until it matches the intended body
        or the waits run out; the last state read when it never does. A first read right after the
        PUT can still serve the pre-write state, so one stale read is not yet a mismatch."""
        wanted = self._update_state(body)
        after = None
        for wait in (0.0,) + tuple(self.readback_waits):
            if wait:
                time.sleep(wait)
            try:
                after = self.get_live(cls, handle)
            except ApiError as exc:
                self.log(event="update-readback", path=path, state="unknown-unreadable")
                self._no_retry(path, "the write went through and could not be read back")
                raise ApiError("PUT succeeded but readback unavailable; inspect before retry") from exc
            if after is not None and self._update_state(after) == wanted:
                return after
        return after

    @staticmethod
    def _update_state(obj: dict) -> dict:
        """Canonical semantic object for readback; Gramps class tags are transport metadata."""
        def clean(value):
            if isinstance(value, dict):
                row = {k: clean(v) for k, v in value.items() if k != "_class"}
                if "dateval" in row:
                    row = _canonical_date(row)
                if isinstance(row.get("date"), dict) and "dateval" in row["date"]:
                    row.pop("year", None)  # derived from the date, like sortval
                for role in ("father_handle", "mother_handle"):
                    if row.get(role) == "":
                        row[role] = None
                return row
            if isinstance(value, list):
                return [clean(v) for v in value]
            return value
        return Client._with_ref_defaults(clean({k: v for k, v in obj.items()
                                                if k not in ("change", "_read", "_snap", "extended", "profile", "backlinks")}))

    @staticmethod
    def tried_state(cls: str, obj: dict) -> dict:
        """`_update_state` without a person's family lists: the server changes those with every family write, and an
        update takes them from its own fresh read."""
        return {k: v for k, v in Client._update_state(obj).items()
                if cls != "Person" or k not in ("family_list", "parent_family_list")}

    def _op_keys(self) -> frozenset:
        return frozenset(self.context.get("keys") or [self.context.get("key")])

    def settle(self, *keys: str) -> None:
        """These ops are about to end as done or skipped, which says only that their own fields are as asked: look at
        each whole object they left in doubt, so an edit of another field is not taken for theirs."""
        for cls, handle in sorted({k for kept in (self.tried, self.doomed) for k, (_, theirs) in kept.items()
                                   if theirs & set(keys)}):
            self.settle_object(cls, handle)

    def settle_object(self, cls: str, handle: str) -> None:
        """Read an object that an unanswered write or delete left in doubt. As it was, as the list wrote it, or gone: no
        longer in doubt. Anything else is someone's change, and a conflict."""
        key, path = (cls, handle), f"/{NAMESPACE[cls]}/{handle}"
        ours = self._ours(key)
        if not ours:
            return
        live = self.get_live(cls, handle)
        state = None if live is None else self.tried_state(cls, live)
        if live is not None and state not in ours:
            self._edited(key, path)
            raise Stale(f"{cls} {live.get('gramps_id') or handle}: someone changed it after an earlier try to write or "
                        "delete it; their change was kept, look at it before you run the list again", 412)
        self.log(event="settled", path=path, after=state)
        self.tried.pop(key, None)
        if live is None:
            self.doomed.pop(key, None)
        elif key in self.doomed:
            self.doomed[key] = ([state], self.doomed[key][1])

    def _ours(self, key: tuple[str, str]) -> list[dict]:
        """The states an object in doubt may be in when nobody else touched it."""
        return [state for kept in (self.tried, self.doomed) if key in kept for state in kept[key][0]]

    def _edited(self, key: tuple[str, str], path: str) -> None:
        self._no_retry(path, "someone changed the object after an earlier try to write or delete it")
        self.diverged.add(key)

    def _refused(self, key: tuple[str, str]) -> None:
        """The server refused the PUT just sent: what it held is on no object of ours, now or later."""
        if self.tried.pop(key, None) and key in self.doomed:
            self.doomed[key][0].pop()
        self.unconfirmed.pop(key, None)

    @staticmethod
    def _with_ref_defaults(obj: dict) -> dict:
        """Compare omitted reference fields with their empty defaults. Populated metadata,
        privacy changes and unknown fields must still cause a mismatch."""
        for key, defaults in REF_DEFAULTS.items():
            if isinstance(obj.get(key), list):
                obj[key] = [_canonical_ref({**defaults, **r}) if isinstance(r, dict) else r for r in obj[key]]
        for (key, inner), defaults in NESTED_DEFAULTS.items():
            for r in obj.get(key) or []:
                if isinstance(r, dict) and isinstance(r.get(inner), list):
                    r[inner] = [{**defaults, **x} if isinstance(x, dict) else x for x in r[inner]]
        return obj

    def _sends_if_match(self) -> bool:
        """Whether updates carry If-Match, from the server's version, read once per run. An older server refuses every
        ETag it gave (412), so it gets none, and neither does one that does not say its version."""
        if self._conditional is None:
            r = self._request("GET", "/metadata/")
            try:
                found = r.json()["gramps_webapi"]["version"] if r.status_code == 200 else None
            except (ValueError, KeyError, TypeError):
                found = None
            self._conditional = _etag_is_object_hash(found)
            self.log(event="if-match", api_version=found, sent=self._conditional)
        return self._conditional

    def update(self, obj: dict, *, require_strong_etag: bool = False) -> None:
        """Recheck, persist preimage, PUT with If-Match, read back.

        The recheck is a plain GET. From Gramps Web API 3.26.0 (Gramps Web 26.11.3)
        its ETag is the hash of the stored object, and the PUT sends it back as
        If-Match: a write that landed in between answers 412, which raises Stale and
        is never retried. A compressed response adds ':gzip' or ':br' to the ETag;
        PUT accepts that only from 3.27.1, so it is removed for every version.
        Before 3.26.0 a GET ETag never matches, so no If-Match is sent, and a
        concurrent writer can race the read/PUT window there. The server compares the
        hash just before its own transaction, so a very small window stays everywhere.
        Snapshot change checks, semantic rechecks, durable preimages and readback
        apply on every version.
        Normal CLI writes always supply a private durable log; direct library
        callers must supply log_path for persistent preimages. No credentials
        are added to these records.
        """
        cls = obj["_class"]
        self._touched(cls, obj["handle"])
        body = {k: v for k, v in obj.items() if k not in ("_read", "_snap", "extended", "profile", "backlinks")}
        path = f"/{NAMESPACE[cls]}/{obj['handle']}"
        if self.dry_run:
            self.pending[(cls, obj["handle"])] = copy.deepcopy(body)
            self.log(method="PUT", path=path, body=body, planned=True)
            return
        conditional = self._sends_if_match()  # before the read, so nothing comes between the read and the PUT
        fresh = self.get_live(cls, obj["handle"])
        if fresh is None:
            self._no_retry(path, "the object was deleted before the write")
            raise Stale(f"{cls} {obj['handle']} disappeared before update")
        if "_snap" in obj and fresh.get("change") != obj["_snap"]:
            self._no_retry(path, "the object changed since the snapshot")
            raise Stale(f"{cls} {obj.get('gramps_id') or obj['handle']} changed since the snapshot; take a new one")
        key = (cls, obj["handle"])
        ours = self._ours(key)
        if ours and self.tried_state(cls, fresh) not in ours:
            self._edited(key, path)
            raise ApiError(f"update {cls} {obj.get('gramps_id') or obj['handle']}: someone changed it after an earlier try "
                           "to write or delete it; their change was kept, look at it before you run the list again")
        if "_read" in obj and self._update_state(fresh) != self._update_state(json.loads(obj["_read"])):
            raise Retryable(f"update {cls} {obj['handle']}: changed since read")
        etag = self._etags.get((cls, obj["handle"])) if conditional else None
        if require_strong_etag and not (etag or "").startswith('"'):
            raise NoStrongEtag(f"update {cls} {obj['handle']}: server gave no strong ETag for a conditional write")
        before = {k: v for k, v in fresh.items() if k != "_read"}
        self._write_begins(path)
        self.log(event="update-preimage", path=path, before=before, intended=body,
                 before_sha256=hashlib.sha256(json.dumps(before, sort_keys=True).encode()).hexdigest())
        if cls == "Family":
            self._wrote(cls, before)  # the server also edits the lists of members who left
        self._wrote(cls, body)
        self.unconfirmed[(cls, obj["handle"])] = copy.deepcopy(body)  # until a read shows what happened
        if not self._is_lock(path):
            self.tried[key] = ([self.tried_state(cls, before), self.tried_state(cls, body)], self._op_keys())
            if key in self.doomed:  # an op ahead of the delete writes the object again: that is no one else's change
                self.doomed[key][0].append(self.tried_state(cls, body))
        try:
            r = self._request("PUT", path, write=True, json=body, headers={"If-Match": etag} if etag else {})
        except Retryable as exc:
            # Reconcile once before the caller can retry an operation. Never resend here.
            try:
                now = self.get_live(cls, obj["handle"])
            except ApiError as read_exc:
                self.log(event="update-reconciliation", path=path, state="unknown-unreadable")
                self._no_retry(path, "the write has no answer and the object could not be read after it")
                self.diverged.add((cls, obj["handle"]))
                raise ApiError("update result unknown and readback unavailable; inspect before retry") from read_exc
            if now is not None and self._update_state(now) == self._update_state(body):
                self.log(event="update-reconciliation", path=path, state="landed", after=now)
                # Retain the established op-level answer_lost reporting and idempotence path.
                raise exc
            if now is not None and self._update_state(now) == self._update_state(before):
                self.log(event="update-reconciliation", path=path, state="unchanged", after=now)
                self.unconfirmed.pop((cls, obj["handle"]), None)
                raise exc
            self.log(event="update-reconciliation", path=path, state="diverged", after=now)
            self._no_retry(path, "the write has no answer and the object holds someone else's change")
            self.diverged.add((cls, obj["handle"]))  # neither state: another writer may have changed it
            raise ApiError("update result differs from both preimage and intended object; no automatic retry") from exc
        except ApiError:  # a refused redirect or login: this write is in no doubt
            self.log(event="update-refused", path=path)  # the request has no line of its own that says so
            self._refused(key)
            raise
        if r.status_code != 200:
            self._refused(key)
            if etag and r.status_code == 412:
                self.diverged.add((cls, obj["handle"]))  # 412: stop --until-done
                self._no_retry(path, "someone else changed the object between the read and the write")
                raise Stale(f"update {cls} {obj.get('gramps_id') or obj['handle']}: someone else changed it between the "
                            "read and the write (HTTP 412); their change was kept and this one was not written, "
                            "check the object and run the list again", 412)
            raise ApiError(f"update {cls}: HTTP {r.status_code} {r.text[:300]}", r.status_code)
        after = self._readback(cls, obj["handle"], body, path)
        if after is None or self._update_state(after) != self._update_state(body):
            self.log(event="update-readback", path=path, state="mismatch", after=after)
            if after is None or self._update_state(after) != self._update_state(before):  # not just a slow read
                self._no_retry(path, "the write went through and the object reads back as something else")
            raise ApiError("PUT succeeded but readback differs from intended object; no automatic retry")
        self.log(event="update-readback", path=path, state="verified", after=after)
        self.tried.pop(key, None)
        if key in self.doomed:
            self.doomed[key] = ([self.tried_state(cls, body)], self.doomed[key][1])
        self.unconfirmed.pop((cls, obj["handle"]), None)
        self.written[(cls, obj["handle"])] = copy.deepcopy(body)

    def delete(self, cls: str, handle: str, record: dict | None = None) -> None:
        """DELETE one object: the lock note, and what `remove` deletes. `record` (the whole object) goes in the log
        line, so --revert can make it again."""
        if self.dry_run:
            raise ApiError("delete in a dry run")
        path = f"/{NAMESPACE[cls]}/{handle}"
        if record is not None:
            self.log(event="delete-preimage", path=path, object=record)  # for the next try, if this run is killed now
        r = self._request("DELETE", path, write=True, record=record)
        if r.status_code not in (200, 404):
            raise ApiError(f"delete {cls} {handle}: HTTP {r.status_code} {r.text[:300]}", r.status_code)
        self.written.pop((cls, handle), None)
        self._handles.get(cls, set()).discard(handle)

    def remove(self, cls: str, handle: str, record: dict | None = None) -> None:
        """DELETE an object an op has emptied of references. A dry run only marks it as gone."""
        self.deleted.add((cls, handle))
        if self.dry_run:
            self.log(method="DELETE", path=f"/{NAMESPACE[cls]}/{handle}", planned=True)
            return
        try:
            self.delete(cls, handle, record)
        except Retryable:
            # like a lost merge: the object may still be there, so the retry asks the server
            self.deleted.discard((cls, handle))
            self.stale.add((cls, handle))  # not in the snapshot
            if (cls, handle) in self.checked:  # what the first try meant to delete, and no later state of it
                self.doomed.setdefault((cls, handle), ([self.checked[(cls, handle)]], self._op_keys()))
            self.unsure.add((cls, handle))
            raise
        except ApiError:
            self.deleted.discard((cls, handle))
            raise
        self.unsure.discard((cls, handle))

    def merge(self, cls: str, winner: str, loser: str, body: dict | None = None) -> None:
        """Gramps' own merge: every reference to the loser moves to the winner, then the loser is deleted.

        A dry run only marks the loser as gone; the op shows what would move.
        """
        self._touched(None, None)  # a merge rewrites whatever pointed at the loser
        for handle in (winner, loser):  # while they can still be told from what the merge makes of them
            self.settle_object(cls, handle)
        path = f"/{NAMESPACE[cls]}/{winner}/merge/{loser}"
        self.deleted.add((cls, loser))
        self.merges.append((cls, winner, loser))
        if self.dry_run:
            self._remember_merge(cls, winner, loser)
            self.log(method="POST", path=path, body=body or {}, planned=True)
            return
        # a merge rewrites people, families and notes that pointed at the loser: stop trusting the snapshot for them;
        # a place, source or citation can be pointed at from any class
        self.unsnapped |= {"Person", "Family", "Note"} if cls in ("Person", "Family", "Event") else set(NAMESPACE)
        if cls == "Place":
            self._lists = {k: v for k, v in self._lists.items() if k[0] not in ("Place", "Event")}
        self.stale |= {(cls, winner), (cls, loser)}
        try:
            r = self._request("POST", path, write=True, json=body or {})
        except Retryable:
            # no answer, or a busy one: the merge may have happened; the retry asks the server
            self.deleted.discard((cls, loser))
            self.unsure.add((cls, loser))
            self.unanswered_merges[(cls, loser)] = winner
            raise
        except ApiError:  # a refused redirect or login: nothing was merged
            self.deleted.discard((cls, loser))
            raise
        if r.status_code != 200:
            self.deleted.discard((cls, loser))
            raise ApiError(f"merge {cls} {loser} into {winner}: HTTP {r.status_code} {r.text[:300]}", r.status_code)
        self._merge_recorded(cls, winner, loser)

    def _merge_recorded(self, cls: str, winner: str, loser: str) -> None:
        self._remember_merge(cls, winner, loser)
        self.unsure.discard((cls, loser))
        self.unanswered_merges.pop((cls, loser), None)
        if self._ids.get(cls):
            self._handles[cls].discard(loser)

    def merge_landed(self, cls: str, winner: str) -> None:
        """The retry found a merge into `winner` done whose answer was lost: record it as an answered merge is
        recorded, so lists read before it (citations of a merged source) follow it to the winner."""
        for (c, loser), w in list(self.unanswered_merges.items()):
            if c == cls and w == winner and not self.exists(cls, loser):
                self.deleted.add((cls, loser))
                self._merge_recorded(cls, winner, loser)

    def _remember_merge(self, cls: str, winner: str, loser: str) -> None:
        if cls in ("Source", "Person"):
            self.repointed[loser] = winner

    def upload_missing_file(self, handle: str, data: bytes, mime: str) -> str:
        """Store the file of a media object created by `create`. Returns what happened."""
        if self.dry_run:
            self.log(method="PUT", path=f"/media/{handle}/file?uploadmissing=1", planned=True)
            return "would upload"
        r = self._request(
            "PUT",
            f"/media/{handle}/file",
            params={"uploadmissing": "true"},
            data=data,
            headers={"Content-Type": mime},
        )
        if r.status_code == 200:
            self.verify_file(handle, data)
            return "uploaded"
        if r.status_code == 409:
            return "file already on server"
        raise ApiError(f"upload {handle}: HTTP {r.status_code} {r.text[:300]}", r.status_code)

    def verify_file(self, handle: str, data: bytes) -> None:
        """Read the stored file back and compare it with what was sent: the byte count first, then the MD5.
        A short or different file stays a media object the web UI cannot open, so it stops the op."""
        r = self._request("GET", f"/media/{handle}/file")
        if r.status_code != 200:
            raise ApiError(f"upload {handle}: the file was sent but reading it back gave HTTP {r.status_code}",
                           r.status_code)
        if len(r.content) != len(data):
            raise ApiError(f"upload {handle}: the server holds {len(r.content)} bytes, the file has {len(data)}")
        if hashlib.md5(r.content).hexdigest() != hashlib.md5(data).hexdigest():
            raise ApiError(f"upload {handle}: the server holds a file of the same size but another MD5")

    def replace_file(self, handle: str, data: bytes, mime: str, expect: str) -> str:
        """Replace the file of a media object (PUT /media/<handle>/file). If-Match carries the MD5 the object must
        still have, so the server refuses a file someone replaced since (412). The server stores the new file under
        its own name and updates checksum, path and MIME type."""
        if self.dry_run:
            self.log(method="PUT", path=f"/media/{handle}/file", planned=True)
            return "would replace"
        self.stale.add(("Media", handle))
        r = self._request("PUT", f"/media/{handle}/file", write=True, data=data,
                          headers={"Content-Type": mime, "If-Match": expect})
        if r.status_code == 200:
            return "replaced"
        if r.status_code == 409:
            return "file already on server"
        if r.status_code == 412:
            raise ApiError(f"replace the file of Media {handle}: it no longer has MD5 {expect}", 412)
        raise ApiError(f"replace the file of Media {handle}: HTTP {r.status_code} {r.text[:300]}", r.status_code)
