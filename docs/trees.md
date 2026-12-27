---
title: "Search other family trees for a person: gwt-trees"
description: "Plan searches on Geneanet, WikiTree, MyHeritage and FamilySearch for each surname spelling, then judge the saved results. It never opens a site."
---

# gwt-trees: plan per-person searches on the big shared trees, and judge the results, offline

Someone else may already have your person: another Geneanet tree, a WikiTree profile, a MyHeritage tree, the FamilySearch family tree. `gwt-trees` prepares those searches, one JSON line per person, site and surname variant. It never opens a site: a person, or an agent a person directs at a person's pace, opens each address or types each query, and the pages it saves come back to the toolkit (`gwt-geneanet compare`, `gwt-mh`, ...).

```
gwt-trees plan --dump tree.json --persons I1,I2 [--sites geneanet,wikitree,myheritage,familysearch] [--max-variants N] [--include-possibly-living]
```

`plan` reads a `gwt-check` dump (or a `gwt-apply --save-snapshot` file) and prints the rows on standard output. `--persons` takes the tree ids (a comma list); an id that is not in the dump exits 2. `--sites` limits the sites (an unknown name exits 2); by default all four are planned. `--max-variants` caps the spellings per surname (default 40; less than 1 exits 2). Each row carries:

- `person`, `name`, `given` (the given name as the tree writes it), `surnames` (the real surname words of the tree, the same list the searches use, no particle and no one-letter word), `birth_year` (null when the tree has none), `place` (the birth place, left out when the tree has none) and `death_known`: false when the tree has no death for the person.
- `site`, `surname` and `variant`: the surname word the row searches (as the tree writes it) and the spelling of it. A compound surname is searched surname by surname: `Binol Gadro` plans `Binol` and `Gadro`, never only the last one; a particle (`de`, `la`, `y`, ...) or a one-letter word is never searched. The spellings are the ones of [gwt-geneanet variants](geneanet.md), the surname itself first.

Who the planner skips by default

- A person with a private record, primary name, surname entry, birth, death, burial or cremation is always skipped, even with the living override. A dump row with no `private` key at all also counts as private: in doubt, the row is skipped.
- A possibly living person: no death, burial or cremation of their own, and no birth year or a birth at most 110 years ago. A dated death counts as recorded even when open-ended (`after 1900`). The planner uses the shared `LIVING_YEARS` cutoff and primary event roles. It uses the latest year of a birth range and treats open-ended or unreadable dates as undated. They are skipped and counted on the error output; `--include-possibly-living` plans them anyway, and every row still says `death_known`: false.
- A person with no surname (there is nothing to search), counted on the error output.

What a row carries for the search depends on the site:

- **wikitree**: `url`, the public `searchPerson` API call (`FirstName`, `LastName` the variant, `BirthDate` only when the tree knows a birth year), the same call `wikitree/wikitree.py` makes. No account. That module returns only profiles WikiTree marks as not living. `get_person` always asks for `IsLiving`, and it removes every relative under `Parents`, `Children`, `Spouses` and `Siblings` that is not marked as not living. A relatives value that is neither a list nor an object raises an error.
- **myheritage**: `url`, the site's own search form filled in, in the shape observed on the site in 2026 (see [gwt-mh](myheritage.md)). Open it in the person's signed-in session.
- **geneanet**: `query` (given name, the variant, the place when the tree has one) and a `note`, no address: open the individuals search in a signed-in Geneanet session with those fields and save each results page under the variant name, so [gwt-geneanet compare](geneanet.md) can read the pages.
- **familysearch** supplies a query for a manual search. For records you have already saved, [gwt-read](read.md) groups candidates with `gwt-read saved search --input SEARCH.json --out results/`.

The dump holds real people: keep it, and the rows, outside the repository.

## verdict

```
gwt-trees verdict --plan plan.jsonl [--hits hits.jsonl] [--wikitree I1-brin.json ...]
```

Once the searches are done, `verdict` judges what they found, one JSON line per person of the plan, in plan order: `consta` (another tree has the person), `dudoso` (only possible matches, to review by hand) or `nuevo` (no hit given for the person matched). The counts go to the error output.

The hits come in two shapes:

- `--hits`: a JSONL file with one hit per line: `person`, `site` and `name`, and optionally `birth_year`, `place` and `url`. A line without `person` or `name` exits 2. A living profile marked with `IsLiving` is dropped here too. A hit for a person that is not in the plan exits 2 (a typo, most likely). A `birth_year` given as a JSON number is kept as is, even below 1000; in text, the first four digits are the year.
- `--wikitree`: saved `searchPerson` responses, each file named `<person>-<variant>.json` so the hit knows who was searched (a name that does not split that way exits 2, and so does a file that is not a saved response). Every match becomes a hit (`FirstName` + `LastNameAtBirth`, the year of `BirthDate`, `BirthLocation`, the profile address); a match marked `IsLiving` (`1`, `true`, `True` or `"1"`, the values the API uses; a `0`, a `"0"` or a missing key is not living) is dropped before any matching, never judged.

With neither `--hits` nor `--wikitree` the command exits 2: an empty answer would say nobody searched, not that nobody has the person. `nuevo` is not proof that a search ran. An empty `--hits` file gives `nuevo` for every person of the plan, and a file with hits for some people gives `nuevo` for all the others. Keep your own record of which people and sites were searched, and check it before you record a negative result.

For the other sites the pages saved by hand are read by a person or an agent and written into the `--hits` file; the same reader judges Geneanet pages with [gwt-geneanet compare](geneanet.md) first when the rows help.

How a hit is judged against the plan row of its person (the plan must be one of this version: a plan without the `given` / `surnames` fields exits 2, because the real surnames of the tree cannot be derived from the name string; print it again):

- **same**: the name is strong: the hit has at least two comparable words and carries the given name (its first word) and one of the real surnames the plan row carries from the tree, accents and case aside. Each is matched by its own word of the hit: one word never counts as both the given name and the surname. A particle (`de`, `la`, `y`, ...) and a one-letter word count for nothing on either side, and a second given name never counts as a surname. The birth years differ by at most 2, and the places do not contradict (when both have one, one holds the other).
- **doubtful**: the name is strong but the year is missing or off by more, or the places contradict; or the name is weak: it shares some comparable word with the person but falls short of strong (a surname alone, a given name alone, a given name with a surname that is not the person's). A weak name never rises to same, whatever the year says.
- anything else, a name with no comparable word in common, is a different person and counts for nothing: a shared `de la` is no match.

A person with one same hit is `consta` (the `same` list carries its addresses); with only doubtful hits, `dudoso` (the `doubtful` list carries them); with none, `nuevo`.
