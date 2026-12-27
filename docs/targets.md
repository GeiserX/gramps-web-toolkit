---
title: "List people with no marriage act found: gwt-targets"
description: "Give a list of tree ids and see who has no family, who has a family with no marriage event, and which family links are broken, from an offline dump."
---

# gwt-targets

Given a list of ids, `gwt-targets` says which of them still need their marriage act searched. It reads a [`gwt-check` dump](check.md), offline and read-only: it reads no server, fetches nothing and writes nothing. It prints ids only, never names.

Standard library only. Run it as `gwt-targets` once installed, or `python3 kinship/gwt_targets.py`.

```sh
gwt-targets --dump dump.json.gz (--ids I0001,I0002 | --ids-file ids.txt) [--all] [--json]
```

`--ids-file` holds one id per line. Ids given twice are read once.

## What it prints

A TSV with the header `id objetivo conyuge_id estado`, one row per family of each person, in the order of the ids:

| column | meaning |
|---|---|
| id | the id given |
| objetivo | the person whose marriage is wanted (the same id) |
| conyuge_id | the other spouse of that family; empty when there is none, or when that spouse may be alive |
| estado | `sin-familia`, `sin-acta`, `completo` or `inconsistente` |

- `sin-familia`: the person has no family in the tree, so the spouse and the marriage are both unknown.
- `sin-acta`: a family with no Marriage event. The marriage act is still to be found.
- `completo`: a family that already has a Marriage event. These rows are left out unless you pass `--all`.
- `inconsistente`: the person lists a family that does not name them as a spouse. The family link is broken and must be repaired in the tree. It is not a marriage to search, so `conyuge_id` is empty.

An event that is not a Marriage (a divorce, say) does not make a family complete. A person with two families gets two rows.

People who may be alive are never listed and never named as spouses. Only their number is printed on stderr. `--json` prints the same rows with `vivos_omitidos` and `indicio` set to true.

Exit 0 when at least one row is printed, 1 when none, 2 on bad input (an unreadable dump, an id that is not in the dump, no ids).

A row is a place to search, not a finding: the act must be read before anything is loaded into the tree.
