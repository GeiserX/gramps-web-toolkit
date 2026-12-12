import json
import os

from gwt_check.cli import main
from gwt_check.person import find, show
from gwt_check.tree import load

TREE = os.path.join(os.path.dirname(__file__), "..", "..", "examples", "tree.json.gz")


def test_find_folds_accents_and_case():
    ids = {r["id"] for r in find(load(TREE), "TOMAS ORTEGA")}
    assert ids == {"I0008"}


def test_find_by_surname_lists_every_bearer_sorted():
    rows = find(load(TREE), "ortega")
    assert len(rows) >= 8
    assert all("Ortega" in r["name"] for r in rows)


def test_find_by_gramps_id_and_limit():
    assert [r["id"] for r in find(load(TREE), "I0002")] == ["I0002"]
    assert len(find(load(TREE), "ortega", limit=3)) == 3


def test_find_with_no_match_is_empty_and_exits_1(capsys):
    assert find(load(TREE), "zzzz") == []
    assert main(["find", "zzzz", TREE]) == 1


def test_show_has_parents_spouse_children_and_events():
    r = show(load(TREE), "I0002")
    assert r["name"] == "Mateo Ortega Ruiz"
    assert [(f["father"]["id"], f["mother"]["id"]) for f in r["parents"]] == [("I0004", "I0005")]
    assert any(c["id"] == "I0001" for f in r["families"] for c in f["children"])
    assert {"Birth"} <= {e["type"] for e in r["events"]}


def test_show_unknown_id_is_none_and_exits_1():
    assert show(load(TREE), "I9999") is None
    assert main(["show", "I9999", TREE]) == 1


def test_json_output_parses(capsys):
    assert main(["show", "I0001", TREE, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["id"] == "I0001"
    assert main(["find", "Ortega", TREE, "--json", "--limit", "2"]) == 0
    assert len(json.loads(capsys.readouterr().out)) == 2


def _cited_tree_data():
    """Invented tree with citations: person I9001, birth event with one citation and note, one citation
    of her own. Names already swept for the fixtures; book, seats and views invented."""
    return {
        "people": [{"handle": "h1", "gramps_id": "I9001", "gender": 0,
                    "primary_name": {"first_name": "Lucia", "surname_list": [{"surname": "Zorvalo"}]},
                    "event_ref_list": [{"ref": "e1", "role": "Primary"}],
                    "parent_family_list": [], "family_list": [],
                    "citation_list": ["c2"], "note_list": []}],
        "families": [],
        "events": [{"handle": "e1", "gramps_id": "E9001", "type": {"string": "Birth"},
                    "date": {"text": "1699-04-20"}, "place": "pl1", "citation_list": ["c1"]}],
        "places": [{"handle": "pl1", "gramps_id": "P9001", "name": {"value": "Villaejemplo"}}],
        "citations": [{"handle": "c1", "gramps_id": "C9001", "page": "vista 12", "confidence": 2,
                       "source_handle": "s1", "note_list": ["n1"]},
                      {"handle": "c2", "gramps_id": "C9002", "page": "folio 3", "confidence": 2,
                       "source_handle": "s1", "note_list": []}],
        "sources": [{"handle": "s1", "gramps_id": "S9001",
                     "title": "Libro inventado de bautismos de Villaejemplo"}],
        "media": [], "notes": [{"handle": "n1", "gramps_id": "N9001",
                                "text": {"string": "Asiento inventado doce, filiacion cruzada entre vistas"}}],
        "repositories": [], "tags": [],
    }


def test_show_cites_lists_event_and_person_citations():
    from gwt_check.tree import Tree
    rec = show(Tree(_cited_tree_data()), "I9001", include_cites=True)
    cr = rec["events"][0]["citation_rows"][0]
    assert cr["id"] == "C9001"
    assert cr["source"] == "Libro inventado de bautismos de Villaejemplo"
    assert cr["page"] == "vista 12"
    assert set(cr) == {"id", "source", "page"}
    assert "Asiento inventado" not in json.dumps(cr)
    assert rec["citation_rows"][0]["id"] == "C9002"
    assert rec["citation_rows"][0]["page"] == "folio 3"


def test_show_without_cites_unchanged():
    from gwt_check.tree import Tree
    rec = show(Tree(_cited_tree_data()), "I9001")
    assert "citation_rows" not in rec
    assert "citation_rows" not in rec["events"][0]


def test_cli_cites_flag_prints_and_default_does_not(tmp_path, capsys):
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(_cited_tree_data()), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--cites"]) == 0
    out = capsys.readouterr().out
    assert "C9001" in out and "vista 12" in out and "C9002" in out
    assert "Asiento inventado" not in out
    assert "N9001" not in out
    assert main(["show", "I9001", str(dump)]) == 0
    out = capsys.readouterr().out
    assert "C9001" not in out and "C9002" not in out


def test_cli_cites_json_carries_rows(tmp_path, capsys):
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(_cited_tree_data()), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--cites", "--json"]) == 0
    rec = json.loads(capsys.readouterr().out)
    rows = rec["events"][0]["citation_rows"] + rec["citation_rows"]
    assert rows[0]["id"] == "C9001"
    assert all(set(r) == {"id", "source", "page"} for r in rows)
    assert "Asiento inventado" not in json.dumps(rows)


def _locators_tree_data():
    data = _cited_tree_data()
    data["citations"][1]["private"] = True          # C9002 privada: no sale
    data["citations"].append({"handle": "c3", "gramps_id": "C9003", "page": "vista 99",
                              "confidence": 2, "source_handle": "s2", "note_list": []})
    data["sources"].append({"handle": "s2", "gramps_id": "S9002",
                            "title": "Fuente privada inventada", "private": True})
    data["events"][0]["citation_list"].append("c3")  # fuente privada: no sale
    return data


def test_locators_text_minimal(tmp_path, capsys):
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(_locators_tree_data()), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators"]) == 0
    out = capsys.readouterr().out
    assert "C9001" in out and "S9001" in out and "vista 12" in out
    assert "Libro inventado" not in out          # sin título de fuente
    assert "Asiento inventado" not in out        # sin nota de cita
    assert "C9002" not in out                    # cita privada excluida
    assert "C9003" not in out                    # fuente privada excluida
    assert "confidence" not in out


def test_locators_json_minimal(tmp_path, capsys):
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(_locators_tree_data()), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators", "--json"]) == 0
    rec = json.loads(capsys.readouterr().out)
    rows = rec["events"][0]["citation_rows"]
    assert rows == [{"id": "C9001", "source": "S9001", "page": "vista 12"}]
    assert "notes" not in rec or rec["notes"] == []
    assert all(set(r) == {"id", "source", "page"} for r in rec.get("citation_rows", []))


def _locators_free_text_data():
    data = _locators_tree_data()
    data["citations"].append({"handle": "c4", "gramps_id": "C9004",
                              "page": "vista 12 y nota marginal inventada",
                              "confidence": 2, "source_handle": "s1", "note_list": []})
    data["events"][0]["citation_list"].append("c4")
    data["people"][0]["note_list"] = ["n2"]
    data["notes"].append({"handle": "n2", "gramps_id": "N9002",
                          "text": {"string": "Nota directa inventada de la persona"}})
    return data


def test_locators_omit_free_text_page_and_person_note_text(tmp_path, capsys):
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(_locators_free_text_data()), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators"]) == 0
    out = capsys.readouterr().out
    assert "C9004" in out
    assert "nota marginal inventada" not in out
    assert "N9002" not in out
    assert "Nota directa inventada" not in out


def test_locators_json_omits_free_text_page_and_person_notes(tmp_path, capsys):
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(_locators_free_text_data()), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators", "--json"]) == 0
    rec = json.loads(capsys.readouterr().out)
    rows = rec["events"][0]["citation_rows"]
    assert {"id": "C9004", "source": "S9001"} in rows
    assert "notes" not in rec
    assert "Nota directa inventada" not in json.dumps(rec)
    assert "nota marginal inventada" not in json.dumps(rec)


def _locators_private_records_data():
    data = _locators_tree_data()
    data["events"].append({"handle": "e2", "gramps_id": "E9002", "type": {"string": "Death"},
                           "date": {"text": "1701-01-01"}, "place": "pl1",
                           "citation_list": ["c5"], "private": True})  # evento privado: no sale
    data["events"].append({"handle": "e3", "gramps_id": "E9003", "type": {"string": "Burial"},
                           "date": {"text": "1701-01-03"}, "place": "pl1",
                           "citation_list": ["c2"]})  # solo citas privadas: el evento no sale
    data["citations"].append({"handle": "c5", "gramps_id": "C9005", "page": "acta 7",
                              "confidence": 2, "source_handle": "s1", "note_list": []})
    data["people"][0]["event_ref_list"].append({"ref": "e2", "role": "Primary"})
    data["people"][0]["event_ref_list"].append({"ref": "e3", "role": "Primary"})
    return data


def test_locators_text_omit_private_events_and_hintless(tmp_path, capsys):
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(_locators_private_records_data()), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators"]) == 0
    out = capsys.readouterr().out
    assert "event E9001" in out and "C9001" in out
    assert "E9002" not in out                     # evento privado sin rastro
    assert "C9005" not in out                     # sus citas tampoco salen
    assert "E9003" not in out                     # evento sin localizadores omitido
    assert "C9002" not in out
    assert "private" not in out                   # ningún indicio indirecto


def test_locators_json_omit_private_events_and_hintless(tmp_path, capsys):
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(_locators_private_records_data()), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators", "--json"]) == 0
    rec = json.loads(capsys.readouterr().out)
    assert [e["id"] for e in rec["events"]] == ["E9001"]
    assert "E9002" not in json.dumps(rec) and "C9005" not in json.dumps(rec)
    assert "E9003" not in json.dumps(rec)


def test_locators_private_person_is_like_missing_text(tmp_path, capsys):
    data = _locators_tree_data()
    data["people"][0]["private"] = True
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(data), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators"]) == 1
    captured = capsys.readouterr()
    out, err = captured.out, captured.err
    assert out == ""                              # nada en la salida transferible
    assert err.strip() == "no person I9001"       # igual que una persona inexistente


def test_locators_private_person_is_like_missing_json(tmp_path, capsys):
    data = _locators_tree_data()
    data["people"][0]["private"] = True
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(data), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators", "--json"]) == 1
    captured = capsys.readouterr()
    out, err = captured.out, captured.err
    assert out == ""
    assert err.strip() == "no person I9001"


def _locators_private_link_data():
    data = _locators_tree_data()
    data["events"].append({"handle": "e4", "gramps_id": "E9004", "type": {"string": "Marriage"},
                           "date": {"text": "1720-02-02"}, "place": "pl1", "citation_list": ["c6"]})
    data["citations"].append({"handle": "c6", "gramps_id": "C9006", "page": "imagen 45",
                              "confidence": 2, "source_handle": "s1", "note_list": []})
    # vínculo privado persona->evento aunque persona y evento sean públicos: no sale
    data["people"][0]["event_ref_list"].append({"ref": "e4", "role": "Primary", "private": True})
    return data


def test_locators_text_private_link_hides_public_event(tmp_path, capsys):
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(_locators_private_link_data()), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators"]) == 0
    out = capsys.readouterr().out
    assert "event E9001" in out and "C9001" in out   # control público intacto
    assert "E9004" not in out                        # el vínculo privado oculta el evento
    assert "C9006" not in out                        # y su cita, aunque sea pública


def test_locators_json_private_link_hides_public_event(tmp_path, capsys):
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(_locators_private_link_data()), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators", "--json"]) == 0
    rec = json.loads(capsys.readouterr().out)
    assert [e["id"] for e in rec["events"]] == ["E9001"]
    assert "E9004" not in json.dumps(rec) and "C9006" not in json.dumps(rec)


def test_locators_public_link_control_text_and_json(tmp_path, capsys):
    data = _locators_private_link_data()
    data["people"][0]["event_ref_list"][-1] = {"ref": "e4", "role": "Primary"}  # vínculo público
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(data), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators"]) == 0
    out = capsys.readouterr().out
    assert "event E9004" in out and "cite C9006 source S9001 page imagen 45" in out
    assert main(["show", "I9001", str(dump), "--locators", "--json"]) == 0
    rec = json.loads(capsys.readouterr().out)
    assert [e["id"] for e in rec["events"]] == ["E9001", "E9004"]
    assert {"id": "C9006", "source": "S9001", "page": "imagen 45"} in rec["events"][1]["citation_rows"]


def _locators_defensive_data():
    """One dump with every defensive case: valid public rows beside malformed marks, empty marks,
    malformed references and malformed pages. The valid rows must still come out, alone."""
    data = _locators_tree_data()  # e1 con C9001 "vista 12" publica: la fila valida de control
    data["events"].append({"handle": "e4", "gramps_id": "E9004", "type": {"string": "Marriage"},
                           "date": {"text": "1720-02-02"}, "place": "pl1", "citation_list": ["c6"]})
    data["events"].append({"handle": "e5", "gramps_id": "E9005", "type": {"string": "Death"},
                           "date": {"text": "1721-03-03"}, "place": "pl1", "citation_list": ["c7"],
                           "private": 1})                       # marca con numero: oculta
    data["events"].append({"handle": "e6", "gramps_id": "E9006", "type": {"string": "Burial"},
                           "date": {"text": "1721-03-05"}, "place": "pl1", "citation_list": ["c7"],
                           "private": ""})                      # marca vacia: oculta
    data["events"].append({"handle": "e8", "gramps_id": "E9008", "type": {"string": "Baptism"},
                           "date": {"text": "1699-04-21"}, "place": "pl1", "citation_list": ["c9"],
                           "private": False})                   # falso booleano exacto: visible
    data["citations"].append({"handle": "c6", "gramps_id": "C9006", "page": "imagen 45",
                              "confidence": 2, "source_handle": "s1", "note_list": []})
    data["citations"].append({"handle": "c7", "gramps_id": "C9007", "page": "acta 8",
                              "confidence": 2, "source_handle": "s1", "note_list": []})
    data["citations"].append({"handle": "c8", "gramps_id": "C9008", "page": "folio 9",
                              "confidence": 2, "source_handle": "s1", "note_list": [],
                              "private": "TRUE"})               # marca con texto: oculta
    data["citations"].append({"handle": "c9", "gramps_id": "C9009", "page": "vista 3",
                              "confidence": 2, "source_handle": "s4", "note_list": []})
    data["citations"].append({"handle": "c10", "gramps_id": "C9010", "page": "acta 2",
                              "confidence": 2, "source_handle": "s1", "note_list": [],
                              "private": None})                 # marca nula: oculta
    data["citations"].append({"handle": "c11", "gramps_id": "C9011", "page": "acta 5",
                              "confidence": 2, "source_handle": "s3", "note_list": []})
    data["citations"].append({"handle": "c12", "gramps_id": "C9012", "page": 77,  # pagina no texto: se omite
                              "confidence": 2, "source_handle": "s1", "note_list": []})
    data["sources"].append({"handle": "s3", "gramps_id": "S9003",
                            "title": "Fuente cero inventada", "private": 0})   # marca 0: oculta
    data["sources"].append({"handle": "s4", "gramps_id": "S9004",
                            "title": "Fuente valida inventada", "private": False})
    data["events"][0]["citation_list"] += ["c8", "c10", "c11", "c12", {"handle": "cx"}, 7]
    data["people"][0]["event_ref_list"] = [
        {"ref": "e1", "role": "Primary"},
        {"ref": "e4", "role": "Primary", "private": "yes"},    # vinculo con marca de texto: oculta
        {"ref": "e5", "role": "Primary"},
        {"ref": "e6", "role": "Primary"},
        {"ref": "e8", "role": "Primary", "private": False},    # vinculo visible de control
        {"ref": ["e1"]},                                       # referencia mal formada: se omite, no interrumpe
        "e1",                                                  # referencia no objeto: idem
        {"role": "Primary"},                                   # sin ref: idem
    ]
    return data


_HIDDEN_DEFENSIVE = ("E9004", "E9005", "E9006", "C9006", "C9007", "C9008", "C9010", "C9011", "S9003")


def test_locators_defensive_text_valid_rows_survive(tmp_path, capsys):
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(_locators_defensive_data()), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators"]) == 0
    out = capsys.readouterr().out
    assert "event E9001" in out and "cite C9001 source S9001 page vista 12" in out
    assert "event E9008" in out and "cite C9009 source S9004 page vista 3" in out
    assert "cite C9012 source S9001" in out                     # pagina mal formada: fila sin pagina
    assert " 77" not in out
    for hidden in _HIDDEN_DEFENSIVE:
        assert hidden not in out, hidden


def test_locators_defensive_json_valid_rows_survive(tmp_path, capsys):
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(_locators_defensive_data()), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators", "--json"]) == 0
    rec = json.loads(capsys.readouterr().out)
    assert [e["id"] for e in rec["events"]] == ["E9001", "E9008"]
    rows1 = rec["events"][0]["citation_rows"]
    assert {"id": "C9001", "source": "S9001", "page": "vista 12"} in rows1
    assert {"id": "C9012", "source": "S9001"} in rows1          # sin pagina: la pagina no era texto
    assert rec["events"][1]["citation_rows"] == [{"id": "C9009", "source": "S9004", "page": "vista 3"}]
    assert all(h not in json.dumps(rec) for h in _HIDDEN_DEFENSIVE)


def test_locators_defensive_person_marks_close(tmp_path, capsys):
    for mark in (1, "", None, "yes"):
        data = _locators_tree_data()
        data["people"][0]["private"] = mark
        dump = tmp_path / "tree.json"
        dump.write_text(json.dumps(data), encoding="utf-8")
        assert main(["show", "I9001", str(dump), "--locators"]) == 1, repr(mark)
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err.strip() == "no person I9001"


def test_locators_defensive_false_marks_stay_visible(tmp_path, capsys):
    data = _locators_tree_data()
    data["events"][0]["private"] = False
    data["citations"][0]["private"] = False
    data["sources"][0]["private"] = False
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(data), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators"]) == 0
    out = capsys.readouterr().out
    assert "event E9001" in out and "cite C9001 source S9001 page vista 12" in out


def test_locators_defensive_container_types(tmp_path, capsys):
    data = _locators_defensive_data()
    data["events"].append({"handle": "e9", "gramps_id": "E9009", "type": {"string": "Census"},
                           "date": {"text": "1722-01-01"}, "place": "pl1",
                           "citation_list": "c1"})              # contenedor no lista: el evento no sale
    data["people"][0]["event_ref_list"].append({"ref": "e9", "role": "Primary"})
    data["people"][0]["citation_list"] = {"handle": "c2"}      # contenedor no lista: sin filas de persona
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(data), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators", "--json"]) == 0
    rec = json.loads(capsys.readouterr().out)
    assert [e["id"] for e in rec["events"]] == ["E9001", "E9008"]   # controles públicos intactos
    assert "E9009" not in json.dumps(rec)
    assert rec["citation_rows"] == []


def test_locators_defensive_event_ref_container_not_list(tmp_path, capsys):
    data = _locators_defensive_data()
    data["people"][0]["event_ref_list"] = {"ref": "e1"}        # contenedor no lista: ninguna asociación
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(data), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators", "--json"]) == 0
    rec = json.loads(capsys.readouterr().out)
    assert rec["id"] == "I9001"                                # la persona sigue saliendo
    assert rec["events"] == []                                 # sin asociaciones publicadas
    assert rec["citation_rows"] == []                          # c2 es privada


def test_locators_defensive_output_id_contract(tmp_path, capsys):
    data = _locators_defensive_data()
    data["events"].append({"handle": "e10", "gramps_id": "Bautismo de Lucia Zorvalo, texto libre",
                           "type": {"string": "Baptism"}, "date": {"text": "1699-04-21"},
                           "place": "pl1", "citation_list": ["c13"]})
    data["citations"].append({"handle": "c13", "gramps_id": {"id": "C9013"},  # estructura: no sale
                              "page": "acta 1", "confidence": 2,
                              "source_handle": "s1", "note_list": []})
    data["citations"].append({"handle": "c14", "gramps_id": "C9014", "page": "acta 3",
                              "confidence": 2, "source_handle": "s5", "note_list": []})
    data["sources"].append({"handle": "s5", "gramps_id": "fuente del archivo municipal"})  # texto libre
    data["events"][0]["citation_list"] += ["c14"]
    data["people"][0]["event_ref_list"].append({"ref": "e10", "role": "Primary"})
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(data), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators", "--json"]) == 0
    rec = json.loads(capsys.readouterr().out)
    assert rec["id"] == "I9001"
    assert [e["id"] for e in rec["events"]] == ["E9001", "E9008"]   # controles intactos
    blob = json.dumps(rec)
    assert "texto libre" not in blob and "archivo municipal" not in blob
    assert "C9013" not in blob and "C9014" not in blob
    assert all(set(r) <= {"id", "source", "page"} for e in rec["events"] for r in e["citation_rows"])


def test_locators_defensive_bad_person_id_is_like_missing(tmp_path, capsys):
    data = _locators_tree_data()
    data["people"][0]["gramps_id"] = ["I9001"]                 # estructura en el id pedido
    dump = tmp_path / "tree.json"
    dump.write_text(json.dumps(data), encoding="utf-8")
    assert main(["show", "I9001", str(dump), "--locators"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.strip() == "no person I9001"


def test_dates_keep_range_quality_and_calendar_and_plain_dates_are_unchanged():
    from gwt_check.person import date_of

    def d(dateval, **kw):
        return date_of({"date": {"dateval": dateval, "text": "", **kw}})
    assert d([4, 3, 1805, False]) == "1805-03-04" and d([0, 0, 1805, False], modifier=3) == "about 1805"
    assert d([0, 0, 1805, False, 0, 0, 1820, False], modifier=4) == "between 1805 and 1820"
    assert d([0, 0, 1805, False, 0, 0, 1820, False], modifier=5) == "from 1805 to 1820"
    assert d([0, 0, 1805, False], quality=1) == "est. 1805" and d([0, 0, 1805, False], quality=2) == "calc. 1805"
    assert d([14, 7, 13, False], calendar=3) == "0013-07-14 (French Republican)"


def test_a_structured_primary_role_counts_and_prints_as_text():
    from gwt_check.tree import Tree
    data = _cited_tree_data()
    data["events"][0]["date"] = {"dateval": [20, 4, 1699, False], "text": ""}
    data["people"][0]["event_ref_list"] = [{"ref": "e1", "role": {"string": "Primary"}}]
    tree = Tree(data)
    assert find(tree, "I9001")[0]["birth"] == "1699-04-20"
    assert show(tree, "I9001")["events"][0]["role"] == "Primary"
    data["people"][0]["event_ref_list"] = [{"ref": "e1", "role": {"string": "Witness"}}]
    assert find(Tree(data), "I9001")[0]["birth"] == ""
