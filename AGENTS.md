# AGENTS.md: gramps-web-toolkit

Instructions for coding agents working in this repository. `CLAUDE.md` imports this file.

## What this is

Command-line tools for running AI research agents against a Gramps Web family tree. Each folder holds one tool family or library with its own tests; `docs/` has one page per tool, plus `pipeline.md` (how the pieces fit) and `hard-won.md` (the failures behind them). `docs/` is also the site at https://geiserx.github.io/gramps-web-toolkit/: a new page goes into the `zensical.toml` nav and `docs/index.md` (`docs/sources/*.md` pages go in `zensical.toml` and `docs/sources/index.md`) with its own `title:` and `description:` in the front matter, and `python3 -m zensical build --clean --strict` plus `python3 -I .github/scripts/site-check.py site` must pass. The toolkit is for any country; Spain-specific code says so in its name (`spanish-poller`) or in its docs (the Spanish sources in `gwt-fetch`).

### Tool and library folders

| Folder | Tool(s) / Module | Runtime |
|---|---|---|
| `access/` | `gwt-access`, archive access map and parish/year coverage report | Python 3.11+, stdlib |
| `acts/` | `gwt-acts`, `gwt-who`, `gwt-sheet`, `gwt-act-packet`, `gwt-transcription-review`, `gwt-trios`, `gwt-fiel`, act validation, sheets, evidence packets and OCR field checks | Python 3.11+, stdlib |
| `apply/` | `gwt-apply`, `gwt-act`, change-list applier and single-act list builder (standalone, zero `gwt_core` imports) | Python 3.11+, `requests` |
| `batch/` | `gwt-batch`, turns open queue tasks into lookup URLs and fetches them | Python 3.11+, stdlib |
| `blog/` | `gwt-blog`, checks find sheets and drafts for private details before publication | Python 3.11+, stdlib |
| `books/` | `gwt-books`, `gwt-sweep`, `gwt-book-queue`, `gwt-book-gaps`, `gwt-fsrestrict`, unindexed register landmarks, sweeps, coverage gaps and restricted-book register | Python 3.11+, stdlib |
| `check/` | `gwt-check`, read-only whole-tree checks and self-test (standalone, zero `gwt_core` imports) | Python 3.11+, stdlib (optional `Pillow` for `--download`) |
| `core/` | `gwt` dispatcher (`gwt_core.cli`), shared rules (`gwt_core.rules`), punctuation-preserving text folds (`gwt_folding.py`), 11 locale tables (`locales/*.toml`), docs checker (`gwt_core.doccheck`) | Python 3.11+, stdlib |
| `corpus/` | `gwt-corpus`, offline full-text index of downloaded pages | Python 3.11+, stdlib (PDFs: `pdftotext`) |
| `cross/` | `gwt-cross` (and `cross/variantes.py` helper), crosses a downloaded name index against a tree dump | Python 3.11+, stdlib |
| `dates/` | `gwt-dates`, `gwt-calendario`, French Republican dates, old-style months and liturgical feasts | Python 3.11+, stdlib |
| `dna/` | `gwt-import-dna`, DNA match lists to a change list | Python 3.11+, stdlib (end-to-end test needs `requests`) |
| `doctor/` | `gwt-install-doctor`, static packaging diagnostic | Python 3.11+, stdlib |
| `fetch/` | `gwt-fetch`, `gwt-surname-clusters`, archive downloads (IIIF, Europeana, Spanish and French sources) and offline surname clusters | Python 3.11+, `requests`, optional `Pillow` (`[crop]`) |
| `film/` | `gwt-film`, `gwt-ad37`, `gwt-fulltext`, `gwt-viewmap`, `gwt-atlas`, `gwt-owc`, folio-to-image anchors, AD37 crops, full-text search planning, view maps, film atlases and catalogue references | Python 3.11+, stdlib |
| `fscache/` | `gwt-fscache`, on-disk HTTP cache for rate-limited APIs | Python 3.11+, stdlib |
| `fsindex/` | `gwt-fsindex`, queries exported indexes by parents and parses OCR text | Python 3.11+, stdlib |
| `gate/` | `gwt-gate`, `gwt-retry-after`, shared per-machine request pace and offline `Retry-After` parser | Python 3.11+, stdlib |
| `gedcom/` | `gwt-import-gedcom`, GEDCOM to change list, audit, count, split and anonymized export | Python 3.11+, stdlib |
| `geneanet/` | `gwt-geneanet`, saved Geneanet index pages to records and verdicts | Python 3.11+, stdlib |
| `geocode/` | `gwt-geocode`, place coordinates as a `gwt-apply` change list | Python 3.11+, stdlib |
| `graves/` | `gwt-graves`, saved Find a Grave and BillionGraves pages as a table | Python 3.11+, stdlib |
| `gwt_research/` | `gwt-variant-queries`, surname suggestions to an offline search plan | Python 3.11+, stdlib |
| `hypothesis/` | `gwt-hipotesis`, hypotheses in the tree as change lists for review | Python 3.11+, stdlib |
| `importxl/` | `gwt-import-excel`, workbook to change list | Python 3.11+, stdlib (end-to-end test needs `requests`) |
| `kinship/` | `gwt-kinship`, `gwt-sosa`, `gwt-fan`, `gwt-warn`, `gwt-couple`, `gwt-collapse`, `gwt-gaps`, `gwt-siblings`, `gwt-lugar`, `gwt-lugar-fuentes`, `gwt-georef`, `gwt-targets`, `gwt-independent`, `gwt-negative`, `gwt-ventanas`, `gwt-consulta`, `gwt-dupes`, offline kinship, tree maths, birth windows and negative-search checks | Python 3.11+, stdlib |
| `leads/` | `gwt-leads`, tree gaps ranked as queue tasks, plus built-in country archives catalogue | Python 3.11+, stdlib |
| `ledger/` | `gwt-ledger`, `gwt-tablon`, `gwt-mailcheck`, `gwt-request-plan`, `gwt-ruta`, shared search ledger, branch board, archive email register, request plans and routing | Python 3.11+, stdlib |
| `lint/` | `gwt-lint`, checks a change list against a tree snapshot and saved records with self-proving rules | Python 3.11+, stdlib |
| `myheritage/` | `gwt-mh`, MyHeritage through a signed-in browser | Python 3.11+, optional `playwright` (`[mh]`; tests: stdlib) |
| `novelty/` | `gwt-novelty`, `gwt-contradict`, `gwt-clues`, `gwt-sponsors`, `gwt-coverage`, `gwt-deaths`, `gwt-dispensas`, `gwt-doubts`, `gwt-grandparents`, `gwt-noise`, `gwt-vocab`, offline novelty verdicts, clue registers, coverage logs and book analysis | Python 3.11+, stdlib |
| `ocr-bench/` | `ocr-bench`, OCR, HTR and LLM reading benchmark (excluded from wheel and CI Python suite) | Python, one venv per engine |
| `padron/` | `gwt-padron`, census pages to household search leads | Python 3.11+, stdlib |
| `queue/` | `gwt-queue`, `gwt-lease`, `gwt-queue-audit`, shared task queue, browser-turn leases and queue audit | Python 3.11+, stdlib |
| `rank/` | `gwt-rank`, orders record-search results by fit to a person | Python 3.11+, stdlib |
| `rawstore/` | `gwt-rawstore`, source images in S3, manifest in git and repo disk-health doctor | Python 3.11+, stdlib |
| `read/` | `gwt-read` (22 archive sources), `gwt-pagination-audit`, `gwt-genae-act-link`, rate-limited cached archive readers and offline link/pagination audits | Python 3.11+, stdlib |
| `report/` | `gwt-report`, relationship reports, digests, missing acts, estimated years, naming patterns and snapshot diffs | Python 3.11+, stdlib |
| `restore/` | `restore/core.py`, offline isolated-restore rehearsal custody library (import-only, not in wheel) | Python 3.11+, stdlib |
| `run/` | `gwt-run`, resumable backup, dry-run, apply, verify and check chain for one change list | Python 3.11+, stdlib (runs `gwt-apply` and `gwt-check`) |
| `spanish-poller/` | `gwt-spanish-poller`, Spain-only sede and DEHú watcher (excluded from Python wheel) | Node 18+, Playwright |
| `trees/` | `gwt-trees`, search planning and result judgement across shared trees | Python 3.11+, stdlib |
| `vueread/` | `gwt_vueread`, import-only AD41 viewer and image montage library (packaged in wheel, no CLI) | Python 3.11+, stdlib (optional `Pillow`) |
| `wikitree/` | `wikitree/wikitree.py`, read-only WikiTree API connector library (import-only, not in wheel) | Python 3.11+, stdlib |

### Support and site folders

| Folder | Role |
|---|---|
| `changelog.d/` | Changelog fragments (`<name>.<kind>.md`) assembled into `CHANGELOG.md` via `python3 changelog.d/assemble.py` |
| `docs/` | Zensical documentation source (tool guides, `sources/*.md`, images, CSS, `requirements-docs.txt`) |
| `examples/` | Offline demo (`demo.sh`, `demo-logs.sh`), invented fixtures and `fr-branches/` example |
| `overrides/` | Zensical template override (`main.html`) for the published documentation site |
| `skills/` | Published Agent Skill (`skills/gramps-web-toolkit/SKILL.md`) and its CI sync test (`test_skills.py`) |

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
- Shared rules live in `core/gwt_core/rules.py` and language word tables in `core/gwt_core/locales/<lang>.toml` (11 locales; no language regexes inside tools). Keep `apply/gwt_apply` and `check/gwt_check` standalone with zero `gwt_core` imports.
- Every *never*, *only* or *unless* rule stated in a doc needs a failing-guard row in `<pkg>/mutants.txt` or `<pkg>/mutants.d/*.txt` for Python packages covered by `run_tests.py --mutants` (or manual red-proof verification for packages outside the Python mutation runner, such as `spanish-poller`, as described in `CONTRIBUTING.md`).
- User-facing changes add a fragment in `changelog.d/` (or an entry under `## [Unreleased]` in `CHANGELOG.md`, including `### Change lists` when `gwt-apply` or `gwt-import-excel` change-list behaviour changes).
- New Python tools must be registered in root `pyproject.toml` (`[project.scripts]`, `[tool.hatch.build.targets.wheel]` `packages`/`force-include` and `dev-mode-dirs`); add a row to `TOOLS` in `core/gwt_core/cli.py` only when exposing the tool through `gwt <tool>`.
- `README.md` is a short overview: one plain line per tool, with no options, plan or tier differences, limits or deep links
  into the docs. Every detail lives on the tool's page in `docs/` (the site).

## Test

```bash
python3 .github/scripts/run_tests.py                        # every Python package + ci-extra.sh
python3 .github/scripts/run_tests.py --only apply           # one package (or comma-separated list)
python3 .github/scripts/run_tests.py --rows                 # validate all mutants.txt / mutants.d/*.txt rows
python3 .github/scripts/run_tests.py --mutants --only apply # run mutation tests for a package
python3 .github/scripts/run_tests.py --mutants --base origin/main # only the mutants your changes can affect, as CI does
python3 .github/scripts/check_wheel_sweep.py                # verify wheel modules, scripts and dev-mode-dirs
(cd spanish-poller && node --test)                          # Node tests for gwt-spanish-poller
```

To validate the documentation site locally (requires `docs/requirements-docs.txt`):

```bash
python3 -m zensical build --clean --strict
python3 -I .github/scripts/site-check.py site
```

## Beads Issue Tracker

`bd` (Beads) is the maintainer's local task tracker. Its data is not part of this repository. Outside contributors and
their agents use GitHub issues and follow `CONTRIBUTING.md`; ignore `bd` unless you are the maintainer.
