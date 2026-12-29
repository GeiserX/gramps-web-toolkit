---
title: "Family tree reports from a Gramps Web dump: gwt-report"
description: "Trace how two people are related, list what is new in the tree, find missing acts and pedigree gaps, and check profiles before they go public."
---

# gwt-report

`gwt-report` reads local files and uses only the Python standard library. It can trace relationships, summarize changes, report on direct ancestors, review a day of research or check proposed public profiles. It makes no changes to the tree.

Tree reports accept a `gwt-check dump` or a `gwt-apply` snapshot, plain or gzipped. Invalid input or an unknown person ID gives exit `2`. The daily report reads TSV logs. Public preflight reads a CSV and optionally a JSON evidence file.

## kin: how two people are related

```sh
gwt report kin [--lang en|es|fr] [--json] [--weak-tag TEXT] DUMP A B
```

Gramps Web already names the relationship between two people, in every language Gramps has a calculator for (`/api/relations/HANDLE1/HANDLE2` in its API). Use that when the name in your language is all you need. `kin` is for the rest of the answer, offline: every path, how solid each link is, the Ahnentafel numbers on both sides, and implex.

It prints every blood relationship between `A` and `B`, nearest first. For each one:

- **the name of what B is to A**, in English, Spanish or French (`--lang`, default `en`; `--json` gives all three). It follows B's gender when the tree records it;
- **the common ancestors**: the couple, or the one person, where the two lines meet, with the Ahnentafel number of each seen from A and from B (A is 1, a father is 2n, a mother 2n+1);
- **the path from each side**, as Gramps ids up to the common ancestor;
- **how solid the path is**: how many of its parent links are `confirmed`, `probable`, `weak` or `unmarked`.

Then it lists **implex** in A's and B's pedigrees: an ancestor or a couple reached at two or more Ahnentafel numbers, because two of their descendants married. Only the lowest repeated couple is listed, not every ancestor above it, who is repeated too.

```text
$ gwt report kin report/fixtures/kin-tree.json A3 B4
Arno3 Field (A3) -> Bea4 Hill (B4)
  second cousin once removed
    common ancestors: Adam Root (I1) and Eve Stone (I2); Ahnentafel from A 8-9, from B 30-31
    path from A: A3 > A2 > A1 > I1
    path from B: B4 > B3 > B2 > B1 > I1
    links: 1 confirmed, 1 probable, 1 weak, 4 unmarked
```

With implex there is one relationship per line of descent. In the invented tree, X1's parents are first cousins, so A1 is X1's great-uncle twice, and the pedigree shows Adam and Eve at two places:

```text
$ gwt report kin report/fixtures/kin-tree.json X1 A1 --lang fr
Xena Root (X1) -> Arno1 Field (A1)
  grand-oncle
    common ancestors: Adam Root (I1) and Eve Stone (I2); Ahnentafel from A 8-9, from B 2-3
    ...
  grand-oncle
    common ancestors: Adam Root (I1) and Eve Stone (I2); Ahnentafel from A 14-15, from B 2-3
    ...
  implex in A's pedigree: Adam Root (I1) and Eve Stone (I2) at 8-9, 14-15
```

Two people with no common ancestor print `no blood path`. The exit code is `0` either way.

### What counts as a blood path

- A path goes from child to parent through the person's parent families, never through a marriage. A spouse, a spouse's parents and a spouse's siblings are in-laws, never blood kin.
- A parent link counts when its relation (`frel` for the father, `mrel` for the mother) is `Birth`, `Adopted`, `Unknown` or empty. `Stepchild`, `Foster` and `Sponsored` never do. A path through an adoption is named as usual and says `(through an adoption)`.
- Two lines that meet below a common ancestor (they share a person on the way up) belong to that nearer ancestor: a direct line is one relationship, not one more per generation above. A line counts as soon as the other side reaches the ancestor without that person, so double cousins (two siblings who married two siblings, or a cousin who also descends from a sibling of your grandparent) get both relationships.
- **Half**: the two lines reach the shared ancestor through two different families, or through one family where both parents are recorded but only one is shared. A child of a family that records only a father is not called half: the mother is unknown, not different.
- A person recorded as their own ancestor (bad data) stops that path; it never loops. Paths stop at 30 generations. The walk goes one generation at a time, so it finds the nearest paths first. After 2,000 paths per person, an ancestor already reached gets no more paths, and an ancestor reached for the first time still gets one. The cap never makes two related people look unrelated. It can leave out a further relationship between them, or one ancestor of a shared couple. When the walk passes the cap, a note says so. `digest` prints the note under the list.

### How solid a path is

Each child-to-parent link of the path is one of:

| Class | When |
|---|---|
| `weak` | The child or the family carries a tag whose name holds `hipotesis`, `hypothes`, `weak`, `debil` or `faible` (accents and case ignored, so `Hipótesis` and `r1-débil` count). `--weak-tag TEXT` replaces that list; repeat it for several |
| `probable` | A note on the link (the child_ref) starts with `[probable]`, the mark `gwt-apply link_child` writes with `probable: true` |
| `confirmed` | A note on the link starts with `[confirmed]` (what `update_child_ref` with `confirm_probable` writes), or a citation on the link has confidence 3 or 4 |
| `unmarked` | None of these |

The first class that applies wins, in the order of the table.

### Relationship names

B is what the name says, seen from A. `g1` is the number of generations from A up to the common ancestor, `g2` from B.

| g1, g2 | English | Spanish | French |
|---|---|---|---|
| 0, 1 and 1, 0 | son, father | hijo, padre | fils, père |
| 0, 2+ and 2+, 0 | grandson, great-grandson, great-great-grandson, 3x great-grandson | nieto, bisnieto, tataranieto, then *descendiente en N generaciones* | petit-fils, arrière-petit-fils, arrière-arrière-petit-fils, then *descendant à la Ne génération* |
| 1, 1 | brother, half-brother | hermano, medio hermano | frère, demi-frère |
| 1, 2+ | nephew, great-nephew, great-great-nephew | sobrino, sobrino nieto, sobrino bisnieto | neveu, petit-neveu, arrière-petit-neveu |
| 2+, 1 | uncle, great-uncle, great-great-uncle | tío, tío abuelo, tío bisabuelo | oncle, grand-oncle, arrière-grand-oncle |
| 2, 2 and 3, 3 and 4, 4 | first, second, third cousin | primo hermano, primo segundo, primo tercero | cousin germain, cousin issu de germain, cousin issu d'issu de germain |
| unequal, both 2+ | second cousin once removed: the degree comes from the nearer person, the gap is how removed | sobrino or tío with the generation gap and the ordinal of the nearer person: the child of a primo hermano is a *sobrino segundo*, a parent's primo hermano a *tío segundo*, a grandparent's primo hermano a *tío abuelo segundo* | the cousin of the nearer person, then *une génération au-dessus* or *au-dessous* |

Feminine forms follow B's gender (*prima segunda*, *cousine issue de germain*, *demi-sœur*). With no gender recorded English uses *sibling*, *cousin*, *parent*, and Spanish and French use the masculine form.

## links: who has a recorded family connection to a person, and who has none

```sh
gwt report links --root I0001 [--lang en|es|fr] [--json] [--names] [--include-private] [--weak-tag TEXT] DUMP
```

`links` reads a dump or snapshot. For every person in the tree, it finds the best supported family connection to `--root`. A connection is a chain of family records, not proof of kinship. Surnames, citations, event roles such as witness or godparent, and person associations never connect two people.

A family record makes these steps:

- `spouse` between its two parents.
- A parent-child step between each parent and each child. The kind comes from the child relation the family records for that parent: `blood` for Birth, which is a recorded claim and not biological proof; `family` for Adopted, Unknown or empty; and `family-nonblood` for Stepchild, Foster or Sponsored.
- `sibling` between its children, only when the family records no parent (a recorded parent missing from the tree still counts as recorded). Siblings with a recorded parent connect through that parent, at distance 2.

A membership is two-sided when the family record and the person's own list agree: father or mother and `family_list`, or `child_ref_list` and `parent_family_list`. When only one side states it, the step is one-sided. That includes a family that lists a child who does not list the family back.

Each person gets one of three statuses:

- `connected`: a path of two-sided steps reaches the root.
- `one_sided`: every path needs at least one one-sided step.
- `outside`: nothing reaches the root.

The path shown has the fewest one-sided steps first, then the fewest steps. File order never decides. Each step has its strength, using the same `confirmed`, `probable`, `weak` and `unmarked` classes as `kin`. When several records make the same step, the step shows the least claiming kind and the weakest strength. In `--json`, each step also lists the records behind it, with the recorded child relations. So adoptions, foster records and conflicting records stay visible.

People with no connection are grouped by the records that join them, largest group first. Each one-sided or missing reference is listed as a consistency problem and is never repaired. The report deletes nothing, and `deletion_authorized` is always `false`.

The text output gives a summary, the `one_sided` people with their paths, the outside groups and the problems. `--json` lists every person. By default the output shows Gramps ids only. `--names` adds names. A person or a name marked private shows as `private`, with no id and no name, unless you add `--include-private`. A private family shows no id, and a private child reference shows no relation: its kind, and the kind of any step it makes, shows as `private`. Private people still count, and paths still go through them.

## digest: what is new since the family was last told

```sh
gwt report digest --from OLD --to NEW [--root I0001] [--base-url URL] [--lang en|es|fr]
                  [--told FILE --audience NAME [--mark]] [--format md|html] [--include-private]
```

It lists the people, events, citations and media in `NEW` that `OLD` lacks (by handle), grouped by the person they belong to:

- a new person is their own group;
- an event belongs to the people whose event list holds it, or to both spouses of a family event;
- a citation or a media object belongs to whoever holds it, through an event or a citation when that is where it hangs; a citation on a parent link belongs to the child.

With `--root` the groups are split by side (`father's side`, `mother's side`, `both sides`, `descendants`, `not blood kin`), ordered nearest first by the number of generations between the person and the root, and headed with the relationship name in `--lang`. A person whose path to the root has a link that is not `confirmed` (a `probable`, `weak` or `unmarked` one, see the table above) gets the count of each kind beside the relationship. A relationship without counts means every link on its path is confirmed. Few trees mark most of their links, so on most trees nearly every blood-kin heading has the counts. Without `--root` there is one group, `other`, by Gramps id. The side names above are the English ones. `--lang` (English by default) sets the language of the title, side headings, relationship names, item labels, `[weak]` and the cut note; event types, source titles, pages, places and descriptions are printed as the tree stores them, so a Spanish digest still says `Baptism`.

Each item has its Gramps Web link (`URL/person/I0012`, `URL/event/E0045`, `URL/citation/C0012`, `URL/media/O0003`) when `--base-url` is given, and the web addresses its citations hold in their page, attributes or notes. An address the item's own text already shows, such as one written in a citation's page, is not added again. A weak-tagged object, or a citation of confidence 0 or 1, says `[weak]` (`[débil]`, `[faible]`). Objects and people marked private are left out unless `--include-private`. The default also hides private names, links, places, source details and notes. An item attached only through private records stays out of the digest. The digest does not filter by age or inspect free text for living people. Review it before sharing.

Only new objects are listed. A changed name, a corrected date or an old event newly linked to someone is not. `OLD` and `NEW` must be copies of the same tree: two snapshots that name different trees exit `2`, and an `OLD` taken after `NEW` gets a warning that they may be swapped.

```text
$ gwt report digest --from report/fixtures/digest-old.json --to report/fixtures/digest-new.json \
    --root I1 --base-url https://gramps.example.org
# New in the tree since 2026-01-01T00:00:00+00:00

## father's side

### Paul Gale (I5), grandfather (path: 0 confirmed, 0 probable, 0 weak, 2 unmarked links) https://gramps.example.org/person/I5

- new event: Baptism, 1890, Greenford https://gramps.example.org/event/E1 https://archive.example.org/register/12.jpg
- new citation: Greenford parish register, folio 12, confidence 3 https://gramps.example.org/citation/C1 https://archive.example.org/register/12.jpg
- new media: Register page 12 https://gramps.example.org/media/O1

### Lena Gale (I12), first cousin (path: 0 confirmed, 0 probable, 0 weak, 4 unmarked links) https://gramps.example.org/person/I12

- new person: Lena Gale https://gramps.example.org/person/I12

## mother's side

### Rosa Pine (I8), aunt (path: 0 confirmed, 0 probable, 1 weak, 2 unmarked links) https://gramps.example.org/person/I8

- new person: Rosa Pine [weak] https://gramps.example.org/person/I8

## not blood kin

### Tim Reed (I11) https://gramps.example.org/person/I11

- new person: Tim Reed https://gramps.example.org/person/I11
```

`--format html` writes the same lines with only the inline tags chat apps accept: `<b>` for the headings, `<u>` for the side, `<i>` for a note and `<a href>` for every link, including an address inside the item's text, which is linked where it stands. There is no page around it (no `<html>`, `<h1>` or `<ul>`), so it pastes as it is into a Telegram message sent in HTML mode or into an email.

### What was already told

`--told FILE` is a tab-separated file of `audience`, `object id` (the Gramps id) and `date`, with an optional header row. With `--audience NAME`, every object that audience was told is left out; rows of other audiences do not count. A missing file means nobody was told anything yet. `--mark` appends one row per item the digest shows, with today's date, so the next digest for that audience starts after it. A row with fewer than two cells, a told file that is not UTF-8 or cannot be read, and a `--mark` target that cannot be written exit `2`. A file edited by hand without a last newline is fine: `--mark` starts its rows on a new line. `--told` needs `--audience`, and `--audience` and `--mark` need `--told`.

```text
audience	object	date
cousins	I12	2026-02-03
cousins	E1	2026-02-03
```

The fixtures behind these examples are invented and made by `report/fixtures/make_fixtures.py`.

## Public profile preflight

```sh
gwt report public-preflight candidate.csv [--surname-required] [--exclude-id LOCAL_ID]
gwt report public-preflight candidate.csv --wikitree-evidence evidence.json [--max-search-age-days 7]
```

This command checks a local CSV of proposed deceased profiles. It makes no network calls, creates no upload file and never approves publication. Even when the command exits `0`, every row remains `pending-review` and `publish_allowed` stays false. Blocked rows, a bad header or unreadable input give exit `2`. Diagnostics use row numbers and fixed reason codes without repeating names, local IDs, notes or URLs.

Supply these column names exactly once, in any order.

```text
estado,id_gramps,nombre_literal_acta,apellido_literal_acta,tipo_fecha_principal,fecha_principal,indicador_fecha,tipo_fecha_secundaria,fecha_secundaria,indicador_fecha_secundaria,lugar_documentado,fuente,referencia_exacta,url_fuente,cita_gramps,nota_evidencia,lecturas_coincidentes,criterio_fallecido,discrepancias_no_exportadas,relaciones_exportadas,control_apellido_literal,fecha_corte
```

Keep the given name and surname as recorded. For a present surname, set `control_apellido_literal` to `literal`. A blank surname requires `VACIO_NO_INFERIR_APELLIDO` and is blocked by `--surname-required` or WikiTree checks. Set `relaciones_exportadas` to `NINGUNA`. Use `Birth` or `Death` for the primary event and `Baptism` or `Burial` for the secondary event. Give each its own calendar date (`YYYY-MM-DD`) and indicator (`exacta` or `antes de`).

The CSV must carry the following labels. They record claims that still need independent review.

| Column | Accepted value |
|---|---|
| `estado` | `ELEGIBLE_NUCLEO;VALIDAR_ESQUEMA_DESTINO` |
| `lecturas_coincidentes` | `2+; concordancia de nombre y fecha documentada en nota` |
| `criterio_fallecido` | `Nacimiento literal >110 años` or `Sepultura documentada` |

Each row needs a local ID, source, exact reference, HTTPS source URL with a host and no credentials, citation, evidence note and discrepancy field. Control characters block a row. Duplicate local IDs and duplicate literal identities block every affected row. Repeat `--exclude-id` to block specific local IDs in either mode. Keep these IDs out of shared logs.

### WikiTree evidence

The optional evidence file is a JSON object of the form `{"format":"gwt-public-evidence/1","people":{...}}`. Use unique keys throughout. Each entry under `people` is keyed by the CSV's `id_gramps` and has these fields.

- `record` contains an `ark` beginning with `ark:/`, or nonblank `film` and `image`.
- `readings` contains at least two objects with distinct `reader` IDs. Each must give the same `record` and a `values` object matching the eight CSV fields for literal names, event kinds, dates and indicators.
- `primary_date_basis` is `primary-record` or `secondary-only`. The latter requires `antes de` for the primary date.
- `privacy` must be `Open` for births more than 150 years before the cutoff.
- `relationships` must be an empty list.
- `match_search` needs `completed: true`, a `checked_at` timestamp and `matches: []`. Any match blocks the row.

Evidence must include a Death or Burial by the cutoff or a birth more than 110 years earlier. Future events block the row. Age thresholds apply from the day after the anniversary, March 1 for leap-day births in a non-leap anniversary year. Either event before 1700 requires an `owner_certification` object with `pre1700_self_certified: true`, a valid `date` no later than cutoff and a nonblank `reference` to the decision.

Use an ISO calendar date or a timestamp with a time zone for `fecha_corte` and `checked_at`. A bare date means midnight UTC. The destination search must have happened by the cutoff and within `--max-search-age-days` (default 7, range 0–365). The command checks the supplied cutoff. Verify freshness, independent readings, deceased status and destination duplicates separately before considering publication.

## daily: one report of a day's work across the shared logs

```sh
gwt report daily [--date YYYY-MM-DD] [--ledger L.tsv] [--coverage C.tsv] [--clues K.tsv]
                 [--queue Q.tsv] [--agent NAME] [--lang es|en] [--json]
```

Every agent already writes what it does: searches to the [ledger](ledger.md), images read
to the [coverage log](coverage.md), clues to the [clue register](clues.md), work to the
[queue](queue.md). `daily` reads the four logs and prints one compact report for a day, so
the evening summary is one message instead of one per agent. Standard library only; it
never touches the tree or the network. At least one log is required.

With `--queue` the report gains the queue state: a count by status and the open tasks due
now (`next_at` empty or past), highest priority first, at most five in the text; the JSON
lists them all. The queue is state, not day activity, but a quiet day with tasks in the
queue still reports and exits `0`.

A row belongs to the day when its date column starts with it, so a datetime belongs to its
day. `--agent` filters the ledger, coverage and clue history to one agent. The queue always shows current shared state. `--lang` prints Spanish (default) or English, and
`--json` prints the same data as JSON. Search findings are rows whose result is `hit`,
`found` or `hallazgo`; reading findings are coverage rows marked `hallazgo`.

Clue alerts: a person reaches three distinct pages (book, ark, image) counted up to the
report's day, and the clue that crosses the threshold arrived that day; an old alert does
not fire again. A marriage or child clue on the day is always an alert. Exit `0` with
anything to report, `1` when the day shows nothing and there is no queue, `2` on bad input.

## Direct ancestor reports

These commands read local files and print JSON. Use `--root ID` to choose the starting person. Generation zero is the root. Ancestor rows begin with the parents at generation one. The default depth is 12 generations. Commands that accept `--max-generation` allow 0–12.

The reports follow Birth, Unknown and empty parent links. They exclude adoption before checking competing candidates, so a separate adoptive family cannot suppress a birth parent. Multiple candidates for one parent, cycles, conflicting tags and private links can leave positions empty. A private or conflicting candidate blocks the whole parent position. These positions describe links in the dump and do not establish parentage.

Private people, families, child and event references, events, citations, sources and places are withheld by default. For local review, `--include-private-deceased` allows private ancestors with explicit death evidence. Explicit evidence means a Primary Death, Burial or Cremation with no conflict tag on the event or reference. The reports do not inspect all free text for personal details. Keep output private.

### Structured occupations

`gwt report occupations DUMP --root ID [--categories FILE] [--include-private-deceased]`

An occupation counts once per person and event. It must be the explicitly deceased ancestor's own Primary Occupation, with a nonempty original description and a citation pointing to an existing source. Repeated references count once. Distinct events with the same description count separately. Witness roles and free-text notes do not supply occupations.

`literal` preserves the original description. An optional reviewed JSON map such as `{"journalière":"agriculture"}` assigns a separate `category` by exact match. Unmapped categories are null. Duplicate keys and empty categories fail validation.

The output groups frequencies by category, place ID, century, 25-year and 50-year periods, and generation. A single unmodified Gregorian date determines the time buckets. Unknown, approximate and ranged dates keep a null bucket. The buckets start at year 1, so 1800 falls in 1776–1800 and 1751–1800. Both next periods begin in 1801.

A repeated ancestor may appear in multiple generations, so generation counts are not additive. `generation_paths_truncated` records when the search hit the depth limit with more parents to follow.

### Pedigree completeness

`gwt report pedigree-completeness DUMP --root ID [--max-generation 12]`
prints theoretical positions (2^generation), occupied positions, unique people and
repeated positions, with the person IDs, slot numbers and citations that reproduce
each count. An occupied position requires a named, sourced, explicitly deceased
person. Unknown-parent placeholders do not count. Neither private people nor
conflicting hypotheses count by default; when a sourced deceased ancestor is left
out only for being private, the report says how many (`private_excluded`) and names
`--include-private-deceased` as the way to count them. Privacy inclusion remains local and
explicitly-deceased-only. A filtered dump cannot measure completeness of the full
tree. A missing source is not proof that the person never existed. Paths reflect
tree links, not independent proof of parentage.

### Evidence fan inventory

`gwt report evidence-fan DUMP --root ID [--evidence JSON]` lists deceased direct
ancestors with citation IDs and an explicit stage: `no-source`, `index`,
`one-reading`, `two-readings`, `contradiction`, or `unclassified-source`.
Sources are never silently promoted to acts. Notes claiming two readings do not
set a stage. An optional reviewed manifest is a JSON list with exact fields
`person`, `citation`, `kind` (`index`/`act`), `literal`, `literal_url` (observed HTTPS
link), `readings` (distinct review record IDs), and `conflict` (boolean).
Each citation must already belong to that ancestor or a non-conflicting Primary event and
have an existing source. The clickable literal URL and original literal stay in
the row. Manifest readings are attestations, not authentication or proof of
independent review. A conflicting candidate can appear at the disputed position with stage `contradiction`. The field `has_attached_source` records whether a citation has an existing source. The field `parentage_verified` stays false. No
command writes, merges, publishes or authorizes any tree change.

### Estimated years

`gwt report estimated-years DUMP --root ID [--max-generation 12] [--include-private-deceased]`

Offline and read-only: it reads a dump and prints JSON, and writes nothing to the tree. For each direct ancestor it says, for the birth and for the death, which of four classes the date is in: `acta` (a dated Birth or Death event with a citation), `no-citation` (dated, no citation), `estimated` (derived by a named rule, with the year) and `no-date` (nothing to derive from). A chart can paint the four classes in four tones, so a derived year is never shown as if an act gave it. Where a `gwt report` command reads the year of an event, a date in another calendar counts as the Gregorian year of its day (5 Brumaire of the year 8 is 1799). That day comes from the serial day Gramps stores with the date (`sortval`). Without one, a Julian date keeps its written year and a French Republican date gives no year. A Birth or Death with such a date is still a dated event: it stays `acta` or `no-citation` and gets no estimate. Two commands use Gregorian dates only: `occupations` leaves other dates out of its time buckets, and `naming-pattern` orders no child by them.

Birth rules (first that applies wins):

- `baptism`: the baptism or christening year.
- `age-in-act`: the death or burial year minus the single whole-number age in an `"Edad en acta"` attribute (two numbers, zero, over 109, a negative age or an age in months, weeks, days or hours is ignored).
- `siblings`: the median birth or baptism year of the dated siblings (each sibling counted once even when two parent families list them).
- `marriage-25`: the earliest own marriage year minus 25.
- `child-25`: the earliest child birth or baptism year minus 25.
- `parents-30`: the mean of the parents' birth years plus 30.
- `padrino`: the earliest baptism where the person stands as godparent (`Padrino` or `Madrina`) minus 15 (born before).
- `event-25`: the earliest own dated event minus 25.

Death rules:

- `burial`: the burial or cremation year.
- `last-event`: the latest own dated event or marriage year (died after).
- `children-born`: the latest child birth or baptism year (died after).
- `padrino-alive`: the latest baptism as godparent (died after).

Only birth links count as evidence of age: an adopted, step, foster or sponsored child, and the parents and siblings through such a link, are left out of every rule and bound. A marriage counts only when the person links to the family and is its recorded father or mother. A child or sibling, and the bound a child sets, counts only when the family and that person link to each other. Every rule is a guess: the year is a colour or a search hint, never a fact.

Every birth rule answer must fit the bounds of the rest of the tree, or it is dropped and listed under `dropped` with the reason: a birth leaves at least 14 years before the earliest dated child (`after a child`), comes at most a year after the father's death or burial (`after the father's death`), never passes the person's own death or burial (`after own death or burial`), and stays within 110 years before the burial (`more than 110 before the burial`). When one rule is dropped the next one that fits is used; `estimated-batch` marks the same situations as conflicts (`after-father-death`, `after-child-birth`, `too-old-at-burial`) instead of dropping.

For nonprivate ancestors the report accepts explicit death evidence or a recorded or estimated birth year up to 1900. A hidden or disputed Birth disables the year-based shortcut. This historical cutoff is a heuristic for private research. Private ancestors still require explicit death evidence. Repeated ancestors appear once at the nearest generation. In schema version 3, `excluded_possibly_living` is a count. It contains no identifiers or dates. `gain` says, per rule, how many people it could colour alone (`alone`) and how many it colours first, in the order above, that no earlier rule did (`new_colours`), with the class counts; `by_generation` counts the estimated and the undatable people per generation. The `candidates` of each person list every rule that applies, so a reviewer can see when two rules disagree.

### Missing acts

`gwt report missing-acts DUMP --root ID [--max-generation 12] [--include-private-deceased]`

Offline and read-only. For each deceased direct ancestor of the root it lists the acts still missing: the birth or baptism act and the death or burial act (an act counts when an event of that type carries a citation), and, for each couple, the marriage act. Rows come in three priorities: `link-unproven` (the birth act is missing and the person has a parent in the tree, so that parent link rests on no act), `dead-end` (the birth act is missing and no parent is known) and `other-act` (only a death act is missing). Each row has the generation, the slot, a `hint` with a year from the estimate rules and the first place found on the person's own events, and never a name. The root is not listed. Private people and people who could be living are left out; `--include-private-deceased` adds private people who are explicitly deceased, for local review only. The year hint follows the estimate rules above, so another couple's marriage, or a child or sibling with a one-sided link, moves neither the year nor its cap.

### Naming patterns

`gwt report naming-pattern DUMP --root ID [--max-generation 12] [--include-private-deceased]`

Checks the old naming custom against the tree: the first son takes the name of the father's father, the first daughter the father's mother, the second son the mother's father, the second daughter the mother's mother. It reads the couples of deceased direct ancestors whose children all have a dated birth or baptism, orders the children by that date (two births in one year by month and day; when the dates cannot order two children of one sex, the slots that depend on them are left out). A date marked before, after or about, a range, or a date in a calendar other than Gregorian orders no one, so its slots are left out too. A child whose sex is unknown could be a son or a daughter, so every slot that child could hold, from its place on, is left out, and for each of the four slots says `match` (a given name of the grandparent was given), `miss`, or `predicted` (the grandparent is not in the tree, so the child's given name is the one to look for). Only explicitly deceased children get a result. A possibly living child keeps their place in the ordering but receives no result. A hidden child, or a hidden or disputed child link, prevents ordering the family safely, so the whole family is skipped. A private, ambiguous or conflicting grandparent does not trigger a prediction. Couples where a child has no dated birth or baptism are counted in `couples_children_without_dates` and skipped. It is a hint for where to search, not evidence: a `miss` is a weak hint and proves nothing: the match compares whole given-name words after removing case and accents, so a spelling variant (Juan and Joan, Josefa and Josepha) or a diminutive counts as a `miss`. Offline and read-only; given names appear only for `predicted` slots.

## Estimated birth batch

`gwt report estimated-batch DUMP [--min-confidence low|medium|high] [--csv-dir DIR]`

The batch checks the whole dump using the same historical cutoff as `estimated-years`. It skips private people and anyone with a dated, private or disputed Birth. A Birth dated in another calendar counts as dated even when its Gregorian year is not known. It writes nothing to the tree. Each row has the year, a range, the rule (the same birth rules as `estimated-years`), a confidence (`high` for baptism and the age in the act, `medium` for siblings and marriage, `low` for the rest, with the ranges of `child-25` and `parents-30` spanning the 15 to 45 years of a generation and `baptism` and `padrino` reaching only backwards, born before the baptism), `conflict` when the year falls after an own dated event or fewer than 14 years after a dated parent), and the Gramps ids of the events behind it, earliest first. `action` says `fill-date` when the person already has a Birth event with no date (fill it, do not create a second one) and `create-event` otherwise. `--min-confidence` keeps that level and above (`low`, the default, keeps everything including conflicts; any other value is refused) and the counts follow it. The `age-in-act` rule cites the dated event containing the age.

Use a dedicated output folder. `--csv-dir` replaces numbered batches and removes stale files matching `lote-` followed by at least three digits and `.csv`. It writes batches of at most 40 rows (`lote-001.csv` and so on) for whoever applies them, with the columns `id_persona,campo,anio_estimado,regla,id_evento`. Only people with a cited Death dated up to 1920, at least one supporting event and no `conflict` get into the files. A derived year is a hint to apply as a marked estimate, never a fact, and never over a dated act.

## Changes between two dumps

`gwt report changes OLD NEW`

Offline and read-only: it reads two dumps of the same tree and prints JSON. It gives, per kind of object, how many were added, removed and changed; the Gramps ids of deceased people added and of deceased people removed; the count of other added or removed people, including private profiles, without listing them; and, for deceased people only, each Birth or Death year that moved (`person`, `field`, `before`, `after`). If either dump hides or disputes the event or its reference, the comparison omits both years for that field. It never prints names.
