# AGENTS.md: gramps-web-toolkit

Instructions for coding agents working in this repository. `CLAUDE.md` imports this file.

## What this is

Command-line tools for running AI research agents against a Gramps Web family tree. Each folder is one
tool with its own tests; `docs/` has one page per tool, plus `pipeline.md` (how the pieces fit) and
`hard-won.md` (the failures behind them). `docs/` is also the site at https://geiserx.github.io/gramps-web-toolkit/: a new
page goes into the `zensical.toml` nav and `docs/index.md`, and `python -m zensical build --clean --strict` plus `python -I .github/scripts/site-check.py site` must pass. The toolkit is for any country; Spain-specific code says so in its name
(`spanish-poller`) or in its docs (the Spanish sources in `gwt-fetch`).

| Folder | Tool | Runtime |
|---|---|---|
| `apply/` | `gwt-apply`, change-list applier | Python 3.11+, `requests` |
| `check/` | `gwt-check`, read-only whole-tree checks | Python 3.11+, standard library |
| `fetch/` | `gwt-fetch`, archive downloads | Python 3.11+, `requests` |
| `ledger/` | `gwt-ledger`, shared search ledger | Python standard library |
| `fscache/` | `gwt-fscache`, HTTP cache | Python standard library |
| `film/` (`gwt_fulltext.py`, `gwt_ad37.py`, `gwt_ad41.py`) | `gwt-film`, `gwt-ad37`, `gwt-ad41` and `gwt-fulltext`, image numbers from verified anchors, Indre-et-Loire archive addresses, one public Loir-et-Cher IIIF view, FamilySearch full-text addresses and transcript checks | Python standard library (`gwt-ad41 image`: the `crop` extra, Pillow) |
| `gate/` | `gwt-gate`, shared request pace | Python standard library |
| `rank/` | `gwt-rank`, orders search results | Python standard library |
| `myheritage/` | `gwt-mh`, MyHeritage through a signed-in browser | Python 3.11+, `playwright` (tests: standard library) |
| `rawstore/` | `gwt-rawstore`, images in S3, manifest in git | Python standard library |
| `importxl/` | `gwt-import-excel`, workbook to change list | Python standard library (its end-to-end test needs `requests`) |
| `queue/` | `gwt-queue`, search tasks handed out to lanes | Python standard library |
| `novelty/` | `gwt-novelty`, `gwt-coverage`, `gwt-clues`, `gwt-noise`, `gwt-sponsors`, `gwt-vocab`, `gwt-doubts` | Python standard library |
| `geneanet/` | `gwt-geneanet`, saved Geneanet index pages to records and verdicts | Python standard library |
| `kinship/` (`gwt_collapse.py`) | `gwt-collapse`, `gwt-sosa`, `gwt-couple` and `gwt-warn`, repeated ancestors, Sosa numbers, kinship and incoherences from a dump | Python standard library |
| `leads/` | `gwt-leads`, tree gaps ranked as queue tasks | Python standard library |
| `spanish-poller/` | `gwt-spanish-poller`, Spain-only sede and DEHú watcher | Node 18+, Playwright |
| `ocr-bench/` | OCR, HTR and LLM reading benchmark | Python, one venv per engine |
| `run/` | `gwt-run`, the write chain for one change list | Python standard library (runs gwt-apply and gwt-check) |
| `dna/` | `gwt-import-dna`, DNA match lists to a change list | Python standard library (its end-to-end test needs `requests`) |
| `corpus/` | `gwt-corpus`, search of everything already downloaded | Python standard library (PDFs: `pdftotext`) |

## Repository rules

- Licence: GPL-3.0-or-later. Commits follow Conventional Commits.
- Every change reaches `main` through a pull request with green CI. Never force push.
- No AI attribution anywhere: no `Co-Authored-By` trailers, no "Generated with" lines.
- **No private data, ever.** Examples and test data are invented: no real people's names from anyone's
  tree, no real case or expediente numbers, no real tree ids, hostnames, IPs, accounts or emails.
  Public records (a Gaceta page, a published parish entry) are fine with their source.
- Never commit a secret, a certificate or a config file with credentials.
- Email to archives, parishes and registries follows the sending routine in `docs/archive-requests.md`: check with
  `gwt-mailcheck row` before sending, record the row after, chase with `due`, close with `replies`.
- `README.md` is a short overview: one plain line per tool, with no options, plan or tier differences, limits or deep links
  into the docs. Every detail lives on the tool's page in `docs/` (the site).

## Test

```bash
cd apply && python3 -m pytest -q
cd check && python3 -m pytest -q
cd fetch && python3 -m pytest -q
cd ledger && python3 -m unittest test_gwt_ledger test_requests
cd fscache && python3 -m unittest test_gwt_fscache
cd gate && python3 -m unittest test_gwt_gate
cd rank && python3 -m unittest test_gwt_rank
cd myheritage && python3 -m unittest test_gwt_mh
cd rawstore && python3 -m unittest test_gwt_rawstore
cd importxl && python3 -m unittest test_gwt_import_excel test_end_to_end
cd queue && python3 -m unittest test_gwt_queue
cd leads && python3 -m pytest -q
cd geneanet && python3 -m unittest test_gwt_geneanet
cd novelty && python3 -m unittest test_gwt_novelty test_gwt_coverage test_gwt_clues test_gwt_noise test_gwt_sponsors test_gwt_vocab test_gwt_doubts
cd run && python3 -m pytest -q
cd dna && python3 -m pytest -q
cd corpus && python3 -m pytest -q
cd spanish-poller && node --test
```

## Beads Issue Tracker

`bd` (Beads) is the maintainer's local task tracker. Its data is not part of this repository. Outside contributors and
their agents use GitHub issues and follow `CONTRIBUTING.md`; ignore `bd` unless you are the maintainer.
