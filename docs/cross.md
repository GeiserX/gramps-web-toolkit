---
title: "Match a name index against your family tree: gwt-cross"
description: "Score the rows of a downloaded CSV or TSV index, or INSEE death files, against the people in a tree dump, and list the best leads to check."
---

# gwt-cross

Cross a downloaded name index against the people of the tree. Everything runs offline: it reads a CSV or TSV and a `gwt-check` dump, and prints the rows that agree. A score is a lead for the reader, never an identification.

```bash
gwt-check dump tree.json
gwt-cross index.csv --dump tree.json --only-parentless --min-score 6 --limit 30
```

Output (tab separated): `score`, Gramps ID, what agreed, the index reference, the row. A summary (`rows`, `people`, `leads`) goes to stderr.

| Option | Meaning |
| --- | --- |
| `--only-parentless` | only people with no parents in the tree, the ones the line stops at |
| `--min-score N` | default 6; surname alone scores 4 |
| `--limit N` | print the best N |
| `--format json` | the same rows as JSON |
| `--compare` | for a row that fits one person, say what it adds field by field (see below) |
| `--common N` | a surname borne by N people of the tree or more is common (Dorgas, Vargas): a row whose only agreement is names, with no place and no year, is marked as a probable namesake (see below). Default 0: off |
| `--no-death` | only people with no death event of their own in the tree: who in the index is their death? A death the person only witnessed is not theirs |
| `--encoding E` | force the encoding; by default UTF-16 when the file starts with a UTF-16 BOM, else UTF-8 (with or without BOM), else Windows-1252. A UTF-16 file without a BOM is not detected: pass `--encoding utf-16` |

The index needs a header. Column names are matched in Spanish, French and English: surname (`apellido`, `nom`), given (`nombre`, `prenom`), year (`ano`, `annee`, a full date is fine), place (`lugar`, `lieu`, `commune`), reference (`ref`, `cote`, `url`). The delimiter (tab, semicolon, comma or bar) is detected.

Scoring: surname equal +4 (particles such as "de la" or a double surname +3, same sound after a rough key, so Vinol and Binol or Gero and Jero, +3, close spelling +2, and the same stem with another vowel ending or `ie` for `e`, so Siefre, Sefre and Sefra agree, +2); the first given name equal +3 (another shared name +1) and the full given name equal +1 more; same place +2 (a row place longer than four characters also counts when it is part of a tree place); year equal to a birth or baptism +3, within 5 +2, within 15 +1. For INSEE records the death year is also compared with death years in the tree. The closest gap scores once. A row with no surname agreement is dropped even at `--min-score 0`. A shared particle such as `de` alone gives no phonetic points. A row that fits several people equally lists all their IDs, comma separated: a common name or a duplicate in the tree, never a pick. Rows are compared with people who share a surname sound letter. A dump without events still supports name matching.

Exit 0 when a row reached the score, 1 when none did, 2 when the index or the dump cannot be read.

Example: the row `DUPRE;Marie;1851;Saint Arnoult;R1` against Marie Anne Dupré, born 1850 in Saint-Arnoult, scores 11 (surname, given name, place, year).

## What a row adds: `--compare`

A score says a row looks like a person. `--compare` says what the row would change. For a row that fits exactly one person it adds a last tab column (and a `compare` key in JSON) with one verdict per field the row has:

| Field | Verdicts |
| --- | --- |
| `birth` (the row's year against the tree's birth and baptism years), `death` (the row's second year, INSEE rows, against death years) | `agree` equal, `near` within 5 years, `conflict` further apart, `new` the tree has no such year. Only the person's own events count (role Primary, or no role): the year of a baptism they sponsored or a wedding they witnessed is not their year, and its place is not their place |
| `place` | `agree` the place is one the tree has for the person, or a row place longer than four characters is part of one (`Arnoult` agrees with `Saint-Arnoult`), `conflict` the tree has places and none match, `new` the tree has no place. The tree's places are those of the person's own events |

Example: `birth=near place=agree`. A field the row does not have is left out. A row that fits several people compares nothing (empty `compare`). Read `conflict` as a question for a person, never as a fix: nothing in the tree is changed. Without the flag the output is exactly what it was.

## Common surnames: `--common`

In a tree with many Dorgas or Vargas, a row that agrees only on surname and given name fits any of them. With `--common 5`, a lead whose person bears a surname that five people or more of the tree bear, and whose row agreed on neither place nor year, gets `+homonimo?` at the end of `why` (and `"homonym": true` in JSON). The score does not change and the row is not dropped: it is a lead to check against a place or a year before anyone believes it. A row that agrees on a place or a year is never marked. A person with several surnames counts by the most common one. Without the flag nothing is marked.

## The INSEE file of deceased people

`gwt-cross` also reads the INSEE "fichier des personnes décédées" (data.gouv.fr, one file per year from 1970, fixed columns) without conversion, and several files at once: `gwt-cross deces-1974.txt deces-1975.txt --dump tree.json --no-death --min-score 10`. The reader streams the file and retains rows that share a surname sound key with the tree. It accepts UTF-8 with or without a byte order mark. The reference shows the file, the act number and the death date and commune. The file only lists people who died, so a hit with the surname, the first name and the exact birth year (score 10; 11 or more with the full given name or the place) is a strong lead for the act, never an identification.
