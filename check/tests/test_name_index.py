"""dup-person-fuzzy looks spellings up by the name sets that contain each other. It must compare the spellings a walk over
every spelling with a shared word compared, in the same order. Every name is invented."""
import os
import random
import subprocess
import sys

import pytest

from gwt_check import checks

GIVEN = ["ana", "maria", "luz", "jose", "pedro", "blas", "rita"]
SURNAMES = ["erbau", "sola", "quil", "ramo", "torre", "vado", "mora"]


def _walked(by_surname, by_given, g, s):
    """The reference: every spelling on the shorter list of shared words."""
    by_s, by_g = sum(len(by_surname[t]) for t in s), sum(len(by_given[t]) for t in g)
    pool = (by_surname[t] for t in s) if by_s <= by_g else (by_given[t] for t in g)
    return {pair for lst in pool for pair in lst if checks._fuzzy_related(g, s, *pair)}


def _person(given, *surnames, **more):
    return {"primary_name": {"first_name": given, "surname_list": [{"surname": w} for w in surnames]}, **more}


def _people(rnd, n):
    return {f"h{i}": _person(" ".join(rnd.sample(GIVEN, rnd.randint(0, 3))), *rnd.sample(SURNAMES, rnd.randint(0, 3)))
            for i in range(n)}


@pytest.mark.parametrize("cost", ["counted", "always the index"])
@pytest.mark.parametrize("seed", range(30))
def test_the_index_finds_the_spellings_the_walk_finds_in_its_order(seed, cost, monkeypatch):
    if cost != "counted":
        monkeypatch.setattr(checks._NameSets, "cost", lambda self, words: 0)
        monkeypatch.setattr(checks, "SHORT_WALK", -1)
    groups, by_surname, by_given = checks._name_index(_people(random.Random(seed), 5 + seed * 12))
    spellings, found = checks._Spellings(groups, by_surname, by_given), 0
    for g, s in groups:
        want = _walked(by_surname, by_given, g, s)
        assert list(spellings.candidates(g, s)) == list(want)
        assert want == {pair for pair in groups if checks._fuzzy_related(g, s, *pair)}
        found += len(want)
    assert found or seed < 3


class _Counted(frozenset):
    """A set of name words that counts how often it is compared."""
    compared = 0

    def __le__(self, other):
        _Counted.compared += 1
        return frozenset.__le__(self, other)

    __hash__ = frozenset.__hash__


def _comparisons(names, monkeypatch):
    """How many times two sets of name words are compared, over every spelling."""
    real = checks._name_parts
    monkeypatch.setattr(checks, "_name_parts", lambda p: tuple(_Counted(part) for part in real(p)))
    groups, by_surname, by_given = checks._name_index({f"h{i}": _person(*n) for i, n in enumerate(names)})
    assert len(groups) == len(names)
    spellings = checks._Spellings(groups, by_surname, by_given)
    counts = []
    for find in (spellings.candidates, lambda g, s: _walked(by_surname, by_given, g, s)):
        _Counted.compared = 0
        for g, s in groups:
            find(g, s)
        counts.append(_Counted.compared)
    monkeypatch.undo()
    return counts


def test_a_village_of_few_names_takes_far_fewer_comparisons_than_the_walk(monkeypatch):
    names = [(f"g{i % 12} g{i % 11 + 12}", f"s{i % 13}", f"s{i % 7 + 13}") for i in range(12 * 11 * 7)]
    index, walk = _comparisons(names, monkeypatch)
    assert index * 5 < walk


@pytest.mark.parametrize("names", [
    [(f"given{i}", "Comun", f"sur{i}") for i in range(300)],  # one surname word everyone shares, all else rare
    [(f"comun given{i}", f"sur{i}") for i in range(300)],  # the same on the side of the given names
    [(f"given{i}", "Comun") if i % 2 else (f"given{i}", "Comun", f"sur{i}") for i in range(300)],
    [(f"given{i}", f"s{i % 20}", f"s{i % 19 + 20}") for i in range(300)],  # rare given names in a village
    [(f"g{i % 8} given{i}", "Comun", f"sur{i}") for i in range(400)],  # given names shared by a few dozen
])
def test_a_rare_name_costs_no_more_than_the_walk(names, monkeypatch):
    index, walk = _comparisons(names, monkeypatch)
    assert index <= walk


def test_a_tree_of_rare_names_builds_no_name_sets(monkeypatch):
    monkeypatch.setattr(checks, "_NameSets", lambda sides: pytest.fail("the name sets were built"))
    groups, *index = checks._name_index({f"h{i}": _person(f"given{i}", "Comun", f"sur{i}") for i in range(200)})
    spellings = checks._Spellings(groups, *index)
    assert not any(spellings.candidates(g, s) for g, s in groups)


def test_a_shared_name_set_is_worked_out_once():
    sets = checks._NameSets([(frozenset({"ana", str(i)}), frozenset({"erbau"})) for i in range(5)])
    assert sets.related(frozenset({"ana"})) is sets.related(frozenset({"ana"}))


SHARED_IDS = """
from gwt_check import checks
from test_name_index import _person, _walked

INDEXED = checks._Spellings.candidates

def findings(ids):
    people = {h: _person(name, "Quil", handle=h, gramps_id=gid, event_ref_list=[{"ref": "b", "role": "Primary"}])
              for h, name, gid in zip("abc", ("Luz", "Luz C", "Luz W"), ids)}
    tree = {"people": people, "families": {}, "events": {"b": {"handle": "b", "type": "Birth",
                                                              "date": {"dateval": [0, 0, 1801, False]}}}}
    out = checks.Findings()
    checks.fuzzy_person_checks(tree, out, lambda *_: True, {})
    return [(f["key"], f["detail"]) for f in out.items]

for ids in (("I1", "I2", "I2"), ("", "", ""), ("I1", "I1", "I1")):
    checks._Spellings.candidates = lambda self, g, s: _walked(self.by_surname, self.by_given, g, s)
    want = findings(ids)
    checks._Spellings.candidates = INDEXED
    checks._NameSets.cost, checks.SHORT_WALK = lambda self, words: 0, -1
    assert findings(ids) == want and len(want) == 1, (ids, findings(ids), want)
"""


@pytest.mark.parametrize("hashseed", range(6))
def test_people_with_one_id_or_none_keep_the_wording_of_their_finding(hashseed):
    """Luz Quil may be Luz C Quil or Luz W Quil. Those two have one Gramps ID, so one finding, worded by the first."""
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(os.path.dirname(here))
    path = os.pathsep.join([here, os.path.dirname(here), *(os.path.join(root, d) for d in ("core", "rank"))])
    r = subprocess.run([sys.executable, "-c", SHARED_IDS], capture_output=True, text=True, check=False,
                       env={**os.environ, "PYTHONHASHSEED": str(hashseed), "PYTHONPATH": path})
    assert r.returncode == 0, r.stderr
