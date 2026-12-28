---
title: "Compare saved Geneanet pages with a tree: gwt-geneanet"
description: "Read saved Geneanet index pages as records and see whether each one confirms, contradicts or adds to the tree. It works offline, with no requests."
---

# gwt-geneanet

`gwt-geneanet` reads Geneanet archival-index pages (Cercles) as structured records and says, for each one, whether the tree already has it. It is offline and never writes to the tree.

The parser uses the Python standard library. Give it HTML or page text you have permission to save. It makes no network requests.

| step | command | result |
|---|---|---|
| read | `geneanet/gwt-geneanet parse PAGE...` | JSON Lines, one record per page |
| tree page | `geneanet/gwt-geneanet tree PAGE...` | JSON Lines, one record per saved tree-person page |
| compare | `gwt-geneanet match --dump DUMP --records RECORDS` | a verdict per record |
| queue | `gwt-geneanet gaps --dump DUMP --surnames A,B [--places X,Y] [--seen DONE]` | search tasks for people with no parents |
| spellings | `gwt-geneanet variants SURNAME...` | JSON Lines: the spellings worth searching for each surname |
| results | `gwt-geneanet compare PAGE...` | one row per search result, `found_by` the files (spellings) that found it |
| rows | `gwt-geneanet export --records RECORDS --verdicts MATCH` | CSV, one row per structured record (for a death or birth the person goes in the `esposo` column) |

`DUMP` is the file `gwt-check dump` writes, as for [gwt-novelty](novelty.md).

## Reading a page

A marriage record (type `M`) becomes a record with `kind`, `date` (ISO; the page's own text stays in `date_raw`), `place`, `place_code`, `source`, `record_id` (collection and number, from the page title or URL), `husband` and `wife`, each with `name`, `surname` and, when the page gives them, `father` and `mother`. A trailing `+` on a parent's first name is the page's mark for a dead parent: it becomes `father_deceased`, not part of the name. Labels are read in English and French. An impossible calendar date leaves the ISO field empty and keeps the original text with a warning.

A birth, baptism, death or burial record (type `N`, `B`, `D`, `S`) becomes a record with `event` and a single `person` (`name`, `surname`, `father`, `mother`, and `spouse` on a death), plus the page's `note` when it has one. These labels are read in French, as the pages sampled show them; a page whose labels are not in the map is kept as `extra`, not structured.

A masked index (the page's obfuscation flag, or values that are only stars) is reported as `masked` and gives no fields. A field the page repeats is masked when any one of its copies is only stars. Any other record type is kept under `extra` with `structured` false and a warning: no field map is guessed.

## Verdicts

| verdict | meaning |
|---|---|
| `confirms` | the record is already cited, or the couple is already a family, or the person (or a spouse) is there with the same parents |
| `possible` | a spouse has the same name in the tree but nothing proves it is the same person; a person decides |
| `conflict` | the person is in the tree and the parents or dates disagree; for a death or burial, every namesake found died more than one year away from the record's year |
| `new` | nobody with that name is in the tree |
| `different_surname` | the tree holds the person only under a surname the `--quarantine` list keeps apart; a person decides |
| `masked`, `unread` | nothing was compared |

A baptism year is compared as a baptism, an approximation of the birth, never as the birth year itself. For a death or burial, each namesake is checked on their own. Those who died within a year of the record are kept in `refs`; failing that, those with no known death year. A namesake who died another year is left out. A marriage whose spouses are a family in the tree is judged on that family's own members: a member who disagrees makes it `conflict`, and a family whose member is not the namesake with the recorded parents is only `possible`.

A person stored under another spelling of the surname is not reported as `new`: when a child of the same parents (one of them is enough, and the page says so) carries the first given name, the verdict is `possible` with that person's id. `DUMP` may also be a `gwt-apply --save-snapshot` file.

Some near spellings are not one family, and a list can say so: `--quarantine FILE` gives surname groups, one group per line, surnames split by commas or spaces, `#` for comments, case and accents folded. The list compares spellings without the letter swaps matching uses: `Barela, Varela` stay two surnames. When every child found through the parents is under a surname quarantined against the record's, the verdict is `different_surname` instead of `possible`; a spelling that folds to the same key as the record's is untouched. The list is empty by default and nothing changes without it.

Each verdict carries the page `file` it was read from, so `export` ties a record with no Cercles id to its own verdict. When two records share a file, their rows stay without a verdict.

The output also says how old the tree snapshot is: the `read_started` time of a gwt-apply snapshot, else the file date. Past `--max-age-hours` (default 24) it warns on stderr: read the tree again before trusting `new`. The check uses the exact age, not the rounded hours it prints.

The per-spouse verdicts are `gwt-novelty`'s. The report says that a dump holds only what the downloading account can see; a `new` is a statement about the dump.

## The gap queue

`gaps` lists people with no parents in the dump whose surname is on the list you give. A place list also has to match the person's birth place when the dump has one: the birth summary's place, else the place of their own birth event (a birth they only witnessed does not count). With `--spellings`, a surname on the list also matches its spelling variants in the tree, and each task carries them in `search`, so one Geneanet query can cover every spelling instead of one query per spelling. A `--quarantine` list removes the spellings it keeps apart from both the matching and the `search` list: those are another family, not a search task. Without the flag `gaps` is unchanged.

The list is closed on purpose: nothing outside it is queued. Ids already in the `--seen` file are left out. Private and possibly living people are omitted before names or search addresses are built. So is anyone whose name, place, dates, living status or missing parents could rest on private data or on something the dump does not hold: a private primary name, a private or missing own event or its place, a private association, or a private or missing family the person is a spouse or child in (with its events, child references and members, down to the grandchildren). A private alternative name is never matched or shown. When in doubt, the person is withheld. Keep the remaining tasks private with the dump.

### Genae addresses for the gaps

```
gwt-geneanet gaps --dump DUMP --surnames A,B --genae-urls [--genae-province mu] [--genae-margin 5] [--genae-from 1850 --genae-to 1900]
```

With `--genae-urls` each task also carries `genae_urls`: the [Genae](read.md#genae) search that should show the person's own baptism, whose row names the parents' first names, for example `https://genae.org/buscar?a1=Perez&a2=Soriano&r=mu&d=1910&h=1930` (the tests use it only to check the shape of the string). `a1` and `a2` are the first and the second surname of the person (a bare `y` between two surnames is dropped; a particle stays with the surname after it: `de la Rosa Soriano` is `de la Rosa` and `Soriano`), `r` the province (`--genae-province`: `mu`, `ab`, `al`, `am` or `gr`, default `mu`), and `d` and `h` the birth year in the tree minus and plus `--genae-margin` years (default 5, at most 50). Each task also says whether the tree records a death. These are search addresses; if the site does not fill the fields from the address, copy the surnames and the years by hand. A person with no birth year gets no address and a `genae_note`; `--genae-from` and `--genae-to`, given together, serve as the range for those people. The `--genae-*` options without `--genae-urls` exit 2.

Open a search address manually and check the filters before searching. If the page leaves fields blank, enter them by hand. Stop on a 429. The command generates text only and leaves the tree unchanged.

## Spelling variants

`variants` gives, for a surname, the spellings worth searching: the name itself first, then one swap at a time (y/i, b/v, c/k, ph/f, ou/u, a silent h, a doubled consonant) and a trailing s or x added or dropped. Case and accents are folded and at most 40 are listed. It is a list of candidates to try, not a claim that they are the same family.

`compare` reads saved search-results pages, one file per searched spelling (the file's name without the extension is the label, so name each file for the spelling it holds). Each results line — `<name> [Spouse : …] [Relationship : …] [(year)] <Family tree of … | Archives : …> [event year place] | <url>` — becomes a row with `url`, `name`, `spouse`/`relationship`, `source` (`family tree` or `archives`), `owner` or `collection`, `event`, `year`, `place`, and `found_by`, the files that found it. The same URL found under several spellings is one row with every label, so one search per spelling can be compared at a glance: a result found by only one spelling is a hit that spelling alone brought. Event words are read in English, French and Spanish; a collection with a date range (`Invented Marriages, 1565-1950`) stops at the event word, text the page truncated stays as written, and a line with two events (`Birth 1825 Death 1878 place`) keeps the first in `event`/`year`/`place` and the second in `extra` with a warning. A line that is not a result (a page header, a tail that is no URL) is kept as `raw` with structured=false and a warning, never dropped.

On Spanish results pages, `Árbol de` names the tree owner and `Archivos` names the collection. `Cónyuge` identifies the spouse. `Fecha` stays a generic date because the label gives no event type.

## A saved tree page

For a batch of saved pages, `tree --list LOTE` reads a list file instead of a page list: one `URL page` (or just `page`) per line, blank lines and `#` comments skipped, each page read as below and its URL put in the record. `tree` takes pages or `--list`, not both.

`tree` reads the text of a saved tree-person page. It skips the text before the first event or sources block and reports the character count in `menu_dropped`. The name above that block goes to `name`. A name in brackets below it goes to `full_name`. The parser skips headings such as `Spouses` when it looks for a name.

A single-line event starts with an event word and must contain a digit. The parser recognizes `Born`, `Baptized`, `Married`, `Died`, `Buried`, `Birth`, `Death` and their French and Spanish equivalents. It skips menu entries such as `Married couples`.

Each event becomes an entry in `events` with an ISO `date`, the date as written in `date_raw`, and the `place`. The date can be a day with a month name (`March 6, 1764 (Tuesday)`, `12 March 1793`, `3 mai 1820`, ISO `1764-03-06`), a month and a year with a full or abbreviated month (`Feb., 1922`, ISO `1922-02`) or a bare year. It can start with a qualifier (`about`, `abt.`, `ca`, `circa`, `before`, `after`, `estimated`, `vers`, `avant`, `après`, `hacia`, `antes de`, `aprox.`): the ISO date keeps the date that follows, `date_raw` keeps the whole text and `qualifier` says which word it was. A marriage line that ends `, to <name> with` gives `spouse`; an unknown spouse (`with ? ?`) gives `spouse_unknown: true` and stays out of the place. Menu lines such as `Edit individual`, `Printable Family Tree`, `Ancestry Chart` are never taken as the name or as a listed person. The view of the tree itself puts the event word on its own line, the date on the next line and the place on the one after (`Birth` / `Feb., 1922` / `Murcia`); that is read the same way, and a marriage there may have a `with <spouse>` line between the date and the place (`with ? ?` is an unknown spouse).

On Spanish tree pages, `29 de febrero de 1844` gives `1844-02-29`. An impossible date keeps its original text and gets a warning. Under `Fuentes`, an event label such as `Nacimiento` introduces a member citation. The parser keeps `from_member_tree: true` and reads a final `, F 37` as folio `37`.

The blocks `Parents`, `Spouses and children`, `Siblings` and `Sources` are read as lists (`parents`, `children`, `siblings` as `{name, year}`; `sources` as `{for, text, folio}`, the folio taken from text such as `Indexation fol 87`, and `from_member_tree: true`: the page is a member's tree, so the citation is what the member typed, not an act anyone here has seen). A `Son of A and B` line (`Fils de`, `Hijo de`) also gives `parents`.

Nothing is dropped without a trace. An event whose date has a digit but no readable shape (`17??`) is kept with its text in `date_raw` and a warning. A line before the first event that starts with an event word, or a block heading before it, gives a warning that an event may not have been read. A line inside a block that starts like a menu entry but is not one of the known ones is skipped with a warning, since it may be a person the page shows that way. A page with no event is `structured: false`. The layouts were checked against saved pages of the site and are covered by invented fixtures. When a saved page reads wrong, keep it as a local sample (never in the repository) and say which line failed.

## When a file cannot be read

Every `gwt-geneanet` command prints one line on stderr, `gwt-geneanet: <reason>`, and exits `2` when a file it was given is missing, unreadable, cut short (a gzip dump that ends early) or not JSON, and when the `export --verdicts` file is not the object `match` writes. `export` checks both files before it prints anything: a result or a record of a shape it cannot turn into a row gives that one line and no CSV, never a header with a traceback after it. It does not check every field: a record without `structured: true`, an empty one included, is left out of the CSV with no message. There is no traceback.
