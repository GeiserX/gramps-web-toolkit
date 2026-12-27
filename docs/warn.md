---
title: "Find impossible dates in a family tree: gwt-warn"
description: "List children born before a parent, parents too young or too old, deaths before births, ancestry loops and probable duplicates from a tree dump."
---

# gwt-warn

Lists the incoherences of a tree: a person who is their own ancestor, a child born before a parent, a parent too young or too old at a birth, and probable duplicates. Offline, on a `gwt-check` dump; it never writes to Gramps. Every line is a lead for the researcher, never a merge or a correction.

```bash
gwt-check dump tree.json
gwt-warn check tree.json
gwt-warn check tree.json --csv --years 3 --max-mother 48
```

| Code | Severity | Meaning |
|---|---|---|
| `cycle` | error | a person is their own ancestor (through birth relations) |
| `born-before-parent` | error | the child's birth year is earlier than a parent's |
| `parent-too-young` | warn | the parent was younger than the limit at the birth |
| `parent-too-old` | warn | the parent was older than the limit at the birth |
| `death-before-birth` | error | the death year is earlier than the birth year |
| `born-after-parent-death` | error | the child was born after the mother died, or more than a year after the father died (a birth the year after is a posthumous child) |
| `life-too-long` | warn | the person died more than `--max-age` (105) years after their birth |
| `probable-duplicate` | warn | two records with the same name (accents, case and punctuation ignored) and birth years within `--years`, who are not parent and child |

Limits (inclusive, in years): mother 14 to 50, father 14 to 80; change them with `--min-mother`, `--max-mother`, `--min-father`, `--max-father`. `--max-age` (105) is the longest life before a warning. `--years` (2) is the birth-year gap for a duplicate. A person with no birth year is never judged by a check that needs one, but can still get a `cycle` error, which follows parent links only. A name of one word is never compared. Only birth relations are followed.

Dates are read with their Gramps modifier. "After 1778" is only a lower bound and "before 1778" only an upper bound, so a finding needs the bound that proves it. "About", a range, a span, or an estimated or calculated date makes the finding a warning, never an error: an estimated death before the birth is a `death-before-birth` warning. This applies to every rule that compares years, birth years included, except `probable-duplicate`. That check compares the plain birth year of each record and ignores the modifier, so "about 1750" and "after 1752" are within two years even when the dates do not prove it.

Output is one line per finding (or CSV: severity, code, id, name, detail) and a count on stderr. Exit code 1 when there are errors, 0 otherwise, 2 for a file that is not a dump.
