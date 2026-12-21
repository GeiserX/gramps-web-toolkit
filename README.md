<p align="center">
  <img src="docs/images/banner.svg" alt="gramps-web-toolkit banner" width="100%">
</p>

<h1 align="center">gramps-web-toolkit</h1>

<p align="center">
  <a href="https://github.com/GeiserX/gramps-web-toolkit/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/GeiserX/gramps-web-toolkit/ci.yml?style=flat-square&label=CI" alt="CI"></a>
  <a href="https://geiserx.github.io/gramps-web-toolkit/"><img src="https://img.shields.io/badge/docs-site-e8b04a?style=flat-square" alt="Docs"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/GeiserX/gramps-web-toolkit?style=flat-square" alt="License"></a>
</p>

gramps-web-toolkit is a set of command-line tools for running AI research agents against a family tree in [Gramps Web](https://www.grampsweb.org) without letting them write guesses into it. Each tool fixes a failure we hit while running about 30 research rounds over two trees of roughly 10,000 people each. The [pipeline design](docs/pipeline.md) and [every trap it taught us](docs/hard-won.md) sit next to the code.

The toolkit works for genealogy in any country. One module, `spanish-poller`, is Spain-only: it watches the Spanish Ministry of Justice sede and the DEHú notification inbox. In `gwt-fetch`, `iiif` works with any IIIF archive, while `digibib`, `gazeta` and `geo` cover Spanish sources and `europeana` searches every provider in any country (`--provider Hispana` narrows it to Spain).

## Quick start

Watch the toolkit refuse a duplicate in two minutes, with no server. The tree in `examples/` is a snapshot of 30 invented people, and `changes.jsonl` adds a wife and a son for Tomás Ortega Sanz, but adds Tomás again as a new person although he is already in the tree.

<!-- quick-start:begin -->
```bash
git clone https://github.com/GeiserX/gramps-web-toolkit
cd gramps-web-toolkit
pipx install .                    # Python 3.11+, macOS or Linux; every Python tool, needs only requests
cd examples
gwt check selftest                # plants every kind of error in a made-up tree and finds each one
gwt apply changes.jsonl --snapshot tree.json.gz --log /tmp/gwt-demo.jsonl         # refused: Tomás is already I0008
gwt apply changes-fixed.jsonl --snapshot tree.json.gz --log /tmp/gwt-demo.jsonl   # uses I0008: the plan goes through
gwt check check tree.json.gz      # the whole tree, offline
gwt leads --root I0001 --limit 10 tree.json.gz   # the gaps to research next, Lucía's ancestors first
```
<!-- quick-start:end -->

`./demo.sh` in `examples/` runs the same commands and checks each exit code. Nothing above writes to a tree: without `--apply`, `gwt apply` only prints the plan. Run `gwt` to list its subcommands. Additional research tools have standalone `gwt-<tool>` commands. `gwt mh` needs the `mh` extra (`pipx install '.[mh]'`) and a Chrome it reaches over CDP. `gwt-spanish-poller` needs Node 18+ and Playwright and is not in the package. Install the published package with `pipx install gramps-web-toolkit`. [Getting started](https://geiserx.github.io/gramps-web-toolkit/getting-started/) connects the tools to your own tree.

For an AI agent, `npx skills add GeiserX/gramps-web-toolkit --skill gramps-web-toolkit` installs a skill that teaches it the safe order of steps and the traps; [Getting started](https://geiserx.github.io/gramps-web-toolkit/getting-started/) has the other ways to install it.

## What is in the box

Writing to the tree, always through a reviewed change list:

- `gwt-act` turns a transcribed record into a proposed change list
- `gwt-apply`: applies a JSON Lines change list to a tree, reads before every write and skips what is already there
- `gwt-lint`: checks a change list against the tree before it is applied, with rules that each prove they can still fail
- `gwt-run`: takes one change list through backup, dry run, apply, verify and check in one command, and goes on where it stopped
- `gwt-import-excel`: turns a research workbook into a change list for review
- `gwt-import-gedcom`: turns a GEDCOM file into a change list for review
- `gwt-import-dna`: turns a DNA match list into a change list for review
- `gwt-check`: reads the whole tree after an apply and reports orphans, dangling links, duplicates and dates that contradict each other
- `gwt-blog` checks a draft for private details before publication
- `gwt-install-doctor` checks whether the package includes its commands
- `gwt-report` explains relationships, traces family links to a root and summarizes changes between snapshots
- `gwt-geocode`: puts coordinates on the places a tree's events use, as a change list for `gwt-apply`

Knowing the books before opening an image (all offline):

- `gwt-books`: which image of an unindexed register to open next, from the dates already seen
- `gwt-book-queue`: for each act still missing, which book covers its year and which image to open next; name indexes and transcriptions first
- `gwt-book-gaps`: the years of a place and kind that no book covers, with a coverage map by decade
- `gwt-fsrestrict`: the shared register of FamilySearch books and their access; says whether the book you need is restricted
- `gwt-sweep`: walk a whole register in small batches with a checkpoint and a pause lock
- `gwt-film`: which image of a filmed register shows the folio an index points at
- `gwt-sheet`: checks a marriage transcription sheet for missing cells, bad dates and repeated acts

Reading aids, so an image is opened once (all offline):

- `gwt-acts` validates transcribed records against a local tree
- `gwt-act-packet` ties each reading to an image, a crop and a citation
- `gwt-transcription-review` compares two readings of one image
- `gwt-trios` extracts names of people, parents and spouses from burial transcripts
- `gwt-fiel` compares each transcribed field with the text around it
- `gwt-contradict` flags inconsistent readings of the same grandparents
- `gwt-genae-act-link` turns index entries into a checklist for finding the original record
- `gwt-graves` turns saved gravestone pages into a table
- `gwt-fsindex` looks up parents in a local index
- `gwt-owc` reads catalogue and viewer references
- `gwt-viewmap` maps register sections and years to image numbers
- `gwt-atlas` finds the images that cover a year in a film atlas
- `gwt-vocab`: each book's distinctive words, so an agent searches with the scribe's own vocabulary
- `gwt-doubts`: one reading sheet per image with only its doubtful words
- `gwt-noise`: sorts surname hits into noise and worth a deep re-read, from rules the researcher writes once
- `gwt-clues`: a running register of clues about a person or couple, with an alert at a threshold
- `gwt-coverage`: a shared log of the book images already read
- `gwt-surname-clusters`: offline literal alias suggestions from human-maintained surname clusters

Ways round a record you cannot read (all offline):

- `gwt-lugar` suggests birthplaces from relatives' records
- `gwt-lugar-fuentes` finds place names in citations and notes
- `gwt-georef` suggests coordinates for places missing them
- `gwt-targets` lists outstanding marriage searches
- `gwt-padron` groups census rows into households and proposes searches
- `gwt-hipotesis` records hypotheses for review
- `gwt-negative`: says whether a "not found" is firm or partial, and what is missing
- `gwt-ventanas`: a tighter birth window for a direct ancestor, from the ages the acts record
- `gwt-independent`: counts the independent acts behind a hypothesis (the same wedding under two ARKs is one clue)
- `gwt-siblings`: from the known brothers and sisters, the weddings, deaths and children's baptisms still to look for, in the open books that cover each window
- `gwt-deaths`: bounds a parent's death year from the weddings of their children ("difunto/a" or not), conflicts first
- `gwt-grandparents`: from baptism rows that name the grandparents, the marriages to look for
- `gwt-sponsors`: godparent pairs who sponsor act after act, and sibling groups, with the year gaps
- `gwt-dispensas`: dispensations and kinship impediments, with degrees, in a sheet of acts
- `gwt-fulltext`: offline search planning by film and phrase, with spelling variants and checks for saved transcripts

Kinship and tree maths on a dump (all offline):

- `gwt-fan` draws an ancestor fan chart
- `gwt-gaps` counts missing ancestors by generation
- `gwt-consulta` looks up people, couples and ancestors
- `gwt-who` compares an identity with namesakes in the tree
- `gwt-dupes` lists people who might be duplicates
- `gwt-sosa`: checks that Sosa numbers make sense
- `gwt-warn`: tree incoherences: cycles, a child born before a parent, parents too young or too old
- `gwt-couple`: how two people, or the spouses of every family, are related
- `gwt-collapse`: ancestors who appear more than once in a person's ancestry
- `gwt-cross`: crosses a downloaded name index against the tree dump
- `gwt-novelty`: whether a finding is already in the tree, conflicts with it, or is new

Dates (all offline, by calculation):

- `gwt-dates`: French Republican dates and old-style months ("7bre"), converted both ways
- `gwt-calendario`: the liturgical feasts an act can be dated by, from a computed Easter, in Spanish and French names

Coordination, so parallel agents share one tree and one network politely:

- `gwt-queue-audit` checks a local task list for inconsistent rows
- `gwt-pagination-audit` checks saved page lists for gaps
- `gwt-retry-after` interprets server requests to pause
- `gwt-ruta` finds where to send a request in a local directory
- `gwt-queue`: a durable "what to search next" queue that hands prioritized tasks to lanes
- `gwt-ledger`: a shared "already searched" ledger, so lanes stop repeating negative searches
- `gwt-tablon`: the shared branch board: one append-only TSV says who works which branch and what is already read
- `gwt-mailcheck`: the register of archive emails, so nobody writes twice about the same topic
- `gwt-request-plan`: a private checklist joining missing acts, catalogue leads and reviewed archive correspondence, without sending anything
- `gwt-lease`: a local pool of browser turns shared by priority, with a pause lock for when a site warns
- `gwt-gate`: one request pace shared by every agent on a machine, which backs off on a block
- `gwt-leads`: reads a tree dump and lists the gaps, ranked with the root's direct ancestors first
- `gwt-batch`: turns open queue tasks into one lookup URL each per source template and fetches them politely
- `gwt-access`: a map of how each archive can be read and a plan of which to read now

Reading the archives themselves:

- `gwt-fetch`: archive images and text without a browser: any IIIF archive, Europeana, Spanish sources (DIGIBIB, the Gaceta de Madrid, CartoCiudad), and the Indre-et-Loire registers with browser headers and a pause built in
- `gwt-read`: record search on FamilySearch and PARES, index search on Genae, a name in the BOE, and INSEE's French deaths files offline
- `gwt-rank`: orders record-search results by how well they fit a person, and never hides a row
- `gwt-mh`: MyHeritage records through a signed-in browser
- `gwt-ad37`: the addresses and double-page crop boxes for the Indre-et-Loire viewer, with the method and its limits
- `gwt-ad41`: cite one public Loir-et-Cher IIIF view, or save it or one crop of it as a local JPEG
- `gwt-geneanet`: reads saved Geneanet pages as records and compares them with the tree
- `gwt-corpus`: one offline full-text index of every page already downloaded, so an agent searches its own copies first
- `gwt-fscache`: an on-disk HTTP cache for rate-limited APIs that never stores a block or an auth header
- `gwt-rawstore`: source images in an S3-compatible bucket, a small manifest in git
- `ocr-bench`: scores OCR, HTR and LLM readings of the same pages on the names they recover
- `gwt-spanish-poller` (Spain only): watches Spanish civil-registry requests and the DEHú inbox, read-only

- `gwt-trees` plans searches across shared trees and compares saved results
- `gwt-kinship` labels relationships in a local graph or Gramps export
- `gwt-variant-queries` turns surname suggestions into an offline search plan

## Documentation

The full documentation is at https://geiserx.github.io/gramps-web-toolkit/

- [Getting started](https://geiserx.github.io/gramps-web-toolkit/getting-started/): what each tool needs, install, connecting to a tree, a first dry run
- [The research pipeline](https://geiserx.github.io/gramps-web-toolkit/pipeline/): how agents, verifiers, a judge and a writer share one tree
- [The autonomous research loop](https://geiserx.github.io/gramps-web-toolkit/agent-loop/): the queue, leads, ledger, gate and cache wired into one loop an agent runs on its own
- [Rodeos](https://geiserx.github.io/gramps-web-toolkit/rodeos/): the table of research routes that worked, and what each never gives
- [Hard-won lessons](https://geiserx.github.io/gramps-web-toolkit/hard-won/): each failure that cost us time, data or an account, and the rule that followed
- One page per tool: [gwt-apply](https://geiserx.github.io/gramps-web-toolkit/apply/), [gwt-check](https://geiserx.github.io/gramps-web-toolkit/check/), [gwt-import-excel](https://geiserx.github.io/gramps-web-toolkit/import-excel/), [gwt-leads](https://geiserx.github.io/gramps-web-toolkit/leads/), [gwt-queue](https://geiserx.github.io/gramps-web-toolkit/queue/), [gwt-ledger](https://geiserx.github.io/gramps-web-toolkit/ledger/), [gwt-rank](https://geiserx.github.io/gramps-web-toolkit/rank/), [gwt-fetch](https://geiserx.github.io/gramps-web-toolkit/fetch/), [gwt-mh](https://geiserx.github.io/gramps-web-toolkit/myheritage/), [gwt-rawstore](https://geiserx.github.io/gramps-web-toolkit/rawstore/), [ocr-bench](https://geiserx.github.io/gramps-web-toolkit/ocr-bench/), [gwt-spanish-poller](https://geiserx.github.io/gramps-web-toolkit/spanish-poller/), [gwt-gate](https://geiserx.github.io/gramps-web-toolkit/gate/), [gwt-fscache](https://geiserx.github.io/gramps-web-toolkit/fscache/)
- [Development](https://geiserx.github.io/gramps-web-toolkit/development/): running the tests, building the site, the rules for a change

## Useful tools & discounts

If you are hosting a family tree and keeping its archive documents, these pair well with gramps-web-toolkit:

- **[pCloud](https://partner.pcloud.com/r/159820)** — encrypted cloud storage, for an off-site copy of your family tree and the archive documents you download.
- **[Hostinger VPS](https://www.hostinger.com/vps-hosting?REFERRALCODE=ZETQINFOOMAB)** — a Linux VPS to self-host Gramps Web with Docker; **up to 20% off** your first 12+ month plan (new customers, code `ZETQINFOOMAB`).
- **[Railway](https://railway.com?referralCode=QfZlHJ)** — run Gramps Web as a managed service, with no server to look after; **$20 credit** when you upgrade to a paid plan.
- **[CashPilot](https://github.com/GeiserX/CashPilot)** — another project by the same author: a self-hosted dashboard that puts idle homelab hardware to work.
- More tools and discounts across GeiserX projects: **[geiserx.github.io/referrals](https://geiserx.github.io/referrals/)**.

<sub>Some links above may be affiliate links — if you use them, the author may earn a small commission at no extra cost to you, which helps keep this project maintained. Direct support: [GitHub Sponsors](https://github.com/sponsors/geiserx) · [Buy Me a Coffee](https://www.buymeacoffee.com/geiser).</sub>

## License

[GPL-3.0-or-later](LICENSE)
