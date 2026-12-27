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

Manners: `robots.txt` is read first and a disallowed URL is never fetched; one request at a time per host, at least `delay` seconds apart; a descriptive User-Agent; a host that answers 403 or 429, or shows a captcha or "too many requests" page, is left alone for the rest of the run. Pages are saved as `OUT/<task id>.html` for the reader. The queue is never changed: the reader decides if a task is done (`gwt-queue done`).

Every fetch is logged in `OUT/outcomes.tsv` as it happens (and the ones that need a person in `OUT/manual.tsv`), so an interrupted run loses nothing. With `--resume`, a recorded block or denial is not fetched again. An `ok` record skips a fetch only when the current URL and saved bytes match the `.resume` receipt from a successful fetch. An old or changed page (including a plausible page with a newer `error` entry, even if that row ends before the URL), a changed URL after an `ok`, a page showing a block (such as a `Forbidden` title) even if the last log row says `error` or a receipt matches its bytes, or an unknown-only record is held for manual review, not counted as finished or fetched again. If saving the receipt fails, the run records `receipt-error`, does not replace an earlier page, and holds that task for review. Missing, empty and known error pages may be retried under the same robots and rate checks. Without `--resume` both logs start fresh.

Exit 0 when a URL was built, 1 when no open task has a template, 2 on a bad template file.
