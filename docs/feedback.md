---
title: "Recording toolkit friction: gwt-feedback"
description: "One command so each agent writes down what happened the moment it happened, and a dump to the backlog page that never repeats an entry."
---

# Recording friction: gwt-feedback

Whoever uses the toolkit meets the friction at the moment: a command that does not say what it needs, a flag
that is missing, a message that confuses. That moment is the only one where the detail is whole, and it is
exactly when nobody writes anything down, because writing costs more than carrying on. `gwt-feedback` lowers
that cost to one line: what was expected and what happened are recorded, and the dump to the
[backlog](backlog.md) happens later, in one go, without duplicating what the page already has.

```bash
gwt-feedback add \
  --command "gwt-fetch ad37-units demo-ark --out /tmp/x" \
  --expected "the unit's list of views" \
  --got "403 with an empty body, without saying what is missing" \
  --kind hueco --cost S
```

The note is stored in that agent's store and the command prints its id. If the same note is written again in
the same words (spacing and capitals do not count), it is not repeated: it says `already there` and leaves the
file alone.

## The three fields

| Field | What it is |
| --- | --- |
| `--command` | The command that failed or was missing, with its arguments, as it was typed. |
| `--expected` | What it was expected to do. |
| `--got` | What actually happened, with the detail that proves it (code, text, count). |

`--kind` tells `fallo`, `hueco` and `mejora` apart; `--cost` estimates the fix as `S`, `M` or `L`; `--case`
keeps the case that motivated it, if there is one. Without `--command`, `--expected` and `--got` there is no
note: the command exits with an error instead of storing half a friction.

## Where it lives

One JSONL file per agent, `<store>/<agent>.jsonl`, with `0600` permissions and the directory at `0700`. The
store is `--store`, or `GWT_FEEDBACK_DIR`, or `$XDG_STATE_HOME/gwt-feedback`, or `~/.local/state/gwt-feedback`.
The agent comes from `--agent`, or from `GWT_AGENT` (the same variable the [loop](agent-loop.md) lanes use), or
from `local`. Two agents never write to the same file, so two lanes at the same time do not overwrite each
other, and the agent name is sanitised before it becomes a file name.

```bash
gwt-feedback list            # oldest first
gwt-feedback list --json     # to read it from another program
gwt-feedback list --agent lane-2 --limit 20
```

An unreadable line in the store does not wipe the good ones: `list` counts it on stderr and carries on.

## What the page already has: `skip`

The marker stops `dump` from repeating what `dump` itself wrote, but it does not recognise what was compiled by
hand before the command existed. That is what `skip` is for: it takes the note id and the reason, and that note
is never written to the page again, not in this run and not in the next ones.

```bash
gwt-feedback skip 6d57965e7e63 --porque "already backlog entry 30"
gwt-feedback dump --page docs/backlog.md    # 0 new, 3 already there, 18 skipped
```

The reason is stored with the id and the agent in `saltadas.jsonl`, inside the store, so whoever comes back to
the note knows why it is not on the page. Skipping an id that has not arrived yet is not an error: a note
arriving with that id will not go to the page either, and the command says so when it does it. An unreadable
line in `saltadas.jsonl` stops the dump just like one in the store: better to leave the page alone than to
write it by halves.

## Dumping it to the backlog

```bash
gwt-feedback dump --page docs/backlog.md --dry-run   # shows what it would write
gwt-feedback dump --page docs/backlog.md             # writes it
```

Each note is written as one more entry on the page, in the same shape as the others (`What happens`,
`How to check it`, `Cost`, `Source`), numbered on from the last entry the page has, and the ones skipped with
`skip` are not written. So as not to duplicate, each entry carries a marker `<!-- feedback:<id> -->` underneath:
the id is the fingerprint of the content, so a note that is already on the page is not written again, neither
in the next run nor because another agent dumped it earlier. Two agents recording the same friction in the same
words produce a single entry, with both of them as the source.

Entries written in the older Spanish template are still recognised, by their text: a page dumped before this
translation keeps deduplicating exactly as it did.

`dump` does not touch the page if the store has any unreadable line: it would rather stop than write half a
backlog. With `--dry-run` it writes nothing and shows on stdout what it would add.

## What it does not do

It does not call the network, it does not reorder or rewrite the entries already on the page, and it does not
decide what matters: it collects what the agent saw and leaves it where it gets read. The order of work still
comes from whoever keeps the list.
