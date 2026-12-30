<p align="center">
  <img src="docs/images/banner.svg" alt="gramps-web-toolkit banner" width="100%">
</p>

<h1 align="center">gramps-web-toolkit</h1>

<p align="center">
  <a href="https://github.com/HALCONDEORO/gramps-web-toolkit/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/HALCONDEORO/gramps-web-toolkit/ci.yml?style=flat-square&label=CI" alt="CI"></a>
  <a href="https://halcondeoro.github.io/gramps-web-toolkit/"><img src="https://img.shields.io/badge/docs-site-e8b04a?style=flat-square" alt="Docs"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/HALCONDEORO/gramps-web-toolkit?style=flat-square" alt="License"></a>
</p>

gramps-web-toolkit is a set of command-line tools for running AI research agents against a family tree in [Gramps Web](https://www.grampsweb.org) without letting them write guesses into it. Each tool fixes a failure we hit while running research rounds over two trees of roughly 10,000 people each. The [pipeline design](docs/pipeline.md) and [every trap it taught us](docs/hard-won.md) sit next to the code.

The toolkit works for genealogy in any country. One module, `spanish-poller`, is Spain-only: it watches the Spanish Ministry of Justice sede and the DEHú notification inbox.

The toolkit also runs as a [Model Context Protocol](https://modelcontextprotocol.io) server: `gwt-mcp` serves a fixed list of its offline commands as typed tools, with every path confined to a root and the image commands refusing to write unless the server was started with `--allow-write`.

## Quick start

The package needs Python 3.11 or newer:

<!-- quick-start:begin -->
```bash
git clone https://github.com/HALCONDEORO/gramps-web-toolkit
cd gramps-web-toolkit
pipx install .                    # or: uv venv --python 3.11 && uv pip install -e .
cd examples
gwt check selftest                # plants every kind of error in a made-up tree and finds each one
gwt apply changes.jsonl --snapshot tree.json.gz --log /tmp/gwt-demo.jsonl         # refused: Tomás is already I0008
gwt apply changes-fixed.jsonl --snapshot tree.json.gz --log /tmp/gwt-demo.jsonl   # uses I0008: the plan goes through
gwt check check tree.json.gz      # the whole tree, offline
gwt leads --root I0001 --limit 10 tree.json.gz   # the gaps to research next, Lucía's ancestors first
```
<!-- quick-start:end -->

The tree in `examples/` is a snapshot of 30 invented people. Nothing above writes to a tree: without `--apply`, `gwt apply` only prints the plan. `./demo.sh` in `examples/` runs the same commands and checks each exit code.

On a box without Python 3.11, most research tools are standard-library only and run straight from the clone, for example `python3 books/gwt-fsrestrict --registro fs.csv --pueblo Villanueva --tipo Bautismos --year 1750` (invented data). `gwt mh` needs the `mh` extra and a Chrome it reaches over CDP. `gwt-spanish-poller` needs Node 18+ and Playwright and is not in the package. [Getting started](https://halcondeoro.github.io/gramps-web-toolkit/getting-started/) connects the tools to your own tree.

For an AI agent, `npx skills add HALCONDEORO/gramps-web-toolkit --skill gramps-web-toolkit` installs a skill that teaches it the safe order of steps and the traps.

## The toolkit as an MCP server

`gwt-mcp` serves the commands an agent needs before it reads an image as MCP tools: `quality` measures a folder of downloaded views, `enhance` brings faded ink back with one clean-up, `straighten` levels a page and splits a double page at the fold, `viewmap` marks the views a source refused or that look blank, and `folder_report` answers `quality` and `viewmap` about one folder in a single call. It speaks JSON-RPC over stdin and stdout and answers `initialize`, `tools/list` and `tools/call`, and nothing else: no tool builds a command line from the caller's words, and no tree write is on the list.

```bash
gwt-mcp --root /data/reg                  # serve on stdin/stdout, reading inside /data/reg
gwt-mcp --root /data/reg --allow-write    # the same, and the image commands may write their copies
gwt-mcp --list                            # the tool catalogue as JSON, no server
```

```json
{
  "mcpServers": {
    "gramps-web-toolkit": { "command": "gwt-mcp", "args": ["--root", "/data/reg"] }
  }
}
```

Every path a caller gives has to resolve inside a `--root`, and `enhance` and `straighten` stay a dry run until the server was started with `--allow-write`. [The MCP page](docs/mcp.md) has the full contract.

## What is in the box

Writing to the tree, always through a reviewed change list:

- `gwt-apply`: applies a JSON Lines change list to a tree, reads before every write, skips what is already there, and stays dry-run until you pass `--apply`
- `gwt-lint`: checks a change list against the tree before it is applied, with rules that each prove they can still fail
- `gwt-run`: takes one change list through backup, dry run, apply, verify and check in one command, and goes on where it stopped
- `gwt-import-excel`, `gwt-import-gedcom`, `gwt-import-dna`: turn a research workbook, a GEDCOM file or a DNA match list into a change list for review
- `gwt-check`: reads the whole tree after an apply and reports orphans, dangling links, duplicates and dates that contradict each other
- `gwt-report`: names how two people are related (in English, Spanish and French) and lists what is new since the family was last told
- `gwt-geocode`: puts coordinates on the places a tree's events use, as a change list for `gwt-apply`

Knowing the books before opening an image (all offline):

- `gwt-books`: which image of an unindexed register to open next, from the dates already seen
- `gwt-book-queue`: for each act still missing, which book covers its year and which image to open next; name indexes and transcriptions first
- `gwt-catalogue`: from the catalogue notes the tools leave behind, the correction for the Atlas and a draft notice for the archive whose ficha has the wrong years
- `gwt-book-gaps`: the years of a place and kind that no book covers, with a coverage map by decade
- `gwt-fsrestrict`: the shared register of FamilySearch books and their access; says whether the book you need is restricted
- `gwt-sweep`: walk a whole register in small batches with a checkpoint and a pause lock
- `gwt-film`: which image of a filmed register shows the folio an index points at
- `gwt-cite`: a FamilySearch reference, ready to cite and open, from a Gramps citation
- `gwt-sheet`: checks a marriage transcription sheet for missing cells, bad dates and repeated acts

Reading aids, so an image is opened once (all offline):

- `gwt-vocab`: each book's distinctive words, so an agent searches with the scribe's own vocabulary
- `gwt-doubts`: one reading sheet per image with only its doubtful words
- `gwt-noise`: sorts surname hits into noise and worth a deep re-read, from rules the researcher writes once
- `gwt-clues`: a running register of clues about a person or couple, with an alert at a threshold
- `gwt-coverage`: a shared log of the book images already read
- `gwt-surname-clusters`: offline literal alias suggestions from human-maintained surname clusters
- `gwt-mcp`: the reading aids above as a Model Context Protocol server, so an agent calls them as tools instead of building command lines

Ways round a record you cannot read (all offline):

- `gwt-negative`: says whether a "not found" is firm or partial, and what is missing
- `gwt-ventanas`: a tighter birth window for a direct ancestor, from the ages the acts record
- `gwt-independent`: counts the independent acts behind a hypothesis (the same wedding under two ARKs is one clue)
- `gwt-siblings`: from the known brothers and sisters, the weddings, deaths and children's baptisms still to look for, in the open books that cover each window
- `gwt-deaths`: bounds a parent's death year from the weddings of their children ("difunto/a" or not), conflicts first
- `gwt-grandparents`: from baptism rows that name the grandparents, the marriages to look for
- `gwt-sponsors`: godparent pairs who sponsor act after act, and sibling groups, with the year gaps
- `gwt-dispensas`: dispensations and kinship impediments, with degrees, in a sheet of acts
- `gwt-fulltext`: the FamilySearch full-text search by film and phrase, with spelling variants
- [Rodeos](docs/rodeos.md): the table of routes that worked, and what each never gives

Kinship and tree maths on a dump (all offline):

- `gwt-sosa`: checks that Sosa numbers make sense
- `gwt-warn`: tree incoherences: cycles, a child born before a parent, parents too young or too old
- `gwt-couple`: how two people, or the spouses of every family, are related
- `gwt-collapse`: ancestors who appear more than once in a person's ancestry
- `gwt-cross`: crosses a downloaded name index against the tree dump
- `gwt-novelty`: whether a finding is already in the tree, conflicts with it, or is new

Dates (all offline, by calculation):

- `gwt-dates`: French Republican dates and old-style months ("7bre"), converted both ways
- `gwt-calendario`: the liturgical feasts an act can be dated by, from a computed Easter (Gregorian, and Julian with `--juliana`), in Spanish and French names

Coordination, so parallel agents share one tree and one network politely:

- `gwt-queue`: a durable "what to search next" queue that hands prioritized tasks to lanes
- `gwt-ledger`: a shared "already searched" ledger, so lanes stop repeating negative searches
- `gwt-tablon`: the shared branch board: one append-only TSV says who works which branch and what is already read
- `gwt-mailcheck`: the register of archive emails, so nobody writes twice about the same topic
- [`gwt-request-plan`](docs/request-plan.md): a private checklist joining missing acts, catalogue leads and reviewed archive correspondence, without sending anything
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
- `gwt-geneanet`: reads saved Geneanet pages as records and compares them with the tree
- `gwt-corpus`: one offline full-text index of every page already downloaded, so an agent searches its own copies first
- `gwt-fscache`: an on-disk HTTP cache for rate-limited APIs that never stores a block or an auth header
- `gwt-rawstore`: source images in an S3-compatible bucket, a small manifest in git
- `ocr-bench`: scores OCR, HTR and LLM readings of the same pages on the names they recover
- `gwt-spanish-poller` (Spain only): watches Spanish civil-registry requests and the DEHú inbox, read-only

## How this fork differs from GeiserX/gramps-web-toolkit

This repository is a fork of [GeiserX/gramps-web-toolkit](https://github.com/GeiserX/gramps-web-toolkit), where the project started. The upstream project carries the write path and the core research loop: `gwt-apply`, `gwt-check`, `gwt-lint`, `gwt-run`, the importers, `gwt-queue`, `gwt-ledger`, `gwt-gate`, `gwt-fscache`, `gwt-fetch`, `gwt-read`, `gwt-rank`, `gwt-mh`, `gwt-rawstore`, `gwt-report`, `gwt-geocode`, `gwt-leads`, `gwt-corpus`, `gwt-spanish-poller` and `ocr-bench`.

This fork adds, on top, the offline research layer built while running research agents in parallel over two trees (488 commits ahead on December 5, 2026, by `gh api .../compare`): the book-knowledge tools (`gwt-books`, `gwt-book-queue`, `gwt-book-gaps`, `gwt-catalogue`, `gwt-fsrestrict`, `gwt-sweep`, `gwt-film`, `gwt-sheet`), the reading aids (`gwt-vocab`, `gwt-doubts`, `gwt-noise`, `gwt-clues`, `gwt-coverage`, `gwt-surname-clusters`), the ways round restricted records (`gwt-siblings`, `gwt-deaths`, `gwt-grandparents`, `gwt-sponsors`, `gwt-dispensas`, `gwt-fulltext`, `gwt-ad37`), the tree maths (`gwt-sosa`, `gwt-warn`, `gwt-couple`, `gwt-collapse`, `gwt-cross`, `gwt-novelty`), the calendars (`gwt-dates`, `gwt-calendario`) and the multi-agent coordination (`gwt-tablon`, `gwt-mailcheck`, `gwt-lease`, `gwt-batch`, `gwt-access`). The rules are the same in both: nothing is written to a tree without a reviewed change list, and the online readers stay polite and stop on any refusal.

## Documentation

The full documentation is at https://halcondeoro.github.io/gramps-web-toolkit/

- [Getting started](https://halcondeoro.github.io/gramps-web-toolkit/getting-started/): what each tool needs, install, connecting to a tree, a first dry run
- [The research pipeline](https://halcondeoro.github.io/gramps-web-toolkit/pipeline/): how agents, verifiers, a judge and a writer share one tree
- [The autonomous research loop](https://halcondeoro.github.io/gramps-web-toolkit/agent-loop/): the queue, leads, ledger, gate and cache wired into one loop an agent runs on its own
- [Hard-won lessons](https://halcondeoro.github.io/gramps-web-toolkit/hard-won/): each failure that cost us time, data or an account, and the rule that followed
- One page per tool, linked from [the index](https://halcondeoro.github.io/gramps-web-toolkit/)
- [Development](https://halcondeoro.github.io/gramps-web-toolkit/development/): running the tests, building the site, the rules for a change

## License

[GPL-3.0-or-later](LICENSE)
