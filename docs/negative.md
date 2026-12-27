---
title: "Is a not-found search result reliable? gwt-negative"
description: "Judge each search that found nothing as firm or partial, from the images read, the method and the spellings tried, and see what is still missing."
---

# gwt-negative

"Not found" is a result only as firm as the search behind it. `gwt-negative` reads a TSV with one row per search that found nothing and says whether the negative is `firme` or `PARCIAL`, and what is missing. Offline and read-only; it touches no tree and no site.

Standard library only. Run it as `gwt-negative` once installed, or `python3 kinship/gwt_negative.py`.

```sh
gwt-negative --negatives negatives.tsv [--json]
```

## What it takes

A TSV with a header and the columns `registro`, `rango` (images or pages searched), `metodo` (for example OCR with a regex on name and surname, or reading the acts), `variantes` (the surname variants searched), `actos_leidos` (`si` or `no`), `sin_error` (how many images or pages were read without error), `fecha` (when the search was made), `no_cubierto` (what the search did not cover; empty means nothing) and `resultado`.

## How it judges

A negative is `firme` only when all of these hold:

- the acts were read (`actos_leidos` is `si`);
- `metodo` is one of a closed list: `lectura manual` or `OCR + lectura manual` (also `manual reading`, `OCR + manual reading`). `OCR` alone is `PARCIAL`; any other text, such as `OCR, lectura pendiente`, is `PARCIAL` with "method is not recognised". Put what else was done in another column or in the result, not in the method;
- `rango` names images or pages with a prefix: `ims 1-90`, `im 57`, `p 12-20`, `pag 3`. A number with no prefix is never guessed: any number left over, as in `ims 1-90; 120-130` or `libro 1, ims 2-90`, makes the row `PARCIAL` with "range has unprefixed numbers". Give every span its own prefix and put the book in the `registro` column, not in `rango`. Several spans are added up (`ims 1-50; ims 60-99`), and spans that overlap are merged first (`ims 1-90; ims 50-100` is 100). `sin_error` must be a number above 0 equal to that count; otherwise the row says `N of M images read without error` or `range cannot be verified`;
- `variantes` and `rango` are real values: `-`, `n/a`, `0`, `no`, `ninguno`, `none` and `?` count as empty;
- `variantes` does not carry the marker `basica`/`basicas`/`basic`: a first pass with `gwt-fulltext url --variants-basic` skips the article spellings, so its negative is always `PARCIAL`. When a pass was basic the marker is mandatory: the cell must carry it, for example `basicas: rosa, larosa` — without it the row can read firme and the protection is gone;
- `fecha` is a calendar date in `YYYY-MM-DD` format, with hyphens. Compact dates and ISO week dates give `PARCIAL`;
- `resultado` is a not-found value (`not found`, `no aparece`, `no consta`, `no encontrado`, `sin hallazgo`, `nothing found`); a result that says something was found is never firme;
- `no_cubierto` is empty or a placeholder such as `ninguno`.

Otherwise the row is `PARCIAL`, followed by one line for each thing that is missing. A partial negative is a lead to go on, not a closed book. Exit 0 when it printed, 2 on a file it cannot read.

## Match the planned and read spans

For a new search, add the optional `rango_leido` column. It records the actual
images or pages read without error, not the pages opened, downloaded or listed
in the catalogue. Use `--require-read-range` to require it for every row:

```sh
gwt-negative --negatives negatives.tsv --require-read-range
```

In this mode, both `rango` and `rango_leido` must list only prefixed spans,
separated by commas or semicolons, using one numbering unit. The unions must
match exactly. For instance `ims 1-3; im 4` matches `ims 1-4`, but `ims 21-24`
and `pags 1-4` do not, even though each counts four. A missing, blank or
unverifiable read span is `PARCIAL` in strict mode; an explicitly blank cell
in an otherwise valid row is also `PARCIAL` without the switch. Malformed
rows (e.g. an omitted cell or duplicate header) exit 2 without results.

A historical table without `rango_leido` still uses the original count-only
check unless the switch is given. A matching span is a consistency check on
what the row asserts, not independent evidence of access or reading. Keep
separate rows for the same page numbers in different books or viewer editions.
