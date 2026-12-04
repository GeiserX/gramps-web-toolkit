# gwt-collapse

Lists the ancestors who appear more than once in a person's ancestry (pedigree collapse), with every Sosa number they take and the generation. It works offline on a `gwt-check dump` file and never writes to Gramps.

```bash
gwt-check dump tree.json
gwt-collapse ancestors tree.json I0001 --max-gen 12 --span 3
gwt-collapse ancestors tree.json I0001 --csv --all
```

Sosa numbering: the person is 1, the father of n is 2n, the mother is 2n+1, the generation is floor(log2 n). Only birth relations (father and mother links marked Birth) are followed. Each person is read through the first family they are a child of.

| Option | Meaning |
|---|---|
| `--max-gen N` | stop after N generations |
| `--span N` | warn when the same ancestor sits in generations more than N apart |
| `--csv` | CSV instead of text |
| `--all` | list every position, not only the repeated people |

A repeated ancestor is a collapse, not an error. An `origin` is one whose positions are not all inherited from another repeated ancestor. A person met inside their own line is reported as a cycle. Unknown ids and files that are not a dump exit 2.
