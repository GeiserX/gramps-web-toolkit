---
title: "The toolkit as a Model Context Protocol server: gwt-mcp"
description: "Serve the toolkit's offline commands as MCP tools, with every path confined to a root and the image commands refusing to write unless the server was started with --allow-write."
---

# `gwt-mcp`: the toolkit as a Model Context Protocol server

An agent that wants to know whether a downloaded folder can be read should not have to build a command line, and a toolkit that lets one build any command line has handed over everything it can do. `gwt-mcp` exposes a fixed list of tools, each one a named command with typed arguments, and nothing else.

```
gwt-mcp --root /data/reg                       # serve on stdin/stdout, reading inside /data/reg
gwt-mcp --root /data/reg --allow-write         # the same, and the image commands may write their copies
gwt-mcp --list                                 # the tool catalogue as JSON, no server
```

## What a client sees

The server speaks JSON-RPC 2.0 over stdin and stdout, one message per line, which is what the protocol calls stdio. It answers `initialize`, `tools/list` and `tools/call`, and ignores notifications.

```
{"jsonrpc":"2.0","id":1,"method":"tools/list"}
{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"quality","arguments":{"folder":"/data/reg/act-435"}}}
```

The tools in this first version are the ones that read local files:

| Tool | What it does | Can it write? |
|---|---|---|
| `quality` | Sharpness, ink contrast and skew per view, with `soft` and `faint` flags. | No |
| `enhance` | One clean-up (`normalise`, `stretch`, `threshold`), kept only when it measures better. | Only image copies, and only with `--allow-write` |
| `straighten` | Levels a page, cuts a scanner frame, splits a double page at the fold. | Only image copies, and only with `--allow-write` |

## What it keeps from the toolkit

- **Nothing here writes to the family tree.** The tree tools are not in the list, so a server cannot be talked into a tree write by a clever argument.
- **A dry run by default.** `enhance` and `straighten` take `apply`; the server refuses it unless it was started with `--allow-write`, so a client asking to write gets a refusal that says why.
- **Every path has to sit inside a root.** `--root` is repeatable and defaults to the current folder; a path that resolves outside is refused before anything is read.
- **No argument of the caller's choosing reaches a command.** Each tool declares its arguments and rejects anything else, so there is no field that becomes a shell word.
- **The toolkit's own refusals still stand.** A copy that would land on its original, or over an existing file, is refused by the command itself and the refusal comes back word for word.

This is the opposite of the MCP servers that hand an agent the whole tree: `cabout-me/gramps-mcp` was looked at and discarded for giving total write access with no protection for living people, under a licence the toolkit cannot take.

## Wiring it into a client

Any MCP client that can start a command will do:

```json
{
  "mcpServers": {
    "gramps-web-toolkit": {
      "command": "gwt-mcp",
      "args": ["--root", "/data/reg"]
    }
  }
}
```

The server writes nothing outside the roots it was given and reads no network: the commands it wraps are the offline ones.
