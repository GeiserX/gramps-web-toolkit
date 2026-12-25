"""The import and the audit look couples, pages and look-alikes up instead of trying every pair. Every name is invented."""
import random

import pytest

import gwt_gedcom.audit as audit_mod
import gwt_gedcom.mapping as mapping
from gwt_apply.dupes import Couple, Who, _alike, _same_couple
from test_gedcom import by_op, ged, read, run

GIVEN = ["Ana", "Ána", "Luz", "Blas", "Rita"]
SURNAMES = ["Erbau", "Sola", "de Erbau Sola", "de Quil"]


def _file(rnd, families):
    rows = ["0 HEAD"]
    for i in range(families * 2):
        rows += [f"0 @I{i}@ INDI", f"1 NAME {rnd.choice(GIVEN)} /{rnd.choice(SURNAMES)}/", "1 BIRT", "2 DATE 1700"]
    for i in range(families):
        husb, wife = rnd.sample(range(families * 2), 2)
        rows += [f"0 @F{i}@ FAM", f"1 HUSB @I{husb}@", f"1 WIFE @I{wife}@"]
    return ged("\n".join(rows + ["0 TRLR"]))


@pytest.mark.parametrize("seed", range(12))
def test_look_alike_couples_are_those_a_full_comparison_finds(seed):
    ops, rep = run(_file(random.Random(seed), 14))
    people = {f"key:{o['key']}": Who(o["key"], o["first_name"], o["surname"]) for o in by_op(ops, "add_person")}
    earlier, found = [], 0
    for op in by_op(ops, "add_family"):
        pair = (op["father"], op["mother"])
        mine = Couple(f"key:{op['key']}", people[pair[0]], people[pair[1]])
        want = [c.ref for c, other in earlier if other != pair and _same_couple(mine, c)]
        assert op.get("new_couple_of", []) == want
        found += len(want)
        earlier.append((mine, pair))
    assert found and rep["preflight"] == []


def test_families_are_compared_only_with_couples_of_the_same_given_names(monkeypatch):
    rows, calls = ["0 HEAD"], []
    for i in range(40):
        rows += [f"0 @H{i}@ INDI", f"1 NAME Blas{i} /Erbau/", "1 BIRT", "2 DATE 1700",
                 f"0 @W{i}@ INDI", f"1 NAME Ana{i} /Sola/", "1 BIRT", "2 DATE 1700",
                 f"0 @F{i}@ FAM", f"1 HUSB @H{i}@", f"1 WIFE @W{i}@"]
    monkeypatch.setattr(mapping, "_same_couple", lambda a, b: calls.append(1) or _same_couple(a, b))
    ops, _ = run(ged("\n".join(rows + ["0 TRLR"])))
    assert len(by_op(ops, "add_family")) == 40 and calls == []  # every pair would be 40 x 39 / 2


def test_a_page_already_shown_with_its_quality_is_not_used_twice():
    """`p 1 [quality 1]` is the name the second citation of `p 1` gets; a page the file itself calls that is another."""
    rows = ["0 HEAD", "0 @I1@ INDI", "1 NAME Ana /Ruiz/", "1 BIRT", "2 DATE 1701"]
    for page, quality in (("p 1", 3), ("p 1", 1), ("p 1 [quality 1]", 2), ("p 2", 2)):
        rows += ["2 SOUR @S1@", f"3 PAGE {page}", f"3 QUAY {quality}"]
    ops, _ = run(ged("\n".join([*rows, "0 @S1@ SOUR", "1 TITL Register", "0 TRLR"])))
    assert [c["page"] for c in by_op(ops, "add_citation")] == [
        "p 1", "p 1 [quality 1]", "p 1 [quality 1] [quality 2]", "p 2"]


def test_the_pages_in_use_are_kept_not_collected_again(monkeypatch):
    class Citations(dict):
        reads = 0

        def values(self):
            Citations.reads += 1
            return super().values()

    real = mapping.Builder.__init__

    def init(self, *a, **kw):
        real(self, *a, **kw)
        self.citations = Citations()

    monkeypatch.setattr(mapping.Builder, "__init__", init)
    rows = ["0 HEAD", "0 @I1@ INDI", "1 NAME Ana /Ruiz/", "1 BIRT", "2 DATE 1701"]
    for i in range(30):
        rows += ["2 SOUR @S1@", f"3 PAGE p {i}"]
    ops, _ = run(ged("\n".join([*rows, "0 @S1@ SOUR", "1 TITL Register", "0 TRLR"])))
    assert len(by_op(ops, "add_citation")) == 30
    assert Citations.reads <= 1  # once, to write them out


def test_people_without_a_whole_name_are_neither_reported_nor_compared(monkeypatch):
    calls = []
    monkeypatch.setattr(audit_mod, "_alike", lambda a, b: calls.append((a.first, b.first)) or _alike(a, b))
    rows = ["0 HEAD"]
    for i in range(40):  # what a file made private says of everyone alive
        rows += [f"0 @L{i}@ INDI", "1 NAME Living"]
    for i, name in enumerate(["/Ruiz/", "/Ruiz/", "Ana /Ruiz/", "ANA /Ruiz/", ""]):
        rows += [f"0 @I{i}@ INDI", f"1 NAME {name}"]
    found = audit_mod.audit(read(ged("\n".join(rows + ["0 TRLR"]))))["duplicates"]
    assert [(d["a"][:4], d["b"][:4], d["why"]) for d in found] == [("@I2@", "@I3@", "same name")]
    assert calls == [("ANA", "Ana")]
