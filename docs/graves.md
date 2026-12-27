---
title: "Turn Find a Grave pages into a table: gwt-graves"
description: "Read saved Find a Grave and BillionGraves pages into one table, match a name with its spellings, and list graves with missing or repeated data."
---

# gwt-graves: gravestone pages as a table, offline

`gwt-graves` reads gravestone pages an agent already saved from its own session - Find a Grave memorials and BillionGraves grave pages - and turns each one into a row of a table. Every other command reads that table. Nothing here touches the network: save the page first, then parse it. The pages hold real people: keep them and the table outside the repository.

```
gwt-graves parse pagina1.html pagina2.html ... > tumbas.csv
gwt-graves cemetery tumbas.csv
gwt-graves match tumbas.csv --name "Ana Zorvalo" [--table FILE]
gwt-graves gaps tumbas.csv [--cemetery NAME]
gwt-graves export tumbas.csv --evento Death > candidatos.csv
```

## `parse`: one row per saved page

`parse` tells the site by the page itself and reads:

- **Find a Grave**: the name of the memorial (badges such as the veteran mark are not part of it), the birth and death dates, the cemetery and its place (city, county, state, country), and the memorial number of the canonical address.
- **BillionGraves**: the JSON-LD block of the page (the name, `birthDate` and `deathDate` such as `1920-8-4`, the cemetery of `deathPlace`, the place after `buried at ... in` in the image caption, the grave number of the address). A page without the block falls back to the visible text (`Born:` / `Died:` and the cemetery heading).

A date is an ISO day (`1851-01-18`) when the stone gives day, month and year, else the four-digit year, else empty. Month names parse in English and Spanish (`18 Jan 1815`, `18 ene 1815`). A note such as `(aged 53)` is dropped. A day that is not real (`31 Feb 1815`) keeps only the year. The table columns are `nombre, nac, def, cementerio, lugar, fuente, ref`.

A page with no memorial or grave number (no canonical address to read it from) is kept, but its `ref` is empty, so the row cannot be traced back to its page: the error output names the file and the closing line counts them (`3 graves, 1 without a ref`). Save such a page again with its address before relying on the row. A page of neither site, and a page with no name, are skipped and counted on the error output. When not one page parses, the command exits 2 and prints nothing.

## `cemetery`: coverage per cemetery

How many graves of each cemetery (and place) the table holds, with the count of rows missing the birth or the death date. A grave with no cemetery groups under `(sin cementerio)`.

## `match`: the graves of a person

`--name` matches the words of the name in any order, accents and case ignored. A row comes out `mismo` when the words are exactly the same, `parcial` when one name holds the other with at least two words in common; one shared word alone matches nothing. `--table` adds the spellings of a JSON file of `name: [spellings]`, the same shape `gwt-fulltext variants` uses. The error output counts the hits.

## `gaps`: what a sweep of one cemetery still owes

Rows missing the birth date (`sin_nacimiento`) or the death date (`sin_fallecimiento`), and stones that look duplicated (`duplicada`): the same name words and the same death year from two sources, usually one person photographed twice. A duplicate needs both a name and a death year. `--cemetery` narrows the run to one cemetery (accents and case ignored).

## `export`: candidates for `nuevo`

`export --evento Death` (or `Birth`) writes a candidates CSV (`persona, evento, anio, fecha, lugar, evento_id`) that [gwt-fulltext nuevo](fulltext.md) crosses with the ya-constan file, so a gravestone sweep answers "does the tree already hold this person?" in one step. `fecha` is set only when the stone gives the full day. A grave with no name or no year for the chosen event is skipped and counted; when none is usable, the command exits 2. The event must be `Birth` or `Death`; a stone says nothing about a marriage.
