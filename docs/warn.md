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
| `probable-duplicate` | warn | two records with the same name (accents, case and punctuation ignored) and birth years within `--years`, who are not parent and child |

Limits (inclusive, in years): mother 14 to 50, father 14 to 80; change them with `--min-mother`, `--max-mother`, `--min-father`, `--max-father`. `--years` (2) is the birth-year gap for a duplicate. A person with no birth year is never judged, and a name of one word is never compared. Only birth relations are followed.

Output is one line per finding (or CSV: severity, code, id, name, detail) and a count on stderr. Exit code 1 when there are errors, 0 otherwise, 2 for a file that is not a dump.
