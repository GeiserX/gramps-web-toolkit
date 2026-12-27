"""Read-only Gramps Web client: one login, then every object type page by page."""

from __future__ import annotations

import base64
import http.client
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import timezone
from email.utils import parsedate_to_datetime

from . import version
from .tree import TYPES

# the Gramps Web maintainer asks every API client to say who it is
USER_AGENT = f"gramps-web-toolkit/{version()} (gwt-check; +https://github.com/GeiserX/gramps-web-toolkit)"


def family_members(family: dict | None) -> set[str]:
    """Handles of a family's father, mother and children."""
    if not family:
        return set()
    out = {family.get("father_handle"), family.get("mother_handle")}
    out |= {(c or {}).get("ref") for c in family.get("child_ref_list") or []}
    return {h for h in out if h}


class ApiError(RuntimeError):
    pass


# a timeout, a reset or an SSL read error on a loaded server; HTTPError is answered in _call first
NETWORK_ERRORS = (OSError, http.client.HTTPException)
TRIES = 6


def backoff(attempt: int) -> float:
    """5, 10, 20, 40, then 60 s at most between tries."""
    return min(60.0, 5.0 * 2 ** (attempt - 1))


def _retry_after(headers, default):
    """The wait a 429 asks for: seconds, or the date it names, never negative and never more than a day. Anything
    that is not one of those is no instruction, and the caller's own backoff stands."""
    value = next((v for k, v in headers.items() if k.lower() == "retry-after"), "")
    if not isinstance(value, str) or not value or len(value) > 128:
        return default
    value = value.strip()
    try:
        if value.isascii() and value.isdecimal():
            delay = int(value)
        else:
            when = parsedate_to_datetime(value)
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            delay = when.timestamp() - time.time()
    except (ValueError, TypeError, OverflowError, OSError):
        return default
    return min(86400, max(0, delay))


def _origin(request):
    """Scheme, host and port of a request, compared on the URLs: a proxy can change request.host."""
    parts = urllib.parse.urlsplit(request.full_url)
    port = parts.port
    if port is None:
        port = {"http": 80, "https": 443}.get(parts.scheme)
    return parts.scheme, parts.hostname, port


class _Redirect(urllib.request.HTTPRedirectHandler):
    """Follow a redirect without carrying the access token to another origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = super().redirect_request(req, fp, code, msg, headers, newurl)
        if target and _origin(req) != _origin(target):
            target.remove_header("Authorization")
        return target


_GUARD_INSTALLED = False


def _install_redirect_guard():
    """Make the module's own urlopen drop the token on a cross-origin redirect. Installed once, and only when no
    opener is passed in, so a caller (or a test) that replaces urllib.request.urlopen keeps working: the client
    still holds that function and never goes behind its back to a private opener."""
    global _GUARD_INSTALLED
    if not _GUARD_INSTALLED:
        urllib.request.install_opener(urllib.request.build_opener(_Redirect()))
        _GUARD_INSTALLED = True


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


def jwt_claims(token: str) -> dict:
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


class Client:
    """GET only. The password or token stays in this object and never reaches the output."""

    def __init__(self, url: str, username: str, password: str, *, tree: str | None = None,
                 token: str | None = None, opener=None, sleep=time.sleep):
        self.base = api_base(url)
        self.username = username
        self._password = password
        # a persistent Gramps Web access token of scope "sync": exchanged for a JWT instead of the password
        self._sync_token = token
        self.expected_tree = tree
        if opener is None:
            _install_redirect_guard()
        self.open = opener or urllib.request.urlopen
        self.sleep = sleep
        self.token: str | None = None
        self.tree: str | None = None
        self.requests = 0
        self._lock = threading.RLock()

    def _call(self, req):
        with self._lock:
            self.requests += 1
        try:
            with self.open(req, timeout=180) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers or {}), e.read()

    def login(self) -> None:
        # the sync endpoint answers no refresh token: a 401 in get() exchanges the token again
        if self._sync_token:
            path, body = "/token/sync/", {"token": self._sync_token}
        else:
            path, body = "/token/", {"username": self.username, "password": self._password}
        # the request and the response keep apart names: a retry after a 429 resends the same credentials
        payload = json.dumps(body).encode()
        req_headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
        for attempt in range(1, 8):
            req = urllib.request.Request(self.base + path, payload, req_headers)
            try:
                status, headers, data = self._call(req)
            except NETWORK_ERRORS as exc:
                if attempt >= TRIES:
                    raise ApiError(f"login failed: {type(exc).__name__}: {exc}") from exc
                self.sleep(backoff(attempt))
                continue
            if status != 429:
                break
            # logins are rate-limited: wait as told, never retry in a burst
            self.sleep(_retry_after(headers, 10 * attempt))
        if status != 200:
            raise ApiError(f"login failed: HTTP {status}")
        self.token = json.loads(data)["access_token"]
        self.tree = jwt_claims(self.token).get("tree")
        if self.expected_tree and self.tree != self.expected_tree:
            raise ApiError(f"login landed in tree {self.tree!r}, expected {self.expected_tree!r}")

    def get(self, path: str, params: dict, *, raw: bool = False, none_on=()) -> tuple[dict, object]:
        """(headers, the JSON body), or the bytes with `raw`. A status in `none_on` answers None, not tried again."""
        url = f"{self.base}{path}?{urllib.parse.urlencode(params)}" if params else self.base + path
        last = ""
        for attempt in range(1, TRIES + 1):
            with self._lock:
                if self.token is None:
                    self.login()
                token = self.token
            try:
                status, headers, data = self._call(
                    urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "User-Agent": USER_AGENT}))
            except NETWORK_ERRORS as exc:
                # one slow page must not end a whole-tree read: retry it like a 5xx
                last = f"{type(exc).__name__}: {exc}"
                if attempt < TRIES:
                    self.sleep(backoff(attempt))
                continue
            if status == 200:
                return headers, data if raw else json.loads(data)
            if status in none_on:
                return headers, None
            if status == 401:
                last = "HTTP 401"
                with self._lock:
                    if self.token == token:  # one relogin for every thread that saw the 401
                        self.token = None
                continue
            if status == 429 or status >= 500:
                last = f"HTTP {status}"
                if attempt < TRIES:
                    self.sleep(_retry_after(headers, backoff(attempt)))
                continue
            raise ApiError(f"GET {path}: HTTP {status}")
        raise ApiError(f"GET {path}: gave up after {TRIES} tries, last {last}")

    def _pages(self, pagesize: int, workers: int) -> dict[str, tuple[int, list]]:
        """{type: (the total the server says, its rows)}. First pages of all the types go out together, then
        every page still missing: a small tree is ten short requests, not ten in a row."""
        firsts: dict[str, tuple[int, list]] = {}
        with ThreadPoolExecutor(workers) as pool:
            first_page = lambda t: self.get(f"/{t}/", {"page": 1, "pagesize": pagesize})  # noqa: E731
            got = [first_page(TYPES[0])]  # alone, so a server that never answers stops here, not ten times over
            got += pool.map(first_page, TYPES[1:])
            for t, (headers, first) in zip(TYPES, got):
                total = int({k.lower(): v for k, v in headers.items()}.get("x-total-count", len(first)))
                firsts[t] = (total, list(first))
            todo = [(t, p) for t in TYPES for p in range(2, max(1, -(-firsts[t][0] // pagesize)) + 1)]
            for (t, _), (_, chunk) in zip(todo, pool.map(
                    lambda tp: self.get(f"/{tp[0]}/", {"page": tp[1], "pagesize": pagesize}), todo)):
                firsts[t][1].extend(chunk)
        return firsts

    def read_all(self, *, pagesize: int = 1000, workers: int = 4, progress=None) -> dict[str, dict[str, dict]]:
        """Every object of every type, by handle, page by page, without trusting the pages: a write during the
        read shifts them, so an object can come twice or not at all. `refresh` puts that right."""
        out: dict[str, dict[str, dict]] = {}
        for t, (_, rows) in self._pages(pagesize, workers).items():
            out[t] = {o["handle"]: o for o in rows}
            if progress:
                progress(t, len(out[t]))
        return out

    def refresh(self, objs: dict[str, dict[str, dict]], chunk: int = 100, *, since: int | None = None) -> int:
        """One list of change stamps per type (a single request, so one consistent view of that type), then a
        reread of every object whose stamp moved or that is missing, and out with the ones that are gone.

        Two kinds of write keep a stamp that says nothing moved. A stamp has 1 s resolution, so an object written
        again in the second an earlier read saw it keeps that stamp: with `since` (a Unix time), every object
        stamped at or after it is read again too. And writing a family edits its members' family lists, with
        nothing to prove their stamps move: so the father, mother and children of every family that moved or went
        away, before and after, are read again once the families are done.

        Returns how many objects changed, appeared or went away: 0 means the map now matches the tree."""
        moved = 0
        members: set[str] = set()
        for t in TYPES:
            _, rows = self.get(f"/{t}/", {"keys": "handle,change"})
            now = {r["handle"]: r.get("change") for r in rows}
            have = objs.setdefault(t, {})
            gone = [h for h in have if h not in now]
            stale = [h for h, c in now.items() if h not in have or have[h].get("change") != c
                     or (since is not None and (c or 0) >= since)]
            if t == "families":
                members |= {m for h in gone + stale for m in family_members(have.get(h))}
            for h in gone:
                del have[h]
            moved += len(gone) + self._reread(t, stale, have, chunk)
            if t == "families":
                members |= {m for h in stale for m in family_members(have.get(h))}
        people = objs.setdefault("people", {})
        return moved + self._reread("people", [h for h in members if h in people], people, chunk)

    def _reread(self, t: str, handles: list[str], have: dict[str, dict], chunk: int) -> int:
        """Read `handles` again into `have`; returns how many came back different, or not at all (gone since the
        stamp list: the next pass takes them out)."""
        changed = 0
        for i in range(0, len(handles), chunk):
            part = handles[i:i + chunk]
            _, fresh = self.get(f"/{t}/", {"handles": ",".join(part)})
            changed += len(part) - len(fresh)
            for o in fresh:
                changed += have.get(o["handle"]) != o
                have[o["handle"]] = o
        return changed

    def dump(self, *, pagesize: int = 1000, workers: int = 4, progress=None) -> dict:
        """Every object of every type. Raises if a type comes back short or with repeats."""
        out: dict[str, list] = {}
        for t, (total, rows) in self._pages(pagesize, workers).items():
            handles = {o["handle"] for o in rows}
            if len(rows) != total or len(handles) != total:
                # pages shift when the tree changes mid-dump; a short dump gives false orphans
                raise ApiError(f"{t}: server says {total}, got {len(rows)} rows, {len(handles)} distinct")
            out[t] = rows
            if progress:
                progress(t, total)
        return out
