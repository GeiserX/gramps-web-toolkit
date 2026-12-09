# gwt-lugar

A direct ancestor with no place of birth or baptism cannot be matched to a book, so [`gwt-siblings`](siblings.md) has nothing to look in. `gwt-lugar` reads a [`gwt-check` dump](check.md) and, for each such ancestor of the root, counts the places where the children, the spouses and the brothers and sisters already in the tree were born or baptised. Offline and read-only: it reads no server, fetches nothing and writes nothing.

Standard library only. Run it as `gwt-lugar` once installed, or `python3 kinship/gwt_lugar.py`.

```sh
gwt-lugar --dump dump.json.gz [--root P000001] [--max-gen 30] [--json]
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

`--json` prints the same rows with `indicio` set to true. The same place written in two ways (case or accents) counts once.

## How to read it

Every row is a clue, not a finding. A child's place says where the parent lived when the child was born, a spouse's place says where the other half came from, and only a brother or sister's place says much about the birthplace. Look the place up in the books before writing anything in the tree.

People who may be alive are never listed and never count as support, so nothing about them leaves the tree. Ancestors that already have a place are not listed.

Exit 0 when at least one row is printed, 1 when none, 2 on bad input (an unreadable dump, an unknown root, `--max-gen` below 1).
