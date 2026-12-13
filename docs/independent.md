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
- A row that bridges two compatible groups joins them. However, a merge is rejected if any pair of rows across the two groups has conflicting folios: when clues share a place, date and tipo and include both conflicting folios (such as `12r` and `12v`) and a blank folio, row order decides which folio group the blank-folio row joins and can change the checked count and verdict. Review such conflicting-folio cases manually.
- A clue from another relative's act, with another folio, counts as another act. Two spellings of one folio are one folio, but only plain ones: a number, with `f.`, `fº`, `fol.` or `folio` before it and `r`, `ro`, `rº` or `recto` (or `v`, `vo`, `vº`, `vto`, `vuelto` or `verso`) after it. `f. 12 recto`, `fº 12 r`, `12 rº` and `12r` are all folio 12, recto. A number with no side (`f. 12`, `12`) is the same folio as that number with either side, so it never adds an act; `12r` and `12v` are two folios. Any other form (`libro 2 f. 12 r`, `acta 7`, `12r bis`) is compared as written, so a book prefix is never cut off; different spellings can split one act into two. Check book and act references before relying on the count.
- A date that never existed (`1805-02-31`, `31/02/1805`, day 0) is not read: that clue is never grouped and never counted. A leap day is read only in a leap year of the Gregorian calendar, also before 1582 (29 February 1500 is refused): conservative, give such a clue by hand if the register is Julian.
- Only a clue with `nivel` `acta` checks a group. A folio on an index card tells acts apart and proves nothing: two index cards with folios 12 and 14 are two acts, none of them checked.
- A group with no act is printed as `independencia no comprobada` and does not count.
- A clue with an empty place, date or tipo, or an uncertain or unreadable date (`circa 1805`, `before 1805-05-02`, `2 May 1805?`), forms its own singleton group: it is included in the reported `acts` total, but excluded from the `checked` count and verdict, and printed as `fecha no normalizada o datos vacios, revisar a mano`.
- Limit: two different acts of the same tipo on the same day in the same place, both without a folio, are counted as one. Give the folio when you have it.
- With two or more independent, checked acts the hypothesis is `corroborada`; otherwise it stays `hipotesis`. Duplicates never lift a hypothesis to a certainty.

Exit 0 when it printed, 2 on a file it cannot read.
