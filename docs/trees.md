# gwt-trees: plan per-person searches on the big shared trees, offline

Someone else may already have your person: another Geneanet tree, a WikiTree profile, a MyHeritage tree, the FamilySearch family tree. `gwt-trees` prepares those searches, one JSON line per person, site and surname variant. It never opens a site: a person, or an agent a person directs at a person's pace, opens each address or types each query, and the pages it saves come back to the toolkit (`gwt-geneanet compare`, `gwt-mh`, ...).

```
gwt-trees plan --dump tree.json --persons I1,I2 [--sites geneanet,wikitree,myheritage,familysearch] [--max-variants N] [--include-possibly-living]
```

`plan` reads a `gwt-check` dump (or a `gwt-apply --save-snapshot` file) and prints the rows on standard output. `--persons` takes the tree ids (a comma list); an id that is not in the dump exits 2. `--sites` limits the sites (an unknown name exits 2); by default all four are planned. `--max-variants` caps the spellings per surname (default 40; less than 1 exits 2). Each row carries:

- `person`, `name`, `birth_year` (null when the tree has none), `place` (the birth place, left out when the tree has none) and `death_known`: false when the tree has no death for the person.
- `site`, `surname` and `variant`: the surname word the row searches (as the tree writes it) and the spelling of it. A compound surname is searched surname by surname: `Tevar Asensio` plans `Tevar` and `Asensio`, never only the last one; a particle (`de`, `la`, `y`, ...) or a one-letter word is never searched. The spellings are the ones of [gwt-geneanet variants](geneanet.md), the surname itself first.

Who is never planned:

- A person marked private in the tree. A dump row with no `private` key at all also counts as private: in doubt, the row is skipped.
- A possibly living person: no death of their own in the tree, and no birth year or a birth less than 110 years ago (the value of `LIVING_YEARS` in `gwt_core.rules`; this tool keeps its own copy of the constant). They are skipped and counted on the error output; `--include-possibly-living` plans them anyway, and every row still says `death_known`: false.
- A person with no surname (there is nothing to search), counted on the error output.

What a row carries for the search depends on the site:

- **wikitree**: `url`, the public `searchPerson` API call (`FirstName`, `LastName` the variant, `DateOfBirth` only when the tree knows a birth year), the same call `wikitree/wikitree.py` makes. No account.
- **myheritage**: `url`, the site's own search form filled in, in the shape observed on the site in 2026 (see [gwt-mh](myheritage.md)). Open it in the person's signed-in session.
- **geneanet**: `query` (given name, the variant, the place when the tree has one) and a `note`, no address: open the individuals search in a signed-in Geneanet session with those fields and save each results page under the variant name, so [gwt-geneanet compare](geneanet.md) can read the pages.
- **familysearch**: `query` and a `note`, no address. The family tree is searched by hand: its robots.txt keeps `/tree/` away from robots (see [External endpoints tried](endpoints.md)), so the search runs in the signed-in tree search, at a person's pace. For the records side of the same person, `gwt-read familysearch search --person` already keeps the crossing (see [gwt-read](read.md)).

The dump holds real people: keep it, and the rows, outside the repository.
