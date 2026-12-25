"""Archives d'Indre-et-Loire (archives.touraine.fr): search registers, list the pages of one, download a few.

Read only, one request at a time. It works for the digitised civil registers (cotes 6NUM). The E-depot
fonds (EDEP) answer "Group with index 0 not found" and need a real browser: this module says so and stops.
It selects at most 30 images per run (`--max`, never above 30), and it stops the whole run, not just one page,
on any refusal: a redirect, a 4xx or 5xx status, a page that is not an image or the expected JSON.
"""
from __future__ import annotations

import html
import json
import re
import sys

from .store import Store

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
        out.update(range(max(a, 1), min(b, total) + 1))  # clipped first: 1-1000000000 builds no billion-page set
    return sorted(n for n in out if 1 <= n <= total)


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
        return _run_pages(args, client)
    except Blocked as e:
        print(f"gwt-fetch: stopped, the site did not answer as expected ({e}); nothing further was requested", file=sys.stderr)
        return 1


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


def _download(args, client, pages, chosen) -> int:
    store = Store(args.out)
    manifest_url = f"{BASE}/ark:/{NAAN}/{args.ark}"
    # Old releases labelled API index 1 as page 1. Never silently reuse or relabel those files.
    # Check the whole selection before the first image request or manifest append.
    for n in chosen:
        stem = f"{args.ark}_p{n:04d}"
        existing = store.find(stem)
        if existing:
            row = store.rows.get(existing.name)
            expected = f"{BASE}/images/{uuid_of(pages[n])}.jpg"
            if not row and existing.exists() and _intent_is(store, stem, expected, manifest_url):
                continue  # this command's own download, cut off before its row: the loop below records it
            if not row or row.get("image_url") != expected or row.get("manifest_url") != manifest_url:
                raise Blocked(f"page {n}: existing file has missing or different image provenance; "
                              "keep the old folder unchanged and use a new output folder")
    for n in chosen:
        image_url = f"{BASE}/images/{uuid_of(pages[n])}.jpg"
        stem = f"{args.ark}_p{n:04d}"
        intent = _intent(store, stem)
        if store.done(stem, f"page {n}", image_url, manifest_url):
            intent.unlink(missing_ok=True)
            continue
        r = _get(client, image_url, stream=True)
        ctype = r.headers.get("Content-Type", "")
        if r.status_code != 200 or not ctype.startswith("image/"):
            r.close()
            raise Blocked(f"page {n}: HTTP {r.status_code} {ctype or 'no content type'} from {image_url}")
        # Say where the image comes from before it is published: a run cut off between the rename and the
        # manifest row leaves this note, and the retry knows the file is its own, not an unrecorded stranger.
        intent.write_text(f"{image_url}\t{manifest_url}\n", encoding="utf-8")
        saved = store.write(stem, r.iter_content(1 << 16), ctype, f"page {n}", image_url, manifest_url)
        print(saved, file=sys.stderr)
        if saved.name in store.rows:  # another run may have put the file there and died before its row: keep the note
            intent.unlink(missing_ok=True)  # that run may also have removed the note
    return 0


def _intent(store, stem: str):
    """The provenance note of a download in progress. Hidden, so Store.find never takes it for the image."""
    return store.out / f".{stem}.provenance"


def _intent_is(store, stem: str, image_url: str, manifest_url: str) -> bool:
    note = _intent(store, stem)
    return note.is_file() and note.read_text(encoding="utf-8") == f"{image_url}\t{manifest_url}\n"
