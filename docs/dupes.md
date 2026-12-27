---
title: "Find duplicate people in a Gramps Web tree: gwt-dupes"
description: "List pairs of people who may be one person entered twice, matched by name, birth year and a shared spouse, child or parent. It never merges."
---

# gwt-dupes: candidate duplicate people

Offline and read-only. It reads a `gwt-check` dump and lists pairs of people who may be one person entered twice. It never merges or edits anything, prints no names, and skips people who may be alive. Each row has the two person ids, their birth or baptism years (empty when missing) and the link types that matched, comma separated.

```
gwt-dupes --dump dump.json.gz              # TSV: id_a, id_b, year_a, year_b, links
gwt-dupes --dump dump.json.gz --years 5 --json
```

A pair needs the same first given name and the same first surname (case, accents and the particles de, del, la, las, los, y, e ignored), birth or baptism years at most `--years` apart (default 3), no shared parent family, and at least one link: `spouse` (same spouse id, or spouses with the same name), `child` (same child id, or children with the same name born at most one year apart) or `parents` (same father or mother id in two different parent families). When a year is missing the pair needs two links.

Exit 0 when a pair is listed, 1 when none, 2 on bad input. A pair is a place to look: a father and son, or two cousins, can share a name. Check the acts before anyone merges.
