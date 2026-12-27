---
title: "Genealogy site addresses tried, and what each returned"
description: "A log of outside addresses that were tried, with the conditions, the result, the robots.txt rule and the date, so you can skip a test already done."
---

# External endpoints tried

One row per outside address someone tried, so the next person does not repeat the test and does not guess. A row says what was opened, the conditions of the try (browser or automatic read, with or without a login, pace), what happened, on what date and who tried it. When two tries disagree, keep both rows: the conditions are what tell them apart. It is a record of one try, not a promise: a site can change. Add a row when you try a new address, and add a new row (do not overwrite) when a later try gives another result.

This page records tries made in a browser by a person or an agent a person directs, and an automatic read when it was a mistake, marked "do not repeat". It is not a list of addresses a program may fetch. What a site's robots.txt says is in its own column, and a program in this repository keeps to it.

| site | endpoint | what was tried | conditions | result | robots.txt | date | who |
|---|---|---|---|---|---|---|---|
| genae.org | `/buscar` with every field in the address: `?n=&a1=&a2=&r=mu&l=20&d=&h=&t=` | the address opened | browser, no automatic reader, a person or an agent directed by a person | the fields were applied and the search ran | `/buscar/` is disallowed to robots | 2026-12-07 | two reading agents |
| genae.org | `/buscar` with the short form `?a1=&a2=&r=mu&d=&h=` | the address opened once, with two common surnames and a year range | browser, new session, no login, one request | the form was filled and the search started by itself: baptisms listed, and the marriage and death tabs showed counts | `/buscar/` is disallowed to robots | 2026-12-07 | a reading agent |
| genae.org | `/buscar` with parameters in the address (long or short form: not recorded) | the address opened; then the surname and the years typed by hand and sent with Enter | cloud browser, no login, session already open in a normal tab; new or reused session: not recorded; exact browser setup: not recorded | the form loaded but the search did not start; typing the fields by hand and pressing Enter worked, rows readable | `/buscar/` is disallowed to robots | 2026-12-07 | a reading agent |
| genae.org | `/buscar` with the short form `?a1=&a2=&r=mu&d=&h=` | one automatic read of the address with a page reader | automatic read, no person in a browser | an empty page (it loads by JavaScript); it does not say whether the fields apply. Do not repeat: automatic read under /buscar/ | `/buscar/` is disallowed to robots | 2026-12-07 | a reading agent |
| genae.org | `/buscar/ayuda` | one automatic read of the help page | automatic read, no person in a browser | the help text (each text is a prefix). Do not repeat: automatic read under /buscar/ | `/buscar/` is disallowed to robots | 2026-12-07 | a reading agent |
| familysearch.org | `/service/search/fulltext/search` (`q.surname`, `q.anyPlace`, `count`) | a full-text search | a reading agent directed by a person, same-origin fetch from the person's signed-in session, at least 5 s between requests. One try, not a pattern to widen | worked: OCR text with the ark of the image. This is the text index, not the images. Coverage seen in the index: Santomera baptisms 1813-1889 and deaths 1884-1974, Esparragal baptisms to 1907; Santomera marriages before 1891 are restricted. Another reading found the images of Esparragal baptisms restricted from 1903 on | read from www.familysearch.org/robots.txt on 2026-12-07: Disallow for `/ark:/61903/1:` and `/ark:/61903/2:`, `/Search/`, `/search/all-collections/results/`, `/*/search/catalog/results`, `/tree/` paths and `/service/temple/cards`; no disallow seen for `/service/search/fulltext` or for the images `/ark:/61903/3:`. The host the service really answered from may differ and was not read | 2026-12-07 | a reading agent |
| familysearch.org | images by ark (`dist.jpg`, sent in chunks as base64) | the image of a page of a book | a reading agent directed by a person, same signed-in session, batches of at most 10 minutes. One try, not a pattern to widen | worked for books that are not restricted; restricted books do not download. No 403 and no limit hit in those batches | read from www.familysearch.org/robots.txt on 2026-12-07: Disallow for `/ark:/61903/1:` and `/ark:/61903/2:`, `/Search/`, `/search/all-collections/results/`, `/*/search/catalog/results`, `/tree/` paths and `/service/temple/cards`; no disallow seen for `/service/search/fulltext` or for the images `/ark:/61903/3:`. The host the service really answered from may differ and was not read | 2026-12-07 | a reading agent |

## Rules for a row

- `endpoint` is the path and the field names, never a name, a surname of a living person or any value from a private tree.
- `result` says only what was seen: opened, applied the fields, ignored them, asked for a login, blocked. Do not write a guess.
- `robots.txt` is copied from the site on the day of the try. A disallow for robots means nothing automatic: no script, no loop, no cron. Only a browser with a person, or an agent a person directs, at a person's pace.
- A block (401, 403, 429, a challenge) is a result. Write it down and stop; do not look for a way round it.

See also [gwt-geneanet](geneanet.md) for the Genae addresses `gaps --genae-urls` prints, and [Hard-won lessons](hard-won.md) for the rate limits behind these rules.
