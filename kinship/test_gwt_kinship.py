import gwt_kinship as k

P = {
 "M": {"name": "Marco", "birth": 1990, "parents": "F1"},
 "F": {"name": "Padre", "birth": 1960, "parents": "F2"},
 "Mo": {"name": "Madre", "birth": 1962, "parents": None},
 "GP": {"name": "Abuelo", "birth": 1930, "parents": None},
 "GM": {"name": "Abuela", "birth": 1932, "parents": None},
 "T": {"name": "Tio", "birth": 1958, "parents": "F2"},
 "Pr": {"name": "Primo", "birth": 1985, "parents": "F3"},
 "Es": {"name": "EsposaTio", "birth": 1960, "parents": None},
 "X": {"name": "Ajeno", "birth": 1900, "parents": None},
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

def test_marco_lists_only_verified():
    l = k.label_all(P, F, "M")
    rows = [{"id": "GP", "field": "birth", "value": 1930, "state": "verificado"},
            {"id": "GM", "field": "birth", "value": 1932, "state": "hipotesis"},
            {"id": "T", "field": "birth", "value": 1958, "state": "verificado"},
            {"id": "Pr", "field": "birth", "value": 1985, "state": "verificado"}]
    d, c = k.marco_lists(l, rows)
    assert [i["id"] for i in d] == ["GP"]
    assert [i["id"] for i in c] == ["T"]   # Pr link unverified

def test_crosscheck():
    rows = [
        {"kind": "marriage", "id": "F", "cert_year": 1950, "event_year": 1955},
        {"kind": "baptism", "id": "F", "birth_year": 1960, "bapt_year": 1965},
        {"kind": "person", "id": "X", "birth": 1900, "death": 1890},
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
    P2 = {**P, "Pr": {**P["Pr"], "birth": 1965}}   # father T born 1958 -> 7
    out = k.crosscheck(P2, F, [])
    assert any(r["rule"] == "edad_padres" and r["id"] == "Pr" for r in out)
