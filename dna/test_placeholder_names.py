"""A match list whose first and last name cells are both placeholders: the match has no name. Invented data."""
import os
import tempfile
import unittest

import gwt_dna as D
from test_gwt_dna import FakeGrampsWeb, fx, run

HEAD = "Match ID,First Name,Last Name,Shared DNA\n"


class PlaceholderNames(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())

    def ops(self, body):
        path = os.path.join(self.dir, "matches.csv")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(HEAD + body)
        return run("ftdna", [path])

    def people(self, body):
        return [(o["first_name"], o["surname"]) for o in self.ops(body)[0] if o["op"] == "add_person"]

    def test_two_matches_with_placeholder_names_are_two_people_with_no_name(self):
        ops, _, _ = self.ops("K-01,Private,Private,40\nK-02,Private,Private,35\n")
        people = [o for o in ops if o["op"] == "add_person"]
        self.assertEqual([(o["first_name"], o["surname"]) for o in people],
                         [("(no name, FamilyTreeDNA K-01)", ""), ("(no name, FamilyTreeDNA K-02)", "")])
        self.assertFalse(any(o.get("allow_namesake") for o in people))

    @unittest.skipIf(FakeGrampsWeb is None, "gwt-apply needs requests")
    def test_the_change_list_is_one_gwt_apply_accepts(self):
        from gwt_apply.ops import validate
        ops, _, _ = self.ops("K-01,Private,Private,40\nK-02,<Private>,Unknown,35\n")
        self.assertEqual(validate(ops), [])

    def test_every_pair_of_placeholders_is_no_name(self):
        for first, last in (("Private", "Private"), ("<Private>", "<Private>"), ("Anonymous", "Unknown"),
                            ("unknown", "PRIVATE")):
            with self.subTest(first=first, last=last):
                self.assertEqual(self.people(f"K-01,{first},{last},40\n"), [("(no name, FamilyTreeDNA K-01)", "")])

    def test_one_usable_part_is_kept(self):
        self.assertEqual(self.people("K-01,Tomas,Private,40\n"), [("Tomas", "")])
        self.assertEqual(self.people("K-01,Private,Zorvalo,40\n"), [("", "Zorvalo")])
        self.assertEqual(self.people("K-01,Tomas,Zorvalo,40\n"), [("Tomas", "Zorvalo")])

    def test_a_placeholder_pair_with_no_id_is_skipped_like_any_row_with_no_name(self):
        ops, _, rep = self.ops(",Private,Private,40\nK-02,Tomas,Zorvalo,35\n")
        self.assertEqual([(o["first_name"], o["surname"]) for o in ops if o["op"] == "add_person"], [("Tomas", "Zorvalo")])
        self.assertEqual(next(iter(rep["cols"].values()))["skipped_rows"], [2])


if __name__ == "__main__":
    unittest.main()
