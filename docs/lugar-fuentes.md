---
title: "Find places written in notes and citations: gwt-lugar-fuentes"
description: "For ancestors with no birthplace, list the places that the citations and notes of their relatives already name but the tree has not loaded."
---

# gwt-lugar-fuentes

[`gwt-lugar`](lugar.md) guesses the birthplace of an ancestor from the places of the relatives. It has little to work with when those relatives have no place loaded either. `gwt-lugar-fuentes` finds places the tree already writes down but has not loaded: for each direct ancestor of the root with no place of birth, baptism or christening, it looks at the children, spouses and brothers and sisters whose own birth, baptism or christening has no place but has a citation or a note that writes one, and at the ancestor's own birth sources. Load those places first and `gwt-lugar` has support.

Offline and read-only, from a [`gwt-check` dump](check.md): it reads no server and writes nothing. Standard library only.

```sh
gwt-lugar-fuentes --dump dump.json.gz --root I0001 [--max-gen 30] [--json]
```

## What it prints

A TSV with the header `person gen pariente relacion lugar via conocido indicio tipo_frase`:

| column | meaning |
|---|---|
| person | the ancestor with no place |
| gen | generation from the root (1 is a parent) |
| pariente | the relative whose birth event carries the text (the ancestor himself when `relacion` is `propio`) |
| relacion | `propio`, `hijo`, `conyuge` or `hermano` |
| lugar | the place written in the text |
| via | `cita` (the page of a citation) or `nota` (a note) |
| conocido | `si` when the tree already has a place with that name, `no` when it must be created |
| indicio | always `indicio` |
| tipo_frase | how the place is written: `natural` (natural de, nacido en, oriundo de), `bautizado`, `vecino`, `mencion` (a known place named without a birth phrase) or `boda` (from the text of a marriage event: read the phrase to see what the place means; it may be the place of the wedding or where the couple lived, and it is not a birthplace) |

A place is read from the text in two ways: the words after "natural de", "nacido en", "bautizado en", "vecino de" or "oriundo de", and any place the tree already holds that the text names as a whole word. Both are patterns, not a reading: the same place may be a residence, not a birthplace. An opening or closing quotation mark before or after the place is read but not kept, and text after a comma inside the place is not read. A person must read the source before loading anything. The `tipo_frase` column helps pick the book: a `boda` row points to a marriage book or a residence, a `natural` or `bautizado` row to a birth book.

The marriage events of the families of those relatives, and of the ancestor himself, are read the same way: the citation of the wedding of a child often writes the place.

A `propio` row is the text of the ancestor's own birth, baptism, christening or marriage sources (a marriage row has `tipo_frase` `boda`): it keeps the hint when no relative writes the place, and it is never a support for `gwt-lugar`.

Relatives who already have a place are not listed. People who may be alive are never listed as a relative. As an ancestor they are never listed either, with one exception: the deep ancestors with no events below. Exit 0 when a row is printed, 1 when none, 2 on bad input.

## Ancestors with no events at all

A person with no events is normally treated as possibly alive and left out, because a redacted person may be anyone. The only exception is an ancestor with no events, never one marked private, who sits six or more generations from the root. The tool takes that depth as a sign of death and lists the ancestor like any other with no place, when a relative's text writes a place. The depth is not a proof: `Tree.living()` alone would still hold this person as possibly alive. Everyone else with no events stays held back, however old the dates around them look: a year found along the family can belong to an ancestor of someone living, so a date never unholds anyone.
