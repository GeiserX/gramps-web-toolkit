---
title: "Find and rank the gaps in a family tree: gwt-leads"
description: "List branch ends, missing births and deaths, and facts with no source from a tree dump, ranked and ready to use as search tasks for the queue."
---

# gwt-leads

[gwt-queue](queue.md) holds what to search next. Somebody has to decide what that is. In the pipeline the judge did it by reading weak-points tables and branch depth by hand, every round. `gwt-leads` reads a tree dump offline and lists the gaps, ranked, ready to seed the queue. It never touches the tree.

Standard library only. Run it as `leads/gwt-leads DUMP` where `DUMP` is either of two files, gzipped or not (gzip is told by its first bytes, not by a `.gz` name):

- the file `gwt-check dump` writes: `{tree, dumped_at, objects: {people, families, events, places}}`;
- a snapshot `gwt-apply` saves, the one [Getting started](getting-started.md) tells you to keep: `{format: "gwt-apply-snapshot/1", tree, taken, objects: {Person, Family, Event, Place, ...}}`.

The same tree gives the same leads from either file. A file in any other shape, a dump with no people, or a record with no handle exits `2` with a message naming both formats instead of printing an empty list.

`gwt-check dump` pages the whole tree. Do not take a dump while that tree's writer is applying a change list.

## What it finds

| kind | the gap |
|---|---|
| `branch-end` | a person with no birth parents recorded: where a line stops |
| `missing-vital` | no birth or baptism; no death or burial for someone born in `--living-after` or earlier; a birth or death (or its stand-in) with no date or no place; a family with children and no marriage event |
| `uncited` | a birth or death (or its stand-in) with no citation: a fact nobody can check |
| `unsupported-link` | a birth link whose cited records name neither parent, or only one of the two. `--links FILE` turns it on: the JSON `gwt-check links --json` wrote from the same dump. A report that does not fit the dump (an unknown level, or a child not in that family) stops with exit 2. Left out: a link that carries its own citation (`the link itself is cited`), a family with one parent whose record names that parent, adoptive, step or foster links, and a child with no cited birth or baptism (`uncited` and `missing-vital` list that). The task carries the report's flags. It is a gap in the record text, not a sign the link is wrong, and it is only as good as the name matching of `gwt-check links` |

`--kinds` picks a subset. Only a person's own events count, the same way `gwt-check` and `gwt-apply` read them:

- An event ref counts only with role Primary. A godparent's ref to a child's baptism is not the godparent's baptism.
- The birth is the event `birth_ref_index` points at, else the first Birth, else Baptism, else Christening. The death is the event `death_ref_index` points at, else Death, else Burial, else Cremation. The gap text names the type it used: `baptism has no place`.
- Parents are the parents of a family the person is a Birth child of. An adoptive, step or foster family does not continue the line.

A date counts as present when it has a structured year. A date with only text ("before the war") is reported as `date text without an interpretable year`, with the text, never as a missing date. A homonym or an unverified source is not a gap: the tool only reports what is missing from the tree, never what the tree should say.

## Who is held back

The ids of the people held back go to stderr in one line: all of them up to 20, then the count. `--held-out PATH` writes every id and its reason (`private` or `living`), one per line and tab-separated, so a long list never floods the terminal. Names are never written.

Every output format leaves out:

- anyone marked private in Gramps, and
- anyone who may be living: no Death, Burial or Cremation event (with or without a date), and no date that proves a birth in `--living-after` or earlier. The default is this year minus 100.

A birth is proven old by any of these, each one ending in `--living-after` or earlier:

- the person's own birth, baptism or christening year, any of them;
- the person's death year;
- the marriage of a family the person heads. Other family events, such as a divorce, do not count;
- any of those for anyone descending from the person, through any parent family. A grandchild baptised in 1890 proves every ancestor above was born before 1890, so a dated person anywhere below keeps the whole direct line above them on the list.

For this test a date counts by its latest possible year: the end of a range or span, the year plus 10 for an "about" or estimated date, and no year at all for "after" or "from", which have no upper bound. A date with only text proves nothing.

Their Gramps ids, never their names, go to stderr in one line, after how many are marked private and how many may be living. `--include-living` turns the hold off; use it only for a private review on your own machine, never for a list that feeds searches on outside sites. Private events never feed the facts, and their year and date text stay out of the gap text too.

A death is asked (`no death or burial event`) of everyone proven old who has none.

## Priority

With `--root I0001` (a Gramps id), the root's ancestors rank first: 100 minus one per generation, never below 40. Everyone else is 10. That puts the tips of the direct lines ahead of collateral branches, the same order the pipeline's sweep waves use. Without `--root` every gap is 10. Priority belongs to the person, so all of one person's gaps share it.

## Output

- `--format tsv` (default): `priority`, person id, label, kind, what. Tabs and newlines inside a value become spaces.
- `--format json`: one JSON object per gap, with `gap` (a stable code such as `birth-place` or `branch-end`), `generation`, `weak` and `facts`, plus `where` when `--archives` matched the gap's place (see [Archive hints](#archive-hints)).
- `--format ficha`: a work list for readers, see [Reading sheets](#reading-sheets-format-ficha).
- `--format queue`: one JSON line per task for `gwt-queue add --jsonl`. One task per person and task kind (`search` for branch ends and missing vitals, `verify` for uncited facts and unsupported links), with every gap in the note. `--per-gap` gives one task per gap instead.

`--limit N` keeps the N highest-priority rows; in queue format it counts tasks.

### Reading sheets: `--format ficha`

A TSV with a header, one row per act to read, to hand out to readers. It never touches the tree.

```bash
gwt-leads --root I0001 --archives archives.tsv --format ficha dump.json > fichas.tsv
```

An invented example (columns shown one per line):

```
key           I0007+I0008:marriage:villaejemplo
priority      98
generation    2
gaps          marriage-missing-F0003
persons       I0007+I0008
names         Juan Demo + Ana Prueba
act           marriage
parish        Villaejemplo, Provincia Imaginaria
parish_from   child
window_from   1852
window_to     1862
archive       Invented parish archive of Villaejemplo
match         Villaejemplo
series        DEMO-M1
years         1850-1920
url           https://archives.example.org/parish?place=Villaejemplo&year=1857
source        table
```

- **`act`**: `baptism`, `marriage` or `death` (or burial). A branch end asks for the person's own baptism, the record that names the missing parents. An uncited or incomplete birth or death asks for that record.
- **`window_from`, `window_to`**: years to read, never a date of the tree. The event's own year wins (one year either side; five for "about"). Otherwise the bounds come from the children, the marriage, the birth and the death the tree holds: a marriage is read up to ten years before the first child. Empty when nothing bounds it. Private people and events set no bound.
- **`parish`** is the whole place chain; `match` is the level the archive row matched. `parish_from` says where the place came from: `event` (the act's own), or `marriage`, `child` or `birth` when the act has none and the nearest known place is offered.
- **`source`** is `table` when a row of `--archives` (a file or `builtin:`) fits, else `no-source` with the collection columns empty. With this format a missing archives file, or a row with no `match` or `archive`, is a warning on stderr, not an error.
- **`key`** is persons, act and collection. All the gaps that one act fills share one row (`gaps`), so two runs give the same keys. A marriage row names both spouses, except one who is held back.

`--limit` counts rows before `--books`. The held-back rules below apply.

#### Closing the book: `--books`

`--books FILE` is a TSV sheet of register books: `place`, `cote`, `years` (`YYYY-YYYY`), `records` (`birth`, `marriage`, `death`, comma-separated), and optionally `archive`, `lacunae` (stretches with no pages, comma-separated) and `note`. An invented one:

```
place	cote	years	records	archive	lacunae	note
Saint-Demo	DEMO-1	1700-1750	birth,death	DEMO-AD	1720-1725	
Demo-Registre	DEMO-3	1600-1700	birth			Paroisse de Val-Demo (1602-1610); Paroisse de Mont-Demo (1650-1660)
```

The fichas gain `book_fit`, `cote`, `book_years`, `book_archive`, `book_note`, `next` and `reason`; stderr counts each fit.

- The ficha's parish is a chain of places (`Saint-Demo, Departement Demo, ...`). Its levels are tried in order, the parish first, and the first level that any book of that record names decides.
- A book is a candidate when its `place` is that level, by the whole name (case and accents apart), never by call number or prefix, and its `records` hold the act. `place` may add the town (`Saint-Demo, Ville-Demo`) to tell homonyms apart.
- A range the `note` gives for one parish of a bound register (`Paroisse de Val-Demo (1602-1610)`) replaces the volume's years for that parish.
- `full`: one book holds the whole window, lacunae apart.
- `slice`: no book holds it, so there is one row per stretch that does overlap (at most three, the widest), each with its window cut to it and its own key.
- `none`, with `next` = `next-book`: nothing overlaps, the window has no year, or the parish is empty or says `necesita parroquia`. A book that does not touch the window is never offered.

The window is the first `YYYY-YYYY` of its text; a year alone is a window of that year. When the ficha knows only one end (`window_from` or `window_to`), a book that holds that year is offered with `next` = `next-book` and a `reason` saying the act may be outside it. A missing sheet is a warning and every ficha is `none`. A row whose `years` or `lacunae` are not numeric ranges (`1793-An 10`) is skipped with a warning. A malformed sheet, or one left with no usable row, stops with exit 2.

### Queue tasks

```bash
gwt-check dump tree.json.gz
gwt-leads --root I0001 --source SRC --format queue --limit 200 tree.json.gz > seeds.jsonl \
    && gwt-queue add --jsonl seeds.jsonl --dedupe
gwt-queue report
```

`gwt-queue report --limit N` accepts non-negative integers and defaults to 20 due rows.
Zero leaves the counts visible without listing individual tasks. A negative limit exits with code 2.

Write the seeds to a file and chain with `&&`: piped into another command, a bad dump's exit 2 is lost.

- The **query** is what a lane types into a search: the name, the birth year and the birth place, `Ana Peiró 1850 Villa`.
- The **note** lists the gaps by code, and starts with what the tree already knows: `facts: bp=San_Juan,_Villa by=<1860 dy=1933 | branch-end: no parents recorded`. Keys are `b`, `bap`, `d` or `bur` (birth, baptism, death, burial) plus `y` or `p`. A year is plain only for a regular, exact date. An "about", range or estimated year reads `~1860`, a "before" year `<1860`, an "after" year `>1860`. A place is the place and the one it sits in. Spaces become `_`, and `%`, `|`, `;`, `=` and `_` are percent-encoded, so the note can be split on ` | ` and `=` safely.
- The **dedupe key** is the person, the task kind and `--source`, plus the gap code with `--per-gap`. The name is not part of it, so a corrected name does not make a second task. With `--dedupe`, `gwt-queue` skips a task that is already queued, running or done, and on an open one it takes the new label, query, note and priority, so a re-seed carries the latest gaps. Keep the same mode and `--source` across rounds: grouped and per-gap keys differ, and so do keys with different sources.
- Weak names (no given name or no surname, or a one-word name) are skipped by default in queue output, unless they are the root or one of its ancestors; their ids and the count go to stderr. A thin name makes a poor outside search (a one-word name matches thousands of people), but an ancestor stays on the list. `--keep-weak` queues them anyway; `--skip-weak` is kept as a compatibility alias of the default.

`--source`, `--per-gap`, `--skip-weak` and `--keep-weak` only apply to `--format queue`; with another format they are an error.

## Archive hints

`--archives FILE` tells each gap which archive keeps its record, and whether the year is online there. The file is a TSV with a header row, so it can be edited in a spreadsheet. `examples/archives.tsv` is an invented one:

```
match	archive	series	years	url	access
Villaejemplo	Invented parish archive of Villaejemplo	Sacramental books	1850-1920	https://archives.example.org/parish?place={place}&year={year}	online
Provincia Imaginaria	Invented provincial archive	Civil register	1871-1950	https://archives.example.org/civil?q={place}	browser
Exempleshire	Archives of an invented department	3E	1793-1912	https://archives.example.org/search?commune={place}&year={year}	letter
France	Invented national archive				
```

| column | holds |
|---|---|
| `match` | a place name, at any level: a parish, a town, a province, a country |
| `archive` | the archive's name |
| `series` | the series or call number, or empty |
| `years` | the years that are online, as ranges separated by commas: `1600-1792,1793-1902`. A single year is a range of one. Empty means none |
| `url` | a search address, or empty. `{place}` becomes the name of the event's own place (the deepest level, URL-encoded) and `{year}` the year counted for `online` (empty when there is none). Write a literal brace as `{{` or `}}` |
| `access` | optional: `online` (a lane can search it), `browser` (a person has to open it, behind a login or a captcha), `letter` (only by writing) or `unknown`. An empty cell, or no column, is `unknown` |

The file is read as plain UTF-8 text split on tabs, the way the ledger and the queue read theirs: a quote is an ordinary character, and a byte-order mark and spaces around a cell do not count. A spreadsheet's "UTF-8 tab-separated" export reads as it is; save other encodings as UTF-8 first.

The file must be right, or nothing runs: a file that is not UTF-8, a missing, unknown or repeated column, an empty `match` or `archive`, a row with more cells than the header (fewer is fine: the missing cells at the end read as empty), `years` that are not ranges, an `access` value outside the four, or a placeholder other than `{place}` and `{year}` exits `2` and prints no gaps.

**Which record.** A branch end, a birth gap or an unsupported link asks for the birth record: the birth, or the baptism that dates it, the same event `facts` reads. A death gap asks for the death or burial. A marriage gap, a gap with no event (`birth-missing`, `death-missing`), an event with no place and a private event get no hint.

**Matching.** Every level of the event's place is compared, from the place itself up to the top, not just the two levels in `bp`, so a row for a department or a country matches. Names compare whole, folded the way `gwt-ledger` folds them: case, accents and punctuation do not count, so `SAINT EXEMPLE` matches `Saint-Éxemple`, but `Ville` never matches `Villexemple`. When several rows match, the deepest level wins, then the first row in the file. No matching row is not an error: the gap is listed as before, with no hint. Matching needs a real place hierarchy: a place whose title holds the whole chain (`Villaejemplo, Provincia Imaginaria, España`, as a GEDCOM import leaves it) is one level, and only a row with that whole title matches it.

`{place}` is always the event's own place, whatever level the row matched, so a department row can search for the commune. If your events sit on parishes and a portal searches by town, a town row's `{place}` gets the parish name: leave `{place}` out of that row's `url`.

**`online`** is `true` when the year falls in one of the row's ranges and `false` when it does not. The year is the one `facts` shows for that record: an exact year, or an "about" or estimated one. A "before", "after", range or span year, or none at all, leaves `online` unknown (`null`), never a guess.

**Output.**

- `--format json`: a gap with a match gets `"where": {"archive", "series", "url", "online", "access"}`. A gap with no match has no `where` key.
- `--format queue`: the note gets a `where:` part after `facts:`, escaped the same way, with empty values and an unknown `online` left out: `facts: bp=Villaejemplo,_Provincia_Imaginaria by=1870 | where: access=online archive=Invented_parish_archive_of_Villaejemplo online=true series=Sacramental_books url=https://archives.example.org/parish?place%3DVillaejemplo&year%3D1870 | birth-uncited: birth has no citation`. To use a value, turn `_` back into spaces, then percent-decode it. A task whose gaps sit on two records (a birth and a death) lists both hints, separated by `; `, in gap order.
- `--format tsv` does not change.

Without `--archives` every format prints exactly what it printed before. The hint changes no priority and no dedupe key, and `gwt-leads` never opens the URL: it only writes it down.

## Who could the parents be: `--parent-hints`

A branch end says only "no parents recorded". With `--parent-hints` the row also names up to three families already in the tree whose father has the same first surname as the person, so the person doing the research knows where to look first. A family qualifies when it does not already list the person as a child, its father is not held back as possibly living, and, when both birth years are known, the father is 15 to 65 years older. Families where both years are known come first, then the father whose age is nearest 30 years older, then Gramps id order. A father with no year can qualify, but, as everywhere in `gwt-leads`, a father with no dates at all is held back as possibly living, so he is never named.

Output: `--format json` rows get `"candidates": [{"family", "father", "father_year", "weak"}]` (`father_year` is `null` when unknown), and `what` ends with `; could be a child of F12 (Pedro Test b.1855)`, so the TSV and queue notes carry it too. `weak` is `true` when the age filter could not run (the person or the father has no birth year); the text then says `age not checked`, e.g. `F12 (Pedro Test b.1855, age not checked)`. This is words only: a shared surname proves nothing, and nothing in the tree is changed or linked. Without the flag every format prints what it printed before.

## Readable today first: `--online-first`

With `--archives` (or `builtin:`), a gap whose record year the archive has online gets 3 more priority, never above 100, so what can be read today comes before what needs a trip or a letter. A gap with an unknown year, a year that is not online or no archive row gets nothing. Ancestors still rank by generation first: the bonus only reorders neighbours. Without the flag priorities are unchanged. Nothing is fetched.

`--source`, `--per-gap` and `--skip-weak` only apply to `--format queue`; with another format they are an error.

## Skip what no open book holds: `--fs-registro`

`--fs-registro FILE` reads the shared register of open digitized books (the CSV `gwt-fsrestrict` keeps) and marks
every birth task whose estimated year no open baptism book of its place can hold:

- `antes-del-libro-libre`: the year is before every open range, so a full-text search can find nothing.
- `restringido`: the place has baptism books in the register but none is open from home.

A marked row carries `fs` in the json and queue formats and drops 30 in priority (never below 1), so the lane
spends its searches on what can be found and the gap goes to the restricted map instead. Only birth events with a
plain or "about" year count: a death gap, a date in words, a place the register does not hold, a book of another
kind and a year inside or after an open range are left untouched. A file that does not exist yet reads as an
empty register; one without the register columns is an error. The mark changes no dedupe key and fetches nothing.

## Archive hints

`--archives FILE` tells each gap which archive keeps its record, and whether the year is online there. The file is a TSV with a header row, so it can be edited in a spreadsheet. `examples/archives.tsv` is an invented one:

```
match	archive	series	years	url	access
Villaejemplo	Invented parish archive of Villaejemplo	Sacramental books	1850-1920	https://archives.example.org/parish?place={place}&year={year}	online
Provincia Imaginaria	Invented provincial archive	Civil register	1871-1950	https://archives.example.org/civil?q={place}	browser
Exempleshire	Archives of an invented department	3E	1793-1912	https://archives.example.org/search?commune={place}&year={year}	letter
France	Invented national archive				
```

| column | holds |
|---|---|
| `match` | a place name, at any level: a parish, a town, a province, a country |
| `archive` | the archive's name |
| `series` | the series or call number, or empty |
| `years` | the years that are online, as ranges separated by commas: `1600-1792,1793-1902`. A single year is a range of one. Empty means none |
| `url` | a search address, or empty. `{place}` becomes the name of the event's own place (the deepest level, URL-encoded) and `{year}` the year counted for `online` (empty when there is none). Write a literal brace as `{{` or `}}` |
| `access` | optional: `online` (a lane can search it), `browser` (a person has to open it, behind a login or a captcha), `letter` (only by writing) or `unknown`. An empty cell, or no column, is `unknown` |

The file is read as plain UTF-8 text split on tabs, the way the ledger and the queue read theirs: a quote is an ordinary character, and a byte-order mark and spaces around a cell do not count. A spreadsheet's "UTF-8 tab-separated" export reads as it is; save other encodings as UTF-8 first.

The file must be right, or nothing runs: a file that is not UTF-8, a missing, unknown or repeated column, an empty `match` or `archive`, a row with more cells than the header (fewer is fine: the missing cells at the end read as empty), `years` that are not ranges, an `access` value outside the four, or a placeholder other than `{place}` and `{year}` exits `2` and prints no gaps.

**Which record.** A branch end, a birth gap or an unsupported link asks for the birth record: the birth, or the baptism that dates it, the same event `facts` reads. A death gap asks for the death or burial. A marriage gap, a gap with no event (`birth-missing`, `death-missing`), an event with no place and a private event get no hint.

**Matching.** Every level of the event's place is compared, from the place itself up to the top, not just the two levels in `bp`, so a row for a department or a country matches. Names compare whole, folded the way `gwt-ledger` folds them: case, accents and punctuation do not count, so `SAINT EXEMPLE` matches `Saint-Éxemple`, but `Ville` never matches `Villexemple`. When several rows match, the deepest level wins, then the first row in the file. No matching row is not an error: the gap is listed as before, with no hint. Matching needs a real place hierarchy: a place whose title holds the whole chain (`Villaejemplo, Provincia Imaginaria, España`, as a GEDCOM import leaves it) is one level, and only a row with that whole title matches it.

`{place}` is always the event's own place, whatever level the row matched, so a department row can search for the commune. If your events sit on parishes and a portal searches by town, a town row's `{place}` gets the parish name: leave `{place}` out of that row's `url`.

**`online`** is `true` when the year falls in one of the row's ranges and `false` when it does not. The year is the one `facts` shows for that record: an exact year, or an "about" or estimated one. A "before", "after", range or span year, or none at all, leaves `online` unknown (`null`), never a guess.

**Output.**

- `--format json`: a gap with a match gets `"where": {"archive", "series", "url", "online", "access"}`. A gap with no match has no `where` key.
- `--format queue`: the note gets a `where:` part after `facts:`, escaped the same way, with empty values and an unknown `online` left out: `facts: bp=Villaejemplo,_Provincia_Imaginaria by=1870 | where: access=online archive=Invented_parish_archive_of_Villaejemplo online=true series=Sacramental_books url=https://archives.example.org/parish?place%3DVillaejemplo&year%3D1870 | birth-uncited: birth has no citation`. To use a value, turn `_` back into spaces, then percent-decode it. A task whose gaps sit on two records (a birth and a death) lists both hints, separated by `; `, in gap order.
- `--format tsv` does not change.

Without `--archives` every format prints exactly what it printed before. The hint changes no priority and no dedupe key, and `gwt-leads` never opens the URL: it only writes it down.

### The built-in catalogue

`--archives builtin:es,fr` (country codes) or `--archives builtin:all` reads the catalogue that ships with `gwt-leads` instead of your own file: about 200 archives and portals, one file per country. Each gap can get several hints there: the first is `where`, the rest are `also`, and sources that match the place but cannot hold this record (wrong years, or a narrower area) are listed under `outside`. The columns, the matching rules and the list of countries are in [Archives catalogue](archives.md).

## Pistas de lugar aportadas por un lector

`gwt-leads place-hints JSON` reads one local manifest, never a tree or the network. It keeps the previous places, adds explicitly sourced possibilities, and never changes a genealogical place or relationship. A result is a lead, not an original or permission to share it.

```json
{
  "schema_version": 1,
  "target": {"target_key": "death:I-DEMO", "act_kind": "death", "direct_status": "confirmed", "prior_places": ["P-OLD"]},
  "signals": [{"rule": "witness-locality", "source_kind": "witness-act", "place_relation": "presence", "evidence_id": "EV-DEMO", "observed_on": "1840-03", "place_ids": ["P-NEW"], "identity_status": "confirmed", "linked_to_target": true, "time_fit": "unverified"}]
}
```

| Rule | Source and place relation | Target | Result boundary |
|---|---|---|---|
| `witness-locality` | `witness-act`: `origin`, `residence`, `presence` | any listed act | The witness is independently identified; no ancestry inference. An alternative only. |
| `civil-death-origin` | `civil-death`: `origin` | `birth`, `baptism` | A source-declared origin, not the death place or birth year. An alternative only. |
| `bride-parish` | `bride-document`: `residence`, `presence` | `marriage` | A contemporary source for that person, not her birthplace or a rule inferred from gender. |
| `padron-origin` | `household-register`: `origin` | any listed act | The person's own nature/origin column, never residence or the head's origin. An adapter must not supply a parish ID for province-only evidence. An alternative only. |
| `institution-locality` | `institution-mention`: `institution` | `death`, `burial` | Adds a route based on the named place; it does not say where the death occurred. |
| `historic-street-parish` | `historical-boundary`: `dated-jurisdiction` | any listed act | Include all historically possible parishes; an undated map cannot set `time_fit` to `verified`. |

The listed target acts are `birth`, `baptism`, `marriage`, `death`, and `burial`. Target, place and evidence keys are exact opaque identifiers (1–96 characters; word characters, with `.`, `:`, `+` and `-` also allowed after the first character). No URL, name or street address belongs there. `prior_places` is ordered with no duplicates; each `place_ids` list is nonempty and has distinct IDs. `observed_on` preserves the original Gregorian `YYYY`, `YYYY-MM` or `YYYY-MM-DD` precision, or is `null` if the source did not date the observation. `direct_status` and `identity_status` are `confirmed` or `unresolved`; `linked_to_target` is a boolean. The reader or adapter supplies these attestations. `time_fit` is `verified` only when the proof applies to the full retained time precision, otherwise `unverified`.

Ordinary candidates are `alternative`. Only an unambiguous `bride-parish` or `historic-street-parish` signal with confirmed time fit can return `may-prioritise`, and only when every such confirmed contemporary signal shares that one place: a second confirmed contemporary hint that points elsewhere, even as alternatives, leaves every candidate as `alternative` until the reader resolves the conflict, while witness, nature and institution hints never have that veto. Conflicting possible priorities do not receive the label. The tool reports `held` for an unresolved direct line, identity, link, date or incompatible source. It emits only IDs, reasons and observation dates, never source prose. Invalid JSON, malformed IDs or conflicting claims for one rule and evidence ID exit 2 with no output. All previous places remain in their initial order. The command does not write queue entries or clear any prior route.

### From one reviewed place hint to a queue task

Use this only to route a dated, open `birth-place` or `death-place` gap when a reader has checked the source's jurisdiction, coverage and access for that date. The actual event must be a Birth, Baptism, Death or Burial; match the exact `act_kind`, not a neighbouring type. Marriage and every other gap remain review-only in this first route. The queue never proves identity, opens an archive, or qualifies an original as checked.

Start with the original `place-hints` manifest, not the printed report. Set `target.target_key` to the exact `act_kind:GrampsID`, for example `birth:I1`. A `may-prioritise` place must match the exact Gramps place ID in `signals[].place_ids` and must not already be in `prior_places`. Confirm the appropriate source slug from the [ledger registry](ledger.md#sources) and add this separately checked binding, using invented IDs below:

```json
"queue_review": {
  "gap": "birth-place",
  "place_id": "P1",
  "search_on": "1840-02-19",
  "source": "archivo-inventado",
  "route_checked": true
}
```

`route_checked` records the reader's work; the command does not check a provider or grant access. Pass the same source on the command line. The dump must contain that exact person in the root's direct line (or the visible root), with a coherent, visible historical timeline, the still-open place gap, and that place's public label. The manifest's `direct_status` is not enough: every parent step must be an explicit, reciprocal `Birth` link between visible, unambiguous people and families in the dump. Hypothetical, private or one-sided links do not count, even when they would make a shorter route. An occupied parent slot that cannot be checked holds that family instead of skipping the uncertain side. If the manifest carries any `private` mark other than an explicit boolean `false`, the queue mode refuses it before selecting a route. The reviewed date must fit the event's date. Sources, notes and evidence IDs from the manifest do not enter the queue. Alternatives, held, conflicting, previously known and filtered routes produce no row. A malformed input or inconsistent command exits 2. The existing `place-hints` report remains unchanged and does not write anything.

```bash
# Only writes the reviewed candidate file, never the tree or the queue.
gwt-leads tree.json.gz --root I1 --format queue --per-gap \
  --source archivo-inventado --place-hints review.json > reviewed-seed.jsonl
```

On exit 0 and with a non-empty seed, check the exact person, source and query against the ledger and existing queue first. If the same search has already run, is reserved, or exists under an older grouped task, do not enqueue it. Use the following with the established private per-gap queue only after those checks:

```bash
test -s reviewed-seed.jsonl && \
  gwt-queue --queue research/cola.tsv add --jsonl reviewed-seed.jsonl --dedupe --keep-existing
```

Re-seeding cannot add a duplicate for the same key or normalized query, and an existing grouped task for that person, kind and source stays as it is. Admission returns the existing row if there is a match; it does not claim the new route was added. A lane still claims through `gwt-queue claim`; the claim has the exact reviewed ISO date in its note even though the queue normalizes punctuation in the search query. Check the ledger again before opening the source, and log the result only after a search actually occurred.

### From a dated street to parish leads

The offline Core adapter takes an observation and documented boundary rows. Resolve the locality and street to exact IDs before calling it. For example, with an invented same-day observation and a documented whole-street boundary for that day:

```python
from datetime import date
import json
from pathlib import Path

from gwt_core.historic_street import Demarcation, StreetObservation, street_parish_clues

observation = StreetObservation(
    target_key="CASE-DEMO", act_kind="baptism", direct_status="confirmed",
    identity_status="confirmed", locality_id="LOC-DEMO", street_id="STREET-DEMO",
    observed_on="1840-02-19", evidence_id="OBS-DEMO", linked_to_target=True,
    search_on="1840-02-19", prior_places=("PREVIOUS-DEMO",),
)
boundary = Demarcation(
    locality_id="LOC-DEMO", street_id="STREET-DEMO", parish_id="PARISH-DEMO",
    valid_from=date(1840, 2, 1), valid_to=date(1840, 2, 29),
    extent="whole-street", evidence_id="MAP-DEMO",
)
result = street_parish_clues(observation, [boundary])
Path("example-place-hints.json").write_text(json.dumps(result["l_input"]), encoding="utf-8")
```

```sh
gwt-leads place-hints example-place-hints.json
```

- `observed_on` is when the source places the street observation, not when the boundary document was produced. `search_on` is the period to search, not a new event date. Both keep their original year, month or day precision; boundary `valid_from` and `valid_to` are inclusive dates supported by the source, not guessed from the cover date.
- The sought period must fit within the observation's retained time precision. `time_fit: verified` requires documented whole-street intervals covering that entire observed period without a gap. A segment alone, or several segments without evidence of full coverage, cannot supply that proof. If complete coverage nonetheless points to several parishes, they remain alternatives and can block another signal's preference. Verified time fit is not proof of a unique parish, a person's origin or the place of an act.
- If the dates do not fit, documented options can still appear as unverified alternatives, even if their boundary periods are later than the search. Do not use those as jurisdiction for the sought date or direct the search there without a separate dated check. An unresolved identity, missing observation date or unconfirmed target link cannot add a route through `place-hints`.
- Keep the adapter result's `candidates[].evidence_ids` by parish with the local audit record: it contains the observation and relevant boundary or map IDs. The `l_input` and the CLI output carry only the observation ID, so passing the manifest alone does not retain those map references. Use real opaque IDs only in the authorized local workflow; none of these outputs establish provenance, alter the tree or authorize disclosure.
