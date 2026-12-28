"""Archives d'Indre-et-Loire (archives.touraine.fr): search registers, list the pages of one, download a few.

Read only, one request at a time. It works for the digitised civil registers (cotes 6NUM). The E-depot
fonds (EDEP) answer "Group with index 0 not found" and need a real browser: this module says so and stops.
It selects at most 30 images per run (`--max`, never above 30), and it stops the whole run, not just one page,
on any refusal: a redirect, a 4xx or 5xx status, a page that is not an image or the expected JSON.
"""
from __future__ import annotations

import contextlib
import csv
import fcntl
import html
import json
import os
import re
import stat
import sys
import tempfile
import unicodedata
from pathlib import Path

from .net import AD37_BLOCK, ArchiveRefused
from .store import COLUMNS, EXT, Store, now, sha256_file

BASE = "https://archives.touraine.fr"
NAAN = "37621"
BATCH = 100  # the visualizer returns at most this many pages per request
ARK = re.compile(r"[A-Za-z0-9]{6,40}")
UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
MAX_IMAGES = 30
END_OF_REGISTER = "Invalid request: group index or ArkName or start/end boundaries values are not valid"
NOT_EDEPOT = "Group with index 0 not found"


class Blocked(Exception):
    """The site refused, redirected or answered with something else than expected: stop, never go around it."""


class Edepot(Exception):
    """The register is on the E-depot viewer, which the visualizer API does not serve."""


def clean_cell(text: str, *, markup: bool = True, preserve_whitespace: bool = False) -> str:
    """Formula-safe cell; quoted CSV may opt into verbatim plain-text whitespace."""
    plain = html.unescape(re.sub(r"<[^>]+>", " ", text or "")) if markup else (text or "")
    out = plain if preserve_whitespace else re.sub(r"\s+", " ", plain).strip()
    return "'" + out if out[:1] in ("=", "+", "-", "@") else out


def _field(block: str, pattern: str) -> str:
    m = re.search(pattern, block, re.S)
    return clean_cell(m.group(1)) if m else ""


def parse_results(page: str) -> list[dict]:
    """The registers on one results page: ark, title, dates, cote."""
    rows = []
    link_pattern = rf'href="(?:https://archives\.touraine\.fr)?/?ark:/{NAAN}/([A-Za-z0-9]+)[^"]*"'
    for block in re.findall(r'<li class="element-list">(.*?)</li>', page, re.S):
        link = re.search(link_pattern, block)
        if not link:
            continue
        rows.append({
            "ark": link.group(1),
            "title": _field(block, r"<h2>\s*<span>(.*?)</span>"),
            "date": _field(block, r"<h3>Date</h3>\s*<p><span>(.*?)</span>"),
            "cote": _field(block, r'<p class="referenceCodes">(.*?)</p>'),
        })
    return rows


TABLE_SIZES = (20, 40, 80)  # the results per page the site offers; any other value is answered with a redirect
TABLE_COLUMNS = ["ark", "cote", "date", "place", "kind", "medias", "title"]


def _cell(block: str, label: str) -> str:
    """The text of the cell that carries `label`: a div with the text, or the bare text after the label."""
    text = _field(block, rf'<span class="label">{label}</span>(.*?)</td>')
    return "" if text == "'-" else text  # the site writes "-" for none, which clean_cell would make a formula


def parse_table(page: str) -> list[dict]:
    """The rows of a results page in table mode: ark, cote, date, place, kind, number of media, title.

    The cote and the ark stand in the same row, so a whole commune can be listed without opening each record.
    """
    rows = []
    link_pattern = rf'href="(?:https://archives\.touraine\.fr)?/?ark:/{NAAN}/([A-Za-z0-9]+)[^"]*"'
    for block in re.findall(r'<tr class="result record">(.*?)</tr>', page, re.S):
        link = re.search(link_pattern, block)
        if not link:
            continue
        cote = re.sub(r"\s*\(Cote\)$", "", _cell(block, "Cote"))
        medias = re.search(r"(\d+)\s+medias?", block)
        rows.append({
            "ark": link.group(1),
            "cote": cote,
            "date": _cell(block, "Date"),
            "place": _cell(block, "Lieu"),
            "kind": _cell(block, "Type de document"),
            "medias": medias.group(1) if medias else "",
            "title": _field(block, r"<h2>\s*<span>(.*?)</span>"),
        })
    return rows


def search_table(client, query: str, page: int = 1, per_page: int = 20) -> list[dict]:
    """One results page in table mode, sorted by cote, so the registers of a place come in order."""
    return parse_table(table_page(client, query, page, per_page))


def table_page(client, query: str, page: int, per_page: int) -> str:
    """Shared request path; catalogue also checks the table's pagination evidence."""
    params = {"q": query, "scope": "archival", "mode": "table", "sort": "referencecode_asc",
              "resultsPerPage": per_page, "page": page}
    r = _get(client, BASE + "/search/results", params=params)
    _ok(r, BASE + "/search/results", ("text/html",))
    return r.text


def _get(client, url: str, **kw):
    """One GET that follows no redirect, so every request goes through the client's pacing."""
    return client.get(url, allow_redirects=False, **kw)


def _ok(r, url: str, kinds: tuple = ("text/", "application/json")) -> None:
    ctype = (r.headers.get("Content-Type", "") or "").lower()
    if r.status_code == 403:
        raise Blocked(f"{AD37_BLOCK} ({url})")
    if r.status_code != 200 or not ctype.startswith(kinds):
        raise Blocked(f"HTTP {r.status_code} {ctype or 'no content type'} from {url}")


def search(client, query: str, start: int = 0, per_page: int = 80) -> list[dict]:
    params = {"q": query, "scope": "archival", "resultsPerPage": per_page}
    if start:
        params["start"] = start
    r = _get(client, BASE + "/search/results", params=params)
    _ok(r, BASE + "/search/results", ("text/html",))
    return parse_results(r.text)


def _batch(client, ark: str, start: int, end: int):
    """Inclusive zero-based API indices as {index: url}, or None past the register end."""
    url = f"{BASE}/visualizer/api"
    r = _get(client, url, params={"naan": NAAN, "arkName": ark, "start": start, "end": end, "group": 0})
    text = r.text.strip()
    if r.status_code == 400:  # the site's own two answers: past the end of the register, and an E-depot fonds
        try:
            message = json.loads(text)
        except ValueError:
            message = None
        if message == NOT_EDEPOT:
            raise Edepot(ark)
        if message == END_OF_REGISTER:
            return None
        raise Blocked(f"HTTP 400 with an unknown message from {url}")
    _ok(r, url)
    try:
        data = json.loads(text)
    except ValueError:
        raise Blocked(f"not JSON from {url}") from None
    # PHP encodes contiguous keys starting at zero as a list, other ranges as objects.
    if isinstance(data, list):
        items = list(enumerate(data, start))
    elif isinstance(data, dict) and all(isinstance(k, str) and k.isascii() and k.isdigit() for k in data):
        items = [(int(k), v) for k, v in data.items()]
    else:
        raise Blocked(f"unexpected JSON from {url}")
    pages = {}
    for index, row in items:
        if index in pages or not isinstance(row, dict) or not isinstance(row.get("url"), str):
            raise Blocked(f"unexpected page row from {url}")
        pages[index] = row["url"]
    if sorted(pages) != list(range(start, end + 1)):
        raise Blocked(f"incomplete or shifted page range from {url}")
    return pages


def list_pages(client, ark: str) -> dict[int, str]:
    """1-based image ordinals mapped from zero-based API indices, not manuscript folio labels."""
    pages: dict[int, str] = {}
    start = 0
    while True:
        got = _batch(client, ark, start, start + BATCH - 1)
        if got is None:
            lo, hi = start - 1, start + BATCH - 1  # lo is known valid, hi is known invalid
            while hi - lo > 1:
                mid = (lo + hi) // 2
                if _batch(client, ark, start, mid) is None:
                    hi = mid
                else:
                    lo = mid
            got = _batch(client, ark, start, lo) if lo >= start else {}
        pages.update({index + 1: url for index, url in got.items()})
        if len(got) < BATCH:
            return pages
        start += BATCH


def uuid_of(url: str) -> str:
    u = url.rstrip("/").rsplit("/", 1)[-1]
    if not UUID.fullmatch(u):
        raise ValueError(f"not a page uuid: {u!r}")
    return u


def parse_range(spec: str | None, total: int) -> list[int]:
    """1-based page numbers: 1-5,9,12- (open end = last page). Empty or None means all."""
    if not spec:
        return list(range(1, total + 1))
    out: set[int] = set()
    for part in spec.split(","):
        m = re.fullmatch(r"(\d*)-(\d*)|(\d+)", part.strip())
        if not m or not part.strip().strip("-"):
            raise ValueError(f"bad page range: {part!r}")
        if m.group(3):
            a = b = int(m.group(3))
        else:
            a, b = int(m.group(1) or 1), int(m.group(2) or total)
        out.update(range(max(a, 1), min(b, total) + 1))
    return sorted(out)


def problem(args) -> str:
    """What is wrong with the options of a search, or an empty string; checked before any request.

    The options that belong to one mode default to None, so giving one of them at all (even its default value)
    is told apart from not giving it."""
    if getattr(args, "action", "") != "search":
        return ""
    table = getattr(args, "table", False)
    given = {k: getattr(args, k, None) for k in ("page", "per_page", "start", "limit")}
    other = ("start", "limit") if table else ("page", "per_page")
    wrong = [f"--{k.replace('_', '-')}" for k in other if given[k] is not None]
    if wrong:
        return f"{' and '.join(wrong)} belong to the {'list' if table else 'table'} mode" + (
            "; --table pages with --page" if table else " (add --table)")
    if table and given["page"] is not None and given["page"] < 1:
        return "--page counts from 1"
    if not table and given["limit"] is not None and given["limit"] < 0:
        return "--limit counts from 0"
    return ""


def run(args, client) -> int:
    client.delay = max(getattr(client, "delay", 0.0), 1.0)  # one request per second at most, whatever --delay says
    client.retries = 0  # a refusal is not retried
    bad = problem(args)
    if bad:
        print(f"gwt-fetch: {bad}", file=sys.stderr)
        return 2
    try:
        if args.action == "search":
            return _run_search(args, client)
        if args.action == "units":
            return _run_units(args, client)
        return _run_pages(args, client)
    except ArchiveRefused as e:
        print(f"gwt-fetch: stopped, {e}; nothing further was requested", file=sys.stderr)
        return 1
    except Blocked as e:
        print(f"gwt-fetch: stopped, the site did not answer as expected ({e}); nothing further was requested", file=sys.stderr)
        return 1


def _fold_place(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", text))


def _cote_matches(cote: str, wanted: str) -> bool:
    """`wanted` names a cote or one of its parents: DEMO-9/999 takes DEMO-9/999 and DEMO-9/999/3, never DEMO-9/9990."""
    have, want = ("".join(c.split()).lower() for c in (cote, wanted))
    return have == want or have.startswith(want.rstrip("/") + "/")


def _run_units(args, client) -> int:
    """The registers of one parish as a year to ark map, from the table-mode search."""
    place = _fold_place(args.parish)
    if not place or not 1 <= args.max_pages <= 100:
        print("gwt-fetch: give a parish name and --max-pages 1 to 100", file=sys.stderr)
        return 2
    seen, found, complete = set(), [], False
    for page in range(1, args.max_pages + 1):
        rows = search_table(client, args.parish, page, 80)
        new = [r for r in rows if tuple(r.values()) not in seen]
        seen.update(tuple(r.values()) for r in new)
        found += [r for r in new
                  if f" {place} " in f" {_fold_place(r['place'])} "
                  and (not args.cote or _cote_matches(r["cote"], args.cote))]
        if len(rows) < 80 or not new:
            complete = True
            break
    print("date\tcote\tmedias\tkind\tark")
    for r in sorted(found, key=lambda r: (r["date"], r["cote"], r["ark"])):
        print("\t".join(r[k] for k in ("date", "cote", "medias", "kind", "ark")))
    print(f"gwt-fetch: {len(found)} unit(s) of {args.parish}"
          + ("" if complete else f"; INCOMPLETE: stopped at --max-pages {args.max_pages}")
          + "; a year that is not listed is not proof that no register exists", file=sys.stderr)
    return 0 if found and complete else 1


def _run_table(args, client) -> int:
    page = args.page or 1
    rows = search_table(client, args.query, page, args.per_page or 20)
    print("\t".join(TABLE_COLUMNS))
    for r in rows:
        print("\t".join(r[k] for k in TABLE_COLUMNS))
    print(f"gwt-fetch: {len(rows)} row(s) on page {page}; the next page is --page {page + 1}", file=sys.stderr)
    return 0


def _run_search(args, client) -> int:
    if getattr(args, "table", False):
        return _run_table(args, client)
    start, limit = getattr(args, "start", None), getattr(args, "limit", None)
    rows = search(client, args.query, 0 if start is None else start)
    print("ark\ttitle\tdate\tcote")
    for r in rows[: 80 if limit is None else limit]:
        print("\t".join(r[k] for k in ("ark", "title", "date", "cote")))
    return 0


def _run_pages(args, client) -> int:
    if not ARK.fullmatch(args.ark):
        print(f"gwt-fetch: {args.ark!r} is not an ark name", file=sys.stderr)
        return 2
    try:
        pages = list_pages(client, args.ark)
    except Edepot:
        print("gwt-fetch: this register is on the E-depot viewer, which needs a browser; not supported", file=sys.stderr)
        return 1
    if not pages:
        print(f"gwt-fetch: no pages for {args.ark}", file=sys.stderr)
        return 1
    chosen = [n for n in parse_range(args.pages, max(pages)) if n in pages]
    print(f"gwt-fetch: {args.ark}: {len(pages)} page(s), {len(chosen)} selected", file=sys.stderr)
    if args.list:
        for n in chosen:
            print(f"{n}\t{pages[n]}\t{uuid_of(pages[n])}")
        return 0
    if len(chosen) > min(args.max, MAX_IMAGES):
        print(f"gwt-fetch: {len(chosen)} images selected, more than --max {args.max}; "
              "narrow --pages (this tool does not download whole registers)", file=sys.stderr)
        return 2
    return _download(args, client, pages, chosen)


def _receipt(folder, stem):
    return folder / f'.{stem}.receipt.json'


def _receipt_fields(file, image_url, manifest_url, digest, info):
    return {'file': file, 'image_url': image_url, 'manifest_url': manifest_url,
            'sha256': digest, 'device': info.st_dev, 'inode': info.st_ino}


def _verified_receipt(note, image, image_url, manifest_url):
    try:
        fd = os.open(note, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'r', encoding='utf-8') as f:
            mode = os.fstat(f.fileno()).st_mode
            if not stat.S_ISREG(mode) or stat.S_IMODE(mode) != 0o600:
                return False
            stored = json.loads(f.read(2049))
        info = image.lstat()
        return (stat.S_ISREG(info.st_mode)
                and stored == _receipt_fields(image.name, image_url, manifest_url, sha256_file(image), info))
    except (OSError, ValueError, RecursionError):
        return False


def _persist_receipt(note, fields):
    fd, scratch = tempfile.mkstemp(dir=note.parent, prefix='.touraine-receipt-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            os.fchmod(f.fileno(), 0o600)
            json.dump(fields, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(scratch, note)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(scratch)


def _record_page(store, image, label, image_url, manifest_url, dir_fd):
    # The receipt must survive a failed manifest write. Replace the complete table,
    # so an interrupted write cannot leave a partial row that looks authoritative.
    if image.name in store.rows:
        raise Blocked('local manifest already has a row for the image')
    row = {'file': image.name, 'label': label, 'image_url': image_url,
           'manifest_url': manifest_url, 'sha256': sha256_file(image), 'fetched_at': now()}
    fd, scratch = tempfile.mkstemp(dir=store.out, prefix='.touraine-manifest-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='') as f:
            os.fchmod(f.fileno(), 0o600)
            writer = csv.DictWriter(f, COLUMNS, delimiter='\t', lineterminator='\n')
            writer.writeheader()
            writer.writerows(store.rows.values())
            writer.writerow(row)
            f.flush()
            os.fsync(f.fileno())
        os.replace(scratch, store.manifest)
        os.fsync(dir_fd)
        store.rows[image.name] = row
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(scratch)


def _save_page(store, stem, response, ctype, label, image_url, manifest_url, dir_fd):
    ext = EXT.get(ctype.split(';')[0].strip().lower(), '.bin')
    final = store.out / (stem + ext)
    fd, scratch = tempfile.mkstemp(dir=store.out, prefix='.touraine-image-', suffix='.part')
    note = _receipt(store.out, stem)
    try:
        with os.fdopen(fd, 'wb') as f:
            for chunk in response.iter_content(1 << 16):
                f.write(chunk)
            f.flush()
            if not os.fstat(f.fileno()).st_size:
                raise Blocked(f'empty download (0 bytes) from {image_url}; nothing saved')
            os.fsync(f.fileno())
        _persist_receipt(note, _receipt_fields(final.name, image_url, manifest_url, sha256_file(scratch), os.stat(scratch)))
        os.fsync(dir_fd)
        os.link(scratch, final)  # exclusive publication; never replace an existing image
        os.fsync(dir_fd)
        _record_page(store, final, label, image_url, manifest_url, dir_fd)
        note.unlink()
        return final
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(scratch)


def _download(args, client, pages, chosen) -> int:
    try:
        folder = Path(args.out)
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077:
                raise Blocked('output folder must be private and owned by the current user')
            fcntl.flock(fd, fcntl.LOCK_EX)
            return _download_locked(args, client, pages, chosen, fd)
        finally:
            os.close(fd)
    except (OSError, UnicodeError, csv.Error):
        raise Blocked('cannot read or save local download evidence; no further pages requested') from None


def _download_locked(args, client, pages, chosen, dir_fd) -> int:
    manifest = Path(args.out) / 'manifest.tsv'
    with contextlib.suppress(FileNotFoundError):
        info = manifest.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o600:
            raise Blocked('local manifest must be an owner-only regular file with mode 0600')
        with manifest.open(encoding='utf-8', newline='') as f:
            reader = csv.DictReader(f, delimiter='\t', strict=True)
            if reader.fieldnames != COLUMNS:
                raise Blocked('local manifest has an invalid header')
            names = set()
            for row in reader:
                name = row.get('file')
                if (not name or name in names or None in row or None in row.values()
                        or not re.fullmatch(r'[0-9a-f]{64}', row['sha256'])):
                    raise Blocked('local manifest has an invalid row')
                names.add(name)
    store = Store(args.out)
    manifest_url = f"{BASE}/ark:/{NAAN}/{args.ark}"
    recoverable, committed = {}, {}
    known_by_stem = {}
    for name in store.rows:
        known_by_stem.setdefault(Path(name).stem, []).append(name)
    # Validate the entire selection before requesting an image or updating the manifest.
    for n in chosen:
        stem = f"{args.ark}_p{n:04d}"
        existing = store.find(stem)
        known = known_by_stem.get(stem, ())
        if known and (existing is None or list(known) != [existing.name]):
            raise Blocked(f'page {n}: existing manifest row does not match a saved image')
        if existing is None:
            continue
        row = store.rows.get(existing.name)
        expected = f"{BASE}/images/{uuid_of(pages[n])}.jpg"
        note = _receipt(store.out, stem)
        if row is None and _verified_receipt(note, existing, expected, manifest_url):
            recoverable[n] = existing
        elif not row or row.get('image_url') != expected or row.get('manifest_url') != manifest_url:
            raise Blocked(f"page {n}: existing file has missing or different image provenance; "
                          "keep the old folder unchanged and use a new output folder")
        else:
            # A receipt left after the manifest replacement means its durable commit
            # is still in doubt. Reverify before clearing the receipt.
            if os.path.lexists(note):
                if (not _verified_receipt(note, existing, expected, manifest_url)
                        or row['sha256'] != sha256_file(existing)):
                    raise Blocked(f'page {n}: saved download no longer matches its receipt and manifest')
                committed[n] = note
    for n in chosen:
        image_url = f"{BASE}/images/{uuid_of(pages[n])}.jpg"
        stem = f"{args.ark}_p{n:04d}"
        label = f"page {n}"
        if n in recoverable:
            image = recoverable[n]
            note = _receipt(store.out, stem)
            if not _verified_receipt(note, image, image_url, manifest_url):
                raise Blocked(f'page {n}: saved download no longer matches its receipt')
            _record_page(store, image, label, image_url, manifest_url, dir_fd)
            note.unlink()
            continue
        if store.done(stem, label, image_url, manifest_url):
            if n in committed:
                os.fsync(dir_fd)
                committed[n].unlink()
            continue
        r = _get(client, image_url, stream=True)
        try:
            ctype = r.headers.get("Content-Type", "")
            if r.status_code == 403:
                raise Blocked(f"page {n}: {AD37_BLOCK} ({image_url})")
            if r.status_code != 200 or not ctype.startswith("image/"):
                raise Blocked(f"page {n}: HTTP {r.status_code} {ctype or 'no content type'} from {image_url}")
            print(_save_page(store, stem, r, ctype, label, image_url, manifest_url, dir_fd), file=sys.stderr)
        finally:
            r.close()
    return 0
