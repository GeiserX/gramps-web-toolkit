---
title: "Match tree places to a shared parish register: gwt-georef"
description: "List the places in a tree that have no coordinates and propose them from a shared CSV of parishes, marked as exact, approximate or ambiguous."
---

# gwt-georef

The map only shows the places that carry coordinates. `gwt-georef` lists the places of the tree that have none and proposes coordinates for them from a shared parish register: several agents catalogue where each parish and village sits, they share one CSV, and this matches the places of the tree against it by name, without case or accents.

It never invents a coordinate. A `propuesta` row only carries the latitude and longitude the register writes, with the quality the register gives them (`exacta` or `aproximada`) and the source. When several rows give the same coordinates and one says `aproximada`, the proposal is `aproximada`: an approximate coordinate never comes out as an exact one. A name that matches rows with different coordinates is `ambiguo` and gets none; a name with no row is `sin-pista`. Offline and read-only, from a [`gwt-check` dump](check.md): it writes nothing and never changes the tree. A person reviews every `propuesta` before anything is loaded, and an approximate coordinate is never loaded as an exact one.

```sh
gwt-georef --dump dump.json.gz [--registro georef.csv] [--json]
```

## The register

A CSV with a header, shared by hand between the agents that catalogue parishes:

```
pueblo,provincia,parroquia,lat,lon,calidad,koha,nota
Quarvan,Vexa,Santa Quarvan,38.10001,-1.10001,exacta,,tejado
Ostrel,Vexa,Zorvel,38.10002,-1.10002,aproximada,koha:999999,centro
```

`calidad` is `exacta` or `aproximada`; `provincia`, `koha` and `nota` may be empty. `--registro` defaults to `$GWT_GEOREF` or `./georef.csv`; a register that does not exist yet is an empty one. A register row whose coordinates do not parse, or fall out of range, is skipped with a count on stderr. A place matches a row on the parish name or on the village name. If Gramps gives a single explicitly typed `Province` in its hierarchy, only register rows for that exact province (ignoring case and accents) can propose a point. Different, blank or multiple provinces that prevent a match are reported as `ambiguo`, with no coordinates. With no province supplied by the tree, the ordinary name and ambiguity rules still apply.

## What it prints

A TSV with the header `lugar handle lat lon calidad fuente estado`:

| column | meaning |
|---|---|
| lugar | the name of the place, as the tree writes it |
| handle | the handle of the place in the dump |
| lat, lon | the coordinates the register writes (empty for `ambiguo` and `sin-pista`) |
| calidad | `exacta` or `aproximada`, as the register says |
| fuente | the koha of the row, or its pueblo when the koha is empty; for `ambiguo`, the villages in play as `pueblo (provincia)` |
| estado | `propuesta`, `ambiguo` or `sin-pista` |

Places that already carry coordinates are not listed. Exit 0 when a row is printed, 1 when none, 2 on bad input. Standard library only.
