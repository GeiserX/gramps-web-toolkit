"""The output folder: files written atomically, never overwritten, and one manifest.tsv row per file.

A run that dies leaves only `*.part` files behind, so any finished file on disk is complete. Every write has
its own `.part` file, and a file is published, and a row appended, under a lock on the folder, so two runs
in one folder never share a temporary file, write the header twice or replace each other's file.
Re-running the same command skips what is already there and adds a row for any finished file
the manifest is missing (the run died between the rename and the append). Such a row is added only after the
manifest is read again under that lock, so a file another run recorded meanwhile keeps its one row. A file this
store writes is new, so it always gets its own row, in the lock that put it in place: when a scan was deleted
and its name is downloaded again, the new row carries the new checksum and is the last one for that name,
which is the one every reader takes. A file that gwt-rawstore
moved to the bucket (a row in the folder's rawstore.tsv) counts as there, so it is not fetched again.
What is said here of two runs in one folder holds where the folder can be locked. Where it cannot (see
`Store._lock`) the store still works, for one run at a time.
"""
from __future__ import annotations

import contextlib
import csv
import glob
import hashlib
import os
import re
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path

try:
    import fcntl
except ImportError:  # no flock on this platform: one writer per folder, as before
    fcntl = None

RAWSTORE = "rawstore.tsv"  # gwt-rawstore's manifest: a row is a file uploaded and confirmed by the bucket
COLUMNS = ["file", "label", "image_url", "manifest_url", "sha256", "fetched_at"]
EXT = {
    "image/jpeg": ".jpg", "image/jp2": ".jp2", "image/png": ".png", "image/tiff": ".tif",
    "image/gif": ".gif", "image/webp": ".webp", "application/pdf": ".pdf", "text/plain": ".txt",
}


def slug(text: str, limit: int = 60) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    text = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return text[:limit].strip("-") or "x"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


class BadDownload(ValueError):
    """What arrived is not the file it was said to be: empty, or a web page under a binary type."""


def check_download(part: Path, ext: str, source: str) -> None:
    with open(part, "rb") as f:
        head = f.read(512)
    if not head:
        raise BadDownload(f"empty download (0 bytes) from {source}; nothing saved")
    if ext not in (".txt", ".bin") and head.lstrip()[:1] == b"<":
        raise BadDownload(f"{source} sent a web page, not a {ext[1:]} file; nothing saved")


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_WRITES: dict[Path, int] = {}  # resolved folder -> writes done through any Store in this process


class Store:
    def __init__(self, out: str | os.PathLike):
        self.out = Path(out)
        self.out.mkdir(parents=True, exist_ok=True)
        self._key = self.out.resolve()
        self.manifest = self.out / "manifest.tsv"
        self.rows: dict[str, dict] = {}
        self._size = 0  # bytes of the manifest this store has read or written
        self._read_rows()
        self._names: dict[str, list[str]] | None = None  # stem -> the names in the folder that start with it and a dot
        self._seen: tuple[int, int, int, int] | None = None  # folder (mtime, ctime, size, writes) at last lookup
        self.stored = {os.path.splitext(n)[0]: n for n in sorted(_rawstore_names(self.out / RAWSTORE))}  # stem -> name

    def _read_rows(self) -> None:
        """Read the manifest, when it is not the size this store last saw: another run has added rows."""
        try:
            size = os.stat(self.manifest).st_size
        except FileNotFoundError:
            return
        if size == self._size:
            return
        with open(self.manifest, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                self.rows[row["file"]] = row
        self._size = size

    def find(self, stem: str) -> Path | None:
        """The finished file for this stem, whatever its extension. It may live only in the bucket:
        then the path does not exist on disk."""
        p = self._on_disk(stem)
        if p:
            return p
        name = self.stored.get(stem)
        return self.out / name if name else None

    def _on_disk(self, stem: str) -> Path | None:
        """What a glob of the folder finds. A folder that stands still is listed once, at the second lookup; one that
        changes between lookups, as in a first run, is asked each time. Another Store invalidates the shared write
        counter for the folder; an external deletion or addition without a stat change falls back via lexists/glob."""
        if not glob.has_magic(stem):  # a stem from a file name with brackets stays a pattern
            st = self.out.stat()
            changed = (st.st_mtime_ns, st.st_ctime_ns, st.st_size, _WRITES.get(self._key, 0))
            if changed != self._seen:
                self._seen, self._names = changed, None
            elif self._names is None:
                self._names = {}
                for name in os.listdir(self.out):
                    for i in (i for i, ch in enumerate(name) if ch == "."):
                        self._names.setdefault(name[:i], []).append(name)
            p = _finished(self.out / name for name in (self._names or {}).get(stem, ()))
            if p and os.path.lexists(p):
                return p
        return _finished(self.out.glob(stem + ".*"))

    def done(self, stem: str, label: str, image_url: str, manifest_url: str) -> Path | None:
        """If a finished file exists (on disk or in the bucket), make sure it has a row and return it."""
        p = self.find(stem)
        if p and p.exists() and not p.stat().st_size:
            return None  # an empty file holds nothing: fetch it again
        if p and p.exists():
            have = self.rows.get(p.name)
            if have is None or have.get("sha256") != sha256_file(p):
                self.record(p, label, image_url, manifest_url)
        return p

    def write(self, stem: str, chunks, content_type: str, label: str, image_url: str, manifest_url: str) -> Path:
        ext = EXT.get((content_type or "").split(";")[0].strip().lower(), ".bin")
        final = self.out / (stem + ext)
        if final.exists() and final.stat().st_size:  # never overwrite; an empty file is no download
            with self._lock():
                self._read_rows()  # another run put it there since done() looked: the caller sees its row
            return final
        part = self.out / f".{uuid.uuid4().hex}.part"  # no other writer shares it, and a long scan name still fits
        try:
            with open(part, "xb") as f:
                for c in chunks:
                    f.write(c)
            check_download(part, ext, image_url)
            with self._lock():
                self._read_rows()  # in the lock that puts the file in place: no other run can give it a row first
                mine = not final.exists() or not final.stat().st_size  # another run may have finished this file meanwhile: never overwrite
                if mine:
                    os.replace(part, final)
                    _WRITES[self._key] = _WRITES.get(self._key, 0) + 1  # a coarse disk clock may give the folder the same stat again
                    self._append(self._row(final, label, image_url, manifest_url))  # a new file: always its own row
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(part)
        return final

    @contextlib.contextmanager
    def _lock(self):
        """An exclusive lock on the output folder itself, held until the block ends: no lock file appears beside
        the scans. Where the folder cannot be locked (no flock, a file system that refuses it, or a folder that
        may be written but not listed), the block runs unlocked, as every write did before."""
        fd = None
        try:
            if fcntl:
                with contextlib.suppress(OSError):
                    fd = os.open(self.out, os.O_RDONLY)
                    fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            if fd is not None:
                os.close(fd)  # closing the descriptor releases the lock

    def _row(self, path: Path, label: str, image_url: str, manifest_url: str) -> dict:
        return {"file": path.name, "label": _clean(label), "image_url": image_url,
                "manifest_url": manifest_url, "sha256": sha256_file(path), "fetched_at": now()}

    def record(self, path: Path, label: str, image_url: str, manifest_url: str) -> None:
        """Give a file that was found on disk its row, unless the manifest already holds its sha256. A row with
        another sha256 is brought up to date only by the download it names: a caller with another address or label
        did not write these bytes, so it must not put its own source on them, and the old row stands."""
        with self._lock():  # held before the bytes are hashed
            self._read_rows()  # under the lock: a row another run added since this store was made
            row = self._row(path, label, image_url, manifest_url)  # in the lock too: the bytes that are there now
            have = self.rows.get(path.name)
            if have is not None and have.get("sha256") == row["sha256"]:
                return  # one row per file, whoever wrote it
            if have is not None and any(have.get(k) != row[k] for k in ("label", "image_url", "manifest_url")):
                return  # the row names another source than this caller's
            self._append(row)

    def _append(self, row: dict) -> None:
        """Add one row to the manifest. The caller holds the folder lock and has read the manifest in it."""
        with open(self.manifest, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, COLUMNS, delimiter="\t", lineterminator="\n")
            if os.fstat(f.fileno()).st_size == 0:  # read under the lock: only the first writer adds the header
                w.writeheader()
            w.writerow(row)
        self._size = os.stat(self.manifest).st_size
        self.rows[row["file"]] = row


def _finished(paths) -> Path | None:
    """The first finished file, by name."""
    return next((p for p in sorted(paths) if p.suffix not in (".part", ".tsv")), None)


def _rawstore_names(path: Path) -> set[str]:
    """File names listed in a gwt-rawstore manifest (columns sha256, size, key, path)."""
    if not path.is_file():
        return set()
    with open(path, encoding="utf-8") as f:
        rows = [line.rstrip("\n").split("\t") for line in f]
    return {r[3] for r in rows if len(r) == 4 and r[0] != "sha256" and "/" not in r[3]}


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()
