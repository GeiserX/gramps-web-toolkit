"""gwt-import-dna on invented exports (fixtures/), and end to end through gwt-apply's fake Gramps Web."""
import contextlib
import copy
import gzip
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "core"), os.path.join(HERE, "..", "apply"),
                os.path.join(HERE, "..", "apply", "tests")]
import gwt_dna as D

try:
    from fake_api import FakeGrampsWeb
    from gwt_apply.client import Client
    from gwt_apply.dupes import preflight
    from gwt_apply.ops import Applier, validate
    from gwt_apply.snapshot import load as load_snapshot
except ImportError:  # gwt-apply needs requests
    FakeGrampsWeb = None

FX = os.path.join(HERE, "fixtures")
fx = lambda name: os.path.join(FX, name)
PRIVATE = ["example.com/contact", "Elsewhere", "Nowhere", "@example.org", "kim@", "40-50", "1234567890",
           "Sample family tree", "R-M269"]


def tree(extra_people=(), notes=()):
    with open(fx("tree.json")) as fh:
        t = json.load(fh)
    t["objects"]["people"] += list(extra_people)
    t["objects"]["notes"] += list(notes)
    return t


def write_tree(d, t):
    p = os.path.join(d, "tree-%d.json" % len(os.listdir(d)))
    with open(p, "w") as fh:
        json.dump(t, fh)
    return p


def run(site, files, snapshot=fx("tree.json"), tested="I0001", id_map=None, **kw):
    matches, segments, cols = D.read_files([fx(f) for f in files], kw.pop("overrides", {}))
    amb = D.attach_segments(matches, segments)
    groups, rep = D.build(matches, D.load_tree(snapshot), site=site, tested=tested, kit=kw.pop("kit", tested),
                          ruling="R-1", tag="dna-match", id_map=id_map or {})
    rep["ambiguous"], rep["cols"] = amb, cols
    return [op for g in groups for op in g], groups, rep


def marked(gid, first, surname, site, mid, cm):
    """A person an earlier import left, with its mark note."""
    return ({"handle": "h" + gid, "gramps_id": gid, "primary_name": {"first_name": first, "surname_list": [
        {"surname": surname}]}, "note_list": ["n" + gid]},
            {"handle": "n" + gid, "text": {"_class": "StyledText", "string": f"{D.MARK} site={site} id={mid} cM={cm}\nx"}})


def parse_like_gramps_web(text: str) -> list[dict]:
    """The segments Gramps Web reads from a note (gramps_webapi/api/dna.py, parse_raw_dna_match_string, for a
    comma-separated table with a header row, which every note from here has): what the DNA view will show.
    https://github.com/gramps-project/gramps-web-api/blob/77263b895c1d476dae9a655587956ec798536776/gramps_webapi/api/dna.py"""
    rows = text.strip().split("\n")
    if len(rows) < 2 or rows[0].count(",") < 3:
        return []
    head = [c.lower().strip() for c in rows[0].split(",")]
    taken: list[int] = []

    def find(cond, missing=False):
        for i, c in enumerate(head):
            if i not in taken and cond(c):
                taken.append(i)
                return i
        if missing:
            return None
        raise ValueError

    try:
        chrom = find(lambda c: c.startswith("chr"))
        start = find(lambda c: "start" in c)
        end = find(lambda c: "end" in c or "stop" in c or ("length" in c and "morgan" not in c))
        cm = find(lambda c: c.startswith("cm") or "centimorgan" in c or "length" in c)
    except ValueError:
        return []
    snp = find(lambda c: "snp" in c, missing=True)
    out = []
    for row in rows[1:]:
        f = row.split(",")
        if not row.strip() or len(f) < 4:
            continue
        try:
            out.append({"chromosome": f[chrom].strip(), "start": int(f[start]), "stop": int(f[end]),
                        "cM": float(f[cm]), "SNPs": int(f[snp]) if snp is not None and f[snp].strip() else 0})
        except (ValueError, IndexError):
            continue
    return out


class Reading(unittest.TestCase):
    def test_myheritage_ops_one_group_per_match(self):
        ops, groups, rep = run("myheritage", ["myheritage-matches.csv", "myheritage-segments.csv"])
        self.assertEqual(rep["matches"], 4)
        self.assertEqual([g[0]["op"] for g in groups], ["add_person"] * 4)
        tom = next(g for g in groups if g[0].get("first_name") == "Tom")
        self.assertEqual([o["op"] for o in tom], ["add_person", "add_association", "add_note", "add_note"])
        self.assertEqual(tom[1], {"op": "add_association", "key": "dna-myheritage-D-11AA-I0001-assoc", "ruling": "R-1",
                                  "person": "I0001", "target": "key:dna-myheritage-D-11AA", "relation": "DNA"})
        self.assertTrue(tom[2]["text"].startswith("gwt-import-dna site=myheritage id=D-11AA cM=48\n"))
        self.assertEqual(tom[3]["attach"], [{"association": {"person": "I0001", "target": "key:dna-myheritage-D-11AA",
                                                             "relation": "DNA"}}])
        self.assertEqual(tom[0]["tag"], ["dna-match"])

    def test_contact_location_and_email_never_reach_the_change_list(self):
        for site, files in [("myheritage", ["myheritage-matches.csv", "myheritage-segments.csv"]),
                            ("ftdna", ["ftdna-matches.csv", "ftdna-segments.csv"]),
                            ("gedmatch", ["gedmatch-matches.csv", "gedmatch-segments.csv"])]:
            ops, _, rep = run(site, files)
            text = json.dumps(ops)
            for word in PRIVATE:
                self.assertNotIn(word, text, (site, word))
        ignored = run("myheritage", ["myheritage-matches.csv"])[2]["cols"][fx("myheritage-matches.csv")]["ignored"]
        self.assertTrue({"Contact", "Country", "Age"} <= set(ignored), ignored)

    def test_names_lose_email_domains_long_numbers_and_placeholders(self):
        self.assertEqual(D.clean_name("pat.lee@example.org"), "pat.lee")
        self.assertEqual(D.clean_name("Max 1234567890 Example"), "Max Example")
        self.assertEqual(D.clean_name("<Private> <Private>"), "")
        ops, _, _ = run("myheritage", ["myheritage-matches.csv"])
        self.assertIn("(no name, MyHeritage D-44DD)", [o.get("first_name") for o in ops])

    def test_numbers_as_sites_write_them(self):
        self.assertEqual(D.number("0.6% (48.0 cM)"), 48.0)
        self.assertEqual(D.number("227,6"), 227.6)
        self.assertEqual(D.number("1,234.5"), 1234.5)
        self.assertEqual(D.number("1.234,5"), 1234.5)
        self.assertEqual(D.number("30,000,000"), 30000000)
        self.assertIsNone(D.number(""))

    def test_gedmatch_segment_file_alone_makes_the_matches(self):
        ops, groups, rep = run("gedmatch", ["gedmatch-segments.csv"])
        self.assertEqual(rep["matches"], 2)
        kim = next(g for g in groups if g[0].get("first_name") == "Kim")
        self.assertIn("cM=28\n", kim[2]["text"])   # 18.2 + 9.8
        self.assertEqual(parse_like_gramps_web(kim[3]["text"])[0]["chromosome"], "4")

    def test_ftdna_two_matches_with_one_name_are_two_people_and_their_segments_wait(self):
        ops, _, rep = run("ftdna", ["ftdna-matches.csv", "ftdna-segments.csv"])
        lees = [o for o in ops if o["op"] == "add_person" and o["first_name"] == "Lee"]
        self.assertEqual(len(lees), 2)
        self.assertEqual(lees[1]["namesake_of"], ["key:" + lees[0]["key"]])
        self.assertEqual(rep["ambiguous"], ["Lee Ward"])
        self.assertFalse([o for o in ops if "lee-ward" in o["key"] and o["key"].endswith("-segments")])

    def test_gedmatch_one_to_many_as_it_downloads_today(self):
        with tempfile.TemporaryDirectory() as d:
            a, = self.files(d, a="k2,kit_num,name,sex,shared_cm,largest,gen,x_shared_cm\n"
                                 "1,ZZ7777777,Kim Sample,F,28.0,18.2,4.1,0\n2,ZZ8888888,,M,15.3,15.3,4.8,0\n")
            m, _, cols = D.read_files([a], {})
        self.assertEqual(sorted(m), ["ZZ7777777", "ZZ8888888"])
        self.assertEqual(m["ZZ7777777"]["longest"], 18.2)
        self.assertNotIn("skipped_rows", cols[a])

    def test_column_override_reads_the_file_that_has_it_beside_a_segment_file(self):
        with tempfile.TemporaryDirectory() as d:
            a, = self.files(d, a="Ref,Name,Total cM\nQQ1,Kim Sample,28\n")
            m, segs, _ = D.read_files([a, fx("gedmatch-segments.csv")], {"id": "Ref"})
            self.assertEqual(sorted(m), ["QQ1"])
            self.assertEqual(len(segs), 3)
            with self.assertRaises(D.BadInput):
                D.read_files([a, fx("gedmatch-segments.csv")], {"id": "Nowhere"})

    def test_column_override_and_unknown_column(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.csv")
            with open(p, "w") as fh:
                fh.write("Who,Amount\nAl Sample,33\n")
            m, _, _ = D.read_files([p], {"name": "Who", "cm": "Amount"})
            self.assertEqual(next(iter(m.values()))["cm"], 33)
            with self.assertRaises(D.BadInput):
                D.read_files([p], {"name": "Nobody"})
            with self.assertRaises(D.BadInput):
                D.read_files([p], {})

    def files(self, d, **texts):
        out = []
        for name, text in texts.items():
            out.append(os.path.join(d, name + ".csv"))
            with open(out[-1], "w") as fh:
                fh.write(text)
        return out

    def test_a_segment_row_joins_its_own_id_never_a_namesakes(self):
        with tempfile.TemporaryDirectory() as d:
            paths = self.files(d, m="DNA Match ID,Name,Shared DNA\nD-11AA,Tom Sample,0.6% (48.0 cM)\n",
                               s="DNA Match ID,Match name,Chromosome,Start Location,End Location,Centimorgans,SNPs\n"
                                 "D-11AA,Tom Sample,7,1000000,9000000,12.5,1500\n"
                                 "D-99ZZ,Tom Sample,3,5000000,90000000,95.0,9000\n"
                                 "AB 12,Al Sample,5,1000000,2000000,8.0,800\n")
            m, segs, _ = D.read_files(paths, {})
            D.attach_segments(m, segs)
        self.assertEqual([s["cm"] for s in m["D-11AA"]["segs"]], [12.5])
        self.assertEqual([s["cm"] for s in m["D-99ZZ"]["segs"]], [95.0])
        self.assertEqual(m["AB-12"]["name"], "Al Sample")

    def test_a_match_id_listed_twice_is_one_person(self):
        ops, _, rep = run("myheritage", ["myheritage-matches.csv", "myheritage-matches.csv"])
        self.assertEqual(rep["matches"], 4)
        self.assertIn("D-11AA", rep["cols"][fx("myheritage-matches.csv")]["duplicate_ids"])

    def test_same_name_matches_keep_their_ids_when_the_export_is_reordered(self):
        with tempfile.TemporaryDirectory() as d:
            a, = self.files(d, a="Full Name,Shared cM\nLee Ward,22\nLee Ward,30\n")
            m, _, _ = D.read_files([a], {})
        self.assertEqual((m["name-lee-ward"]["cm"], m["name-lee-ward-2"]["cm"]), (30, 22))


class Identity(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)

    def test_a_match_from_another_site_with_a_close_cm_is_the_same_person(self):
        p, n = marked("I0050", "Tom", "Sample", "myheritage", "D-11AA", 48.0)
        snap = write_tree(self.d.name, tree([p], [n]))
        ops, _, rep = run("ftdna", ["ftdna-matches.csv", "ftdna-segments.csv"], snapshot=snap)
        self.assertFalse([o for o in ops if o["op"] == "add_person" and o["first_name"] == "Tom"])
        self.assertIn({"op": "add_association", "key": "dna-ftdna-name-tom-sample-I0001-assoc", "ruling": "R-1",
                       "person": "I0001", "target": "I0050", "relation": "DNA"}, ops)
        self.assertEqual(rep["cross_site"][0]["person"], "I0050")

    def test_close_cm(self):
        self.assertTrue(D.close_cm(48.0, 41.5))
        self.assertTrue(D.close_cm(200.0, 150.0))   # 50 cM apart, within 30 % of 200
        self.assertFalse(D.close_cm(8.0, 18.0))     # small matches: common names repeat, the cM says nothing
        self.assertFalse(D.close_cm(14.0, 24.0))
        self.assertFalse(D.close_cm(15.0, 12.0))     # within 30 %, but below 20 cM a name proves nothing
        self.assertTrue(D.close_cm(25.0, 21.0))
        self.assertFalse(D.close_cm(200.0, 20.0))
        self.assertFalse(D.close_cm(None, 20.0))

    def test_a_small_namesake_match_on_another_site_is_another_person(self):
        p, n = marked("I0052", "Tom", "Sample", "myheritage", "D-5", 15.0)
        snap = write_tree(self.d.name, tree([p], [n]))
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "m.csv")
            with open(f, "w") as fh:
                fh.write("Full Name,Shared cM\nTom Sample,18\n")
            m, _, _ = D.read_files([f], {})
        groups, rep = D.build(m, D.load_tree(snap), site="ftdna", tested="I0001", kit="I0001", ruling="R-1",
                              tag=None, id_map={})
        self.assertEqual(rep["cross_site"], [])
        self.assertEqual(groups[0][0]["namesake_of"], ["I0052"])

    def test_same_name_far_cm_is_another_person_named_as_namesake(self):
        p, n = marked("I0051", "Jane", "Doe", "myheritage", "D-22BB", 20.0)   # FTDNA's Jane Doe shares 200 cM
        snap = write_tree(self.d.name, tree([p], [n]))
        ops, _, rep = run("ftdna", ["ftdna-matches.csv"], snapshot=snap)
        jane = next(o for o in ops if o["op"] == "add_person" and o["first_name"] == "Jane")
        self.assertEqual(sorted(jane["namesake_of"]), ["I0002", "I0051"])
        self.assertEqual(rep["cross_site"], [])

    def test_two_close_candidates_are_ambiguous_and_make_a_new_person(self):
        p1, n1 = marked("I0060", "Tom", "Sample", "myheritage", "D-1", 45.0)
        p2, n2 = marked("I0061", "Tom", "Sample", "gedmatch", "ZZ1", 40.0)
        snap = write_tree(self.d.name, tree([p1, p2], [n1, n2]))
        ops, _, rep = run("ftdna", ["ftdna-matches.csv"], snapshot=snap)
        self.assertEqual(rep["cross_ambiguous"], [{"match": "name-tom-sample", "people": ["I0060", "I0061"]}])
        self.assertTrue([o for o in ops if o["op"] == "add_person" and o["first_name"] == "Tom"])

    def test_a_rerun_of_the_same_site_points_at_the_person_it_made(self):
        p, n = marked("I0070", "Ruth", "Example", "myheritage", "D-33CC", 130.5)
        snap = write_tree(self.d.name, tree([p], [n]))
        ops, _, rep = run("myheritage", ["myheritage-matches.csv"], snapshot=snap, tested="I0002", kit="kit-b")
        self.assertFalse([o for o in ops if o["op"] == "add_person" and o["first_name"] == "Ruth"])
        self.assertIn({"match": "D-33CC", "person": "I0070", "by": "same-site"}, rep["in_tree"])

    def test_a_rerun_reports_a_match_whose_cm_changed(self):
        p, n = marked("I0071", "Ruth", "Example", "myheritage", "D-33CC", 120.0)   # the export now says 130.5
        snap = write_tree(self.d.name, tree([p], [n]))
        _, _, rep = run("myheritage", ["myheritage-matches.csv"], snapshot=snap)
        self.assertEqual(rep["cm_changed"], [{"match": "D-33CC", "person": "I0071", "was": 120.0, "now": 130.5}])

    def test_a_new_person_at_close_family_cm_is_reported(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "m.csv")
            with open(f, "w") as fh:
                fh.write("Kit,Name,Total cM\nZZ1,Pat Sample,3400\nZZ2,Kim Sample,1299\n")
            m, _, _ = D.read_files([f], {})
        _, rep = D.build(m, D.load_tree(fx("tree.json")), site="gedmatch", tested="I0001", kit="I0001",
                         ruling="R-1", tag=None, id_map={})
        self.assertEqual(rep["close_kin_new"], [{"match": "ZZ1", "name": "Pat Sample", "cm": 3400}])

    def test_id_map_and_the_tested_person_as_a_match(self):
        ops, _, rep = run("myheritage", ["myheritage-matches.csv"], id_map={"D-11AA": "I0002", "D-33CC": "I0001"})
        self.assertIn("I0002", [o.get("target") for o in ops])
        self.assertEqual(rep["self"], ["D-33CC"])
        self.assertFalse([o for o in ops if o.get("person") == o.get("target") is not None])
        self.assertEqual(len([o for o in ops if o["op"] == "add_person"]), 2)

    def test_id_map_with_a_bom_an_unknown_target_or_a_shared_name(self):
        p = os.path.join(self.d.name, "map.tsv")
        with open(p, "w", encoding="utf-8-sig") as fh:
            fh.write("myheritage\tD-11AA\tI0002\n")
        self.assertEqual(D.read_id_map(p, "myheritage")["D-11AA"], "I0002")
        with self.assertRaises(D.BadInput):
            run("myheritage", ["myheritage-matches.csv"], id_map={"D-11AA": "I9999"})
        with self.assertRaises(D.BadInput):   # FTDNA's two Lee Wards are two people: a name cannot map both
            run("ftdna", ["ftdna-matches.csv"], id_map={"Lee Ward": "I0002", "name:lee ward": "I0002"})

    def test_id_map_file(self):
        p = os.path.join(self.d.name, "map.tsv")
        with open(p, "w") as fh:
            fh.write("# site\tmatch\tid\nftdna\tTom Sample\tI0009\nmyheritage\tD-1\tI0008\n")
        self.assertEqual(D.read_id_map(p, "ftdna"), {"Tom Sample": "I0009", "name:tom sample": "I0009"})
        with open(p, "a") as fh:
            fh.write("ftdna\tbad\n")
        with self.assertRaises(D.BadInput):
            D.read_id_map(p, "ftdna")


class SegmentNote(unittest.TestCase):
    def test_note_is_the_string_gramps_web_accepted(self):
        with open(fx("parser-accepted.json")) as fh:
            rec = json.load(fh)
        _, groups, _ = run("myheritage", ["myheritage-matches.csv", "myheritage-segments.csv"])
        tom = next(g for g in groups if g[0].get("first_name") == "Tom")
        self.assertEqual(tom[3]["text"], rec["request"]["string"])
        ours = parse_like_gramps_web(rec["request"]["string"])
        theirs = [{k: s[k] for k in ("chromosome", "start", "stop", "cM", "SNPs")} for s in rec["response"]]
        self.assertEqual(ours, theirs)

    def test_every_segment_note_reads_back_whole(self):
        for site, files in [("myheritage", ["myheritage-matches.csv", "myheritage-segments.csv"]),
                            ("ftdna", ["ftdna-matches.csv", "ftdna-segments.csv"]),
                            ("gedmatch", ["gedmatch-segments.csv"])]:
            for op in run(site, files)[0]:
                if op["key"].endswith("-segments"):
                    self.assertEqual(len(parse_like_gramps_web(op["text"])), op["text"].count("\n"), op["text"])

    def test_the_offline_reader_refuses_what_the_server_would_misread(self):
        self.assertEqual(parse_like_gramps_web("1,2,3,4,5\n7,1,9,12.5,1500"), [])   # numeric header
        self.assertEqual(parse_like_gramps_web("Name,Start,End,cM\n7,1,9,12.5"), [])  # no chromosome column


class Files(unittest.TestCase):
    def test_batches_never_split_a_match(self):
        _, groups, _ = run("myheritage", ["myheritage-matches.csv", "myheritage-segments.csv"])
        sizes = [len(g) for g in groups]           # 4, 4, 3, 3
        files = D.blocks(groups, 7)
        self.assertEqual([len(f) for f in files], [4, 7, 3])
        self.assertTrue(all(len(f) <= 7 for f in files))
        self.assertEqual(sum(map(len, files)), sum(sizes))

    def cli(self, *args):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = D.main(list(args))
        return code, err.getvalue()

    def test_cli_writes_split_files_refuses_overwrite_and_bad_tested(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "c.jsonl")
            base = ["--site", "myheritage", "--snapshot", fx("tree.json"), "--out", out,
                    fx("myheritage-matches.csv"), fx("myheritage-segments.csv")]
            code, err = self.cli(*base, "--tested", "I0001", "--batch", "7")
            self.assertEqual(code, 0, err)
            self.assertEqual(sorted(os.listdir(d)), ["c-01.jsonl", "c-02.jsonl", "c-03.jsonl"])
            self.assertIn("columns not read: ", err)
            self.assertIn("--private-new", err)
            code, err = self.cli(*base, "--tested", "I0001", "--batch", "7")
            self.assertEqual(code, 2)
            self.assertIn("--force", err)
            code, err = self.cli(*base, "--tested", "I0999", "--force")
            self.assertEqual((code, "not in the snapshot" in err), (2, True))


class BadFiles(unittest.TestCase):
    """A file that cannot be read is exit 2 and one line, never a traceback."""

    def cli(self, d, *files, snapshot=fx("tree.json"), out="c.jsonl", extra=()):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = D.main(["--site", "myheritage", "--tested", "I0001", "--snapshot", snapshot,
                           "--out", os.path.join(d, out), *extra, *files])
        return code, err.getvalue()

    def test_missing_files_and_folders(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.cli(d, os.path.join(d, "nosuch.csv"))[0], 2)
            self.assertEqual(self.cli(d, fx("myheritage-matches.csv"), out="no/dir/c.jsonl")[0], 2)
            self.assertEqual(self.cli(d, fx("myheritage-matches.csv"),
                                      extra=["--id-map", os.path.join(d, "none.tsv")])[0], 2)

    def test_old_mac_line_ends_and_utf16(self):
        with tempfile.TemporaryDirectory() as d:
            with open(fx("myheritage-matches.csv"), encoding="utf-8") as fh:
                text = fh.read()
            mac, u16 = os.path.join(d, "mac.csv"), os.path.join(d, "u16.csv")
            with open(mac, "w", newline="") as fh:
                fh.write(text.replace("\n", "\r"))
            with open(u16, "w", encoding="utf-16") as fh:
                fh.write(text)
            for f in (mac, u16):
                self.assertEqual(len(D.read_files([f], {})[0]), 4, f)

    def test_a_snapshot_whose_people_are_not_objects(self):
        with tempfile.TemporaryDirectory() as d:
            snap = os.path.join(d, "t.json")
            with open(snap, "w") as fh:
                json.dump({"objects": {"people": ["x"], "notes": []}}, fh)
            code, err = self.cli(d, fx("myheritage-matches.csv"), snapshot=snap)
            self.assertEqual(code, 2, err)

    def test_fewer_batches_than_last_time_leaves_no_old_file(self):
        with tempfile.TemporaryDirectory() as d:
            files = [fx("myheritage-matches.csv"), fx("myheritage-segments.csv")]
            self.assertEqual(self.cli(d, *files, extra=["--batch", "4"])[0], 0)
            self.assertEqual(len(os.listdir(d)), 4)
            self.assertEqual(self.cli(d, *files, extra=["--batch", "7"])[0], 2)   # old files: --force first
            self.assertEqual(self.cli(d, *files, extra=["--batch", "7", "--force"])[0], 0)
            self.assertEqual(sorted(os.listdir(d)), ["c-01.jsonl", "c-02.jsonl", "c-03.jsonl"])

    def write(self, d, name, data):
        p = os.path.join(d, name)
        with open(p, "wb") as fh:
            fh.write(data if isinstance(data, bytes) else data.encode("utf-8"))
        return p

    def test_a_semicolon_or_windows_csv_reads(self):   # Excel in most of Europe writes ; and cp1252
        with tempfile.TemporaryDirectory() as d:
            p = self.write(d, "eu.csv", "DNA Match ID;Name;Shared DNA\nD-1;Renée Sample;48,5\n".encode("cp1252"))
            m = D.read_files([p], {})[0]["D-1"]
            self.assertEqual((m["name"], m["cm"]), ("Renée Sample", 48.5))

    def test_a_row_with_neither_name_nor_id_is_skipped_and_listed(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.write(d, "m.csv", "DNA Match ID,Name,Shared DNA\nD-1,Tom Sample,48\n,,30\n")
            m, _, cols = D.read_files([p], {})
            self.assertEqual((sorted(m), cols[p]["skipped_rows"]), (["D-1"], [3]))

    def test_unreadable_files_snapshots_and_options_are_exit_2(self):
        with tempfile.TemporaryDirectory() as d:
            ok = fx("myheritage-matches.csv")
            cases = {
                "empty file": dict(files=[self.write(d, "e.csv", "")]),
                "a cell past the csv module's limit": dict(files=[self.write(d, "big.csv", "DNA Match ID,Name,Shared DNA\n"
                                                                             "D-1,\"" + "x" * 200000 + "\",48\n")]),
                "a segment file with no start column": dict(files=[self.write(
                    d, "s.csv", "DNA Match ID,Chromosome,End Location,Centimorgans\nD-1,7,9000000,12.5\n")]),
                "a damaged snapshot": dict(snapshot=self.write(d, "dam.json", '{"objects": {"peo')),
                "a snapshot with no people": dict(snapshot=self.write(d, "np.json", '{"objects": {"people": []}}')),
                "--batch below one match": dict(extra=["--batch", "3"]),
            }
            for what, kw in cases.items():
                code, err = self.cli(d, *kw.get("files", [ok]), snapshot=kw.get("snapshot", fx("tree.json")),
                                     extra=kw.get("extra", ()))
                self.assertEqual(code, 2, what)
                self.assertEqual(len(err.strip().splitlines()), 1, (what, err))


@unittest.skipIf(FakeGrampsWeb is None and not os.environ.get("CI"), "gwt-apply not importable")   # CI must run it
class EndToEnd(unittest.TestCase):
    """Two sites into one tree through gwt-apply: a match on both becomes one person with two notes."""

    def setUp(self):
        self.fake = FakeGrampsWeb()
        for first, sur in (("Ana", "Example"), ("Jane", "Doe")):
            self.fake.add("people", {"gender": 0, "primary_name": {"first_name": first, "surname_list": [
                {"surname": sur, "primary": True}]}})
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)

    def dump(self):
        p = os.path.join(self.d.name, "dump-%d.json.gz" % len(os.listdir(self.d.name)))
        with gzip.open(p, "wt", encoding="utf-8") as fh:
            json.dump({"objects": {ns: list(self.fake.store[ns].values()) for ns in ("people", "notes")}}, fh)
        return p

    def apply(self, ops):
        self.client = Client("https://gw.example", "u", "pw", dry_run=False, session=self.fake)  # one run, one client
        self.client.login()
        self.assertEqual(validate(ops), [])
        self.assertEqual(preflight(ops, self.client), [])
        res = Applier(self.client, retries=1, retry_wait=0).run(copy.deepcopy(ops))
        self.assertEqual([(r.key, r.status) for r in res if r.status not in ("done", "skip")], [])

    def people(self, first, sur):
        return [p for p in self.fake.store["people"].values() if p["primary_name"]["first_name"] == first
                and p["primary_name"]["surname_list"][0]["surname"] == sur]

    def test_the_fixture_tree_is_a_snapshot_gwt_apply_takes(self):   # so the documented dry run works on it
        self.assertEqual(sorted(p["gramps_id"] for p in load_snapshot(fx("tree.json"))["objects"]["Person"]),
                         ["I0001", "I0002"])

    def test_myheritage_then_ftdna(self):
        tested = "I0001"
        mh, _, _ = run("myheritage", ["myheritage-matches.csv", "myheritage-segments.csv"], snapshot=self.dump(),
                       tested=tested)
        self.apply(mh)
        ft, _, rep = run("ftdna", ["ftdna-matches.csv", "ftdna-segments.csv"], snapshot=self.dump(), tested=tested)
        self.apply(ft)
        toms = self.people("Tom", "Sample")
        self.assertEqual(len(toms), 1)
        self.assertEqual(len(self.people("Jane", "Doe")), 3)        # the tree's, MyHeritage's (20 cM), FTDNA's (200 cM)
        ana = self.people("Ana", "Example")[0]
        dna = [r for r in ana["person_ref_list"] if r["rel"] == "DNA" and r["ref"] == toms[0]["handle"]]
        self.assertEqual(len(dna), 1)
        notes = {n["handle"]: n["text"]["string"] for n in self.fake.store["notes"].values()}
        self.assertEqual(len([h for h in dna[0]["note_list"] if notes[h].startswith("Chromosome,")]), 2)
        self.assertEqual(sorted(notes[h].split()[1] for h in toms[0]["note_list"]), ["site=ftdna", "site=myheritage"])
        again, _, _ = run("ftdna", ["ftdna-matches.csv", "ftdna-segments.csv"], snapshot=self.dump(), tested=tested)
        self.assertFalse([o for o in again if o["op"] == "add_person"])     # a rerun finds every one it made


class Malformed(unittest.TestCase):
    """Malformed rows and files: skipped and listed, or refused, never a traceback nor bad data written."""

    def write(self, d, name, data):
        p = os.path.join(d, name)
        with open(p, "wb") as fh:
            fh.write(data if isinstance(data, bytes) else data.encode("utf-8"))
        return p

    def test_numbers_keep_a_minus_and_refuse_infinity(self):
        self.assertEqual(D.number("-5"), -5.0)
        self.assertEqual(D.number("-227,6"), -227.6)
        self.assertIsNone(D.number("1e999 cM"))
        self.assertEqual(D.number("1.2e2 cM"), 120)
        self.assertIsNone(D.number("9" * 400))  # digits that overflow to infinity read as no amount
        self.assertIsNone(D.number(""))

    def test_nul_bytes_empty_and_header_only_files_are_named(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(D.BadInput) as ctx:
                D.read_csv(self.write(d, "n.csv", b"a,b\n\x00\n"))
            self.assertIn("NUL bytes", str(ctx.exception))
            with self.assertRaises(D.BadInput) as ctx:
                D.read_csv(self.write(d, "e.csv", ""))
            self.assertIn("is empty (no header row)", str(ctx.exception))
            with self.assertRaises(D.BadInput) as ctx:
                D.read_csv(self.write(d, "h.csv", "Name,Shared DNA cM\n"))
            self.assertIn("has a header row but no data rows", str(ctx.exception))

    def test_impossible_segment_rows_are_skipped_and_listed(self):
        with tempfile.TemporaryDirectory() as d:
            f = self.write(d, "s.csv",
                           "Chromosome,Start Location,End Location,Centimorgans,Match Name\n"
                           "25,100,200,30,Ana Quirell\n"
                           "1,500,200,30,Ana Quirell\n"
                           "1,100,400000000,30,Ana Quirell\n"
                           "1,100,200,-3,Ana Quirell\n"
                           "1,100,200,9000,Ana Quirell\n"
                           "1,100,200,30,Ana Quirell\n")
            matches, segments, cols = D.read_files([f], {})
            self.assertEqual(len(segments), 1)
            skipped = cols[f]["skipped_segments"]
            self.assertEqual([s["row"] for s in skipped], [2, 3, 4, 5, 6])
            self.assertIn("not 1-22", skipped[0]["reason"])
            self.assertIn("do not form a range", skipped[1]["reason"])
            self.assertIn("past any human chromosome", skipped[2]["reason"])
            self.assertIn("not a shared amount", skipped[3]["reason"])
            self.assertIn("not a shared amount", skipped[4]["reason"])

    def test_impossible_match_cm_is_skipped_and_out_of_range_fields_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            f = self.write(d, "m.csv",
                           "Name,Shared DNA,Shared Segments,Longest Segment\n"
                           "Ana Quirell,9000 cM,30,200\n"
                           "Luis Zorvalo,50 cM,99999,8000\n")
            matches, segments, cols = D.read_files([f], {})
            self.assertEqual([m["name"] for m in matches.values()], ["Luis Zorvalo"])
            self.assertEqual(cols[f]["skipped_invalid"][0]["row"], 2)
            self.assertEqual([m["segments"] is None and m["longest"] is None for m in matches.values()], [True])
            self.assertEqual(len(cols[f]["ignored_values"]), 2)

    def test_overflowing_amount_is_not_a_match_but_a_blank_can_take_segments(self):
        with tempfile.TemporaryDirectory() as d:
            f = self.write(d, "m.csv", "Name,Shared DNA\nAna Quirell,1e999 cM\nLuis Zorvalo,\n")
            matches, _, cols = D.read_files([f], {})
            self.assertEqual([m["name"] for m in matches.values()], ["Luis Zorvalo"])
            self.assertEqual(cols[f]["skipped_invalid"][0]["row"], 2)

    def test_fractional_positions_and_counts_are_not_truncated(self):
        with tempfile.TemporaryDirectory() as d:
            f = self.write(d, "s.csv", "Chromosome,Start Location,End Location,Centimorgans,SNPs,Match Name\n"
                           "1,1.5,10,2,30,Ana Quirell\n1,1,10,2,30.5,Ana Quirell\n")
            _, segments, cols = D.read_files([f], {})
            self.assertEqual(segments, [])
            self.assertEqual([s["row"] for s in cols[f]["skipped_segments"]], [2, 3])

    def test_skipped_rows_keep_their_place_in_the_file_after_a_blank_row(self):
        with tempfile.TemporaryDirectory() as d:
            f = self.write(d, "s.csv", "Chromosome,Start Location,End Location,Centimorgans,Match Name\n"
                           ",,,,\n1,100,200,30,Ana Quirell\n25,100,200,30,Ana Quirell\n")
            _, segments, cols = D.read_files([f], {})
            self.assertEqual(len(segments), 1)
            self.assertEqual([s["row"] for s in cols[f]["skipped_segments"]], [4])
            m = self.write(d, "m.csv", "Name,Shared DNA\n\nAna Quirell,9000 cM\n")
            _, _, cols = D.read_files([m], {})
            self.assertEqual(cols[m]["skipped_invalid"][0]["row"], 3)

    def test_a_derived_total_past_max_cm_is_not_imported(self):
        with tempfile.TemporaryDirectory() as d:
            m = self.write(d, "m.csv", "DNA Match ID,Name,Shared DNA\nK1,Ana Quirell,1e999 cM\n")
            s = self.write(d, "s.csv", "DNA Match ID,Match Name,Chromosome,Start Location,End Location,Centimorgans\n"
                           "K1,Ana Quirell,1,100,200,4000\nK1,Ana Quirell,2,100,200,4000\n"
                           "K2,Luis Zorvalo,3,100,200,40\n")
            matches, segments, _ = D.read_files([m, s], {})
            invalid = []
            D.attach_segments(matches, segments, invalid)
            self.assertEqual(sorted(matches), ["K2"])
            self.assertEqual(matches["K2"]["cm"], 40)
            self.assertEqual([(i["match"], i["cm"]) for i in invalid], [("K1", 8000)])

    def test_an_id_map_that_is_not_utf8_is_refused_cleanly(self):
        with tempfile.TemporaryDirectory() as d:
            bad = self.write(d, "map.tsv", b"myheritage\tK1\tI0001\nbad\xff\xfe\n")
            with self.assertRaises(D.BadInput) as ctx:
                D.read_id_map(bad, "myheritage")
            self.assertIn("not UTF-8 text", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
