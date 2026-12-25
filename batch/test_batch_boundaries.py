"""Pages stay inside --out, a page already in --out is adopted in place, and bad input is one line and exit 2."""
import io, os, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_batch as B
import gwt_queue as Q
from test_gwt_batch import Answer, site


class BatchBoundaryTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.d.name, "work")
        os.makedirs(self.root)
        self.q = os.path.join(self.root, "cola.tsv")
        self.t = os.path.join(self.root, "t.tsv")
        self.raw = os.path.join(self.root, "raw")
        with open(self.t, "w") as f:
            f.write("source\turl\tdelay\na\thttps://x.example/{query}\t0\n")

    def tearDown(self):
        self.d.cleanup()

    def queue(self, *ids, **cells):
        Q.write_rows(self.q, [Q.new_row([], "P%d" % n, "Ana %d" % n, source="a", query="query%d" % n, task_id=i)
                              | cells for n, i in enumerate(ids, 1)])

    def run_(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = B.main(["--queue", self.q, *argv])
        return code, out.getvalue(), err.getvalue()

    def files(self):
        return sorted(os.path.relpath(os.path.join(folder, name), self.d.name)
                      for folder, _, names in os.walk(self.d.name) for name in names)

    def test_a_task_id_with_a_path_never_writes_outside_out(self):
        self.queue("../escaped", "q2")
        with patch.object(B.Polite, "fetch", return_value=("ok", b"page")) as fetch:
            code, out, err = self.run_("--templates", self.t, "--fetch", "--out", self.raw)
        self.assertEqual(code, 0)
        self.assertEqual([c.args[0] for c in fetch.call_args_list], ["https://x.example/query2"])
        self.assertFalse(os.path.exists(os.path.join(self.root, "escaped.html")))
        self.assertTrue(os.path.isfile(os.path.join(self.raw, "q2.html")))
        with open(os.path.join(self.raw, "outcomes.tsv")) as f:
            logged = {line.split("\t")[0]: line.split("\t")[2:4] for line in f.read().splitlines()[1:]}
        self.assertEqual(logged["../escaped"], ["error task id cannot name a file", "error"])
        self.assertEqual(logged["q2"], ["ok", "ok"])
        self.assertIn("1 fetch(es) gave no usable page", err)

    def test_adopt_never_reads_a_page_from_outside_the_folder(self):
        self.queue("../outside", status="done", result="blocked")
        hand = os.path.join(self.root, "hand")
        os.makedirs(hand)
        with open(os.path.join(self.root, "outside.html"), "w") as f:
            f.write("<html>not in hand</html>")
        before = self.files()
        code, _, err = self.run_("--adopt", hand, "--out", self.raw)
        self.assertEqual(code, 1)
        self.assertIn("cannot name a file", err)
        self.assertEqual(self.files(), before)
        self.assertEqual(Q.read_file(self.q)[0]["status"], "done")

    def test_adopt_takes_a_page_saved_straight_into_out(self):
        self.queue("q1", status="done", result="blocked", note="blocked: captcha")
        os.makedirs(self.raw)
        page = os.path.join(self.raw, "q1.html")
        with open(page, "w") as f:
            f.write("<html>saved by hand</html>")
        code, out, _ = self.run_("--adopt", self.raw, "--out", self.raw)
        self.assertEqual(code, 0)
        self.assertIn("q1", out)
        with open(page) as f:
            self.assertEqual(f.read(), "<html>saved by hand</html>")
        row = Q.read_file(self.q)[0]
        self.assertEqual((row["status"], row["result"]), ("open", ""))
        with open(os.path.join(self.raw, "outcomes.tsv")) as f:
            self.assertIn("adopted (q1.html)", f.read())

    def secret(self):
        """A file outside --out that a link under --out names."""
        path = os.path.join(self.root, "secret.txt")
        with open(path, "w") as f:
            f.write("mine")
        return path

    def assert_untouched(self, path, queue_rows):
        with open(path) as f:
            self.assertEqual(f.read(), "mine")
        self.assertEqual([(r["status"], r["result"]) for r in Q.read_file(self.q)], queue_rows)

    def test_fetch_never_writes_a_page_through_a_link_that_leaves_out(self):
        self.queue("q1", "q2")
        os.makedirs(self.raw)
        secret = self.secret()
        os.symlink(secret, os.path.join(self.raw, "q2.html"))
        with patch.object(B.Polite, "fetch", return_value=("ok", b"page")) as fetch:
            code, out, err = self.run_("--templates", self.t, "--fetch", "--out", self.raw)
        self.assertEqual((code, out, fetch.call_count), (2, "", 0))
        self.assertIn("q2.html is a link that leaves", err)
        self.assertEqual(len(err.splitlines()), 1)
        self.assert_untouched(secret, [("open", ""), ("open", "")])
        self.assertFalse(os.path.exists(os.path.join(self.raw, "q1.html")))

    def test_fetch_never_writes_a_log_through_a_link_that_leaves_out(self):
        for log, extra in (("outcomes.tsv", ()), ("manual.tsv", ()), ("outcomes.tsv", ("--resume",))):
            with self.subTest(log=log, extra=extra):
                self.queue("q1")
                os.makedirs(self.raw, exist_ok=True)
                target = os.path.join(self.root, "not-yet.tsv")  # the link names a file that does not exist
                link = os.path.join(self.raw, log)
                os.symlink(target, link)
                with patch.object(B.Polite, "fetch", return_value=("captcha", b"")) as fetch:
                    code, out, err = self.run_("--templates", self.t, "--fetch", "--out", self.raw, *extra)
                self.assertEqual((code, out, fetch.call_count), (2, "", 0))
                self.assertIn(log + " is a link that leaves", err)
                self.assertFalse(os.path.exists(target))
                os.remove(link)

    def test_a_link_made_while_the_run_lasts_is_not_written_through(self):
        self.queue("q1")
        secret = self.secret()

        def fetch(_polite, _url, _delay):
            os.symlink(secret, os.path.join(self.raw, "q1.html"))
            return "ok", b"page"

        with patch.object(B.Polite, "fetch", fetch):
            code, _out, err = self.run_("--templates", self.t, "--fetch", "--out", self.raw)
        self.assertEqual(code, 2)
        self.assertIn("is a link that leaves", err)
        self.assert_untouched(secret, [("open", "")])

    def old_logs(self):
        """The logs an earlier run left in --out, as bytes by name."""
        os.makedirs(self.raw, exist_ok=True)
        logs = {"outcomes.tsv": "id\tsource\tstatus\tresult\turl\tpaused_hosts\nq9\ta\tok\tok\thttps://x.example/q9\t\n",
                "manual.tsv": "id\tperson\tsource\tresult\tstatus\turl\nq8\tAna\ta\tblocked\tcaptcha\thttps://x.example/q8\n"}
        for name, text in logs.items():
            with open(os.path.join(self.raw, name), "w") as f:
                f.write(text)
        return logs

    def test_a_page_link_that_leaves_out_stops_the_run_before_the_earlier_logs_are_deleted(self):
        self.queue("q1", "q2")
        logs, secret = self.old_logs(), self.secret()
        os.symlink(secret, os.path.join(self.raw, "q2.html"))
        with patch.object(B.Polite, "fetch", return_value=("ok", b"page")) as fetch:
            code, out, err = self.run_("--templates", self.t, "--fetch", "--out", self.raw)
        self.assertEqual((code, out, fetch.call_count), (2, "", 0))
        self.assertIn("q2.html is a link that leaves", err)
        for name, text in logs.items():
            with open(os.path.join(self.raw, name)) as f:
                self.assertEqual(f.read(), text)
        self.assert_untouched(secret, [("open", ""), ("open", "")])

    def test_resume_marks_no_task_from_outcomes_that_a_link_brings_from_outside_out(self):
        self.queue("q1")
        os.makedirs(self.raw)
        outside = os.path.join(self.root, "outside.tsv")
        text = "id\tsource\tstatus\tresult\turl\tpaused_hosts\nq1\ta\tblocked (captcha)\tblocked\thttps://x.example/query1\t\n"
        with open(outside, "w") as f:
            f.write(text)
        os.symlink(outside, os.path.join(self.raw, "outcomes.tsv"))
        with patch.object(B.Polite, "fetch", return_value=("captcha", b"")) as fetch:
            code, out, err = self.run_("--templates", self.t, "--fetch", "--out", self.raw, "--resume", "--mark")
        self.assertEqual((code, out, fetch.call_count), (2, "", 0))
        self.assertIn("outcomes.tsv is a link that leaves", err)
        self.assertEqual([(r["status"], r["result"]) for r in Q.read_file(self.q)], [("open", "")])
        with open(outside) as f:
            self.assertEqual(f.read(), text)

    def test_a_log_link_made_while_the_run_lasts_is_not_appended_through(self):
        for log in ("outcomes.tsv", "manual.tsv"):
            with self.subTest(log=log):
                self.queue("q1")
                secret, link = self.secret(), os.path.join(self.raw, log)

                def fetch(_polite, _url, _delay, link=link, secret=secret):
                    os.symlink(secret, link)  # after the run looked at its logs, before it writes one
                    return "blocked (captcha)", b""

                with patch.object(B.Polite, "fetch", fetch):
                    code, _out, err = self.run_("--templates", self.t, "--fetch", "--out", self.raw, "--mark")
                self.assertEqual(code, 2)
                self.assertIn(log + " is a link that leaves", err)
                self.assertEqual(len(err.splitlines()), 1)
                self.assert_untouched(secret, [("open", "")])  # and no task is marked once a log cannot be written
                os.remove(link)

    def test_adopt_never_appends_its_log_through_a_link_made_while_it_runs(self):
        hand, secret = self.adoptable()
        real = Q.with_queue

        def late_link(queue, fn):
            os.symlink(secret, os.path.join(self.raw, "outcomes.tsv"))
            return real(queue, fn)

        with patch.object(Q, "with_queue", late_link):
            code, _out, err = self.run_("--adopt", hand, "--out", self.raw)
        self.assertEqual(code, 2)
        self.assertIn("outcomes.tsv is a link that leaves", err)
        self.assert_untouched(secret, [("done", "blocked")])  # still closed, so the same command can be run again
        os.remove(os.path.join(self.raw, "outcomes.tsv"))
        self.assertEqual(self.run_("--adopt", hand, "--out", self.raw)[0], 0)
        self.assertEqual(Q.read_file(self.q)[0]["status"], "open")
        self.assertEqual(B._resume_ids(self.raw)["q1"][0], "adopted")

    def test_resume_hands_over_a_blocked_task_the_earlier_run_only_logged(self):
        self.queue("q1", "q2", "q3")
        self.old_logs()
        url = "https://x.example/query%d"
        blocked = "q%d\ta\tblocked (captcha)\tblocked\t" + url + "\t\n"
        with open(os.path.join(self.raw, "outcomes.tsv"), "w") as f:
            f.write("id\tsource\tstatus\tresult\turl\tpaused_hosts\n" + "".join(blocked % (n, n) for n in (1, 2)))
        with open(os.path.join(self.raw, "manual.tsv"), "a") as f:
            f.write('q2\t"Ana 2\ta\tblocked\tblocked (captcha)\t' + url % 2 + "\n")  # handed over; a quote in a name
        want = ["q8", "q2", "q1"]
        for _again in range(2):  # the second time there is nothing left to hand over
            with patch.object(B.Polite, "fetch", return_value=("error x", b"")):
                code, _out, err = self.run_("--templates", self.t, "--fetch", "--out", self.raw, "--resume")
            self.assertEqual(code, 0, err)
            with open(os.path.join(self.raw, "manual.tsv")) as f:
                lines = f.read().splitlines()[1:]
            self.assertEqual([line.split("\t")[0] for line in lines], want)
            self.assertEqual(lines[-1].split("\t"), ["q1", "Ana 1", "a", "blocked", "blocked (captcha)", url % 1])

    def test_out_may_itself_be_a_link_and_a_link_may_stay_inside_out(self):
        self.queue("q1", "q2")
        real = os.path.join(self.root, "disk")
        os.makedirs(real)
        os.symlink(real, self.raw)
        with open(os.path.join(real, "kept.html"), "w") as f:
            f.write("old")
        os.symlink(os.path.join(real, "kept.html"), os.path.join(real, "q2.html"))
        with patch.object(B.Polite, "fetch", return_value=("ok", b"page")):
            code, _out, err = self.run_("--templates", self.t, "--fetch", "--out", self.raw)
        self.assertEqual(code, 0, err)
        for name in ("q1.html", "kept.html"):
            with open(os.path.join(real, name), "rb") as f:
                self.assertEqual(f.read(), b"page")

    def adoptable(self):
        self.queue("q1", status="done", result="blocked", note="blocked: captcha")
        hand = os.path.join(self.root, "hand")
        os.makedirs(hand)
        with open(os.path.join(hand, "q1.html"), "w") as f:
            f.write("<html>saved by hand</html>")
        os.makedirs(self.raw)
        return hand, self.secret()

    def test_adopt_never_copies_a_page_through_a_link_that_leaves_out(self):
        for name in ("q1.html", "outcomes.tsv"):
            with self.subTest(link=name):
                if not os.path.exists(self.raw):
                    hand, secret = self.adoptable()
                link = os.path.join(self.raw, name)
                os.symlink(secret, link)
                code, out, err = self.run_("--adopt", hand, "--out", self.raw)
                self.assertEqual((code, out), (2, ""))
                self.assertIn(name + " is a link that leaves", err)
                self.assert_untouched(secret, [("done", "blocked")])
                self.assertEqual(os.listdir(self.raw), [name])
                os.remove(link)

    def test_adopt_checks_the_page_again_when_it_copies_it(self):
        hand, secret = self.adoptable()
        real = Q.with_queue

        def late_link(queue, fn):
            os.symlink(secret, os.path.join(self.raw, "q1.html"))
            return real(queue, fn)

        with patch.object(Q, "with_queue", late_link):
            code, _out, err = self.run_("--adopt", hand, "--out", self.raw)
        self.assertEqual(code, 2)
        self.assertIn("is a link that leaves", err)
        self.assert_untouched(secret, [("done", "blocked")])

    def test_a_broken_http_answer_is_a_retryable_error_not_a_crash(self):
        class Broken(Answer):
            def read(self):
                raise B.http.client.BadStatusLine("x")

        self.queue("q1", "q2")
        with patch.object(B.urllib.request, "urlopen", site({"/query1": Broken()})):
            code, out, _ = self.run_("--templates", self.t, "--fetch", "--out", self.raw)
        self.assertEqual(code, 0)
        status = {line.split("\t")[0]: line.split("\t")[2] for line in out.splitlines()}
        self.assertTrue(status["q1"].startswith("error "), status)
        self.assertEqual(status["q2"], "ok")
        with patch.object(B.urllib.request, "urlopen", site({"/robots.txt": Broken()})):
            status, body = B.Polite().fetch("https://x.example/search", 0)
        self.assertTrue(status.startswith("error robots.txt"), status)
        self.assertEqual(body, b"")

    CRAFTED = "BROKEN\tblocked\thttps://x.example/query1\t\r\nq2\ta\tx\tblocked"

    def crafted(self):
        class Crafted(Answer):
            def read(self):
                raise B.http.client.BadStatusLine(BatchBoundaryTest.CRAFTED)
        return Crafted()

    def test_a_status_line_with_tabs_cannot_close_a_task_on_resume(self):
        want = "BROKEN blocked https://x.example/query1  q2 a x blocked"
        for path, status in (("/query1", "error " + want), ("/robots.txt", "error robots.txt (%s)" % want)):
            with self.subTest(path=path):
                self.queue("q1")
                with patch.object(B.urllib.request, "urlopen", site({path: self.crafted()})):
                    code, out, err = self.run_("--templates", self.t, "--fetch", "--out", self.raw)
                self.assertEqual(code, 0, err)
                self.assertEqual(out, "q1\ta\t%s\t0 bytes\thttps://x.example/query1\n" % status)
                with open(os.path.join(self.raw, "outcomes.tsv")) as f:
                    self.assertEqual(f.read().splitlines()[1:],
                                     ["q1\ta\t%s\terror\thttps://x.example/query1\t" % status])
                self.assertEqual((B._resume_ids(self.raw), B._paused_hosts(self.raw)), ({}, set()))

    def test_a_log_row_stays_one_row_whatever_its_cells_hold(self):
        os.makedirs(self.raw)
        B._append_rows(self.raw, "manual.tsv", "id\tperson", [("q1", "Ana\tq2\r\nq3\n"), ("q4", " Eva ")])
        with open(os.path.join(self.raw, "manual.tsv"), newline="") as f:
            self.assertEqual(f.read(), "id\tperson\nq1\tAna q2  q3 \nq4\t Eva \n")

    def test_a_file_that_is_not_a_queue_is_exit_2_before_any_request(self):
        table = "name\temail\nAna\tana@example.org\n"
        wide = "\t".join(Q.COLUMNS) + "\n" + "\t".join(["q1"] + ["x"] * len(Q.COLUMNS)) + "\n"
        hand = os.path.join(self.d.name, "hand")
        os.makedirs(hand, exist_ok=True)
        for text, why in ((table, "is not the queue header"), (wide, "a queue row has")):
            for argv in (("--templates", self.t),
                         ("--templates", self.t, "--fetch", "--out", self.raw),
                         ("--templates", self.t, "--fetch", "--mark", "--out", self.raw),
                         ("--adopt", hand, "--out", self.raw)):
                with self.subTest(why=why, argv=argv):
                    with open(self.q, "w") as f:
                        f.write(text)
                    with patch.object(B.Polite, "fetch", return_value=("ok", b"page")) as fetch:
                        code, out, err = self.run_(*argv)
                    self.assertEqual((code, out, fetch.call_count), (2, "", 0))
                    self.assertTrue(err.startswith("gwt-batch: " + self.q), err)
                    self.assertIn(why, err)
                    self.assertEqual(len(err.splitlines()), 1)
                    self.assertFalse(os.path.exists(self.raw))
                    with open(self.q) as f:
                        self.assertEqual(f.read(), text)

    def test_a_queue_that_is_not_there_yet_has_no_open_task(self):
        code, out, err = self.run_("--templates", self.t)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("no open task has a template", err)

    def test_a_template_field_too_long_for_the_reader_is_exit_2(self):
        with open(self.t, "w") as f:
            f.write("source\turl\tdelay\na\thttps://x.example/{query}\t0\t" + "x" * 140000 + "\n")
        self.queue("q1")
        code, out, err = self.run_("--templates", self.t)
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("gwt-batch: "), err)
        self.assertEqual(len(err.splitlines()), 1)

    def test_a_queue_that_cannot_be_read_or_saved_is_exit_2(self):
        os.mkdir(self.q)
        code, out, err = self.run_("--templates", self.t)
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("gwt-batch: cannot read the queue"), err)
        os.rmdir(self.q)
        with open(self.q, "w") as f:
            f.write("name\temail\nAna\tana@example.org\n")
        with open(self.q, "rb") as f:
            before = f.read()
        with self.assertRaises(Q.QueueFileError):
            B.mark(self.q, {"q1": ("blocked", "blocked: x", None)})
        with open(self.q, "rb") as f:
            self.assertEqual(f.read(), before)


if __name__ == "__main__":
    unittest.main()
