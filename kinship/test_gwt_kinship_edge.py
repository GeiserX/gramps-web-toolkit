"""Edge-case tests for gwt_kinship: cycle safety, rule boundaries, adapter
robustness, and pins for the semantics under review (nits from the #183
independent review, 2 Dec 2026).

Two tests are xfail: they assert the DESIRED behaviour of two nits that the
genealogy agent is fixing in #183 before merge. They turn green when the fix
lands. Two others PIN current semantics on purpose; if the fix changes them,
update the pin deliberately, never silently.
"""
import json
import subprocess
import sys

import pytest

import gwt_kinship as k
import gwt_kinship_gramps as g

# --- fixtures ---------------------------------------------------------------

P = {
 "M": {"name": "Marco", "birth": 1990, "parents": "F1"},
 "F": {"name": "Padre", "birth": 1960, "parents": "F2"},
 "Mo": {"name": "Madre", "birth": 1962, "parents": None},
 "GP": {"name": "Abuelo", "birth": 1930, "parents": None},
 "GM": {"name": "Abuela", "birth": 1932, "parents": None},
 "T": {"name": "Tio", "birth": 1958, "parents": "F2"},
 "Es": {"name": "EsposaTio", "birth": 1960, "parents": None},
 "Nu": {"name": "Nuera", "birth": 1988, "parents": None},
}
F = {
 "F1": {"father": "F", "mother": "Mo", "children": ["M"], "verified": True},
 "F2": {"father": "GP", "mother": "GM", "children": ["F", "T"], "verified": True},
 "F3": {"father": "T", "mother": "Es", "children": [], "verified": True},
 "F4": {"father": "M", "mother": "Nu", "children": [], "verified": True},
}

# --- current behaviour worth pinning ----------------------------------------

def test_cycle_terminates():
    # Corrupt input: A is B's ancestor and vice versa. Must terminate.
    p = {"A": {"name": "A", "birth": 1900, "parents": "FA"},
         "B": {"name": "B", "birth": 1930, "parents": "FB"}}
    f = {"FA": {"father": "B", "mother": None, "children": ["A"], "verified": True},
         "FB": {"father": "A", "mother": None, "children": ["B"], "verified": True}}
    lab = k.label_all(p, f, "A")
    assert lab["A"]["label"] == "root"
    assert set(lab) == {"A", "B"}  # no hang, no extra nodes


def test_politico_of_politico_not_labeled():
    # Nu is Marco's wife (politico); her own relatives stay sin_conexion.
    p = {**P, "NuMo": {"name": "MadreNuera", "birth": 1965, "parents": None}}
    f = {**F, "F5": {"father": None, "mother": "NuMo", "children": ["Nu"], "verified": True}}
    lab = k.label_all(p, f, "M")
    assert lab["Nu"]["label"] == "politico"
    assert lab["NuMo"]["label"] == "sin_conexion"


def test_baptism_boundaries():
    rows = lambda y: [{"kind": "baptism", "id": "F", "birth_year": 1960, "bapt_year": y}]
    assert k.crosscheck(P, F, rows(1960)) == []          # same year ok
    assert k.crosscheck(P, F, rows(1961)) == []          # +1 year ok
    assert k.crosscheck(P, F, rows(1962))                 # +2 flagged
    assert k.crosscheck(P, F, rows(1959))                 # before birth flagged


def test_parent_age_boundaries():
    def flag(pb, role):
        p = {"C": {"name": "C", "birth": 2000, "parents": "FC"}}
        f = {"FC": {"father": None, "mother": None, "children": ["C"], "verified": True}}
        f["FC"][role] = "PAR"
        p["PAR"] = {"name": "P", "birth": pb, "parents": None}
        return k.crosscheck(p, f, [])
    assert flag(1987, "father") == []   # 13 ok
    assert flag(1988, "father")         # 12 flagged
    assert flag(1920, "father") == []   # 80 ok
    assert flag(1919, "father")         # 81 flagged
    assert flag(1988, "mother") == []   # 12 ok
    assert flag(1989, "mother")         # 11 flagged
    assert flag(1945, "mother") == []   # 55 ok
    assert flag(1944, "mother")         # 56 flagged


def test_marco_lists_sorted_by_generation():
    lab = k.label_all(P, F, "M")
    rows = [{"id": i, "field": "birth", "value": 1900, "state": "verificado"}
            for i in ("F", "GP", "GM")]
    dirs, _ = k.marco_lists(lab, rows)
    assert [i["generation"] for i in dirs] == sorted(i["generation"] for i in dirs)


def test_adapter_dangling_child_ref_skipped():
    ex = {"records": [{"handle": "h1", "gramps_id": "I1", "primary_name": {},
                       "event_ref_list": [], "birth_ref_index": -1,
                       "death_ref_index": -1, "parent_family_list": []}],
          "families": [{"handle": "f1", "gramps_id": "F1", "father_handle": "h1",
                        "mother_handle": None,
                        "child_ref_list": [{"ref": "ghost"}], "tag_list": []}],
          "events": [], "tags": []}
    _, fams = g.to_graph(ex)
    assert fams["F1"]["children"] == []


def test_adapter_empty_name_and_no_date():
    ex = {"records": [{"handle": "h1", "gramps_id": "I1", "primary_name": {},
                       "event_ref_list": [{"ref": "e1"}], "birth_ref_index": 0,
                       "death_ref_index": -1, "parent_family_list": []}],
          "families": [], "events": [{"handle": "e1", "date": {}}], "tags": []}
    people, _ = g.to_graph(ex)
    assert people["I1"]["name"] == "" and people["I1"]["birth"] is None


# --- pins of current semantics (update deliberately when the nit is fixed) --

def test_PIN_dual_parentage_first_family_wins():
    # Nit 2 (#183 review): the adapter keeps only the FIRST parent family.
    # Here f1 is unverified and f2 verified: confirmation is lost. If the fix
    # keeps both or prefers the verified one, update this pin.
    ex = {"records": [
            {"handle": "h1", "gramps_id": "I1", "primary_name": {"first_name": "A"},
             "event_ref_list": [], "birth_ref_index": -1, "death_ref_index": -1,
             "parent_family_list": ["f1", "f2"]},
            {"handle": "h2", "gramps_id": "I2", "primary_name": {"first_name": "B"},
             "event_ref_list": [], "birth_ref_index": -1, "death_ref_index": -1,
             "parent_family_list": []}],
          "families": [
            {"handle": "f1", "gramps_id": "F1", "father_handle": None, "mother_handle": None,
             "child_ref_list": [{"ref": "h1"}], "tag_list": []},
            {"handle": "f2", "gramps_id": "F2", "father_handle": "h2", "mother_handle": None,
             "child_ref_list": [{"ref": "h1"}], "tag_list": ["t1"]}],
          "events": [], "tags": [{"handle": "t1", "name": "verificado"}]}
    people, fams = g.to_graph(ex)
    assert people["I1"]["parents"] == "F1"          # first family wins today
    lab = k.label_all(people, fams, "I1")
    assert lab["I2"]["label"] == "sin_conexion"     # father via dropped family


def test_PIN_endogamy_shortest_path_only():
    # Nit 4 (#183 review): with two paths to the same ancestor, the first
    # (shortest) discovered path decides confirmation. G is reachable from M
    # via an unverified edge (father side) and via a verified edge (mother
    # side); today it shows unconfirmed. If the fix considers all paths,
    # update this pin.
    p = {"M": {"name": "M", "birth": 1990, "parents": "F1"},
         "F": {"name": "F", "birth": 1960, "parents": "F2"},
         "Mo": {"name": "Mo", "birth": 1962, "parents": "F3"},
         "G": {"name": "G", "birth": 1930, "parents": None}}
    f = {"F1": {"father": "F", "mother": "Mo", "children": ["M"], "verified": True},
         "F2": {"father": "G", "mother": None, "children": ["F"], "verified": False},
         "F3": {"father": "G", "mother": None, "children": ["Mo"], "verified": True}}
    lab = k.label_all(p, f, "M")
    assert lab["G"]["label"] == "directo" and not lab["G"]["confirmed"]


# --- desired behaviour, xfail until the #183 nit fixes land ------------------

@pytest.mark.xfail(reason="nit 1: grandparent names compared verbatim; "
                          "accents/case must be normalised", strict=False)
def test_grandparent_names_accent_and_case_insensitive():
    p = {"M": {"name": "Marco", "birth": 1990, "parents": "F1"},
         "F": {"name": "Padre", "birth": 1960, "parents": "F2"},
         "GP": {"name": "José", "birth": 1930, "parents": None},
         "GM": {"name": "María", "birth": 1932, "parents": None}}
    f = {"F1": {"father": "F", "mother": None, "children": ["M"], "verified": True},
         "F2": {"father": "GP", "mother": "GM", "children": ["F"], "verified": True}}
    rows = [{"kind": "grandparents", "id": "M", "side": "paterno",
             "names": ["jose", "MARIA"]}]
    assert k.crosscheck(p, f, rows) == []


@pytest.mark.xfail(reason="nit 3: CLI flag without value raises IndexError; "
                          "it should exit with a usage error", strict=False)
def test_cli_flag_without_value_is_a_clean_error(tmp_path):
    graph = tmp_path / "g.json"
    graph.write_text(json.dumps({"people": {}, "families": {}}))
    proc = subprocess.run(
        [sys.executable, "gwt-kinship", str(graph), "ROOT", "--rows"],
        capture_output=True, text=True)
    # Desired: usage error (exit code 2 or a clear message), not a traceback.
    assert proc.returncode != 0
    assert "Traceback" not in proc.stderr
