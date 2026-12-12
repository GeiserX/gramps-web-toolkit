"""The homonym-couple check: invented couples only."""

from gwt_check import checks, selftest
from gwt_check.tree import Tree


def tree(a_groom="Paulo", a_bride=("Margarita", "Ejemplo"), b_groom="Renato", b_bride=("Margarita", "Muestra"),
         a_birth=(1820,), b_birth=(1821,), a_marriage=None, b_marriage=None):
    d = selftest.clean_tree()
    pa = selftest._new_person(d, "I9", a_groom, a_bride and "Inventado", birth=a_birth)
    ma = selftest._new_person(d, "I10", a_bride[0], a_bride[1], birth=(1822,))
    pb = selftest._new_person(d, "I11", b_groom, "Inventado", birth=b_birth)
    mb = selftest._new_person(d, "I12", b_bride[0], b_bride[1], birth=(1823,))
    pa["gender"], pb["gender"] = 1, 1
    ma["gender"], mb["gender"] = 0, 0
    fa = selftest._new_family(d, "F9", pa["handle"], ma["handle"])
    fb = selftest._new_family(d, "F10", pb["handle"], mb["handle"])
    for fam, date in ((fa, a_marriage), (fb, b_marriage)):
        if date:
            ev = selftest._get(d, "events", "E0001")
            import copy
            m = copy.deepcopy(ev)
            m.update(handle="hEM" + fam["gramps_id"], gramps_id="EM" + fam["gramps_id"], type="Marriage",
                     date=selftest._date(*date) if isinstance(date, tuple) else date, citation_list=[],
                     tag_list=[])
            d["events"].append(m)
            fam["event_ref_list"].append(selftest._ref(m["handle"], role="Family"))
    rows, _ = checks.run_checks(Tree(d))
    return [r for r in rows if r["check"] == "homonym-couple"]


def test_same_surname_same_bride_given_name_a_different_groom_is_flagged():
    assert [r["key"] for r in tree()] == ["F10,F9"]


def test_the_same_groom_or_another_bride_or_another_surname_is_not():
    assert tree(b_groom="Paulo") == []          # one groom under two brides is not this check
    assert tree(b_bride=("Josefa", "Muestra")) == []
    assert tree(b_bride=("Margarita", "Muestra"), a_birth=(1820,), b_birth=(1820,)) != []
    d = tree(a_bride=("Margarita", "Ejemplo"))  # baseline again
    assert d


def test_different_groom_surnames_are_not_flagged():
    assert tree(b_bride=("Margarita", "Muestra"), b_groom="Renato") != []
    # make the second groom's surname share nothing
    assert _with_surname("Otroapellido") == []


def _with_surname(surname):
    d = selftest.clean_tree()
    pa = selftest._new_person(d, "I9", "Paulo", "Inventado", birth=(1820,))
    ma = selftest._new_person(d, "I10", "Margarita", "Ejemplo", birth=(1822,))
    pb = selftest._new_person(d, "I11", "Renato", surname, birth=(1821,))
    mb = selftest._new_person(d, "I12", "Margarita", "Muestra", birth=(1823,))
    pa["gender"], pb["gender"] = 1, 1
    ma["gender"], mb["gender"] = 0, 0
    selftest._new_family(d, "F9", pa["handle"], ma["handle"])
    selftest._new_family(d, "F10", pb["handle"], mb["handle"])
    rows, _ = checks.run_checks(Tree(d))
    return [r for r in rows if r["check"] == "homonym-couple"]


def test_couples_far_apart_in_time_are_left_alone():
    assert tree(a_marriage=(1700,), b_marriage=(1799,)) == []     # 99 years apart
    assert tree(a_marriage=(1700,), b_marriage=(1724,)) != []     # 24 years apart


def _republican(year, month, day):
    return {**selftest._date(year, month, day), "calendar": 3}


def test_a_republican_marriage_is_compared_in_gregorian_years():
    # 1 vendemiaire an II is 22 September 1793: the same day, not 1791 years apart
    assert tree(a_marriage=_republican(2, 1, 1), b_marriage=(1793, 9, 22)) != []
    # converted, an XII marriage (1803-1804) is still far from 1700
    assert tree(a_marriage=_republican(12, 1, 1), b_marriage=(1700,)) == []


def test_a_date_that_cannot_be_converted_does_not_set_couples_apart():
    julian = {**selftest._date(1700), "calendar": 1}
    assert tree(a_marriage=julian, b_marriage=(1799,)) != []
