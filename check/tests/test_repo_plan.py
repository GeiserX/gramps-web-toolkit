"""`plan_repositories`: the repository classification as proposed gwt-apply ops. Every name, ID and address here is
invented."""

import copy
import json
import socket
import sys
from pathlib import Path

import pytest

from gwt_check import repos, selftest
from gwt_check.tree import Tree


def _tree(rows, *, repositories=None):
    """clean_tree (R0001 "Archivo Diocesano de Ejemplo", linked source S0001) plus one unlinked source per row:
    (gramps_id, field, text)."""
    data = selftest.clean_tree()
    base = data["sources"][0]
    for n, (sid, field, text) in enumerate(rows):
        data["sources"].append({**copy.deepcopy(base), "handle": f"hs{n}", "gramps_id": sid, "title": f"Libro {n}",
                                "author": "", "pubinfo": "", "reporef_list": [], field: text})
    for n, extra in enumerate(repositories or []):
        data["repositories"].append({**copy.deepcopy(data["repositories"][0]), "handle": f"hr{n}", **extra})
    return Tree(data)


def _held(plan):
    return {h["source"]: h["reason"] for h in plan["held"]}


def test_plan_links_a_named_repository_and_adds_one_many_sources_name():
    plan = repos.plan_repositories(_tree([
        ("S0101", "title", "Padrón del Archivo Diocesano de Ejemplo"),
        ("S0102", "title", "Mairie de Villa Inventada, état civil"),
        ("S0103", "author", "Mairie de Villa Inventada"),
        ("S0104", "title", "Museo de Pueblo Inventado"),          # one source only: held, never added
        ("S0105", "pubinfo", "Foto en poder de la familia"),      # names nothing: neither planned nor held
    ]))
    add = [op for op in plan["ops"] if op["op"] == "add_repository"]
    assert len(add) == 1 and add[0]["name"] == "Mairie de Villa Inventada" and add[0]["type"] == "Archive"
    links = {op["source"]: op["repository"] for op in plan["ops"] if op["op"] == "link_repository"}
    assert links == {"S0101": "R0001", "S0102": "key:" + add[0]["key"], "S0103": "key:" + add[0]["key"]}
    assert _held(plan) == {"S0104": "few_sources"}
    assert all(op["ruling"] == "" for op in plan["ops"])
    assert "S0001" not in links and "S0105" not in links   # already linked; names nothing


def test_plan_min_sources_one_adds_a_repository_for_a_single_source():
    plan = repos.plan_repositories(_tree([("S0104", "title", "Museo de Pueblo Inventado")]), min_sources=1)
    assert [op["op"] for op in plan["ops"]] == ["add_repository", "link_repository"]
    assert plan["ops"][0]["type"] == "Museum" and not plan["held"]


@pytest.mark.parametrize("text", [
    "Letter to the Archivo Diocesano de Ejemplo", "Reply from the Archivo Diocesano de Ejemplo",
    "Carta del Archivo Diocesano de Ejemplo", "Respuesta: Archivo Diocesano de Ejemplo",
    "Lettre aux Archivo Diocesano de Ejemplo", "Réponse de l'Archivo Diocesano de Ejemplo",
    "E-mail, Archivo Diocesano de Ejemplo", "Courriel - Archivo Diocesano de Ejemplo",
    "Enquiry to Archivo Diocesano de Ejemplo"])
def test_plan_holds_letters_emails_and_requests_in_each_language(text):
    plan = repos.plan_repositories(_tree([("S0201", "title", text)]))
    assert not plan["ops"] and _held(plan) == {"S0201": "correspondence"}


def test_plan_holds_correspondence_named_in_the_publication_info_and_in_new_institutions():
    plan = repos.plan_repositories(_tree([
        ("S0211", "pubinfo", "Archivo Diocesano de Ejemplo; solicitud 12"),
        ("S0212", "title", "Mairie de Villa Inventada"),
        ("S0213", "title", "Mairie de Villa Inventada"),
        ("S0214", "title", "Mairie de Villa Inventada, lettres reçues"),
    ]))
    assert _held(plan) == {"S0211": "correspondence", "S0214": "correspondence"}
    assert {op.get("source") for op in plan["ops"]} == {None, "S0212", "S0213"}


@pytest.mark.parametrize("text", ["Archivo Diocesano de Ejemplo, Cartagena",
                                  "Archivo Diocesano de Ejemplo: mailbox",
                                  "Archivo Diocesano de Ejemplo, Lettreville",
                                  "Archivo Diocesano de Ejemplo, Requestor"])
def test_plan_needs_a_whole_correspondence_word(text):
    plan = repos.plan_repositories(_tree([("S0221", "title", text)]))
    assert [op["source"] for op in plan["ops"]] == ["S0221"] and not plan["held"]


def test_plan_holds_a_source_that_names_several_repositories():
    plan = repos.plan_repositories(_tree([("S0301", "title", "Archivo Diocesano de Ejemplo y Fondo Inventado")],
                                         repositories=[{"gramps_id": "R0002", "name": "Fondo Inventado", "urls": []}]))
    assert not plan["ops"]
    assert plan["held"] == [{"source": "S0301", "reason": "names_several", "repositories": ["R0001", "R0002"]}]


def test_plan_holds_sources_and_repositories_it_cannot_name():
    plan = repos.plan_repositories(_tree([
        ("", "title", "Archivo Diocesano de Ejemplo"),             # source with no Gramps ID
        ("S0402", "title", "Mairie de Villa Inventada"),
        ("S0402", "title", "Mairie de Villa Inventada"),            # two sources share an ID
        ("S0403", "title", "Fondo Sin Id, legajo 3"),               # names a repository that has no Gramps ID
    ], repositories=[{"gramps_id": None, "name": "Fondo Sin Id", "urls": []}]))
    assert not plan["ops"]
    assert sorted((h["source"], h["reason"]) for h in plan["held"]) == [
        ("", "no_id"), ("S0402", "repeated_id"), ("S0402", "repeated_id"), ("S0403", "no_id")]


def test_plan_keys_never_collide_for_names_that_fold_to_one_slug():
    rows = [("S0501", "title", "Archivo d'Inventia"), ("S0502", "title", "Archivo d'Inventia"),
            ("S0503", "title", "Archivo d Inventia"), ("S0504", "title", "Archivo d Inventia"),
            ("S0505", "title", "Archivo Архив"), ("S0506", "title", "Archivo Архив"),
            ("S0507", "title", "Archivo Летопись"), ("S0508", "title", "Archivo Летопись")]
    plan = repos.plan_repositories(_tree(rows))
    adds = [op for op in plan["ops"] if op["op"] == "add_repository"]
    assert len(adds) == 4 and len({op["key"] for op in adds}) == 4
    assert all(op["key"].startswith("add-repo-archivo-") and len(op["key"]) <= 70 for op in adds)
    keys = [op["key"] for op in plan["ops"]]
    assert len(keys) == len(set(keys))
    script_only = repos._repository_key("Архив")
    assert script_only.startswith("add-repo-") and len(script_only) > len("add-repo-")


def test_plan_refuses_a_repeated_key(monkeypatch):
    monkeypatch.setattr(repos, "_repository_key", lambda name: "add-repo-same")
    tree = _tree([("S0511", "title", "Mairie de Ville Une"), ("S0512", "title", "Mairie de Ville Une"),
                  ("S0513", "title", "Mairie de Ville Deux"), ("S0514", "title", "Mairie de Ville Deux")])
    with pytest.raises(ValueError, match="share a key"):
        repos.plan_repositories(tree)


@pytest.mark.parametrize("name, kind", [("Biblioteca Municipal de Inventia", "Library"),
                                        ("Bibliothèque de Villeinventée", "Library"),
                                        ("Hemeroteca de Inventia", "Library"), ("Musée de Villeinventée", "Museum"),
                                        ("Parroquia de San Inventado", "Church"), ("Paroisse Saint-Inventé", "Church"),
                                        ("Archives départementales d'Inventie", "Archive"),
                                        ("Ayuntamiento de Villa Inventada", "Archive")])
def test_plan_types_a_new_repository_by_its_opening_word(name, kind):
    plan = repos.plan_repositories(_tree([("S0601", "title", name), ("S0602", "title", name)]))
    assert [(op["name"], op["type"]) for op in plan["ops"] if op["op"] == "add_repository"] == [(name, kind)]


def test_plan_reports_repository_hygiene():
    data_repos = [{"gramps_id": "R0002", "name": "Fondo Uno", "urls": [{"path": "https://www.fondos.example.org/a"}]},
                  {"gramps_id": "R0003", "name": "Fondo Dos", "urls": [{"path": "http://fondos.example.org:8080/b"}]},
                  {"gramps_id": "R0004", "name": "Fondo Tres",
                   "urls": [{"path": "https://fondos.example.org.invalid/"}]},
                  {"gramps_id": "R0005", "name": "Fondo Cuatro", "urls": [], "address_list": [{"city": "Inventia"}]},
                  {"gramps_id": None, "name": "Fondo Cinco", "urls": [], "address_list": []}]
    tree = _tree([], repositories=data_repos)   # R0001: no URL, no address; S0001 links it with no call number
    hy = repos.plan_repositories(tree)["hygiene"]
    assert hy == {"repositories_without_url_or_address": ["", "R0001"],
                  "repositories_sharing_a_host": {"fondos.example.org": ["R0002", "R0003"]},
                  "links_without_call_number": 1}
    for s in tree.objs["sources"].values():
        for r in s.get("reporef_list") or []:
            r["call_number"] = "Leg. 1"
    assert repos.repository_hygiene(tree)["links_without_call_number"] == 0


def test_classify_keeps_its_report_shape():
    rep = repos.classify_repositories(_tree([("S0701", "title", "Carta al Archivo Diocesano de Ejemplo")]))
    assert set(rep) == {"names_existing", "names_other", "names_nothing"}
    assert set(rep["names_existing"][0]) == {"source", "title", "repositories", "fields", "certain"}


def test_write_plan_writes_a_new_file_gwt_apply_refuses_until_ruled(tmp_path):
    plan = repos.plan_repositories(_tree([("S0801", "title", "Archivo Diocesano de Ejemplo, legajo 1"),
                                          ("S0802", "title", "Mairie de Villa Inventada"),
                                          ("S0803", "title", "Mairie de Villa Inventada")]))
    out = tmp_path / "plan.jsonl"
    assert repos.write_plan(plan, str(out)) == 4
    ops = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert ops == plan["ops"]
    with pytest.raises(FileExistsError):
        repos.write_plan(plan, str(out))
    assert [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()] == ops
    apply_dir = Path(__file__).resolve().parents[2] / "apply"
    sys.path.insert(0, str(apply_dir))
    try:
        ops_mod = pytest.importorskip("gwt_apply.ops")
    finally:
        sys.path.remove(str(apply_dir))
    errors = ops_mod.validate(ops)
    assert len(errors) == 4 and all("no ruling" in e for e in errors)
    assert ops_mod.validate([{**op, "ruling": "read the source"} for op in ops]) == []


def test_write_plan_refuses_an_op_that_carries_a_ruling(tmp_path):
    plan = {"ops": [{"op": "link_repository", "key": "k", "ruling": "x", "source": "S1", "repository": "R1"}]}
    with pytest.raises(ValueError, match="ruling"):
        repos.write_plan(plan, str(tmp_path / "p.jsonl"))
    assert not (tmp_path / "p.jsonl").exists()


def test_plan_reads_only_the_tree_it_is_given(monkeypatch):
    def no_network(*a, **kw):
        raise AssertionError("the plan opened a socket")
    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    plan = repos.plan_repositories(_tree([("S0901", "title", "https://archives.example.org/x Mairie de Ville"),
                                          ("S0902", "title", "Mairie de Ville")]))
    assert plan["ops"]


def test_print_plan_counts_and_cuts(capsys):
    plan = repos.plan_repositories(_tree([("S1001", "title", "Mairie de Ville Une"),
                                          ("S1002", "title", "Mairie de Ville Une"),
                                          ("S1003", "title", "Carta al Archivo Diocesano de Ejemplo"),
                                          ("S1004", "title", "Museo de Inventia")]))
    repos.print_plan(plan, 1)
    out = capsys.readouterr().out
    assert "proposed: 1 new repositories, 2 links" in out and "... 2 more (--limit, or --json)" in out
    assert "held, never planned: correspondence 1, few_sources 1" in out
    assert "proposals only" in out


def test_a_source_naming_a_repository_with_an_id_and_one_without_is_held():
    plan = repos.plan_repositories(_tree([("S0801", "title", "Fondo Uno y Fondo Dos, legajo 1")], repositories=[
        {"gramps_id": "R0801", "name": "Fondo Uno", "urls": []}, {"gramps_id": None, "name": "Fondo Dos", "urls": []}]))
    assert not plan["ops"]
    assert [(h["source"], h["reason"], h["repositories"]) for h in plan["held"]] == [
        ("S0801", "names_several", ["", "R0801"])]


def test_a_link_to_a_repository_id_two_repositories_share_is_held():
    tree = _tree([("S0802", "title", "Fondo Uno, legajo 2"), ("S0803", "title", "Fondo Tres, legajo 3")], repositories=[
        {"gramps_id": "R0802", "name": "Fondo Uno", "urls": []}, {"gramps_id": "R0802", "name": "Otro Fondo", "urls": []},
        {"gramps_id": "R0803", "name": "Fondo Tres", "urls": []}])
    plan = repos.plan_repositories(tree)
    assert [(op["source"], op["repository"]) for op in plan["ops"]] == [("S0803", "R0803")]
    assert _held(plan) == {"S0802": "repeated_id"}
