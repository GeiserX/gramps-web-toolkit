---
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
- [The research pipeline](pipeline.md): who researches, who verifies, who decides, who writes.
- [The autonomous research loop](agent-loop.md): the queue, leads, ledger, gate and cache wired into one loop an agent runs on its own.

## Tools that read and write the tree

- [gwt-apply](apply.md): applies a JSON Lines change list, reads before every write, skips what is already there.
- [gwt-check](check.md): reads the whole tree and reports orphans, dangling links, broken pointers, likely duplicates, dates that contradict each other and what changed.
- [gwt-import-excel](import-excel.md): turns a research workbook into a change list for review.
- [gwt-leads](leads.md): reads a tree dump offline and ranks its gaps as queue tasks.
- [Archives catalogue](archives.md): where records are kept in about 80 countries, for `gwt-leads --archives builtin:CC`.
- [gwt-report](report.md) explains relationships, traces family links to a root and summarizes changes between snapshots.
- [gwt-geocode](geocode.md): coordinates for the places events use, in any country, as a change list for gwt-apply.
- [gwt-run](run.md): one change list through backup, dry run, apply, verify and check, in one command that goes on where it stopped.
- [gwt-import-dna](import-dna.md): turns the DNA match lists a testing site lets you download into a change list for Gramps Web's DNA view.
- [gwt-lint](lint.md): checks a change list against the tree before it is applied: scope, protected and living people, overlap with other lists, weak claims; every rule proves it can fail.
- [gwt-import-gedcom](import-gedcom.md): a GEDCOM file as a change list for review, with anyone already in the tree held for a decision; audit, split, and export with living people anonymized.
- [gwt-corpus](corpus.md): search everything already downloaded before going back to a site, and cross a book or gazette with the tree.

- [gwt-blog](blog.md) checks draft articles for private details before publication.
- [Install doctor](install-doctor.md) checks the package layout and command entry points.
- [Isolated restore](isolated-restore-bootstrap.md) describes the checks on a trial restore.

## Research tools

- [gwt-queue](queue.md): what to search next, handed out to lanes, with leases and back-off.
- [gwt-ledger](ledger.md): the shared "already searched" ledger, so lanes stop repeating negative searches.
- [gwt-rank](rank.md): orders record-search results by how well they fit a person, and never hides a row.
- [gwt-fetch](fetch.md): archive images and text without a browser: IIIF, Europeana, and Spanish sources.
- [gwt-mh](myheritage.md): MyHeritage records through a signed-in browser, on a free or a paid account.
- [gwt-read](read.md): record search and records on FamilySearch (with your own session token) and PARES, index search on Genae, and a name in the BOE and Gaceta de Madrid, slow and cached by default; and INSEE's French deaths files, read offline.
- [gwt-read sources](sources/index.md): every site gwt-read reads, its canary controls, and how to add one.
- [gwt-rawstore](rawstore.md): source images in an S3-compatible bucket, a small manifest in git.
- [ocr-bench](ocr-bench.md): scores OCR, HTR and LLM readings of the same pages on the names they recover.
- [gwt-spanish-poller](spanish-poller.md): watches Spanish civil-registry requests and the DEHú inbox, read-only.

## Safety and pacing

- [Hard-won lessons](hard-won.md): the failures behind the rules, and the rules.
- [gwt-gate](gate.md): one request pace shared by every agent on a machine, which backs off on a block.
- [gwt-fscache](fscache.md): an on-disk HTTP cache for rate-limited genealogy APIs.

## Development

- [Development](development.md): tests, building this site, and the rules for a change.
- [Shared rules and locales](rules.md): one rule for who may be living, name folding and date reading, and a word table per language.

## Useful tools & discounts

Looking for encrypted off-site storage for your tree and archive documents, or hosting for Gramps Web (up to 20% off a VPS, $20 credit on Railway)? See [Tools & Discounts](tools.md).

## License

gramps-web-toolkit is released under the [GPL-3.0-or-later](https://github.com/GeiserX/gramps-web-toolkit/blob/main/LICENSE) license.
