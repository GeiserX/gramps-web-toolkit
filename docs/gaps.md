---
title: "Count missing ancestors by generation: gwt-gaps"
description: "See how complete a pedigree is: the possible positions, the ones present, the percentage and how many lines stop, counted for each generation."
---

# gwt-gaps

`gwt-gaps DUMP ROOT_ID [--max-gen N]` reads a local `gwt-check` JSON dump, plain or gzip. It writes one JSON object per observed generation, including the root at generation zero. It does not contact or write to Gramps. The default limit is 12 generations beyond the root; the accepted range is 0 to 16.

Each row has the generation (`gen`), the theoretical number of positions (`teoricos`), the number present in the dump (`identificados`), the percentage present (`pct`), and the count of positions with no parent loaded (`extremos`). It uses the first parent family listed for each person, stops on cycles and counts a repeated ancestor once per path. A missing position is a gap in this dump, not proof that a parent is unknown. An invalid or ambiguous root returns exit 2 without repeating the input identifier.

This map is not a queue of people. It prints no names or identifiers and does not read or report dates, private flags, notes or citations. The numbers still describe the pedigree structure of the supplied dump. Keep reports derived from private dumps within their original audience.
