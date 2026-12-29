---
title: "Search an exported index by both parents: gwt-fsindex"
description: "Find a couple's children in an exported index, see the gaps where a child may be missing, and turn baptism OCR text into rows you can search."
---

# gwt-fsindex: query an exported index by the parents

An index export (the open FamilySearch indexes, a parish index, a CSV passed round as TSV) lists one act per row with the child and both parents. Searched by the parents it answers two things at once: which children of the couple are already indexed, and where a child is probably missing, because siblings on a baptism index tend to arrive every one to three years.

```bash
gwt-fsindex INDEX.tsv --padre "Tibo Arnal" --madre "Rosa Miral" [--hueco-meses 36] [--variantes variantes.json] [--json]
```

Save the index as UTF-8, with or without a byte order mark. Both LF and CRLF end a row. The reader replaces a lone carriage return inside a field with a space, so later fields stay in their columns.

The index TSV has a header and the columns `given`, `surname`, `father`, `mother`, `date_iso` (`YYYY` or `YYYY-MM-DD`), `type`, `place`, `ref`; only `given`, `father`, `mother` and `date_iso` are required. Names match without case or accents, on the first given name and the first surname (a father recorded with a second surname still matches "given first-surname"). For an unmarked name of three or more words (no comma or slashes marking the surnames), every word after the first is tried as a possible surname, so `"Juan Pedro"` matches `"Juan Pedro Pérez Cano"` even when `Pedro` is a given name and can produce extra leads. A hit is a lead to verify against the act, never a match.

`--variantes variantes.json` reads a local JSON object of surname to spellings, the same format as `gwt-fulltext variants --table` and `gwt-fetch variants --file`: `{"Binol": ["Binol", "Vinol", "Bonol", "Vonol"]}`. A parent then also matches when the index spells the first surname as a listed variant (the table key ignores case and accents). The first given name must still match, and both parents must match. Only the parent's surname you ask for is widened, so a surname missing from the table matches exactly as before. A table that is not an object of lists of strings, or that cannot be read, exits 2. Keep your table outside the repository.

The children found print ordered by date (a year-only date counts as June). Missing and invalid dates stay visible and do not contribute to gap calculations. Two siblings more than `--hueco-meses` apart (default 36) leave a gap worth a search, printed as `hueco: posible hijo no indexado`; a gap of exactly the limit is not a lead. Dates less than nine months apart trigger `revisar fechas` for review, including possible twins; exactly nine months is fine. `--hueco-meses` under 9 is refused: it would hide real gaps. `--json` prints the children and the warnings as JSON. Exit 0 with children found, 1 when the couple has none in the index, 2 on input it cannot use (a missing file, a missing column, a header without rows). Offline: it reads the file and nothing else, and writes nothing.

```
1730-03-02	Pere Arnal Miral	bautismo	Villarreal Inventada	r1
1732-01-15	Marta Arnal Miral	bautismo	Villarreal Inventada	r2
1732-06-20	Joana Arnal Miral	bautismo	Villarreal Inventada	r3
1737-11-05	Tibo Arnal Miral	bautismo	Villarreal Inventada	r4
revisar fechas: 5 meses entre 1732-01-15 y 1732-06-20
hueco 1732-06-20..1737-11-05 (65 meses): posible hijo no indexado
```

## Turn OCR text into the index: `--transcribir`

The free-text transcription FamilySearch shows for an image (one text per image, acts mixed, words split, "mil ochocientos" misread) can become the TSV above, so that `gwt-fsindex` can then search it by the parents.

```bash
gwt-fsindex --transcribir TEXTO.txt [--ark ARK] [--lugar PLACE] > index.tsv
```

`TEXTO.txt` holds the OCR text. An act starts at each capital `En la Iglesia`; text before the first one is ignored. A line `--- trozo N ---` (or `--- imagen N ---`) before the acts of an image numbers them, and with `--ark` the `ref` is `ARK?i=N-1`, because the number in the text and the viewer's index differ by one. `--lugar` writes the place you know the register belongs to; the tool does not guess it from the header.

One row per act, with the index columns plus `pat_grandparents`, `mat_grandparents`, `confidence` and `ocr_snippet` (the first 80 characters, to find the act again on the image). For a baptism it reads the child's name after "por nombre", the parents after "hijo/a legítimo/a de X y Y", and the grandparents after "abuelos paternos ... maternos ...". `surname` is the last word of the father and of the mother, a convention to check, not a reading. The date in words ("veinte y seis Enero de mil ochocientos ochenta y cuatro", "diez y ocho de febrero ... mil novecientos ocho") becomes `YYYY-MM-DD`; if the day or the month is unreadable or invalid, only the year is written, and if the year is unreadable the date stays empty. A marriage (the banns) or a death is typed but never complete.

`confidence` is `completa` only for a baptism with child, father, mother and a full date; everything else is `parcial`. Every row is a lead to check on the image, never a fact. An empty field means the text did not give it; nothing is filled in. Exit 0 with rows written, 1 when no act is found, 2 on an unreadable file or on `--transcribir` given together with `INDEX`, `--padre` or `--madre`. Offline: it reads the text file and writes only to stdout.
