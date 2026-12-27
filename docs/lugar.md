---
title: "Estimate where an ancestor was born: gwt-lugar"
description: "For ancestors with no birth or baptism place, count where their children, spouses and siblings were born or baptised, as clues for which books to open."
---

# gwt-lugar

A direct ancestor with no place of birth or baptism cannot be matched to a book, so [`gwt-siblings`](siblings.md) has nothing to look in. `gwt-lugar` reads a [`gwt-check` dump](check.md) and, for each such ancestor of the root, counts the places where the children, the spouses and the brothers and sisters already in the tree were born or baptised. Offline and read-only: it reads no server, fetches nothing and writes nothing.

Standard library only. Run it as `gwt-lugar` once installed, or `python3 kinship/gwt_lugar.py`.

```sh
gwt-lugar --dump dump.json.gz --root I0001 [--max-gen 30] [--json]
```

## What it prints

A TSV with the header `person gen lugar apoyos fuentes indicio`, one row per ancestor and place, the best supported place first:

| column | meaning |
|---|---|
| person | the id of the ancestor with no place of birth, baptism or christening |
| gen | generation from the root (1 is a parent) |
| lugar | a place held by relatives, written as in the tree |
| apoyos | how many relatives give that place |
| fuentes | where they come from, such as `hermano:2;conyuge:1` |
| indicio | always `indicio` |

`--json` prints `{"indicio": true, "rows": [...]}`: `indicio` is one top-level field, not a field of each row. The same place written in two ways (case or accents) counts once.

## How to read it

Every row is a clue, not a finding. A child's place says where the parent lived when the child was born, a spouse's place says where the other half came from, and only a brother or sister's place says much about the birthplace. Look the place up in the books before writing anything in the tree.

People who may be alive never count as support. They are never listed either, with one exception: the deep ancestors with no events below. Ancestors that already have a place are not listed.

Exit 0 when at least one row is printed, 1 when none, 2 on bad input (an unreadable dump, an unknown root, `--max-gen` below 1).

## Ancestors with no events at all

A person with no events is normally treated as possibly alive and left out, because a redacted person may be anyone. The only exception is an ancestor with no events, never one marked private, who sits six or more generations from the root. The tool takes that depth as a sign of death and lists the ancestor by id like any other with no place, when a relative who is not possibly alive gives a place. The depth is not a proof: `Tree.living()` alone would still hold this person as possibly alive. Everyone else with no events stays held back, however old the dates around them look: a year found along the family can belong to an ancestor of someone living, so a date never unholds anyone.
