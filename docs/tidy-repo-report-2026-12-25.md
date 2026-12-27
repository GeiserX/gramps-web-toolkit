---
title: "Repository tidy report, 25 December 2026: what changed"
description: "What the December 2026 clean-up covered: pull requests, new CI guards, deferred work, open decisions, and command contracts before and after."
---

# Repository Tidy Report — 2026-12-25

This report records the end-to-end repository tidy sweep of `GeiserX/gramps-web-toolkit`, baselined at commit `3b0ac5f` (`origin/main`, `v1.11.0`). The sweep preserved the observable external contract while removing dead weight, eliminating quadratic hot paths, fixing verified correctness and privacy bugs, refreshing living documentation, and adding mechanical CI guards.

---

## 1. Coverage

### 1.1 Repository Map (Baseline `3b0ac5f`)

At baseline, the repository contained **65** top-level entries (**54** directories and **11** files), including **49** top-level non-dot directories:

| Category | Count | Details |
|---|---:|---|
| Python packages & libraries | 45 | Tested automatically by `.github/scripts/run_tests.py` (`access`, `acts`, `apply`, `batch`, `blog`, `books`, `changelog.d`, `check`, `core`, `corpus`, `cross`, `dates`, `dna`, `doctor`, `examples`, `fetch`, `film`, `fscache`, `fsindex`, `gate`, `gedcom`, `geneanet`, `geocode`, `graves`, `gwt_research`, `hypothesis`, `importxl`, `kinship`, `leads`, `ledger`, `lint`, `myheritage`, `novelty`, `padron`, `queue`, `rank`, `rawstore`, `read`, `report`, `restore`, `run`, `skills`, `trees`, `vueread`, `wikitree`). |
| Node application | 1 | `spanish-poller/` (`gwt-spanish-poller`, tested with `node --test`, excluded from Python wheel). |
| Documentation site | 1 | `docs/` (120 Zensical Markdown pages under `zensical.toml` nav, plus `site-check.py` validation). |
| Manual benchmark & template dirs | 2 | `ocr-bench/` (hand-run multi-venv OCR benchmark harness), `overrides/` (site analytics template). |
| CLI entry points | 93 | 92 Python console scripts in `pyproject.toml` (including the 34-tool `gwt` dispatcher) + 1 Node CLI (`gwt-spanish-poller`). |
| Mutation suite (baseline) | 298 files | 5,645 mutation rows across `mutants.txt` and `mutants.d/*.txt`. |
| Markdown inventory | 134 files | 127 living docs, 4 historical records, 1 mixed (`CHANGELOG.md`), and 2 unclassified maintainer-local files. |

The cross-package production import graph is strictly acyclic: 14 packages import `gwt_core`, 21 code folders have zero cross-package production imports, and 23 sibling-to-sibling edges connect the remaining tools.

### 1.2 Exclusions & Protected Boundaries

- **Maintainer-local task tracker and hook dot-directories (`.git/`, `.beads/`, `.agents/`, and local hook dot-directories):** Excluded per `AGENTS.md`. `.beads/README.md` and `.agents/skills/beads/SKILL.md` are unclassified third-party files and were left untouched. The only change inside `.beads/` was removing a machine-specific `sync.remote` line from `.beads/config.yaml` and adding a regression guard (`#369`).
- **Legal, deployment, and pinned docs build files:** `LICENSE`, `overrides/main.html`, and `docs/requirements-docs.txt` were excluded from refactoring.
- **Hand-run benchmark (`ocr-bench/`):** Excluded from the Python wheel and automated CI test suite because each OCR engine requires its own external environment. Only a local volume path in usage comments was generalized (`#369`).
- **Historical documentation:** `docs/book-santomera-bautismos-1835-1844.md`, `docs/endpoints.md`, `docs/hard-won.md`, `docs/tours-sainte-croix.md`, and released sections of `CHANGELOG.md` kept their text intact. Only one factual cross-reference typo (`lesson 48` → `lesson 47` in [hard-won.md](hard-won.md)) was repaired.
- **Standalone package boundaries:** `apply/gwt_apply` and `check/gwt_check` remain strictly independent of `gwt_core` (zero `gwt_core` imports).
- **Live external services:** All probes, benchmarks, and regression tests ran offline using synthetic trees, fake HTTP transports, and the repository's fake Gramps Web API. No live Gramps Web server, archive account, or private genealogy dataset was touched.

### 1.3 Audit Lenses & Passes Run

Every mapped directory was audited across all **15** sweep lenses, followed by independent adversarial verification (`V1`–`V6`) that reproduced each finding on synthetic inputs, disproved false claims, and caught mutant-row and contract traps before any edit began:

1. **Correctness (Core & Research):** Logic errors, retry/snapshot races, state corruption, calendar/encoding bugs, and silent data loss.
2. **Security:** Redirect credential handling, path containment, secret redaction in diagnostics, file permissions (`0600`/`0700`), and config hygiene.
3. **Performance:** Complexity measurements on synthetic 5k–40k-person trees and hot-path profiling.
4. **Dead weight:** Two-signal verification of unused constants, imports, parameters, duplicate tests, and unread mutant files.
5. **Duplication:** Cross-package and intra-package helper overlap, including exhaustive 63,488-character BMP testing of all text-folding functions.
6. **Structure:** High-leverage seams, circular import cycles, and registry/metadata splits.
7. **Reader load:** Dispatch tables, state transitions, and wrapper/adapter simplification.
8. **Boundaries and types:** Malformed-input probing across all 91 non-dispatcher Python CLIs (truncated gzip, non-UTF-8, wrong JSON shapes, oversized CSV fields, bad SQLite files).
9. **Error handling and logging:** Exit-code consistency, error context, and secret-free diagnostics.
10. **Naming and consistency:** CLI dispatcher coverage, exception types, and cross-tool conventions.
11. **Comments:** Turning constraint comments (shared constants and lock handles) into executable tests.
12. **Tests:** Mutant survival, test flakiness, signal-handling sensitivity, and redundant test suites.
13. **Dependencies:** Python 3.11–3.15 compatibility, Hatchling build floor, and optional extras.
14. **Build, CI, and config:** Workflow exit propagation, action SHA pinning, interpreter consistency, and global mutant-row checks.
15. **Repo hygiene:** `.gitignore` gaps, stale hardcoded `__version__` strings, template comments, and review path filters.

Three additional targeted passes completed coverage:

- **Round 2A (Uncovered research modules):** Audited remaining research adapters, kinship tools, novelty tools, and report generators (`28` findings; `14` verified must-fix, `3` decisions, `10` low, `1` duplicate).
- **Round 2B (Git history & privacy):** Audited all `276` commits on `origin/main`, `432` commits across refs, `32` tags (`v0.2.0`–`v1.11.0`), deleted file history, and every tracked config/workflow file. A `gitleaks` scan of every commit on all branches gave 13 hits, all invented values in tests, fixtures and examples. No leaked secret, token, certificate or private genealogy data was found.
- **Fork triage (`#704`–`#743`):** Triaged all 40 pull requests from the `HALCONDEORO` fork against `3b0ac5f` (`11` PORT, `8` MAYBE, `21` SKIP) and rewrote the vetted fixes cleanly on `main`.
- **Living docs & CLI `--help` audit:** Classified all 134 Markdown files and ran `gwt_core.doccheck` across all 91 CLI `--help` trees.

---

## 2. Pull Requests in This Sweep

| PR | Status | Scope | Supersedes |
|---|---|---|---|
| [#366 — `fix(ports): port vetted rawstore, rank, importxl, padron, fscache, books, and Valencia fixes`](https://github.com/GeiserX/gramps-web-toolkit/pull/366) | Merged | Vetted ports from fork `#704`–`#743`: strict `rawstore` manifest parsing & path dedup, interval/qualifier `rank` scoring + 6 reader adapters, `importxl` worksheet validation & `aft` date hold, `padron` malformed-row/household/date/infant-age fixes, `fscache` integrity checks, `gwt-book-gaps` unknown-place exit 2, and ArxParrValencia catalogue entries. | — |
| [#369 — `refactor: dead-weight cleanup and quadratic hot-path speedups`](https://github.com/GeiserX/gramps-web-toolkit/pull/369) | Merged | Inside-contract dead code removal (unused constants/imports/params, 51 duplicate queue tests, 2 unread `acts/` mutant lists, 8 duplicate queue mutant rows), `.beads/config.yaml` remote removal + guard, `hatchling>=1.26` floor, `.gitignore` & hygiene fixes, and 9 quadratic hot-path index speedups across `kinship`, `gedcom`, `apply`, `check`, `lint`, `film`, and `fetch` with byte-identical outputs. | [#365](https://github.com/GeiserX/gramps-web-toolkit/pull/365), [#367](https://github.com/GeiserX/gramps-web-toolkit/pull/367) |
| [#362 — `refactor: deduplicate helpers and simplify CLI, registry, and ops seams`](https://github.com/GeiserX/gramps-web-toolkit/pull/362) | Merged | Inside-contract structural cleanup: shared reader/novelty helpers, zero-diff punctuation-preserving fold consolidation, breaking the 5 circular reader-to-CLI imports, centralizing `check` metadata (`_CHECK_DEFS`) and `queue` state transitions, simplifying `report` dispatch / `importxl` / `site-check.py`, and updating `site-check.py` for Zensical `0.1.7` plugins. | — |
| [#371 — `fix: harden apply/run/lint/gate retry safety, check/core/read boundaries, and poller privacy`](https://github.com/GeiserX/gramps-web-toolkit/pull/371) | Merged | Clear bug & privacy fixes: `gwt-apply --retry-guard` and `gwt-run` retry/snapshot/revert safety, live re-reads before deletes and `merge_repository`, role-aware birth matching, `gwt-lint` `link_event` and `key:` protection, `gwt-gate` single-notice locking, standalone `gwt-check` living-date fix, cross-origin credential stripping, HTTP-date `Retry-After`, exit-2 input boundaries, `0600`/`0700` private outputs, and `spanish-poller` Madrid DST slicing + atomic state writes. | [#368](https://github.com/GeiserX/gramps-web-toolkit/pull/368), [#364](https://github.com/GeiserX/gramps-web-toolkit/pull/364) |
| [#370 — `fix(research): fix queue overwrite, GEDCOM/kinship/Republican/fetch bugs, and boundary crashes`](https://github.com/GeiserX/gramps-web-toolkit/pull/370) | Merged | Clear bug & boundary fixes across 20 research packages: `gwt-queue` header validation & lock/JSONL handling, `geocode` staged `--out`, `film`/`access` locking & mode preservation, `fetch` Murcia duplicate-scan/store/Europeana-key-redaction/Gazeta/IIIF fixes, `myheritage`/`batch` output-path containment, Republican calendar years in `report`/`kinship`, non-birth parent filtering in ancestor walks, `cross` witness filter, GEDCOM CR/coords/keys/CONC/`--help`, `graves`/`dna`/`ledger`/`blog` fixes, and exit-2 malformed-input handling. | — |
| The concluding guards, docs, and report PR (the one that adds this page) | Final sweep PR | Consolidates mechanical CI/boundary/poller/docs guards (from [#363](https://github.com/GeiserX/gramps-web-toolkit/pull/363)) with the allowlists shrunk after `#366`–`#371`, the living docs & `AGENTS.md` refresh (from [#361](https://github.com/GeiserX/gramps-web-toolkit/pull/361)), and this report (`docs/tidy-repo-report-2026-12-25.md`). | [#363](https://github.com/GeiserX/gramps-web-toolkit/pull/363), [#361](https://github.com/GeiserX/gramps-web-toolkit/pull/361) |

---

## 3. Mechanical Guards Added

Every guard was proven red against a planted regression (either by running the test on the unfixed baseline or via a dedicated mutant row) before landing.

| Guard | Location | Planted Regression (Red Proof) | Observed Failure |
|---|---|---|---|
| **Private Beads remote forbidden** | `core/test_beads_config.py`, `core/mutants.d/beads-config.txt` (`#369`) | Original `.beads/config.yaml:68` (or 3 mutant rows re-inserting `sync.remote` in 3 forms). | `AssertionError: sync remote set at these lines` (`assert [68] == []`), printing line numbers only. |
| **Global mutant-row precheck & CI wiring** | `.github/workflows/ci.yml`, `core/test_workflows.py`, `core/mutants.d/guards.txt` (concluding PR) | Narrowing `--rows` to `--only core`, adding `if: github.event_name == 'push'` or `continue-on-error: true`, or wiring `TESTS` to `needs.mutants.result`. | `test_workflows.py` fails on every workflow mutation. |
| **Release action SHA pinning** | `.github/workflows/release.yml`, `core/test_workflows.py`, `core/mutants.d/guards.txt` (concluding PR) | Replacing `actions/setup-python@6d4fd22...` with `@v7` (block or inline YAML step). | `test_workflows.py` fails, rejecting any unpinned action ref. |
| **CI script exit-code propagation** | `core/test_mutant_control.py`, `core/test_wheel_sweep.py`, `core/test_site_check.py`, `core/mutants.d/ci-exits.txt` (concluding PR) | 10 planted regressions across `run_tests.py` (dropping `failed += 1`, forcing `return 0`, skipping untested tools / failed `ci-extra.sh` / empty scan / pytest crash), `check_wheel_sweep.py` (`sys.exit(0)`), and `site-check.py` (`return 0` on errors or missing `index.html`). | Each planted regression fails its test with a non-zero exit assertion. |
| **DEHú read-only poller invariant** | `spanish-poller/test/never-accepts.test.js` (concluding PR) | Adding an unexpected click (e.g. «Aceptar») or removing a download filter in `gwt_spanish_poller.js` against a fake DOM that records every action. | `node --test` fails, reporting the unmodeled click or disallowed download. |
| **Strict JSON duplicate-key & `NaN` rejection** | `fetch/tests/test_index_locator.py`, `fetch/tests/test_surname_clusters.py`, `gwt_research/test_variant_queries.py`, `*/mutants.d/strict-json.txt` (concluding PR) | 6 mutant rows replacing `object_pairs_hook` with `dict` or `parse_constant` with `float`. | Targeted unit tests fail when duplicate keys or `NaN`/`Infinity` are accepted. |
| **Standalone boundaries & constant parity** | `core/test_boundaries.py`, `core/mutants.d/guards.txt` (concluding PR) | Planting `import gwt_core.rules` or `importlib.import_module("gwt_core")` in `apply/gwt_apply/lock.py`, changing `APPLY_LOCK` in `check/gwt_check/tree.py`, changing `PASSES = 10` to `12`, or altering `queue/gwt_queue.py:RESULTS`. | `test_boundaries.py` fails on every boundary or constant-drift mutation. |
| **All-tool docs CLI flag & Python-floor check** | `core/gwt_core/doccheck.py`, `core/test_doccheck.py`, `core/test_python_version.py`, `core/mutants.d/guards.txt` (concluding PR) | Planting `` `gwt-gate status --no-such-flag` ``, an unknown flag in `docs/spanish-poller.md`, a prose-only flag on `mark-known`, disabling bracket stripping in `doccheck.py`, or naming a Python below the required one in `docs/queue.md`. | `test_doccheck.py` and `test_python_version.py` fail, naming the offending page and token. |
| **Bad-input exit-2 ratchet** | `core/test_bad_input.py`, `core/mutants.d/guards.txt` (concluding PR) | Taking `BadInput` out of the handler in `check/gwt_check/cli.py` that turns it into exit `2` (or leaving a fixed tool in the allowlist). | `test_bad_input.py` fails on a traceback/exit-1 regression and on any stale allowlist entry. |
| **Reader-to-rank candidate contract** | `core/test_rank_contract.py`, `core/mutants.d/guards.txt` (concluding PR) | Emitting string years (`str(dy)`), swapping event kinds (`death` → `burial`), dropping years (`None`) or raw dates (`dokuklik`), or suppressing `ValueError` in `rank/gwt_rank.py`. | `test_rank_contract.py` fails, naming the broken source adapter or rank check. |
| **MyHeritage browser pacing, paywall & session mode** | `myheritage/test_gwt_mh_browser.py`, `myheritage/mutants.d/browser.txt` (concluding PR) | 14 mutant rows disabling rest pauses, caching paywall as `200`, skipping `os.chmod(..., 0o600)`, dropping the `POST` GraphQL filter, or accepting non-image content types. | `test_gwt_mh_browser.py` kills all 14 mutant rows. |
| **DIGIBIB & PARES reader guards** | `fetch/tests/test_fetch.py`, `fetch/mutants.d/digibib.txt`, `read/test_gwt_pares.py`, `read/mutants.d/pares.txt` (concluding PR) | 5 DIGIBIB mutant rows (re-fetching finished pages, saving HTTP errors/HTML as images, crashing on missing link, exiting `0` on missing page) and 1 PARES mutant row (crashing on a linkless row). | Targeted fetch and read suites kill all 6 mutant rows. |
| **Performance index work-count guards** | Per-package perf tests (`#369`) | Reverting any of the 9 new indexes to a full linear scan. | Operation-count assertions fail while parity tests confirm identical output. |

### Allowlists at the End of the Sweep

The guards were written against the baseline, with lists of the places that broke each rule then. The merged fixes emptied almost all of them:

| List | Before | Now | What happened |
|---|---:|---:|---|
| Bad input that still ends in a traceback (`KNOWN` in `core/test_bad_input.py`) | 32 | 6 | `#366`, `#370` and `#371` fixed 26. Left: `gwt-clues` on a folder or a non-UTF-8 file, `gwt-books` on a non-UTF-8 log, `gwt-book-queue` on a missing file, and `gwt-gate` and `gwt-fscache` when `--dir` is a file. |
| Doc examples with an option the tool does not have | 6 | 0 | The docs refresh fixed the examples. The list is gone, so any new one fails. |
| Pages that name a Python older than 3.11 | 6 | 0 | The docs refresh fixed the pages. The list is gone. |
| Sources `gwt-rank` refuses | 2 | 0 | `#366` made it read a year written as text. The list is gone. |
| Sources whose dates `gwt-rank` ignored | 5 | 0 | `#366` made it read a `date` with no `year`. The test now checks the years `gwt-rank` reads for every source. |

### Lenses Without a Mechanical Guard

- **Structure and Reader load:** Module decomposition and hop counts are engineering judgments; rigid line-count or complexity caps create brittle splits around high-mutant files.
- **Comments:** Distinguishing "explains why" from "restates code" cannot be linted reliably. Constraint comments that *could* be checked mechanically (`APPLY_LOCK`, `PASSES`, `RESULTS`/`SEARCHED`) were promoted into `core/test_boundaries.py`.
- **Naming and consistency:** Harmonizing Spanish/English CLI flags and legacy subcommand names is an external contract decision rather than a lint rule.
- **Dependencies (manual benchmark & Node floor):** The Python package build floor (`hatchling>=1.26`) and runtime floor (`>=3.11`) are enforced by `pyproject.toml` and the Python 3.11 `wheel` CI job. Choosing a Node floor for `spanish-poller` remains an owner decision.

---

## 4. Blocked or Deferred Units

| Item | Reason Deferred |
|---|---|
| **`PERF-09` (copy-once mutant runner in `.github/scripts/run_tests.py`)** | Kept out of `#369` to avoid changing CI runner isolation semantics during a tool-performance PR. Per-mutant copies guarantee clean state; per-file test selection would change the definition of a killed mutant and requires an owner decision. |
| **`PERF-12`–`PERF-19` (low-impact memory & constant-factor items)** | Small payoff relative to risk (`gwt_couple` closed-village memo, queue/ledger flat-file rewrites, `add_note` double read, minor `check` memoization, streaming `fingerprint`), or contract-changing (`PERF-17` thumbnail checksum reuse, `PERF-19` `--allow-living` `namesake_of` cap). |
| **`read/gwt_reader.py:409` cache-`forget` race** | Deferred in `#371`. The race costs at most one redundant HTTP fetch, and closing it would require cross-process locking on every cache store. |
| **`batch/gwt_batch.py` mid-run `outcomes.tsv` symlink host-pause retention** | Deferred in `#370`. Replacing `outcomes.tsv` with an escaping symlink mid-run now halts immediately with exit `2` and names the link. Preserving an active host pause across that tampering case would require a second state file. |
| **Mid-run tree edits after `gwt-run` apply begins / manual rerun after exit 4** | Automatic retries stop safely with exit `4` and name the conflicting object (`#371`). A subsequent manual rerun of the same `gwt-run` intentionally applies the list's value, documented in [run.md](run.md). |
| **High-churn structural splits (`STRUCT-04` per-source extraction, `STRUCT-05` full `ops.py:validate`, `READ-01` `gwt_ledger.py:main`, `READ-10` `rawstore_doctor.doctor` & `wedding_baptism._match`)** | Deferred because each spans dozens of tightly pinned mutant rows (`27`–`89` rows per file) for modest readability gain beyond the clean seams already landed in `#362`. |
| **Unclassified third-party docs (`.beads/README.md`, `.agents/skills/beads/SKILL.md`)** | Maintainer-local task-tracker boilerplate excluded per `AGENTS.md`. |

---

## 5. Owner Decisions List

Every item below changes a documented contract, product rule, or repository setting. None was implemented without owner sign-off. IDs in brackets are the sweep's own finding numbers. File and line references are to the baseline `3b0ac5f`. `D-RES-04` (signed decimal coordinates in `gwt-import-gedcom`) is not listed because `#370` settled it: they are accepted and documented in [import-gedcom.md](import-gedcom.md).

### 5.1 Core Tree Safety, Lint & Gate

| ID | Summary | Evidence | Proposed Acceptance Criteria |
|---|---|---|---|
| **D-CORE-01** (`V1:07a`) | Should `gwt-apply --snapshot` detect a namesake *renamed* after the snapshot? | `apply/gwt_apply/snapshot.py`, [apply.md](apply.md) (limits check to types that gained/lost an object) | **If yes:** compare folded names of changed persons against planned `add_person` ops and refuse on collision; update [apply.md](apply.md). **If no:** keep current documented limit. |
| **D-CORE-02** (`V1:26`) | Should `gwt-lint` treat a full date written as plain text (`text: 10 April 2001`) as an exact date? | `lint/gwt_lint/rules_tree.py` | **If yes:** parse full calendar text dates as exact and flag them under the living-date rule with regression tests. **If no:** document that `text:` dates are exempt. |
| **D-CORE-03** (`V1:27`) | Should `gwt-lint` `living-date` and `living-place` rules cover `link_event`? | `lint/gwt_lint/rules_tree.py`, [lint.md](lint.md) | **If yes:** apply both living rules to events attached via `link_event`, add tests/mutants, and list `link_event` in [lint.md](lint.md). **If no:** state the exclusion explicitly in [lint.md](lint.md). |
| **D-CORE-04** (`V1:31`) | Should `gwt-gate` refuse `--burst` without a valid finite positive `--cooldown`, or document the current behavior? | `gate/gwt_gate.py:550` (`burst 1` with `0`/`NaN` gives no spacing; `inf` raises `OverflowError`) | **If refuse:** exit `2` on invalid/missing cooldown when `--burst` is set, and guard non-finite floats. **If document:** reject `NaN`/`inf` and document `cooldown=0` in [gate.md](gate.md). |
| **D-CORE-05** (`V3:unnumbered`) | Should `gwt-check selftest` also plant and verify the 3 `public.LEAKS` checks? | `check/gwt_check/public.py:26`, `CONTRIBUTING.md:11` | **If yes:** extend `selftest` (or add `public` self-test) with planted leak fixtures. **If no:** clarify `CONTRIBUTING.md:11` that `selftest` covers `checks.CHECKS` (60 kinds) only. |

### 5.2 Living-Person Cutoffs & Privacy Policy

| ID | Summary | Evidence | Proposed Acceptance Criteria |
|---|---|---|---|
| **D-PRIV-01** (`V4:D1`) | Allow standalone `check/gwt_check` to import `gwt_core`? | `check/gwt_check/checks.py`, `core/test_boundaries.py` | **If yes:** update `check/gwt-check` path setup, relax the `gwt_check` boundary guard, and migrate shared rules one PR at a time. **If no:** keep `check/gwt_check` strictly zero-`gwt_core`. |
| **D-PRIV-02** (`V4:D2`, `V2:07`) | Raise the living-person cutoff from `100` to `110` years in `leads`, `importxl`, and `queue.frontier` (and align `>` vs `>=` in `importxl`)? | `leads/gwt_leads.py`, `importxl/gwt_import_excel.py:41`, `queue/gwt_queue.py:425`, [import-excel.md](import-excel.md) | **If yes:** switch all three to `110` years, update tests, docs, and `CHANGELOG.md` (`### Change lists`). **If no:** keep `100` and document why each tool differs from `gwt_core.rules.LIVING_YEARS`. |
| **D-PRIV-03** (`V4:D3`) | Replace the fixed `1900` cutoff in `kinship/gwt_siblings.py` and `report/gwt_estimated_years.py` with rolling `this_year - 110`? | `kinship/gwt_siblings.py`, `report/gwt_estimated_years.py`, `trees/gwt_trees.py` | **If yes:** adopt rolling `Y - 110` (note: reveals people born `1901`–`1915` currently hidden) with updated tests and docs. **If no:** keep fixed `1900` as documented. |
| **D-PRIV-04** (`V2:32`) | Should `gwt-siblings` and `gwt-consulta` redact private people regardless of birth/death dates? | `kinship/gwt_siblings.py:155-164`, `kinship/gwt_consulta.py:34-36`, [siblings.md](siblings.md) | **If yes:** redact private people across cards, surname years, relatives, and chains regardless of dates, updating `test_gwt_siblings.py`. **If no:** keep current date-exception rule. |

### 5.3 Research, Archive & Parser Behavior

| ID | Summary | Evidence | Proposed Acceptance Criteria |
|---|---|---|---|
| **D-RES-01** (`V2:05`, `V6:02`, `#370`) | Should ancestor walks (`gwt-collapse`, `gwt-siblings`, `gwt-fan`, `gwt-consulta`) and `gwt-gaps`/`gwt-dupes`/`gwt-who` exclude `Adopted`, missing, or `Unknown` parent links? | `kinship/gwt_collapse.py:68-98`, `kinship/gwt_gaps.py:46-48`, `acts/gwt_who.py:115-125`, [collapse.md](collapse.md), [gaps.md](gaps.md) | **If yes:** define one explicit allowed-relation set per tool family and update docs and tests. **If no:** keep current split (`Foster`/`Step`/`Sponsored` excluded in ancestor walks; `Adopted` and `gwt-gaps`/`gwt-dupes`/`gwt-who` unchanged). |
| **D-RES-02** (`V2:06`) | Should `gwt-fetch murcia` fetch pages outside the requested range when detecting copied predecessors? | `fetch/gwt_fetch/murcia.py:91-123` | **If yes:** allow bounded predecessor probe behind `--pages` start and document the extra request. **If no:** restrict requests strictly to the selected pages. |
| **D-RES-03** (`V2:12`) | How should `gwt-books` handle registers whose image dates are not in chronological order? | `books/gwt_books.py:80-96,174-213`, [books.md](books.md) | **Choose one:** (a) flag inverted brackets and suppress the search zone, or (b) support unordered registers explicitly with tests. |
| **D-RES-05** (`#370`) | Should `gwt-import-gedcom` rename colliding keys automatically instead of refusing them? | `gedcom/gwt_gedcom/mapping.py`, [import-gedcom.md](import-gedcom.md) | **If yes:** define a deterministic suffix scheme preserving non-colliding keys and add tests. **If no:** keep explicit refusal naming both source xrefs. |
| **D-RES-06** (`V2:25`, fork `#739`) | Tune `gwt-batch` title-based error-page detection (avoiding false positives like `Entry 14042`/`Terror` while catching `403 Forbidden`/`Acceso prohibido`)? | `batch/gwt_batch.py:121-140,286-319` | **If yes:** adopt word-bounded status/error patterns tested against both positive error-page and negative ordinary-title fixtures (including `Forbidden marriages in Villa`). **If no:** keep current matcher. |
| **D-RES-07** (`V2:27`) | Should `spanish-poller` fall back automatically to `<id>.prev.json` if `<id>.json` is corrupt? | `spanish-poller/gwt_spanish_poller.js:771-774` | **If yes:** load `.prev.json` with a stderr warning when current JSON fails to parse. **If no:** keep manual recovery on corrupt state. |
| **D-RES-08** (`V2:30`) | How should `gwt-import-dna` interpret ambiguous comma cM values such as `3,500`? | `dna/gwt_dna.py:92-115,246-267` | **Choose one:** keep current default (`3500.0`), add an explicit `--decimal` / locale flag, or flag ambiguous values for review. |
| **D-RES-09** (`V2:31`) | Should `gwt-kinship` set `verified: true` on `descendiente` and `politico` rows when their paths are verified? | `kinship/gwt_kinship.py:67-135`, `kinship/gwt_kinship_cli.py:37-41` | **If yes:** compute `verified` for descendants and their spouses while keeping ancestor/collateral lists unchanged. **If no:** document that `verified` covers upstream/collateral reports only. |
| **D-RES-10** (`V2:09`, `V6:10`) | Should `gwt-rank` / `gwt-read boe` expand transliteration or given-name spelling variants (e.g. `José`/`Josepha`) and change durable filename slugs? | `rank/gwt_rank.py`, `read/gwt_reader.py`, `read/gwt_boe.py:225-227` | **If yes:** define a versioned variant table in locale TOML and keep existing filename slugs backward-compatible. **If no:** keep exact folded comparison. |
| **D-RES-11** (`V6:18`) | Should `gwt-negative` treat `?` or `tbd` in `no_cubierto` as `PARCIAL` instead of `firme`? | `kinship/gwt_negative.py:17,147`, [negative.md](negative.md) | **If yes:** separate `no_cubierto` placeholders from `EMPTY`, emit `PARCIAL` for `?`/`tbd`, and update [negative.md](negative.md). **If no:** keep current behavior. |
| **D-RES-12** (`V6:19`) | What JSON schema should `gwt-owc parse` emit for URLs carrying both an `ark` and an `owc` parameter? | `film/gwt_owc.py:66-70`, `film/test_gwt_owc.py:26-28` | **Choose one:** attach optional `owc`/`waypoint`/`path`/`cc` keys onto the `kind: "ark"` object, or add a new `kind: "viewer"` preserving one JSON line per argument. |
| **D-RES-13** (`V6:24`) | Should `gwt-dispensas` suppress negated phrases (`sin impedimento`, `no resultó impedimento`)? | `novelty/gwt_dispensas.py:131-138` | **If yes:** add tightly scoped negation patterns in locale TOML and assert `"con dispensa de consanguinidad, sin otro impedimento"` still matches. **If no:** keep current behavior. |
| **D-RES-14** (`#370`, `V2:13`) | Should `gwt-queue list` refuse non-queue TSVs, and should BOM handling extend beyond `queue` and `ledger`? | `queue/gwt_queue.py`, `novelty/`, `leads/` | **If yes:** enforce header validation in `gwt-queue list` (exiting `2`) and define which strict TSV readers accept UTF-8 BOM. **If no:** keep `list` lenient and BOM handling scoped to `queue`/`ledger`. |
| **D-RES-15** (fork `#709`, `#715`, `#718`, `#731`, `#734`, `#742`) | Optional feature ports from fork triage: wider dates in `wedding_baptism.py` (`#709`), a keep-existing option for `gwt-queue add --dedupe` (`#715`), `query --resume --range` (`#718`), exit code `3` for undated namesakes in `gwt-padron seguir` (`#731`), hyphenated surname match `Dela-Nada` (`#734`), and Sarthe row in `leads/archives/FR.tsv` (`#742`). | `check/gwt_check/wedding_baptism.py:147`, `queue/gwt_queue.py`, `padron/gwt_padron.py:256`, `leads/archives/FR.tsv` | Approve individually as small standalone feature PRs with unit tests and docs updates. |

### 5.4 CLI Exit Codes, Dispatcher & Unwired Modules

| ID | Summary | Evidence | Proposed Acceptance Criteria |
|---|---|---|---|
| **D-CLI-01** (`V5:NAME-01`) | Should `core/gwt_core/cli.py:TOOLS` include all 91 scripts (adding 57), or stay a curated subset? | `core/gwt_core/cli.py:1,10-45`, [development.md](development.md), `README.md:35` | **If add all:** register the 57 scripts in `TOOLS` and add a CI guard that `TOOLS` matches `[project.scripts]`. **If curated:** update `core/gwt_core/cli.py:1` docstring to match `README.md:35` and [development.md](development.md). |
| **D-CLI-02** (`V5:ERR-03`, `V5:ERR-06`, `V5:BND-11`) | Standardize bad-usage exit codes (`1` → `2` in `books`, `film`, `sweep`, `rawstore`, `fetch`; `64` vs `2` in `read/`; bad-file exit in `gwt-mh normalize`)? | `books/gwt_books.py`, `film/gwt_film.py`, `rawstore/gwt_rawstore.py`, `read/gwt_reader.py`, `myheritage/gwt-mh` | **If yes:** update exit codes in a single documented breaking-change release with updated docs and tests. **If no:** keep existing exit codes and document each tool's contract explicitly. |
| **D-CLI-03** (`V5:ERR-02`) | Should `gwt-mh` return a distinct exit code when a GraphQL search response is dropped by `_on_response`? | `myheritage/gwt_mh_browser.py:181`, `myheritage/gwt_mh.py:34` | **If yes:** avoid caching the incomplete page as `200` and return a non-empty error/retryable exit code. **If no:** keep current `? total` / exit `2` behavior. |
| **D-CLI-04** (`V5:ERR-05`) | Should read-only TSV commands (`gwt-clues`, `gwt-coverage`, `gwt-film show`, `gwt-dispensas`) exit `2` on wrong headers instead of returning `0` rows? | `novelty/gwt_clues.py`, `novelty/gwt_coverage.py`, `film/gwt_film.py`, `novelty/gwt_dispensas.py` | **If yes:** validate required header columns and exit `2` on mismatch (leaving documented empty-ok tools like `gwt-georef --registro` untouched). **If no:** keep silent empty output. |
| **D-DEAD-01** (`V4:D4`) | Wire into CLI/docs or remove 6 unused/unwired items: `myheritage/gwt_mh.py:153` `EXIT_FOR`, `wikitree/wikitree.py`, `cross/variantes.py`, `kinship/gwt_connections.py`, `vueread/gwt_vueread/`, and `fetch/gwt_fetch/cli.py:181` `--threads`? | `pyproject.toml:136-144`, [trees.md](trees.md), [variantes.md](variantes.md), [fetch.md](fetch.md) | Decide keep/wire vs remove per item; any removal must update `pyproject.toml`, `zensical.toml`, `docs/`, tests, and `CHANGELOG.md`. |

### 5.5 Dependencies

Open security and repository-setting decisions are left out of this public page. To report a security problem, follow [SECURITY.md](https://github.com/GeiserX/gramps-web-toolkit/blob/main/SECURITY.md).

| ID | Summary | Evidence | Proposed Acceptance Criteria |
|---|---|---|---|
| **D-DEP-01** (`V3:DEP-03`, `DEP-05`) | Align `spanish-poller` Node floor (keep Node 18 with pinned Playwright vs raise to Node 20+ with a lockfile), and decide whether to add a `[images]` extra alias alongside `[crop]`. | `spanish-poller/package.json:9`, `pyproject.toml:25-27`, [spanish-poller.md](spanish-poller.md) | **For Node:** pick `>=18` or `>=20`, commit `package-lock.json`, and test in CI at that floor. **For extras:** keep `[crop]` documented or add `[images]` alias. |

---

## 6. Before and After Contract Inventories

| Contract Surface | Before (`3b0ac5f`) | After Sweep | Match? |
|---|---|---|---|
| **CLI entry points** | 92 Python scripts in `[project.scripts]` (including 34-tool `gwt` dispatcher) + 1 Node CLI (`gwt-spanish-poller`) = 93 commands. | Same 93 commands and 34 `gwt` dispatcher entries. One new flag (`gwt-apply --retry-guard`) added for `gwt-run` retry safety (`#371`) and documented in [apply.md](apply.md) and [run.md](run.md). `gwt-import-gedcom --help` now lists its existing `count` subcommand (`#370`). | **Matches** (additive flag + help accuracy fix) |
| **Exit-code contracts** | Documented per-tool exit codes (`0` ok, `1` findings/conflict, `2` usage/bad input, plus specialized codes in `gwt-run`, `gwt-gate`, `gwt-read`, `gwt-mh`, `gwt-spanish-poller`). | Identical documented exit codes. Clear bug fixes restore promised exit `2` (without tracebacks) on malformed dumps/configs/CSV/SQLite inputs (`#371`, `#370`), exit `2` on unknown place in `gwt-book-gaps` (`#366`), and exit `64` on symlink-escaping output dirs in `gwt-mh` (`#370`). | **Matches** (clear bug fixes only) |
| **Standalone isolation** | `apply/gwt_apply` and `check/gwt_check` have zero `gwt_core` imports. | Identical, and now mechanically enforced on every PR by `core/test_boundaries.py` (concluding PR). | **Matches** |
| **Python & build floor** | `requires-python = ">=3.11"`; build backend `hatchling>=1.24` (broken on `1.24`–`1.25` for `license-files`). | `requires-python = ">=3.11"`; build backend `hatchling>=1.26` (`#369`, verified against `1.25` failing and `1.26` building cleanly). | **Matches** (build metadata bug fix) |
| **Runtime dependencies** | Base: `requests>=2.28` only. Optional extras: `mh` (`playwright>=1.40`), `crop` (`Pillow>=10`). | Identical (`requests>=2.28`, `mh`, `crop`). | **Matches** |
| **File, JSON & TSV formats** | `gwt-apply-snapshot/1`, `gwt-run/1`, change-list JSONL (52 ops), `manifest.tsv`, `cola.tsv`, `ledger.tsv`, `fscache`, `rawstore`, and `spanish-poller` state JSON/TXT. | Identical schemas and wire formats. Adds packaged `rank/gwt_rank_dates.toml` data file (`#366`), strict manifest/TSV validation on damaged inputs (`#366`, `#370`), optional `size`/`sha256` metadata in new `fscache` entries with legacy compatibility (`#366`), and owner-only `0600`/`0700` permissions on newly written sensitive files (`#371`, `#370`). | **Matches** (clear bug & privacy fixes only) |

**Contract verdict:** The before and after observable contracts **match**, except for the named clear bug and privacy fixes documented in [#366](https://github.com/GeiserX/gramps-web-toolkit/pull/366), [#371](https://github.com/GeiserX/gramps-web-toolkit/pull/371), and [#370](https://github.com/GeiserX/gramps-web-toolkit/pull/370).
