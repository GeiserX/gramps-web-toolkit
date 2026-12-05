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

## Features

- `gwt surname-clusters` / `gwt-surname-clusters`: offline literal alias suggestions from human-maintained surname clusters, retaining provenance and ambiguity; never identity or merge evidence ([guide](docs/surname-clusters.md))

- `gwt-apply`: applies a JSON Lines change list to a tree, reads before every write, skips what is already there, and stays dry-run until you pass `--apply`
- `gwt-check`: reads the whole tree after an apply and reports orphans, dangling links, broken birth and death pointers, likely duplicates, dates that contradict each other and what changed since the last copy, with a self-test that plants every error kind
- `gwt-import-excel`: turns a research workbook into a gwt-apply change list for review
- `gwt-fetch`: downloads archive images and text without a browser, with one manifest row per file: any IIIF archive, Europeana search, plus Spanish sources (DIGIBIB, the historical Gaceta de Madrid, CartoCiudad geocoding)
- `gwt-books`: which image of an unindexed register to open next, from the dates already seen (offline, never fetches)
- `gwt-fsrestrict`: the shared register of FamilySearch books and their access (open, centre only, or microfilm in Salt Lake only); says whether the book you need for a place, kind and year is restricted (offline, never fetches)
- `gwt-book-queue`: for each act still missing (from `gwt report missing-acts`), which book covers its year and which image to open next (offline, never fetches)
- `gwt-sweep`: walk a whole register in small batches with a checkpoint and a pause lock for when a site warns (offline, never fetches)
- `gwt-book-gaps`: from the books sheet, the years of a place and kind that no book covers, with a coverage map by decade (offline, never fetches)
- `gwt-ad37`: the addresses and double-page crop boxes for the public viewer of the Indre-et-Loire archives, with the method and its limits (offline, never fetches) ([guide](docs/ad37.md))
- `gwt-fulltext`: the addresses of the FamilySearch full-text search by film and phrase, with spelling variants, and a check of a saved image transcript that lists doubtful readings (offline, never fetches) ([guide](docs/fulltext.md))
- `gwt-film`: which image of a filmed register shows the folio an index points at, from the anchors already verified, widening the window where the film drifts (offline, never fetches) ([guide](docs/film.md))
- `gwt-dates`: converts French Republican dates and old-style months ("7bre") to Gregorian and back, by calculation (offline)
- `gwt-ledger`: a shared "already searched" ledger, so parallel agents stop repeating each other's negative searches
- `gwt-novelty`: says whether a finding is already in the tree, conflicts with it, or is new, from a dump
- `gwt-geneanet`: reads saved Geneanet index pages as records and compares them with the tree; also reads saved tree pages and compares saved search-results pages across spelling variants
- `gwt-coverage`: a shared log of the book images already read
- `gwt-noise`: sorts surname hits into noise and worth a deep re-read from a rules file, and flags names that must stay apart
- `gwt-vocab`: lists each book's distinctive words from a sheet of acts, so an agent searches with the scribe's own vocabulary
- `gwt-doubts`: one reading sheet per image with only its doubtful words, so a review opens each image once
- `gwt-clues`: a running register of clues about a person or couple across books, with an alert at a threshold
- `gwt-sponsors`: finds godparent pairs who sponsor act after act and groups the children of one couple, with the year gaps, across a book of transcription rows
- `gwt-deaths`: bounds a parent's death year from the weddings of their children ("difunto/a" or not), conflicts first (offline)
- `gwt-grandparents`: from baptism rows that name the grandparents, each grandparent couple once with a window of years to look for their marriage (offline)
- `gwt-dispensas`: finds dispensations and kinship impediments (with degrees) in a sheet of transcribed acts (offline)
- `gwt-queue`: a durable "what to search next" queue that hands prioritized tasks to lanes, reopens the claims of dead lanes and backs off the tasks that keep failing
- `gwt-lease`: a local pool of browser turns (five seats of ten minutes, by priority: direct, blocked, collateral, sweep), with a yield mark and a pause lock for when a site warns (offline)
- `gwt-leads`: reads a tree dump offline and lists the gaps (lines that stop, missing vitals, uncited facts), ranked with the root's direct ancestors first, as `gwt-queue` tasks
- `gwt-fscache`: an on-disk HTTP cache for rate-limited genealogy APIs that never stores a block or an auth header
- `gwt-sosa`: checks that Sosa numbers make sense (father 2n, mother 2n+1, even men, odd women, holes, duplicates) on the computed tree and on numbers assigned elsewhere
- `gwt-warn`: lists tree incoherences from a dump: cycles, a child born before a parent, parents too young or too old, probable duplicates
- `gwt-couple`: kinship between two people or between the spouses of every family: cousin degree, generations removed, common ancestors, inbreeding coefficient, from a tree dump
- `gwt-collapse`: lists the ancestors who appear more than once in a person's ancestry, with Sosa numbers and generations, from a tree dump
- `gwt-cross`: crosses a downloaded name index (CSV/TSV, any common encoding) against the tree dump and lists the rows that agree, best first
- `gwt-batch`: turns open queue tasks into one lookup URL each per source template and fetches them politely (robots.txt, per-host delay, stops on a block)
- `gwt-access`: a map of how each archive can be read (viewer, captcha, download, letter) and a plan of which to read now
- `gwt-rank`: orders record-search results by how well they fit a person in the tree, from the cached FamilySearch JSON or from page text, and never hides a row
- `gwt-mh`: MyHeritage record search, record pages and originals through a signed-in browser
- `gwt-read`: record search and records on FamilySearch and PARES, index search on Genae, and a name in the BOE and Gaceta de Madrid, slow and cached so the account is not suspended; and INSEE's French deaths files, read offline
- `gwt-gate`: one request pace shared by every agent on a machine, which backs off on a block and lets priority lanes go first
- `gwt-rawstore`: keeps source images in an S3-compatible bucket and only a small manifest in git
- `gwt-spanish-poller` (Spain only): watches Spanish civil-registry requests and the DEHú inbox read-only, and flags cases that vanish
- `ocr-bench`: scores OCR, HTR and LLM readings of the same pages on how many names they recover
- `gwt-report`: names how two people are related (in English, Spanish and French) with their common ancestors and implex, and lists what is new in the tree since the family was last told, with links
- `gwt-geocode`: puts coordinates on the places a tree's events use, in any country, as a change list for `gwt-apply`, so the Gramps Web map fills in
- `gwt-run`: takes one change list through backup, dry run, apply, verify and check in one command, ends a step that hangs, and goes on where it stopped when run again
- `gwt-import-dna`: turns the DNA match lists a testing site lets you download into a gwt-apply change list for Gramps Web's DNA view
- `gwt-lint`: checks a change list against the tree before it is applied, with rules that each prove they can still fail
- `gwt-import-gedcom`: turns a GEDCOM file into a gwt-apply change list for review, holding anyone already in the tree; also audits a GEDCOM, counts one and compares two, splits one into separate trees, and exports a tree file as a GEDCOM with living people anonymized
- `gwt-corpus`: one offline full-text index of every page, record and book already downloaded, so an agent searches its own copies before it goes back to a rate-limited site, and sweeps a book or gazette for the tree's names

- `gwt-report`: names how two people are related (in English, Spanish and French) with their common ancestors and implex, and lists what is new in the tree since the family was last told, with links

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

`./demo.sh` in `examples/` runs the same commands and checks each exit code. Nothing above writes to a tree: without `--apply`, `gwt apply` only prints the plan. Every tool runs as `gwt <tool>` and keeps its old `gwt-<tool>` command too. `gwt mh` needs the `mh` extra (`pipx install '.[mh]'`) and a Chrome it reaches over CDP. `gwt-spanish-poller` needs Node 18+ and Playwright and is not in the package. PyPI gets the package with the first release. [Getting started](https://geiserx.github.io/gramps-web-toolkit/getting-started/) connects the tools to your own tree.

For an AI agent, `npx skills add GeiserX/gramps-web-toolkit --skill gramps-web-toolkit` installs a skill that teaches it the safe order of steps and the traps; [Getting started](https://geiserx.github.io/gramps-web-toolkit/getting-started/) has the other ways to install it.

## Documentation

The full documentation is at https://geiserx.github.io/gramps-web-toolkit/

- [Getting started](https://geiserx.github.io/gramps-web-toolkit/getting-started/): what each tool needs, install, connecting to a tree, a first dry run
- [The research pipeline](https://geiserx.github.io/gramps-web-toolkit/pipeline/): how agents, verifiers, a judge and a writer share one tree
- [The autonomous research loop](https://geiserx.github.io/gramps-web-toolkit/agent-loop/): the queue, leads, ledger, gate and cache wired into one loop an agent runs on its own
- [Hard-won lessons](https://geiserx.github.io/gramps-web-toolkit/hard-won/): each failure that cost us time, data or an account, and the rule that followed
- One page per tool: [gwt-apply](https://geiserx.github.io/gramps-web-toolkit/apply/), [gwt-check](https://geiserx.github.io/gramps-web-toolkit/check/), [gwt-import-excel](https://geiserx.github.io/gramps-web-toolkit/import-excel/), [gwt-leads](https://geiserx.github.io/gramps-web-toolkit/leads/), [gwt-queue](https://geiserx.github.io/gramps-web-toolkit/queue/), [gwt-ledger](https://geiserx.github.io/gramps-web-toolkit/ledger/), [gwt-books](https://geiserx.github.io/gramps-web-toolkit/books/), [gwt-rank](https://geiserx.github.io/gramps-web-toolkit/rank/), [gwt-fetch](https://geiserx.github.io/gramps-web-toolkit/fetch/), [gwt-mh](https://geiserx.github.io/gramps-web-toolkit/myheritage/), [gwt-rawstore](https://geiserx.github.io/gramps-web-toolkit/rawstore/), [ocr-bench](https://geiserx.github.io/gramps-web-toolkit/ocr-bench/), [gwt-spanish-poller](https://geiserx.github.io/gramps-web-toolkit/spanish-poller/), [gwt-gate](https://geiserx.github.io/gramps-web-toolkit/gate/), [gwt-fscache](https://geiserx.github.io/gramps-web-toolkit/fscache/)
- [Development](https://geiserx.github.io/gramps-web-toolkit/development/): running the tests, building the site, the rules for a change

## License

[GPL-3.0-or-later](LICENSE)
