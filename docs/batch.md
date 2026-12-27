---
title: "Turn research tasks into lookup URLs: gwt-batch"
description: "Build public lookup URLs for the open tasks in a queue, and fetch them one at a time with robots.txt checks, a delay per host and a saved log."
---

# gwt-batch

Builds public lookup URLs for open tasks whose `next_at` is due. Use `--fetch` to download results.

```bash
gwt-batch --queue cola.tsv --templates sources.tsv --limit 20                 # print: id, source, URL
gwt-batch --queue cola.tsv --templates sources.tsv --fetch --out raw/ --delay 10
```

The template file has one row per source: `source` (the queue's source key), `url` with `{query}` and `{label}` placeholders, `delay` in seconds, `note`. See `batch/sources.example.tsv`. Only searches that work with a plain GET belong in a template. The tool does not check a template for tokens or logins, and it fetches any URL that `robots.txt` allows. So never put a token, a session or a login form in a template. The tool never solves a captcha.

The tool checks `robots.txt` first. It skips disallowed URLs and stops requesting a host after a 401, 403 or 429, after any answer that carries a `Retry-After` header, or after a page showing a captcha or rate limit. The same holds for the `robots.txt` answer. A page that comes back with `Retry-After` is still saved, but the host gets no further request; an error with `Retry-After` counts as blocked, not as an error to retry. Requests for results run one at a time, with a per-host delay of eight seconds by default. The template and command-line delays must be finite and nonnegative. The larger delay applies.

Fetched pages go to `OUT/<task id>.html`. The queue stays unchanged by default. With `--fetch --mark`, blocked or denied tasks are marked done with that result. Successful pages still need review. To reopen marked tasks with pages you already saved, use `gwt-batch --queue cola.tsv --adopt DIR --out raw/`. Name each file after its task id, for example `q1.html`. `DIR` may be `--out` itself: a page already there is taken in place. The page is logged in `outcomes.tsv` before the task reopens: when the log cannot be written, the tasks stay closed and the same command can be run again. Keep the queue, URLs, pages and logs private.

A page is only ever written inside `--out`. A task whose id is not a plain file name (it holds `/`, `\`, or is `..`) is not requested: it is logged as an error in `outcomes.tsv`, and `--adopt` skips it with a notice. A link under `--out` cannot move a page or a log either: when `<task id>.html`, `outcomes.tsv` or `manual.tsv` is a link that names a file outside `--out`, the run exits 2 before any request, and `--adopt` exits 2 before it copies a page or changes the queue. That check comes first: the logs of an earlier run are not deleted, and `--resume --mark` marks no task from an `outcomes.tsv` that a link brings from outside `--out`. Each log is checked again every time a row is added, so a link put there while the run lasts stops the run with exit 2 and takes no row. `--out` itself may be a link, and so may a file that stays inside it.

Every fetch is logged in `OUT/outcomes.tsv` as it happens (and the ones that need a person in `OUT/manual.tsv`), so an interrupted run loses nothing. A second run with `--resume` reads them and skips each task that already has a saved page or a final state (blocked, denied); errors and new tasks are tried again. A blocked or denied task that is in `outcomes.tsv` but not in `manual.tsv`, because the earlier run stopped between the two, is added to `manual.tsv`. A host the earlier run left alone (a blocked result, or any answer with `Retry-After`) stays left alone: its retried tasks are logged as skipped and not requested. Completed tasks do not count toward `--limit` on resume. Without `--resume` both logs start fresh.

Exit 0 when a URL was built, 1 when no open task has a template, 2 on a bad template file or a queue file that cannot be read or is not a queue. The queue file is checked before any request, as `gwt-queue` checks it before a save: its first line that is not blank must be the queue header, and no row may hold more cells than the header. A queue file that does not exist yet has no open task, so it is exit 1.
