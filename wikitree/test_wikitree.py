"""Integration tests: they call the public WikiTree API (network). Set GWT_NET=1 to run."""
import os
import pytest
import wikitree as w

pytestmark = [pytest.mark.integration,
              pytest.mark.skipif(os.environ.get("GWT_NET") != "1", reason="network test, set GWT_NET=1")]


def test_get_person_known_profile():
    p = w.get_person("Lechat-1")
    assert p["LastNameAtBirth"] == "Lechat" and str(p["IsLiving"]) == "0"


def test_search_excludes_living():
    for m in w.search_person(last="Lechat"):
        assert not m.get("IsLiving")
