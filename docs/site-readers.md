---
title: "Site readers: the frame"
description: "How a site's reader turns a page a person kept into citable leads: the two modes, the candidate shape every reader gives back, and what a reader never does."
---

# Site readers: the frame

A site reader turns **what a person already has in front of them** into **citable fields**. It is not a scraper.
The first case is Genae (Murcia's index); the frame is what the next sites reuse.

## Principle

Two modes, decided by the site's own rules, not by the code:

- **direct**: the site allows automated queries. The reader may ask. Today: FamilySearch (through its API
  reader), IIIF portals (`gwt-fetch iiif`), BOE/Gazeta.
- **manual-assisted**: the site forbids automated access (robots.txt, terms). The reader asks for nothing:
  - a **search-address builder**, so the person gets there without retyping fields (`gwt-geneanet gaps --genae-urls`),
  - a **reader of the page already open** (a saved file, or HTML on stdin),
  - and a **citable lead record** (`gwt-genae-act-link`, `gwt-acts check`, `gwt-ledger add --source ...`).

Genae is the reference case: its `robots.txt` is `Disallow: /` with a short allow-list, and `/buscar` is not on it,
so `gwt read genae` refuses before any request and this reader only ever reads a page a person kept.

## The common interface: what a reader gives back

A reader returns **candidates**: a list of entries, each with

| field | what it is |
|---|---|
| `source` | the site id (`genae`, `geneanet`, `familysearch`, `filae`, ...) |
| `id` | the entry's id on the site, plus the person's role when the site files two people under one entry (`matrimonios-<entry>-esposo`, `-esposa`); empty when the site gives none, never invented |
| `role` | the block the entry came from, as the site names it: `bautismos`, `matrimonios`, `defunciones` |
| `principal` | `true` for the person the entry is about; the other spouse is a relative of that entry |
| `name`, `given`, `surnames` | the person's name as the site writes it |
| `relatives` | a list of `{role, name}`: `spouse`, `father`, `mother`, `parent` (the couple's parents in a marriage), `paternal_grandfather`, ... Each name as the site writes it, nothing filled in |
| `events` | `baptism`, `marriage` or `death`, each with `year`, `year_to` and `place` as the site gives them |
| `date`, `note` | the date as written, and the site's own note about it |
| `locality` | the locality, from its own column only |
| `url` | the entry's address, copied verbatim (never built from other fields), or empty |
| `phonetic` | `true` when the site adds the entry as a phonetic suggestion, so it is not taken for an exact hit |
| `provenance` | `indexed-lead` by default: it is an index lead, not the act |

What a candidate does **not** carry is the act's own locating: `parish`, `book`, `page`, `cote`, `ark`,
`image_url`, `date_iso` and `filiation` are absent, not guessed. `gwt-genae-act-link` names each one as missing in
its own `problems` and `next_steps` columns, which is where the checklist lives.

A marriage entry carries two people, so it yields **two candidates**, one per spouse, each naming the other as
`spouse` and sharing the entry's `id` with a role suffix. That is the shape the rest of the chain already reads:
`read/gwt_genae.py` (`candidates`), `read/gwt_genae_act_link.py` (the checklist for `gwt-acts`) and `gwt-rank`.
The frame does not invent a format: it fixes the one that exists and writes it down as the contract.

## What a reader never does

- It never builds an image, ark or cote URL from another field: a field that is missing stays empty and is named.
- It never turns an index lead into an act: only a person with the crop in front of them sets `verificado-zoom`.
- It never writes to the tree.
- It never retries or pages through a site that forbids automated access. If the site limits, the manual reader
  does not ask.
- It never reads a block of the page it was not asked for. A saved results page can hold all four blocks, and
  `gwt_genae.rows` scans whatever HTML it is given, so a reader hands it one section.

## Site order (by real use)

1. **Genae** (Murcia's index) - manual-assisted. The parser and the bridge already exist; this is the first reader.
2. **Filae** - mode to be decided (read its terms before writing anything).
3. **MyHeritage** - mode to be decided.
4. Geneanet and FamilySearch already have readers; IIIF portals are covered by `gwt-fetch iiif`.
5. Archive portals with their own viewer (the ones that are not IIIF) as the tree asks for them.

## The first reader (Genae)

`gwt-genae-page PAGE [--block bautismos|casados|casadas|defunciones|auto] [--url URL] [--tsv F] [--json F]`

- Reads a local file, or stdin with `-`: not one request.
- Finds the block asked for (`--block`, default `auto`), takes only that block's section, and refuses a page that
  is not a Genae results block or a block the page does not carry.
- Builds the entries with `gwt_genae.candidates(section, block, url)`, so the output is exactly what
  `gwt-genae-act-link` reads, and sets `url` (copied from `--url` when it is a plain https address on genae.org,
  empty otherwise, never the default search address) and `provenance: indexed-lead` on each.
- Prints a TSV derived from those candidates (`--tsv`), and writes the candidate list itself with `--json` for the
  chain.
- Says when a block filled its first page, so the search may hold more, and repeats the site's own notice when a
  block has no indexed books.
- Tests: `read/test_genae_page.py` over `read/fixtures/genae-{bautismos,casados,casadas,defunciones,buscar}.html`,
  plus a page that is not Genae, an empty page and the chain reading the `--json` output.
- Docs: `docs/genae-act-link.md` for the bridge, and this page for the frame.
