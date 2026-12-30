---
title: "Turn research tasks into lookup URLs: gwt-batch"
description: "Build public lookup URLs for the open tasks in a queue, and fetch them one at a time with robots.txt checks, a delay per host and a saved log."
---

# gwt-batch

Turns the open tasks of a `gwt-queue` into one public lookup URL each, and can fetch them politely.

```bash
gwt-batch --queue cola.tsv --templates sources.tsv --limit 20                 # print: id, source, URL
gwt-batch --queue cola.tsv --templates sources.tsv --fetch --out raw/ --delay 10
```

The template file has one row per source: `source` (the queue's source key), `url` with `{query}` and `{label}` placeholders, `delay` in seconds, `note`. See `batch/sources.example.tsv`. Only searches that work with a plain GET can be templated; forms with tokens, logins and captchas cannot, and are not attempted.

Manners: `robots.txt` is read first and a disallowed URL is never fetched; one request at a time per host, at least `delay` seconds apart; a descriptive User-Agent; a host that answers 403 or 429, or shows a captcha or "too many requests" page, is left alone for the rest of the run. Pages are saved as `OUT/<task id>.html` for the reader. Without `--mark` the queue is never changed: the reader decides if a task is done (`gwt-queue done`). With `--mark`, a task that only a person can do is closed in the queue as done with result `blocked` (or `denied` when robots.txt forbids the URL) and a note with the reason, so it counts as not searched and a re-seed does not skip it.

Every fetch is logged in `OUT/outcomes.tsv` as it happens (and the ones that need a person in `OUT/manual.tsv`), so an interrupted run loses nothing. With `--resume`, a recorded block or denial is not fetched again. An `ok` record skips a fetch only when the current URL and saved bytes match the `.resume` receipt from a successful fetch. An old or changed page (including a plausible page with a newer `error` entry, even if that row ends before the URL), a changed URL after an `ok`, a page showing a block (such as a `Forbidden` title) even if the last log row says `error` or a receipt matches its bytes, or an unknown-only record is held for manual review, not counted as finished or fetched again. If saving the receipt fails, the run records `receipt-error`, does not replace an earlier page, and holds that task for review. Missing, empty and known error pages may be retried under the same robots and rate checks. Without `--resume` both logs start fresh.

Two flags change what a run touches:

- `--source KEY` builds only the tasks of one source of the template file; without it every source with a template is used, and `--limit N` still caps the run.
- `--adopt DIR` takes pages a person saved by hand in `DIR` (named `<task id>.html`, `.xml`, `.json`, `.txt` or `.pdf`) for blocked tasks, moves them into `--out` and reopens those tasks, so the legal way past a block is a person's own browser and not a solved captcha.

Exit 0 when a URL was built, 1 when no open task has a template, 2 on a bad template file.

## Budget: stop cleanly instead of emptying the archive

A batch that runs all night is a batch that gets the lane blocked and the morning gone. Three ceilings bound one run, and a run that reaches one of them stops **after** the page it is on, never in the middle of a request:

```sh
gwt-batch --queue cola.tsv --templates sources.tsv --fetch --out raw/ \
  --budget-views 20 --budget-bytes 50000000 --budget-minutes 45
```

| Flag | What it counts |
|---|---|
| `--budget-views N` | Pages fetched in this run. Checked before the next page, so the run stops exactly at N. |
| `--budget-bytes N` | Bytes of pages saved in this run. Counted as they are saved, so a run can pass the ceiling by one page: the page already asked for is finished and logged. |
| `--budget-minutes M` | Minutes since the run started. |

- `0` means no ceiling, which is the default, so nothing changes for a run that does not ask for one.
- A stop is clean: the page in flight is saved, its `outcomes.tsv` row is written, and stderr says which ceiling was spent, what the run used and how many tasks are left for the next run. Nothing is marked in the queue, so those tasks stay open and the next run picks them up.
- The exit code stays 0: the run did what it was allowed to do. A lane that needs to know whether the queue emptied reads the closing line.
