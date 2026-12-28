"""How many views a unit has, and which units exist, asking only info.json and never an image.

Both stop at once on 403 or 429 (the client raises): a refusal is never read as "does not exist".
"""
from __future__ import annotations

import json
import re
import sys
from urllib.parse import urlsplit

from .iiif import ERROR_IMAGE, PAGE, image_bases, parse_pages, pixel_size, portal_referer

UNIT = re.compile(r"\{unit(?::0?(\d+)d?)?\}")
MAX_VIEWS = 8192
MAX_UNITS = 200
CONTROLS = (999, 998, 997, 996)  # unit numbers expected not to exist


class Unclear(RuntimeError):
    pass


def look(client, base: str) -> tuple[bool, int]:
    """(does the image exist, HTTP status)."""
    url = f"{base}/info.json"
    r = client.get(url, referer=portal_referer(base) or url)
    status = r.status_code
    if status in (400, 404):
        return False, status
    if status == 200:
        if pixel_size(r.content) == ERROR_IMAGE:
            return False, status
        try:
            info = json.loads(r.content)
            size = int(info["width"]), int(info["height"])
        except (ValueError, KeyError, TypeError):
            raise Unclear(f"{url} answered 200 without image info (a gate or login page?)") from None
        return size != ERROR_IMAGE, status
    raise Unclear(f"HTTP {status} on {url}: neither present nor absent")


def count(client, template: str, pad: int) -> int:
    """The last view number, by doubling and then halving; views are taken to run without gaps."""
    def there(n):
        return look(client, image_bases(template, str(n), pad)[0][1])[0]

    if not there(1):
        return 0
    lo, hi = 1, 2
    while there(hi):
        lo, hi = hi, hi * 2
        if hi > MAX_VIEWS:
            raise Unclear(f"more than {MAX_VIEWS} views answer: the server does not discriminate")
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if there(mid) else (lo, mid)
    if there(lo + 2):
        raise Unclear(f"view {lo + 1} is missing but {lo + 2} exists: the views have gaps, no total given")
    return lo


def _probe(args, client) -> int:
    template = args.image_base
    if not UNIT.search(template):
        raise SystemExit("gwt-fetch: --probe needs {unit} (e.g. {unit:03}) in --image-base")
    units = parse_pages(args.probe)
    if not units or len(units) > MAX_UNITS:
        raise SystemExit(f"gwt-fetch: --probe takes 1 to {MAX_UNITS} unit numbers")
    controls = [n for n in CONTROLS if n not in units][:2]
    if len(controls) < 2:
        raise SystemExit("gwt-fetch: --probe must leave 996-999 free for the negative controls")
    print("unit\tstatus\tanswer\tkind")
    bad = False
    for n, kind in [(n, "control") for n in controls] + [(n, "unit") for n in units]:
        url = UNIT.sub(lambda m: f"{n:0{min(int(m.group(1) or 0), 32)}d}", template)
        base = image_bases(url, "1" if PAGE.search(url) else None, args.pad)[0][1]
        exists, status = look(client, base)
        print(f"{n}\t{status}\t{'exists' if exists else 'absent'}\t{kind}")
        if kind == "control" and exists:
            bad = True
            break
    if bad:
        print("gwt-fetch: a negative control answers as existing: this probe cannot tell units apart",
              file=sys.stderr)
    return 1 if bad else 0


def run(args, client) -> int:
    client.stop_on_refusal = True
    host = urlsplit(args.image_base).hostname or ""
    if host.endswith("archives41.fr"):
        client.delay = max(client.delay, 3.0)  # the pace gwt-ad41 keeps on this host
    try:
        if args.probe:
            return _probe(args, client)
        if not PAGE.search(args.image_base):
            raise SystemExit("gwt-fetch: --count needs {page} in --image-base")
        total = count(client, args.image_base, args.pad)
    except Unclear as e:
        print(f"gwt-fetch: {e}", file=sys.stderr)
        return 1
    if not total:
        print("gwt-fetch: view 1 is absent: wrong address or no such unit", file=sys.stderr)
        return 1
    print(total)
    return 0
