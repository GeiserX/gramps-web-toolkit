import json

import pytest

from gwt_kinship_cli import main


def save(tmp_path, name, value):
    path = tmp_path / name
    path.write_text(json.dumps(value), encoding="utf-8")
    return str(path)


def test_labels_and_companions(tmp_path, capsys):
    graph = save(tmp_path, "graph.json", {
        "people": {"I1": {"parents": "F1"}, "I2": {}},
        "families": {"F1": {"father": "I2", "children": ["I1"], "verified": True}}})
    rows = save(tmp_path, "facts.json", [{"id": "I2", "field": "birth", "value": 1800, "state": "verificado"}])
    checks = save(tmp_path, "checks.json", [{"kind": "person", "id": "I2", "birth": 1800, "death": 1790}])
    assert main([graph, "I1", "--rows", rows, "--checks", checks]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["labels"]["I2"]["path"] == "P"
    assert data["directos_confirmados"][0]["datos"] == [["birth", 1800]]
    assert data["colaterales_confirmados"] == []
    assert data["alertas"][0]["rule"] == "edad_imposible"


def test_raw_export_and_empty_companions(tmp_path, capsys):
    graph = save(tmp_path, "raw.json", {"records": [{"handle": "p1", "gramps_id": "I1"}]})
    empty = save(tmp_path, "empty.json", [])
    assert main([graph, "I1", "--gramps", "--rows", empty, "--checks", empty]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["labels"]["I1"]["label"] == "root"
    assert data["directos_confirmados"] == data["colaterales_confirmados"] == data["alertas"] == []


def test_unknown_root_and_invalid_companion(tmp_path, capsys):
    graph = save(tmp_path, "graph.json", {"people": {"I1": {}}, "families": {}})
    invalid = save(tmp_path, "invalid.json", {})
    for args in ([graph, "missing"], [graph, "I1", "--rows", invalid], [graph, "I1", "--checks", invalid]):
        with pytest.raises(SystemExit) as exc:
            main(args)
        assert exc.value.code == 2
        assert not capsys.readouterr().out
