# External endpoints tried

One row per outside address someone tried, so the next person does not repeat the test and does not guess. A row says what was opened, what happened, on what date and who tried it. It is a record of one try, not a promise: a site can change. Add a row when you try a new address, and add a new row (do not overwrite) when a later try gives another result.

This page records tries made in a browser by a person or an agent a person directs. It is not a list of addresses a program may fetch. What a site's robots.txt says is in its own column, and a program in this repository keeps to it.

| site | endpoint | what was tried | result | robots.txt | date | who |
|---|---|---|---|---|---|---|
| genae.org | `/buscar` with the fields in the address: `?n=&a1=&a2=&r=mu&l=20&d=&h=&t=` | the search address opened in a browser | the fields were applied and the search ran | `/buscar/` is disallowed to robots | 2026-12-07 | two reading agents |

## Rules for a row

- `endpoint` is the path and the field names, never a name, a surname of a living person or any value from a private tree.
- `result` says only what was seen: opened, applied the fields, ignored them, asked for a login, blocked. Do not write a guess.
- `robots.txt` is copied from the site on the day of the try. A disallow for robots means nothing automatic: no script, no loop, no cron. Only a browser with a person, or an agent a person directs, at a person's pace.
- A block (401, 403, 429, a challenge) is a result. Write it down and stop; do not look for a way round it.

See also [gwt-geneanet](geneanet.md) for the Genae addresses `gaps --genae-urls` prints, and [Hard-won lessons](hard-won.md) for the rate limits behind these rules.
