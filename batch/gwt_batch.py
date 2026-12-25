#!/usr/bin/env python3
"""gwt-batch: turn open gwt-queue tasks into one public lookup URL each, and fetch them politely.

A template file says, per source, how a search URL is built. One TSV row per source: source, url (with {query}
and {label} placeholders), delay (seconds between two requests to that host, default 8), note.

  gwt-batch --queue cola.tsv --templates sources.tsv [--source KEY] [--limit 20]            # print id, source, URL
  gwt-batch --queue cola.tsv --templates sources.tsv --fetch --out raw/ [--delay 10]        # fetch, one at a time

Manners, not negotiable: robots.txt is read first and a disallowed URL is never fetched; one request at a time
per host with at least `delay` seconds between them; a descriptive User-Agent; a host that answers 401, 403, 429,
sends a Retry-After header with any answer, or shows a captcha or a "too many requests" page is left alone for the
rest of the run (a --resume run included); no form submission, no login, no captcha solving. The page is saved as OUT/<task id>.html for the reader.

A captcha or rate limit is not "nothing found". Every fetch is listed in OUT/outcomes.tsv, and the ones a person
has to do by hand (captcha, 403/429, host left alone) are also in OUT/manual.tsv with their URL. Both files are
written as each fetch ends, so an interrupted run loses nothing. A second run with --resume reads them and skips
every task that already has a saved page or a final state (blocked, denied): only errors and new tasks are
tried, and a host the earlier run left alone stays left alone. Without --resume both files start empty, as before. With --mark the queue row of such a task becomes done with result "blocked" (robots.txt: "denied") and a note with the reason, so
it counts as not searched (a re-seed does not skip it) and shows in `gwt-queue list --result blocked`. Without
--mark the queue is never changed. A 200 answer that is an error (empty, a JSON error object, a page titled
error or not found) is not a result: nothing is saved, it shows as result "error" in outcomes.tsv and the task stays open. A page that came back ok is left to the reader (`gwt-queue done`).

The legal way past a block is a person: run the fetch with `--mark` so blocked tasks are recorded in the queue,
open the URL from manual.tsv in your own browser (solve the captcha yourself if the site asks), save the page as
<task id>.html, and run `gwt-batch --queue cola.tsv --adopt DIR --out raw/`.
The tool never solves a captcha and never sends the browser headers of a person.

Exit 0 when at least one URL was built, 1 when no open task has a template, 2 on a bad file.
"""
import argparse
import csv
import datetime
import http.client
import math
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "queue"))
import gwt_queue as Q  # noqa: E402

AGENT = "gwt-batch/1.0 (genealogy research of deceased people; polite, single requests)"
BLOCK_MARKERS = ("too many requests", "demasiadas solicitudes", "acceso denegado", "access denied")
_CAPTCHA_CHALLENGE_RE = re.compile(
    r"(?:g-recaptcha|h-captcha|cf-turnstile|recaptcha|hcaptcha|turnstile|challenge-platform"
    r"|verify you are human|captcha[-_ ]?(?:challenge|form|box|image|verify|input|token)"
    r"|(?:solve|complete|verify|enter|pass|resuelve|completa)\b[^.<\n]{0,40}\bcaptcha\b"
    r"|<title[^>]*>[^<]*\bcaptcha\b"
    r"|(?:id|class|name|src|action)=['\"][^'\"]*captcha)",
    re.I,
)


def _is_block_page(body):
    """True when a 200 body looks like a rate-limit, access-denied or captcha challenge page."""
    text = body[:20000].decode("utf-8", "replace")
    lower = text.lower()
    return any(m in lower for m in BLOCK_MARKERS) or bool(_CAPTCHA_CHALLENGE_RE.search(text))


def _host_key(url_or_parts):
    """Canonical host key (lowercase hostname, default HTTP/HTTPS ports dropped) for pauses and pacing."""
    parts = urllib.parse.urlsplit(url_or_parts) if isinstance(url_or_parts, str) else url_or_parts
    scheme = parts.scheme.lower()
    hostname = (parts.hostname or "").lower()
    if not hostname:
        return parts.netloc.lower()
    if ":" in hostname and not hostname.startswith("["):
        hostname = f"[{hostname}]"
    try:
        port = parts.port
    except ValueError:
        port = None
    if port is None or (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        return hostname
    return f"{hostname}:{port}"


PAUSE_CODES = (401, 403, 429)  # the host said stop (or log in): leave it alone for the rest of the run
REDIRECT_CODES = (301, 302, 303, 307, 308)
MAX_REDIRECTS = 5


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)
_ORIG_URLOPEN = urllib.request.urlopen


def _open(req, timeout):
    if urllib.request.urlopen is _ORIG_URLOPEN:
        return _OPENER.open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)


def _valid_http_url(url):
    parsed = urllib.parse.urlsplit(url)
    return parsed.scheme in ("http", "https") and bool(parsed.hostname)


def retry_after(headers):
    """The Retry-After value of an answer's headers, or '' when it has none."""
    try:
        return " ".join(str(headers.get("Retry-After") or "").split()) if headers is not None else ""
    except AttributeError:
        return ""


ERROR_TITLES = ("404", "not found", "no encontrad", "introuvable", "error", "erreur", "service unavailable", "bad gateway")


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
            probe = url.replace("{query}", "q").replace("{label}", "l")
            if not _valid_http_url(probe):
                raise ValueError("template for %r has an invalid http(s) url" % r.get("source"))
            delay = float(r.get("delay") or 8)
            if not math.isfinite(delay) or delay < 0:
                raise ValueError("template delay must be finite and nonnegative")
            out[key] = {"url": url, "delay": delay, "note": r.get("note", "")}
    return out


def build_url(template, row):
    q = urllib.parse.quote_plus(row["query"] or row["person_label"])
    return template["url"].replace("{query}", q).replace("{label}", urllib.parse.quote_plus(row["person_label"]))


def tasks(rows, templates, source=None, limit=0):
    out = []
    now = datetime.datetime.now(datetime.timezone.utc)
    for r in sorted((r for r in rows if Q.claimable(r, now)), key=Q.by_priority):
        t = templates.get(Q.key(r["source"]))
        if not t or (source and Q.key(source) != Q.key(r["source"])):
            continue
        out.append((r, t, build_url(t, r)))
        if limit and len(out) >= limit:
            break
    return out


class Polite:
    def __init__(self, delay_floor=0.0, sleep=time.sleep, clock=time.monotonic):
        self.last, self.robots, self.robots_err, self.blocked = {}, {}, {}, set()
        self.floor, self.sleep, self.clock = delay_floor, sleep, clock

    def _pace(self, host, delay):
        wait = max(delay, self.floor) - (self.clock() - self.last.get(host, -1e9))
        if wait > 0:
            self.sleep(wait)
        self.last[host] = self.clock()

    def allowed(self, url, delay=0.0):
        host = urllib.parse.urlsplit(url)
        origin_host = _host_key(host)
        base = "%s://%s" % (host.scheme.lower(), origin_host)
        if base not in self.robots:
            rp = urllib.robotparser.RobotFileParser(base + "/robots.txt")
            robots_url = base + "/robots.txt"
            for _ in range(MAX_REDIRECTS + 1):
                rhost = _host_key(robots_url)
                if rhost in self.blocked:
                    self.blocked |= {origin_host}
                    return False
                self._pace(rhost, delay)
                try:
                    req = urllib.request.Request(robots_url, headers={"User-Agent": AGENT})
                    answer = _open(req, timeout=20)
                    if retry_after(getattr(answer, "headers", None)):
                        self.blocked |= {origin_host, rhost}  # the rules came with a request to pause
                    rp.parse(answer.read().decode("utf-8", "replace").splitlines())
                    self.robots[base] = rp
                    break
                except urllib.error.HTTPError as e:
                    if e.code in PAUSE_CODES or retry_after(e.headers):
                        self.blocked |= {origin_host, rhost}  # robots refusal pauses origin and responder
                        rp.parse(["User-agent: *", "Disallow: /"])
                        self.robots[base] = rp
                        break
                    if e.code in REDIRECT_CODES and e.headers and e.headers.get("Location"):
                        nxt = urllib.parse.urljoin(robots_url, e.headers.get("Location"))
                        try:
                            ok = _valid_http_url(nxt)
                        except ValueError:
                            ok = False
                        if not ok:
                            self.robots_err[base] = "bad redirect"
                            return False
                        robots_url = nxt
                        continue
                    if e.code in (404, 410):
                        rp.parse([])
                        self.robots[base] = rp
                        break
                    self.robots_err[base] = "http %d" % e.code
                    return False
                except (urllib.error.URLError, OSError, http.client.HTTPException) as e:  # robots
                    self.robots_err[base] = Q.clean(e)  # a server writes this text: one line, no tab
                    return False
            else:
                self.robots_err[base] = "too many redirects"
                return False
        return self.robots[base].can_fetch(AGENT, url)

    def fetch(self, url, delay):
        for _ in range(MAX_REDIRECTS + 1):
            parts = urllib.parse.urlsplit(url)
            host = _host_key(parts)
            base = "%s://%s" % (parts.scheme.lower(), host)
            if host in self.blocked:
                return "skipped (host blocked this run)", b""
            if not self.allowed(url, delay):
                if host in self.blocked:
                    return "blocked (robots.txt)", b""
                if base in self.robots_err:
                    return "error robots.txt (%s)" % self.robots_err.pop(base), b""
                return "skipped (robots.txt)", b""
            if host in self.blocked:  # robots.txt allowed the URL but its answer asked for a pause
                return "blocked (robots.txt Retry-After)", b""
            self._pace(host, delay)
            paused = ""
            try:
                answer = _open(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=30)
                paused = retry_after(getattr(answer, "headers", None))
                if paused:
                    self.blocked.add(host)  # the page is kept, but the host asked for a pause
                body = answer.read()
            except urllib.error.HTTPError as e:
                wait = retry_after(e.headers)
                if e.code in PAUSE_CODES or wait:
                    self.blocked.add(host)
                    return "http %d" % e.code + (" (Retry-After %s)" % wait if wait else ""), b""
                if e.code in REDIRECT_CODES and e.headers and e.headers.get("Location"):
                    nxt = urllib.parse.urljoin(url, e.headers.get("Location"))
                    try:
                        ok = _valid_http_url(nxt)
                    except ValueError:
                        ok = False
                    if not ok:
                        return "error bad redirect", b""
                    url = nxt
                    continue
                return "http %d" % e.code, b""
            except (urllib.error.URLError, OSError, http.client.HTTPException) as e:  # page
                return "error %s" % Q.clean(e) + (" (Retry-After %s)" % paused if paused else ""), b""
            if _is_block_page(body):
                self.blocked.add(host)
                return "blocked (captcha or rate limit page)", b""
            why = bad_body(body)
            if why:
                return "bad body (%s)" % why + (" (Retry-After %s)" % paused if paused else ""), b""
            return "ok" + (" (Retry-After %s: host left alone)" % paused if paused else ""), body
        return "error too many redirects", b""


def _adopted_file(out_dir, status):
    m = re.fullmatch(r"adopted \((.+)\)", status or "")
    return os.path.isfile(os.path.join(out_dir, m.group(1))) if m else False


def _resume_ids(out_dir):
    """Ids an earlier run in out_dir finished: with --resume they are not fetched again.

    A task with a saved page (result ok or adopted and the file is there) or a final state (blocked, denied)
    is done; an error was no usable page, so it is tried again. The last row of an id wins.
    Returns {id: (result, url, status)} so resume verifies the URL still matches and can replay marks.
    """
    done = {}
    try:
        with open(os.path.join(out_dir, "outcomes.tsv"), encoding="utf-8") as fh:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
            rows = list(csv.reader(fh, delimiter="\t"))
    except FileNotFoundError:  # resume ids
        return {}
    for row in rows[1:]:
        if len(row) >= 4:
            done[row[0]] = (row[3], row[4] if len(row) >= 5 else "", row[2])
    return {i: (res, url, st) for i, (res, url, st) in done.items()
            if res in ("blocked", "denied")
            or (res == "ok" and os.path.isfile(os.path.join(out_dir, f"{i}.html")))
            or (res == "adopted" and _adopted_file(out_dir, st))}


def _paused_hosts(out_dir):
    """Hosts an earlier run in out_dir left alone (a blocked result, or an answer with Retry-After): a --resume run
    leaves them alone too, so a retried error never knocks on a host that asked for a pause."""
    try:
        with open(os.path.join(out_dir, "outcomes.tsv"), encoding="utf-8") as fh:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
            rows = list(csv.reader(fh, delimiter="\t"))
    except FileNotFoundError:  # paused hosts
        return set()
    paused = set()
    for row in rows[1:]:
        if len(row) >= 6 and row[5].strip():
            paused |= {h.strip().lower() for h in row[5].split(",") if h.strip()}
        elif len(row) >= 5 and (row[3] == "blocked" or "retry-after" in row[2].lower()):
            paused.add(_host_key(row[4]))
    return paused


def _append_rows(out, name, head, rows):
    """Append rows to the run log OUT/name, writing the header first when the file is new or empty. The log is
    looked at again at every append: a link put there while the run lasts must not take the rows out of OUT. A tab
    or line break inside a cell becomes a space, so no text a server sent can make a cell or a row of its own."""
    path = inside(out, name)  # at every append, not only when the run starts
    fresh = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", encoding="utf-8") as fh:  # skipcq: PTC-W6004 - a command line tool writes the log its user names
        if fresh:
            fh.write(head + "\n")
        fh.write("".join("\t".join(re.sub(r"[\t\r\n]", " ", x) for x in row) + "\n" for row in rows))


def outcome(status):
    """'blocked', 'denied' or '' (a page came back, or a plain error to retry later) from a fetch status."""
    if status.startswith("skipped (robots"):
        return "denied"
    if status.startswith(("blocked", "skipped (host blocked", "http 401", "http 403", "http 429")):
        return "blocked"
    if not status.startswith("ok") and "(Retry-After" in status:
        return "blocked"
    return ""


def _task_identity(row):
    return (row["source"], row["query"], row["person_label"])


def mark(queue, results):
    """Queue rows (id -> (result, note[, identity])) become done with that result; only unchanged open rows are touched."""
    def fn(rows):
        for r in rows:
            if r["id"] in results and r["status"] == "open":
                entry = results[r["id"]]
                if len(entry) >= 3 and entry[2] is not None and _task_identity(r) != entry[2]:
                    continue
                r["status"], r["done_at"] = "done", Q.now_iso()
                r["result"], r["note"] = entry[0], Q.clean(entry[1])
        return rows, 0
    Q.with_queue(queue, fn)


def _hand_over(out, finals):
    """Give manual.tsv the blocked and denied rows an earlier run logged in outcomes.tsv but was stopped before it
    handed to a person. `finals` are manual rows; an id that already has the same result and url there is left."""
    if not finals:
        return
    try:
        with open(inside(out, "manual.tsv"), encoding="utf-8") as fh:  # skipcq: PTC-W6004 - a command line tool reads the log its user names
            cells = [line.rstrip("\n").split("\t") for line in fh]  # as written: a quote in a name is only a quote
    except FileNotFoundError:  # no manual log yet
        cells = []
    there = {(row[0], row[3], row[5]) for row in cells if len(row) >= 6}
    missing = [row for row in finals if (row[0], row[3], row[5]) not in there]
    if missing:
        _append_rows(out, "manual.tsv", "id\tperson\tsource\tresult\tstatus\turl", missing)


def _last_urls(out_dir):
    """Last recorded URL per task id in out_dir/outcomes.tsv, or {} when no log exists yet."""
    urls = {}
    try:
        with open(os.path.join(out_dir, "outcomes.tsv"), encoding="utf-8") as fh:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
            for row in list(csv.reader(fh, delimiter="\t"))[1:]:
                if len(row) >= 5 and row[4]:
                    urls[row[0]] = row[4]
    except FileNotFoundError:
        pass
    return urls


class LeavesOut(ValueError):
    """A file this run would write is, through a link, outside --out."""


def inside(out, name):
    """OUT/name, the path of a file this run writes. A link under --out (the file itself, or --out's own
    folders) can name a file anywhere, and writing through it would replace that file: refused."""
    path = os.path.join(out, name)
    root, real = os.path.realpath(out), os.path.realpath(path)
    if os.path.commonpath([root, real]) != root:
        raise LeavesOut("%s is a link that leaves %s (it names %s): nothing is written" % (path, out, real))
    return path


def _read_queue_rows(path):
    """Read a queue file, refusing another table or wider rows before any work begins."""
    text = Q.read_text(path)
    problem = Q.save_problem(text)
    if problem:  # before any request: another table is never read as a queue with nothing to do
        raise Q.QueueFileError("%s: %s" % (path, problem))
    return Q.parse_rows(text)


def adopt(queue, src, out):
    """Pages a person saved by hand (a browser the person drives, one captcha solved by that person) for tasks
    that came back blocked: SRC/<task id>.html (or .xml, .json, .txt, .pdf) is copied to OUT/<task id>.<ext>, and the
    task is open again with a note saying how the page came. Returns the ids taken."""
    got = {}
    for r in _read_queue_rows(queue):
        if r["status"] == "done" and r["result"] in ("blocked", "denied"):
            if not Q.id_is_file_name(r["id"]):
                print("gwt-batch: task id %r cannot name a file: not adopted" % r["id"], file=sys.stderr)
                continue
            for ext in ("html", "xml", "json", "txt", "pdf"):
                f = os.path.join(src, "%s.%s" % (r["id"], ext))
                if os.path.isfile(f):
                    got[r["id"]] = f
                    break
    if not got:
        return []
    for name in ["outcomes.tsv"] + [os.path.basename(f) for f in got.values()]:
        inside(out, name)  # before the queue changes and before any page is copied
    reopened = []
    adopted_rows = []
    prev_urls = _last_urls(out)

    def fn(rows):
        for r in rows:
            if r["id"] in got and r["status"] == "done" and r["result"] in ("blocked", "denied"):
                os.makedirs(out, exist_ok=True)
                name = os.path.basename(got[r["id"]])
                target = inside(out, name)
                if not (os.path.exists(target) and os.path.samefile(got[r["id"]], target)):
                    shutil.copyfile(got[r["id"]], target)  # --adopt DIR --out DIR: the page is already in place
                r["status"], r["result"], r["done_at"] = "open", "", ""
                r["note"] = Q.clean("pagina guardada a mano (%s); antes: %s" % (name, r["note"]))
                reopened.append(r["id"])
                adopted_rows.append((r["id"], r["source"], f"adopted ({name})", "adopted", prev_urls.get(r["id"], ""), ""))
        if adopted_rows:  # before the queue is saved: a log that refuses the row leaves the tasks closed, to adopt again
            _append_rows(out, "outcomes.tsv", "id\tsource\tstatus\tresult\turl\tpaused_hosts", adopted_rows)
        return rows, 0
    Q.with_queue(queue, fn)
    return sorted(reopened)


def _fetch_all(a, todo, polite):
    """Fetch each task's page, politely, logging every outcome as it happens. Returns the closing counts."""
    out_path, man_path = os.path.join(a.out, "outcomes.tsv"), os.path.join(a.out, "manual.tsv")
    manual, marks, failed = [], {}, 0
    for r, t, url in todo:
        before_blocked = set(polite.blocked)
        if Q.id_is_file_name(r["id"]):
            status, body = polite.fetch(url, t["delay"])
        else:  # OUT/<task id>.html would land outside --out: nothing is asked and nothing is written
            status, body = "error task id cannot name a file", b""
        paused_hosts = ",".join(sorted(polite.blocked - before_blocked))
        if body:
            with open(inside(a.out, f"{r['id']}.html"), "wb") as fh:  # skipcq: PTC-W6004 - a command line tool writes in the directory its user names
                fh.write(body)
        print(f"{r['id']}\t{r['source']}\t{status}\t{len(body)} bytes\t{url}")
        res = outcome(status)
        _append_rows(a.out, "outcomes.tsv", "id\tsource\tstatus\tresult\turl\tpaused_hosts",
                     [(r["id"], r["source"], status, res or ("ok" if body else "error"), url, paused_hosts)])
        if not res and not body:
            failed += 1
        if res:
            mrow = (r["id"], r["person_label"], r["source"], res, status, url)
            _append_rows(a.out, "manual.tsv", "id\tperson\tsource\tresult\tstatus\turl", [mrow])
            manual.append(mrow)
            entry = (res, f"{res}: {status} ({url})", _task_identity(r))
            marks[r["id"]] = entry
            if a.mark:
                mark(a.queue, {r["id"]: entry})
    if manual:
        print(f"gwt-batch: {len(manual)} task(s) need a person (captcha, block or robots): see {man_path}", file=sys.stderr)
    if failed:
        print(f"gwt-batch: {failed} fetch(es) gave no usable page (error, bad body): they stay open, see {out_path}", file=sys.stderr)
    return marks


def _prepare_out(a):
    """The --out directory for a fetch: fresh logs for a plain run, kept ones with --resume."""
    os.makedirs(a.out, exist_ok=True)
    if a.resume:
        return _resume_ids(a.out)
    for name in ("outcomes.tsv", "manual.tsv"):  # a plain run starts its logs fresh
        if os.path.exists(os.path.join(a.out, name)):
            os.remove(os.path.join(a.out, name))
    return {}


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
    p.add_argument("--resume", action="store_true", help="skip tasks an earlier run in --out already finished (saved page or final state) and append to its logs")
    a = p.parse_args(argv)
    if a.limit < 0 or not math.isfinite(a.delay) or a.delay < 0:
        p.error("limit and delay must be finite and nonnegative")
    try:
        return run(p, a)
    except (Q.QueueFileError, LeavesOut) as e:
        print("gwt-batch: %s" % e, file=sys.stderr)
        return 2


def run(p, a):
    """The command itself; main turns a queue file that cannot be read or saved into one line and exit 2."""
    if a.adopt:
        ids = adopt(a.queue, a.adopt, a.out)
        print("gwt-batch: %d blocked task(s) now have a page saved by hand and are open again: %s" % (len(ids), " ".join(ids) or "-"))
        return 0 if ids else 1
    if not a.templates:
        p.error("--templates is required (or use --adopt)")
    try:
        templates = load_templates(a.templates)
    except (OSError, ValueError, KeyError, csv.Error) as e:
        print("gwt-batch: %s" % e, file=sys.stderr)
        return 2
    todo = tasks(_read_queue_rows(a.queue), templates, a.source, 0 if a.fetch and a.resume else a.limit)
    if not todo:
        print("gwt-batch: no open task has a template", file=sys.stderr)
        return 1
    polite = Polite(a.delay)
    if a.fetch:
        for name in ["outcomes.tsv", "manual.tsv"] + [f"{r['id']}.html" for r, _t, _url in todo if Q.id_is_file_name(r["id"])]:
            inside(a.out, name)  # first of all: before a log is deleted or read, a task is marked or a page is asked for
        try:
            skip = _prepare_out(a)
            polite.blocked |= _paused_hosts(a.out) if a.resume else set()
            _hand_over(a.out, [(r["id"], r["person_label"], r["source"], skip[r["id"]][0], skip[r["id"]][2], url)
                               for r, _t, url in todo if r["id"] in skip and skip[r["id"]][1] == url
                               and skip[r["id"]][0] in ("blocked", "denied")])
        except (OSError, ValueError) as e:
            print("gwt-batch: %s" % e, file=sys.stderr)
            return 2
        if skip:
            if a.mark:
                replay = {r["id"]: (skip[r["id"]][0], f"{skip[r['id']][0]}: {skip[r['id']][2]} ({url})", _task_identity(r))
                          for r, t, url in todo
                          if r["id"] in skip and skip[r["id"]][1] == url and skip[r["id"]][0] in ("blocked", "denied")}
                if replay:
                    mark(a.queue, replay)
            before = len(todo)
            todo = [(r, t, url) for r, t, url in todo
                    if not (r["id"] in skip and (skip[r["id"]][1] == url or (skip[r["id"]][0] == "adopted" and not skip[r["id"]][1])))]
            print(f"gwt-batch: {before - len(todo)} task(s) already finished in {a.out}: skipped", file=sys.stderr)
        if a.limit:
            todo = todo[:a.limit]
        _fetch_all(a, todo, polite)
    else:
        for r, t, url in todo:
            print(f"{r['id']}\t{r['source']}\t{url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
