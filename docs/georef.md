---
title: "Match tree places to a shared parish register: gwt-georef"
description: "List the places in a tree that have no coordinates and propose them from a shared CSV of parishes, marked as exact, approximate or ambiguous."
---

# gwt-georef

The map only shows the places that carry coordinates. `gwt-georef` lists the places of the tree that have none and proposes coordinates for them from a shared parish register: several agents catalogue where each parish and village sits, they share one CSV, and this matches the places of the tree against it by name, without case or accents.

A `propuesta` row gives the coordinates, quality (`exacta` or `aproximada`) and source from the register. If several matching rows give the same coordinates and one says `aproximada`, the proposal is `aproximada`. If the matching rows give different coordinates, the result is `ambiguo` with no coordinates. A name with no row is `sin-pista`.

The tool reads a [`gwt-check` dump](check.md) offline. It writes nothing and never changes the tree. Review each `propuesta` before loading it. Keep approximate coordinates marked as approximate.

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

`calidad` is `exacta` or `aproximada`; `provincia`, `koha` and `nota` may be empty. `--registro` defaults to `$GWT_GEOREF` or `./georef.csv`; a register that does not exist yet is an empty one. A register row whose coordinates do not parse, or fall out of range, is skipped with a count on stderr. A place matches a row on the parish name or on the village name.

If the tree records a `Province`, the tool matches its name against `provincia`, ignoring case and accents. It follows `placeref_list` through intermediate places such as districts. The result is `ambiguo` if the tree names conflicting provinces or no matching row lists the recorded province. Without a recorded province, the tool uses the parish or village name alone.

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

The report omits places with both coordinates, including a numeric zero at the equator or prime meridian. An unreadable register exits 2. Exit 0 when a row is printed, 1 when none, 2 on bad input. Standard library only.
