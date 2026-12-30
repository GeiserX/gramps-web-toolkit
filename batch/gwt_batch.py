#!/usr/bin/env python3
"""gwt-batch: turn open gwt-queue tasks into one public lookup URL each, and fetch them politely.

A template file says, per source, how a search URL is built. One TSV row per source: source, url (with {query}
and {label} placeholders), delay (seconds between two requests to that host, default 8), note.

  gwt-batch --queue cola.tsv --templates sources.tsv [--source KEY] [--limit 20]            # print id, source, URL
  gwt-batch --queue cola.tsv --templates sources.tsv --fetch --out raw/ [--delay 10]        # fetch, one at a time
  gwt-batch ... --fetch --budget-views 20 --budget-bytes 50000000 --budget-minutes 45         # and stop cleanly

Manners, not negotiable: robots.txt is read first and a disallowed URL is never fetched; one request at a time
per host with at least `delay` seconds between them; a descriptive User-Agent; a host that answers 403, 429 or
shows a captcha or a "too many requests" page is left alone for the rest of the run; no form submission, no
login, no captcha solving. The page is saved as OUT/<task id>.html for the reader.

A captcha or rate limit is not "nothing found". Every fetch is listed in OUT/outcomes.tsv, and the ones a person
has to do by hand (captcha, 403/429, host left alone) are also in OUT/manual.tsv with their URL. Both files are
written as each fetch ends, so an interrupted run loses nothing. A second run with --resume reads them and skips
blocked/denied tasks and local pages with a receipt for the current URL and exact bytes. Plausible but
unverified pages are held for manual review, not fetched again; errors and new tasks are tried. Without --resume both files start empty, as before. With --mark the queue row of such a task becomes done with result "blocked" (robots.txt: "denied") and a note with the reason, so
it counts as not searched (a re-seed does not skip it) and shows in `gwt-queue list --result blocked`. Without
--mark the queue is never changed. A 200 answer that is an error (empty, a JSON error object, a page titled
error or not found) is not a result: nothing is saved, it shows as result "error" in outcomes.tsv and the task stays open. A page that came back ok is left to the reader (`gwt-queue done`).

The legal way past a block is a person: open the URL from manual.tsv in your own browser (solve the captcha
yourself if the site asks), save the page as <task id>.html, and run `gwt-batch --queue cola.tsv --adopt DIR --out raw/`.
The tool never solves a captcha and never sends the browser headers of a person.

Exit 0 when at least one URL was built, 1 when no open task has a template, 2 on a bad file.
"""
import argparse
import csv
import hashlib
import html
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "queue"))
import gwt_queue as Q  # noqa: E402

AGENT = "gwt-batch/1.0 (genealogy research of deceased people; polite, single requests)"
BLOCK_MARKERS = ("captcha", "too many requests", "demasiadas solicitudes", "acceso denegado", "access denied")


ERROR_TITLES = ("404", "not found", "no encontrad", "introuvable", "error", "erreur", "service unavailable", "bad gateway")


def block_page(body):
    """The same content check applies to fresh responses and saved pages."""
    sample = body[:20000].decode('utf-8', 'replace')
    if any(marker in sample.casefold() for marker in BLOCK_MARKERS):
        return True
    title = re.search(r'<title[^>]*>(.*?)</title>', sample, re.I | re.S)
    if not title:
        return False
    label = ' '.join(html.unescape(title[1]).casefold().split())
    if re.match(r'(?:http\s*)?(?:error\s*)?(?:401|403|429)\b', label):
        return True
    return re.match(r'(?:forbidden|access forbidden|permission denied|request denied|request blocked|'
                    r'unauthorized|rate limit exceeded|acceso prohibido|accès interdit|accès refusé)'
                    r'(?:[.!?]*$|\s*[-|:–])', label) is not None


def bad_body(body):
    """Why a 200 answer is not a result (a reason), or '' when it looks like a real page or data.
    Empty, a JSON error object, or an HTML page whose title says error / not found."""
    text = body.decode("utf-8", "replace").strip()
    if not text:
        return "empty body"
    if text[:1] in "{[":
        try:
            data = json.loads(text)
        except ValueError:
            return ""
        if isinstance(data, dict) and (data.get("error") or data.get("errors") or data.get("status") in ("error", "fail")):
            return "json error: %s" % str(data.get("error") or data.get("errors") or data.get("status"))[:80]
        return ""
    m = re.search(r"<title[^>]*>(.*?)</title>", text[:20000], re.I | re.S)
    if m and any(w in m.group(1).lower() for w in ERROR_TITLES):
        return "error page: %s" % " ".join(m.group(1).split())[:80]
    return ""


def load_templates(path):
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            key = Q.key(r.get("source", ""))
            url = (r.get("url") or "").strip()
            if not key or not url.startswith(("http://", "https://")) or "{query}" not in url:
                raise ValueError("template for %r needs an http(s) url containing {query}" % r.get("source"))
            out[key] = {"url": url, "delay": float(r.get("delay") or 8), "note": r.get("note", "")}
    return out


def build_url(template, row):
    q = urllib.parse.quote_plus(row["query"] or row["person_label"])
    return template["url"].replace("{query}", q).replace("{label}", urllib.parse.quote_plus(row["person_label"]))


def tasks(rows, templates, source=None, limit=0):
    out = []
    for r in sorted((r for r in rows if r["status"] == "open"), key=Q.by_priority):
        t = templates.get(Q.key(r["source"]))
        if not t or (source and Q.key(source) != Q.key(r["source"])):
            continue
        out.append((r, t, build_url(t, r)))
        if limit and len(out) >= limit:
            break
    return out


class Polite:
    def __init__(self, delay_floor=0.0, sleep=time.sleep, clock=time.monotonic):
        self.last, self.robots, self.blocked = {}, {}, set()
        self.floor, self.sleep, self.clock = delay_floor, sleep, clock

    def allowed(self, url):
        host = urllib.parse.urlsplit(url)
        base = "%s://%s" % (host.scheme, host.netloc)
        if base not in self.robots:
            rp = urllib.robotparser.RobotFileParser(base + "/robots.txt")
            try:
                req = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": AGENT})
                rp.parse(urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace").splitlines())
            except urllib.error.HTTPError as e:
                rp.parse([] if 400 <= e.code < 500 else ["User-agent: *", "Disallow: /"])  # none: allowed; server error: wait
            except (urllib.error.URLError, OSError):
                rp.parse(["User-agent: *", "Disallow: /"])  # cannot read the rules: do not guess
            self.robots[base] = rp
        return self.robots[base].can_fetch(AGENT, url)

    def fetch(self, url, delay):
        host = urllib.parse.urlsplit(url).netloc
        if host in self.blocked:
            return "skipped (host blocked this run)", b""
        if not self.allowed(url):
            return "skipped (robots.txt)", b""
        wait = max(delay, self.floor) - (self.clock() - self.last.get(host, -1e9))
        if wait > 0:
            self.sleep(wait)
        self.last[host] = self.clock()
        try:
            body = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=30).read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                self.blocked.add(host)
            return "http %d" % e.code, b""
        except (urllib.error.URLError, OSError) as e:
            return "error %s" % e, b""
        if block_page(body):
            self.blocked.add(host)
            return "blocked (captcha or rate limit page)", b""
        why = bad_body(body)
        if why:
            return "bad body (%s)" % why, b""
        return "ok", body


def _page_digest(url, body):
    """Bind the fetched bytes to the request URL without saving another copy of search text."""
    return hashlib.sha256(url.encode('utf-8') + b'\0' + body).hexdigest()


def _page_state(path, url):
    """Verified, retryable invalid, or held for manual review without another request."""
    try:
        if os.path.islink(path) or (os.path.exists(path) and not os.path.isfile(path)):
            return 'hold'
        with open(path, 'rb') as fh:  # skipcq: PTC-W6004 - user-named output directory
            body = fh.read()
    except FileNotFoundError:
        return 'retry'
    except OSError:
        return 'hold'
    if block_page(body):
        return 'block-indicator'
    if bad_body(body):
        return 'retry'
    try:
        receipt = path + '.resume'
        if os.path.islink(receipt) or not os.path.isfile(receipt):
            return 'hold'
        with open(receipt, 'rb') as fh:  # skipcq: PTC-W6004 - same queue-derived path
            saved = fh.read(66)
    except OSError:
        return 'hold'
    return 'verified' if saved == (_page_digest(url, body) + '\n').encode('ascii') else 'hold'


def _record_state(status, result):
    if result in ('blocked', 'denied'):
        return result
    final = outcome(status)
    if final:
        return final
    if result in ('error', 'receipt-error') or (result == 'ok' and status == 'ok'):
        return result
    return ''


def _resume_ids(out_dir, urls):
    """For these task IDs only, hold doubtful records and respect final blocks and denials."""
    last, blocked, doubtful = {}, set(), set()
    try:
        with open(os.path.join(out_dir, 'outcomes.tsv'), encoding='utf-8', newline='') as fh:  # skipcq: PTC-W6004
            rows = csv.reader(fh, delimiter='\t', strict=True)
            header = next(rows, None)
            if header is not None and header != ['id', 'source', 'status', 'result', 'url']:
                raise ValueError('invalid outcomes header')
            for row in rows:
                if not row or row[0] not in urls:
                    continue
                task = row[0]
                if len(row) < 4:
                    doubtful.add(task)
                    continue
                state = _record_state(row[2], row[3])
                if state in ('blocked', 'denied'):
                    blocked.add(task)
                elif state in ("error", "receipt-error"):
                    # A crash can truncate the URL after the result is already recorded.
                    last[task] = (state, None)
                elif state and len(row) == 5 and row[4]:
                    last[task] = (state, row[4])
                else:
                    doubtful.add(task)
    except FileNotFoundError:
        pass
    skip, hold = set(blocked), doubtful - blocked - last.keys()
    for task in urls.keys() - blocked - last.keys():
        # An interruption can leave a page on disk before the outcome is recorded.
        if _page_state(os.path.join(out_dir, f'{task}.html'), urls[task]) != 'retry':
            hold.add(task)
    for task, (state, recorded_url) in last.items():
        if task in blocked:
            continue
        path = os.path.join(out_dir, f'{task}.html')
        if state in ('error', 'receipt-error'):
            if state == 'receipt-error' or _page_state(path, urls[task]) != 'retry':
                hold.add(task)
            continue
        if recorded_url != urls[task]:
            hold.add(task)
            continue
        result = _page_state(path, recorded_url)
        if result == 'verified':
            skip.add(task)
        elif result in ('hold', 'block-indicator'):
            hold.add(task)
    return skip, hold


def _append_rows(path, head, rows):
    """Append rows to a run log, writing the header first when the file is new or empty."""
    fresh = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", encoding="utf-8") as fh:  # skipcq: PTC-W6004 - a command line tool writes the log its user names
        if fresh:
            fh.write(head + "\n")
        fh.write("".join("\t".join(x) + "\n" for x in rows))


def outcome(status):
    """'blocked', 'denied' or '' (a page came back, or a plain error to retry later) from a fetch status."""
    if status.startswith("skipped (robots"):
        return "denied"
    if status.startswith(("blocked", "skipped (host blocked", "http 403", "http 429")):
        return "blocked"
    return ""


def mark(queue, results):
    """Queue rows (id -> (result, note)) become done with that result; only rows still open are touched."""
    def fn(rows):
        for r in rows:
            if r["id"] in results and r["status"] == "open":
                r["status"], r["done_at"] = "done", Q.now_iso()
                r["result"], r["note"] = results[r["id"]][0], Q.clean(results[r["id"]][1])
        return rows, 0
    Q.with_queue(queue, fn)


def adopt(queue, src, out):
    """Pages a person saved by hand (a browser the person drives, one captcha solved by that person) for tasks
    that came back blocked: SRC/<task id>.html (or .xml, .json, .txt, .pdf) is copied to OUT/<task id>.<ext>, and the
    task is open again with a note saying how the page came. Returns the ids taken."""
    got = {}
    for r in Q.read_file(queue):
        if r["status"] == "done" and r["result"] in ("blocked", "denied"):
            for ext in ("html", "xml", "json", "txt", "pdf"):
                f = os.path.join(src, "%s.%s" % (r["id"], ext))
                if os.path.isfile(f):
                    got[r["id"]] = f
                    break
    if not got:
        return []
    os.makedirs(out, exist_ok=True)
    for tid, f in got.items():
        shutil.copyfile(f, os.path.join(out, os.path.basename(f)))

    def fn(rows):
        for r in rows:
            if r["id"] in got:
                r["status"], r["result"], r["done_at"] = "open", "", ""
                r["note"] = Q.clean("pagina guardada a mano (%s); antes: %s" % (os.path.basename(got[r["id"]]), r["note"]))
        return rows, 0
    Q.with_queue(queue, fn)
    return sorted(got)


def _save_receipt(path, url, body):
    """Write a fresh file next to the page without opening the receipt's existing path."""
    receipt = path + '.resume'
    try:
        mode = os.lstat(receipt).st_mode
    except FileNotFoundError:
        pass
    else:
        if not stat.S_ISREG(mode):
            return False
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='ascii', dir=os.path.dirname(path),
                                         prefix='.resume-', delete=False) as stream:
            tmp = stream.name
            stream.write(_page_digest(url, body) + '\n')
        os.replace(tmp, receipt)  # Changes the directory entry, never the previous target.
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
    return True


class Budget:
    """A ceiling for one run: how many pages, how many bytes saved, how many minutes. Reaching any stops it.

    A page already asked for is finished and logged before the run stops: a stop in the middle of a request
    would leave a half-written page and no outcome. Bytes are counted as they are saved, so the ceiling can be
    passed by one page; minutes are counted from the start of the run."""

    def __init__(self, views=0, total_bytes=0, minutes=0.0, clock=time.monotonic):
        self.views, self.total_bytes, self.minutes, self.clock = int(views), int(total_bytes), float(minutes), clock
        self.started = clock()
        self.fetched = 0
        self.saved = 0

    def stopped(self):
        """The name of the budget that is spent, or None while the run may go on."""
        if self.views and self.fetched >= self.views:
            return "views"
        if self.total_bytes and self.saved >= self.total_bytes:
            return "bytes"
        if self.minutes and (self.clock() - self.started) / 60.0 >= self.minutes:
            return "minutes"
        return None

    def spent(self) -> str:
        """What the run used, in the words of the closing line."""
        return (f"{self.fetched} page(s), {self.saved} bytes, "
                f"{(self.clock() - self.started) / 60.0:.1f} minute(s)")


def _fetch_all(a, todo, polite):
    """Fetch each task's page, politely, logging every outcome as it happens. Returns the closing counts."""
    out_path, man_path = os.path.join(a.out, "outcomes.tsv"), os.path.join(a.out, "manual.tsv")
    manual, marks, failed = [], {}, 0
    budget = getattr(a, "budget", None)
    left = 0
    for index, (r, t, url) in enumerate(todo):
        spent = budget.stopped() if budget is not None else None
        if spent:
            left = len(todo) - index
            print(f"gwt-batch: budget of {spent} spent ({budget.spent()}): {left} task(s) left for the next run",
                  file=sys.stderr)
            break
        status, body = polite.fetch(url, t["delay"])
        if budget is not None:
            budget.fetched += 1
        receipt_failed = False
        if body:
            path = os.path.join(a.out, f"{r['id']}.html")
            if status == 'ok' and not bad_body(body):
                try:
                    recorded = _save_receipt(path, url, body)
                except OSError:
                    recorded = False
                if not recorded:
                    receipt_failed = True
                    print(f"gwt-batch: receipt not saved for {r['id']}; review before resuming", file=sys.stderr)
            # On receipt failure, leave any earlier saved page untouched.
            if not receipt_failed:
                with open(path, 'wb') as fh:  # skipcq: PTC-W6004 - user-named output directory
                    fh.write(body)
                if budget is not None:
                    budget.saved += len(body)
        print(f"{r['id']}\t{r['source']}\t{status}\t{len(body)} bytes\t{url}")
        res = outcome(status)
        _append_rows(out_path, "id\tsource\tstatus\tresult\turl",
                     [(r["id"], r["source"], status, res or ("receipt-error" if receipt_failed else "ok" if body else "error"), url)])
        if not res and not body:
            failed += 1
        if res:
            mrow = (r["id"], r["person_label"], r["source"], res, status, url)
            _append_rows(man_path, "id\tperson\tsource\tresult\tstatus\turl", [mrow])
            manual.append(mrow)
            marks[r["id"]] = (res, f"{res}: {status} ({url})")
    if manual:
        print(f"gwt-batch: {len(manual)} task(s) need a person (captcha, block or robots): see {man_path}", file=sys.stderr)
    if failed:
        print(f"gwt-batch: {failed} fetch(es) gave no usable page (error, bad body): they stay open, see {out_path}", file=sys.stderr)
    return marks


def _prepare_out(a, urls):
    """The --out directory for a fetch: fresh logs for a plain run, kept ones with --resume."""
    os.makedirs(a.out, exist_ok=True)
    if a.resume:
        return _resume_ids(a.out, urls)
    for name in ("outcomes.tsv", "manual.tsv"):  # a plain run starts its logs fresh
        if os.path.exists(os.path.join(a.out, name)):
            os.remove(os.path.join(a.out, name))
    return set(), set()


def main(argv=None):
    p = argparse.ArgumentParser(prog="gwt-batch", description=__doc__.split("\n\n")[0])
    p.add_argument("--queue", default=os.environ.get("GWT_QUEUE", "cola.tsv"))
    p.add_argument("--templates")
    p.add_argument("--adopt", metavar="DIR", help="take pages saved by hand in DIR (named <task id>.html/.xml/.json/.txt/.pdf) for blocked tasks into --out and reopen those tasks")
    p.add_argument("--source")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--fetch", action="store_true")
    p.add_argument("--out", default="raw")
    p.add_argument("--mark", action="store_true", help="record blocked/denied tasks in the queue (done, result blocked/denied)")
    p.add_argument("--delay", type=float, default=0.0, help="minimum seconds between requests to one host (never below the template's)")
    p.add_argument("--resume", action="store_true", help="resume verified pages and prior outcomes, keeping uncertain pages for manual review")
    p.add_argument("--budget-views", type=int, default=0, metavar="N",
                   help="stop cleanly after N pages fetched (0: no ceiling)")
    p.add_argument("--budget-bytes", type=int, default=0, metavar="N",
                   help="stop cleanly once N bytes of pages have been saved (0: no ceiling)")
    p.add_argument("--budget-minutes", type=float, default=0.0, metavar="M",
                   help="stop cleanly after M minutes (0: no ceiling)")
    a = p.parse_args(argv)
    if a.adopt:
        ids = adopt(a.queue, a.adopt, a.out)
        print("gwt-batch: %d blocked task(s) now have a page saved by hand and are open again: %s" % (len(ids), " ".join(ids) or "-"))
        return 0 if ids else 1
    if not a.templates:
        p.error("--templates is required (or use --adopt)")
    try:
        templates = load_templates(a.templates)
    except (OSError, ValueError, KeyError) as e:
        print("gwt-batch: %s" % e, file=sys.stderr)
        return 2
    todo = tasks(Q.read_file(a.queue), templates, a.source, a.limit)
    if not todo:
        print("gwt-batch: no open task has a template", file=sys.stderr)
        return 1
    polite = Polite(a.delay)
    if a.fetch:
        urls = {r['id']: url for r, _, url in todo}
        if len(urls) != len(todo) or any(not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,119}', task) for task in urls):
            print('gwt-batch: invalid or duplicate task id in fetch scope', file=sys.stderr)
            return 2
        try:
            skip, hold = _prepare_out(a, urls)
        except (OSError, ValueError, csv.Error):
            print('gwt-batch: cannot prepare output or verify prior outcomes', file=sys.stderr)
            return 2
        if skip:
            print(f'gwt-batch: {len(skip)} task(s) already finished in {a.out}: skipped', file=sys.stderr)
        if hold:
            print(f'gwt-batch: {len(hold)} prior outcome(s) need manual review; no fetch for those tasks', file=sys.stderr)
        todo = [(r, t, url) for r, t, url in todo if r['id'] not in skip and r['id'] not in hold]
        a.budget = Budget(a.budget_views, a.budget_bytes, a.budget_minutes)
        marks = _fetch_all(a, todo, polite)
        if a.mark and marks:
            mark(a.queue, marks)
    else:
        for r, t, url in todo:
            print(f"{r['id']}\t{r['source']}\t{url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
