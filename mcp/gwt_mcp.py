"""gwt-mcp: the toolkit as a Model Context Protocol server, so an agent calls it as a tool and not a shell.

An agent that wants to know whether a downloaded folder can be read should not have to build a command line, and
a toolkit that lets one build any command line has handed over everything it can do. This server exposes the
toolkit's own commands as a fixed list of tools, each one with typed arguments, and nothing else: there is no tool
that runs a command of the caller's choosing.

The catalogue is not written here by hand. `policy.toml` says what each command may do, and the server asks each
command's own `argparse` parser what arguments it takes, so a command added to the toolkit appears as a tool
without anyone editing this file. A command with no row in the policy is not served, and a test fails when
`pyproject.toml` grows a console script the policy does not classify.

What the server keeps from the toolkit, on purpose:

- **The family tree is never served.** `gwt-apply`, `gwt-run` and the launcher that dispatches to them are
  classified `tree` or `never` and stay out of the catalogue, so a server cannot be talked into a tree write by a
  clever argument.
- **A capability is given when the server starts, never by an argument.** The commands that write files need
  `--allow-write`, the ones that reach the network need `--allow-network`, and the ones that write the shared
  state the lanes coordinate through need `--allow-state`. Without the flag the call is refused and says which
  one it wants.
- **Every path a caller gives has to be inside a root** the server was started with (`--root`, repeatable, the
  current directory by default). The policy names the arguments that carry a path, so a path that climbs out is
  refused before anything is read.
- **A call that would write is a dry run unless it is asked to write.** A command that has `--apply` gets
  `--dry-run` when `apply` is not true, and the answer says what it would have written.
- The toolkit's own refusals still stand: a copy that would land on its original, or over an existing file, is
  refused by the command itself, and the server passes the refusal back word for word.

Transport: JSON-RPC 2.0 over stdin and stdout, one message per line, which is what the protocol calls stdio. The
server answers `initialize`, `tools/list` and `tools/call`, and ignores notifications, as the protocol asks.

A lane whose harness cannot register an MCP server still gets the same guards from the terminal:

    gwt-mcp tools --only fetch            # the catalogue of one family, as JSON
    gwt-mcp call fetch_crop '{"images": ["/data/reg/v-01.jpg"], "frac": "0.1,0.2,0.4,0.3"}' --root /data/reg

The command reads local files and nothing else.
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import importlib
import io
import json
import signal
import sys
import tomllib
from pathlib import Path

SERVER_NAME = "gwt-mcp"
SERVER_VERSION = "0.4.0"
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL = "2025-06-18"
MAX_OUTPUT = 40000  # characters of a command's own output carried back in one answer
DEFAULT_TIMEOUT = 120  # seconds a single tool call may take before the server gives up on it
PAGE = 50  # tools per `tools/list` answer; the protocol's own cursor carries the rest

POLICY_FILE = Path(__file__).with_name("policy.toml")

# What each class of side effect needs before the server will make the call.
CAPABILITY = {"files": "allow_write", "net": "allow_network", "state": "allow_state"}
SERVED = ("read", "files", "net", "state")  # `tree` and `never` are classified and never served
FLAG_OF = {"allow_write": "--allow-write", "allow_network": "--allow-network", "allow_state": "--allow-state"}

INSTRUCTIONS = (
    "The toolkit's own commands as tools. Every path must sit inside the roots this server was started with. "
    "A command that writes files needs the server started with --allow-write, one that reaches the network needs "
    "--allow-network, and one that writes the shared lane state needs --allow-state; the family tree is never "
    "served. A write command without apply is a dry run and says what it would have written."
)


class Refused(Exception):
    """A call the server will not make, said plainly so the agent can tell the user why."""


class _Captured(Exception):
    """The parser a command built, caught at the moment it asked for its arguments."""

    def __init__(self, parser):
        self.parser = parser


# ------------------------------------------------------------------------------------------------------------------
# The policy: what each command may do, and what it must never do.
# ------------------------------------------------------------------------------------------------------------------


def load_policy(path: Path | str | None = None) -> dict:
    """The classified commands, exactly as policy.toml writes them."""
    return tomllib.loads(Path(path or POLICY_FILE).read_text()).get("command", {})


def _sub_rows(row: dict) -> dict:
    """The subcommand rows inside a command's row: every value that is itself a table."""
    return {name: value for name, value in row.items() if isinstance(value, dict)}


def _field(row: dict, name: str, default=None):
    return row.get(name, default)


# ------------------------------------------------------------------------------------------------------------------
# Reading a command's own arguments, so the schema is the command's and not this file's.
# ------------------------------------------------------------------------------------------------------------------

_PARSERS: dict[str, object] = {}


def parser_of(target: str):
    """The parser a console script builds, without letting it parse anything or do any work."""
    if target in _PARSERS:
        return _PARSERS[target]
    module_name, _, attr = target.partition(":")
    module = importlib.import_module(module_name)
    function = getattr(module, attr)
    box: dict[str, object] = {}

    def grab(self, args=None, namespace=None):
        box["parser"] = self
        raise _Captured(self)

    original, known = argparse.ArgumentParser.parse_args, argparse.ArgumentParser.parse_known_args
    argparse.ArgumentParser.parse_args = grab
    argparse.ArgumentParser.parse_known_args = grab
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            function([])
    except _Captured:
        pass
    finally:
        argparse.ArgumentParser.parse_args, argparse.ArgumentParser.parse_known_args = original, known
    _PARSERS[target] = box.get("parser")
    return _PARSERS[target]


def _subparsers(parser):
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action
    return None


def _walk(parser, path: tuple[str, ...]):
    """The parsers a tool's words pass through: the command's own, then each subcommand's."""
    chain = [parser]
    node = parser
    for name in path:
        subs = _subparsers(node)
        if subs is None or name not in subs.choices:
            return None
        node = subs.choices[name]
        chain.append(node)
    return chain


def _actions(chain) -> tuple[dict, dict, dict, dict]:
    """The arguments a tool takes, the parent command's kept apart from the subcommand's.

    The order matters: `gwt-fetch --delay 2 quality --folder x` is accepted and `gwt-fetch quality --delay 2` is not,
    because the parent parser has already handed the rest of the line to the subcommand. So the parent's own
    arguments are emitted before the subcommand and the subcommand's after it."""
    flags: dict[str, argparse.Action] = {}
    positionals: dict[str, argparse.Action] = {}
    own_flags: dict[str, argparse.Action] = {}
    own_positionals: dict[str, argparse.Action] = {}
    for index, parser in enumerate(chain):
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction) or action.dest == "help":
                continue
            if action.option_strings:
                flags[action.dest] = action
                if index == 0:
                    own_flags[action.dest] = action
            else:
                positionals[action.dest] = action
                if index == 0:
                    own_positionals[action.dest] = action
    return flags, positionals, own_flags, own_positionals


def _kind(action) -> str:
    if isinstance(action, (argparse._StoreTrueAction, argparse._StoreFalseAction)) or action.nargs == 0:
        return "boolean"
    if action.nargs in ("+", "*") or (isinstance(action.nargs, int) and action.nargs > 1):
        return "array"
    if action.type is int:
        return "integer"
    if action.type is float:
        return "number"
    return "string"


def _spec(action) -> dict:
    kind = _kind(action)
    spec: dict = {"type": kind, "description": (action.help or "").strip().split("\n")[0][:300]
                  or f"{action.dest.replace('_', ' ')}"}
    if action.choices:
        spec["enum"] = [str(choice) for choice in action.choices] if kind == "string" else list(action.choices)
    if kind == "array":
        spec["items"] = {"type": "string"}
    return spec


def _required(action) -> bool:
    if action.option_strings:
        return bool(action.required)
    return action.nargs not in ("?", "*") and action.default is None


def tool_of(program: str, path: tuple[str, ...], row: dict, command_row: dict) -> dict | None:
    """One tool: the command's own words, its arguments as the command declares them, and its policy row."""
    target = _field(command_row, "target")
    if not target:
        return None
    try:
        parser = parser_of(target)
    except BaseException as exc:  # a module that will not import here is not served, and says so
        raise Refused(f"{program}: its command could not be read ({exc.__class__.__name__}: {exc})") from exc
    if parser is None:
        raise Refused(f"{program}: its command builds no parser to read")
    chain = _walk(parser, path)
    if chain is None:
        return None
    flags, positionals, own_flags, own_positionals = _actions(chain)
    schema = {name: _spec(action) for name, action in flags.items()}
    schema.update({name: _spec(action) for name, action in positionals.items()})
    side_effect = _field(row, "side_effect") or _field(command_row, "side_effect")
    if side_effect not in SERVED:
        return None
    entry = {
        "command": [program, *path],
        "target": target,
        "description": _field(row, "description") or _field(command_row, "description") or program,
        "side_effect": side_effect,
        "schema": schema,
        "required": sorted(name for name, action in flags.items() if _required(action))
                    + [name for name, action in positionals.items() if _required(action)],
        "flags": list(flags),
        "positionals": list(positionals),
        "own_flags": list(own_flags),
        "own_positionals": list(own_positionals),
        # A subcommand adds its paths to its command's, it does not replace them: `fscache get --dir` keeps the
        # store the parent names. Only the names the command really takes survive: an argument it does not declare
        # cannot be passed to it, so confining it would be a promise about nothing.
        "paths": [one for one in dict.fromkeys(list(_field(row, "paths", []) or [])
                                               + list(_field(command_row, "paths", []) or []))
                  if one in schema and schema[one]["type"] in ("string", "array")],
        # A state command keeps a store, and its paths are that store: touching one of them is writing it. A
        # `files` command says which of its paths it writes to, because it also reads some.
        "writes_with": sorted(set(_field(row, "writes_with", []) or [])
                              | set(_field(command_row, "writes_with", []) or [])
                              | (set(_field(row, "paths", []) or []) | set(_field(command_row, "paths", []) or [])
                                 if (_field(row, "side_effect") or _field(command_row, "side_effect")) == "state"
                                 else set())),
        "always_writes": bool(_field(row, "always_writes", False) or _field(command_row, "always_writes", False)),
    }
    return entry


def tool_name(program: str, path: tuple[str, ...] = ()) -> str:
    """The name a client sees: the command without its `gwt-` prefix, and its subcommand if it has one."""
    name = program[4:] if program.startswith("gwt-") else program
    name = name.replace("-", "_")
    for part in path:
        name += "_" + part.replace("-", "_")
    return name


def build_catalogue(only: list[str] | None = None, policy: dict | None = None) -> tuple[dict, list]:
    """Every tool the policy serves, with the schema each command declares.

    The second answer names the commands that could not be read here, with the reason, so a lane is never left
    wondering why a command it can run is not in the list."""
    policy = load_policy() if policy is None else policy
    wanted = None
    if only:
        wanted = {name[4:] if name.startswith("gwt-") else name for name in only}
    catalogue: dict[str, dict] = {}
    notes: list[tuple[str, str]] = []
    for program, command_row in sorted(policy.items()):
        short = program[4:] if program.startswith("gwt-") else program
        if wanted is not None and short not in wanted and program not in wanted:
            continue
        if _field(command_row, "served") is False:
            continue
        target = _field(command_row, "target")
        try:
            parser = parser_of(target) if target else None
        except BaseException as exc:
            notes.append((program, f"its command could not be read ({exc.__class__.__name__}: {exc})"))
            continue
        if parser is None:
            notes.append((program, "its command builds no parser to read"))
            continue
        subs = _subparsers(parser)
        sub_rows = _sub_rows(command_row)
        if subs is None:
            entry = tool_of(program, (), command_row, command_row)
            if entry:
                catalogue[tool_name(program)] = entry
            continue
        for sub in sorted(subs.choices):
            row = sub_rows.get(sub) or sub_rows.get(sub.replace("-", "_")) or {}
            entry = tool_of(program, (sub,), row, command_row)
            if entry:
                catalogue[tool_name(program, (sub,))] = entry
    for name, entry in COMPOSED.items():
        if wanted is None or entry.get("family") in wanted:
            catalogue[name] = entry
    return catalogue, notes


# ------------------------------------------------------------------------------------------------------------------
# The tools that are not one command: two answers in one.
# ------------------------------------------------------------------------------------------------------------------


def run_folder_report(arguments: dict, timeout: float) -> dict:
    """The two reads a lane needs about a folder, in one answer: what quality measures and what viewmap marks."""
    from gwt_fetch import cli as fetch_cli
    folder = arguments["folder"]
    err = io.StringIO()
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
            answers[command] = _rows_of(command, buffer.getvalue(), err.getvalue())
    code = max(codes) if codes else 0
    body = json.dumps(answers, ensure_ascii=False)
    if len(body) > MAX_OUTPUT:
        body = body[:MAX_OUTPUT] + "… (output cut)"
    return {"code": code, "body": body, "stderr": err.getvalue(),
            "argv": ["folder_report", "--folder", folder]}


COMPOSED: dict[str, dict] = {
    "folder_report": {
        "command": ["folder_report"],
        "family": "fetch",
        "description": "Everything a lane needs before reading a folder, in one answer: quality's sharpness, "
                       "contrast and skew per view, and viewmap's refused and blank marks.",
        "side_effect": "read",
        "schema": {"folder": {"type": "string", "description": "Folder with the downloaded views (inside a root)."}},
        "required": ["folder"],
        "flags": [],
        "positionals": [],
        "paths": ["folder"],
        "writes_with": [],
        "always_writes": False,
        "run": run_folder_report,
    },
}


# ------------------------------------------------------------------------------------------------------------------
# Turning a validated call into the command's own words.
# ------------------------------------------------------------------------------------------------------------------


def _words(entry: dict, arguments: dict, dests: list[str]) -> list[str]:
    """The flags and positionals of these names, in the order the command declared them."""
    words = []
    for dest in dests:
        if dest not in arguments:
            continue
        value = arguments[dest]
        action = entry["schema"][dest]
        if dest in entry["flags"]:
            flag = "--" + dest.replace("_", "-")
            if action["type"] == "boolean":
                if value:
                    words.append(flag)
                continue
            words.append(flag)
            if action["type"] == "array":
                words.extend(str(one) for one in value)
            else:
                words.append(str(value))
        elif isinstance(value, list):
            words.extend(str(one) for one in value)
        else:
            words.append(str(value))
    return words


def build_argv(entry: dict, arguments: dict) -> list[str]:
    """The command's words for this call, in the order the command's own parser wants them.

    The parent command's arguments come first, then the subcommand, then the subcommand's own arguments: the parent
    hands the rest of the line to the subcommand and would refuse its options if they came after it."""
    words = _words(entry, arguments, entry.get("own_flags", []) + entry.get("own_positionals", []))
    words += list(entry["command"][1:])
    words += _words(entry, arguments, [dest for dest in entry["flags"] if dest not in entry.get("own_flags", [])])
    words += _words(entry, arguments, [dest for dest in entry["positionals"]
                                       if dest not in entry.get("own_positionals", [])])
    # A command that can be told to run dry is told so unless this call was asked to write.
    if "dry_run" in entry["schema"] and "dry_run" not in arguments and not is_write(entry, arguments):
        words.append("--dry-run")
    return words


def is_write(entry: dict, arguments: dict) -> bool:
    """Whether this call would write anything: the flag that asks for it, or a command that always writes.

    A command that reaches the network can also write what it downloaded, and that write is the one that leaves the
    roots: the network class is not exempt from the write rule."""
    if entry["side_effect"] not in ("files", "state", "net"):
        return False
    if entry.get("always_writes"):
        return True
    if arguments.get("apply") is True:
        return True
    return any(arguments.get(dest) for dest in entry.get("writes_with", []))


def needed_capability(entry: dict, arguments: dict) -> list[str]:
    """The start-up flags this call needs, in the order it should be told about them."""
    needed = []
    if entry["side_effect"] == "net":
        needed.append("allow_network")
    if entry["side_effect"] == "state":
        needed.append("allow_state")
    if entry["side_effect"] in ("files", "net") and is_write(entry, arguments):
        needed.append("allow_write")
    return needed


def check_arguments(name: str, arguments: dict, entry: dict) -> dict:
    """The arguments, once they are the ones the tool declares and no others."""
    unknown = set(arguments) - set(entry["schema"])
    if unknown:
        raise Refused(f"{name} does not take {', '.join(sorted(unknown))}")
    missing = [arg for arg in entry["required"] if arg not in arguments]
    if missing:
        raise Refused(f"{name} needs {', '.join(missing)}")
    for arg, value in arguments.items():
        spec = entry["schema"][arg]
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
            raise Refused(f"{name}: {arg} has to be one of {', '.join(str(c) for c in spec['enum'])}")
    return arguments


def check_paths(name: str, arguments: dict, roots: list[Path], entry: dict) -> None:
    """Every path a call names has to sit inside a root the server was started with."""
    for arg in entry.get("paths", []):
        if arg not in arguments or not arguments[arg]:
            continue
        for one in arguments[arg] if isinstance(arguments[arg], list) else [arguments[arg]]:
            if not isinstance(one, str):  # a flag that is not text is not a path, whatever the policy says
                continue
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


@contextlib.contextmanager
def _deadline(seconds: float):
    """Give up on a command that runs too long, so one stuck tool cannot hang the whole server."""
    if not seconds or seconds <= 0:
        yield
        return

    def _stop(signum, frame):
        raise Refused(f"the command took longer than {seconds:g} seconds and was stopped")

    previous = signal.signal(signal.SIGALRM, _stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def run_command(name: str, arguments: dict, capabilities: dict, catalogue: dict,
                timeout: float = DEFAULT_TIMEOUT) -> dict:
    """Run the tool's own command and carry back what it printed."""
    entry = catalogue[name]
    for needed in needed_capability(entry, arguments):
        if not capabilities.get(needed):
            raise Refused(f"{name}: this server was started without {FLAG_OF[needed]}, so it will not; "
                          f"start it with {FLAG_OF[needed]} to allow this, or ask for a dry run")
    if entry.get("run"):
        return entry["run"](arguments, timeout)
    writes = is_write(entry, arguments)
    argv = build_argv(entry, arguments)
    module_name, _, attr = entry["target"].partition(":")
    module = importlib.import_module(module_name)
    out, err = io.StringIO(), io.StringIO()
    code = 0
    # A call that writes is not stopped by the deadline: stopping a copy half-written would leave a
    # truncated image behind. Reads and dry runs keep it, so one stuck tool cannot hang the server.
    with _deadline(0 if writes else timeout):
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = getattr(module, attr)(argv) or 0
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


def _audit_refusal(name: str, arguments: dict, refusal: str, catalogue: dict) -> None:
    """A refused call leaves a line too: docs say every call does, and a refusal is the one worth reading."""
    try:
        argv = build_argv(catalogue[name], arguments)
    except (KeyError, TypeError):
        argv = []
    _emit({"tool": name, "argv": argv, "exit": 2, "refused": refusal})


def _emit(line: dict) -> None:
    print("gwt-mcp: " + json.dumps(line, ensure_ascii=False), file=sys.stderr, flush=True)


# ------------------------------------------------------------------------------------------------------------------
# The protocol.
# ------------------------------------------------------------------------------------------------------------------


def tool_list(catalogue: dict) -> list[dict]:
    """The catalogue as the protocol wants it: name, description and a JSON Schema per tool."""
    out = []
    for name, tool in sorted(catalogue.items()):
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


def _page(names: list[str], cursor: str | None) -> tuple[list[str], str | None]:
    """One page of tool names, and the cursor for the next one: a catalogue of hundreds is not one answer."""
    start = 0
    if cursor:
        try:
            start = max(0, int(cursor))
        except (TypeError, ValueError):
            raise Refused(f"not a cursor: {cursor}")
    page = names[start:start + PAGE]
    following = str(start + PAGE) if start + PAGE < len(names) else None
    return page, following


def handle(request: dict, *, roots: list[Path], capabilities: dict, catalogue: dict,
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
            "instructions": INSTRUCTIONS,
        })
    if method == "tools/list":
        names = sorted(catalogue)
        page, following = _page(names, (request.get("params") or {}).get("cursor"))
        answer = {"tools": tool_list({name: catalogue[name] for name in page})}
        if following:
            answer["nextCursor"] = following
        return _result(request_id, answer)
    if method == "tools/call":
        params = request.get("params") or {}
        name = params.get("name")
        if name not in catalogue:
            return _error(request_id, -32602, f"no such tool: {name}")
        try:
            arguments = check_arguments(name, params.get("arguments") or {}, catalogue[name])
            check_paths(name, arguments, roots, catalogue[name])
            ran = run_command(name, arguments, capabilities, catalogue, timeout)
        except Refused as exc:
            _audit_refusal(name, params.get("arguments") or {}, str(exc), catalogue)
            return _result(request_id, {"content": [{"type": "text", "text": str(exc)}], "isError": True})
        payload = {"content": [{"type": "text", "text": ran["body"]}], "isError": ran["code"] != 0}
        _audit(name, ran)
        return _result(request_id, payload)
    return _error(request_id, -32601, f"no such method: {method}")


def _result(request_id, result) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def serve(stream_in, stream_out, *, roots: list[Path], capabilities: dict, catalogue: dict,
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
                answer = handle(request, roots=roots, capabilities=capabilities, catalogue=catalogue,
                                timeout=timeout)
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
        description="The toolkit as a Model Context Protocol server: the toolkit's own commands as tools.")
    parser.add_argument("action", nargs="?", default="serve", choices=["serve", "tools", "call"],
                        help="serve (default), or print the catalogue, or make one call from the terminal")
    parser.add_argument("tool", nargs="?", help="with `call`: the tool's name")
    parser.add_argument("arguments", nargs="?", help="with `call`: the arguments as a JSON object")
    parser.add_argument("--root", action="append", default=[],
                        help="folder the tools may read and write in (repeatable; default: the current folder)")
    parser.add_argument("--allow-write", action="store_true",
                        help="let the commands that write files write them; without it those calls are refused")
    parser.add_argument("--allow-network", action="store_true",
                        help="let the commands that reach the network reach it")
    parser.add_argument("--allow-state", action="store_true",
                        help="let the commands that write the shared lane state write it")
    parser.add_argument("--only", default="",
                        help="serve only these command families, comma separated (e.g. fetch,check)")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                        help=f"seconds one tool call may take before it is stopped (default {DEFAULT_TIMEOUT})")
    parser.add_argument("--list", action="store_true", help="print the tools as JSON and exit")
    args = parser.parse_args(argv)
    roots = [Path(r).expanduser().resolve() for r in (args.root or ["."])]
    for root in roots:
        if not root.is_dir():
            print(f"gwt-mcp: not a folder: {root}", file=sys.stderr)
            return 2
    only = [one.strip() for one in args.only.split(",") if one.strip()]
    catalogue, notes = build_catalogue(only)
    capabilities = {"allow_write": args.allow_write, "allow_network": args.allow_network,
                    "allow_state": args.allow_state}
    if args.list or args.action == "tools":
        for program, reason in notes[:5]:
            print(f"gwt-mcp: {program} is not served here: {reason}", file=sys.stderr)
        if len(notes) > 5:
            print(f"gwt-mcp: {len(notes) - 5} more commands are not served here", file=sys.stderr)
        print(json.dumps(tool_list(catalogue), ensure_ascii=False, indent=2))
        return 0
    if args.action == "call":
        if not args.tool:
            print("gwt-mcp: call needs a tool name", file=sys.stderr)
            return 2
        if args.tool not in catalogue:  # say why, when the command is there but its module is not readable
            family = args.tool.split("_")[0]
            for program, reason in notes:
                if program == "gwt-" + family or program.startswith("gwt-" + family):
                    print(f"gwt-mcp: {program} is not served here: {reason}", file=sys.stderr)
        try:
            arguments = json.loads(args.arguments or "{}")
        except json.JSONDecodeError as exc:
            print(f"gwt-mcp: the arguments are not JSON: {exc}", file=sys.stderr)
            return 2
        answer = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                         "params": {"name": args.tool, "arguments": arguments}},
                        roots=roots, capabilities=capabilities, catalogue=catalogue, timeout=args.timeout)
        if "error" in answer:
            print(answer["error"]["message"], file=sys.stderr)
            return 2
        result = answer["result"]
        print("\n".join(part.get("text", "") for part in result["content"]))
        return 1 if result.get("isError") else 0
    return serve(sys.stdin, sys.stdout, roots=roots, capabilities=capabilities, catalogue=catalogue,
                 timeout=args.timeout)


if __name__ == "__main__":
    raise SystemExit(main())
