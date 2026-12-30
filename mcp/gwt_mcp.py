"""gwt-mcp: the toolkit as a Model Context Protocol server, so an agent calls it as a tool and not a shell.

An agent that wants to know whether a downloaded folder can be read should not have to build a command line, and
a toolkit that lets one build any command line has handed over everything it can do. This server exposes a fixed
list of tools, each one a named command with typed arguments, and nothing else: there is no tool that runs a
command of the caller's choosing.

What the server keeps from the toolkit, on purpose:

- Only commands that read local files are exposed. Nothing here writes to the family tree, and the tools that do
  are not in this list, so a server cannot be talked into a tree write by a clever argument.
- The two commands that write image copies take an `apply` flag. The server refuses it unless it was started with
  `--allow-write`, so the default is a dry run even when the client asks for a write.
- Every path a caller gives has to be inside a root the server was started with (`--root`, repeatable, the current
  directory by default). A path that climbs out is refused before anything is read.
- The toolkit's own refusals still stand: a copy that would land on its original, or over an existing file, is
  refused by the command itself, and the server passes the refusal back word for word.

Transport: JSON-RPC 2.0 over stdin and stdout, one message per line, which is what the protocol calls stdio. The
server answers `initialize`, `tools/list` and `tools/call`, and ignores notifications, as the protocol asks.

The command reads local files and nothing else.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
from pathlib import Path

SERVER_NAME = "gwt-mcp"
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL = "2025-06-18"
MAX_OUTPUT = 40000  # characters of a command's own output carried back in one answer

# Every tool: the command it runs, what it is for, its arguments, and whether it can write.
# `argv` turns the validated arguments into the command's own words; nothing else reaches the command.
TOOLS: dict[str, dict] = {
    "quality": {
        "command": ["gwt-fetch", "quality"],
        "description": "Measure a folder of downloaded views before reading them: sharpness, ink contrast and skew "
                       "per view, with soft and faint flags. Reads local files only.",
        "side_effect": "read",
        "schema": {
            "folder": {"type": "string", "description": "Folder with the downloaded views (inside a server root)."},
            "json": {"type": "boolean", "description": "One JSON array on stdout (default true here)."},
        },
        "required": ["folder"],
        "argv": lambda a: ["--folder", a["folder"], "--json"] if a.get("json", True) else ["--folder", a["folder"]],
    },
    "enhance": {
        "command": ["gwt-fetch", "enhance"],
        "description": "Bring faded ink back with one clean-up (normalise, stretch or threshold), keeping it only "
                       "when it measures better. Dry run unless the server allows writes and apply is true.",
        "side_effect": "write",
        "schema": {
            "folder": {"type": "string", "description": "Folder with the downloaded views (inside a server root)."},
            "mode": {"type": "string", "enum": ["normalise", "stretch", "threshold"],
                     "description": "Which clean-up to try (default normalise)."},
            "out": {"type": "string", "description": "Where the copies go (inside a server root)."},
            "apply": {"type": "boolean", "description": "Write the copies. Refused unless the server allows writes."},
            "json": {"type": "boolean", "description": "One JSON array on stdout (default true here)."},
        },
        "required": ["folder"],
        "argv": lambda a: (["--folder", a["folder"]]
                           + (["--mode", a["mode"]] if "mode" in a else [])
                           + (["--out", a["out"]] if "out" in a else [])
                           + (["--apply"] if a.get("apply") else [])
                           + (["--json"] if a.get("json", True) else [])),
    },
    "straighten": {
        "command": ["gwt-fetch", "straighten"],
        "description": "Level a page, cut a scanner frame and split a double page at the fold. Dry run unless the "
                       "server allows writes and apply is true.",
        "side_effect": "write",
        "schema": {
            "folder": {"type": "string", "description": "Folder with the downloaded views (inside a server root)."},
            "out": {"type": "string", "description": "Where the straightened copies go (inside a server root)."},
            "apply": {"type": "boolean", "description": "Write the copies. Refused unless the server allows writes."},
            "json": {"type": "boolean", "description": "One JSON array on stdout (default true here)."},
        },
        "required": ["folder"],
        "argv": lambda a: (["--folder", a["folder"]]
                           + (["--out", a["out"]] if "out" in a else [])
                           + (["--apply"] if a.get("apply") else [])
                           + (["--json"] if a.get("json", True) else [])),
    },
}


class Refused(Exception):
    """A call the server will not make, said plainly so the agent can tell the user why."""


def tool_list() -> list[dict]:
    """The catalogue as the protocol wants it: name, description and a JSON Schema per tool."""
    out = []
    for name, tool in TOOLS.items():
        properties = {}
        for arg, spec in tool["schema"].items():
            entry = {"type": spec["type"], "description": spec["description"]}
            if "enum" in spec:
                entry["enum"] = spec["enum"]
            properties[arg] = entry
        out.append({
            "name": name,
            "description": tool["description"],
            "inputSchema": {"type": "object", "properties": properties, "required": tool["required"],
                            "additionalProperties": False},
        })
    return out


def check_arguments(name: str, arguments: dict) -> dict:
    """The arguments, once they are the ones the tool declares and no others."""
    tool = TOOLS[name]
    unknown = set(arguments) - set(tool["schema"])
    if unknown:
        raise Refused(f"{name} does not take {', '.join(sorted(unknown))}")
    missing = [arg for arg in tool["required"] if arg not in arguments]
    if missing:
        raise Refused(f"{name} needs {', '.join(missing)}")
    for arg, value in arguments.items():
        spec = tool["schema"][arg]
        kind = spec["type"]
        if kind == "string" and not isinstance(value, str):
            raise Refused(f"{name}: {arg} has to be a string")
        if kind == "boolean" and not isinstance(value, bool):
            raise Refused(f"{name}: {arg} has to be true or false")
        if kind == "number" and (isinstance(value, bool) or not isinstance(value, (int, float))):
            raise Refused(f"{name}: {arg} has to be a number")
        if "enum" in spec and value not in spec["enum"]:
            raise Refused(f"{name}: {arg} has to be one of {', '.join(spec['enum'])}")
    return arguments


def check_paths(name: str, arguments: dict, roots: list[Path]) -> None:
    """Every path a call names has to sit inside a root the server was started with."""
    for arg in ("folder", "out"):
        if arg not in arguments:
            continue
        given = Path(arguments[arg]).expanduser()
        resolved = given.resolve()
        if not any(resolved == root or root in resolved.parents for root in roots):
            raise Refused(f"{name}: {arg} is outside the roots this server serves: {resolved}")


def run_command(name: str, arguments: dict, allow_write: bool) -> dict:
    """Run the tool's own command and carry back what it printed."""
    tool = TOOLS[name]
    if tool["side_effect"] == "write" and arguments.get("apply"):
        if not allow_write:
            raise Refused(f"{name}: this server was started without --allow-write, so it will not write; "
                          f"run it again with apply false to see what it would do")
    argv = tool["command"][1:] + tool["argv"](arguments)  # the command's own name first, then its words
    out, err = io.StringIO(), io.StringIO()
    from gwt_fetch import cli as fetch_cli
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = fetch_cli.main(argv)
        except SystemExit as exc:  # a command that ends by exiting still has something to say
            code = int(exc.code or 0)
    text = out.getvalue()
    errors = err.getvalue()
    if len(text) > MAX_OUTPUT:
        text = text[:MAX_OUTPUT] + "\n… (output cut)"
    body = text if text.strip() else errors
    return {"code": code, "body": body, "stderr": errors, "argv": argv}


def handle(request: dict, *, roots: list[Path], allow_write: bool) -> dict | None:
    """One JSON-RPC request in, one response out, or None for a notification."""
    method = request.get("method")
    request_id = request.get("id")
    if request_id is None:  # a notification: the protocol asks for no answer
        return None
    if method == "initialize":
        asked = (request.get("params") or {}).get("protocolVersion")
        version = asked if asked in PROTOCOL_VERSIONS else DEFAULT_PROTOCOL
        return _result(request_id, {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        })
    if method == "tools/list":
        return _result(request_id, {"tools": tool_list()})
    if method == "tools/call":
        params = request.get("params") or {}
        name = params.get("name")
        if name not in TOOLS:
            return _error(request_id, -32602, f"no such tool: {name}")
        try:
            arguments = check_arguments(name, params.get("arguments") or {})
            check_paths(name, arguments, roots)
            ran = run_command(name, arguments, allow_write)
        except Refused as exc:
            return _result(request_id, {"content": [{"type": "text", "text": str(exc)}], "isError": True})
        payload = {"content": [{"type": "text", "text": ran["body"]}], "isError": ran["code"] != 0}
        return _result(request_id, payload)
    return _error(request_id, -32601, f"no such method: {method}")


def _result(request_id, result) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def serve(stream_in, stream_out, *, roots: list[Path], allow_write: bool) -> int:
    """Read one request per line and answer it, until the stream ends."""
    for line in stream_in:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            answer = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not JSON"}}
        else:
            try:
                answer = handle(request, roots=roots, allow_write=allow_write)
            except Exception as exc:  # a broken tool must not take the server down
                answer = _error(request.get("id"), -32603, f"{exc.__class__.__name__}: {exc}")
        if answer is None:
            continue
        stream_out.write(json.dumps(answer, ensure_ascii=False) + "\n")
        stream_out.flush()
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="gwt-mcp",
        description="The toolkit as a Model Context Protocol server: a fixed list of tools, no shell.")
    parser.add_argument("--root", action="append", default=[],
                        help="folder the tools may read and write in (repeatable; default: the current folder)")
    parser.add_argument("--allow-write", action="store_true",
                        help="let the image commands write their copies; without it every run is a dry run")
    parser.add_argument("--list", action="store_true", help="print the tools as JSON and exit")
    args = parser.parse_args(argv)
    roots = [Path(r).expanduser().resolve() for r in (args.root or ["."])]
    for root in roots:
        if not root.is_dir():
            print(f"gwt-mcp: not a folder: {root}", file=sys.stderr)
            return 2
    if args.list:
        print(json.dumps(tool_list(), ensure_ascii=False, indent=2))
        return 0
    return serve(sys.stdin, sys.stdout, roots=roots, allow_write=args.allow_write)


if __name__ == "__main__":
    raise SystemExit(main())
