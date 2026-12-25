"""dup-person-fuzzy looks spellings up by the name sets that contain each other. It must compare exactly the spellings a
walk over every spelling with a shared word compared. Every name is invented."""
import random

import pytest

from gwt_check import checks

GIVEN = ["ana", "maria", "luz", "jose", "pedro", "blas", "rita"]
SURNAMES = ["erbau", "sola", "quil", "ramo", "de", "la", "torre"]


def _related(g, s, gc, sc):
    return (g, s) != (gc, sc) and (g <= gc or gc <= g) and (s <= sc or sc <= s)


def _people(rnd, n):
    return {f"h{i}": {"primary_name": {"first_name": " ".join(rnd.sample(GIVEN, rnd.randint(0, 3))),
                                       "surname_list": [{"surname": w} for w in rnd.sample(SURNAMES, rnd.randint(0, 3))]}}
            for i in range(n)}


def _index(people):
    groups, given_with = checks._name_index(people)
    return groups, given_with, checks._Related({g for g, _ in groups}), checks._Related(given_with)


@pytest.mark.parametrize("seed", range(30))
def test_the_index_finds_the_spellings_a_full_scan_finds(seed):
    groups, given_with, given, surnames = _index(_people(random.Random(seed), 5 + seed * 6))
    found = 0
    for g, s in groups:
        want = {pair for pair in groups if _related(g, s, *pair)}
        assert checks._fuzzy_candidates(given_with, given, surnames, g, s) == want
        found += len(want)
    assert found or seed < 3


def test_a_shared_name_set_is_worked_out_once():
    """A village: many spellings, few surnames. The work grows with the distinct surnames, not with the spellings."""
    people = {f"h{i}": {"primary_name": {"first_name": f"name{i}", "surname_list": [{"surname": f"surname{i % 5}"}]}}
              for i in range(200)}
    groups, given_with, given, surnames = _index(people)
    assert (len(groups), len(given_with)) == (200, 5)
    s = frozenset({"surname1"})
    assert surnames(s) is surnames(s)
    assert not any(checks._fuzzy_candidates(given_with, given, surnames, g, s) for g, s in groups)
