---
title: "Check Sosa ancestor numbers in a family tree: gwt-sosa"
description: "Compare Sosa numbers with the rule that a father is 2n and a mother 2n+1, and list wrong, missing or repeated numbers from an offline tree dump."
---

# gwt-sosa

Checks that the Sosa numbers of a tree make sense. Offline, on a `gwt-check dump` file; it never writes to Gramps.

```bash
gwt-check dump tree.json
gwt-sosa check tree.json I0001
gwt-sosa check tree.json I0001 --sosa numbers.csv
gwt-sosa check tree.json I0001 --sosa-attribute Sosa --csv
```

The rule: the person is 1, the father of n is 2n, the mother is 2n+1, the generation is floor(log2 n), even numbers are men and odd numbers are women. Only birth relations are followed.

Without `--sosa`, it checks the computed numbering: a man at an odd position or a woman at an even one is an error; a parent with no recorded sex is a warning.

With numbers assigned elsewhere (a CSV with the columns `id` and `sosa`, several numbers in one cell separated by space, comma or semicolon; or the person attribute named by `--sosa-attribute`), it compares them with the rule:

| Code | Severity | Meaning |
|---|---|---|
| `wrong-number` | error | an assigned number the person does not hold in the ancestry |
| `missing-number` | error | an ancestor with no assigned number (a hole) |
| `duplicate-number` | error | one number given to two people |
| `sex-parity` | error | a number against the person's sex |
| `not-an-ancestor` | error | a number on someone outside the root's ancestry |
| `unknown-person` | error | an id that is not in the dump |
| `cycle` | error | a person is their own ancestor |
| `partial-collapse` | info | a repeated ancestor with only some of its numbers (a collapse is never an error) |
| `sex-unknown` | warn | no sex recorded at a position |

Output is one line per finding (or CSV with `--csv`: severity, code, sosa, generation, id, name, detail) and a count on stderr. The exit code is 1 when there are errors, 0 otherwise, 2 for a bad file, an unknown root, a bad number or both sources at once. `--max-gen` (default 25) limits the generations checked, and the missing-number check stops there too. An ancestor with an empty cell or attribute counts as missing. Assigned numbers are judged against an ancestry read to `--max-gen` or 25 generations, whichever is deeper. Within that depth, a correct number deeper than `--max-gen` is never called wrong. A number on an ancestor beyond that depth is not protected: it can still be reported as `not-an-ancestor` or `wrong-number`.
