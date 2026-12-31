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

The tools are the ones that work on local files, and the reading ones come first:

| Tool | What it does | Can it write? |
|---|---|---|
| `quality` | Sharpness, ink contrast and skew per view, with `soft` and `faint` flags. | No |
| `enhance` | One clean-up (`normalise`, `stretch`, `threshold`), kept only when it measures better. | Only image copies, and only with `--allow-write` |
| `straighten` | Levels a page, cuts a scanner frame, splits a double page at the fold. | Only image copies, and only with `--allow-write` |
| `viewmap` | Marks the views a source refused or that look blank, from the folder's own manifest. | No |
| `folder_report` | One answer with both: `quality`'s rows and `viewmap`'s marks for the same folder. | No |
| `crop` | Cuts the box that decides out of saved views, at the source's own pixels: one box, a grid, a half or both halves, printing the magnification of every piece. `frac` takes the box as fractions of the image, for a box measured on a preview. | Only image copies, and only with `--allow-write` |

## What it keeps from the toolkit

- **Nothing here writes to the family tree.** The tree tools are not in the list, so a server cannot be talked into a tree write by a clever argument.
- **A dry run by default.** `enhance`, `straighten` and `crop` take `apply`; the server refuses it unless it was started with `--allow-write`, so a client asking to write gets a refusal that says why. Without `apply`, `crop` is sent its own `--dry-run` and the answer says what it would write and how large each piece would be.
- **Every path has to sit inside a root.** `--root` is repeatable and defaults to the current folder; a path that resolves outside is refused before anything is read, and that goes for every image in a `crop` call, not just for the folder.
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

## Every call leaves a line

Each call writes one line to stderr: the tool, the words the command was given, and how it ended. A call the server refused leaves one too, with `refused` saying why, because a refusal is the line worth reading.

```
gwt-mcp: {"tool": "quality", "argv": ["quality", "--folder", "/data/reg/act-435", "--json"], "exit": 0}
```

The protocol's own answers travel on stdout, so this line never gets in the way of a client, and a lane's log shows exactly what an agent asked for.

## A stuck tool does not hang the server

Every call has a deadline: `--timeout` seconds (120 by default). A command that runs past it is stopped and the client gets an error saying so, instead of a server that never answers again.

A call that writes is the exception: it runs to the end, because stopping a copy half-written would leave a truncated image behind. The log line says `deadline: not applied: this call writes` so a slow copy is visible rather than silent.
