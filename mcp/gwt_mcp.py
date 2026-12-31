"""gwt-mcp: the toolkit as a Model Context Protocol server, so an agent calls it as a tool and not a shell.

An agent that wants to know whether a downloaded folder can be read should not have to build a command line, and
a toolkit that lets one build any command line has handed over everything it can do. This server exposes a fixed
list of tools, each one a named command with typed arguments, and nothing else: there is no tool that runs a
command of the caller's choosing.

What the server keeps from the toolkit, on purpose:

- Only commands that read local files are exposed. Nothing here writes to the family tree, and the tools that do
  are not in this list, so a server cannot be talked into a tree write by a clever argument.
- The commands that write image copies take an `apply` flag. The server refuses it unless it was started with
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
import csv
import io
import json
import sys
from pathlib import Path

SERVER_NAME = "gwt-mcp"
SERVER_VERSION = "0.3.0"
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL = "2025-06-18"
MAX_OUTPUT = 40000  # characters of a command's own output carried back in one answer
DEFAULT_TIMEOUT = 120  # seconds a single tool call may take before the server gives up on it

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
    "folder_report": {
        "command": ["gwt-fetch", "quality"],  # the first of the two it runs; see run_folder_report
        "description": "Everything a lane needs before reading a folder, in one answer: quality's sharpness, "
                       "contrast and skew per view, and viewmap's refused and blank marks. Reads local files only.",
        "side_effect": "read",
        "schema": {
            "folder": {"type": "string", "description": "Folder with the downloaded views (inside a server root)."},
        },
        "required": ["folder"],
        "argv": lambda a: ["--folder", a["folder"], "--json"],
    },
    "viewmap": {
        "command": ["gwt-fetch", "viewmap"],
        "description": "Mark the views a source refused or that look blank, from the folder's own manifest, so a "
                       "lane knows which files are not pages. Reads local files only and never writes.",
        "side_effect": "read",
        "schema": {
            "folder": {"type": "string", "description": "Folder with the downloaded views (inside a server root)."},
        },
        "required": ["folder"],
        # gwt-fetch viewmap prints a TSV table and takes no --json: sending one made every call exit 2.
        "argv": lambda a: ["--folder", a["folder"]],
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
    "crop": {
        "command": ["gwt-fetch", "crop"],
        "description": "Cut the box that decides out of saved views, at the source's own pixels: one box, a grid, a "
                       "half or both halves, with the magnification printed for every piece. The reading unit is a "
                       "crop, not a page. Exactly one of box, frac, grid, half or halves says what to cut. Dry run "
                       "unless the server allows writes and apply is true.",
        "side_effect": "write",
        "schema": {
            "images": {"type": "array", "items": {"type": "string"},
                       "description": "Saved views to cut (each inside a server root)."},
            "box": {"type": "string", "description": "x,y,w,h in the image's own pixels."},
            "frac": {"type": "string",
                     "description": "x,y,w,h as fractions of the image (0 to 1), for a box measured on a preview."},
            "grid": {"type": "string", "description": "columns x rows, e.g. 2x3."},
            "half": {"type": "string", "enum": ["left", "right"], "description": "One half of a double page."},
            "halves": {"type": "boolean", "description": "Both halves of every image given."},
            "from_size": {"type": "string", "description": "WxH the box was measured on, scaled to the real image."},
            "of_half": {"type": "string", "enum": ["left", "right"],
                        "description": "With frac: measure the fractions on that half."},
            "scale": {"type": "number", "description": "Enlarge each piece by this factor."},
            "rotate": {"type": "integer", "enum": [0, 180], "description": "Turn a page bound upside down first."},
            "max": {"type": "integer", "description": "Shrink each piece so its longest side is at most this."},
            "min_zoom": {"type": "number",
                         "description": "Refuse a piece that reaches less than this magnification."},
            "view_width": {"type": "integer",
                           "description": "Width in pixels the reader shows (default 1300), for the magnification."},
            "out": {"type": "string", "description": "Where the pieces go (inside a server root)."},
            "apply": {"type": "boolean", "description": "Write the pieces. Refused unless the server allows writes."},
        },
        "required": ["images"],
        "argv": lambda a: (list(a["images"])
                           + (["--box", a["box"]] if "box" in a else [])
                           + (["--frac", a["frac"]] if "frac" in a else [])
                           + (["--grid", a["grid"]] if "grid" in a else [])
                           + (["--half", a["half"]] if "half" in a else [])
                           + (["--halves"] if a.get("halves") else [])
                           + (["--from-size", a["from_size"]] if "from_size" in a else [])
                           + (["--of-half", a["of_half"]] if "of_half" in a else [])
                           + (["--scale", str(a["scale"])] if "scale" in a else [])
                           + (["--rotate", str(a["rotate"])] if "rotate" in a else [])
                           + (["--max", str(a["max"])] if "max" in a else [])
                           + (["--min-zoom", str(a["min_zoom"])] if "min_zoom" in a else [])
                           + (["--view-width", str(a["view_width"])] if "view_width" in a else [])
                           + (["--out", a["out"]] if "out" in a else [])
                           + ([] if a.get("apply") else ["--dry-run"])),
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
            if "items" in spec:
                entry["items"] = spec["items"]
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
        if kind == "integer" and (isinstance(value, bool) or not isinstance(value, int)):
            raise Refused(f"{name}: {arg} has to be a whole number")
        if kind == "array" and (not isinstance(value, list) or not value
                                or any(not isinstance(v, str) or not v for v in value)):
            raise Refused(f"{name}: {arg} has to be a list of one or more strings")
        if "enum" in spec and value not in spec["enum"]:
            raise Refused(f"{name}: {arg} has to be one of {', '.join(spec['enum'])}")
    return arguments


def check_paths(name: str, arguments: dict, roots: list[Path]) -> None:
    """Every path a call names has to sit inside a root the server was started with."""
    for arg in ("folder", "out", "images"):
        if arg not in arguments:
            continue
        for one in arguments[arg] if isinstance(arguments[arg], list) else [arguments[arg]]:
            resolved = Path(one).expanduser().resolve()
            if not any(resolved == root or root in resolved.parents for root in roots):
                raise Refused(f"{name}: {arg} is outside the roots this server serves: {resolved}")


def _exit_code(exc: SystemExit) -> int:
    """A command that ends by exiting: its code when it is a number, and its message when it carries one.

    `gwt-fetch crop` refuses a box it cannot cut with `raise SystemExit("gwt-fetch crop: ...")`, and `int()` of that
    message used to turn a plain refusal into a broken call (-32603) with the reason lost."""
    if exc.code is None or isinstance(exc.code, int):
        return int(exc.code or 0)
    print(exc.code, file=sys.stderr)
    return 2


def _rows_of(command: str, text: str, errors: str):
    """What one command printed, as rows: quality answers in JSON, viewmap in TSV."""
    if not text.strip():
        return {"error": errors.strip()}
    if command == "viewmap":
        parsed = list(csv.DictReader(io.StringIO(text), delimiter="\t"))
        if parsed:
            return parsed
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text.strip()


def run_folder_report(arguments: dict, timeout: float) -> dict:
    """The two reads a lane needs about a folder, in one answer: what quality measures and what viewmap marks."""
    from gwt_fetch import cli as fetch_cli
    folder = arguments["folder"]
    out, err = io.StringIO(), io.StringIO()
    answers = {}
    codes = []
    with _deadline(timeout):
        for command, extra in (("quality", ["--json"]), ("viewmap", [])):
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(err):
                try:
                    rc = fetch_cli.main([command, "--folder", folder] + extra)
                except SystemExit as exc:
                    rc = _exit_code(exc)
            codes.append(rc)
            text = buffer.getvalue()
            answers[command] = _rows_of(command, text, err.getvalue())
    code = max(codes) if codes else 0
    body = json.dumps(answers, ensure_ascii=False)
    if len(body) > MAX_OUTPUT:
        body = body[:MAX_OUTPUT] + "… (output cut)"
    return {"code": code, "body": body, "stderr": err.getvalue(),
            "argv": ["folder_report", "--folder", folder]}


@contextlib.contextmanager
def _deadline(seconds: float):
    """Give up on a command that runs too long, so one stuck tool cannot hang the whole server."""
    if not seconds or seconds <= 0:
        yield
        return
    import signal

    def _stop(signum, frame):
        raise Refused(f"the command took longer than {seconds:g} seconds and was stopped")

    previous = signal.signal(signal.SIGALRM, _stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def run_command(name: str, arguments: dict, allow_write: bool, timeout: float = DEFAULT_TIMEOUT) -> dict:
    """Run the tool's own command and carry back what it printed."""
    tool = TOOLS[name]
    writes = tool["side_effect"] == "write" and bool(arguments.get("apply"))
    if writes:
        if not allow_write:
            raise Refused(f"{name}: this server was started without --allow-write, so it will not write; "
                          f"run it again with apply false to see what it would do")
    if name == "folder_report":
        return run_folder_report(arguments, timeout)
    argv = tool["command"][1:] + tool["argv"](arguments)  # the command's own name first, then its words
    out, err = io.StringIO(), io.StringIO()
    from gwt_fetch import cli as fetch_cli
    code = 0
    # A call that writes is not stopped by the deadline: stopping a copy half-written would leave a
    # truncated image behind. Reads and dry runs keep it, so one stuck tool cannot hang the server.
    with _deadline(0 if writes else timeout):
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = fetch_cli.main(argv)
            except SystemExit as exc:  # a command that ends by exiting still has something to say
                code = _exit_code(exc)
    text = out.getvalue()
    errors = err.getvalue()
    if len(text) > MAX_OUTPUT:
        text = text[:MAX_OUTPUT] + "\n… (output cut)"
    body = text if text.strip() else errors
    return {"code": code, "body": body, "stderr": errors, "argv": argv, "writes": writes}


def _audit(name: str, ran: dict) -> None:
    """One line on stderr per call: what was asked and how it ended, so a lane's own log shows it."""
    line = {"tool": name, "argv": ran["argv"], "exit": ran["code"]}
    if ran.get("writes"):
        line["deadline"] = "not applied: this call writes"
    _emit(line)


def _audit_refusal(name: str, arguments: dict, refusal: str) -> None:
    """A refused call leaves a line too: docs say every call does, and a refusal is the one worth reading."""
    try:
        argv = TOOLS[name]["command"][1:] + TOOLS[name]["argv"](arguments)
    except (KeyError, TypeError):
        argv = []
    _emit({"tool": name, "argv": argv, "exit": 2, "refused": refusal})


def _emit(line: dict) -> None:
    print("gwt-mcp: " + json.dumps(line, ensure_ascii=False), file=sys.stderr, flush=True)


def handle(request: dict, *, roots: list[Path], allow_write: bool,
           timeout: float = DEFAULT_TIMEOUT) -> dict | None:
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
            ran = run_command(name, arguments, allow_write, timeout)
        except Refused as exc:
            _audit_refusal(name, params.get("arguments") or {}, str(exc))
            return _result(request_id, {"content": [{"type": "text", "text": str(exc)}], "isError": True})
        payload = {"content": [{"type": "text", "text": ran["body"]}], "isError": ran["code"] != 0}
        _audit(name, ran)
        return _result(request_id, payload)
    return _error(request_id, -32601, f"no such method: {method}")


def _result(request_id, result) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def serve(stream_in, stream_out, *, roots: list[Path], allow_write: bool,
          timeout: float = DEFAULT_TIMEOUT) -> int:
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
                answer = handle(request, roots=roots, allow_write=allow_write, timeout=timeout)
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
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                        help=f"seconds one tool call may take before it is stopped (default {DEFAULT_TIMEOUT})")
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
    return serve(sys.stdin, sys.stdout, roots=roots, allow_write=args.allow_write, timeout=args.timeout)


if __name__ == "__main__":
    raise SystemExit(main())
