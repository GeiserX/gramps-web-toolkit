---
title: "Cache answers from rate-limited websites: gwt-fscache"
description: "Keep good answers from FamilySearch and similar sites on disk, so a request still in the cache makes no network call and uses no rate limit."
---

# gwt-fscache

FamilySearch and similar sites block an account or an IP address after too many requests. Research agents ask for the same record, image or film listing again and again. `gwt-fscache` keeps every good answer on disk, so a repeated request costs zero network calls and does not use up the rate limit.

Standard library only, Python 3.8 or newer.

## What it stores

- **Key:** SHA-256 of method + URL + the request headers named in `vary` (default `accept`), plus a hash of the body for a POST. `authorization` is never part of the key, so a rotated token still hits.
- **Entry:** `<dir>/<2 hex>/<key>.body` (the raw bytes) and `<key>.json` (method, URL, status, response headers, fetch time). The body is written first, then the metadata, each by atomic rename. A read checks the request key, response metadata, byte count and SHA-256 body digest: overlapping writes, missing files and corrupt or old entries without these fields are local misses. A fetch time later than the current clock is also a miss, even during a backwards clock adjustment. `--offline` never fetches on a miss; a normal fetch can refresh an old entry under the existing limits. Upgrading does not prefetch or remove files. Directories are created mode `0700`.
- **Only 2xx answers.** A 403, 429, 5xx or a failed connection (status 0) is returned to the caller and never stored. A block is never replayed as if it were the answer.
- **No secrets on disk.** Request auth headers are not stored; `set-cookie`, `authorization` and `www-authenticate` are dropped from the stored response headers. The bodies are still the user's own authenticated data: keep the cache directory private.

## Freshness

TTLs go by URL pattern, first match wins. `None` means the entry never expires. The defaults (`FAMILYSEARCH_RULES`):

| URL pattern | TTL |
|---|---|
| `/ark:/61903/1:` (indexed records), `/ark:/61903/3:` (images) | never |
| `/service/records/storage/`, `/sls/image/records/`, image and PDF files | never |
| `/search/filmdatainfo/` (images in a film) | 30 days |
| `/platform/tree/`, `/tree/` | 1 day |
| `/search/`, `/service/search/` | 7 days |
| anything else | 7 days |

Pass `rules=[(regex, seconds_or_None), ...]` and `default_ttl=` for another site. `None` keeps entries without expiry; `0` disables reads and writes for matching URLs. It does not delete any entries left by a previous configuration. `GENAE_RULES` keeps a [gwt-read genae](read.md#genae) search for 7 days. `BOE_RULES` keeps a [gwt-read boe](read.md#boe-and-gaceta-de-madrid) search for 7 days and an act PDF for 90 days. `PARES_RULES` is the set [gwt-read pares](read.md#pares) uses:

| URL pattern | TTL |
|---|---|
| `/catalogo/search` (the search form, fetched only for its session cookie) | 0, never read or stored |
| `/catalogo/description/` (one archival description) | 90 days |
| `/catalogo/find?` (a search) | 7 days |

## As a module

Your fetcher has the signature `fetch(method, url, headers, data) -> (status, headers, body)`.

```python
from gwt_fscache import FSCache

cache = FSCache('~/.cache/gwt-fscache')              # GET only by default
status, headers, body = cache.fetch('GET', url, {'accept': 'application/json'}, None, my_fetch)

cached = cache.wrap(my_fetch)                        # drop-in replacement with the same signature
status, headers, body = cached('GET', url, {'accept': 'application/json'})

post_cache = FSCache('~/.cache/gwt-fscache', methods=('GET', 'POST'))   # opt in for deterministic POSTs
```

`cache.lookup(...)` returns the entry or `None` without calling anything. `cache.forget(method, url, headers)` drops one stored answer, so the next fetch asks the site again (gwt-read uses it when canaries void a search). Put your own pacing or rate gate inside `my_fetch`: a hit returns before the fetcher runs, so it skips the gate too.

## As a CLI

```sh
export GWT_FSCACHE_DIR=~/.cache/gwt-fscache

fscache/gwt-fscache get 'https://api.example.org/ark:/61903/1:1:ABCD-123' > record.json
fscache/gwt-fscache get -H 'Accept: image/jpeg' -o page.jpg 'https://api.example.org/ark:/61903/3:1:XYZ9-77'
fscache/gwt-fscache get --offline <url>     # cache only; exit 4 on a miss (useful while blocked)
fscache/gwt-fscache get --refresh <url>     # ignore the cache, fetch, store again
fscache/gwt-fscache stats
fscache/gwt-fscache purge --older-than 90            # declares what it would remove; nothing is deleted
fscache/gwt-fscache purge --older-than 90 --apply    # removes it
fscache/gwt-fscache purge --older-than 90 --json
```

The cache directory is `--dir`, else `$GWT_FSCACHE_DIR`, else `~/.cache/gwt-fscache`. `-H`/`--header` adds a request header and `-o`/`--output` writes the body to a file instead of stdout.

stderr says `HTTP 200 HIT` or `HTTP 200 MISS`. The exit code is 0 for a 2xx and 1 otherwise. Anything that is not an `http:` or `https:` URL (a typo, `file:`, `ftp:`) is refused with exit 2 and one line on stderr, before the cache or the network is touched. The CLI sends no credential of its own: it reads no token variable or file.

## Purging by age

Records and images never expire, so a cache that has read a large film keeps every page for ever. `purge` is the way to give the disk back, and it declares before it deletes:

```sh
fscache/gwt-fscache purge --older-than 90            # dry run: one row per entry, nothing removed
fscache/gwt-fscache purge --older-than 90 --apply    # the same rows, and the old entries are removed
```

| Column | What it is |
|---|---|
| `key` | The cache key, the name of the entry's two files. |
| `url` | The URL the answer was stored for, so the purge can be read before it runs. |
| `age_days` | How long ago it was fetched, or empty when the entry carries no fetch time. |
| `bytes` | What the entry weighs: its body and its metadata. |
| `outcome` | `would remove (dry run)`, `removed`, `removed: its pair was incomplete`, `kept: not old enough`, or `kept: no date to judge it by`. |

- **Nothing is removed without `--apply`.** The dry run reads the metadata and prints the same rows the real run would act on, so a lane can show what it is about to delete.
- **An entry with no date is kept.** A purge that cannot say how old a thing is does not delete it: a damaged metadata file is reported, not guessed at.
- **A body without its metadata, or a metadata without its body, is removed by the age of the file it does have.** Such a pair can never be served (a lookup rejects it), but a body written a second ago whose metadata is still to come is not rubbish: the file's own age keeps it.
- stderr sums the run: how many entries, how many were removed (or would be) and how many bytes that frees.

## Traps

- **Setup in the client defeats the cache.** The first client we wrapped opened its network tunnel at import time, so even a hit set up a connection. Put connection setup, pacing and the rate gate in the miss path, inside the fetcher.
- **Keep auth out of the key.** Session tokens rotate. A key that includes `authorization` misses on every new session, and the cache fills with copies of the same answer.
- **Retries go inside the fetcher.** The cache then sees one final answer per request. A 5xx retried outside the fetcher is just a 5xx, and it is not stored.
- **A 200 can still be a wall.** Only the status decides what gets stored. If a site answers a block or an expired session with a 200 page (a captcha, a login form), that page gets cached. FamilySearch answers those with 401, 403 or 429, which are not stored. For other sites, check the body in your fetcher and return a non-2xx status for a wall. `--refresh` overwrites a bad entry.
- **Empty is not an error.** A 2xx with an empty result (for example, an image with no transcription) is cached on purpose. It is the answer.

## Tests

```sh
python3 -m unittest discover -s fscache
```

The tests use a counting fake fetcher. They prove that 50 repeats of a cached URL make exactly one call. They also patch `urllib.request.urlopen` to fail on any use and check that a hit never reaches it. They check that no error status is ever stored, that records and images survive ten years of clock while searches expire after seven days, that a token rotation still hits, and that no token or cookie reaches disk.
