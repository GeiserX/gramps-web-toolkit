"""gwt-mcp: the toolkit's own commands as protocol tools, with the policy deciding what may be served."""
import contextlib
import io
import json
import re
import time
from pathlib import Path

import pytest

import gwt_mcp

ROOT = Path(__file__).resolve().parent.parent
POLICY = gwt_mcp.load_policy()


@pytest.fixture(scope="module")
def catalogue():
    tools, _ = gwt_mcp.build_catalogue()
    return tools


def _call(request, tmp_path, catalogue, **capabilities):
    out = io.StringIO()
    gwt_mcp.serve(io.StringIO(json.dumps(request) + "\n"), out,
                  roots=[tmp_path.resolve()], capabilities=capabilities, catalogue=catalogue)
    return json.loads(out.getvalue())


def _roots(tmp_path, catalogue, **capabilities):
    return {"roots": [tmp_path.resolve()], "capabilities": capabilities, "catalogue": catalogue}


def _scripts():
    """The console scripts pyproject declares, read the way the policy test needs them."""
    text = (ROOT / "pyproject.toml").read_text().split("[project.scripts]", 1)[1].splitlines()[1:]
    lines = []
    for line in text:
        if line.startswith("["):
            break
        lines.append(line)
    return dict(re.findall(r'^([A-Za-z0-9_.-]+)\s*=\s*"([^"]+)"', "\n".join(lines), re.M))


def _tool_with(catalogue, side_effect, **wanted):
    for name, entry in sorted(catalogue.items()):
        if entry["side_effect"] != side_effect:
            continue
        if all(entry.get(key) == value for key, value in wanted.items()):
            return name, entry
    raise AssertionError(f"no {side_effect} tool with {wanted}")


# ---------------------------------------------------------------------------------------------------- the protocol


def test_initialize_answers_with_a_protocol_and_a_name(tmp_path, catalogue):
    answer = _call({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18"}}, tmp_path, catalogue)
    assert answer["result"]["protocolVersion"] == "2025-06-18"
    assert answer["result"]["serverInfo"]["name"] == "gwt-mcp"
    assert "tools" in answer["result"]["capabilities"]
    assert "--allow-write" in answer["result"]["instructions"]


def test_an_unknown_protocol_falls_back_to_the_one_this_server_speaks(tmp_path, catalogue):
    answer = _call({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "1999-01-01"}}, tmp_path, catalogue)
    assert answer["result"]["protocolVersion"] == gwt_mcp.DEFAULT_PROTOCOL


def test_a_notification_gets_no_answer(tmp_path, catalogue):
    out = io.StringIO()
    gwt_mcp.serve(io.StringIO(json.dumps({"jsonrpc": "2.0", "method": "tools/list"}) + "\n"), out,
                  roots=[tmp_path.resolve()], capabilities={}, catalogue=catalogue)
    assert out.getvalue() == ""


def test_tools_list_is_paginated_and_the_pages_do_not_repeat(tmp_path, catalogue):
    first = _call({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, tmp_path, catalogue)["result"]
    assert len(first["tools"]) == gwt_mcp.PAGE
    assert first["nextCursor"] == str(gwt_mcp.PAGE)
    second = _call({"jsonrpc": "2.0", "id": 3, "method": "tools/list",
                    "params": {"cursor": first["nextCursor"]}}, tmp_path, catalogue)["result"]
    assert not {tool["name"] for tool in first["tools"]} & {tool["name"] for tool in second["tools"]}


def test_every_tool_carries_the_schema_of_a_command(tmp_path, catalogue):
    for tool in gwt_mcp.tool_list(catalogue):
        assert tool["inputSchema"]["type"] == "object"
        assert tool["description"]
        for arg, spec in tool["inputSchema"]["properties"].items():
            assert spec["type"] in ("string", "boolean", "number", "integer", "array"), (tool["name"], arg)
            if spec["type"] == "array":
                assert spec["items"] == {"type": "string"}, (tool["name"], arg)


# ------------------------------------------------------------------------------------------- the catalogue's shape


def test_the_catalogue_is_the_toolkits_own_commands(catalogue):
    """El catalogo no se escribe a mano: sale de los comandos, y son muchos mas que los seis de antes."""
    assert len(catalogue) > 100
    assert {"fetch_quality", "fetch_crop", "fetch_viewmap", "fetch_straighten", "fetch_enhance"} <= set(catalogue)
    for name, entry in catalogue.items():
        assert entry["command"][0].startswith("gwt-") or name == "folder_report"
        assert entry["side_effect"] in gwt_mcp.SERVED


def test_a_tool_takes_the_arguments_its_command_declares(catalogue):
    crop = catalogue["fetch_crop"]
    assert {"images", "box", "frac", "grid", "halves", "min_zoom"} <= set(crop["schema"])
    assert crop["schema"]["images"]["type"] == "array"
    assert crop["schema"]["min_zoom"]["type"] == "number"
    assert crop["schema"]["halves"]["type"] == "boolean"
    assert "images" in crop["required"]


def test_the_family_tree_is_never_served(catalogue):
    """Lo que escribe en el arbol no esta en la lista, y la fila existe para que la decision este escrita."""
    for command in ("gwt-apply", "gwt-run", "gwt", "gwt-mh"):
        assert POLICY[command]["side_effect"] in ("tree", "never")
        assert POLICY[command].get("served") is False
    assert not [name for name, entry in catalogue.items()
                if entry["command"][0] in ("gwt-apply", "gwt-run", "gwt", "gwt-mh")]


def test_a_tree_command_is_not_served_even_without_the_flag():
    """La clase `tree` basta para dejar un comando fuera: la fila `served = false` es la segunda red, no la unica."""
    policy = {"gwt-fetch": {"target": "gwt_fetch.cli:main", "side_effect": "tree"}}
    tools, _ = gwt_mcp.build_catalogue(policy=policy)
    assert not [name for name in tools if name.startswith("fetch_")]


def test_every_console_script_is_classified():
    """Un comando nuevo en pyproject sin fila en la politica rompe la construccion en vez de colarse."""
    scripts = set(_scripts()) - {"gwt-mcp"}
    assert scripts - set(POLICY) == set()
    assert set(POLICY) - scripts == set()


def test_a_path_argument_is_one_the_policy_declares(catalogue):
    for name, entry in catalogue.items():
        for arg in entry["paths"]:
            assert arg in entry["schema"], (name, arg)


# ------------------------------------------------------------------------------------------------ the guards


def test_a_write_is_refused_unless_the_server_allows_it(tmp_path, catalogue):
    answer = _call({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                    "params": {"name": "fetch_enhance",
                               "arguments": {"folder": str(tmp_path), "apply": True}}}, tmp_path, catalogue)
    assert answer["result"]["isError"] is True
    assert "--allow-write" in answer["result"]["content"][0]["text"]


def test_a_write_is_allowed_when_the_server_was_started_for_it(tmp_path, catalogue):
    """Con --allow-write la llamada llega al comando; lo que el comando conteste es cosa suya."""
    out = io.StringIO()
    request = {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
               "params": {"name": "fetch_enhance", "arguments": {"folder": str(tmp_path), "apply": True}}}
    gwt_mcp.serve(io.StringIO(json.dumps(request) + "\n"), out, **_roots(tmp_path, catalogue, allow_write=True))
    answer = json.loads(out.getvalue())
    assert "allow-write" not in answer["result"]["content"][0]["text"]


def test_a_network_tool_needs_the_network_flag(tmp_path, catalogue):
    name, entry = _tool_with(catalogue, "net", required=[])
    answer = _call({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                    "params": {"name": name, "arguments": {}}}, tmp_path, catalogue)
    assert answer["result"]["isError"] is True
    assert "--allow-network" in answer["result"]["content"][0]["text"]


def test_a_state_tool_needs_the_state_flag(tmp_path, catalogue):
    name, entry = _tool_with(catalogue, "state", required=[])
    answer = _call({"jsonrpc": "2.0", "id": 6, "method": "tools/call",
                    "params": {"name": name, "arguments": {}}}, tmp_path, catalogue)
    assert answer["result"]["isError"] is True
    assert "--allow-state" in answer["result"]["content"][0]["text"]


def test_a_read_only_tool_needs_no_permission(tmp_path, catalogue):
    answer = _call({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                    "params": {"name": "fetch_quality", "arguments": {"folder": str(tmp_path)}}},
                   tmp_path, catalogue)
    assert answer["result"]["isError"] is False


def test_a_path_outside_the_roots_is_refused(tmp_path, catalogue):
    answer = _call({"jsonrpc": "2.0", "id": 8, "method": "tools/call",
                    "params": {"name": "fetch_quality",
                               "arguments": {"folder": str(tmp_path.parent)}}}, tmp_path, catalogue)
    assert answer["result"]["isError"] is True
    assert "outside the roots" in answer["result"]["content"][0]["text"]


def test_a_path_outside_the_roots_is_refused_for_every_image_of_a_crop(tmp_path, catalogue):
    answer = _call({"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                    "params": {"name": "fetch_crop",
                               "arguments": {"images": [str(tmp_path / "in.png"), str(tmp_path.parent / "out.png")],
                                             "frac": "0.1,0.1,0.2,0.2"}}}, tmp_path, catalogue)
    assert answer["result"]["isError"] is True
    assert "outside the roots" in answer["result"]["content"][0]["text"]


def test_an_argument_the_tool_does_not_declare_is_refused(tmp_path, catalogue):
    answer = _call({"jsonrpc": "2.0", "id": 10, "method": "tools/call",
                    "params": {"name": "fetch_quality",
                               "arguments": {"folder": str(tmp_path), "shell": "rm -rf /"}}}, tmp_path, catalogue)
    assert answer["result"]["isError"] is True
    assert "does not take" in answer["result"]["content"][0]["text"]


def test_an_argument_of_the_wrong_type_is_refused(tmp_path, catalogue):
    answer = _call({"jsonrpc": "2.0", "id": 11, "method": "tools/call",
                    "params": {"name": "fetch_crop",
                               "arguments": {"images": [str(tmp_path / "a.png")], "min_zoom": "two"}}},
                   tmp_path, catalogue)
    assert answer["result"]["isError"] is True
    assert "has to be a number" in answer["result"]["content"][0]["text"]


def test_a_missing_required_argument_is_refused(tmp_path, catalogue):
    answer = _call({"jsonrpc": "2.0", "id": 12, "method": "tools/call",
                    "params": {"name": "fetch_crop", "arguments": {}}}, tmp_path, catalogue)
    assert answer["result"]["isError"] is True
    assert "needs" in answer["result"]["content"][0]["text"]


def test_a_command_that_can_run_dry_is_told_to(catalogue):
    """Un recorte sin `apply` no escribe: el servidor le manda su propio --dry-run."""
    words = gwt_mcp.build_argv(catalogue["fetch_crop"], {"images": ["a.png"], "frac": "0.1,0.1,0.2,0.2"})
    assert words[-1] == "--dry-run"
    words = gwt_mcp.build_argv(catalogue["fetch_crop"], {"images": ["a.png"], "out": "/tmp/x"})
    assert "--dry-run" not in words


def test_a_write_is_told_apart_from_a_dry_run(catalogue):
    crop = catalogue["fetch_crop"]
    assert gwt_mcp.is_write(crop, {"images": ["a.png"]}) is False
    assert gwt_mcp.is_write(crop, {"images": ["a.png"], "out": "/tmp/x"}) is True
    assert gwt_mcp.needed_capability(crop, {"images": ["a.png"], "out": "/tmp/x"}) == ["allow_write"]
    assert gwt_mcp.needed_capability(crop, {"images": ["a.png"]}) == []


def test_a_network_command_that_writes_needs_the_write_flag_too(catalogue):
    """Una orden de red que escribe lo descargado pide las dos cosas: la red y la escritura."""
    net_writer = next((name for name, entry in sorted(catalogue.items())
                       if entry["side_effect"] == "net" and "out" in entry["paths"]), None)
    assert net_writer, "ninguna herramienta de red declara su salida"
    entry = catalogue[net_writer]
    assert gwt_mcp.needed_capability(entry, {"out": "/tmp/x"}) == ["allow_network", "allow_write"]
    assert gwt_mcp.needed_capability(entry, {}) == ["allow_network"]


def test_a_list_argument_has_to_carry_something(tmp_path, catalogue):
    answer = _call({"jsonrpc": "2.0", "id": 19, "method": "tools/call",
                    "params": {"name": "fetch_crop",
                               "arguments": {"images": [], "frac": "0.1,0.1,0.2,0.2"}}}, tmp_path, catalogue)
    assert answer["result"]["isError"] is True
    assert "list of one or more strings" in answer["result"]["content"][0]["text"]


def test_a_command_that_hangs_is_stopped():
    """Una herramienta atascada no deja el servidor sin respuesta."""
    with pytest.raises(gwt_mcp.Refused):
        with gwt_mcp._deadline(0.05):
            time.sleep(1.5)


def test_a_tool_that_does_not_exist_is_an_error_and_not_a_call(tmp_path, catalogue):
    answer = _call({"jsonrpc": "2.0", "id": 16, "method": "tools/call",
                    "params": {"name": "gwt_apply_everything", "arguments": {}}}, tmp_path, catalogue)
    assert answer["error"]["code"] == -32602


def test_a_whole_number_argument_refuses_a_decimal(tmp_path, catalogue):
    answer = _call({"jsonrpc": "2.0", "id": 17, "method": "tools/call",
                    "params": {"name": "fetch_crop",
                               "arguments": {"images": [str(tmp_path / "a.png")], "max": 12.5}}},
                   tmp_path, catalogue)
    assert answer["result"]["isError"] is True
    assert "whole number" in answer["result"]["content"][0]["text"]


def test_a_choice_is_carried_from_the_command_and_enforced(tmp_path, catalogue):
    assert "normalise" in catalogue["fetch_enhance"]["schema"]["mode"]["enum"]
    answer = _call({"jsonrpc": "2.0", "id": 18, "method": "tools/call",
                    "params": {"name": "fetch_enhance",
                               "arguments": {"folder": str(tmp_path), "mode": "sharpen"}}}, tmp_path, catalogue)
    assert answer["result"]["isError"] is True
    assert "has to be one of" in answer["result"]["content"][0]["text"]


def test_a_command_that_refuses_with_a_message_keeps_its_reason(capsys):
    """`raise SystemExit("gwt-fetch crop: ...")` es una negativa, no una llamada rota."""
    assert gwt_mcp._exit_code(SystemExit("gwt-fetch crop: the box is not there")) == 2
    assert "the box is not there" in capsys.readouterr().err
    assert gwt_mcp._exit_code(SystemExit(0)) == 0
    assert gwt_mcp._exit_code(SystemExit(3)) == 3


def test_a_file_tool_declares_every_path_it_writes(catalogue):
    """La ruta que una herramienta de escritura puede tocar esta declarada, y declararla la vuelve una escritura."""
    for name, entry in catalogue.items():
        if entry["side_effect"] not in ("files", "state") or not entry["paths"]:
            continue
        assert entry["writes_with"], (name, entry["paths"])


def test_a_path_is_always_text(catalogue):
    """Un flag booleano no es una ruta: declararlo como tal reventaba una llamada legitima con `true`."""
    for name, entry in catalogue.items():
        for arg in entry["paths"]:
            assert entry["schema"][arg]["type"] in ("string", "array"), (name, arg)


def test_a_boolean_that_asks_for_an_output_is_a_write_only_when_it_is_true(catalogue):
    entry = catalogue["fetch_archive_map"]
    assert entry["schema"]["agent_json"]["type"] == "boolean"
    assert gwt_mcp.is_write(entry, {"agent_json": True}) is True
    assert gwt_mcp.is_write(entry, {"agent_json": False}) is False


def test_the_doubt_command_is_a_file_command_that_confines_its_crop(catalogue):
    """doubt lee una imagen local y escribe el recorte de --box: ni red, ni salida sin permiso."""
    entry = catalogue["fetch_doubt"]
    assert entry["side_effect"] == "files"
    assert entry["paths"] == ["image"]
    assert "box" in entry["writes_with"]
    assert gwt_mcp.needed_capability(entry, {"image": "/x.png", "box": "1,1,2,2"}) == ["allow_write"]
    assert gwt_mcp.needed_capability(entry, {"image": "/x.png"}) == []


def test_a_doubt_about_an_image_outside_the_roots_is_refused(tmp_path, catalogue):
    answer = _call({"jsonrpc": "2.0", "id": 21, "method": "tools/call",
                    "params": {"name": "fetch_doubt",
                               "arguments": {"image": str(tmp_path.parent / "fuera.png")}}},
                   tmp_path, catalogue)
    assert answer["result"]["isError"] is True
    assert "outside the roots" in answer["result"]["content"][0]["text"]


def test_every_network_command_declares_the_path_it_writes(catalogue):
    """Lo que una orden de red escribe queda dentro de las raices: su salida esta declarada y cuenta como escritura."""
    for name, entry in catalogue.items():
        if entry["side_effect"] != "net":
            continue
        for arg in entry["paths"]:
            if arg in ("out", "outdir", "dir", "log", "file", "salida", "output"):
                assert arg in entry["writes_with"], (name, arg)


def test_a_write_outside_the_roots_is_refused_before_anything_runs(tmp_path, catalogue):
    name = next(n for n, e in sorted(catalogue.items())
                if e["side_effect"] == "files" and "out" in e["paths"] and not e["required"])
    answer = _call({"jsonrpc": "2.0", "id": 20, "method": "tools/call",
                    "params": {"name": name, "arguments": {"out": str(tmp_path.parent / "fuera.json")}}},
                   tmp_path, catalogue)
    assert answer["result"]["isError"] is True
    assert "outside the roots" in answer["result"]["content"][0]["text"]


def _minimal(entry):
    """Los argumentos obligatorios con un valor del tipo que la orden pide, para poder pasar su propio parser."""
    args = {}
    for name in entry["required"]:
        spec = entry["schema"][name]
        kind = spec["type"]
        if kind == "boolean":
            args[name] = False
        elif kind == "integer":
            args[name] = 1
        elif kind == "number":
            args[name] = 1.0
        elif kind == "array":
            args[name] = ["x"]
        elif spec.get("enum"):
            args[name] = spec["enum"][0]
        else:
            args[name] = "x"
    return args


def test_every_tool_passes_its_own_parser(catalogue):
    """Las palabras de una llamada se leen con el parser de la orden: una opcion fuera de sitio es un fallo."""
    broken = []
    for name, entry in catalogue.items():
        if entry.get("run"):
            continue
        parser = gwt_mcp.parser_of(entry["target"])
        words = gwt_mcp.build_argv(entry, _minimal(entry))
        errors = io.StringIO()
        try:
            with contextlib.redirect_stderr(errors), contextlib.redirect_stdout(io.StringIO()):
                parser.parse_known_args(words)
        except SystemExit:
            pass
        except Exception as exc:  # a value the command's own validator refuses is not an ordering fault
            if "unrecognized arguments" in str(exc):
                broken.append((name, words, str(exc)))
            continue
        if "unrecognized arguments" in errors.getvalue():
            broken.append((name, words, errors.getvalue().strip().splitlines()[-1]))
    assert broken == []


def test_the_words_of_a_call_are_the_commands_own(catalogue):
    words = gwt_mcp.build_argv(catalogue["fetch_quality"], {"folder": "/data/reg", "json": True})
    assert words == ["quality", "--folder", "/data/reg", "--json"]


# ------------------------------------------------------------------------------------------------ the audit line


def test_a_call_leaves_a_line(tmp_path, catalogue, capsys):
    _call({"jsonrpc": "2.0", "id": 13, "method": "tools/call",
           "params": {"name": "fetch_quality", "arguments": {"folder": str(tmp_path)}}}, tmp_path, catalogue)
    line = [one for one in capsys.readouterr().err.splitlines() if one.startswith("gwt-mcp: ")]
    assert line and json.loads(line[-1][9:])["tool"] == "fetch_quality"


def test_a_refusal_leaves_a_line(tmp_path, catalogue, capsys):
    _call({"jsonrpc": "2.0", "id": 14, "method": "tools/call",
           "params": {"name": "fetch_quality", "arguments": {"folder": str(tmp_path.parent)}}}, tmp_path, catalogue)
    line = [one for one in capsys.readouterr().err.splitlines() if one.startswith("gwt-mcp: ")]
    assert line and "refused" in json.loads(line[-1][9:])


# ------------------------------------------------------------------------------------------ the terminal client


def test_the_terminal_client_makes_one_call(tmp_path, capsys):
    assert gwt_mcp.main(["call", "fetch_quality", json.dumps({"folder": str(tmp_path)}),
                         "--root", str(tmp_path)]) == 0
    assert capsys.readouterr().out.strip()


def test_the_terminal_client_reports_a_refusal_as_an_error(tmp_path, capsys):
    assert gwt_mcp.main(["call", "fetch_quality", json.dumps({"folder": str(tmp_path.parent)}),
                         "--root", str(tmp_path)]) == 1
    assert "outside the roots" in capsys.readouterr().out


def test_the_terminal_client_lists_one_family(tmp_path, capsys):
    assert gwt_mcp.main(["tools", "--only", "fetch", "--root", str(tmp_path)]) == 0
    listed = {tool["name"] for tool in json.loads(capsys.readouterr().out)}
    assert "fetch_crop" in listed and "folder_report" in listed
    assert not [name for name in listed if name.startswith("check_") or name.startswith("ledger_")]


def test_the_terminal_client_needs_arguments_as_json(tmp_path, capsys):
    assert gwt_mcp.main(["call", "fetch_quality", "{not json", "--root", str(tmp_path)]) == 2
    assert "not JSON" in capsys.readouterr().err


# --------------------------------------------------------------------------------------------------- composed


def test_folder_report_answers_for_the_two_reads_it_composes(tmp_path, catalogue):
    answer = _call({"jsonrpc": "2.0", "id": 15, "method": "tools/call",
                    "params": {"name": "folder_report", "arguments": {"folder": str(tmp_path)}}},
                   tmp_path, catalogue)
    assert answer["result"]["isError"] is False
    body = json.loads(answer["result"]["content"][0]["text"])
    assert set(body) == {"quality", "viewmap"}
