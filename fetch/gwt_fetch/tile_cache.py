"""tile_cache: an info.json or a manifest kept on disk, asked for again only when it may have changed.

A session reads the same manifest and the same info.json for every view of a book: forty requests answering the same
bytes, and an archive that counts requests sees a reader asking the same question forty times. Each answer is kept
in a folder with the ETag the server gave it, so a later run asks with `If-None-Match` and takes a 304 for an answer,
or, while the copy is still fresh, asks nothing at all. A refusal is not an answer and is never kept: storing a 403
would hand it to the next run as if the archive had said it again.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from .net import ArchiveRefused

MAX_AGE = 1800  # seconds a copy is used without asking the server: a book's manifest does not change under a reader


class Cache:
    """A folder of answers, each with the ETag it came with and the time it arrived."""

    def __init__(self, folder, max_age: int = MAX_AGE, clock=time.time):
        if max_age < 0:
            raise ValueError(f"a cache age is 0 or above, not {max_age}")
        self.folder = Path(folder)
        self.max_age = max_age
        self.clock = clock

    def path(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.folder / digest[:2] / f"{digest}.json"

    def read(self, url: str) -> dict | None:
        """The copy of `url`, or None when there is none, it is unreadable, or it belongs to another address."""
        try:
            entry = json.loads(self.path(url).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(entry, dict) or entry.get("url") != url or not isinstance(entry.get("body"), str):
            return None
        return entry

    def write(self, url: str, body: str, etag: str = "") -> dict:
        """Keep an answer, with its ETag and the time it arrived, in one piece: a run that dies leaves no half file."""
        entry = {"url": url, "etag": etag, "fetched_at": self.clock(), "body": body}
        path = self.path(url)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        part.write_text(json.dumps(entry, sort_keys=True), encoding="utf-8")
        part.replace(path)
        return entry

    def fresh(self, entry: dict | None) -> bool:
        if entry is None:
            return False
        try:
            age = self.clock() - float(entry.get("fetched_at", 0))
        except (TypeError, ValueError):
            return False
        return 0 <= age < self.max_age

    def get(self, client, url: str, *, referer: str | None = None) -> str:
        """The body of `url`: the copy while it is fresh, else the answer to a request that carries its ETag."""
        entry = self.read(url)
        if self.fresh(entry):
            return entry["body"]
        headers = {}
        if entry and entry.get("etag"):
            headers["If-None-Match"] = entry["etag"]
        answer = client.get(url, headers=headers, referer=referer)
        status = answer.status_code
        if status == 304 and entry is not None:
            self.write(url, entry["body"], entry.get("etag", ""))  # the copy is good: only its age is renewed
            return entry["body"]
        if status in (403, 429):
            raise ArchiveRefused(f"HTTP {status} on {url}: a refusal is not an answer, and it is not kept",
                                 response=answer)
        answer.raise_for_status()
        body = answer.content.decode("utf-8")
        self.write(url, body, answer.headers.get("ETag", ""))
        return body

    def json(self, client, url: str, **kw) -> dict:
        """The copy of a manifest or an info.json, parsed: a document that does not parse is not kept."""
        body = self.get(client, url, **kw)
        return json.loads(body)
