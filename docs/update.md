---
description: Put the toolkit a lane runs on the current main in one command, and find out from the other lanes when main moves.
---

# Keep a lane on the current toolkit (`gwt-update`)

A lane that starts its work with `gwt-update` stops depending on somebody sending the order to update. One command, one line of output, and it says which version it ended on in the same form every other tool reports.

```
$ gwt-update
gwt-update: 1a2b3c4d -> 746f8ccd (3 commit(s)); now 0+checkout+g746f8ccd
```

## What it does, in order

1. Finds the checkout this tool runs from (`--repo PATH` to point at another one) and reads the commit it is on.
2. Refuses when the checkout has uncommitted changes: a fast-forward would land on top of them. Nothing is touched.
3. Fetches `origin main` (`--branch` for another). **Offline is not an error**: it says `offline: staying on <version>`, exits 0, and the lane carries on. A lane in a tunnel or on a plane is not blocked by the toolkit. A fetch that hangs until its timeout counts as offline too: the timeout is reported as the reason, not raised as a traceback.
4. Refuses when the checkout has commits `origin/main` does not: a fast-forward would lose them.
5. Merges `--ff-only`. A merge, a rebase or a force is never done here.
6. Prints the version in the standard form: the installed distribution (`0.2.x.devN+g<sha>`) or, from a checkout, `0+checkout+g<sha>`.

Nothing in it reads or writes a tree, a snapshot or a log: it only touches the checkout's own git history.

## Finding out that main moved, without asking anyone (`--stamp` and `--check`)

The lanes share one small file, `$XDG_STATE_HOME/gwt/main.sha` (`~/.local/state/gwt/main.sha` by default): one line, the commit and when it was written.

- `gwt-update --stamp` writes it after a successful update. The coordinator's pass and any lane that updates can do the same, so the file names the current main.
- `gwt-update --check` reads it and compares with the checkout, without fetching and without writing anything:

```
$ gwt-update --check
gwt-update: 0+checkout+g1a2b3c4 is behind the stamped main 746f8ccd by 3 commit(s); run gwt-update
```

A checkout that carries its own commits on top of the stamped main is not behind it, and it is not told to update:

```
$ gwt-update --check
gwt-update: 0+checkout+g9f8e7d6 is ahead of the stamped main 746f8ccd: this checkout has commits that main does not, so there is nothing to fetch for it
```

Without network, `--stamp` writes the file only when the checkout is exactly what the last fetch brought as `origin/main`: the stamp never names a commit nobody knows was main, so no lane skips an update it needs. A checkout carrying its own commits, or one that never fetched, says `nothing stamped` and why.

That is the whole mechanism: a file in the state dir, no server, no new service. A lane that starts with `gwt-update --check` finds out from the others instead of from a person.

## Flags

| Flag | What it does |
|---|---|
| `--repo PATH` | The checkout to update (default: the one `gwt-update` runs from) |
| `--branch NAME` | The branch to follow (default `main`) |
| `--check` | Only compare with the stamped main: no fetch, no write |
| `--stamp` | After updating, write the commit to the shared file (offline: only when the checkout is what the last fetch brought as `origin/main`) |
| `--offline` | Skip the fetch and report where the checkout is |
| `--json` | One JSON object on stdout, for a lane that parses it |

Exit codes: `0` up to date, updated or offline; `1` refused (uncommitted changes, or commits a fast-forward would lose); `2` no checkout found.
