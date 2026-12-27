---
title: "Which Gramps Web command-line tool does your task"
description: "Find your task in a table and get the command that already does it: reading the tree, applying changes, saving images and sharing agent work."
---

# What the toolkit already does

Before you write a script of your own, find your task here. Each row names the command that already does it and the page that explains it. If nothing fits, say so in a pull request or to the maintainer before you build something that overlaps.

Every command here is offline or read-only unless the row says it writes. None of them logs in for you, and `gwt-fetch` and `gwt-read` keep their own pacing and stop on a block.

## Looking at the tree

| You want to | Use | Page |
| --- | --- | --- |
| A copy of the whole tree to work from, read-only | `gwt-check dump` | [check](check.md) |
| Find a person in a dump by name and see their record | `gwt-check find`, then `gwt-check show` | [check](check.md) |
| Orphans, broken links, likely duplicates, contradicting dates | `gwt-check` | [check](check.md) |
| Know whether a finding is already in the tree, in conflict, or new | `gwt-novelty --dump DUMP --candidates FILE` | [novelty](novelty.md) |
| Check act cards and say whether the person is already there | `gwt-acts` | [acts](acts.md) |
| How two people are related, and what is new since the family was told | `gwt-report` | [report](report.md) |
| Rank the gaps in a tree as search tasks | `gwt-leads` | [leads](leads.md) |

## Writing to the tree

| You want to | Use | Page |
| --- | --- | --- |
| Check a change list before it is applied | `gwt-lint` | [lint](lint.md) |
| Apply a change list (dry run unless you pass `--apply`) | `gwt-apply` | [apply](apply.md) |
| Backup, dry run, apply, verify and check in one command | `gwt-run` | [run](run.md) |

Only the one writer applies. Research agents hand over a change list and never write.

## Images and books

| You want to | Use | Page |
| --- | --- | --- |
| Download pages from a IIIF manifest or a known viewer | `gwt-fetch iiif` | [fetch](fetch.md) |
| Cut a box out of an image you already have | `gwt-fetch crop` (`--frac` for a box as fractions of the page) | [fetch](fetch.md) |
| Read the waypoints and image links of a FamilySearch viewer URL, offline | `gwt-owc` | [film](film.md) |
| Pick the next image to open in a register with no index | `gwt-books next` | [books](books.md) |
| Log which images you read, and see which nobody read | `gwt-coverage add`, `gwt-coverage seen`, `gwt-ledger scan` | [coverage](coverage.md), [ledger](ledger.md) |
| Search what is already downloaded before going back to a site | `gwt-corpus` | [corpus](corpus.md) |

## Work shared between agents

| You want to | Use | Page |
| --- | --- | --- |
| Take the next search task, with a lease so nobody repeats it | `gwt-queue claim` | [queue](queue.md) |
| Ask whether a search was already done, and record it | `gwt-ledger check`, `gwt-ledger add` | [ledger](ledger.md) |
| Turn queue tasks into polite lookups | `gwt-batch` | [batch](batch.md) |
| One request pace for every agent on a machine | `gwt-gate` | [gate](gate.md) |

## What it does not do

- It does not download images from FamilySearch, and it never sends bursts. `gwt-read` does send record requests with your own FamilySearch session token, one at a time through the gate; it fetches records, not images.
- It does not write findings into the tree. A finding becomes a change list, goes through `gwt-lint`, and the writer applies it.
