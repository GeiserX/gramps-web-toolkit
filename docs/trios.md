---
title: "Extract parents and spouses from burial OCR: gwt-trios"
description: "Read OCR text from Spanish parish burial registers and draft rows with the person, parents and spouse. Give a GEDCOM to mark the names it already has."
---

# gwt-trios: pull person-parents-spouse trios out of parish burial OCR

A full-text sweep (`gwt-fulltext sweep-js` / `ingest`) leaves hits whose OCR window still has to be read by hand before `gwt-acts check` or `gwt-fsindex` can use it. gwt-trios drafts that step: it reads OCR windows of Spanish parish burial registers and prints one TSV row per trio it can see, in the index format of `gwt-fsindex` (`given`, `surname`, `father`, `mother`, `date_iso`, `type`, `place`, `ref`) plus `spouse`, `patron` (the pattern that fired) and `en_gramps` when a GEDCOM is given to cross against.

```bash
gwt-trios --json-in hits.json [--gedcom tree.ged] [--lugar Santomera]
gwt-trios --win window1.txt [window2.txt ...] [--ark ARK] [--lugar Santomera]
```

`--json-in` reads a list of `{"ark", "date", "type", "win"}` objects, the shape a trimmed full-text answer takes. `--win` reads plain text windows instead; pass `--ark` to stamp them.

Patterns recognised, over accent- and case-folded text: the act body `...al cadaver de X, hijo/a de F y M, que falle...`, index lines `Parvulo/a N de F y M`, `X consorte de Y` and `X viudo/a de Y`. Index labels (`Adta`, `Avto`, `Numero`, `D`/`Da`, month names) glued to a name are dropped. A year found in the window dates the row (`YYYY`, or `YYYY-MM` with a month name); with no year the register's own date range is kept.

With `--gedcom`, each row is marked `EN-GRAMPS` when the person's normalised name is already in the tree, `NUEVO` when it is not; without a GEDCOM the column reads `?`. Exit 0 when at least one trio prints, 1 when none does, 2 when there is nothing to read.

Every row is a lead, never evidence: the image rules over the OCR, and a row says nothing until someone reads the act. Offline: it reads the given files and nothing else, and writes nothing.

```
given	surname	father	mother	spouse	date_iso	type	place	ref	patron	en_gramps
Juliana	Exemple Soler	Pablo	Martina		1901-1913	burial	Villaejemplo	https://www.familysearch.org/ark:/61903/3:1:XXXX-XXX	cadaver-hijo-de	NUEVO
```
