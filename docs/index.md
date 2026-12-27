---
title: "Gramps Web tools for AI genealogy research agents"
description: "Command-line tools that let AI agents research a Gramps Web family tree while a judge decides and one writer applies the changes, with backups."
hide:
  - navigation
---

# gramps-web-toolkit { .gwt-visually-hidden }

<p align="center">
  <img src="images/banner.svg" alt="gramps-web-toolkit banner" width="100%">
</p>

<p align="center">
  <a href="https://github.com/GeiserX/gramps-web-toolkit/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/GeiserX/gramps-web-toolkit/ci.yml?branch=main&style=flat-square&label=CI"></a>
  <a href="https://github.com/GeiserX/gramps-web-toolkit/blob/main/LICENSE"><img alt="License: GPL-3.0-or-later" src="https://img.shields.io/github/license/GeiserX/gramps-web-toolkit?style=flat-square"></a>
</p>

---

**gramps-web-toolkit** is a set of command-line tools for running AI research agents against a family tree in [Gramps Web](https://www.grampsweb.org) without letting them write guesses into it. Agents research in parallel and never touch the tree; a verifier checks each finding against its source, a judge decides, and one writer applies the rulings with a backup before each block and a whole-tree check after it. Each tool fixes a failure we hit while running about 30 research rounds over two trees of roughly 10,000 people each.

The toolkit works for genealogy in any country. `gwt-spanish-poller` and some `gwt-fetch` sources are Spain-only, and their pages say so.

<div class="grid cards" markdown>

-   :material-download: **[Getting started](getting-started.md)**

    ---

    What each tool needs, how to install it, and a first dry run against your tree.

-   :material-sitemap: **[The research pipeline](pipeline.md)**

    ---

    How agents, verifiers, a judge and a writer share one tree.

-   :material-shield-check: **[gwt-apply](apply.md)**

    ---

    Applies a change list, reads before every write, and stays dry-run until you pass `--apply`.

-   :material-alert-octagon: **[Hard-won lessons](hard-won.md)**

    ---

    Every failure that cost us time, data or an account, and the rule that followed.

</div>

## Get started

- [Getting started](getting-started.md): requirements, install, connecting to a tree, a first run.
- [What the toolkit already does](what-exists.md): find your task, get the command, before writing a script.
- [The research pipeline](pipeline.md): who researches, who verifies, who decides, who writes.
- [The autonomous research loop](agent-loop.md): the queue, leads, ledger, gate and cache wired into one loop an agent runs on its own.
- [Agent quickstart](agent-quickstart.md): one page for an agent that reads records: get the tools without installing, ask the tree "is this person already there?" in one call, and which command answers what.

## Tools that read and write the tree

- [gwt-act](apply.md#build-a-list-from-one-act): turns a transcribed record into a proposed change list for `gwt-apply`.
- [gwt-apply](apply.md): applies a JSON Lines change list, reads before every write, skips what is already there.
- [gwt-check](check.md): reads the whole tree and reports orphans, dangling links, broken pointers, likely duplicates, dates that contradict each other and what changed.
- [gwt-import-excel](import-excel.md): turns a research workbook into a change list for review.
- [gwt-leads](leads.md): reads a tree dump offline and ranks its gaps as queue tasks.
- [gwt-novelty](novelty.md): says whether a finding is already in the tree, in conflict with it, or new, from a dump, offline.
- [gwt-geneanet](geneanet.md): reads saved Geneanet index pages as records and compares them with the tree, offline.
- [gwt-trees](trees.md): plans per-person searches on the big shared trees (Geneanet, WikiTree, MyHeritage, FamilySearch), one row per person, site and surname variant, offline, and judges the saved results (`consta` when a supplied hit matches the person in another tree, `dudoso` when doubtful, or `nuevo` when no supplied hit matched).
- [gwt-graves](graves.md): reads saved Find a Grave and BillionGraves pages as a graves table, matches names, finds gaps and exports candidates for `nuevo`, offline.
- [gwt-coverage](coverage.md): a shared log of the book images already read, written before moving on.
- [gwt-noise](noise.md): sorts surname hits into noise and worth a deep re-read, from rules the researcher writes once, and keeps families apart.
- [gwt-vocab](vocab.md): lists each book's distinctive words from a sheet of acts, so an agent searches with the scribe's own vocabulary.
- [gwt-doubts](doubts.md): one reading sheet per image with only its doubtful words, so a review opens each image once and checks only what is marked.
- [gwt-clues](clues.md): a running register of clues about a person or couple across books, with an alert at a threshold.
- [gwt-sosa](sosa.md): checks the Sosa numbers of a tree against the rule (father 2n, mother 2n+1, even men, odd women) and against numbers assigned elsewhere.
- [gwt-fan](fan.md): a fan chart (SVG) of the direct ancestors of a person: one colour per grandparent line, new ancestors in amber, gaps in grey, its own legend and counts, and a version for a phone.
- [gwt-warn](warn.md): incoherences of a tree: cycles, a child born before a parent, parents too young or too old, a death before the birth, a birth after a parent died, probable duplicates.
- [gwt-ad37](ad37.md): the addresses and double-page crop boxes for the public viewer of the Indre-et-Loire archives, with its method and limits.
- [Tours, Sainte-Croix 1701-1782](tours-sainte-croix.md): how to find a person in that parish through its alphabetical table, step by step, and how to reach the act.
- [gwt-couple](couple.md): how two people, or the spouses of every family, are related: cousin degree, generations removed, common ancestors and the inbreeding coefficient of a child.
- [gwt-negative](negative.md): whether a "not found" is `firme` (firm) or `PARCIAL` (partial): only a search that read the acts, named the surname variants and left nothing uncovered is firm.
- [Book sheet: Santomera baptisms 1835-1844](book-santomera-bautismos-1835-1844.md): route in FamilySearch, image-to-date calibration, viewer mechanics and the known limit for one book.
- [gwt-independent](independent.md): how many independent acts stand behind a hypothesis; two profiles of the same wedding count once, index-only groups are marked as not proven.
- [gwt-kinship](kinship.md): labels relatives and checks readings against a local family graph.
- [gwt-variant-queries](variant-queries.md): turns alternative spellings into a search plan.
- [gwt-siblings](siblings.md): when an ancestor's baptism is in a restricted book, the weddings, deaths and children's baptisms of the siblings to look for, in open books. Offline, ids only.
- [gwt-lugar](lugar.md): for direct ancestors with no place of birth, the places where their children, spouses and brothers and sisters were born, as a clue for where to look. Offline, read-only.
- [gwt-lugar-fuentes](lugar-fuentes.md): the places that the citations and notes of an ancestor's relatives already write down but the tree has not loaded. Offline, read-only, no living people.
- [gwt-georef](georef.md): coordinates for the places of the tree that have none, proposed from a shared parish register. Offline, read-only, never invents a coordinate.
- [gwt-targets](targets.md): from a list of ids, who still needs the marriage act searched, and the spouse to look for. Offline, read-only, no living people.
- [Spelling variants](variantes.md): two helpers in `cross/variantes.py`: tell the same name, a spelling variant and a new name apart, and keep a per-shelfmark cache of readings. A hint only, never merges people. Not yet wired into `gwt-fulltext nuevo`.
- [gwt-consulta](consulta.md): ask a dump whether a person, a couple or a surname is already in the tree, with the acts cited, before searching anywhere. Offline, read-only, possibly living people reduced to their id.
- [gwt-dupes](dupes.md): list pairs of people in a dump that may be the same person entered twice (same name, births within 3 years, one link). Ids only, no living people, merges nothing.
- [gwt-fulltext](fulltext.md): prepare a search by film and phrase, then check a saved transcript for doubtful readings offline.
- [gwt-collapse](collapse.md): ancestors who appear more than once in a person's ancestry, with their Sosa numbers and generations.
- [gwt-sponsors](sponsors.md): repeated godparent pairs and sibling groups, with the year gaps, across the acts of a book.
- [gwt-deaths](sponsors.md#gwt-deaths-bound-a-parents-death-from-the-childrens-weddings): the latest wedding that names a parent without a death mark and the earliest that marks them dead, from the weddings of their children.
- [gwt-grandparents](sponsors.md#gwt-grandparents-marriages-to-look-for-from-the-grandchildren): the marriages of the grandparents to look for, from baptism rows that name them.
- [gwt-contradict](sponsors.md#gwt-contradict-where-two-readings-disagree-about-the-same-grandparent): the readings of the same grandparent that differ between the baptisms of siblings, with the words that differ and the images to read again.
- [gwt-dispensas](sponsors.md#gwt-dispensas-find-dispensations-and-kinship-impediments): the dispensations and kinship impediments written in a sheet of acts, with their degrees.
- [Archives catalogue](archives.md): where records are kept in about 80 countries, for `gwt-leads --archives builtin:CC`.
- [gwt-report](report.md): explains relationships, traces family links to a root and summarizes changes between snapshots.
- [gwt-geocode](geocode.md): coordinates for the places events use, in any country, as a change list for gwt-apply.
- [gwt-run](run.md): one change list through backup, dry run, apply, verify and check, in one command that goes on where it stopped.
- [gwt-import-dna](import-dna.md): turns the DNA match lists a testing site lets you download into a change list for Gramps Web's DNA view.
- [gwt-lint](lint.md): checks a change list against the tree before it is applied: scope, protected and living people, overlap with other lists, weak claims; every rule proves it can fail.
- [gwt-import-gedcom](import-gedcom.md): a GEDCOM file as a change list for review, with anyone already in the tree held for a decision; audit, split, and export with living people anonymized.
- [gwt-corpus](corpus.md): search everything already downloaded before going back to a site, and cross a book or gazette with the tree.

## Research tools

- [Working back from tree tips](puntas.md): starts with the last documented couple on each branch.
- [gwt-gaps](gaps.md): counts unfilled pedigree positions in each generation.
- [gwt-ventanas](ventanas.md): narrows a birth window using ages from other records.
- [gwt-cross](cross.md): compares a downloaded name index with a local tree.
- [gwt-trios](trios.md): extracts names of parents and spouses from burial transcripts.
- [gwt-fiel](fiel.md): checks individual fields against the text around a match.
- [gwt-fsrestrict](books.md#gwt-fsrestrict-which-books-familysearch-will-not-show): the shared register of FamilySearch books and a warning when a needed book is restricted.
- [gwt-queue](queue.md): what to search next, handed out to lanes, with leases and back-off.
- [gwt-lease](queue.md#gwt-lease-one-browser-many-lanes): a pool of browser turns shared by priority, with a yield mark and a pause lock.
- [gwt-ledger](ledger.md): the shared "already searched" ledger, so lanes stop repeating negative searches.
- [gwt-request-plan](request-plan.md): a private offline checklist joining missing acts, catalogue leads and reviewed archive correspondence, without sending anything.
- [gwt-hipotesis](hipotesis.md): hypotheses in the tree: list them with their evidence and write `gwt-apply` change lists (for review and application) to load them tagged or promote one when its act is read.
- [gwt-blog](blog.md): from a find sheet to a draft post marked `BORRADOR` (draft), with a crop and citation enforced for every reading and the privacy filter before anything is written; never publishes.
- [gwt-padron](padron.md): turn a census page into search leads: a birth window per member and a marriage window per couple, crossed with the acts already transcribed.
- [gwt-fsindex](fsindex.md): query an exported index by the parents: the couple's indexed children in date order, the gaps where a child is probably missing, and sibling dates under nine months apart flagged.
- [gwt-books](books.md): which image of an unindexed register to open next, from the dates already seen. Offline, never fetches.
- [gwt-viewmap](film.md#gwt-viewmap-a-book-that-is-not-one-chronological-series): the view-to-year map of a book whose sections run in different directions, with the next view to open. Offline.
- [gwt-atlas](film.md#gwt-atlas-which-images-of-a-film-cover-a-year): the shared film atlas: which image range of a film covers a year. Offline.
- [gwt-dates](dates.md): French Republican dates and old-style months (7bre) converted by calculation. Offline; [gwt-calendario](dates.md#gwt-calendario-liturgical-feasts-by-calculation): liturgical feasts by a computed Easter, Spanish and French names.
- [Military records](military.md): where conscription, decoration and war-death records are, and how to write a `matricule` card for `gwt-acts`.
- [FamilySearch viewer notes](familysearch-viewer.md): image references and partial readings.
- [gwt-acts](acts.md): checks act cards before anything is written and says whether the person is already in the tree. Offline.
- [gwt-sheet](acts.md#checking-a-whole-marriage-sheet-gwt-sheet): checks a marriage transcription sheet for missing cells, bad dates and repeated acts. Offline.
- [Finding church and civil registers](finding-registers.md): public sources for Spanish parish registers, French civil registers and Chilean church, civil and notarial records, and how to record what you find.
- [Research method for Spanish registers](spain-research-method.md): the order of work, reading by image, and what to record.
- [France: indexed registers](france-registers-indexed.md): which French parish and civil registers are online and which indexes cover them, with the spellings to search them under.
- [gwt-rank](rank.md): orders record-search results by how well they fit a person, and never hides a row.
- [gwt-fetch](fetch.md): archive images and text without a browser: IIIF, Europeana, and Spanish sources.
- [gwt-surname-clusters](surname-clusters.md): offline surname search suggestions with literal spellings, provenance and explicit ambiguity, requiring human review.
- [gwt-mh](myheritage.md): MyHeritage records through a signed-in browser, on a free or a paid account.
- [gwt-read](read.md): record search and records on FamilySearch (with your own session token) and PARES, index search on Genae, and a name in the BOE and Gaceta de Madrid, slow and cached by default; and INSEE's French deaths files, read offline.
- [gwt-read sources](sources/index.md): every site gwt-read reads, its canary controls, and how to add one.
- [External endpoints tried](endpoints.md): one row per outside address someone tried: what was opened, the result, the date and who.
- [gwt-rawstore](rawstore.md): source images in an S3-compatible bucket, a small manifest in git.
- [ocr-bench](ocr-bench.md): scores OCR, HTR and LLM readings of the same pages on the names they recover.
- [gwt-spanish-poller](spanish-poller.md): watches Spanish civil-registry requests and the DEHú inbox, read-only.
- [Rodeos](rodeos.md): the ways round a record you cannot read, one row per route that worked: what it gives, what it never gives, and the pattern to repeat it.

## Safety and pacing

- [gwt-access](access.md): records how to consult each archive.
- [Parish and year coverage](access-coverage.md): checks access claims in a local table.
- [Ledger source sheets](source-sheets.md): describe how to record a search at each source.
- [gwt-batch](batch.md): plans lookups for tasks that are due.
- [Archive requests](archive-requests.md): covers preparing a request and recording the reply.
- [gwt-ruta](ruta.md): selects an archive from your directory and checks when to contact it.
- [Hard-won lessons](hard-won.md): the failures behind the rules, and the rules.
- [gwt-gate](gate.md): one request pace shared by every agent on a machine, which backs off on a block.
- [gwt-fscache](fscache.md): an on-disk HTTP cache for rate-limited genealogy APIs.

## Development

- [Development](development.md): tests, building this site, and the rules for a change.
- [Shared rules and locales](rules.md): one rule for who may be living, name folding and date reading, and a word table per language.
- [Repository tidy report, 2026-12-25](tidy-repo-report-2026-12-25.md): what the maintenance sweep changed, the guards it added, and the decisions still open.
- `vueread/` (`gwt_vueread`): import-only Python library packaged in the wheel for AD41 viewers and image montages (no CLI).

## Useful tools & discounts

Looking for encrypted off-site storage for your tree and archive documents, or hosting for Gramps Web (up to 20% off a VPS, $20 credit on Railway)? See [Tools & Discounts](tools.md).

## Offline evidence review

- [Evidence rules](lint-evidence.md): compare claims in a change list with saved records.
- [act-packet](act-packet.md): review-only evidence and completeness checks; no network or tree writes.
- [pagination-audit](pagination-audit.md): review-only evidence and completeness checks; no network or tree writes.
- [genae-act-link](genae-act-link.md): review-only evidence and completeness checks; no network or tree writes.
- [transcription-review](transcription-review.md): review-only evidence and completeness checks; no network or tree writes.

## Offline maintenance checks

- [Isolated restore](isolated-restore-bootstrap.md): describes how to rehearse a restore on a disposable instance.
- [Queue audit](queue-audit.md): review schema, dependencies and stale queue work without changing the queue.
- [Install doctor](install-doctor.md): static packaging checks; uncertain dynamic targets remain UNKNOWN.
- [Retry-After proposals](retry-after.md): parse server hints offline without sleeping or changing live gate state.

## License

gramps-web-toolkit is released under the [GPL-3.0-or-later](https://github.com/GeiserX/gramps-web-toolkit/blob/main/LICENSE) license.
