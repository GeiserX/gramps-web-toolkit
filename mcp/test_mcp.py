"""gwt-mcp: the toolkit as a protocol server, with a fixed list of tools and no shell."""
import io
import json

import pytest

import gwt_mcp


def _call(server_kwargs, request):
    out = io.StringIO()
    gwt_mcp.serve(io.StringIO(json.dumps(request) + "\n"), out, **server_kwargs)
    return json.loads(out.getvalue())


def _roots(tmp_path):
    return {"roots": [tmp_path.resolve()], "allow_write": False}


def test_initialize_answers_with_a_protocol_and_a_name(tmp_path):
    answer = _call(_roots(tmp_path), {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                      "params": {"protocolVersion": "2025-06-18"}})
    assert answer["result"]["protocolVersion"] == "2025-06-18"
    assert answer["result"]["serverInfo"]["name"] == "gwt-mcp"
    assert "tools" in answer["result"]["capabilities"]


def test_an_unknown_protocol_falls_back_to_the_one_this_server_speaks(tmp_path):
    answer = _call(_roots(tmp_path), {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                      "params": {"protocolVersion": "1999-01-01"}})
    assert answer["result"]["protocolVersion"] == gwt_mcp.DEFAULT_PROTOCOL


def test_tools_list_offers_only_the_declared_tools(tmp_path):
    answer = _call(_roots(tmp_path), {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {tool["name"] for tool in answer["result"]["tools"]}
    assert names == set(gwt_mcp.TOOLS)
    for tool in answer["result"]["tools"]:
        assert tool["inputSchema"]["type"] == "object"


def test_only_image_copies_can_write_and_never_the_tree(tmp_path):
    """La lista es corta a proposito: nada que escriba en el arbol esta aqui."""
    writes = {name for name, tool in gwt_mcp.TOOLS.items() if tool["side_effect"] == "write"}
    assert writes == {"enhance", "straighten", "crop"}  # copias de imagen, nunca el arbol


def test_a_write_is_refused_unless_the_server_allows_it(tmp_path):
    answer = _call(_roots(tmp_path), {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                      "params": {"name": "enhance",
                                                 "arguments": {"folder": str(tmp_path), "apply": True}}})
    assert answer["result"]["isError"] is True
    assert "allow-write" in answer["result"]["content"][0]["text"]


def test_a_path_outside_the_roots_is_refused(tmp_path):
    outside = tmp_path.parent
    answer = _call(_roots(tmp_path), {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                      "params": {"name": "quality", "arguments": {"folder": str(outside)}}})
    assert answer["result"]["isError"] is True
    assert "outside the roots" in answer["result"]["content"][0]["text"]


def test_an_argument_the_tool_does_not_take_is_refused(tmp_path):
    answer = _call(_roots(tmp_path), {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                                      "params": {"name": "quality",
                                                 "arguments": {"folder": str(tmp_path), "shell": "rm -rf /"}}})
    assert answer["result"]["isError"] is True
    assert "does not take shell" in answer["result"]["content"][0]["text"]


def test_an_unknown_tool_is_a_protocol_error(tmp_path):
    answer = _call(_roots(tmp_path), {"jsonrpc": "2.0", "id": 6, "method": "tools/call",
                                      "params": {"name": "apply", "arguments": {}}})
    assert answer["error"]["code"] == -32602


def test_a_read_tool_runs_and_carries_the_output_back(tmp_path):
    pytest.importorskip("PIL")
    from PIL import Image, ImageDraw

    im = Image.new("L", (400, 360), 240)
    d = ImageDraw.Draw(im)
    for i in range(6):
        d.rectangle([20, i * 60 + 20, 380, i * 60 + 40], fill=20)
    im.save(tmp_path / "0001.png")
    answer = _call(_roots(tmp_path), {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                                      "params": {"name": "quality", "arguments": {"folder": str(tmp_path)}}})
    assert answer["result"]["isError"] is False
    rows = json.loads(answer["result"]["content"][0]["text"])
    assert rows[0]["file"] == "0001.png"
    assert rows[0]["flag"] == ""  # la pagina inventada se lee: sin marcas


def test_a_notification_gets_no_answer(tmp_path):
    out = io.StringIO()
    gwt_mcp.serve(io.StringIO(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"),
                  out, **_roots(tmp_path))
    assert out.getvalue() == ""


def test_a_line_that_is_not_json_is_a_parse_error(tmp_path):
    out = io.StringIO()
    gwt_mcp.serve(io.StringIO("not json\n"), out, **_roots(tmp_path))
    assert json.loads(out.getvalue())["error"]["code"] == -32700


def test_list_prints_the_catalogue(capsys):
    assert gwt_mcp.main(["--list"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert {tool["name"] for tool in printed} == set(gwt_mcp.TOOLS)


def test_a_call_that_runs_too_long_is_stopped(tmp_path, monkeypatch):
    """Una herramienta atascada no puede colgar el servidor entero."""
    import time

    from gwt_fetch import cli as fetch_cli

    def _slow(argv):
        time.sleep(3)
        return 0

    monkeypatch.setattr(fetch_cli, "main", _slow)
    out = io.StringIO()
    request = {"jsonrpc": "2.0", "id": 8, "method": "tools/call",
               "params": {"name": "quality", "arguments": {"folder": str(tmp_path)}}}
    started = time.monotonic()
    gwt_mcp.serve(io.StringIO(json.dumps(request) + "\n"), out, roots=[tmp_path.resolve()], allow_write=False,
                  timeout=0.5)
    assert time.monotonic() - started < 2.5
    answer = json.loads(out.getvalue())
    assert answer["result"]["isError"] is True
    assert "took longer" in answer["result"]["content"][0]["text"]


def test_viewmap_is_offered_and_never_writes(tmp_path):
    assert "viewmap" in gwt_mcp.TOOLS
    assert gwt_mcp.TOOLS["viewmap"]["side_effect"] == "read"
    assert "--write" not in gwt_mcp.TOOLS["viewmap"]["argv"]({"folder": str(tmp_path)})


def test_viewmap_runs_for_real_and_takes_no_json_flag(tmp_path):
    """gwt-fetch viewmap no tiene --json: mandarlo hacia que toda llamada normal saliera con codigo 2."""
    pytest.importorskip("PIL")
    from PIL import Image

    Image.new("L", (300, 300), 240).save(tmp_path / "0001.png")
    assert "--json" not in gwt_mcp.TOOLS["viewmap"]["argv"]({"folder": str(tmp_path)})
    assert "json" not in gwt_mcp.TOOLS["viewmap"]["schema"]
    answer = _call(_roots(tmp_path), {"jsonrpc": "2.0", "id": 20, "method": "tools/call",
                                      "params": {"name": "viewmap", "arguments": {"folder": str(tmp_path)}}})
    assert answer["result"]["isError"] is False
    assert "0001.png" in answer["result"]["content"][0]["text"]


def test_every_call_leaves_one_line_on_stderr(tmp_path, capsys):
    """El registro del carril tiene que enseñar qué se pidió y cómo acabó."""
    pytest.importorskip("PIL")
    from PIL import Image

    Image.new("L", (300, 300), 240).save(tmp_path / "0001.png")
    _call(_roots(tmp_path), {"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                             "params": {"name": "quality", "arguments": {"folder": str(tmp_path)}}})
    lines = [ln for ln in capsys.readouterr().err.splitlines() if ln.startswith("gwt-mcp: ")]
    assert len(lines) == 1
    entry = json.loads(lines[0][len("gwt-mcp: "):])
    assert entry["tool"] == "quality"
    assert entry["argv"][0] == "quality"
    assert entry["exit"] == 0


def test_a_refused_call_also_leaves_one_line_on_stderr(tmp_path, capsys):
    """El registro tiene que enseñar también lo que el servidor no quiso hacer."""
    cases = [
        {"name": "quality", "arguments": {"folder": str(tmp_path.parent)}},          # fuera de las raíces
        {"name": "quality", "arguments": {"folder": str(tmp_path), "shell": "rm"}},  # argumento no declarado
        {"name": "enhance", "arguments": {"folder": str(tmp_path), "apply": True}},  # escribir sin permiso
    ]
    for index, params in enumerate(cases):
        _call(_roots(tmp_path), {"jsonrpc": "2.0", "id": 30 + index, "method": "tools/call", "params": params})
    lines = [ln for ln in capsys.readouterr().err.splitlines() if ln.startswith("gwt-mcp: ")]
    assert len(lines) == len(cases)
    for line in lines:
        entry = json.loads(line[len("gwt-mcp: "):])
        assert entry["exit"] == 2
        assert entry["refused"]
        assert entry["tool"] in {"quality", "enhance"}


def test_a_call_that_writes_is_not_cut_in_half_by_the_deadline(tmp_path, monkeypatch):
    """Cortar una copia a media escritura dejaria una imagen truncada: la escritura no tiene plazo."""
    import time

    from gwt_fetch import cli as fetch_cli

    def _slow(argv):
        time.sleep(1.0)
        return 0

    monkeypatch.setattr(fetch_cli, "main", _slow)
    ran = gwt_mcp.run_command("enhance", {"folder": str(tmp_path), "apply": True}, True, timeout=0.2)
    assert ran["code"] == 0
    assert ran["writes"] is True
    with pytest.raises(gwt_mcp.Refused):
        gwt_mcp.run_command("enhance", {"folder": str(tmp_path), "apply": False}, True, timeout=0.2)


def test_folder_report_answers_both_questions_at_once(tmp_path):
    pytest.importorskip("PIL")
    from PIL import Image, ImageDraw

    im = Image.new("L", (400, 360), 240)
    d = ImageDraw.Draw(im)
    for i in range(6):
        d.rectangle([20, i * 60 + 20, 380, i * 60 + 40], fill=20)
    im.save(tmp_path / "0001.png")
    answer = _call(_roots(tmp_path), {"jsonrpc": "2.0", "id": 10, "method": "tools/call",
                                      "params": {"name": "folder_report", "arguments": {"folder": str(tmp_path)}}})
    assert answer["result"]["isError"] is False
    report = json.loads(answer["result"]["content"][0]["text"])
    assert set(report) == {"quality", "viewmap"}
    assert report["quality"][0]["file"] == "0001.png"
    assert report["viewmap"][0]["file"] == "0001.png"  # viewmap habla en TSV y se devuelve en filas


def test_crop_is_dry_unless_the_server_allows_writes_and_apply_is_true(tmp_path):
    """El recorte escribe piezas: sin apply, o sin --allow-write, se queda en simulacro."""
    assert "crop" in gwt_mcp.TOOLS
    argv = gwt_mcp.TOOLS["crop"]["argv"]({"images": [str(tmp_path / "0001.jpg")]})
    assert argv[0] == str(tmp_path / "0001.jpg") and argv[-1] == "--dry-run"
    answer = _call(_roots(tmp_path), {"jsonrpc": "2.0", "id": 40, "method": "tools/call",
                                      "params": {"name": "crop",
                                                 "arguments": {"images": [str(tmp_path / "0001.jpg")],
                                                               "apply": True}}})
    assert answer["result"]["isError"] is True
    assert "allow-write" in answer["result"]["content"][0]["text"]


def test_crop_argv_carries_the_box_and_the_magnification_it_was_given(tmp_path):
    image = str(tmp_path / "0012_f12.jpg")
    argv = gwt_mcp.TOOLS["crop"]["argv"]({
        "images": [image], "frac": "0.10,0.62,0.45,0.08", "of_half": "right", "scale": 1.5,
        "rotate": 180, "max": 1600, "min_zoom": 2, "view_width": 1300, "out": str(tmp_path),
    })
    assert argv == [image, "--frac", "0.10,0.62,0.45,0.08", "--of-half", "right", "--scale", "1.5",
                    "--rotate", "180", "--max", "1600", "--min-zoom", "2", "--view-width", "1300",
                    "--out", str(tmp_path), "--dry-run"]


def test_crop_refuses_an_image_outside_the_roots(tmp_path):
    answer = _call(_roots(tmp_path), {"jsonrpc": "2.0", "id": 41, "method": "tools/call",
                                      "params": {"name": "crop",
                                                 "arguments": {"images": [str(tmp_path.parent / "otro.jpg")]}}})
    assert answer["result"]["isError"] is True
    assert "outside the roots" in answer["result"]["content"][0]["text"]


def test_crop_needs_a_list_of_strings_and_a_whole_number_for_max(tmp_path):
    """El motivo lo tiene que decir el servidor: si solo se mira isError, la salida de argparse lo imita."""
    cases = [
        ({"images": str(tmp_path / "a.jpg")}, "has to be a list of one or more strings"),
        ({"images": []}, "has to be a list of one or more strings"),
        ({"images": [1]}, "has to be a list of one or more strings"),
        ({"images": [str(tmp_path / "a.jpg")], "max": 1600.5}, "has to be a whole number"),
    ]
    for arguments, said in cases:
        answer = _call(_roots(tmp_path), {"jsonrpc": "2.0", "id": 42, "method": "tools/call",
                                          "params": {"name": "crop", "arguments": arguments}})
        assert answer["result"]["isError"] is True, arguments
        text = answer["result"]["content"][0]["text"]
        assert said in text, (arguments, text)


def test_crop_runs_for_real_and_writes_nothing_without_apply(tmp_path):
    pytest.importorskip("PIL")
    from PIL import Image

    Image.new("L", (400, 360), 240).save(tmp_path / "0001.png")
    answer = _call(_roots(tmp_path), {"jsonrpc": "2.0", "id": 43, "method": "tools/call",
                                      "params": {"name": "crop",
                                                 "arguments": {"images": [str(tmp_path / "0001.png")],
                                                               "frac": "0.1,0.1,0.5,0.5"}}})
    assert answer["result"]["isError"] is False
    assert "would write" in answer["result"]["content"][0]["text"]
    assert not list(tmp_path.glob("*_frac*.jpg"))  # nada escrito: el simulacro no deja piezas


def test_the_catalogue_declares_an_array_of_strings_where_a_tool_takes_one(tmp_path):
    """Un cliente arma su formulario con el esquema: si falta items, no sabe que crop quiere una lista de textos."""
    listed = {tool["name"]: tool for tool in gwt_mcp.tool_list()}
    images = listed["crop"]["inputSchema"]["properties"]["images"]
    assert images["type"] == "array" and images["items"] == {"type": "string"}
    assert listed["crop"]["inputSchema"]["required"] == ["images"]


def test_a_command_that_exits_with_a_message_is_a_refusal_and_not_a_broken_call(tmp_path, monkeypatch):
    """`gwt-fetch crop` se niega con SystemExit("gwt-fetch crop: ..."): int() de ese texto rompía la llamada."""
    from gwt_fetch import cli as fetch_cli

    def _refuses(argv):
        raise SystemExit("gwt-fetch crop: frac-050-100-450-120 of 0012.jpg reaches 0.8x, below --min-zoom 2.0")

    monkeypatch.setattr(fetch_cli, "main", _refuses)
    ran = gwt_mcp.run_command("crop", {"images": [str(tmp_path / "0012.jpg")]}, False, timeout=5)
    assert ran["code"] == 2
    assert "below --min-zoom" in ran["stderr"]
    assert "below --min-zoom" in ran["body"]
    # y por el servidor entero: la llamada vuelve con isError y el motivo, no con -32603
    out = io.StringIO()
    request = {"jsonrpc": "2.0", "id": 44, "method": "tools/call",
               "params": {"name": "crop", "arguments": {"images": [str(tmp_path / "0012.jpg")]}}}
    gwt_mcp.serve(io.StringIO(json.dumps(request) + "\n"), out, roots=[tmp_path.resolve()], allow_write=False)
    answer = json.loads(out.getvalue())
    assert "error" not in answer
    assert answer["result"]["isError"] is True
    assert "below --min-zoom" in answer["result"]["content"][0]["text"]
