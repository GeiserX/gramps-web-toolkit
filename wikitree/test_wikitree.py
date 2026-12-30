"""Integration tests: they call the public WikiTree API (network). Set GWT_NET=1 to run."""
import os
import pytest
import wikitree as w

pytestmark = [pytest.mark.integration,
              pytest.mark.skipif(os.environ.get("GWT_NET") != "1", reason="network test, set GWT_NET=1")]


# A public historical surname, so no private person's profile key is written down here: the search names the
# profile the test asks for. Source: WikiTree, the public profiles of the Washington family.
PUBLIC_SURNAME = "Washington"


def test_get_person_known_profile():
    found = w.search_person(last=PUBLIC_SURNAME)
    assert found, f"no public {PUBLIC_SURNAME} profile came back to ask for"
    key = found[0].get("Name") or f"{PUBLIC_SURNAME}-1"
    p = w.get_person(key)
    assert p is not None and p["LastNameAtBirth"] == PUBLIC_SURNAME and str(p["IsLiving"]) == "0"


def test_search_excludes_living():
    matches = w.search_person(last=PUBLIC_SURNAME)
    assert matches, "the search returned nothing, so the living filter was never asked"
    for m in matches:
        assert not m.get("IsLiving")
