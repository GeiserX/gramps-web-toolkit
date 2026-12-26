import io, json, os, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout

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

    def test_tied_name_matches_keep_candidate_reasons_and_warning_in_either_order(self):
        from pathlib import Path

        names_only = {"handle": "a", "gramps_id": "IFICT1", "primary_name": {
            "first_name": "Nelia Varo", "surname_list": [{"surname": "Zorvalo"}]}}
        near_year = {"handle": "b", "gramps_id": "IFICT2", "primary_name": {
            "first_name": "Nelia", "surname_list": [{"surname": "Zorvalo"}]},
            "event_ref_list": [{"ref": "e-fict", "role": "Primary"}]}
        event = {"handle": "e-fict", "type": "Birth", "date": {"dateval": [0, 0, 1840, False]}}
        Path(self.idx).write_text("surname,given,year,place,ref\nZorvalo,Nelia Varo,1850,,FICT-1\n",
                                  encoding="utf-8")
        expected = [{"person": "IFICT1", "why": "apellido+nombre+nombre completo+homonimo?", "homonym": True},
                    {"person": "IFICT2", "why": "apellido+nombre+ano~"}]
        args = (self.idx, "--dump", self.dump, "--compare", "--common", "2")
        outputs = []
        default_outputs = []
        for people in ([names_only, near_year], [near_year, names_only]):
            Path(self.dump).write_text(json.dumps({"objects": {"people": people, "events": [event]}}),
                                       encoding="utf-8")
            _, normal_json, _ = self.run_(*args, "--format", "json")
            normal, = json.loads(normal_json)
            self.assertEqual(set(normal), {"score", "person", "why", "row", "ref", "ties", "compare", "homonym"})
            self.assertEqual((normal["person"], normal["why"], normal["compare"]),
                             ("IFICT1,IFICT2", expected[0]["why"], {}))
            _, normal_tsv, _ = self.run_(*args)
            normal_fields = normal_tsv.rstrip("\n").split("\t")
            self.assertEqual((len(normal_fields), normal_fields[2], normal_fields[-1]), (6, expected[0]["why"], ""))
            default_outputs.append((normal_json, normal_tsv))
            code, output, _ = self.run_(*args, "--tie-details", "--format", "json")
            self.assertEqual(code, 0)
            lead, = json.loads(output)
            self.assertEqual(lead["person"], "IFICT1,IFICT2")
            self.assertEqual(lead["score"], 8)
            self.assertEqual(lead["ties"], 2)
            self.assertIs(lead["homonym"], True)
            self.assertEqual(lead["candidates"], expected)
            self.assertEqual(lead["compare"], {})
            code, text, _ = self.run_(*args, "--tie-details")
            self.assertEqual(code, 0)
            fields = text.rstrip("\n").split("\t")
            self.assertEqual(len(fields), 6)
            self.assertEqual(fields[2], " | ".join(f'{c["person"]}: {c["why"]}' for c in expected))
            self.assertEqual(fields[-1], "")
            outputs.append((output, text))
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(default_outputs[0], default_outputs[1])
        _, output, _ = self.run_(self.idx, "--dump", self.dump, "--tie-details", "--format", "json")
        lead, = json.loads(output)
        self.assertNotIn("homonym", lead)
        self.assertNotIn("homonimo?", lead["why"])
        self.assertTrue(all("homonym" not in c for c in lead["candidates"]))
        self.assertNotIn("compare", lead)

    def test_tied_lead_has_warning_when_only_later_candidate_is_a_possible_namesake(self):
        row = {"raw": {}, "ref": "FICT-2"}
        tied = [((8, ["apellido", "nombre", "ano~"]), {"id": "IFICT2", "surnames": ["zavril"]}),
                ((8, ["apellido", "nombre", "nombre completo"]), {"id": "IFICT9", "surnames": ["zavril"]})]
        default = C.lead_of(row, 8, tied, True, {"zavril": 2}, 2)
        self.assertEqual(default["person"], "IFICT2,IFICT9")
        self.assertIs(default["homonym"], True)
        self.assertNotIn("candidates", default)
        self.assertEqual(default["why"], "apellido+nombre+ano~+homonimo?")
        lead = C.lead_of(row, 8, tied, True, {"zavril": 2}, 2, tie_details=True)
        self.assertIs(lead["homonym"], True)
        self.assertNotIn("homonym", lead["candidates"][0])
        self.assertIs(lead["candidates"][1]["homonym"], True)
        self.assertEqual(lead["compare"], {})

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


if __name__ == "__main__":
    unittest.main()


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
        import difflib
        from unittest.mock import patch

        class Counted(difflib.SequenceMatcher):
            full = 0
            quick = 0

            def ratio(self):
                type(self).full += 1
                return super().ratio()

            def quick_ratio(self):
                type(self).quick += 1
                return super().quick_ratio()

        with patch.object(C.difflib, 'SequenceMatcher', Counted):
            self.assertFalse(C.close('', 'zorvalo'))
            self.assertFalse(C.close('z', 'zorvaloparedes'))  # length bound
            self.assertFalse(C.close('abcde', 'azwuv'))  # multiset bound
            self.assertFalse(C.close('abcde', 'edcba'))  # enough letters, wrong order
            self.assertTrue(C.close('a' * 17 + 'bbb', 'a' * 17 + 'ccc'))  # inclusive 0.85
            self.assertEqual((Counted.quick, Counted.full), (3, 2))

    def test_exhaustive_small_and_seeded_long_pairs_match_original(self):
        from difflib import SequenceMatcher
        from itertools import product
        from random import Random

        small = [''.join(chars) for n in range(5) for chars in product('aé', repeat=n)]
        rng = Random(752)
        long = [(''.join(rng.choices('âñabc', k=a)), ''.join(rng.choices('âñabc', k=b)))
                for a, b in ((rng.randint(195, 240), rng.randint(195, 240)) for _ in range(20))]
        for a, b in [*product(small, repeat=2), *long]:
            expected = bool(a and b) and SequenceMatcher(None, a, b).ratio() >= 0.85
            self.assertEqual(C.close(a, b), expected, (a, b))


class OwnEventTest(unittest.TestCase):
    def test_own_dates_and_places_only_and_witness_death_does_not_hide_person(self):
        dump = {'people': [{'gramps_id': 'IZ1', 'primary_name': {'surname_list': [{'surname': 'Zorvalo'}]}, 'event_ref_list': [
            {'ref': 'a', 'role': {'string': 'Primary'}}, {'ref': 'b', 'role': 'Witness'},
            {'ref': 'c', 'role': {'string': 'Godparent'}}, {'ref': 'd', 'role': {}}, {'ref': 'm'}]}],
            'events': [{'handle': handle, 'type': kind, 'place': handle, 'date': {'dateval': [1, 1, year, False]}}
                       for handle, kind, year in [('a', {'string': 'Birth'}, 1750), ('b', 'Death', 1780),
                                                  ('c', 'Baptism', 1781), ('d', 'Birth', 1782),
                                                  ('m', 'Marriage', 1775)]],
            'places': [{'handle': h, 'name': {'value': 'Villazul ' + h}} for h in 'abcdm']}
        person, = C.tree_people(dump, no_death=True)
        self.assertEqual(person['births'], [1750])
        self.assertEqual(person['deaths'], [])
        self.assertEqual(person['places'], {'villazul a', 'villazul m'})
        dump['people'][0]['event_ref_list'][1]['role'] = {'string': 'Primary'}
        self.assertEqual(C.tree_people(dump, no_death=True), [])

    def test_bad_event_references_and_malformed_types_provide_no_place_evidence(self):
        dump = {'people': [{'gramps_id': 'IZ1', 'primary_name': {'surname_list': [{'surname': 'Zorvalo'}]},
                            'event_ref_list': [None, 'evt', {'ref': []}, {'ref': {}}, {'ref': 'evt'},
                                               {'role': 'Primary', 'ref': 'bad'}]}],
                'events': [{'handle': 'evt', 'type': 'Birth', 'place': 'p1', 'date': {'dateval': [1, 1, 1751, False]}},
                           {'handle': 'bad', 'type': {'string': []}, 'place': 'p2'}],
                'places': [{'handle': 'p1', 'name': {'value': 'Villazul'}},
                           {'handle': 'p2', 'name': {'value': 'Sierra Quirell'}}]}
        person, = C.tree_people(dump, no_death=True)
        self.assertEqual(person['places'], {'villazul'})
        self.assertEqual(person['births'], [1751])
        dump['people'][0]['event_ref_list'] = True
        person, = C.tree_people(dump, no_death=True)
        self.assertEqual(person['places'], set())

    def test_malformed_type_without_bad_refs_does_not_add_place(self):
        dump = {'people': [{'gramps_id': 'IZ1', 'primary_name': {'surname_list': [{'surname': 'Zorvalo'}]},
                            'event_ref_list': [{'role': 'Primary', 'ref': 'bad'}]}],
                'events': [{'handle': 'bad', 'type': {'string': []}, 'place': 'p2'}],
                'places': [{'handle': 'p2', 'name': {'value': 'Sierra Quirell'}}]}
        person, = C.tree_people(dump)
        self.assertEqual(person['places'], set())

    def test_non_event_objects_and_bad_event_handles_are_not_indexed(self):
        good = {'handle': 'event-1', 'type': 'Birth'}
        self.assertEqual(C.events_by_handle([None, 'event-1', {}, {'handle': []}, {'handle': ''}, good]),
                         {'event-1': good})
        self.assertEqual(C.events_by_handle({'event-1': good}), {})
        self.assertEqual(C.events_by_handle(True), {})
