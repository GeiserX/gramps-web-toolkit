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
