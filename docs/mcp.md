---
title: "The toolkit as a Model Context Protocol server: gwt-mcp"
description: "Serve the toolkit's own commands as MCP tools: the catalogue comes from each command's parser, every path stays inside a root, and the family tree is never served."
---

# `gwt-mcp`: the toolkit as a Model Context Protocol server

An agent that wants to know whether a downloaded folder can be read should not have to build a command line, and a toolkit that lets one build any command line has handed over everything it can do. `gwt-mcp` exposes the toolkit's own commands as a fixed list of tools, each one with typed arguments, and nothing else: there is no tool that runs a command of the caller's choosing.

```
gwt-mcp --root /data/reg                       # serve on stdin/stdout, reading inside /data/reg
gwt-mcp --root /data/reg --allow-write         # the same, and the commands that write files may write them
gwt-mcp --only fetch --root /data/reg          # serve one family of commands, so the list stays short
gwt-mcp tools --only fetch                     # the catalogue as JSON, no server
gwt-mcp call fetch_crop '{"images":["/data/reg/v-01.jpg"],"frac":"0.1,0.2,0.4,0.3"}' --root /data/reg
```

## Where the tool list comes from

Not from this page and not from a list kept by hand. Two things decide it:

- **`policy.toml`, beside the server**, classifies every console script the toolkit ships. A command with no row there is not served, and a test compares the policy with `pyproject.toml`, so a command added to the toolkit without a row breaks the build instead of being served unclassified.
- **Each command's own `argparse` parser** says what arguments a tool takes. The server asks for the parser without letting the command run, so the schema, the types, the allowed values and which arguments are required are the command's, not a copy that can drift.

A command with subcommands becomes one tool per subcommand, named after both: `gwt-fetch quality` is `fetch_quality`, `gwt-fetch crop` is `fetch_crop`, `gwt-check act` is `check_act`.

## The four things a command may touch

The policy gives every command the furthest it can reach, and the server asks for the matching flag **when it starts**, never as an argument of the call:

| Class | What it means | What the server needs |
|---|---|---|
| `read` | Reads local files and prints an answer. | Nothing. |
| `files` | Writes files, inside the roots it was given. | `--allow-write` for a call that would write; a dry run needs nothing. |
| `net` | Reaches the network. | `--allow-network`. |
| `state` | Writes the shared state the lanes coordinate through: ledger, queue, gate, cache, board. | `--allow-state`. |
| `tree` | Writes the family tree. | Never served. The row is in the policy so the decision is written down. |
| `never` | Not served, with the reason beside it. | `gwt-run`, `gwt-update`, `gwt-batch`, `gwt-gate` and the general launcher, which dispatches to everything. |

So a server started with no flags serves the offline reads and refuses everything else, and says which flag it wants:

```
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"fetch_enhance","arguments":{"folder":"/data/reg/act-435","apply":true}}}
→ fetch_enhance: this server was started without --allow-write, so it will not; start it with --allow-write to allow this, or ask for a dry run
```

## What it keeps from the toolkit

- **Nothing here writes to the family tree.** `gwt-apply`, `gwt-run` and the launcher that dispatches to them are classified `tree` or `never`, so a server cannot be talked into a tree write by a clever argument.
- **A dry run by default.** A command that can be told to run dry is told so unless the call asked to write: `fetch_crop` without `out` is sent its own `--dry-run` and the answer says what it would write and how large each piece would be.
- **Every path has to sit inside a root.** The policy names the arguments that carry a path, and every one of them is resolved and checked before anything is read, including every image of a `crop` call.
- **No argument of the caller's choosing reaches a command.** Each tool declares the arguments its command declares and rejects anything else, so there is no field that becomes a shell word.
- **The toolkit's own refusals still stand.** A copy that would land on its original, or over an existing file, is refused by the command itself and the refusal comes back word for word.

This is the opposite of the MCP servers that hand an agent the whole tree: `cabout-me/gramps-mcp` was looked at and discarded for giving total write access with no protection for living people, under a licence the toolkit cannot take.

## Wiring it into a client

Any MCP client that can start a command will do:

```json
{
  "mcpServers": {
    "gramps-web-toolkit": {
      "command": "gwt-mcp",
      "args": ["--root", "/data/reg", "--only", "fetch"]
    }
  }
}
```

## A lane with a terminal and no MCP client

A research lane runs commands from a shell; it has nowhere to register a server. It gets the same guards with two subcommands:

```
gwt-mcp tools --only fetch                                   # the names, the arguments and their types
gwt-mcp call fetch_quality '{"folder":"/data/reg/act-435"}' --root /data/reg
```

`call` answers with the command's own output and exits 1 when the command refused, so a lane can test the exit code the way it always has. What it adds over the bare command is the part that matters to a lane that does not know the toolkit by heart: the arguments are checked against the command's own parser, every path is kept inside the root it was given, and a command that would write is refused unless the lane started the server with `--allow-write`. What it does not add is speed or familiarity: a lane that already knows `gwt-fetch crop --frac ...` loses nothing by keeping to the command.

## Every call leaves a line

Each call writes one line to stderr: the tool, the words the command was given, and how it ended. A call the server refused leaves one too, with `refused` saying why, because a refusal is the line worth reading.

```
gwt-mcp: {"tool": "fetch_quality", "argv": ["quality", "--folder", "/data/reg/act-435", "--json"], "exit": 0}
```

The protocol's own answers travel on stdout, so this line never gets in the way of a client, and a lane's log shows exactly what an agent asked for.

## A catalogue of hundreds is not one answer

`tools/list` answers fifty tools at a time and puts the rest behind the protocol's own `nextCursor`, so a client that asks for the catalogue does not receive a wall of text. `--only` goes further and serves one family.

## A stuck tool does not hang the server

Every call has a deadline: `--timeout` seconds (120 by default). A command that runs past it is stopped and the client gets an error saying so, instead of a server that never answers again.

A call that writes is the exception: it runs to the end, because stopping a copy half-written would leave a truncated image behind. The log line says `deadline: not applied: this call writes` so a slow copy is visible rather than silent.
