import io, os, sys, tempfile, unittest
import csv
import json
import subprocess
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_access as A


class AccessTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.m = os.path.join(self.d.name, "a.tsv")

    def tearDown(self):
        self.d.cleanup()

    def run_(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = A.main(["--map", self.m, *argv])
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue()

    def test_alias_finds_the_row_and_stops_corpus_adding_a_duplicate(self):
        self.run_("set", "AD99", "--viewer", "js", "--captcha", "no", "--alias", "archives departementales de Zed")
        self.assertEqual(self.run_("show", "Archives Departementales de Zed")[0], 0)
        self.assertIn("read now", self.run_("plan", "archives departementales de Zed")[1])
        c = os.path.join(self.d.name, "c.csv")
        open(c, "w", encoding="utf-8").write(
            "intitule,institution,id_institution,url_site,type_document,lieu,theme,periode,observations\n"
            "X,archives departementales de Zed,FRAD999,https://zed.example/,etat civil,Zed,,19e,\n")
        self.run_("corpus", c, "--into")
        self.assertEqual(len(A.load(self.m)), 1)

    def test_corpus_lists_filters_and_seeds_without_overwriting(self):
        c = os.path.join(self.d.name, "c.csv")
        open(c, "w", encoding="utf-8").write(
            "intitule,institution,id_institution,url_site,type_document,lieu,theme,periode,observations\n"
            "X. Etat civil,archives departementales de Zed,FRAD999,https://zed.example/,\u00e9tat civil,Zed,,18e si\u00e8cle|19e si\u00e8cle,\n"
            "X. Matricules,archives departementales de Zed,FRAD999,https://zed.example/,matricules militaires,Zed,,19e si\u00e8cle,\n"
            "Y. Etat civil,archives departementales de Wye,FRAD998,https://wye.example/,\u00e9tat civil,Wye,,19e si\u00e8cle,\n")
        code, out, _ = self.run_("corpus", c, "--place", "zed", "--type", "\u00e9tat civil")
        self.assertEqual(code, 0)
        self.assertEqual(len(out.splitlines()), 1)
        self.assertIn("https://zed.example/", out)
        self.run_("set", "archives departementales de Zed", "--viewer", "images", "--captcha", "no")
        code, _, err = self.run_("corpus", c, "--into")
        self.assertIn("1 archive(s) added", err)  # Wye only; Zed was already known
        _, shown, _ = self.run_("show", "archives departementales de Zed")
        self.assertIn("viewer: images", shown)
        _, shown, _ = self.run_("show", "archives departementales de Wye")
        self.assertIn("viewer: unknown", shown)
        self.assertIn("19e", shown)
        self.assertEqual(self.run_("corpus", c, "--place", "nowhere")[0], 1)
        open(c, "w").write("a,b\n1,2\n")
        self.assertEqual(self.run_("corpus", c)[0], 2)

    def test_invalid_corpus_never_partially_updates_map(self):
        self.run_("set", "Archive A", "--viewer", "images")
        before = Path(self.m).read_bytes()
        path = Path(self.d.name, "bad.csv")
        header = "institution,type_document,lieu,periode,url_site\n"
        for raw in (b"institution,type_document\nX,births\n", b"\xff",
                    (header + "B,births,Z,1900,local\nC,births\n").encode(),
                    (header + ",births,Z,1900,local\n").encode()):
            with self.subTest(raw=raw):
                path.write_bytes(raw)
                self.assertEqual(self.run_("corpus", str(path), "--into")[:2], (2, ""))
                self.assertEqual(Path(self.m).read_bytes(), before)

    def test_set_updates_only_what_is_given_and_show_reads_it(self):
        self.run_("set", "Arch A", "--viewer", "images", "--captcha", "no")
        self.run_("set", "arch a", "--download", "yes")
        code, out, _ = self.run_("show", "ARCH A")
        self.assertEqual(code, 0)
        self.assertIn("viewer: images", out)
        self.assertIn("download: yes", out)
        self.assertEqual(self.run_("show", "nope")[0], 1)

    def test_plan_separates_read_now_write_blocked_and_unknown(self):
        self.run_("set", "A", "--viewer", "images", "--captcha", "no")
        self.run_("set", "B", "--viewer", "js", "--captcha", "yes", "--writes", "yes")
        self.run_("set", "C", "--viewer", "none", "--captcha", "yes", "--writes", "no")
        _, out, _ = self.run_("plan", "A,B,C,D")
        lines = dict(l.split("\t") for l in out.splitlines())
        self.assertTrue(lines["A"].startswith("read now"))
        self.assertTrue(lines["B"].startswith("write"))
        self.assertTrue(lines["C"].startswith("blocked"))
        self.assertTrue(lines["D"].startswith("unknown"))

    def test_list_filters_and_bad_choice_exits_2(self):
        self.run_("set", "A", "--captcha", "no")
        self.run_("set", "B", "--captcha", "yes")
        _, out, _ = self.run_("list", "--captcha", "no")
        self.assertEqual(len(out.splitlines()), 1)
        self.assertEqual(self.run_("set", "A", "--captcha", "maybe")[0], 2)

    def test_unknown_captcha_asks_to_look_and_tabs_are_cleaned(self):
        self.run_("set", "E", "--viewer", "js", "--note", "a\tb\nc")
        self.assertTrue(self.run_("plan", "E")[1].split("\t")[1].startswith("check"))
        self.assertIn("note: a b c", self.run_("show", "E")[1])


class MapWriteTest(unittest.TestCase):
    run_ = AccessTest.run_
    setUp = AccessTest.setUp
    tearDown = AccessTest.tearDown

    def test_set_by_alias_updates_that_row_instead_of_adding_one(self):
        self.run_("set", "AD99", "--viewer", "js", "--alias", "archives departementales de Zed|AD-Z")
        self.assertEqual(self.run_("set", "Archives  departementales de ZED", "--captcha", "no")[0], 0)
        rows = A.load(self.m)
        self.assertEqual(list(rows), ["ad99"])
        self.assertEqual((rows["ad99"]["captcha"], rows["ad99"]["viewer"]), ("no", "js"))
        self.assertEqual(self.run_("set", "ad-z", "--alias", "AD-Z|Zed archives")[0], 0)  # its own alias again
        self.assertEqual(list(A.load(self.m)), ["ad99"])

    def test_an_alias_another_row_answers_to_is_refused_and_nothing_changes(self):
        self.run_("set", "AD99", "--alias", "Zed")
        self.run_("set", "AD98", "--alias", "Wye")
        before = Path(self.m).read_bytes()
        for alias in ("zed", "Wye|AD99", "ad99"):
            with self.subTest(alias=alias):
                code, out, err = self.run_("set", "AD98", "--alias", alias, "--viewer", "pdf")
                self.assertEqual((code, out), (2, ""))
                self.assertIn("already names", err)
                self.assertEqual(Path(self.m).read_bytes(), before)
        code, _, _ = self.run_("set", "New", "--alias", "Zed")
        self.assertEqual(code, 2)
        self.assertNotIn("new", A.load(self.m))

    def test_extra_columns_and_their_values_survive_a_write(self):
        with open(self.m, "w", encoding="utf-8", newline="") as fh:
            fh.write("\t".join(A.COLS + ("contact", "lane")) + "\n")
            fh.write("\t".join(("AD99",) + ("",) * (len(A.COLS) - 1) + ("desk@example.invalid", "west")) + "\n")
            fh.write("AD98\n")
        self.assertEqual(self.run_("set", "AD99", "--viewer", "pdf")[0], 0)
        c = os.path.join(self.d.name, "c.csv")
        Path(c).write_text("institution,type_document,lieu,periode,url_site\nAD97,etat civil,Zed,19e,https://z.example/\n")
        self.assertEqual(self.run_("corpus", c, "--into")[0], 0)
        with open(self.m, encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh, delimiter="\t")
            self.assertEqual(tuple(reader.fieldnames), A.COLS + ("contact", "lane"))
            rows = {r["archive"]: r for r in reader}
        self.assertEqual((rows["AD99"]["contact"], rows["AD99"]["lane"], rows["AD99"]["viewer"]),
                         ("desk@example.invalid", "west", "pdf"))
        self.assertEqual((rows["AD98"]["contact"], rows["AD97"]["lane"]), ("", ""))
        self.assertIn("AD98", self.run_("list")[1])
        Path(self.m).write_text("\t".join(A.COLS + ("contact",)) + "\n", encoding="utf-8")  # a header with no rows yet
        self.run_("set", "AD96", "--viewer", "pdf")
        self.assertEqual(Path(self.m).read_text(encoding="utf-8").splitlines()[0], "\t".join(A.COLS + ("contact",)))

    def test_a_map_that_cannot_be_rewritten_safely_is_refused(self):
        header = "\t".join(A.COLS) + "\n"
        for text in ("name\tkind\nA\tparish\n", header + "A\n" + "a\n", header + "A" + "\tx" * len(A.COLS) + "\n",
                     "archive\tarchive\nA\tB\n", "archive\tnote\nA\t\"unterminated\nB\tdata\n"):
            with self.subTest(text=text):
                Path(self.m).write_text(text, encoding="utf-8")
                for argv in (("set", "B", "--viewer", "pdf"), ("show", "A")):
                    code, out, err = self.run_(*argv)
                    self.assertEqual((code, out), (2, ""))
                    self.assertIn("gwt-access:", err)
                self.assertEqual(Path(self.m).read_text(encoding="utf-8"), text)

    def test_a_stale_tmp_beside_the_map_is_neither_used_nor_clobbered(self):
        Path(self.m + ".tmp").write_text("another writer's file")
        self.run_("set", "A", "--viewer", "pdf")
        self.assertEqual(Path(self.m + ".tmp").read_text(), "another writer's file")
        self.assertEqual(list(A.load(self.m)), ["a"])
        self.assertEqual(sorted(os.listdir(self.d.name)), ["a.tsv", "a.tsv.lock", "a.tsv.tmp"])

    def test_two_writers_never_lose_each_others_rows(self):
        import threading
        real_load, entered, release = A.load, threading.Event(), threading.Event()

        def slow_load(path):
            rows = real_load(path)
            if threading.current_thread().name == "first":
                entered.set()
                release.wait(5)  # the first writer holds its read while the second one tries to write
            return rows

        c = os.path.join(self.d.name, "c.csv")
        Path(c).write_text("institution,type_document,lieu,periode,url_site\nAD97,etat civil,Zed,19e,https://z.example/\n")
        out = io.StringIO()
        with patch.object(A, "load", slow_load), redirect_stdout(out), redirect_stderr(io.StringIO()):
            first = threading.Thread(target=A.main, args=(["--map", self.m, "set", "AD99"],), name="first")
            second = threading.Thread(target=A.main, args=(["--map", self.m, "set", "AD98"],), name="second")
            third = threading.Thread(target=A.main, args=(["--map", self.m, "corpus", c, "--into"],), name="third")
            first.start()
            self.assertTrue(entered.wait(5))
            second.start()
            third.start()
            second.join(0.3)
            self.assertTrue(second.is_alive())  # waiting on the lock, not writing over the first writer
            release.set()
            for t in (first, second, third):
                t.join(5)
        self.assertEqual(sorted(A.load(self.m)), ["ad97", "ad98", "ad99"])

class CoverageTest(unittest.TestCase):
    run_ = AccessTest.run_
    tearDown = AccessTest.tearDown

    def setUp(self):
        AccessTest.setUp(self)
        self.tsv = os.path.join(self.d.name, "coverage.tsv")
        self.columns = ("archive", "parish", "record_type", "year_from", "year_to",
                        "status", "evidence_ref", "checked")

    def row(self, **changes):
        return dict(zip(self.columns, ("Archive A", "Saint Test", "baptisms", "1800", "1801",
                                      "online", "local:inventory/7", "2020-02-29"))) | changes

    def write_rows(self, rows, columns=None):
        with open(self.tsv, "w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, columns or self.columns, delimiter="\t")
            writer.writeheader()
            writer.writerows(rows)

    def query(self, *extra):
        return self.run_("coverage", self.tsv, "--parish", "Saint Test", "--type", "baptisms",
                         "--year-from", "1799", "--year-to", "1803", *extra)

    def test_coverage_inclusive_gaps_exact_matches_and_provenance(self):
        self.write_rows([self.row(), self.row(archive="Archive B", year_from="1802", year_to="1802",
                                              status="restricted", evidence_ref="https://example.invalid/catalogue"),
                         self.row(year_from="1803", year_to="1803", status="not_digitised"),
                         self.row(parish="saint test", status="not_digitised"),
                         self.row(parish="Saint Test Annex", status="not_digitised"),
                         self.row(record_type="Baptisms", status="not_digitised"),
                         self.row(record_type="baptisms index", status="not_digitised")])
        code, out, err = self.query()
        self.assertEqual((code, err), (0, ""))
        report = json.loads(out)
        self.assertEqual((report["parish"], report["record_type"], report["year_from"], report["year_to"]),
                         ("Saint Test", "baptisms", 1799, 1803))
        self.assertEqual([y["year"] for y in report["years"]], list(range(1799, 1804)))
        self.assertEqual([y["status"] for y in report["years"]],
                         ["unknown", "online", "online", "restricted", "not_digitised"])
        self.assertEqual(report["years"][0]["sources"], [])
        self.assertEqual(report["years"][0]["statuses"], [])
        self.assertEqual(report["years"][1]["sources"],
                         [self.row() | {"year_from": 1800, "year_to": 1801}])
        self.assertEqual(report["years"][3]["sources"][0]["archive"], "Archive B")
        self.assertEqual(report["years"][3]["sources"][0]["evidence_ref"],
                         "https://example.invalid/catalogue")

    def test_coverage_conflicts_duplicates_order_and_dates(self):
        rows = [self.row(), self.row(archive="Archive B", status="restricted", checked="2025-01-01"),
                self.row(evidence_ref="local:another", checked="2010-01-01")]
        self.write_rows(rows)
        first = self.query()[1]
        year = json.loads(first)["years"][1]
        self.assertEqual(year["status"], "conflict")
        self.assertEqual(year["statuses"], ["online", "restricted"])
        self.assertEqual(len(year["sources"]), 3)
        self.assertEqual({r["checked"] for r in year["sources"]},
                         {"2020-02-29", "2025-01-01", "2010-01-01"})
        self.write_rows(list(reversed(rows)) + [rows[0], rows[1]])
        self.assertEqual(self.query()[1], first)
        self.write_rows([self.row(status="unknown"), self.row()])
        self.assertEqual(json.loads(self.query()[1])["years"][1]["status"], "conflict")
        self.write_rows([self.row(status="unknown")])
        year = json.loads(self.query()[1])["years"][1]
        self.assertEqual((year["status"], year["statuses"], len(year["sources"])),
                         ("unknown", ["unknown"], 1))
        self.write_rows([self.row(), self.row(archive="Archive B", evidence_ref="local:other")])
        year = json.loads(self.query()[1])["years"][1]
        self.assertEqual((year["status"], year["statuses"], len(year["sources"])),
                         ("online", ["online"], 2))
        first = self.query()[1]
        self.write_rows([self.row(), self.row(archive="Archive B", evidence_ref="local:other")],
                        columns=tuple(reversed(self.columns)))
        self.assertEqual(self.query()[1], first)

    def test_coverage_quoted_crlf_and_lf_remain_distinct(self):
        rows = [self.row(evidence_ref="local:line1\r\nline2"),
                self.row(evidence_ref="local:line1\nline2")]
        self.write_rows(rows + [rows[0]])
        code, out, err = self.query()
        self.assertEqual((code, err), (0, ""))
        sources = json.loads(out)["years"][1]["sources"]
        self.assertEqual(len(sources), 2)
        self.assertEqual({r["evidence_ref"] for r in sources},
                         {"local:line1\r\nline2", "local:line1\nline2"})

    def test_coverage_invalid_rows_rejected_even_outside_query(self):
        cases = [{field: ""} for field in self.columns]
        cases += [{"status": value} for value in ("notfound", "images", "captcha", "probably online", "ONLINE")]
        cases += [{"year_from": value} for value in ("1800.0", "+1800", " 1800", "١٨٠٠", "999", "2101", "1802")]
        cases += [{"year_to": "2101"}, {"year_to": "1799"}, {"checked": "2023-02-29"},
                  {"checked": "2020-2-29"}, {"checked": "20200229"},
                  {"checked": "2020-01-01T00:00:00"}, {"evidence_ref": "  "}]
        for changes in cases:
            with self.subTest(changes=changes):
                self.write_rows([self.row(**({"parish": "Unrelated"} | changes))])
                code, out, err = self.query()
                self.assertEqual((code, out), (2, ""))
                self.assertIn("gwt-access:", err)

    def test_coverage_bad_structure_missing_input_and_bounds(self):
        self.assertEqual(self.query()[0:2], (2, ""))
        self.assertFalse(os.path.exists(self.tsv))
        for text in ("archive\tparish\nA\tP\n", "\t".join(self.columns + ("archive",)) + "\n",
                     "\t".join(self.columns) + "\nA\tP\n",
                     "\t".join(self.columns) + "\n" + "\t".join(self.row().values()) + "\textra\n",
                     "\t".join(self.columns) + '\n"unterminated'):
            with open(self.tsv, "w", encoding="utf-8") as fh:
                fh.write(text)
            self.assertEqual(self.query()[0:2], (2, ""))
        self.write_rows([])
        for extra in (("--year-from", "1804"), ("--year-from", "999"),
                      ("--year-to", "2101"), ("--year-from", "1000", "--year-to", "1500"),
                      ("--year-from", "+1800"), ("--year-to", "1800.0"), ("--parish", " ")):
            with self.subTest(extra=extra):
                self.assertEqual(self.query(*extra)[0:2], (2, ""))
        self.assertEqual(self.run_("coverage")[0], 2)
        code, out, _ = self.query("--year-from", "1000", "--year-to", "1499")
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(out)["years"]), 500)

    def test_coverage_function_validation_and_no_legacy_map_io(self):
        self.write_rows([self.row()])
        before = Path(self.tsv).read_bytes()
        with patch.object(A, "load", side_effect=AssertionError("legacy map read")), \
             patch.object(A, "save", side_effect=AssertionError("write")):
            self.assertEqual(self.query()[0], 0)
        report = A.coverage_report(self.tsv, "Saint Test", "baptisms", 1801, 1801)
        self.assertEqual([y["status"] for y in report["years"]], ["online"])
        for lo, hi in ((True, 1801), (1800.0, 1801), (1800, "1801"), (1801, 1800), (1000, 1500)):
            with self.subTest(bounds=(lo, hi)), self.assertRaises(ValueError):
                A.coverage_report(self.tsv, "Saint Test", "baptisms", lo, hi)
        self.assertEqual(Path(self.tsv).read_bytes(), before)
        self.assertFalse(os.path.exists(self.m))

    def test_coverage_actual_cli_is_read_only_and_stable(self):
        self.write_rows([self.row()])
        before = {name: Path(self.d.name, name).read_bytes() for name in os.listdir(self.d.name)}
        args = [sys.executable, "-B", A.__file__, "--map", self.m, "coverage", self.tsv,
                "--parish", "Saint Test", "--type", "baptisms", "--year-from", "1800", "--year-to", "1801"]
        result = subprocess.run(args, capture_output=True, text=True, cwd=self.d.name, check=False)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(json.loads(result.stdout), A.coverage_report(self.tsv, "Saint Test", "baptisms", 1800, 1801))
        self.assertEqual(subprocess.run(args, capture_output=True, text=True, cwd=self.d.name, check=False).stdout, result.stdout)
        missing_args = args.copy()
        missing_args[6] = os.path.join(self.d.name, "missing.tsv")
        missing = subprocess.run(missing_args, capture_output=True, text=True, cwd=self.d.name, check=False)
        self.assertEqual((missing.returncode, missing.stdout), (2, ""))
        self.assertIn("gwt-access:", missing.stderr)
        self.assertEqual({name: Path(self.d.name, name).read_bytes() for name in os.listdir(self.d.name)}, before)


if __name__ == "__main__":
    unittest.main()
