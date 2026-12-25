import difflib, io, itertools, json, os, random, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_cross as C

DUMP = {"objects": {
    "people": [
        {"handle": "a", "gramps_id": "I1", "primary_name": {"first_name": "Marie Anne", "surname_list": [{"surname": "Dupré"}]},
         "parent_family_list": [], "event_ref_list": [{"ref": "e1"}]},
        {"handle": "b", "gramps_id": "I2", "primary_name": {"first_name": "Jean", "surname_list": [{"surname": "Martin"}]},
         "parent_family_list": ["f"], "event_ref_list": []}],
    "events": [{"handle": "e1", "type": "Birth", "date": {"dateval": [1, 1, 1850, False]}, "place": "p1"}],
    "places": [{"handle": "p1", "name": {"value": "Saint-Arnoult"}}], "families": []}}

INDEX = ("Nom\tPrénoms\tAnnée\tCommune\tCote\n"
         "DUPRE\tMarie\t1851\tSaint Arnoult\tR1\n"
         "Dupre\tPaul\t1700\tParis\tR2\n"
         "Dervan\tMarie\t1850\tSaint-Arnoult\tR3\n"
         "Martin\tPierre\t1800\tX\tR4\n")


CLASS_DUMP = {"objects": {"Person": DUMP["objects"]["people"], "Event": DUMP["objects"]["events"],
                          "Place": DUMP["objects"]["places"], "Family": []}}


class FormatTest(unittest.TestCase):
    def test_a_snapshot_keyed_by_gramps_class_gives_the_same_people(self):
        self.assertEqual(C.tree_people(CLASS_DUMP), C.tree_people(DUMP))
        self.assertTrue(C.tree_people(CLASS_DUMP))


class CrossTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.idx, self.dump = (os.path.join(self.d.name, n) for n in ("i.tsv", "d.json"))
        open(self.idx, "w", encoding="utf-8").write(INDEX)
        json.dump(DUMP, open(self.dump, "w"))

    def tearDown(self):
        self.d.cleanup()

    def run_(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = C.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_accents_case_and_place_punctuation_still_match_and_wrong_surname_is_dropped(self):
        code, out, _ = self.run_(self.idx, "--dump", self.dump)
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(len(lines), 1)
        score, person, why, ref = lines[0].split("\t")[:4]
        self.assertEqual((person, ref), ("I1", "R1"))
        self.assertEqual(int(score), 4 + 3 + 2 + 2)

    def test_a_gzip_dump_and_a_snapshot_keyed_by_gramps_class_give_the_same_rows(self):
        import gzip
        gz = os.path.join(self.d.name, "d.json.gz")
        with open(gz, "wb") as fh:
            fh.write(gzip.compress(json.dumps(CLASS_DUMP).encode()))
        plain = self.run_(self.idx, "--dump", self.dump)
        self.assertEqual(self.run_(self.idx, "--dump", gz), plain)

    def test_a_five_year_gap_scores_nearer_than_a_six_year_gap(self):
        row = {"surname": "Zorvalo", "given": "", "place": "", "year": 1850}
        p5 = {"surnames": ["Zorvalo"], "given": "", "places": [], "births": [1845], "deaths": []}
        p6 = {"surnames": ["Zorvalo"], "given": "", "places": [], "births": [1844], "deaths": []}
        s5, w5 = C.score(row, p5)
        s6, w6 = C.score(row, p6)
        self.assertEqual(s5, s6 + 1)  # d=5 -> "ano" (+2), d=6 -> "ano~" (+1)
        self.assertIn("ano", w5)
        self.assertIn("ano~", w6)

    def test_a_row_exactly_at_min_score_is_shown(self):
        code, out, _ = self.run_(self.idx, "--dump", self.dump, "--min-score", "11")
        self.assertEqual(code, 0)
        self.assertIn("I1", out)

    def test_min_score_and_parentless_filter(self):
        self.assertEqual(self.run_(self.idx, "--dump", self.dump, "--min-score", "4")[0], 0)
        code, out, _ = self.run_(self.idx, "--dump", self.dump, "--min-score", "1", "--only-parentless")
        self.assertNotIn("I2", out)
        code, out, _ = self.run_(self.idx, "--dump", self.dump, "--min-score", "1")
        self.assertIn("I2", out)

    def test_zero_threshold_does_not_match_an_unrelated_name_in_the_same_bucket(self):
        with open(self.idx, "w") as f:
            f.write("Nom\tPrénom\nDervan\tMarie\n")
        self.assertEqual(self.run_(self.idx, "--dump", self.dump, "--min-score", "0")[:2], (1, ""))

    def test_shared_particles_and_empty_keys_cannot_match(self):
        self.assertIsNone(C.surname_points("de la foret", {"surnames": ["de la plaine"]}))
        self.assertIsNone(C.surname_points("", {"surnames": [""]}))
        self.assertIsNone(C.surname_points("h", {"surnames": ["hh"]}))

    def test_unreadable_dump_returns_2(self):
        for data in (b"[]", b"{}", b'{"people":[null]}', b"\x1f\x8b"):
            with open(self.dump, "wb") as f:
                f.write(data)
            self.assertEqual(self.run_(self.idx, "--dump", self.dump)[0], 2)

    def test_quoted_tab_does_not_split_tsv_output(self):
        with open(self.idx, "w") as f:
            f.write('Nom\tPrénom\tCote\nDupre\tMarie\t"R\t1"\n')
        self.assertEqual(len(self.run_(self.idx, "--dump", self.dump)[1].split("\t")), 5)

    def test_bad_input_exits_2_and_no_hit_exits_1(self):
        self.assertEqual(self.run_("/nonexistent", "--dump", self.dump)[0], 2)
        open(self.idx, "w").write("Foo\tBar\n1\t2\n")
        self.assertEqual(self.run_(self.idx, "--dump", self.dump)[0], 2)
        open(self.idx, "w").write("Nom\tAnnée\nZZZ\t1800\n")
        self.assertEqual(self.run_(self.idx, "--dump", self.dump)[0], 1)

    def test_semicolon_cp1252_file_and_surname_particles(self):
        open(self.idx, "wb").write("Nom;Prénom;Année;Commune;Cote\nDE DUPRÉ;Marie;1850;Saint-Arnoult;R9\n".encode("cp1252"))
        code, out, _ = self.run_(self.idx, "--dump", self.dump)
        self.assertEqual(code, 0)
        self.assertIn("R9", out)

    def test_utf16_with_bom(self):
        open(self.idx, "wb").write(("Nom\tPrénom\tAnnée\nDupré\tMarie\t1850\n").encode("utf-16"))
        self.assertEqual(self.run_(self.idx, "--dump", self.dump, "--min-score", "7")[0], 0)

    def test_twenty_thousand_rows_are_fast(self):
        import time
        rows = "Nom\tPrénom\tAnnée\tCommune\tCote\n" + "".join("Surname%d\tAnna\t1850\tX\tR%d\n" % (i, i) for i in range(20000))
        open(self.idx, "w").write(rows + "Dupre\tMarie\t1850\tSaint-Arnoult\tRZ\n")
        t = time.time()
        code, out, _ = self.run_(self.idx, "--dump", self.dump)
        self.assertEqual(code, 0)
        self.assertLess(time.time() - t, 10)

    def test_limit(self):
        open(self.idx, "w").write("Nom\tPrénom\nDupre\tMarie\nDupre\tMarie\n")
        self.assertEqual(len(self.run_(self.idx, "--dump", self.dump, "--limit", "1")[1].splitlines()), 1)

    def test_qualified_headers_and_phonetic_spelling(self):
        d = json.loads(json.dumps(DUMP))
        d["objects"]["people"][0]["primary_name"]["surname_list"] = [{"surname": "Vinol"}, {"surname": "Gero"}]
        json.dump(d, open(self.dump, "w"))
        open(self.idx, "w").write("ID\tNombre\tApellidos_nacimiento\tFecha_nacimiento\nX1\tMarie\tBinol Jero\t1850-01-01\n")
        code, out, _ = self.run_(self.idx, "--dump", self.dump)
        self.assertEqual(code, 0)
        self.assertIn("I1", out)
        self.assertIn("fonetico", out)

    def test_ties_list_every_person(self):
        d = json.loads(json.dumps(DUMP))
        d["objects"]["people"].append(dict(d["objects"]["people"][0], handle="z", gramps_id="I9"))
        json.dump(d, open(self.dump, "w"))
        code, out, _ = self.run_(self.idx, "--dump", self.dump)
        self.assertIn("I1,I9", out)

    def test_no_death_keeps_only_people_without_a_death_event(self):
        d = json.loads(json.dumps(DUMP))
        d["objects"]["events"].append({"handle": "e2", "type": "Death", "date": {"dateval": [1, 1, 1900, False]}})
        d["objects"]["people"][0]["event_ref_list"].append({"ref": "e2"})
        json.dump(d, open(self.dump, "w"))
        self.assertEqual(self.run_(self.idx, "--dump", self.dump, "--no-death")[0], 1)
        self.assertEqual(self.run_(self.idx, "--dump", self.dump)[0], 0)

    def test_insee_file_is_read_without_conversion_and_filtered_by_surname(self):
        def line(name, sex, birth, bplace, death, act):
            return (name.ljust(80) + sex + birth + "75056" + bplace.ljust(30) + " " * 30 + death + "75056" + act.ljust(9) + " " * 25 + "\r\n")
        ins = os.path.join(self.d.name, "deces-1950.txt")
        open(ins, "w", encoding="latin-1").write(
            line("DUPRE*MARIE ANNE/", "2", "18500101", "SAINT-ARNOULT", "19500302", "12")
            + line("ZZZZ*PAUL/", "1", "19000101", "PARIS", "19500303", "13"))
        d = json.loads(json.dumps(DUMP))
        d["objects"]["people"][0]["event_ref_list"] = [{"ref": "e1"}]
        json.dump(d, open(self.dump, "w"))
        code, out, err = self.run_(ins, "--dump", self.dump, "--no-death", "--min-score", "10")
        self.assertEqual(code, 0, err)
        self.assertIn("act 12", out)
        self.assertNotIn("ZZZZ", out)

    def test_insee_utf8_bom_and_accents_preserve_fixed_columns(self):
        name = "DUPRÉ*MARIE/".ljust(80)
        line = name + "21850010175056" + "VILLATEST".ljust(60) + "1950030275056" + "12".ljust(9)
        with open(self.idx, "w", encoding="utf-8-sig") as f:
            f.write(line + "\n")
        row, = C.read_index(self.idx, keep={"dupre"})
        self.assertEqual((row["year"], row["year2"], row["place"]), (1850, 1950, "villatest"))
        self.assertIn("act 12,", row["ref"])

    def test_compare_says_what_the_row_adds_field_by_field(self):
        p = {"births": [1850], "deaths": [], "places": {"saint arnoult"}}
        self.assertEqual(C.compare({"year": 1850, "year2": 1900, "place": "saint arnoult"}, p),
                         {"birth": "agree", "death": "new", "place": "agree"})
        self.assertEqual(C.compare({"year": 1855, "place": "paris"}, p), {"birth": "near", "place": "conflict"})
        self.assertEqual(C.compare({"year": 1856, "place": ""}, p), {"birth": "conflict"})
        self.assertEqual(C.compare({"year": None, "place": "paris"}, dict(p, places=set())), {"place": "new"})

    def test_compare_flag_adds_a_column_and_a_json_key_only_for_one_person(self):
        _, out, _ = self.run_(self.idx, "--dump", self.dump, "--compare")
        self.assertEqual(out.splitlines()[0].split("\t")[-1], "birth=near place=agree")
        _, out, _ = self.run_(self.idx, "--dump", self.dump, "--compare", "--format", "json")
        self.assertEqual(json.loads(out)[0]["compare"], {"birth": "near", "place": "agree"})
        _, out, _ = self.run_(self.idx, "--dump", self.dump, "--format", "json")
        self.assertNotIn("compare", json.loads(out)[0])
        self.assertEqual(len(self.run_(self.idx, "--dump", self.dump)[1].splitlines()[0].split("\t")), 5)

    def test_a_tie_between_people_compares_nothing(self):
        d = json.loads(json.dumps(DUMP))
        d["objects"]["people"].append(dict(d["objects"]["people"][0], handle="c", gramps_id="I3"))
        json.dump(d, open(self.dump, "w"))
        _, out, _ = self.run_(self.idx, "--dump", self.dump, "--compare", "--format", "json")
        self.assertEqual(json.loads(out)[0]["compare"], {})
        self.assertEqual(json.loads(out)[0]["ties"], 2)

    def test_a_names_only_row_with_a_common_surname_is_marked_a_probable_namesake(self):
        counts = {"dorgas": 3, "sefra": 1}
        names_only = ["apellido", "nombre"]
        self.assertTrue(C.homonym_risk({"surnames": ["dorgas"]}, names_only, counts, 3))
        self.assertFalse(C.homonym_risk({"surnames": ["dorgas"]}, names_only, counts, 4))  # 3 people are not 4
        self.assertFalse(C.homonym_risk({"surnames": ["sefra"]}, names_only, counts, 3))  # a rare surname
        self.assertFalse(C.homonym_risk({"surnames": ["dorgas"]}, names_only, counts, 0))  # off
        for agreed in ("lugar", "ano exacto", "ano", "ano~"):
            self.assertFalse(C.homonym_risk({"surnames": ["dorgas"]}, names_only + [agreed], counts, 3), agreed)

    def test_common_flag_marks_the_lead_in_text_and_json_and_off_it_does_not(self):
        d = json.loads(json.dumps(DUMP))
        d["objects"]["people"][0]["event_ref_list"] = []  # no year, no place in the tree
        json.dump(d, open(self.dump, "w"))
        _, out, _ = self.run_(self.idx, "--dump", self.dump, "--min-score", "6", "--common", "1", "--format", "json")
        first = json.loads(out)[0]
        self.assertTrue(first["homonym"])
        self.assertTrue(first["why"].endswith("+homonimo?"))
        _, out, _ = self.run_(self.idx, "--dump", self.dump, "--min-score", "6", "--format", "json")
        self.assertNotIn("homonym", json.loads(out)[0])

    def test_a_surname_with_another_vowel_ending_or_ie_for_e_scores_as_a_close_spelling(self):
        def why(sur, tree):
            row = {"surname": C.norm(sur), "given": "", "place": "", "year": None}
            return C.score(row, {"surnames": [C.norm(tree)], "given": "", "births": [], "deaths": [], "places": set()})
        self.assertEqual(why("Siefre", "Sefra"), (2, ["apellido~"]))
        self.assertEqual(why("Sefre", "Sefra"), (2, ["apellido~"]))
        self.assertEqual(why("Ostando", "Ostanda")[0], 2)
        self.assertEqual(why("Sefra", "Sierra")[0], 0)   # another consonant is another surname
        self.assertEqual(why("Pera", "Pero")[0], 0)      # a four-letter surname keeps its ending

    def test_explicit_birth_header_beats_death_and_generic_date_headers(self):
        self.assertEqual(
            C.columns(["Nom", "Prénom", "Fecha_defuncion", "Fecha_nacimiento"]),
            {"surname": 0, "given": 1, "year2": 2, "year": 3},
        )
        self.assertEqual(
            C.columns(["Nom", "Prénom", "Fecha", "Fecha_nacimiento"]),
            {"surname": 0, "given": 1, "year": 3},
        )
        self.assertEqual(
            C.columns(["Nom", "Prénom", "Fecha_defuncion"]),
            {"surname": 0, "given": 1, "year2": 2},
        )
        open(self.idx, "w", encoding="utf-8").write(
            "Nom,Prénom,Fecha_defuncion,Fecha_nacimiento\n"
            "Dupré,Marie Anne,1900,1850\n"
        )
        code, out, _ = self.run_(self.idx, "--dump", self.dump, "--compare", "--format", "json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)[0]["compare"]["birth"], "agree")

    def test_particle_only_surname_does_not_subset_match(self):
        self.assertIsNone(C.surname_points("de la", {"surnames": ["de la foret"]}))
        self.assertIsNone(C.surname_points("de la foret", {"surnames": ["de la"]}))
        self.assertEqual(C.surname_points("fontaine", {"surnames": ["de la fontaine"]}), (3, "apellido(partes)"))
        self.assertEqual(C.surname_points("de la fontaine", {"surnames": ["fontaine"]}), (3, "apellido(partes)"))

    def test_tied_candidates_evaluate_homonym_risk_independently_of_order(self):
        p_names = {"handle": "a", "gramps_id": "I1",
                   "primary_name": {"first_name": "Marie Anne", "surname_list": [{"surname": "Dupré"}]},
                   "parent_family_list": [], "event_ref_list": []}
        p_place = {"handle": "b", "gramps_id": "I2",
                   "primary_name": {"first_name": "Marie", "surname_list": [{"surname": "de Dupré"}]},
                   "parent_family_list": [], "event_ref_list": [{"ref": "e1"}]}
        open(self.idx, "w", encoding="utf-8").write(
            "Nom\tPrénom\tCommune\nDupré\tMarie Anne\tSaint Arnoult\n"
        )
        for order in ([p_names, p_place], [p_place, p_names]):
            d = {"objects": {"people": order, "events": DUMP["objects"]["events"],
                             "places": DUMP["objects"]["places"], "families": []}}
            json.dump(d, open(self.dump, "w"))
            code, out, _ = self.run_(self.idx, "--dump", self.dump, "--common", "1", "--format", "json")
            self.assertEqual(code, 0)
            lead = json.loads(out)[0]
            self.assertTrue(lead["homonym"])
            self.assertIn("I1:apellido+nombre+nombre completo+homonimo?", lead["why"])
            self.assertIn("I2:apellido(partes)+nombre+lugar", lead["why"])
            self.assertNotIn("I2:apellido(partes)+nombre+lugar+homonimo?", lead["why"])

    def test_insee_prefilter_retains_stem_and_close_surname_variants(self):
        def line(name, sex, birth, bplace, death, act):
            return (name.ljust(80) + sex + birth + "75056" + bplace.ljust(30) + " " * 30 + death + "75056" + act.ljust(9) + " " * 25 + "\r\n")
        ins = os.path.join(self.d.name, "deces-variants.txt")
        open(ins, "w", encoding="latin-1").write(
            line("SIEFRE*MARIE/", "2", "18500101", "PARIS", "19200302", "21")
            + line("BOULANGAR*JEAN/", "1", "18500101", "PARIS", "19200303", "22")
        )
        d = json.loads(json.dumps(DUMP))
        d["objects"]["people"] = [
            {"handle": "a", "gramps_id": "I1",
             "primary_name": {"first_name": "Marie", "surname_list": [{"surname": "Sefra"}]},
             "parent_family_list": [], "event_ref_list": [{"ref": "e1"}]},
            {"handle": "b", "gramps_id": "I2",
             "primary_name": {"first_name": "Jean", "surname_list": [{"surname": "Boulanger"}]},
             "parent_family_list": [], "event_ref_list": [{"ref": "e1"}]},
        ]
        json.dump(d, open(self.dump, "w"))
        code, out, err = self.run_(ins, "--dump", self.dump, "--min-score", "8", "--format", "json")
        self.assertEqual(code, 0, err)
        leads = {x["person"]: x for x in json.loads(out)}
        self.assertIn("I1", leads)
        self.assertIn("I2", leads)


class MalformedDumpTest(unittest.TestCase):
    def test_a_dump_without_events_or_places_still_reads_with_empty_years(self):
        dump = {"objects": {"people": DUMP["objects"]["people"], "families": []}}
        people = C.tree_people(dump)
        self.assertEqual(len(people), 2)
        self.assertEqual(people[0]["years"], [])
        self.assertEqual(people[0]["places"], set())

    def test_min_score_zero_with_no_candidates_gives_no_lead_instead_of_stopping(self):
        rows = [{"surname": "Zorvalo", "given": "Quirze", "place": "", "year": None}]
        self.assertEqual(C.cross(rows, [], 0), [])


class CloseBoundsTest(unittest.TestCase):
    def test_upper_bounds_only_skip_impossible_pairs(self):
        class Counted(difflib.SequenceMatcher):
            full = quick = 0

            def ratio(self):
                type(self).full += 1
                return super().ratio()

            def quick_ratio(self):
                type(self).quick += 1
                return super().quick_ratio()

        with mock.patch.object(C.difflib, "SequenceMatcher", Counted):
            self.assertFalse(C.close("", "zorvalo"))
            self.assertFalse(C.close("z", "zorvaloparedes"))  # length bound
            self.assertFalse(C.close("abcde", "azwuv"))  # letter bound
            self.assertFalse(C.close("abcde", "edcba"))  # enough letters, wrong order
            self.assertTrue(C.close("a" * 17 + "bbb", "a" * 17 + "ccc"))  # exactly 0.85
            self.assertEqual((Counted.quick, Counted.full), (3, 2))

    def test_short_and_long_pairs_match_the_plain_ratio(self):
        small = ["".join(chars) for n in range(5) for chars in itertools.product("aé", repeat=n)]
        rng = random.Random(752)
        long = [("".join(rng.choices("âñabc", k=rng.randint(195, 240))), "".join(rng.choices("âñabc", k=rng.randint(195, 240))))
                for _ in range(20)]  # over 200 characters difflib drops popular letters
        for a, b in [*itertools.product(small, repeat=2), *long]:
            expected = bool(a and b) and difflib.SequenceMatcher(None, a, b).ratio() >= 0.85
            self.assertEqual(C.close(a, b), expected, (a, b))


if __name__ == "__main__":
    unittest.main()


class OwnEventTest(unittest.TestCase):
    """A birth or death the person only witnessed is not theirs."""

    def dump(self, role, kind=lambda name: name):
        people = [{"handle": "a", "gramps_id": "I1",
                   "primary_name": {"first_name": "Marie", "surname_list": [{"surname": "Dupré"}]},
                   "parent_family_list": [],
                   "event_ref_list": [{"ref": "b"}, {"ref": "wb", "role": role}, {"ref": "wd", "role": role}]}]
        events = [{"handle": "b", "type": kind("Birth"), "date": {"dateval": [0, 0, 1800, False]}},
                  {"handle": "wb", "type": kind("Baptism"), "date": {"dateval": [0, 0, 1840, False]}, "place": "p1"},
                  {"handle": "wd", "type": kind("Death"), "date": {"dateval": [0, 0, 1850, False]}}]
        return {"objects": {"people": people, "events": events,
                            "places": [{"handle": "p1", "name": {"value": "Saint-Arnoult"}}], "families": []}}

    def test_a_witnessed_baptism_and_death_are_not_the_persons_years(self):
        for role in ("Witness", {"_class": "EventRoleType", "string": "Witness"}, "Godparent"):
            with self.subTest(role=role):
                person = C.tree_people(self.dump(role))[0]
                self.assertEqual((person["births"], person["deaths"], person["years"]), ([1800], [], [1800]))
                self.assertEqual(len(C.tree_people(self.dump(role), no_death=True)), 1)
                self.assertEqual(person["places"], set())

    def row_score(self, role):
        """The score of an index row for Marie Dupré, born 1800 in Saint-Arnoult, against the one person."""
        row = {"given": C.norm("Marie"), "surname": C.norm("Dupré"), "year": 1800, "place": C.norm("Saint-Arnoult")}
        return C.score(row, C.tree_people(self.dump(role))[0])[0]

    def test_the_place_of_a_witnessed_event_gives_no_place_points(self):
        own = self.row_score("Primary")
        for role in ("Witness", {"_class": "EventRoleType", "string": "Witness"}, "Godparent"):
            with self.subTest(role=role):
                self.assertEqual(own - self.row_score(role), 2)  # the two points of a place the person was not in
        self.assertEqual(self.row_score(None), own)

    def test_an_own_event_counts_with_or_without_a_role_and_in_either_shape(self):
        as_object = lambda name: {"_class": "EventType", "string": name}  # noqa: E731
        for role in ("Primary", {"_class": "EventRoleType", "string": "Primary"}, "", None):
            for kind in (lambda name: name, as_object):
                with self.subTest(role=role, shape=kind("x")):
                    person = C.tree_people(self.dump(role, kind))[0]
                    self.assertEqual((person["births"], person["deaths"]), ([1800, 1840], [1850]))
                    self.assertEqual(C.tree_people(self.dump(role, kind), no_death=True), [])
