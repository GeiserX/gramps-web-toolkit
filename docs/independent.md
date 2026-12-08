# gwt-independent

A hypothesis about a relative is worth only as many acts as stand behind it. The same wedding is often indexed twice (the husband's card and the wife's card have different ARKs), and a parent's card can point at that same wedding. Those are one clue. `gwt-independent` counts the acts, not the profiles. It reads one TSV, offline and read-only, and never touches a tree or a site.

Standard library only. Run it as `gwt-independent` once installed, or `python3 kinship/gwt_independent.py`.

```sh
gwt-independent --clues clues.tsv [--json]
```

## What it takes

A TSV with a header and the columns `hypothesis`, `ark`, `place`, `date`, `tipo`, `folio` and `nivel`. `nivel` is `acta` when the act itself was read and `indice` when only the index card was seen.

## How it counts

- Clues of one hypothesis with the same place, date and tipo are the same act, unless both give a folio and the folios differ. Case, accents and marks do not count (`Saint-Arnoult` is `Saint Arnoult`), `boda` and `matrimonio` are one tipo, and a date is read as a day: `1805-05-02`, `2 May 1805`, `2 mayo 1805` and `02/05/1805` (day first) are the same day. The same wedding under two ARKs counts once.
- A row that bridges two groups joins them, whatever the order of the rows.
- A clue from another relative's act, with another folio, counts as another act.
- Only a clue with `nivel` `acta` checks a group. A folio on an index card tells acts apart and proves nothing: two index cards with folios 12 and 14 are two acts, none of them checked.
- A group with no act is printed as `independencia no comprobada` and does not count.
- A clue with an empty place, date or tipo, or a date that cannot be read (`circa 1805`), is never grouped with another and never counted; it is printed as `fecha no normalizada o datos vacios, revisar a mano`.
- Limit: two different acts of the same tipo on the same day in the same place, both without a folio, are counted as one. Give the folio when you have it.
- With two or more independent, checked acts the hypothesis is `corroborada`; otherwise it stays `hipotesis`. Duplicates never lift a hypothesis to a certainty.

Exit 0 when it printed, 2 on a file it cannot read.
