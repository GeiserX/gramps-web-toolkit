---
title: "Back up, apply and verify a change list: gwt-run"
description: "Run the full chain for a Gramps Web change list in one command: backup, dry run, apply, verify and check. Once writing has begun, a rerun resumes after a stop."
---

# gwt-run

Writing a change list safely takes five commands: a backup, a dry run, the apply, a verify, and a check that the tree has no new problems. People and agents ended up writing that chain again for every project, as shell scripts that read gwt-apply's human output, and each copy broke in its own way: a new output line read as a failure, a read that hung for half an hour with nothing to say, an apply stopped halfway by a busy server and finished by hand. `gwt-run` is that chain as one command. It reads only the JSON the steps write, ends a step that hangs, and can be run again after any stop: it goes on from the first step that is not done.

Standard library only, plus what `gwt-apply` and `gwt-check` need. Each step is a `gwt-apply` or `gwt-check` run of its own, with the same `--config` file.

## Run a list

```sh
gwt run changes.jsonl --config gw.env [--known known.json] [--tag r12] [--dir DIR]
```

| Step | What it runs | Stops the run when |
|---|---|---|
| `backup` | `gwt-apply --save-snapshot DIR/pre.json.gz`, then reads the file back whole and keeps its md5 | the read fails or the file does not decompress |
| `dry_run` | `gwt-apply LIST --snapshot DIR/pre.json.gz`, offline on the backup | an op is a conflict or an error, or a skip that is not a no-op (see below) |
| `apply` | `gwt-apply LIST --apply --retry-guard --log DIR/apply.jsonl`; until a write begins, each try adds `--snapshot DIR/pre.json.gz` | gwt-apply stops before its first write (the tree changed since the backup, a refused server backup, bad input), an op is a conflict, a write may be on the tree and must be looked at first (see below), or the ops still fail after `--apply-tries` whole tries |
| `verify` | `gwt-apply LIST --verify` | an op is not in the tree, or the verify could not read the tree in `--verify-tries` tries |
| `gate` | `gwt-check check --from DIR/pre.json.gz --baseline DIR/pre.json.gz [--known K]` | gwt-check finds a problem the tree did not have before the run (except `place-no-coords` on a place this list created), or cannot finish |

`DIR` defaults to the list's path plus `.run` (`changes.jsonl.run/`). It holds `run.json`, the backup, each step's JSON and its full output (`backup.out`, `apply.out`, ...). `<step>.out` holds the last time the step ran (the tries inside one gwt-run, such as apply retries, share it). When the step runs again, the attempt before is kept as `<step>.out.prev`, one generation only, so a `FAIL` in `gate.out`, or in a grep over `DIR/*.out`, is the latest gate's. An empty `.out`, left by a gwt-run killed as the step started, does not replace the kept one. The backup is a gwt-apply snapshot: it is what `gwt-apply --revert DIR/apply.<run>.jsonl --pre DIR/pre.json.gz` needs to undo the run (see [Undo a run](apply.md#undo-a-run)). A new `DIR` and the files gwt-run writes in it are readable by their owner only, because they hold the tree's private records; a folder that exists keeps its mode, a file of the run that exists in it does not: each gwt-run closes those first, also when the run is already done. It leaves other files alone, and the file a link points at keeps its mode, also when a step writes to it. `--server-backup` also asks the server for its own backup before the first write. It is asked for until an apply log holds the server's confirmation, so a later apply try does not ask again; when the server refuses, gwt-apply writes nothing and the run stops (exit 4).

Every apply try passes the backup as `--snapshot` until a write to the tree begins, so a server that is busy at the login or during the check never skips it. With it gwt-apply checks, before its first write, that the tree is the one backed up and that nothing the list reads changed since. If it did, the run stops with nothing written, and running it again takes a fresh backup.

The gate compares the whole tree with the backup. One finding is left to the next step: a `place-no-coords` on a place this list's apply created (its own log names it) does not fail the gate, because a new place gets its point from geocoding after the run. The gate prints those places, adds the same line at the end of `gate.out` (gwt-check's own `FAIL place-no-coords` above it stays as gwt-check wrote it, as does `gate.json`), and `run.json` lists them under the gate's `geocode`. `gwt-geocode` writes an `update_place` list for them; apply it before you call the list done. A place that was in the tree before the run and has no point still fails the gate when this list puts its first event on it, and so does a place someone else added during the run.

A new problem from anyone else writing to the same tree between the backup and the gate fails this run too (exit 7); list the findings you expect from others in `--known`.

### Skips in the dry run

A first dry run of a new list should find nothing already done. A skip whose op finds the tree already as it asks (gwt-apply calls it a no-op, `"noop": true` in its JSON) is harmless and never stops the run. Any other skip means the tree already holds that object: the list or part of it ran before (`already made by key`), or the op matched an object the tree had (`reused ...`, `already has that child`). The run stops at the dry run unless that op's key is named with `--accept-skip KEY` (repeatable).

### Run it again

`run.json` records every step's status. Until the apply writes, running the same command again starts over: the list may be edited and the tree fixed after a refused dry run, so every step runs again. The new backup starts from the old one (`gwt-apply --save-snapshot --since`) and reads only what changed, so a fix costs seconds, not a second whole-tree read.

Once the apply has started, running the same command again skips the steps marked `ok` and goes on from the first that is not; a run that finished prints `done before` and writes nothing. The backup is never taken again, so it stays the tree as it was before the first write. Its md5 is checked before the run goes on: a backup changed or gone since is refused (exit 2), because the gate and `--revert` need it as it was.

An apply that stops halfway (a busy server answering `database is locked`, a dropped connection) is tried again by itself up to `--apply-tries` times (default 3) in each run of gwt-run, `--retry-wait` seconds apart. Each try reads the tree again, so what is already written reads as a skip and nothing is written twice; removals the earlier tries logged as done read as landed (gwt-apply reads its own logs in `DIR`). A conflict is not tried again: the tree changed under the list. Nor is a write that may be on the tree: when a write gets no answer and the object then holds someone else's change, or cannot be read, another try would write the list's value over it. The run stops with exit 4 and names the object, also under `no_retry` in `run.json`. The same holds when a try is ended by `--stall`, or gwt-run itself is killed, before the outcome of a write or a delete is known: the next try compares the object with the log (`gwt-apply --retry-guard`). And it holds when a Gramps ID of the list names another object by the next try: a delete that landed frees the ID, and the next object someone makes can get it. Look at it before you run the same command again, because that run writes the list's value. After a delete, look at both objects: the one the list meant and the one that has its Gramps ID now. If nothing refers to the second one, the next run deletes it. So take the delete out of the list, or correct it and start a new run (a new `--dir`), before you run anything again. gwt-run prints the warning before it notes in `run.json` that you were told, so a signal in between makes the next run stop and print it again.

A list edited after the apply wrote is refused (exit 2): it is a new run, so give it a new `--dir`. So is a command pointed at another server or tree than the one the run began on (`run.json` keeps `GWT_URL` and the tree, never the login), and a `run.json` that does not read. Two `gwt-run` on one `DIR` at once are refused too.

### A step that hangs

A step that prints no line and makes no API call (as its log in `DIR` shows) for `--stall` seconds (default 600) is ended, and the run exits 5 with the last thing the step did:

```text
gwt-run: backup: no progress for 600 s; last line: 'snapshot: GET /people/ page 7 (3000 Person so far)'
```

The whole-tree read in `gwt-apply --save-snapshot` prints one such line before every page for this reason. The verify also has a deadline, `--verify-timeout` (default 900 s), and is tried `--verify-tries` times (default 2). A step is ended with SIGTERM first, so a gwt-apply that holds the tree lock releases it. The same happens when gwt-run itself gets Ctrl-C, SIGTERM or SIGHUP: the step is ended, marked `stopped`, and gwt-run exits 128 plus the signal number (130, 143, 129).

A verify that could not read the tree (a failed login, a dropped connection) is tried again `--verify-tries` times, then the run exits 1; exit 6 is kept for ops the verify read as missing.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | every step went through |
| 1 | an unexpected failure (a backup that does not read back, a step that crashed, a verify or gate that could not read the tree) |
| 2 | bad input: a missing list, no tree, a list changed after the apply wrote, another server or tree than the run began on, a backup changed after the apply wrote, a `run.json` that does not read, another gwt-run on the same folder, a list gwt-apply refuses to read |
| 3 | the dry run refused the list; nothing was written |
| 4 | the apply did not finish: it stopped before its first write, met a conflict, or still failed after every try |
| 5 | a step showed no progress for `--stall` seconds, or the verify ran past its deadline |
| 6 | the verify found ops not in the tree |
| 7 | the gate found problems the tree did not have before the run |
| 130, 143, 129 | gwt-run got Ctrl-C, SIGTERM or SIGHUP; the step was ended |

## run.json

```json
{
 "format": "gwt-run/1",
 "list": "/work/changes.jsonl",
 "list_sha256": "9f2c...",
 "target": {"url": "https://gramps.example.org", "tree": "a1b2c3"},
 "status": "stopped",
 "exit": 3,
 "steps": {
  "backup": {"status": "ok", "md5": "41d8...", "objects": {"Person": 1204, "Family": 410}},
  "dry_run": {"status": "refused", "refused": ["[conflict] u-anna: conflict: no Person with Gramps ID I0099"]},
  "apply": {"status": "todo"},
  "verify": {"status": "todo"},
  "gate": {"status": "todo"}
 }
}
```

A step's `status` is `todo`, `running`, `ok`, `refused`, `failed`, `stalled` or `stopped`. A refused dry run lists, besides each op, gwt-apply's own refusal lines (a likely duplicate, as `[refused] ...`), and a refused skip carries the action that made it one. The apply step also keeps `tries`, and the counts of its last try that finished (a stopped or stalled apply has none). The gate lists under `geocode` the places this list created that still need a point, and a failed gate keeps gwt-check's `exit` and `new`, the count of new findings without those places; the run's own `why` says in words where it stopped. Each time a step is marked, its earlier outcome goes: a gate that passes on a rerun carries no `exit` or `new` from the failure before it. Only `tries` carries over, even when a signal stops the run while the step is being marked. A resumed run that finishes drops the run's own `exit` and `why` from the stop before it, so a run that says `done` carries no failure.

## Options

| Option | Default | |
|---|---|---|
| `--dir DIR` | `LIST.run` | the run's folder |
| `--config FILE` | | GWT_URL, the login and GWT_TREE, for every step; with `--server-backup`, also GWT_BACKUP_USERNAME and GWT_BACKUP_PASSWORD for an owner login that makes only the backup ([apply](apply.md#a-backup-stored-by-the-server-server-backup)) |
| `--tree ID` | | the tree the login must land in (GWT_TREE for every step) |
| `--known FILE` | | a gwt-check known file: findings the gate accepts |
| `--tag NAME`, `--private-new` | | passed to every gwt-apply step |
| `--server-backup` | off | also ask the server for a backup before the first write; nothing is written without it |
| `--accept-skip KEY` | | a dry-run skip that may pass (repeatable) |
| `--retries N`, `--retry-wait S` | 5, 30 | gwt-apply's tries per op and wait; the wait is also the pause between apply tries |
| `--apply-tries N` | 3 | whole apply runs before giving up, in each run of gwt-run |
| `--verify-tries N`, `--verify-timeout S` | 2, 900 | verify runs and the deadline of each |
| `--stall S` | 600 | seconds with no progress before a step is ended |
