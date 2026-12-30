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
    assert writes == {"enhance", "straighten"}  # copias de imagen, nunca el arbol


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
