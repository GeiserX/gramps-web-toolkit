"""The Ahnentafel follows parents by birth, whatever the order of a person's parent families. All data is invented."""

import pytest

from gwt_check.compare import ahnentafel, compare_ahnentafel
from gwt_check.report import check
from gwt_check.tree import TYPES, Tree, load

from test_check import _to_xml

NOT_BIRTH = ["Adopted", "Stepchild", "Foster", "Sponsored", "None", "Tutelado"]


def _data(*families, order=None):
    """A tree from (family, father, mother, frel, mrel[, child]) rows; the child is `kid` unless given.

    `kid` lists its parent families in the order of the rows, or in `order`.
    """
    data = {t: [] for t in TYPES}
    people = {}

    def person(h):
        return people.setdefault(h, {"handle": h, "gramps_id": h.upper(), "change": 1,
                                     "family_list": [], "parent_family_list": []})

    person("kid")
    for fam, father, mother, frel, mrel, *child in families:
        child = child[0] if child else "kid"
        for parent in filter(None, (father, mother)):
            person(parent)["family_list"].append(fam)
        person(child)["parent_family_list"].append(fam)
        ref = {"ref": child, "frel": frel, "mrel": mrel}
        data["families"].append({"handle": fam, "gramps_id": fam.upper(), "change": 1, "father_handle": father,
                                 "mother_handle": mother,
                                 "child_ref_list": [{k: v for k, v in ref.items() if v is not None}]})
    if order:
        people["kid"]["parent_family_list"] = order
    data["people"] = list(people.values())
    return data


def _numbers(*families, **kw):
    return dict(ahnentafel(Tree(_data(*families, **kw)), "KID"))


@pytest.mark.parametrize("relation", NOT_BIRTH)
def test_birth_family_is_followed_when_another_family_is_listed_first(relation):
    got = _numbers(("f_other", "other_pa", "other_ma", relation, relation),
                   ("f_birth", "pa", "ma", "Birth", "Birth"),
                   ("f_up", "grandpa", "grandma", "Birth", "Birth", "pa"))
    assert got == {1: "kid", 2: "pa", 3: "ma", 4: "grandpa", 5: "grandma"}


def test_root_report_counts_the_birth_line():
    # the adoptive father has parents of his own: following him gave 5 numbers instead of 3
    data = _data(("f_adopt", "other_pa", "other_ma", "Adopted", "Adopted"),
                 ("f_birth", "pa", "ma", "Birth", "Birth"),
                 ("f_up", "grandpa", "grandma", "Birth", "Birth", "other_pa"))
    assert check(Tree(data), root="KID")["ahnentafel"] == {"numbers": 3, "people": 3}


@pytest.mark.parametrize("relation", NOT_BIRTH)
def test_each_parent_of_a_mixed_family_is_read_on_its_own(relation):
    assert _numbers(("f1", "step_pa", "ma", relation, "Birth")) == {1: "kid", 3: "ma"}
    assert _numbers(("f1", "pa", "step_ma", "Birth", relation)) == {1: "kid", 2: "pa"}


def test_birth_father_and_birth_mother_may_come_from_two_families():
    assert _numbers(("f1", "step_pa", "ma", "Stepchild", "Birth"),
                    ("f2", "pa", "step_ma", "Birth", "Stepchild")) == {1: "kid", 2: "pa", 3: "ma"}


@pytest.mark.parametrize("relation", NOT_BIRTH)
def test_parents_who_are_not_by_birth_get_no_number_even_alone(relation):
    assert _numbers(("f1", "other_pa", "other_ma", relation, relation)) == {1: "kid"}


@pytest.mark.parametrize("relation", ["Unknown", "", None, {"_class": "ChildRefType", "string": "Unknown"}])
def test_a_link_with_no_stated_relation_is_still_followed(relation):
    assert _numbers(("f1", "pa", "ma", relation, relation)) == {1: "kid", 2: "pa", 3: "ma"}
    # also behind an adoptive family, and one parent at a time
    assert _numbers(("f0", "other_pa", "other_ma", "Adopted", "Adopted"),
                    ("f1", "pa", "ma", relation, "Foster")) == {1: "kid", 2: "pa"}
    assert _numbers(("f1", "pa", "ma", relation, "Birth")) == {1: "kid", 2: "pa", 3: "ma"}


def test_a_family_without_the_child_ref_is_still_followed():
    data = _data(("f1", "pa", "ma", "Birth", "Birth"))
    data["families"][0]["child_ref_list"] = []  # its own finding: family-backlink
    assert dict(ahnentafel(Tree(data), "KID")) == {1: "kid", 2: "pa", 3: "ma"}


def test_birth_wins_over_a_link_with_no_stated_relation():
    assert _numbers(("f0", "maybe_pa", "maybe_ma", "Unknown", ""),
                    ("f1", "pa", "ma", "Birth", "Birth")) == {1: "kid", 2: "pa", 3: "ma"}


def test_an_unstated_parent_of_another_family_does_not_fill_the_gap_of_the_birth_family():
    # the birth family names only the mother; her later husband is linked with no relation written
    birth, later = ("f1", "", "ma", "Birth", "Birth"), ("f2", "husband", "ma", "Unknown", "Unknown")
    assert _numbers(birth, later) == {1: "kid", 3: "ma"}
    assert _numbers(later, birth) == {1: "kid", 3: "ma"}


def test_an_empty_side_marked_birth_does_not_make_a_birth_family():
    # Gramps writes Birth by default, also for the father a family does not have
    assert _numbers(("f0", "", "other_ma", "Birth", "Adopted"),
                    ("f1", "pa", "ma", "Unknown", "Unknown")) == {1: "kid", 2: "pa", 3: "ma"}


def test_the_first_of_two_families_with_the_same_kind_of_link_wins():
    for relation in ("Birth", "Unknown"):
        assert _numbers(("f1", "pa", "ma", relation, relation),
                        ("f2", "pb", "mb", relation, relation)) == {1: "kid", 2: "pa", 3: "ma"}


def test_reordering_the_families_loses_and_changes_nothing():
    rows = ("f_adopt", "other_pa", "other_ma", "Adopted", "Adopted"), ("f_birth", "pa", "ma", "Birth", "Birth")
    old, new = Tree(_data(*rows)), Tree(_data(*rows, order=["f_birth", "f_adopt"]))
    findings, info = compare_ahnentafel(old, new, "KID")
    assert findings == [] and info["new numbers"] == {}


def _backup(tmp_path, data):
    path = tmp_path / "before.gramps"
    path.write_bytes(_to_xml(data))
    return load(str(path))


def test_a_backup_takes_its_relations_from_the_newer_dump(tmp_path):
    # a backup is loaded without relations: read alone, its adoptive parents would look lost or changed
    data = _data(("f_adopt", "other_pa", "other_ma", "Adopted", "Adopted"),
                 ("f_birth", "pa", "ma", "Birth", "Birth"))
    findings, info = compare_ahnentafel(_backup(tmp_path, data), Tree(data), "KID")
    assert findings == []
    assert info["before"] == info["after"] == {"numbers": 3, "people": 3}


def test_a_birth_link_gone_since_the_backup_is_a_lost_number(tmp_path):
    rows = ("f1", "pa", "ma", "Birth", "Birth"), ("f2", "", "ma", "Birth", "Birth")
    findings, _ = compare_ahnentafel(_backup(tmp_path, _data(*rows)), Tree(_data(rows[1])), "KID")
    assert [(f["check"], f["key"]) for f in findings] == [("ahnentafel-lost", "2 PA")]


def test_removing_an_adoptive_family_never_invents_a_changed_ancestor(tmp_path):
    # Gramps XML writes non-Birth frel/mrel on <childref>; removing adoptive f2 must not replace Unknown f1
    rows = ("f1", "pa", "ma", "Unknown", "Unknown"), ("f2", "other_pa", "other_ma", "Adopted", "Adopted")
    old_xml = _backup(tmp_path, _data(*rows))
    findings, _ = compare_ahnentafel(old_xml, Tree(_data(rows[0])), "KID")
    assert findings == []
    # A backup without relation attributes still falls back to the newer dump's relations
    stripped = _data(("f_adopt", "other_pa", "other_ma", "Birth", "Birth"),
                     ("f_birth", "pa", "ma", "Birth", "Birth"))
    real = _data(("f_adopt", "other_pa", "other_ma", "Adopted", "Adopted"),
                 ("f_birth", "pa", "ma", "Birth", "Birth"))
    findings2, _ = compare_ahnentafel(_backup(tmp_path, stripped), Tree(real), "KID")
    assert findings2 == []
