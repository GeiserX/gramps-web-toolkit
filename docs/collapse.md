---
title: "Find pedigree collapse in a family tree: gwt-collapse"
description: "List the ancestors who appear more than once in a person's ancestry, with every Sosa number they take and the generation, from an offline dump."
---

# gwt-collapse

Lists the ancestors who appear more than once in a person's ancestry (pedigree collapse), with every Sosa number they take and the generation. It works offline on a `gwt-check dump` file and never writes to Gramps.

```bash
gwt-check dump tree.json
gwt-collapse ancestors tree.json I0001 --max-gen 12 --span 3
gwt-collapse ancestors tree.json I0001 --csv --all
```

Sosa numbering: the person is 1, the father of n is 2n, the mother is 2n+1, the generation is floor(log2 n). Only birth relations (father and mother links marked Birth) are followed. The birth father and the birth mother are each the first one found over all the person's parent families, so a birth mother recorded in a later family than the birth father still counts. A step or adoptive link names nobody. The relation is read as text whether the dump writes it as a string or as a `{"string": ...}` object. A birth year in another calendar is the Gregorian year of its day: 5 Brumaire of the year 8 is 1799. Without the serial day Gramps stores (`sortval`), a Julian year stands as written and a French Republican date gives no year. A dump that is cut short, damaged or not an object is one line on stderr and exit code 2, in `gwt-collapse`, `gwt-sosa`, `gwt-couple` and `gwt-warn` alike.

| Option | Meaning |
|---|---|
| `--max-gen N` | stop after N generations (default 25) |
| `--span N` | warn when the same ancestor sits in generations more than N apart (default 2) |
| `--csv` | CSV instead of text |
| `--all` | with `--csv`, one row per position, not only the repeated people |

A repeated ancestor is a collapse, not an error. An `origin` is one whose positions are not all inherited from another repeated ancestor. A person met inside their own line is reported as a cycle and not followed. The text report prints the cycle; with `--csv` it goes to stderr, so the CSV stays one table. Unknown ids and files that are not a dump exit 2. So does a dump with a null or a number where a list or an object belongs (`"people": null`, a person with no `handle`, a reference with no `ref`, a `surname_list` that holds something other than objects, a `dateval` that is not a day, a month and a year): one line names what is wrong. `gwt-sosa`, `gwt-couple` and `gwt-warn` read the dump the same way. So does an ancestry of more than 1,000,000 positions within `--max-gen`: give a smaller `--max-gen`.

The same numbers appear in `pedigree-completeness` and `evidence-fan` (`gwt-report`): slot n, generation floor(log2 n), father 2n, mother 2n+1. A test keeps the two in step on invented trees. The differences: by default the reports also leave out private and living people, links tagged as conflicting and parents that are ambiguous (two birth families with different parents), and stop at generation 12; `gwt-collapse` takes the first birth father and birth mother over all parent families and goes to `--max-gen` (25).
