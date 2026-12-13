import gwt_kinship as k

P = {
 "M": {"name": "Tomas", "birth": 1850, "parents": "F1"},
 "F": {"name": "Padre", "birth": 1820, "parents": "F2"},
 "Mo": {"name": "Madre", "birth": 1822, "parents": None},
 "GP": {"name": "Abuelo", "birth": 1790, "parents": None},
 "GM": {"name": "Abuela", "birth": 1792, "parents": None},
 "T": {"name": "Tio", "birth": 1818, "parents": "F2"},
 "Pr": {"name": "Primo", "birth": 1845, "parents": "F3"},
 "Es": {"name": "EsposaTio", "birth": 1820, "parents": None},
 "X": {"name": "Ajeno", "birth": 1760, "parents": None},
}
F = {
 "F1": {"father": "F", "mother": "Mo", "children": ["M"], "verified": True},
 "F2": {"father": "GP", "mother": "GM", "children": ["F", "T"], "verified": True},
 "F3": {"father": "T", "mother": "Es", "children": ["Pr"], "verified": False},
}

def test_labels():
    l = k.label_all(P, F, "M")
    assert l["M"]["label"] == "root"
    assert l["GP"]["label"] == "directo" and l["GP"]["path"] == "P-P"
    assert l["GM"]["path"] == "P-M" and l["GM"]["generation"] == 2
    assert l["T"]["label"] == "colateral" and l["T"]["confirmed"]
    assert l["Pr"]["label"] == "colateral" and not l["Pr"]["confirmed"]
    assert l["Es"]["label"] == "politico"
    assert l["X"]["label"] == "sin_conexion"

def test_unverified_link_breaks_confirmation():
    F2 = {**F, "F2": {**F["F2"], "verified": False}}
    l = k.label_all(P, F2, "M")
    assert l["F"]["confirmed"] and not l["GP"]["confirmed"]

def test_root_lists_only_verified():
    l = k.label_all(P, F, "M")
    rows = [{"id": "GP", "field": "birth", "value": 1790, "state": "verificado"},
            {"id": "GM", "field": "birth", "value": 1792, "state": "hipotesis"},
            {"id": "T", "field": "birth", "value": 1818, "state": "verificado"},
            {"id": "Pr", "field": "birth", "value": 1845, "state": "verificado"}]
    d, c = k.root_lists(l, rows)
    assert [i["id"] for i in d] == ["GP"]
    assert [i["id"] for i in c] == ["T"]   # Pr link unverified

def test_crosscheck():
    rows = [
        {"kind": "marriage", "id": "F", "cert_year": 1810, "event_year": 1815},
        {"kind": "baptism", "id": "F", "birth_year": 1820, "bapt_year": 1825},
        {"kind": "person", "id": "X", "birth": 1760, "death": 1750},
        {"kind": "grandparents", "id": "M", "side": "paterno", "names": ["Otro", "Otra"]},
        {"kind": "merge", "a": "F", "b": "Pr"},
    ]
    rules = {r["rule"] for r in k.crosscheck(P, F, rows)}
    assert {"cert_antes_de_boda", "bautismo_vs_nacimiento", "edad_imposible",
            "abuelos_cruzados", "fusion_padres_distintos"} <= rules

def test_ok_grandparents_and_ages():
    rows = [{"kind": "grandparents", "id": "M", "side": "paterno", "names": ["Abuelo", "Abuela"]}]
    assert k.crosscheck(P, F, rows) == []

def test_parent_age():
    P2 = {**P, "Pr": {**P["Pr"], "birth": 1825}}   # father T born 1818 -> 7
    out = k.crosscheck(P2, F, [])
    assert any(r["rule"] == "edad_padres" and r["id"] == "Pr" for r in out)


def test_gramps_adapter():
    import gwt_kinship_gramps as g
    ex = {
        "records": [
            {"handle": "h1", "gramps_id": "I1", "primary_name": {"first_name": "Tomas", "surname_list": [{"surname": "Zorvalo"}]},
             "event_ref_list": [{"ref": "e1"}], "birth_ref_index": 0, "death_ref_index": -1, "parent_family_list": ["f1"]},
            {"handle": "h2", "gramps_id": "I2", "primary_name": {"first_name": "Jose", "surname_list": [{"surname": "Zorvalo"}]},
             "event_ref_list": [], "birth_ref_index": -1, "death_ref_index": -1, "parent_family_list": []}],
        "families": [{"handle": "f1", "gramps_id": "F1", "father_handle": "h2", "mother_handle": None,
                      "child_ref_list": [{"ref": "h1"}], "tag_list": ["t1"]}],
        "events": [{"handle": "e1", "date": {"dateval": [1, 2, 1850, False]}}],
        "tags": [{"handle": "t1", "name": "verificado"}]}
    people, fams = g.to_graph(ex)
    assert people["I1"]["birth"] == 1850 and people["I1"]["parents"] == "F1"
    assert fams["F1"]["verified"] and fams["F1"]["father"] == "I2"
    lab = k.label_all(people, fams, "I1")
    assert lab["I2"]["label"] == "directo" and lab["I2"]["confirmed"]


def test_accents_case_and_two_families():
    import gwt_kinship as k
    people = {"c": {"name": "C", "parents": ["f1", "f2"]}, "a": {"name": "ÁNGEL", "parents": None},
              "b": {"name": "Rosa", "parents": None}, "m": {"name": "Mar", "parents": None},
              "d": {"name": "D", "parents": ["f1", "f2"]}}
    fams = {"f1": {"father": "a", "mother": "b", "children": ["c"]}, "f2": {"father": None, "mother": "m", "children": ["c"]}}
    assert "m" in k.ancestors(people, fams, "c")
    rows = [{"kind": "grandparents", "id": "c", "side": "paterno", "names": ["angel"]}, {"kind": "merge", "a": "c", "b": "d"}]
    assert k.crosscheck(people, fams, rows) == []


def test_label_all_root_children_are_not_collateral_and_names_overlap():
    import gwt_kinship as k
    people = {"r": {"name": "R", "parents": "f1"}, "p": {"name": "P", "parents": "f2"}, "s": {"name": "S", "parents": "f1"},
              "kid": {"name": "K", "parents": "f3"}, "gp": {"name": "Rita Querval", "parents": None}}
    fams = {"f1": {"father": "p", "mother": None, "children": ["r", "s"]},
            "f2": {"father": "gp", "mother": None, "children": ["p"]},
            "f3": {"father": "r", "mother": None, "children": ["kid"]}}
    lab = k.label_all(people, fams, "r")
    assert lab["s"]["label"] == "colateral" and lab["kid"]["label"] == "descendiente"
    rows = [{"kind": "grandparents", "id": "r", "side": "paterno", "names": ["Rita Querval Zerlan"]}]
    assert k.crosscheck(people, fams, rows) == []


def test_connections_cycle_and_implex_counted_once():
    import gwt_connections as c
    def P(h, g): return dict(handle=h, gramps_id=g, primary_name=dict(first_name=h, surname_list=[dict(surname='X')]))
    d = dict(ppl=[P('a', 'P1'), P('b', 'I1'), P('c', 'I2')],
             fam=[dict(gramps_id='F1', father_handle='b', mother_handle='c', child_ref_list=[dict(ref='a', citation_list=[1])]),
                  dict(gramps_id='F2', father_handle='a', mother_handle=None, child_ref_list=[dict(ref='b', citation_list=[1])])])
    r = c.check(d, 'P1')   # a -> b -> a is a cycle: must terminate
    assert r['people'] == 3


def test_descendant_with_cousin_beats_collateral_label_and_keeps_directo_in_cycle():
    people = {**P, "K": {"name": "Hijo", "birth": 1875, "parents": "F4"}}
    fams = {
        **F,
        "F3": {**F["F3"], "verified": True},
        "F4": {"father": "M", "mother": "Pr", "children": ["K"], "verified": True},
    }
    lab = k.label_all(people, fams, "M")
    assert lab["K"]["label"] == "descendiente"
    rows = [{"id": "K", "field": "birth", "value": 1875, "state": "verificado"},
            {"id": "T", "field": "birth", "value": 1818, "state": "verificado"}]
    _, cols = k.root_lists(lab, rows)
    assert [i["id"] for i in cols] == ["T"]
    # Cyclic input: direct ancestor keeps 'directo', never overwritten by 'descendiente'.
    cp = {"A": {"name": "A", "birth": 1760, "parents": "FA"}, "B": {"name": "B", "birth": 1790, "parents": "FB"}}
    cf = {"FA": {"father": "B", "mother": None, "children": ["A"], "verified": True},
          "FB": {"father": "A", "mother": None, "children": ["B"], "verified": True}}
    clab = k.label_all(cp, cf, "A")
    assert clab["A"]["label"] == "root" and clab["B"]["label"] == "directo"


def test_merge_reordered_parent_families_does_not_warn():
    people = {
        "a": {"name": "A", "parents": ["F1", "F2"]},
        "b": {"name": "B", "parents": ["F2", "F1"]},
        "c": {"name": "C", "parents": ["F1"]},
        "f1": {"name": "F1", "parents": None},
        "m1": {"name": "M1", "parents": None},
        "f2": {"name": "F2", "parents": None},
        "m2": {"name": "M2", "parents": None},
    }
    fams = {
        "F1": {"father": "f1", "mother": "m1", "children": ["a", "b", "c"]},
        "F2": {"father": "f2", "mother": "m2", "children": ["a", "b"]},
    }
    assert k.crosscheck(people, fams, [{"kind": "merge", "a": "a", "b": "b"}]) == []
    diff = k.crosscheck(people, fams, [{"kind": "merge", "a": "a", "b": "c"}])
    assert any(r["rule"] == "fusion_padres_distintos" for r in diff)
