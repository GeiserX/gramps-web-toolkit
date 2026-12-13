import http.server, io, os, sys, tempfile, threading, unittest
from unittest.mock import patch
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_batch as B
import gwt_queue as Q

HITS = []


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        HITS.append(self.path)
        if self.path == "/robots.txt":
            body = b"User-agent: *\nDisallow: /private\n"
        elif self.path.startswith("/private"):
            body = b"no"
        elif "limit" in self.path:
            self.send_response(429); self.end_headers(); return
        elif "jsonerr" in self.path:
            body = b'{"error":"a quoted string is empty"}'
        elif "htmlerr" in self.path:
            body = b"<html><head><title>404 Not Found</title></head><body>x</body></html>"
        elif "emptybody" in self.path:
            body = b""
        elif "captcha" in self.path:
            body = b"<html>please solve the CAPTCHA</html>"
        elif self.path.startswith("/redir-private"):
            self.send_response(302)
            self.send_header("Location", "/private")
            self.end_headers()
            return
        elif self.path.startswith("/redir-retry"):
            self.send_response(302)
            self.send_header("Location", "/ok")
            self.send_header("Retry-After", "45")
            self.end_headers()
            return
        else:
            body = b"<html>result</html>"
        self.send_response(200); self.end_headers(); self.wfile.write(body)


class OfflineBatchTest(unittest.TestCase):
    def test_robots_refusal_stops_the_host(self):
        for code in (401, 403, 429):
            polite = B.Polite()
            url = "https://x.example/search"
            error = B.urllib.error.HTTPError(url, code, "blocked", {}, None)
            with self.subTest(code=code), patch.object(B.urllib.request, "urlopen", side_effect=error) as get:
                self.assertEqual(B.outcome(polite.fetch(url, 0)[0]), "blocked")
                self.assertEqual(B.outcome(polite.fetch(url, 0)[0]), "blocked")
                get.assert_called_once()
                self.assertEqual(get.call_args.args[0].selector, "/robots.txt")

    def test_open_task_scheduled_for_later_is_not_due(self):
        row = Q.new_row([], "P1", source="a", next_at="2999-01-01")
        self.assertEqual(B.tasks([row], {"a": {"url": "https://x.example/{query}"}}), [])

    def test_invalid_template_delays(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "templates.tsv")
            for delay in ("nan", "inf", "-1"):
                with open(path, "w") as f:
                    f.write(f"source\turl\tdelay\na\thttps://x.example/{{query}}\t{delay}\n")
                with self.subTest(delay=delay), self.assertRaises(ValueError):
                    B.load_templates(path)

    def test_resume_applies_limit_to_unfinished_tasks(self):
        with tempfile.TemporaryDirectory() as folder:
            queue = os.path.join(folder, "queue.tsv")
            templates = os.path.join(folder, "sources.tsv")
            Q.write_rows(queue, [Q.new_row([], f"P{i}", source="a", query=f"query{i}", task_id=f"q{i}")
                                 for i in range(1, 4)])
            with open(templates, "w") as f:
                f.write("source\turl\na\thttps://x.example/{query}\n")
            args = ["--queue", queue, "--templates", templates, "--fetch", "--out", folder, "--limit", "1"]
            with patch.object(B.Polite, "fetch", return_value=("ok", b"page")) as fetch, \
                    redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(B.main(args), 0)
                self.assertEqual(B.main(args + ["--resume"]), 0)
                self.assertEqual([c.args[0] for c in fetch.call_args_list],
                                 ["https://x.example/query1", "https://x.example/query2"])



class Answer:
    """A synthetic urlopen answer: a body and its headers."""

    def __init__(self, body=b"", headers=None):
        self.body, self.headers = body, headers or {}

    def read(self):
        return self.body


def site(pages):
    """A synthetic urlopen: robots.txt allows everything unless `pages` says otherwise; `pages` maps a path to an
    Answer or an HTTP error code, or to (code, headers). Records the paths asked for in `site.hits`."""
    hits = []

    def urlopen(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else req
        path = B.urllib.parse.urlsplit(url).path
        hits.append(B.urllib.parse.urlsplit(url).netloc + path)
        got = pages.get(path, Answer(b"" if path == "/robots.txt" else b"<html>result</html>"))
        if isinstance(got, Answer):
            return got
        code, headers = got if isinstance(got, tuple) else (got, {})
        raise B.urllib.error.HTTPError(url, code, "no", headers, None)
    urlopen.hits = hits
    return urlopen


class PauseTest(unittest.TestCase):
    """401 and any Retry-After leave the host alone, as 403 and 429 do; synthetic answers only, no network."""

    def fetch_twice(self, pages, path="/search"):
        get = site(pages)
        polite = B.Polite()
        with patch.object(B.urllib.request, "urlopen", get):
            first = polite.fetch("https://x.example" + path, 0)
            second = polite.fetch("https://x.example/other", 0)
        return first, second, get.hits

    def test_a_401_pauses_the_host(self):
        (status, body), second, hits = self.fetch_twice({"/search": 401})
        self.assertEqual((status, body, B.outcome(status)), ("http 401", b"", "blocked"))
        self.assertEqual(second[0], "skipped (host blocked this run)")
        self.assertEqual(hits, ["x.example/robots.txt", "x.example/search"])

    def test_any_error_with_retry_after_pauses_the_host(self):
        for code in (500, 503, 404):
            with self.subTest(code=code):
                (status, _), second, hits = self.fetch_twice({"/search": (code, {"Retry-After": "120"})})
                self.assertEqual(status, "http %d (Retry-After 120)" % code)
                self.assertEqual(B.outcome(status), "blocked")
                self.assertEqual(second[0], "skipped (host blocked this run)")
                self.assertNotIn("x.example/other", hits)

    def test_an_error_without_retry_after_does_not_pause(self):
        (status, _), second, _ = self.fetch_twice({"/search": 503})
        self.assertEqual((status, B.outcome(status)), ("http 503", ""))
        self.assertEqual(second[0], "ok")

    def test_a_page_with_retry_after_is_kept_but_the_host_is_paused(self):
        (status, body), second, hits = self.fetch_twice({"/search": Answer(b"<html>result</html>", {"Retry-After": "60"})})
        self.assertEqual(body, b"<html>result</html>")
        self.assertTrue(status.startswith("ok (Retry-After 60"))
        self.assertEqual(B.outcome(status), "")
        self.assertEqual(second[0], "skipped (host blocked this run)")
        self.assertNotIn("x.example/other", hits)

    def test_a_bad_body_with_retry_after_is_blocked(self):
        (status, body), second, _ = self.fetch_twice({"/search": Answer(b"", {"Retry-After": "5"})})
        self.assertEqual((body, B.outcome(status)), (b"", "blocked"))
        self.assertEqual(second[0], "skipped (host blocked this run)")

    def test_robots_with_retry_after_pauses_the_host(self):
        for answer in (Answer(b"", {"Retry-After": "30"}), (503, {"Retry-After": "30"})):
            with self.subTest(answer=answer):
                (status, _), second, hits = self.fetch_twice({"/robots.txt": answer})
                self.assertEqual(B.outcome(status), "blocked")
                self.assertEqual(second[0], "skipped (host blocked this run)")
                self.assertEqual(hits, ["x.example/robots.txt"])

    def test_resume_keeps_paused_hosts_alone_and_retries_other_errors(self):
        with tempfile.TemporaryDirectory() as folder:
            queue, templates = os.path.join(folder, "queue.tsv"), os.path.join(folder, "sources.tsv")
            # x errs, then says 401 (paused by a blocked result); z errs, then sends a page with Retry-After (paused by
            # the header alone); w errs, then answers 503 with Retry-After; y only errs and is tried again
            rows = [("x", "err1", "q1"), ("x", "stop", "q2"), ("y", "err2", "q3"), ("z", "err3", "q4"), ("z", "page", "q5"),
                    ("w", "err4", "q6"), ("w", "later", "q7")]
            Q.write_rows(queue, [Q.new_row([], f"P{i}", source=src, query=qu, task_id=tid, priority=9 - i)
                                 for i, (src, qu, tid) in enumerate(rows)])
            with open(templates, "w") as f:
                f.write("source\turl\tdelay\n" + "".join(f"{h}\thttps://{h}.example/{{query}}\t0\n" for h in "xyzw"))
            pages = {"/err1": 500, "/stop": 401, "/err2": 500, "/err3": 500,
                     "/page": Answer(b"<html>result</html>", {"Retry-After": "60"}),
                     "/err4": 500, "/later": (503, {"Retry-After": "600"})}
            args = ["--queue", queue, "--templates", templates, "--fetch", "--out", folder]
            first = site(pages)
            with patch.object(B.urllib.request, "urlopen", first), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(B.main(args), 0)
            self.assertEqual([h for h in first.hits if not h.endswith("robots.txt")],
                             ["x.example/err1", "x.example/stop", "y.example/err2", "z.example/err3", "z.example/page",
                              "w.example/err4", "w.example/later"])
            again = site({})  # every host would answer now: the resumed run still must not ask the paused ones
            out = io.StringIO()
            with patch.object(B.urllib.request, "urlopen", again), redirect_stdout(out), redirect_stderr(io.StringIO()):
                self.assertEqual(B.main(args + ["--resume"]), 0)
            self.assertEqual([h for h in again.hits if not h.endswith("robots.txt")], ["y.example/err2"])
            status = {l.split("\t")[0]: l.split("\t")[2] for l in out.getvalue().splitlines()}
            self.assertEqual(status, {"q1": "skipped (host blocked this run)", "q3": "ok",
                                      "q4": "skipped (host blocked this run)", "q6": "skipped (host blocked this run)"})

class BatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        HITS.clear()
        self.d = tempfile.TemporaryDirectory()
        self.q = os.path.join(self.d.name, "cola.tsv")
        self.t = os.path.join(self.d.name, "t.tsv")

    def tearDown(self):
        self.d.cleanup()

    def queue(self, *rows):
        Q.write_rows(self.q, [Q.new_row([], "P%d" % i, "Ana %d" % i, source=s, query=qu, priority=pr)
                              | {"id": "q%d" % i} for i, (s, qu, pr) in enumerate(rows, 1)])

    def templates(self, *rows):
        open(self.t, "w").write("source\turl\tdelay\n" + "".join("%s\t%s\t0\n" % r for r in rows))

    def run_(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = B.main(["--queue", self.q, "--templates", self.t, *argv])
        return code, out.getvalue(), err.getvalue()

    def test_urls_are_built_by_priority_for_sources_that_have_a_template(self):
        self.queue(("a", "ana velande 1850", 1), ("a", "luis 1900", 9), ("nope", "x", 5))
        self.templates(("a", "https://x.example/s?q={query}"))
        code, out, _ = self.run_()
        self.assertEqual(code, 0)
        self.assertEqual([l.split("\t")[0] for l in out.splitlines()], ["q2", "q1"])
        self.assertIn("q=ana+velande+1850", out)
        self.assertEqual(HITS, [])  # printing fetches nothing

    def test_fetch_saves_pages_respects_robots_and_stops_on_a_block(self):
        self.queue(("a", "one", 9), ("a", "two", 8), ("b", "x", 7), ("c", "y", 6), ("c", "z", 5))
        self.templates(("a", self.base + "/private?q={query}"), ("b", self.base + "/ok?q={query}"),
                       ("c", self.base + "/limit?q={query}"))
        code, out, _ = self.run_("--fetch", "--out", os.path.join(self.d.name, "raw"))
        lines = {l.split("\t")[0]: l.split("\t")[2] for l in out.splitlines()}
        self.assertEqual(lines["q1"], "skipped (robots.txt)")
        self.assertEqual(lines["q3"], "ok")
        self.assertTrue(os.path.exists(os.path.join(self.d.name, "raw", "q3.html")))
        self.assertEqual(lines["q4"], "http 429")
        self.assertEqual(lines["q5"], "skipped (host blocked this run)")
        self.assertEqual(sum(1 for h in HITS if h.startswith("/limit")), 1)  # one try, then left alone
        self.assertFalse(any(h.startswith("/private") for h in HITS))

    def test_captcha_page_blocks_the_host(self):
        self.queue(("a", "captcha one", 9), ("a", "two", 8))
        self.templates(("a", self.base + "/captcha?q={query}"))
        _, out, _ = self.run_("--fetch", "--out", os.path.join(self.d.name, "raw"))
        self.assertIn("blocked (captcha", out)
        self.assertIn("skipped (host blocked", out)

    def test_blocked_is_listed_and_marked_not_confused_with_none(self):
        self.queue(("a", "captcha one", 9), ("a", "two", 8), ("b", "x", 7), ("c", "y", 6))
        self.templates(("a", self.base + "/captcha?q={query}"), ("b", self.base.replace("127.0.0.1", "localhost") + "/ok?q={query}"),
                       ("c", self.base.replace("127.0.0.1", "localhost") + "/private?q={query}"))
        raw = os.path.join(self.d.name, "raw")
        _, _, err = self.run_("--fetch", "--out", raw, "--mark")
        self.assertIn("3 task(s)", err)
        manual = open(os.path.join(raw, "manual.tsv")).read().splitlines()
        self.assertEqual(sorted(l.split("\t")[0] for l in manual[1:]), ["q1", "q2", "q4"])
        rows = {r["id"]: r for r in Q.read_file(self.q)}
        self.assertEqual((rows["q1"]["status"], rows["q1"]["result"]), ("done", "blocked"))
        self.assertEqual(rows["q2"]["result"], "blocked")
        self.assertEqual(rows["q4"]["result"], "denied")
        self.assertEqual(rows["q3"]["status"], "open")  # a page that came back is the reader's call
        self.assertIn("captcha", rows["q1"]["note"])
        self.assertIn("ok", open(os.path.join(raw, "outcomes.tsv")).read())

    def test_a_200_that_is_an_error_is_not_ok_and_the_task_stays_open(self):
        self.queue(("a", "x", 9), ("b", "x", 8), ("c", "x", 7), ("d", "ana", 6))
        h = self.base.replace("127.0.0.1", "localhost")
        self.templates(("a", self.base + "/jsonerr?q={query}"), ("b", h + "/htmlerr?q={query}"),
                       ("c", self.base + "/emptybody?q={query}"), ("d", h + "/fine?q={query}"))
        raw = os.path.join(self.d.name, "raw")
        _, out, err = self.run_("--fetch", "--out", raw, "--mark")
        st = {l.split("\t")[0]: l.split("\t")[2] for l in out.splitlines()}
        self.assertTrue(st["q1"].startswith("bad body (json error"))
        self.assertTrue(st["q2"].startswith("bad body (error page"))
        self.assertTrue(st["q3"].startswith("bad body (empty"))
        self.assertEqual(st["q4"], "ok")
        self.assertFalse(any(os.path.exists(os.path.join(raw, "q%d.html" % i)) for i in (1, 2, 3)))
        self.assertIn("3 fetch(es)", err)
        self.assertTrue(all(r["status"] == "open" for r in Q.read_file(self.q) if r["id"] != "q4") )
        self.assertEqual(sum(1 for l in open(os.path.join(raw, "outcomes.tsv")) if "\terror\t" in l), 3)

    def test_a_page_saved_by_hand_reopens_a_blocked_task(self):
        self.queue(("a", "captcha one", 9), ("a", "two", 8))
        self.templates(("a", self.base + "/captcha?q={query}"))
        raw = os.path.join(self.d.name, "raw")
        self.run_("--fetch", "--out", raw, "--mark")
        hand = os.path.join(self.d.name, "hand")
        os.makedirs(hand)
        open(os.path.join(hand, "q1.xml"), "w").write("<r>by hand</r>")
        open(os.path.join(hand, "q9.html"), "w").write("no task")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = B.main(["--queue", self.q, "--adopt", hand, "--out", raw])
        self.assertEqual(code, 0)
        self.assertIn("q1", out.getvalue())
        rows = {r["id"]: r for r in Q.read_file(self.q)}
        self.assertEqual((rows["q1"]["status"], rows["q1"]["result"]), ("open", ""))
        self.assertIn("a mano", rows["q1"]["note"])
        self.assertEqual(rows["q2"]["result"], "blocked")  # no page for it
        self.assertEqual(open(os.path.join(raw, "q1.xml")).read(), "<r>by hand</r>")
        self.assertFalse(os.path.exists(os.path.join(raw, "q9.html")))
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(B.main(["--queue", self.q, "--adopt", hand, "--out", raw]), 1)  # nothing left to adopt

    def test_without_mark_the_queue_is_untouched(self):
        self.queue(("a", "captcha one", 9))
        self.templates(("a", self.base + "/captcha?q={query}"))
        self.run_("--fetch", "--out", os.path.join(self.d.name, "raw"))
        self.assertEqual(Q.read_file(self.q)[0]["status"], "open")

    def test_resume_skips_finished_tasks_and_retries_errors(self):
        self.queue(("a", "one", 9), ("a", "jsonerr two", 8))
        self.templates(("a", self.base + "/{query}"))
        raw = os.path.join(self.d.name, "raw")
        code, _, _ = self.run_("--fetch", "--out", raw)
        self.assertEqual(code, 0)
        self.assertEqual(sum(1 for h in HITS if h == "/one"), 1)
        self.assertEqual(sum(1 for h in HITS if "jsonerr" in h), 1)
        code, _, err = self.run_("--fetch", "--out", raw, "--resume")
        self.assertEqual(code, 0)
        self.assertIn("1 task(s) already finished", err)
        self.assertEqual(sum(1 for h in HITS if h == "/one"), 1)      # a saved page is not fetched again
        self.assertEqual(sum(1 for h in HITS if "jsonerr" in h), 2)  # an error is tried again
        rows = open(os.path.join(raw, "outcomes.tsv")).read().splitlines()
        self.assertEqual([r.split("\t")[0] for r in rows[1:]], ["q1", "q2", "q2"])

    def test_resume_with_everything_done_fetches_nothing(self):
        self.queue(("a", "one", 9))
        self.templates(("a", self.base + "/{query}"))
        raw = os.path.join(self.d.name, "raw")
        self.run_("--fetch", "--out", raw)
        hits = list(HITS)
        code, _, err = self.run_("--fetch", "--out", raw, "--resume")
        self.assertEqual(code, 0)
        self.assertIn("1 task(s) already finished", err)
        self.assertEqual(HITS, hits)

    def test_a_plain_rerun_starts_its_logs_fresh(self):
        self.queue(("a", "one", 9))
        self.templates(("a", self.base + "/{query}"))
        raw = os.path.join(self.d.name, "raw")
        self.run_("--fetch", "--out", raw)
        self.run_("--fetch", "--out", raw)
        rows = open(os.path.join(raw, "outcomes.tsv")).read().splitlines()
        self.assertEqual([r.split("\t")[0] for r in rows[1:]], ["q1"])
        self.assertEqual(sum(1 for h in HITS if h == "/one"), 2)  # without --resume it is fetched again

    def test_bad_template_exits_2_and_no_task_exits_1(self):
        self.queue(("a", "q", 1))
        open(self.t, "w").write("source\turl\na\tftp://x/{query}\n")
        self.assertEqual(self.run_()[0], 2)
        self.templates(("zzz", "https://x.example/?q={query}"))
        self.assertEqual(self.run_()[0], 1)

    def test_a_template_without_delay_defaults_to_eight_seconds(self):
        open(self.t, "w").write("source\turl\na\thttps://x.example/?q={query}\n")
        self.assertEqual(B.load_templates(self.t)["a"]["delay"], 8.0)

    def test_delay_is_kept_between_requests_to_one_host(self):
        slept = []
        t = [0.0]
        pol = B.Polite(sleep=lambda s: (slept.append(s), t.__setitem__(0, t[0] + s)), clock=lambda: t[0])
        pol.fetch(self.base + "/ok?q=1", 5)
        pol.fetch(self.base + "/ok?q=2", 5)
        self.assertEqual(len(slept), 2)
        self.assertAlmostEqual(slept[0], 5)
        self.assertAlmostEqual(slept[1], 5)

    def test_malformed_template_url_exits_2(self):
        self.queue(("a", "q", 1))
        open(self.t, "w").write("source\turl\na\thttps://[/{query}\n")
        self.assertEqual(self.run_()[0], 2)

    def test_robots_temporary_error_is_retryable_not_denied(self):
        pages = {"/robots.txt": 503}
        get = site(pages)
        pol = B.Polite()
        with patch.object(B.urllib.request, "urlopen", get):
            status, body = pol.fetch("https://x.example/search", 0)
            self.assertEqual((body, B.outcome(status)), (b"", ""))
            self.assertNotIn("x.example/search", get.hits)
            pages["/robots.txt"] = Answer(b"")
            status2, body2 = pol.fetch("https://x.example/search", 0)
            self.assertEqual(status2, "ok")
            self.assertTrue(body2)

    def test_redirect_to_disallowed_or_with_retry_after_is_checked_before_following(self):
        pol = B.Polite()
        status, body = pol.fetch(self.base + "/redir-private", 0)
        self.assertEqual((status, body), ("skipped (robots.txt)", b""))
        self.assertFalse(any(h.startswith("/private") for h in HITS))
        pol2 = B.Polite()
        status2, body2 = pol2.fetch(self.base + "/redir-retry", 0)
        self.assertEqual(status2, "http 302 (Retry-After 45)")
        self.assertEqual((body2, B.outcome(status2)), (b"", "blocked"))
        self.assertFalse(any(h == "/ok" for h in HITS))

    def test_incomplete_read_is_retryable_error_and_batch_continues(self):
        class Partial(Answer):
            def read(self):
                raise B.http.client.IncompleteRead(b"ab", 3)

        self.queue(("a", "first", 9), ("a", "second", 8))
        self.templates(("a", "https://x.example/{query}"))
        raw = os.path.join(self.d.name, "raw")
        pages = {"/first": Partial(), "/second": Answer(b"<html>result</html>")}
        with patch.object(B.urllib.request, "urlopen", site(pages)):
            code, out, _ = self.run_("--fetch", "--out", raw)
        self.assertEqual(code, 0)
        st = {l.split("\t")[0]: l.split("\t")[2] for l in out.splitlines()}
        self.assertTrue(st["q1"].startswith("error "))
        self.assertEqual(st["q2"], "ok")
        self.assertFalse(os.path.exists(os.path.join(raw, "q1.html")))
        self.assertTrue(os.path.exists(os.path.join(raw, "q2.html")))
        # robots.txt IncompleteRead is also a retryable error
        pol = B.Polite()
        with patch.object(B.urllib.request, "urlopen", site({"/robots.txt": Partial()})):
            status, body = pol.fetch("https://x.example/search", 0)
        self.assertEqual((body, B.outcome(status)), (b"", ""))
        self.assertTrue(status.startswith("error robots.txt"))

    def test_resume_fetches_task_when_url_changed(self):
        self.queue(("a", "old", 9))
        self.templates(("a", self.base + "/{query}"))
        raw = os.path.join(self.d.name, "raw")
        self.run_("--fetch", "--out", raw)
        # Update the open row's query while keeping the same id
        rows = Q.read_file(self.q)
        rows[0]["query"] = "new"
        Q.write_rows(self.q, rows)
        code, out, _ = self.run_("--fetch", "--out", raw, "--resume")
        self.assertEqual(code, 0)
        self.assertIn("/new", out)
        self.assertIn("/new", HITS)

    def test_mark_leaves_changed_open_task_open(self):
        self.queue(("a", "old", 9))
        rows = Q.read_file(self.q)
        ident = B._task_identity(rows[0])
        rows[0]["query"] = "new"
        Q.write_rows(self.q, rows)
        B.mark(self.q, {"q1": ("blocked", "blocked: old", ident)})
        self.assertEqual(Q.read_file(self.q)[0]["status"], "open")
        B.mark(self.q, {"q1": ("blocked", "blocked: new", B._task_identity(rows[0]))})
        self.assertEqual(Q.read_file(self.q)[0]["status"], "done")

    def test_adopt_preserves_row_claimed_before_lock(self):
        self.queue(("a", "captcha one", 9))
        self.templates(("a", self.base + "/captcha?q={query}"))
        raw = os.path.join(self.d.name, "raw")
        self.run_("--fetch", "--out", raw, "--mark")
        hand = os.path.join(self.d.name, "hand")
        os.makedirs(hand)
        open(os.path.join(hand, "q1.html"), "w").write("<html>saved</html>")
        orig_with_queue = Q.with_queue

        def claim_before_callback(path, fn):
            rows = Q.read_file(path)
            rows[0]["status"], rows[0]["result"], rows[0]["lane"], rows[0]["token"] = "claimed", "", "L1", "tok1"
            Q.write_rows(path, rows)
            return orig_with_queue(path, fn)

        with patch.object(Q, "with_queue", side_effect=claim_before_callback):
            ids = B.adopt(self.q, hand, raw)
        self.assertEqual(ids, [])
        row = Q.read_file(self.q)[0]
        self.assertEqual((row["status"], row["token"]), ("claimed", "tok1"))

    def test_resume_with_mark_replays_saved_final_outcomes_without_refetching(self):
        self.queue(("a", "captcha one", 9), ("a", "two", 8))
        self.templates(("a", self.base + "/captcha?q={query}"))
        raw = os.path.join(self.d.name, "raw")
        self.run_("--fetch", "--out", raw)  # unmarked first run
        self.assertEqual(Q.read_file(self.q)[0]["status"], "open")
        hits_before = list(HITS)
        code, _, _ = self.run_("--fetch", "--out", raw, "--resume", "--mark")
        self.assertEqual(code, 0)
        self.assertEqual(HITS, hits_before)  # paused host was not refetched
        rows = {r["id"]: r for r in Q.read_file(self.q)}
        self.assertEqual((rows["q1"]["status"], rows["q1"]["result"]), ("done", "blocked"))
        self.assertEqual((rows["q2"]["status"], rows["q2"]["result"]), ("done", "blocked"))

    def test_robots_redirect_pauses_responding_host_too(self):
        class _Resp:
            def __init__(self, body, headers=None):
                self._body = body
                self.headers = headers or {}

            def read(self):
                return self._body

        for mode in ("429", "retry-after"):
            polite = B.Polite()
            seen = []

            def fake_open(req, timeout=20):
                seen.append(req.full_url)
                if req.full_url == "https://a.example/robots.txt":
                    raise B.urllib.error.HTTPError(
                        req.full_url, 302, "Found", {"Location": "https://b.example/robots.txt"}, None
                    )
                if req.full_url == "https://b.example/robots.txt":
                    if mode == "429":
                        raise B.urllib.error.HTTPError(req.full_url, 429, "Too Many", {}, None)
                    return _Resp(b"User-agent: *\nAllow: /\n", {"Retry-After": "60"})
                return _Resp(b"<html>ok</html>")

            with self.subTest(mode=mode), patch.object(B.urllib.request, "urlopen", side_effect=fake_open):
                self.assertEqual(B.outcome(polite.fetch("https://a.example/search", 0)[0]), "blocked")
                self.assertIn("a.example", polite.blocked)
                self.assertIn("b.example", polite.blocked)
                st, _ = polite.fetch("https://b.example/search", 0)
                self.assertEqual(st, "skipped (host blocked this run)")
                self.assertEqual(seen, ["https://a.example/robots.txt", "https://b.example/robots.txt"])

    def test_host_key_canonicalizes_case_for_pauses_and_pacing(self):
        class _Resp:
            headers = {}

            def read(self):
                return b"<html>result</html>"

        slept = []
        now = [0.0]
        polite = B.Polite(delay_floor=0.0, sleep=lambda s: (slept.append(s), now.__setitem__(0, now[0] + s)), clock=lambda: now[0])
        with patch.object(B.urllib.request, "urlopen", return_value=_Resp()):
            st1, _ = polite.fetch("https://X.EXAMPLE/one", 5.0)
            st2, _ = polite.fetch("https://x.example/two", 5.0)
        self.assertEqual((st1, st2), ("ok", "ok"))
        self.assertEqual(len(slept), 2)  # robots->page1 and page1->page2 both paced on same canonical host
        polite.blocked.add(B._host_key("https://X.EXAMPLE/one"))
        st3, _ = polite.fetch("https://x.example/three", 0.0)
        self.assertEqual(st3, "skipped (host blocked this run)")

    def test_retry_after_preserved_when_body_read_fails(self):
        class _FailingResp:
            def __init__(self, headers):
                self.headers = headers

            def read(self):
                raise B.http.client.IncompleteRead(b"part")

        class _OkRobots:
            headers = {}

            def read(self):
                return b"User-agent: *\nAllow: /\n"

        polite = B.Polite()
        with patch.object(B.urllib.request, "urlopen", side_effect=[_OkRobots(), _FailingResp({"Retry-After": "60"})]):
            st, body = polite.fetch("https://r.example/page", 0)
        self.assertEqual(body, b"")
        self.assertIn("Retry-After 60", st)
        self.assertEqual(B.outcome(st), "blocked")
        self.assertIn("r.example", polite.blocked)

        polite2 = B.Polite()
        with patch.object(B.urllib.request, "urlopen", side_effect=[_OkRobots(), _FailingResp({})]):
            st2, body2 = polite2.fetch("https://r2.example/page", 0)
        self.assertEqual(body2, b"")
        self.assertEqual(B.outcome(st2), "")  # header-free read failure stays retryable
        self.assertNotIn("r2.example", polite2.blocked)

    def test_benign_captcha_mention_is_not_blocked(self):
        class _Resp:
            headers = {}

            def __init__(self, body):
                self._body = body

            def read(self):
                return self._body

        polite = B.Polite()
        benign = b"<html><body><p>No captcha is required for these results.</p></body></html>"
        with patch.object(B.urllib.request, "urlopen", side_effect=[_Resp(b"User-agent: *\nAllow: /\n"), _Resp(benign)]):
            st, body = polite.fetch("https://ok.example/search", 0)
        self.assertEqual(st, "ok")
        self.assertEqual(body, benign)
        self.assertNotIn("ok.example", polite.blocked)

    def test_resume_stops_when_outcomes_log_unreadable(self):
        self.queue(("a", "one", 9))
        self.templates(("a", self.base + "/{query}"))
        raw = os.path.join(self.d.name, "raw")
        os.makedirs(os.path.join(raw, "outcomes.tsv"))  # directory causes IsADirectoryError on open
        hits_before = list(HITS)
        code, _, err = self.run_("--fetch", "--out", raw, "--resume")
        self.assertEqual(code, 2)
        self.assertTrue(err.strip())
        self.assertEqual(HITS, hits_before)
        with self.assertRaises(OSError):
            B._resume_ids(raw)
        with self.assertRaises(OSError):
            B._paused_hosts(raw)

    def test_paused_hosts_reads_legacy_five_column_outcomes(self):
        raw = os.path.join(self.d.name, "legacy")
        os.makedirs(raw)
        with open(os.path.join(raw, "outcomes.tsv"), "w", encoding="utf-8") as fh:
            fh.write("id\tsource\tstatus\tresult\turl\n")
            fh.write("q1\ta\thttp 429\tblocked\thttps://blocked.example/q1\n")
            fh.write("q2\tb\tok (Retry-After 30: host left alone)\tok\thttps://retry.example/q2\n")
        self.assertEqual(B._paused_hosts(raw), {"blocked.example", "retry.example"})

    def test_adopt_does_not_overwrite_saved_page_when_ineligible(self):
        self.queue(("a", "captcha one", 9))
        self.templates(("a", self.base + "/captcha?q={query}"))
        raw = os.path.join(self.d.name, "raw")
        self.run_("--fetch", "--out", raw, "--mark")
        accepted = os.path.join(raw, "q1.html")
        open(accepted, "w").write("<html>accepted-by-B</html>")
        hand = os.path.join(self.d.name, "hand")
        os.makedirs(hand)
        open(os.path.join(hand, "q1.html"), "w").write("<html>stale-from-A</html>")
        orig_with_queue = Q.with_queue

        def reopen_before_callback(path, fn):
            rows = Q.read_file(path)
            rows[0]["status"], rows[0]["result"], rows[0]["done_at"] = "open", "", ""
            Q.write_rows(path, rows)
            return orig_with_queue(path, fn)

        with patch.object(Q, "with_queue", side_effect=reopen_before_callback):
            ids = B.adopt(self.q, hand, raw)
        self.assertEqual(ids, [])
        self.assertEqual(open(accepted).read(), "<html>accepted-by-B</html>")

    def test_resume_restores_redirected_paused_host(self):
        self.queue(("a", "one", 9), ("b", "two", 8))
        self.templates(("a", "https://a.example/{query}"), ("b", "https://b.example/{query}"))
        raw = os.path.join(self.d.name, "raw")
        calls = []

        class _OkRobots:
            headers = {}

            def read(self):
                return b"User-agent: *\nAllow: /\n"

        def fake_open(req, timeout=20):
            calls.append(req.full_url)
            if req.full_url.endswith("/robots.txt"):
                return _OkRobots()
            if req.full_url == "https://a.example/one":
                raise B.urllib.error.HTTPError(
                    req.full_url, 302, "Found", {"Location": "https://b.example/target"}, None
                )
            if req.full_url == "https://b.example/target":
                raise B.urllib.error.HTTPError(req.full_url, 429, "Too Many", {}, None)
            raise AssertionError(f"unexpected fetch: {req.full_url}")

        with patch.object(B.urllib.request, "urlopen", side_effect=fake_open):
            code1, _, _ = self.run_("--fetch", "--out", raw, "--limit", "1")
            self.assertEqual(code1, 0)
            calls_after_first = list(calls)
            code2, out2, _ = self.run_("--fetch", "--out", raw, "--resume")
            self.assertEqual(code2, 0)
        self.assertEqual(calls, calls_after_first)
        self.assertIn("skipped (host blocked this run)", out2)

    def test_resume_with_mark_does_not_replay_block_after_adopt(self):
        self.queue(("a", "captcha one", 9))
        self.templates(("a", self.base + "/captcha?q={query}"))
        raw = os.path.join(self.d.name, "raw")
        self.run_("--fetch", "--out", raw, "--mark")
        hand = os.path.join(self.d.name, "hand")
        os.makedirs(hand)
        open(os.path.join(hand, "q1.html"), "w").write("<html>manual page</html>")
        self.assertEqual(B.adopt(self.q, hand, raw), ["q1"])
        note_after_adopt = Q.read_file(self.q)[0]["note"]
        hits_before = list(HITS)
        code, _, _ = self.run_("--fetch", "--out", raw, "--resume", "--mark")
        self.assertEqual(code, 0)
        self.assertEqual(HITS, hits_before)
        row = Q.read_file(self.q)[0]
        self.assertEqual(row["status"], "open")
        self.assertEqual(row["note"], note_after_adopt)


if __name__ == "__main__":
    unittest.main()
