---
title: "Family tree reports from a Gramps Web dump: gwt-report"
description: "Trace how two people are related, list what is new in the tree, find missing acts and pedigree gaps, and check profiles before they go public."
---

# gwt-report

Two questions come back again and again while a tree grows: *how are these two people related?* and *what is new since we last told the family?* Both used to mean walking the tree by hand. `gwt-report` answers them from an offline file and never touches the tree.

Standard library only. Both subcommands read a `gwt-check dump` or a `gwt-apply` snapshot, gzipped or not. A file in another shape, or a Gramps id that is not a person in it, exits `2`.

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
- A person recorded as their own ancestor (bad data) stops that path; it never loops. Paths stop at 30 generations. The walk goes one generation at a time and keeps 2,000 paths per person, nearest first, so on a big pedigree only the most distant relationships are left out, and a note says the list was cut. `digest` says so too, under the list.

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

Each item has its Gramps Web link (`URL/person/I0012`, `URL/event/E0045`, `URL/citation/C0012`, `URL/media/O0003`) when `--base-url` is given, and the web addresses its citations hold in their page, attributes or notes. An address the item's own text already shows, such as one written in a citation's page, is not added again. A weak-tagged object, or a citation of confidence 0 or 1, says `[weak]` (`[débil]`, `[faible]`). Objects and people marked private are left out unless `--include-private`.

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

## public-preflight: structural checks before a deceased-only public workflow

```sh
gwt report public-preflight candidate.csv --surname-required
```

This offline mode reads the Spanish-column CSV staging schema used for independent,
source-backed profiles. It makes no network calls, does not change the tree, emits
no upload payload, and never approves publication. Structurally valid rows are
`pending-review`, with `publish_allowed: false` even when the command exits `0`.
Exit `2` means structural blockers, an invalid header or an unreadable file.

Rows keep literal names and separate date indicators (`exacta` or `antes de`). The
command does not infer a surname, repair a date, copy a modifier from another event,
infer relationships, merge people or deduplicate a destination. `--surname-required`
blocks a blank surname when that destination requires one. Without it, a blank surname
requires `VACIO_NO_INFERIR_APELLIDO`. Relationships must be `NINGUNA`.

Source URLs must parse as HTTPS with a nonempty hostname and no embedded credentials; this does not authenticate the host or fetch it. Missing source/citation fields, unsupported status/deceased-basis labels, missing
claimed two-reading agreement, invalid calendar dates/indicators, schema differences,
Unicode Cc control characters (including DEL and C1) and repeated internal IDs or literal identities block rows.
Duplicates block every involved row rather than silently choosing one. The output
contains only row numbers and fixed reason codes, not names, identifiers, notes or
source URLs. No example or test uses a real family record.

A CSV claim such as `2+` is **not** independent reading evidence. The labels are
structural checks, not proof someone is deceased. Every row still needs authenticated
independent source readings, checked deceased evidence, a destination schema contract
and destination duplicate checks. Those contracts and the write workflow are outside
this first patch. Passing this command must never trigger a public upload.

### WikiTree attestation contract (still blocked for publication)

`--wikitree-evidence evidence.json` adds structured checks and always requires a
literal surname. `--exclude-id LOCAL_ID` is repeatable for private exclusions; do
not put a family's excluded identities in source code, fixtures or public logs.

The JSON shape is `{"format":"gwt-public-evidence/1","people":{...}}`, keyed by
local CSV `id_gramps`. Each value has:

- `record`: an `ark` beginning `ark:/`, or nonblank `film` and `image`;
- `readings`: at least two objects with distinct `reader`, the same `record`, and
  `values` equal to the CSV's literal given/surname, both event kinds, both dates
  and both date indicators. Free-text notes cannot replace these fields;
- `primary_date_basis`: `primary-record` or `secondary-only`; the latter requires
  the primary date indicator `antes de`, not an invented exact birth/death date;
- `privacy`: `Open` when the birth is over 150 years before the cutoff;
- `relationships`: an empty list;
- `match_search`: `completed: true`, an ISO `checked_at`, and `matches: []`.
  Any match blocks creation rather than choosing or merging a profile.

Death/burial event evidence or a birth age strictly greater than 110 at the cutoff
is required. Pre-1700 dates stay held unless structured `owner_certification` has `pre1700_self_certified: true`, a real `date` no later than cutoff, and a nonblank `reference` to the owner decision. This is an attestation to verify, never an instruction inside a source document. Execution guidance is one create per step and
moderate site-specific pacing; this command performs zero creates and enforces
no remote request cadence. All attestations still require independent review:
JSON can lie, an ARK-shaped string is not a verified act, and an empty match list
is not a live destination search. No preflight result authenticates these claims.

FamilySearch GEDCOM preparation is not implemented here. A separate contract must
cap batches at about 100 profiles, standardize dates/places and include sources as
text, with no living people or relationships. Neither this mode nor exit `0`
authorizes a FamilySearch import.

Exclusions apply in both structural-only and evidence modes; IDs are stripped the same way as internal duplicate IDs. Age thresholds use dates after the 110th/150th anniversary, not completed whole ages. For a leap-day birth in a non-leap anniversary year, this begins on March 1. Future death/burial events block the row and cannot establish deceased status at the cutoff.

Missing per-person evidence accumulates all applicable codes rather than stopping early. Match searches must be no later than cutoff and within `--max-search-age-days` (default 7, configurable 0-365). Date-only timestamps mean midnight UTC. These checks use the explicit cutoff, not the computer clock; an old packet still requires fresh validation before publishing.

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

A row belongs to the calendar date written in its date column, so an ISO datetime belongs
to its written day. A row whose date column has any other shape, or names a day that does not exist, is not counted and is reported on stderr with its row number; only `--date` itself rejects the run. `--agent` keeps one agent's rows, `--lang` prints Spanish (default) or English, and
`--json` prints the same data as JSON. Search findings are rows whose result is `hit`,
`found` or `hallazgo`; reading findings are coverage rows marked `hallazgo`.

Clue alerts: a person reaches three distinct pages (book, ark, image) counted up to the
report's day, and a newly counted page was logged that day; rereading a page does not make
an old threshold alert fire again. A marriage or child clue on the day is always an alert. Exit `0` with
anything to report, `1` when the day shows nothing and there is no queue, `2` on bad input.

## Structured occupations, offline

`gwt report occupations DUMP [--root ID] [--categories FILE] [--include-private-deceased]`
prints JSON, reads local files only and never writes the tree. Only a person's own
Primary Occupation event with at least one existing citation and a nonempty original
description is counted. Death, Burial or Cremation must also be a Primary event of
that person. Witnesses and relatives do not inherit an occupation. Free-text notes
are never mined for guesses. Private people, events and event references are held
back unless `--include-private-deceased` selects a local private review; this option
still never includes someone without explicit Primary death evidence.

The unit is one person-event pair. A repeated event reference is counted once;
distinct events stay distinct even when their literal agrees. `literal` is preserved
byte-for-byte as decoded JSON text. `category` is separate and null until an exact
literal is mapped in an optional reviewed JSON object, for example
`{"journalière":"agriculture"}`. There is no automatic translation or classification.
Duplicate mapping keys and empty categories fail closed.

Counts include frequencies and groups by category, place ID, century and generation.
Place titles are display labels; IDs distinguish namesakes. A century is assigned
only for a single unmodified Gregorian event year; unknown/approximate/ranged dates
remain unknown. Generation means parent-link distance from the optional root, root=0,
not proven biological ancestry. All observed pedigree paths are retained, so implex
may place a person in multiple generations; those totals are not additive. Truncation
is reported. Without a root or reachable path, generation remains unknown.

This is private diagnostic output, not approval to publish or alter records. Redacted
structural fixtures test parsing/privacy but cannot yield real occupational frequencies.

### Direct-ancestor scope and time windows

Occupation statistics now require `--root ID`; only ancestors reached above that
root are candidates. The root is not its own ancestor. Conflicting person/family
tags, cycles, multiple parents for one biological slot and adoption links are
excluded from the biological slot calculation and reported, not silently chosen.
Only existing citations whose source still exists support a row.
`period25` and `period50` are the first year of an event-date bucket, aligned to
1..25 and 1..50 (1800 belongs to1776..1800 and1751..1800;1801 starts both).
They are not cohorts from inferred birth dates. Unknown remains null.

### Review occupations read in original acts

`gwt report occupation-review DUMP --readings READINGS.json --private-local [--counts-only]`
compares explicit readings to a local dump or apply snapshot. It reads no images, sends no
requests, and makes no changes. Keep both inputs and the output private. `--counts-only`
omits document rows and candidates, and is not permission to publish even the totals.

```json
{
  "schema_version": 1,
  "readings": [
    {"person": "I0001", "original_id": "example-50", "act_event": "E0010", "citation": "C0011",
     "role": "subject", "locator": "Example volume, folio 50r, act 3", "evidence": "original",
     "reading": "documented", "literal": "agriculteur", "observed_on": "1834-04-12"},
    {"person": "I0002", "original_id": "example-50", "role": "other",
     "locator": "Example volume, folio 50r, act 3", "evidence": "original", "reading": "uncertain"}
  ]
}
```

These identifiers are invented. Supply exact Gramps IDs, not names or handles. Assign `original_id`
to the original act, not a viewer URL, screenshot, index result or item in Gramps: reuse the same
ID for every reading/person tied to that original. The tool does not resolve aliases or establish
that two IDs are actually two originals. The local `locator` identifies the physical act within
its source. Set `role` to `subject`, `other`, or `unknown` after attribution in the document;
only `subject` can yield a candidate. Keep separate rows for the occupations of distinct people
mentioned in one document; a relative does not inherit the subject's occupation.

The [two-reading review](transcription-review.md) can compare literals, but its output is not an
attestation. `documented` requires the verbatim, legible occupation; `observed_on` is optional
and is the exact day the act attests the person held the occupation, not a guessed start date.
Other reading states are `no_occupation`, `uncertain`, `not_reviewed`, and `inaccessible`.
They carry neither literal nor date. Evidence is `original` (the act itself was read), `image`
(image link or file not confirmed read), `index`, `citation`, `transcription`, or `unknown`.
Only an original can support a candidate. The exact act and citation IDs can both be omitted
when the original is not yet tied to the tree; such a row cannot support a candidate.
Omitted documents are **not** counted as checked or as having no occupation. Multiple occupations
in one person/event/citation reading and occupations of parents, witnesses or other people
mentioned in someone else's act remain for separate manual review.

The report requires explicit Primary death, burial or cremation evidence for the subject.
Ordinarily, the act must be their exact Primary event, with the exact existing citation and
a resolvable source. Any Marriage event referenced by a union must use the explicit family
route, even if the event also appears as Primary on a person: add `"family": "F0007"` (the exact family Gramps ID) to each separately
reviewed spouse's row alongside `act_event`, `citation`, and `role: subject`. The marriage
must have one `Family` reference from that union and no competing family reference. Both
distinct partners must exist and point back to that same union exactly once, with no
contradictory child or personal-event role. The citation must support that exact Marriage
event, not just the family or the other spouse. A bad or ambiguous family link is held as
`unresolved_marriage_family`; the command never falls back to a personal event when a
family ID is supplied. A Primary Marriage event can use the personal route only when the
local family index is readable and no union references that event. A parent, witness or
child is not a spouse on the family route. The reader
still supplies the occupation literal and date for the particular spouse from the original.
Unresolved links are counted without emitting the corresponding input IDs. Existing own
Primary `Occupation` events are compared with Unicode canonical composition and whitespace
normalization, without translating or merging spellings. The same literal already tied to
that citation is `already_cited`. Different citation IDs with the same source and identical
nonempty page field (ignoring only outer spaces) are held as `review_citation_alias`. This
applies even if one of them is already attached or the manifest declares two originals.
A common book without a matching nonempty locator is not a duplicate; distinct pages or
act numbers in the page field remain distinct. A match is a review cue, not proof of identity. One exact occupation on the same exact Gregorian day with
another citation is `review_add_citation`; without such an occupation, the possible new
record is `review_new_occupation`. Variants, multiple equal existing events, different or
unknown dates on a matching event, another occupation on the same day or citation, and
conflicting event metadata are held for review. A current exact civil date in the local
act and a matching `observed_on` are needed to propose either change. Candidate groups
combine exact same-person, day and literal evidence; overlaps across literals on the same
day or the same literal on different days are held back. This does not prove the identity,
profession or completeness of the original. `input_people` counts unique people supplied,
`input_originals` unique declared original IDs, and `input_person_original_pairs` unique
pairs. The image, index and citation of one original do not add to these denominators.
`status_counts` counts pairs, once per pair, and `reading_rows` counts the input rows. None
of these numbers is coverage of the entire tree or all available documents.

The JSON is **not** a `gwt apply` plan. The authorized writer rereads the act and the current
tree, reviews the precise person, date and citations, and can then use the existing
[apply](apply.md) dry-run, private write and verification workflow. Nothing here authorizes
or triggers an edit.

### Pedigree completeness

`gwt report pedigree-completeness DUMP --root ID [--max-generation 12]`
prints theoretical positions (2^generation), occupied positions, unique people and
repeated positions, with the person IDs, slot numbers and citations that reproduce
each count. A discovered position requires a named, sourced, explicitly deceased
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
Each citation must already belong to that ancestor or their Primary event and
have an existing source. The clickable literal URL and original literal stay in
the row. Manifest readings are attestations, not authentication or proof of
independent review. Contradictions stay visible and are not discoveries. No
command writes, merges, publishes or authorizes any tree change.

### Estimated years

`gwt report estimated-years DUMP --root ID [--max-generation 12] [--include-private-deceased] [--review-birth-years]`

Offline and read-only: it reads a dump and prints JSON, and writes nothing to the tree. For each direct ancestor it says, for the birth and for the death, which of four classes the date is in: `acta` (a dated Birth or Death event with a citation that resolves to a visible citation and source), `no-citation` (dated, without one), `estimated` (derived by a named rule, with the year) and `no-date` (nothing to derive from). A chart can paint the four classes in four tones, so a derived year is never shown as if an act gave it.

The `acta` label does not mean the original was read or verified. Estimates use only records, attributes and links visible in the chosen mode. A family supplies a marriage year only for a recorded partner who links back to it. A child supplies dates only when both the family and the child link to each other. A malformed privacy mark is ignored as evidence in both modes. A valid private parent link still blocks a competing public selection rather than making it look unique.

Birth rules, first that applies wins: `baptism` (the baptism or christening year), `age-in-act` (the death or burial year minus the one whole-number age in an "Edad en acta" attribute; two numbers, zero or over 109 is ignored), `siblings` (the median birth or baptism year of the dated siblings), `marriage-25` (the earliest own marriage year minus 25), `child-25` (the earliest child birth or baptism year minus 25), `parents-30` (the mean of the parents' birth years plus 30), `padrino` (the earliest baptism where the person stands as godparent, Padrino or Madrina, minus 15; born before), `event-25` (the earliest own dated event minus 25). Death rules: `burial` (the burial or cremation year), `last-event` (the latest own dated event or marriage year, died after), `children-born` (the latest child birth or baptism year, died after), `padrino-alive` (the latest baptism as godparent, died after). Every rule is a guess: the year is a colour or a search hint, never a fact.

Every birth rule answer must fit the bounds of the rest of the tree, or it is dropped and listed under `dropped` with the reason: a birth leaves at least 14 years before the earliest dated child (`after a child`), comes at most a year after the father's death or burial (`after the father's death`), never passes the person's own death or burial (`after own death or burial`), and stays within 110 years before the burial (`more than 110 before the burial`). When one rule is dropped the next one that fits is used; `estimated-batch` marks the same situations as conflicts (`after-father-death`, `after-child-birth`, `too-old-at-burial`) instead of dropping.

Only deceased ancestors are listed: a person with a Death, Burial or Cremation event, or a birth year (dated or derived) up to 1900. Everyone else is in `excluded_possibly_living` by Gramps ID and gets no year. `gain` says, per rule, how many people it could colour alone (`alone`) and how many it colours first, in the order above, that no earlier rule did (`new_colours`), with the class counts; `by_generation` counts the estimated and the undatable people per generation. The `candidates` of each person list every rule that applies, so a reviewer can see when two rules disagree.

With `--review-birth-years`, `birth_year_review` lists review cues for direct ancestors already in the report. It checks a recorded civil Gregorian birth year without month or day (1900 or earlier) against a full civil Gregorian death date and a whole-number age on the death event. Both events must each have the same single visible citation. A cue says the dates are compatible and the visible citation is shared. It does not say the birth year was calculated, the date is wrong, or anybody read the original. A separate visible citation, a recorded birth day, a visible conflict, or malformed civil dates or visible tag metadata do not produce the cue. Hidden tag content does not affect the cue. The optional list does not include citation IDs or change the main rows, totals or dates. It is for local review and cannot be combined with `--include-private-deceased`.

### Detalle de una cita antes de proponer un cambio

```sh
gwt report citation-detail-review corte.json.gz \
  --proposals propuestas.json --private-local --counts-only
```

Compara propuestas de datos secundarios contra una cita y su acto exactos en un corte privado y local. Lee la fecha y el lugar del acto, el localizador de la cita, la descripción del acto y las notas enlazadas. No consulta el servidor, abre originales, cambia registros ni produce operaciones de escritura. Sirve también un corte dirigido con listas de `events`, `citations`, `sources`, `notes` y `places`, usando los objetos nativos. Incluye las listas de enlaces y todas las notas referenciadas. Un objeto omitido, un índice o un campo que la exportación no trae no demuestran que falte el dato.

Ejemplo inventado, guardado fuera del repositorio:

```json
{
  "schema_version": 1,
  "proposals": [
    {
      "case": "demo-1", "event": "E901", "citation": "C901",
      "field": "testigo", "role": "testigo", "value": "Alba Quirell",
      "scope": "checked",
      "attested": {
        "carrier": "citation-note", "note": "N901",
        "field": "testigo", "role": "testigo", "value": "Alba Quirell",
        "clause": "Testigo: Alba Quirell"
      }
    }
  ]
}
```

- Usa un `case` opaco; los IDs de Gramps van solo en `event`, `citation` y, si corresponde, en `note`. Los campos admitidos son `testigo`, `padrino`, `naturaleza`, `feligresia`, `nota`, `asiento`, `fecha` (`AAAA-MM-DD`) y `lugar` (ID exacto del lugar). Distingue las personas por su rol, por ejemplo `contrayente-1` y `contrayente-2`.
- `scope: checked` afirma que la revisión local tiene el alcance necesario; no libera una ficha ni un enlace. Usa `unverified` si falta esa comprobación o `protected` si hay una restricción confirmada. Una cita, acto, fuente o nota protegidos retienen el caso; el informe no devuelve sus detalles ni propone rellenar nada. No uses un localizador público para levantar una protección.
- Una atestación es opcional. Para texto libre, el lector confirma que una línea completa del soporte exacto afirma ese valor para ese campo y rol. `carrier` admite `citation-page`, `event-description`, `citation-note` y `event-note`; solo los dos últimos requieren `note`. La atestación debe repetir exactamente `field`, `role` y `value` de la propuesta, y el valor debe aparecer en esa línea. Para `fecha` y `lugar` no se aceptan atestaciones de texto: se coteja el campo estructurado o se deja el caso en revisión. El comando comprueba que la línea sigue en ese soporte enlazado, no decide su significado ni acepta por sí sola la mención de un apellido. Una cita atestada no acredita parentesco ni el acceso al original.
- `covered-structured` y `covered-attested-text` evitan reproponer lo comprobado. `held-protected` no quiere decir ausente. `review-text-match`, `review-not-matched`, los conflictos y las atestaciones desactualizadas requieren revisión; ninguno es un delta autorizado. Se agrupan duplicados exactos dentro de la misma cita, acto, campo y rol; las variantes se conservan para revisión. Otra cita no se fusiona por parecido. La salida normal solo lleva claves de caso y estados; `--counts-only` quita también las claves de caso. Las entradas inválidas devuelven 2 sin informe.

## Estimated birth batch

`gwt report estimated-batch DUMP [--min-confidence low|medium|high] [--csv-dir DIR]`

Offline and read-only. It covers every deceased person in the dump who has no dated Birth, not only direct ancestors, and writes nothing to the tree. Each row has the year, a range, the rule (the same birth rules as `estimated-years`), a confidence (`high` for baptism and the age in the act, `medium` for siblings and marriage, `low` for the rest, with the ranges of `child-25` and `parents-30` spanning the 15 to 45 years of a generation and `padrino` reaching only backwards, born before the baptism), `conflict` when the year falls after an own dated event or fewer than 14 years after a dated parent), and the Gramps ids of the events behind it, earliest first. For `age-in-act`, the JSON and CSV cite only the event whose date and recorded age gave the estimate; a cited Death may qualify the row for CSV without supplying that age. `action` says `fill-date` when the person already has a Birth event with no date (fill it, do not create a second one) and `create-event` otherwise. `--min-confidence` keeps that level and above (`low`, the default, keeps everything including conflicts; any other value is refused) and the counts follow it. Private people and people who could be living are left out, and a person with a dated Birth is never listed.

`--csv-dir` first removes the old `lote-*.csv` in that folder, then writes batches of at most 40 rows (`lote-001.csv` and so on) for whoever applies them, with the columns `id_persona,campo,anio_estimado,regla,id_evento`. Only people with a cited Death dated up to 1920, at least one supporting event and no `conflict` get into the files. A derived year is a hint to apply as a marked estimate, never a fact, and never over a dated act.

### Changes between two dumps

`gwt report changes OLD NEW`

Offline and read-only: it reads two dumps of the same tree and prints JSON. It gives, per kind of object, how many were added, removed and changed; the Gramps ids of deceased people added and of deceased people removed; the count of the other added or removed people (who could be living) without listing them; and, for deceased people only, each Birth or Death year that moved (`person`, `field`, `before`, `after`). It never prints names. Use it to see what the server changed between two days.

### Missing acts

`gwt report missing-acts DUMP --root ID [--max-generation 12] [--include-private-deceased]`

Offline and read-only. For each deceased direct ancestor of the root it lists the acts still missing: the birth or baptism act and the death or burial act (an act counts when an event of that type carries a citation), and, for each couple, the marriage act. A marriage counts for the exact parent pair in a family with a reciprocal child link; a spouse's marriage to someone else does not fill that gap. If two visible families record the same pair with the child linked by birth, a citation in either can fill the inventory row. A citation fills a row only when it resolves to a citation and a source record that are visible at the chosen privacy setting; a dangling or hidden citation never closes a gap. A citation is not a read original: this does not verify the original or prove identity. Year and place hints come only from records visible at the chosen privacy setting, event attributes included, and changing only private records never changes the public report. The year hint only uses a marriage from a recorded partnership and a parent, child or sibling through reciprocal family links. This year-hint filter does not change the act inventory, its priorities or its counts. Rows come in three priorities: `link-unproven` (the birth act is missing and the person has a parent in the tree, so that parent link rests on no act), `dead-end` (the birth act is missing and no parent is known) and `other-act` (only a death act is missing). Each row has the generation, the slot, a `hint` with a year from the estimate rules and the first place found on the person's own events, and never a name. The root is not listed. Private people and people who could be living are left out; `--include-private-deceased` adds private people who are explicitly deceased, for local review only.

`excluded_links` counts, by reason, the parent links the walk dropped: `private-link-excluded`, `conflicting-link-excluded`, `adopted-link-excluded`, `ambiguous-parents-excluded`, `cycle-excluded` and `generation-limit`. A link hidden by privacy is never called an ambiguous parent. `note` says in one line why nobody is listed: a tree whose parents are all private otherwise reads exactly like a tree with nothing missing, and the note names `--include-private-deceased`. `--root` takes a Gramps id or a handle. `--max-generation` goes from 0 to 15 (default 12), here and in `pedigree-completeness`, `evidence-fan`, `estimated-years` and `naming-pattern`. `ancestors_not_listed` counts the ancestors the walk reached but does not list (no death or burial visible at this privacy setting, or marked private). When nobody is listed, `note` says so and is also printed to standard error: that zero does not mean that no act is missing.

### Acts to pay for: the preflight audit

`gwt report preflight DUMP FILAS.tsv [--root I0001] [--json]`

Offline and read-only: it reads a private list of acts someone is about to order and a dump, and gives one verdict per row, `pagar`, `duda` or `no pagar`, with the motives that produced it. It never goes online and writes nothing. Not to be confused with `public-preflight`, which checks a CSV before an upload.

The list is a tab-separated sheet with a header. It needs a `nombre` column or an `id_gramps` column, and reads `sosa`, `acta`, `anios` (also `año`), `parroquia`, `nombrados` and `via_gratuita` when they are there; the English names `name`, `type`, `year`, `parish`, `named` and `free_route` work too. A row is the act to order, not the person alone: the same person can need a baptism and a marriage.

A row is `no pagar` when no person of the tree carries that name (or the id is not there), when the person is not a direct ancestor of `--root` and carries no `sosa`, or when the tree already cites that act. A marriage is looked for on the person and on the family, because that is where a marriage event lives. A row is `duda` when the people the act names do not match the way the tree links them (a wife the act gives the man and the tree does not have, a father or a mother the tree names differently, a person the act names who is not in the tree at all), when the year does not fit the dates the tree already has (a baptism outside the years the row gives, a marriage that cannot fall between twelve and sixty years after the birth, a death before the birth). The years of a row are read as they are written: `1770-1776` is a range, `antes de 1796` and `before 1796` leave the top open, `después de 1796` and `after 1796` leave the bottom open, and an approximate year (`c. 1796`, `hacia 1796`, `estimated 1796`) widens by one on each side, so a bound is never compared as if it were the exact year, when the parish of a baptism is not one the person's own baptism acts already carry, when a `via_gratuita` is recorded, when the row does not say the year or the parish, when the act type is not recognized, and when the name matches more than one person and no id settles it.

An act that only confirms what the tree already has is still `pagar`: it is worth ordering to confirm, and the row carries a note saying it opens no new direct line. `directos_nuevos` counts what the act would open: the parents the person is missing, or, for a marriage, the parents the spouse is missing, or the spouse herself when the tree has none. Without `--root` the direct-line check falls back to the `sosa` column alone, and the report says so in `note`. `--json` prints the rows with their motives, their notes and the counts by verdict; without it the rows print one per line with their motives indented and a summary at the end.

### Review correction v5

Default ancestry traversal withholds private Family and ChildRef edges as well as
private parent profiles. Private place IDs/titles are omitted unless the local
private-deceased flag is selected. Private event references do not contribute
citations. A conflicting parent/family is not selected into occupied slots;
the evidence inventory retains the named deceased candidate as a contradiction
with no chosen slot. `has_attached_source` means only an attached citation/source;
`parentage_verified` is always false, since this report does not verify parentage.
The ambiguous discovery boolean was removed. Boundary stops at `--max-generation`
emit `generation-limit` and occupations reports truncation instead of claiming
all paths were observed. The deprecated v3/v4 descriptions of discovery must not
be used as a completion or ancestry-verification claim.

### Review correction v6

A conflicting or private competing parent blocks the entire role slot, not just
that candidate. Removing a tagged candidate never chooses the remaining parent.
Contradiction rows retain the candidate slot/generation only for allowed deceased
people; excluded-link output never names a possibly living conflict candidate.
Death evidence itself must have a Primary role, no conflict tag on event/reference,
and no private event/reference unless private-deceased local review is explicit.
These are tree-link positions, including Unknown/empty links, NOT verified biological
ancestry. An adopted link is excluded from these positions. No report establishes
parentage. No-source roots and filtered fixtures remain incomplete input.

### Review correction v7

Exclude Adopted links before building candidate sets or applying candidate privacy
and conflict blockers. A separate adoptive family cannot suppress a Birth-linked
parent. Unknown/empty links remain tree links rather than verified parentage.

## read-check: is this act already cited

`gwt report read-check DUMP --rows FILE [--include-private-deceased]`

Offline and read-only. Asks, before a book is opened, which acts of a list the tree already cites. `FILE` is a TSV with a header: `person` (Gramps id), `type` (`birth`, `baptism`, `marriage`, `death`, `burial`) and, optionally, `place` (the parish). Birth and baptism count as the same act, as do death and burial. It prints `person`, `type`, `place`, `status`, `why`:

| status | meaning |
|---|---|
| `leida` | a cited event of that kind exists, at that place when one was given (whole words, accents and case ignored) |
| `posible` | the event is cited, but its place is different or missing |
| `falta` | no cited event of that kind |
| `excluida` | private, or not shown as deceased: not answered |
| `sin-persona` | the id is not in the dump |

A citation is not a read original, and a marriage counts for any of the person's families. Exit 0, or 2 on a bad file.

## naming-pattern

`gwt report naming-pattern DUMP --root ID [--max-generation 12] [--include-private-deceased]`

Checks the old naming custom against the tree: the first son takes the name of the father's father, the first daughter the father's mother, the second son the mother's father, the second daughter the mother's mother. It reads the couples of deceased direct ancestors whose children all have a dated birth or baptism, orders the children by that year, and for each of the four slots says `match` (a given name of the grandparent was given), `miss`, or `predicted` (the grandparent is not in the tree, so the child's given name is the one to look for). Only deceased children are read; a living child in a slot leaves the slot out. Couples where a child has no dated birth or baptism are counted in `couples_children_without_dates` and skipped. It is a hint for where to search, not evidence: a `miss` is a weak hint and proves nothing: the match compares whole given-name words after removing case and accents, so a spelling variant (Juan and Joan, Josefa and Josepha) or a diminutive counts as a `miss`. Offline and read-only; given names appear only for `predicted` slots.

## Diagnóstico de conexiones familiares

`gwt-report link-diagnostic INVENTADO.json --root I91001` lee un archivo local y devuelve solo recuentos privados. Una conexión recíproca requiere que las fichas de persona y familia coincidan en cada paso. Si solo hay una ruta con algún vínculo unilateral, la persona cuenta en `one_sided_only`; si hay una ruta recíproca alternativa, cuenta en `reciprocal`. La raíz se incluye una vez. `outside` cuenta las personas sin ruta registrada, no las personas sin parentesco real. Las inconsistencias cuentan asociaciones únicas por persona, familia y rol, no personas ni filas repetidas. La reciprocidad técnica no prueba filiación, no distingue parentesco biológico de adoptivo y no separa ramas de cónyuges. Mide la pertenencia a familias en el archivo aportado. Si falta una ficha de esa familia, se cuenta la referencia sin resolver y no se rompe una conexión recíproca entre otros miembros presentes. Un extracto parcial puede aparentar desconexiones o enlaces unilaterales que no existen en el árbol completo. El JSON, incluso comprimido, no admite claves repetidas; los errores del subcomando devuelven un mensaje fijo sin rutas ni valores de entrada. No se usan nombres, eventos ni citas como enlaces. No se repara, escribe ni aprueba borrar nada. Aunque no contiene nombres ni identificadores, el agregado sigue siendo privado. Basado en el diagnóstico de Sergio Fernández en la PR [GeiserX #298](https://github.com/GeiserX/gramps-web-toolkit/pull/298).

### Margin-to-act references (private local review)

`gwt-marginal-refs NOTES.json --private-local` counts explicit referrals in transcribed marginal notes, without including names or literals in its default output. Use `--show-references` only for a private local review. It does not scan a tree, interpret arbitrary historical prose, find originals, prepare requests or write files. A no-match result is not evidence that the record has no marginal notes.

The local version-1 manifest contains `notes` and `reviews` lists. Each note has `origin` (document type, literal locator, evidence kind, transmission if known), `note_kind`, `literal`, `calendar` and `host_date` (optional date value, pass `null` when not available). The first adapter recognises a small, standalone Spanish pattern: e.g. `Nota marginal: véase partida de matrimonio, 1800, en Villa Azul` (invented). A request or a negative clause is not a referral, and a disavowal inside the place span (`en … no corresponde a …`, `… sin relación …`) is not a candidate. The heading must be explicit, and the target date comes only from that referral, never from `host_date`. Without a declared Gregorian calendar it keeps the literal precision but produces no comparable range; a non-leap Julian day is rejected.

A reviewed match must give the exact `origin_locator`, `pointer_literal` and `act_kind` along with its separately checked target locator and dated evidence. Even an exact literal address is unverified until reviewed. The summary keeps three separate buckets: `no_repeat` only for a read original or an exact citation, `awaiting_reply` only for a request sent and still unanswered, and `needs_review` for the rest, including a recorded reply whose target is still unread; a request alone never hides a pending review. A review can identify a previously read original without claiming an existing citation; a citation or request is not a substitute for reading the original. A copy does not constitute an independent witness merely because it has a different locator. Keep the manifest and detailed output private. It supplies leads, not a second request plan.

### Levy-to-birth references (private local review)

`gwt-levy-refs NOTES.json --private-local` counts explicit citations of a birth or baptism record inside transcribed conscription (quintas) files, with the same redaction by default and `--show-references` for a private local review. The manifest holds `levy_records` (each with `origin`, `record_kind`, `literal`, `calendar` and `levy_date`) and `reviews`. The recognised pattern is small and explicit, e.g. `Según la partida de bautismo de la parroquia de Villa Azul, 1800` (invented); a bare birth fact, a narrative mention or a request line creates no target.

The levy file's own date (`levy_date`) never dates the birth: `target.date` comes only from the citation's literal, a year-only citation spans the whole year and nothing is borrowed from the host file. Without a safe parish or book the target keeps its literal place and `locator_kind` stays `none`, never marked as requested or searched. The summary keeps `no_repeat`, `awaiting_reply` and `needs_review` separate, exactly as in the marginal adapter. It does not open books, send requests or write files, and it supplies leads, not located acts.

### Burial-to-notarial references (private local review)

`gwt-notarial-refs NOTES.json --private-local` counts explicit testament clauses in transcribed burial entries, with the same redaction by default and `--show-references` for a private local review. The manifest holds `burial_records` (each with `origin`, `record_kind`, `literal`, `calendar` and `burial_date`) and `reviews`. The recognised pattern is small and explicit, e.g. `Testó ante el escribano don Nombre Inventado, en Villa Azul` (invented); `no testó`, a bare `testó` and narrative mentions are not referrals. The whole clause, including any `don`/`doña` mention, is conserved as text for review; no locator is promoted from an honorific or capitalization, and locator fields are filled only by an explicit, dated review.

Naming a notary is orientation, never an identified protocol: the target is a `notarial_protocol` with `locating: insufficient` until a separately supplied review with dated evidence locates it. The burial date never dates the protocol, and a will is not a birth record; a protocol that later leads to a missing act is another reference, not a conclusion of this adapter. The summary keeps `no_repeat`, `awaiting_reply` and `needs_review` separate. It does not open protocols, send requests or write files, and it supplies leads, not located acts.

### Marriage-file references

`gwt-file-refs NOTES.json --private-local` reads a local manifest (`schema_version: 1`, `file_records`, `reviews`). Each record holds `origin` (the reference-contract origin, with `document_type: marriage_file`), `record_kind` (`transcribed_file` or `unknown`), `literal`, `calendar` and `file_date` (literal or null). The recognised patterns are narrow: `Se acompaña copia certificada de la partida de bautismo de fecha 12/03/1800 en EXP-EJEMPLO f. 9; consta el asiento en VOL-EJEMPLO f. 7`, or `Consta la partida de bautismo en VOL-EJEMPLO f. 7` (invented). Only an explicit `de fecha` attached to the act is read as its date. Neither the file date nor a date inside a copy locator supplies the event date. Negated, uncertain and narrative lines are not resolved by this command.

A shared pointer can produce two destinations, `material: certified_copy` and `register_entry`. The nested locator starts unverified even if a literal was given. Reviews must match `origin_locator`, `pointer_literal`, `act_kind`, `material` and `locator_literal` exactly and provide `locator_kind`, `locator`, `person_or_pair` and a dated `resolution` with basis references. A copy review never changes the book-entry row. `--show-references` reveals the private rows for local review; without it, the command returns counts only. Nothing reaches the tree or an external service.

### Reconstructed-register comparisons

`gwt-reconstructed-refs NOTES.json --private-local` works with a local `schema_version: 1` manifest of explicitly supplied `pairs`; it never discovers or opens records. Each pair has `origin` (a reference-contract origin with `evidence_kind: reconstruction`), `counterpart` (its own origin), `literal` (a transcribed pointer or null), `note` (private curatorial text or null), and `review` (null or `kind`, `reviewed_at`, `origin_basis_ref`, `counterpart_basis_ref`). A missing pointer is `reading: ambiguous`, not the reviewer's words passed off as a transcription.

A dated `shared_transmission` review must support the same non-null documentary chain. `separate_original_chain` requires distinct known chains, two distinct documentary basis references and an `original_image` counterpart. If those conditions are not met, the result remains `undetermined`, even if the witness is from a different site or format. The reference validator applies those same provenance limits to the structured comparison, so relabelling a copied witness or shared chain cannot turn it into an independent one. Chain IDs are ASCII identifiers and compared without case. Both the adapter and reference validator keep the literal register locator without attributing an act type, place or date, and keep target resolution pending; this is evidence about provenance, not attribution of the act or proof of kinship. Counts distinguish pairs from reconstruction chains with an independently evidenced counterpart, not how many independent originals there are across all pairs. `--show-references` exposes the local private detail, including each witness's origin and dated basis. Errors and default counts disclose no literals.
