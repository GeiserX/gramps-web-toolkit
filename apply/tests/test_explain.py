import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from gwt_apply import explain
from gwt_apply import cli

P_ANA = {"op": "add_person", "key": "p-ana", "ruling": "R-1",
             "first_name": "Ana", "surname": "Example", "gender": "F"}
P_LUIS = {"op": "add_person", "key": "p-luis", "ruling": "R-1",
          "first_name": "Luis", "surname": "Sample", "gender": "M"}
FAMILY = {"op": "add_family", "key": "f-1", "ruling": "R-2",
          "father": "key:p-luis", "mother": "key:p-ana", "children": ["I0009"]}
EVENT = {"op": "add_event", "key": "e-boda", "ruling": "R-2", "family": "key:f-1",
         "type": "Marriage", "date": "1872-05-04", "place": "P0007"}
CITATION = {"op": "add_citation", "key": "c-boda", "ruling": "R-2", "source": "S0011",
            "page": "libro 3, folio 12v", "attach": [{"event": "key:e-boda"}, {"family": "key:f-1"}]}
MERGE = {"op": "merge_person", "key": "m-ana", "ruling": "R-9",
         "winner": "key:p-ana", "loser": "I0002", "reason": "misma persona en dos lecturas"}
DELETE = {"op": "delete", "key": "d-nota", "ruling": "R-9",
          "object": {"note": "N0005"}, "expect_unreferenced": True}
LINK_PROBABLE = {"op": "link_child", "key": "l-1", "ruling": "R-4",
                 "family": "F0003", "child": "key:p-ana", "probable": True}
LIST = [P_ANA, P_LUIS, FAMILY, EVENT, CITATION, MERGE, DELETE]


def narrate(ops, lang="es"):
    out = io.StringIO()
    with redirect_stdout(out):
        code = explain.run(ops, lang)
    return code, out.getvalue()


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = cli.main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def write_list(tmp, ops):
    path = os.path.join(tmp, "lista.jsonl")
    with open(path, "w", encoding="utf-8") as f:
        for op in ops:
            f.write(json.dumps(op, ensure_ascii=False) + "\n")
    return path


class Explain(unittest.TestCase):
    def test_spanish_narration_with_key_names(self):
        code, out = narrate(LIST)
        self.assertEqual(code, 0)
        self.assertIn("La lista tiene 7 cambios: fusiona 1, borra 1, crea 5", out)
        self.assertIn("Crea a Ana Example (mujer)", out)
        self.assertIn("Crea la familia de Luis Sample y Ana Example con 1 hijo", out)
        self.assertIn("a la familia Luis Sample y Ana Example", out)
        self.assertIn('página "libro 3, folio 12v", en el evento matrimonio 1872-05-04', out)
        self.assertNotIn("key:", out)

    def test_english_narration(self):
        _, out = narrate(LIST, "en")
        self.assertIn("The list has 7 changes: merges 1, deletes 1, creates 5", out)
        self.assertIn("Creates Ana Example (female)", out)
        self.assertIn("Creates the family of Luis Sample and Ana Example with 1 child", out)

    def test_unlink_event_is_told_as_an_unlink_that_keeps_the_event(self):
        op = {"op": "unlink_event", "key": "u-1", "ruling": "R-5", "event": "E0003", "from": {"person": "I0002"}}
        _, out = narrate([op], "en")
        self.assertIn("unlinks 1", out)
        self.assertIn("Unlinks event E0003 from", out)
        _, out = narrate([op], "es")
        self.assertIn("desvincula 1", out)
        self.assertIn("Desvincula", out)

    def test_unlink_spouse_is_told_as_an_unlink_with_its_reason(self):
        op = {"op": "unlink_spouse", "key": "u-2", "ruling": "R-5", "family": "F0911", "spouse": "I0030", "reason": "a namesake"}
        _, out = narrate([op], "en")
        self.assertIn("unlinks 1", out)
        self.assertIn("Unlinks I0030", out)
        _, out = narrate([op], "es")
        self.assertIn("Quita a I0030", out)

    def test_vital_pointer_and_estimate_have_counts_and_labels(self):
        ops = [dict(op="set_vital_pointer", person="key:p-ana", event="E0001", vital="birth"),
               dict(op="estimated_date", person="I0003", vital="death", year=1880, way="about", rule="example")]
        _, out = narrate([P_ANA, *ops], "en")
        self.assertIn("changes 2, creates 1", out)
        self.assertIn("Points birth of Ana Example at E0001", out)

    def test_explain_never_enters_the_revert_or_snapshot_mode(self):
        for args in (["--revert", "missing", "--pre", "missing", "--apply"], ["--save-snapshot", "missing"]):
            code, _, err = run_cli(["--explain", *args])
            self.assertEqual(code, 2)
            self.assertIn("--explain needs a change list", err)

    def test_delete_and_merge_warn(self):
        _, out = narrate(LIST)
        self.assertIn("OJO: toca lo que ya existe: 1 borrado, 1 fusión", out)

    def test_a_quiet_list_does_not_warn(self):
        _, out = narrate([P_ANA, EVENT])
        self.assertNotIn("OJO", out)

    def test_plural(self):
        ops = [MERGE, dict(MERGE, key="m-2", loser="I0003"), DELETE]
        _, out = narrate(ops)
        self.assertIn("1 borrado, 2 fusiones", out)

    def test_an_unknown_key_keeps_its_text(self):
        op = {"op": "add_event", "key": "e-x", "ruling": "R-1", "person": "key:p-nadie", "type": "Birth"}
        _, out = narrate([op])
        self.assertIn("a la persona p-nadie", out)

    def test_a_family_of_raw_ids_uses_them_as_they_are(self):
        op = {"op": "add_family", "key": "f-x", "ruling": "R-1", "father": "I0001", "mother": "key:p-ana"}
        event = {"op": "add_event", "key": "e-x", "ruling": "R-1", "family": "key:f-x", "type": "Marriage"}
        _, out = narrate([P_ANA, op, event])
        self.assertIn("Crea la familia de I0001 y Ana Example", out)
        self.assertIn("a la familia I0001 y Ana Example", out)

    def test_a_long_note_is_cut(self):
        note = {"op": "add_note", "key": "n-1", "ruling": "R-1",
                "text": "palabra " * 30, "attach": [{"person": "I0001"}]}
        _, out = narrate([note])
        line = [l for l in out.splitlines() if l.startswith("1.")][0]
        self.assertLess(len(line), 120)
        self.assertIn("...", line)

    def test_a_probable_link_is_marked(self):
        _, out = narrate([P_ANA, LINK_PROBABLE])
        self.assertIn("Vincula a Ana Example como hijo/a de la familia F0003 (probable)", out)

    def test_cli_explain(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = run_cli([write_list(tmp, LIST), "--explain"])
        self.assertEqual(code, 0)
        self.assertIn("La lista tiene 7 cambios", out)

    def test_cli_explain_refuses_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, _ = run_cli([write_list(tmp, LIST), "--explain", "--apply"])
        self.assertEqual(code, 2)

    def test_cli_explain_refuses_a_bad_lang(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, _ = run_cli([write_list(tmp, LIST), "--explain", "--lang", "fr"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
