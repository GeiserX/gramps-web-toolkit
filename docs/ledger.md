# gwt-ledger

When several research agents work the same tree at once, they repeat each other's searches. A negative search costs as much as a positive one and leaves nothing in the tree, so nobody sees it was done. `gwt-ledger` is one TSV file every agent reads before a search and appends to after it.

Standard library only, Python 3.11 or newer (`coverage` also reads the tree through the toolkit's core). Run it as `ledger/gwt-ledger` (symlink it onto your `PATH` if you like) or `python3 ledger/gwt_ledger.py`.

## The file

One row per search, tab-separated, with a header line:

| column | meaning |
|---|---|
| `person_key` | slug of the person searched, e.g. `ana-velande-toledo` (or a tree id) |
| `person_label` | readable name |
| `source` | canonical id of where, from the [source registry](#sources): `familysearch`, `gazeta`, `bvph`. Names ending in `-verify`, `-sweep` or `-followup` are reserved for the [research loop](agent-loop.md), which logs those task kinds apart from plain searches (`fs-verify` is stored as `familysearch-verify`); `any` stands for a task with no source |
| `query` | the search, normalized: casefolded, no accents, no punctuation. Letters and digits of every script stay, so `Иван Петров, 1880` is stored as `иван петров 1880` and `Ørsted` as `ørsted` |
| `date` | ISO date of the search |
| `result` | one of the words in [Results](#results) |
| `evidence` | file that holds the result or the negative |
| `agent` | who searched |
| `next_date` | optional ISO date (`YYYY-MM-DD`) to look again; for an appeal, a few days before the deadline, so there is time to act. Any other text, typed into the file by hand, is ignored: the row is never due ([rows written by hand](#rows-written-by-hand)) |
| `control` | the proof a `none` stands on: the `--control-ok` reference ([below](#a-none-needs-proof)) |

The path comes from `--ledger`, else `$GWT_LEDGER`, else `./buscado.tsv`. A write never creates that last default: when no ledger is named, no `--ledger-dir` or `$GWT_LEDGER_DIR` is set and `./buscado.tsv` does not exist, `add` and `import-tsv` exit 2, name the path and write nothing, so a logger run from the wrong folder cannot log into a stray file. An existing `./buscado.tsv` is still written, and with a ledger directory both commands write the agent's lane file as before. The agent name defaults to `$GWT_AGENT`.

## Commands

```sh
export GWT_LEDGER=research/buscado.tsv GWT_AGENT=lane-7

# Before a search. Prints the matching rows (best score first, newest first among equals). Exit 0 if one of them
# is a search that ran (hit, none, partial, out-of-coverage) and is not due again; exit 1 if not; exit 2 on a usage error.
gwt-ledger check --person "Ana Velande Toledo" --source familysearch \
  --query "Villaejemplo baptisms 1801-1850 Ana Velande"

# After it, whatever came of it. A none names the control run that proved the site could answer.
gwt-ledger add --person "Ana Velande Toledo" --label "Ana Velande Toledo" --source familysearch \
  --query "Villaejemplo baptisms 1801-1850 Ana Velande" --result none \
  --control-ok runs/fs-control.txt --evidence research/lane-7/negatives.md

gwt-ledger list --person ana-velande-toledo [--source familysearch]
gwt-ledger stats [--by source]

# Which spellings of a name ever answered: one line per query variant, hits and total searches
# (read-only; a variant never searched is absent, a search without a hit counts under searches).
gwt-ledger variantes --name elena-quarvan-delmor

# Refused with an appeal window: log it with the date to look again, then list what is due.
gwt-ledger add --person ... --source ... --query ... --result denied --next-date 2026-11-10
gwt-ledger due            # rows whose next_date is today or earlier; --on YYYY-MM-DD for another day
```

A ledger written with the older 8 or 9 columns needs no upgrade: its rows read with an empty `next_date` and `control`. The first write rewrites the file under the ten-column header and keeps every row as it was, including the ten-cell rows an older version appended under the old header. A ledger that also holds reading marks keeps their columns. A ledger saved with a byte order mark (a UTF-8 export from a spreadsheet) reads the same: its header is the header, not a row. In a ledger with no header the mark stays part of the first row, so the id of that row does not change and a void that names it still holds.

`add` records the lane from `--agent` (default `$GWT_AGENT`) and the date from `--date` (default today, `YYYY-MM-DD`). `check` accepts `--agent`, `--label` and `--date` too, so a lane can pass both commands the same arguments; on `check`, `--date` is the day the check judges by (whether a `next_date` has arrived). `check --person P --source S` without `--query` asks whether that source was searched for that person at all. `add` skips a row the ledger already holds, in any lane file (same person, source, normalized query, date and result), with a note on stderr naming it and exit 0, so a logger run twice logs each search once, even two runs at the same moment (the check runs under the file's lock); a voided row does not count, so a search run again after a void is logged.

In a script: `gwt-ledger check ... >/dev/null && echo "already done, skip"`. Exit 0 already means a search that ran and is not due again, so a `blocked` or `denied` row, or one whose `next_date` has arrived, never skips the search. Add `--any-result` only when you want to know whether anything at all was logged. A sweep that checks many searches in a row sends them as [one batch](#many-checks-at-once).

## Sources

One source has one id. Without that, the same site gets logged as `fs`, `familysearch` and `familysearch-index`, and a check under one name misses the searches logged under the others. [`ledger/sources.tsv`](https://github.com/GeiserX/gramps-web-toolkit/blob/main/ledger/sources.tsv) is the shipped registry: one row per source, tab-separated. [Ledger source sheets](source-sheets.md) records the exact public reference behind the ids this project has adopted, and what a search there can prove.

| column | meaning |
|---|---|
| `id` | the canonical id, a lowercase slug. An id ending in `-*` covers every id with that prefix: `parish-scan-*` covers `parish-scan-12` |
| `aliases` | other names for the same source, comma-separated: `fs,familysearch-index,fs-index` |
| `country` | ISO 3166 code, `XX` for a source that spans countries |
| `kind` | `index` (transcribed records), `image` (scans), `fulltext` (searchable text), `catalogue` (finding aids) or `newspaper` |
| `from`, `to` | the years its records cover; empty when open or too varied to say. [`coverage`](#coverage) uses them |

`add` and `check` turn `--source` into its id: `--source fs` is stored and matched as `familysearch`, and rows an older ledger logged under an alias count for the id. The ids of the sources [`gwt read`](read.md) knows (`boe`, `familysearch`, `genae`, `insee`, `pares`) are the same ids here.

A source the registry does not know is kept as its slug, and `add` notes it on stderr: your own archive works without a registry file. A name close to a known id or alias is different: `familysea`, `gaceta-anexo` or `familysearch-imagenes` is a typo or another spelling of a source already in the registry, and logging it would start a new spelling that `check` never matches. That is an error, exit 2, naming the close match, on `add`, `check`, `import-tsv` and `coverage`. Use the known name, add yours as its alias in your own registry file, or pass `--new-source` when it really is a different source:

```sh
gwt-ledger sources [--country ES]          # the registry, shipped and yours
export GWT_LEDGER_SOURCES=research/my-sources.tsv   # or --registry FILE; same columns, extends the shipped one
```

A row of your file whose id is already shipped adds its aliases to that source and replaces the fields it fills; it may leave `kind` and the rest empty. A file saved with a byte order mark (a UTF-8 export from a spreadsheet) reads the same. An alias that already names another source, a kind outside the five, or a year that is not a number stops every command with exit 2, so a broken registry never matches the wrong rows.

## Results

| result | meaning | counts as done |
|---|---|---|
| `hit` | found | yes |
| `none` | searched, nothing there, and a control run proved the source could answer (`--control-ok`) | yes |
| `partial` | something, not enough: this exact query ran, so rerunning it buys nothing; a narrower query is the next step. `coverage` and `stats` show it as `partial`, never as proof of absence | yes |
| `out-of-coverage` | the source cannot hold it (other years, other place) | yes |
| `unproven` | a `none` with no proof the source worked | no |
| `blocked` | could not search: a site block, or an authorization you lack; the evidence file says which | no |
| `denied` | the office refused the request | no |
| `restricted` | the record exists but your access cannot read it | no |
| `paid` | behind a payment you have not made | no |
| `in-person` | only readable at the archive | no |
| `void` | written by [`void`](#retracting-a-row) only: retracts earlier rows | no |

`add` takes exactly these words: `--result found` or `--result negative` is an error, exit 2. Only [`import-tsv`](#import-another-log) maps other words (`found` to `hit`; `negative`, `nothing`, `miss` to `none`; `not-reviewed` to `unproven`).

### Rows written by hand

A row typed straight into a ledger or lane file skips the checks of `add`. Every command reads such a row the way `import-tsv` would have stored it: a word of its synonym map counts as its result (`found` as `hit`; `negative`, `nothing` or `miss` as `none`, and as `unproven` when the `control` column is empty). The file keeps the word as written, so the row's id, and any `void` that names it, stay the same. `list` prints the mapped word.

A row whose result is still none of the words above counts as not searched. A row whose `next_date` is not a `YYYY-MM-DD` date (free text, `20270101`, `2026-02-30`) is never due: `check`, `due`, `due --ics`, `scan check` and `coverage` read it as having no `next_date`. `check`, `void`, `due`, `list`, `stats`, `coverage` and `scan check` print one note on stderr for each of the two cases, with the count and the first such row as `file:line`. Their stdout does not change, so a script that reads it keeps working. Fix the row in the file, or void it and log it again with `add`.

### A none needs proof

A search that finds nothing proves nothing unless the site could have answered: a soft block can serve an empty page with HTTP 200. So `add --result none` needs `--control-ok RUN`, a reference to the control run that proved the source answered. Without it the row is stored as `unproven`, a note goes to stderr, and the search counts as not done, so the next lane runs it again. A `none` logged before 1.1.0, when the ledger had no `control` column, reads the same way: every command takes it as `unproven`, though the file still says `none`.

```sh
gwt read boe control > runs/boe-control.txt     # the canaries, see gwt-read
gwt-ledger add --person "Luis Gil" --source boe --query "edicto 1902 Luis Gil" --result none \
  --control-ok runs/boe-control.txt --evidence runs/edicto-1902.json
```

`RUN` is either the saved output of [`gwt read <source> control`](read.md#canary-controls) or any run id your own runner gives a control. A file is checked: it must hold at least one `control ... ok` line and no `void` or `SHORT` line, or `add` stops with exit 2 and writes nothing. A run id is stored as given. A value that looks like a path (it has a `/` or a file extension such as `.txt`) but names no file is a typo, exit 2, never a run id; so are `no`, `-` and other words that prove nothing.

## Matching

Person keys compare as slugs and sources as registry ids, so `Ana Velándé Toledo` and `ana-velande-toledo` are the same. `--person` and `--source` are optional on `check`; leave them out to look across the whole ledger.

Queries match fuzzily. The score is the best of three measures:

- word-set overlap (Jaccard);
- character similarity (`difflib`);
- for a new query of three words or more, the share of its words already in a logged query. A short query inside a longer logged one counts as done.

Before any of that, every word of the new query must already be in the logged one. Particles (`de`, `la`, `y`, `the`…) don't count, and a word of five letters or more may differ by one inserted, dropped or changed letter. Words with digits (years, film and catalogue numbers) must match exactly, and one logged word never covers two words of the new query. Without this gate, two searches of one catalogue that share a long prefix and differ in one surname (`Real Chancilleria de Granada: Toledo` after `Real Chancilleria de Granada: Velande Villanueva`) scored over 0.8, and the second search was skipped as already done.

The default threshold is 0.75 (`--threshold` to change it). Reworded, reordered or re-accented queries still match. A different collection, place, name or date range does not.

### What counts as done

`check` prints every matching row but exits 0 only when one of them has a result that [counts as done](#results) (`hit`, `none`, `partial`, `out-of-coverage`) and an empty `next_date` or one after today. A `blocked`, `denied` or `unproven` row means the search never ran or never proved anything, and a row whose `next_date` has arrived asked to be searched again, so with only those rows `check` lists them and exits 1. `--any-result` gives the older answer: exit 0 on any matching row.

A `--query` or `--person` that has nothing left after normalising (only punctuation or symbols, say `"!!"` or `"«»"`) is an error, exit 2, on every command. It would otherwise match every row: an empty query scores 1.00 against anything, and an empty person key drops the person filter.

### Retracting a row

A row logged by mistake (the wrong person, a hit that turned out to be someone else, a none from a broken search) would otherwise count as done for ever. `void` retracts it:

```sh
gwt-ledger void --person ana-velande-toledo --source familysearch --query "Ana Velande bautismo 1850-1860" \
    --reason "the 1852 record is another Ana, daughter of Luis" --agent lane-2
```

It takes every live row with that person, source and identical normalized query (the `--exact` rule), prints them, and appends one row with result `void` whose evidence names them: `voids 3f1c0a9b2e4d 8a7b6c5d4e3f; the 1852 record is another Ana...`. `check`, `due`, `stats` and `coverage` then leave out the void row and every row it names; `list` still shows both, so the history stays readable. Only those rows go: a close but different query stays done, and a row of the same search logged after the void counts again, even one identical to a voided row. With nothing live to retract, `void` exits 2 and writes nothing; when the search is already voided, the message names the void rows. With `--ledger-dir` it needs `--agent` like `add`. The void row takes `--label`, or else the label of the first row it retracts.

A void takes every live row of that search, in every lane file and whatever its result: a right `partial` or `none` goes with the wrong `hit`. Read the rows it prints and add again the ones that were right. Adding the rows again is also the only way to undo a void.

`list` ends each row with two more cells: its id, and `voided` on a row a void names. So a voided row and an identical row logged after the void read apart.

A row's id is the first 12 hex digits of the sha1 of its line and of how many identical lines come before it, in reading order. The ledger is append-only, so ids never move. Moving lines around is harmless, but do not edit, copy or delete a line, delete a lane file, or put a copy of a lane file in the ledger dir: a voided line that changes, or a copy of it, counts again. An edited or deleted voided line makes every command warn on stderr that a void id names no row; a copy gives no warning.

Rows with the same score come out newest first: by `date`, then the row logged last. So a first-row reader sees a recent `hit` before an old `none` for the same search.

### Exact mode, for automatic reuse

`check --exact` matches only rows of the given source whose normalized query is identical to the new one. It ignores `--threshold`, and it refuses to run without a non-empty `--source` (exit 2).

```sh
gwt-ledger check --exact --source familysearch --query "Villaejemplo baptisms 1801-1850 Ana Velande"
```

The default fuzzy check is for a person deciding whether to search. Before a script reuses a logged result in place of searching, use `--exact`, for two reasons:

- **An empty `--source` matches every source.** Leaving `--source` out, or passing an empty value such as an unset `$source`, looks across the whole ledger. A `none` from another site, or from a narrower search there, then answers the check, and the task closes without the search it needed. `--exact` turns that empty value into an error instead.
- **A fuzzy match is not the same search.** A shorter query counts as done when a longer logged one covers it, and one typo is allowed, so the logged row can be a different search that happens to share the words.

Exit 0 from `--exact` already leaves out `blocked` and `denied` rows and rows whose `next_date` has arrived. The first printed row can still be one of those (a newer `blocked` above an older `hit`), so a script that reuses the first row checks its `result` and `next_date` too.

### Many checks at once

Each `check` reads and normalises the whole ledger before it answers. On a large ledger that is most of the time of each call, so a sweep that checks hundreds of searches pays it hundreds of times. `check --jsonl FILE` reads the ledger once and answers one check per line. `-` reads the lines from stdin.

```sh
cat > checks.jsonl <<'END'
{"person": "Ana Example", "source": "familysearch", "query": "Example Town baptisms 1801-1850 Ana Example"}
{"person": "Ana Example", "source": "familysearch", "query": "Ana Example burial 1910", "exact": true}
{"person": "Ana Example", "source": "pares"}
END
gwt-ledger check --jsonl checks.jsonl --date 2026-11-10
```

A line is one JSON object with the fields of a single check: `person`, `source` and `query`, and optionally `exact`, `any_result` (true or false) and `threshold` (a number). A field that is missing or `null` is the same as an option left out. `--exact`, `--any-result` and `--threshold` on the command line apply to every line that does not set its own. `--date` and `--new-source` apply to the whole batch. `--jsonl` takes no `--person`, `--source` or `--query` (exit 2).

It prints one JSON object per line, in input order: the line's own fields, then `done` and `rows`. `done` is true exactly when the single `check` with the same options would exit 0. `rows` are the matching rows in the order `check` prints them, each with its `id`, `date`, `result`, `agent` and `next_date`:

```json
{"person": "Ana Example", "source": "pares", "done": true, "rows": [{"id": "3f1c0a9b2e4d", "date": "2026-01-01", "result": "hit", "agent": "lane-2", "next_date": ""}]}
```

Each line goes through the same code as a single `check`, so a batch never answers differently. The batch exits 0 when it ran, even when some searches are not done: read `done`. A line the single check would refuse stops the whole batch with exit 2, and no answer is printed. That covers a line that is not a JSON object, an unknown field, a field of the wrong type, and a usage error such as `exact` with no `source`. The message names the line: `gwt-ledger: line 3: check --exact needs a non-empty --source`. Blank lines are skipped.

## Stats by source

`stats --by source` gives, per canonical source, how many rows the ledger holds and how often each answered, from your own history: where searches pay off and which sites block.

```text
source	rows	hit	partial	none	blocked	hit_rate	partial_rate	blocked_rate
familysearch	3	1	1	0	1	0.33	0.33	0.33
boe	1	0	0	1	0	0.00	0.00	0.00
```

## Variant hits

`variantes --name NAME` groups the name's live rows by exact query and prints, most hits first, each variant with
its hits and its total searches: the spellings that pay off, and the ones tried again and again with nothing. It
never writes; the ordering it could one day give to a search plan stays a proposal until real counts justify it.
Only searches that ran count (`hit`, `none`, `partial`, `out-of-coverage`); a `blocked`, `denied` or `unproven`
attempt is no search.

```text
variant	hits	searches
quarvan	1	2
quarban	0	1
```

## Coverage

`coverage` prints a person by source matrix for a tree: what was searched where, and what is still open.

```sh
gwt-check dump work/tree.json          # or a gwt-apply snapshot
printf 'familysearch\nbvph\nmatchid\n' > work/columns.txt
gwt-ledger coverage --dump work/tree.json --sources work/columns.txt --root I0001
```

```text
id	name	familysearch	bvph	matchid
I0001	Ana Zorvalo	hit	-	n/a
I0002	Pedro Zorvalo	-	blocked	n/a
I0003	Juana Toledo	-	due	-
```

A cell is `due` when its newest row's `next_date` has arrived, `hit` when any row is a hit, else the newest row's result. With no row it is `-`, or `n/a` when the source's `from`/`to` years cannot hold the person's life: from their own birth to their own death, a missing end taken as 110 years from the other, and with neither, any of their own dated events give or take 110 years. A person with no dated event is never `n/a`. A person's rows are those whose `person_key` is their Gramps id (`I0001`), starts with it and a hyphen (`i0001-ana-zorvalo`; the longest id wins, so `i0001-b-ana` belongs to `I0001-b`), or is their name as a slug when no one else in the tree has that name; namesakes never get each other's rows, so a Gramps id in the key is the exact match. When some person keys of the ledger match nobody in the dump, a note on stderr says how many, so a column of `-` is not read as "never searched". `--root` limits the rows to that person and their ancestors; the `--sources` file takes the first column of each line and skips `-*` rows, so the registry itself works as one.

## Requests to archives

A letter to a parish, a form on a records office's site or an email to an archive is not a search: it has a channel, a thread, a date to chase, a cost and someone who pays. `request` keeps them in `requests.tsv` beside the ledger (`--requests FILE` or `$GWT_REQUESTS` for another path), one row per change, the newest field winning.

```sh
gwt-ledger request add --person "Ana Zorvalo" --archive "Parish of San Pedro" --channel email \
  --thread "mail 2026-11-02" --sent 2026-11-02 --next-date 2026-11-30 --cost 10 --currency EUR --payer "Zorvalo family"
# prints its id: rq-1
gwt-ledger request update rq-1 --status answered --cost 12.50
gwt-ledger request list [--person P] [--status S]
gwt-ledger request due [--on YYYY-MM-DD]       # open requests whose next_date has come
gwt-ledger costs --by payer                    # or archive, person; one line per currency, never summed across them
```

Statuses: `planned`, `sent` (the default), `answered`, `paid`, `closed`, `refused`. A `closed` or `refused` request is never due. `update` on an id that does not exist exits 2. The file is plain TSV you may edit by hand: a cost that is not a number (`12,50`) is left out of `costs`, and a date that is not `YYYY-MM-DD` is left out of `due --ics`, each with a note on stderr.

## Before sending: gwt-mailcheck

`gwt-mailcheck` answers two questions about email to archives, offline. It never opens a mailbox or a sheet: export them and pass the files. A sent-mail file is a JSON list, one JSON object per line, or a sheet exported as CSV (commas) or TSV (tabs; a semicolon-separated file is refused, exit 2), with columns `destino`/`to`, `asunto`/`subject`, `id_gmail`/`id`, `fecha`/`date`, `seguimiento`/`followup` and `respuesta`/`reply`, and optionally `tema`/`topic`, `referencia`/`ref`, `hilo`/`thread` and `cuenta`/`account`, the address it was sent from (others are ignored).

```sh
gwt-mailcheck check --to archivo@example.org --subject "Solicitud de partida" --sent sent.json --sent envios.csv
# same        m7    2026-12-04   Solicitud de partida   (exit 1: do not send, reply in that thread)
# recipient   m3    2026-11-20   Otra consulta          (same address, other subject: read it first; exit 0)
gwt-mailcheck check --to fondos@example.org --subject "Otra consulta" --topic "testamentos 1795-1860" --sent envios.csv
gwt-mailcheck due --sent envios.csv [--on 2026-12-14]  # follow-ups that have come and have no reply
gwt-mailcheck due --sent envios.csv --group           # the same, under each recipient
gwt-mailcheck due --sent envios.csv --all --ics > seguimientos.ics  # every follow-up with no reply, as a calendar file to import
```

`row` is the whole step before sending: it runs `check` and, when the same mail was not sent, prints the line to add to the sent-mail sheet afterwards (date, recipient, subject, id, account, follow-up date 10 days later, empty reply, note; `--days N` changes the 10). When the same mail was already sent it prints nothing and exits 1.

```sh
gwt-mailcheck row --to archivo@example.org --subject "Solicitud de partida" --sent envios.csv --account yo@example.org
# 2026-12-04   archivo@example.org   Solicitud de partida      yo@example.org   2026-12-14
```

`replies --sent SHEET --inbox INBOX` crosses the sent-mail sheet with an export of received mail (`de`/`from`, `asunto`/`subject`, `fecha`/`date`, `id`, `hilo`/`thread`) and prints, for each sent row with no `respuesta` yet, the sent id, recipient, subject, and the date and id of the answer. A match needs a shared thread, the sent id as thread, or the same recipient and subject. The answer cannot be older than the sending, even within the same thread. A date can be a day (`2026-12-04`, `04/12/2026`), a time (`2026-12-04T16:00:30+01:00`) or the `Date:` header of a mail (`Fri, 4 Dec 2026 16:00:30 +0100`). Two times with an offset are compared to the precision that both have: the minute, the second, or the fraction of a second. So an answer at `14:43` can follow a mail sent at `14:43:54`. In a mail header, `-0000` is a UTC time. Two plain days are compared as written, and the sending day counts. Any other pair is compared by day with one day of margin for the time zone: only an answer dated two or more days before the sending is left out. When the incoming mail names the thread of a sent row, no request recorded in another thread gets it, even if the date rules that row out. An inbox export can also hold a copy of a mail you sent. That copy answers no request, not even another one in its thread. It is recognised by the `id` of a sent row and by its sender: the address in the `cuenta`/`account` column of that row (or `de`/`from`), even when you wrote to yourself. If the row has no such address, the mail counts as a copy only when its sender is not the recipient, its subject is the one sent with no added `Re:`, and the two dates agree. Record the account to be sure: without it, the copy of a mail to yourself reads as an answer. The `id` alone never rules a mail out, because some mailboxes number the mail of each folder. If one reply fits more than one distinct request, it is assigned to none: `replies` prints `ambiguous` lines for each candidate and a note on stderr so open requests stay in `due` (record the `hilo`/`thread` column so a reminder stays grouped with its original request). Fill `respuesta` from a clean match and the row leaves `due`. A match is a lead to read, not proof that the archive answered the request. A sent-mail file must have a `destino`/`to` column and an inbox file a `de`/`from` column: the wrong kind of file is refused (exit 2), never read as "nothing sent". Two mails with no subject never match by subject, only by thread.

`render TEMPLATE --set name=value ...` fills a letter template from `ledger/mail-templates/` (one for a parish baptism request, one for a civil-registry certificate; copy and adapt them per archive). A template is a first line `Asunto: ...`, a blank line, then the body with `{fields}`; `--fields` lists them. A field left unfilled or empty, or a `--set` the template has no place for, exits 2 and prints nothing, so a half-written letter never goes out. The shipped templates are generic: no name, archive or case is real, and a request names only people who have died.

```sh
gwt-mailcheck render ledger/mail-templates/parroquia-bautismo.txt --set persona="Ana Zorvalo" --set anio=1850 \
  --set archivo="Parish of San Pedro" --set lugar="San Pedro" --set datos="parents Luis and Eva" --set firma="Nerid Vexa"
```

`check` compares the address (`Name <a@example.org>` and a list in To count) and the subject with `Re:`, `Fwd:`, case and accents ignored. A file it cannot read, or an empty `--to`, exits 2, never "nothing sent". `due` takes the date as `YYYY-MM-DD` or `DD/MM/YYYY` and lists rows whose `seguimiento` date has come and whose `respuesta` is empty, oldest first; a follow-up date it cannot read is named on stderr and left out. Run `check` before every send and record the send in your sent-mail sheet with its follow-up date. For letters, costs and `request due`, see Requests to archives above.

A To field splits at commas and semicolons outside quotes and `<>`, so `"Archivo, Norte" <norte@example.org>` is one recipient. Every record needs a `subject` (`asunto`) field: an export without one exits 2 instead of clearing a send. `row` quotes its cells the way CSV does, so a subject with a quote in it stays one cell. An export the CSV reader cannot parse (a field over its size limit) exits 2. `due --ics` gives each follow-up a UID from its message id, or, with no id (a null id is no id), from its recipient, subject and day sent, so moving the follow-up date updates the same calendar event. Its `DTSTAMP` is the time the file is made, in UTC, not the `--on` day.

### Reviewed archive-mail follow-ups

`gwt-ledger request mail-followup --evidence checked.json --since 2026-03-01 --on 2026-03-15`
reads the same requests TSV and a private reconciliation input from the operator.
It reconstructs the ledger as of `--on`, using the date on each change row.
Undated or out-of-order changes cannot support an as-of result.
The input has `checks` (request ID to `{thread,reviewed,outcome,first_date}`) and
`notified` (request ID to already delivered review dates). Outcomes are `no-reply`,
`automatic`, `bounce`, `procedural`, `substantive` and `document`. For `no-reply`,
leave `first_date` as an empty string. For `substantive` or `document`, enter the
first verified substantive reply about that specific request, not the most
recent message or the day a later attachment arrived. Examine the actual reply,
not just a thread match; do not infer delivery or custodian from silence.

Response rate is the fraction of measured requests with a substantive response
within the same fixed window from sending (`--window-days`, default 14); requests
with unverified or insufficient follow-up time and confirmed bounces are reported
separately. A procedural message or automated acknowledgment is not a substantive
reply. The output is private and groups by the exact archive and channel labels
from the ledger; it never chooses another route. Reuse stable labels for the same
institution and record one initial send per request. Rates from small samples
should not be treated as predictions.

An external private scheduler can use `notices`, only after the current day's
mail review. It contains no person name, message ID or text. Use request ID and
review date as the notice key; add it to `notified` only after confirming the
notice was delivered, leave the notice off when review cannot be verified, and
stop on a reply or changed plan. The toolkit never runs a schedule or resends an
email. The existing `request due` and calendar import still work unchanged.

### Calendar

`due --ics` prints an iCalendar file with one all-day event per pending date: every ledger row with a `next_date`, and every open request with one. Import it into any calendar, or subscribe to a file you regenerate. `--on` limits it to dates up to that day. A request's event keeps the request id as its UID, so importing a newer file updates the event instead of adding a second one.

```sh
gwt-ledger due --ics > research/due.ics
```

**Not twice on the same topic.** With `--topic` (and `--ref`), `check` and `row` also stop a mail to the same archive about the same topic or reference even when the subject or the address changed. The same address blocks: the line starts with `topic` or `ref` and the exit is 1. Another address of the same organisation domain is weaker, because one domain may group several archives (carm.es, madrid.org, gob.es): the same topic only warns (kind `topic?`, exit 0, a note on stderr) while the same reference still blocks. A subdomain is another domain: archivo@office.example.org and fondos@archive.office.example.org never coincide. A free mail domain such as gmail.com never counts as one archive. Only metadata is compared (address, subject, topic, reference), never the text of a mail, and the topic is a short label you choose, so use the same label each time. `row --topic T --ref R` adds the two columns to the end of the sheet line.

## Import another log

`import-tsv` appends the rows of a TSV log kept some other way. The file needs a header; `--map` says which of its columns fills which ledger column, and `source`, `query` and `result` are required.

```sh
gwt-ledger import-tsv old-log.tsv --agent import \
  --map person_key=who,source=where,query=what,result=outcome,date=when,control=proof
```

Sources go through the registry (a name close to a known one refuses the file unless `--new-source`), results through the synonym map. A `none` needs a control like on `add`: its own `control` column value, else `--control-ok RUN`, which vouches for every row of the file with no control of its own. Without either it becomes `unproven`, so an old log imported bare counts as not searched until you vouch for it. Every row is checked before anything is written: one bad row (an unknown result, a source close to a known one, a control that is not a passing control run, a date that is not `YYYY-MM-DD`, an empty query) lists the lines and exits 2 with the ledger untouched. A row the ledger already holds (same person, source, query, date and result) is skipped, so importing the same file twice adds nothing; a voided row does not count, so a search run again after a void imports. A `void` row in the file is refused: retract with `void`. It prints `imported`, `skipped`, `unproven`, one `synonym` line per word it mapped and one `not-in-registry` line per source it kept as a new slug. A ledger that refuses the write (a header with columns the writer would drop, a read-only file) exits 2 with the reason and prints no counts.

## Traps

- **Log the search, not the result.** The query is what you typed into the source: collection or site, film or years, name ("St Mary baptisms film 004400001 Ana Velande"). Two long write-ups of the same search do not match each other. On a real ledger, the round-30 write-up and the round-25 write-up of the same film and the same images scored under 0.5 against each other. The same search as a short query scored 1.00 against both.
- **Seeding from prose guesses the person.** A seeder that pulls names out of free text also catches place names: a town called "Villa Nueva" became a person key. Many negatives cover a whole collection and name nobody, so they have no person key. Run `check` without `--person` for collection-level searches, or you miss those rows. A negative that names two people must be filed under each of them: our first seeder used only the first name it matched, so a check for the second person found nothing.
- **A negative from a blocked period is not a negative.** Log it as `blocked`, not `none`, so the next agent repeats it: `check` lists a `blocked` row but does not count it as done. A `none` with no control run is stored as `unproven` for the same reason.
- **One site, many names.** Lanes logged the same site as `fs`, `familysearch` and a typo of it, and each `check` saw only its own spelling. The registry folds the aliases, and a name close to a known one now stops with exit 2 instead of starting a new spelling.
- **Ledgers written before Unicode normalisation dropped every letter outside a-z.** A query in Cyrillic, Greek or another script was stored as its digits alone (`Иван Петров 1880` as `1880`), and a letter such as `ø` or `ł` vanished from the word. Those rows no longer match the same search typed again, which errs towards searching again. Rows in plain Latin letters, accents included, are unchanged.
- **The ledger in git:** agents that share one checkout also share its git index. Commit the ledger with `git commit -- <ledger path>`, or rows another agent staged go into your commit.

## Concurrency

Every command that writes the ledger (`add`, `void`, `import-tsv`, `scan add`, `mark`) takes an exclusive `flock` on a lock file beside it, `<ledger>.lock`. A ledger reached through a directory alias (a symlinked folder) resolves to one real path first, so every writer reads, locks and replaces the same file. Under the lock the writer reads the ledger, writes the whole new file to a temporary file in the same folder, calls `fsync`, renames the new file over the ledger, then calls `fsync` on the folder so the rename survives a crash. If that last `fsync` fails, the command exits 2 and says the new rows may already show but may not survive a crash. A reader sees the whole old file or the whole new one, never half a row. Rows already in the file are written back exactly as read, so their ids, and any `void` that names them, stay the same. Tabs and newlines inside new values become spaces, so a row is always exactly one line. Each write rewrites the whole file, so its cost grows with the ledger.

A writer checks the header before it creates the lock file, and again under the lock. It accepts the older eight- and nine-column search layouts, the ten-column layout, and those layouts with the reading columns. An unknown header, an extra column (even an empty one), a duplicate column or a row of the wrong width exits 2 and leaves the file as it was, so no cell is ever dropped. Reading a header does not mean a write accepts it.

A write refuses a ledger that is a symlink (a dangling one too), has a second hard link or is not a regular file, one owned by another user, and one whose permissions do not let its owner write it: a `0400` ledger stays read-only. It exits 2 and leaves the file as it was. Only processes that run as the ledger's owner can share it: write access through a group or an ACL is not enough, and a lock file owned by another user is refused too.

The new file keeps the ledger's owner, group, exact permission bits and extended attributes (on Linux these include POSIX ACLs). The writer checks them before the rename. If it cannot read, copy or check them, it refuses the write and the original file stays as it was; permissions are never widened. On macOS it keeps the Finder information and the last-used date, and any other extended attribute or an ACL on the ledger stops the write. A platform that cannot inspect extended attributes cannot rewrite an existing ledger. A new ledger gets mode `0600`. On any error the temporary file is removed. If the metadata cannot be kept, use a separate ledger in a private folder.

Leave `<ledger>.lock` in place. Deleting or replacing it while a writer runs gives two writers two different locks. Do not change links or folders on the ledger's path while writes run.

**Upgrading writers that share a ledger.** Version 1.7.1 and earlier locked the ledger file itself and appended in place. That lock and the lock file do not see each other: an old writer can append a row after a new writer has read the file and before it renames the new file, and the rename drops that row. Stop every writer of an older version before any writer of this version writes the shared ledger, and upgrade them all at once.

The test suite starts 16 processes that add 25 rows each at the same moment, then checks that all 400 rows are present and well formed. Other tests write search rows and reading marks at the same moment, and write through a directory alias.

`flock` works between processes on one machine. Agents on several machines need the file on one host, or a separate ledger per host merged afterwards.

### One file per lane

When the ledger lives in git and several lanes commit to the same repository, one shared file is a problem even with the lock: a lane's new rows sit uncommitted in a file the other lanes also change. With `--ledger-dir DIR` (or `$GWT_LEDGER_DIR`), `add` writes to `DIR/<agent>.tsv` instead, so each lane only ever changes its own file, and `add` refuses to run without an agent name. `check`, `list`, `due` and `stats` read the `--ledger` file plus every `DIR/*.tsv`, so a row one lane logged counts for all of them, and an older shared ledger keeps counting after the switch.

```sh
export GWT_LEDGER=research/buscado.tsv GWT_LEDGER_DIR=research/ledger.d GWT_AGENT=lane-7
```

## Reading marks: which images of a source were read

`mark` logs that a reader read a run of images of one source, and `query` answers which images are covered, which nobody read, and which two different readers read. Both work offline: the ark is never fetched, and a reference is stored without opening it. They also run as `gwt ledger mark` and `gwt ledger query`.

```sh
gwt-ledger mark --ark 'ark:/fake/register-A' --image-from 1 --image-to 120 --reader lane-7 \
  --result negative --ref notes/register-A.md [--date YYYY-MM-DD] [--scope full|crop|transcription|targeted:NAME]
gwt-ledger query --ark 'ark:/fake/register-A' [--total 300] [--name NAME] [--resume]
```

`--ark` is the source's exact identifier, never fetched or normalized. Image numbers are positive and the range is inclusive. `--result` is `negative`, `found` or `partial`; all three record images read, and none says the search of the source is complete. `--date` defaults to today. A reversed range, an image below 1, an invalid result or date, or a blank required value exits 2 before any file changes.

The first mark adds the columns `ark`, `image_from`, `image_to`, `reader` and `ref` to the TSV header, and reuses `date` and `result`. Search rows have empty reading cells and reading rows have empty search cells. Search `check`, `list`, `due`, `stats` and the `find` API leave reading marks out; `query` leaves search rows out.

`--scope` says how much of each image was read: `full` (the default) reads the whole image; `crop` reads part of one, such as a screenshot or part of the page in the viewer; `transcription` searched only the text of the images, such as a viewer's automatic transcription, not the original images; `targeted:NAME` looked for one name only. The TSV gets a last column, `scope`, the first time a non-full mark is written; its cell is empty for a full reading. An invalid scope exits 2 before any file changes. Only `full` readings cover an image or count as a second reading. A later full reading covers the image and keeps the earlier crop or transcription mark. Put the part read in the `--ref` note.

For a `transcription` mark, put any exceptions in the `--ref` note, and log one mark per run if you skipped images. A `negative` transcription mark does not prove that the original image lacks the entry.

`query` prints one JSON object: the exact `ark`, every reading in `rows` (each with its `scope`), `covered`, `unread` and `double_read` as merged image ranges, `targeted` and `crops` listed apart, `transcriptions` when the source has any such mark, `total`, and `unknown_tail`. All identifiers in this example are invented:

```sh
gwt-ledger --ledger research/shared.tsv mark --ark ark:/fake/register-A \
  --image-from 1 --image-to 15 --reader ReaderA --date 2026-11-01 \
  --result negative --ref invented-notes.txt
gwt-ledger --ledger research/shared.tsv mark --ark ark:/fake/register-A \
  --image-from 17 --image-to 19 --reader ReaderB --date 2026-11-01 \
  --result found --ref invented-notes.txt
gwt-ledger --ledger research/shared.tsv query --ark ark:/fake/register-A --total 30
```

The example gives `covered: [[1,15],[17,19]]` and `unread: [[16,16],[20,30]]`. ReaderA on 5–10 and ReaderB on 8–12 stay separate rows, with `double_read: [[8,10]]`. Two spellings of one reader that fold to the same lane key (`Reader A` and `reader-a`) are one reader, so they never make a double reading; repeated marks by one reader stay recorded but count once. A `--reader` with no lane key (`---`, `...`) exits 2 in the shared ledger as in a lane, and a stored mark whose reader has no lane key makes `query` exit 2 (`invalid stored reading row`) instead of counting as a reader.

A targeted name is folded like a person key: `targeted:Quarvan Delmor` is stored as `targeted:quarvan-delmor`. `query --name NAME` lists under `targeted` only the readings of that name, folded the same way; a name nobody read gives an empty list, and a name with nothing left after folding exits 2. Crops stay under `crops` and transcription marks under `transcriptions`, with or without `--name`. `--name` does not touch `rows`, `covered`, `unread` or `double_read`.

`query --resume` adds a `resume` object that splits `unread` into two lists with no image in both:

- `pending_visual_after_transcription`: the text was searched, the original image was not read.
- `no_full_read_or_transcription`: neither a full reading nor a transcription mark exists.

For example, a transcription mark on 3–8 and a full reading of 3–6, with `--total 10`, give `[[7,8]]` in the first list and `[[1,2],[9,10]]` in the second. Crops and targeted readings do not move an image to the first list. Without `--resume` the JSON has no `resume` key.

With no `--total`, `total` is null and `unknown_tail` is true: only the gaps from image 1 up to the highest logged image are listed. The example would then report image 16 unread and the tail after 19 unknown. An empty index has no known gaps and an unknown tail; `--total 30` reports 1–30 unread. A total below a logged image exits 2, so it cannot hide coverage. A query exits 0 even when gaps remain.

With `--ledger-dir`, the mark goes to `<dir>/<reader key>.tsv`, the reader's lane file, and `query` reads the shared ledger plus every lane file. Each file is read once, even when the shared ledger sits inside the lane folder or is reached through a directory alias. Identical rows in separate files stay separate records. Each file is written atomically, but a query over several lane files is not one transaction. Keep scan references and query output private.

## Findings: leads to verify

A finding is something seen that is worth a lookup later: an acta that might name a relative, an index entry, a tree owned by somebody else, a line in a text. It still needs a primary record before it goes into the tree. Each finding has a stable id and a list of states; the tree is never written, and the real evidence stays outside the repo, named by a local reference.

```sh
gwt-ledger finding add --person xp-101 --source archivo-quarvan --finding "acta de bautismo 1881, folio 12" \
  [--source-type acta|indice|arbol|texto] [--evidence F]          # prints its id; born an indicio
gwt-ledger finding set-estado --id 3f1c --estado confirmado --evidence actas/1881-12.jpg
gwt-ledger finding list [--person ID] [--estado S] [--sin-evidencia] [--no-acta]
```

The id is the first 16 hex digits of the sha1 of the person key, the source and the text, fixed when the finding is added. `--person` is an id folded like a slug (`XP 101` and `xp-101` are the same), never a name to unify with another person, so namesakes stay separate findings. A finding text is a reference (an acta, a folio, a local file), never data about a living person.

The findings go to `--findings` (or `$GWT_FINDINGS`), by default `findings.tsv` beside the ledger, and the states to `<name>-states.tsv` beside it. A state row is `(id, state, date, agent, reason, evidence)`; rows are only appended, and `list` shows each finding with its last state. `confirmado` needs `--evidence` and a finding whose source type is `acta`: a primary record is what confirms anything, so an `indice`, an `arbol`, a `texto` or an untyped finding stays an `indicio`. `descartado` needs `--motivo`. `--id` takes an unambiguous prefix of at least 4 characters; an empty or shorter one exits 2, so a script with an empty `$id` changes nothing. `add` refuses a `--source` or `--finding` with nothing left after folding (`---`, a blank).

`list` prints `id`, `person_key`, `source`, `source_type`, `state`, `state_date`, `finding` and `evidence` (the evidence of the last state row, so a confirmed finding can be audited without opening the TSV). `list --estado indicio --sin-evidencia` is the verification queue: the indicios no state row gives evidence for yet. `--no-acta` keeps the findings whose source type is not `acta`, so `list --estado confirmado --no-acta` lists confirmations that should not stand, such as rows confirmed before the acta rule existed.

`add` and `set-estado` take one lock, `<findings>.lock`, and read both files again under it, so a state is never written before the finding's first state, and two adds of the same finding write it once. An add stopped between its two writes (the states file was read-only, for instance) leaves a finding with no state; running the same add again writes the missing first state, and a third add is refused as already recorded. Until then `set-estado` on that finding exits 2 and asks for the same add again, so a later state never takes the place of the first one. A row added to a findings or states file whose last line has no newline goes on a line of its own. A findings file never takes a row when its header is not the findings header, and readers of a ledger directory leave out any file whose header starts with `id` (findings, finding states, requests), so a findings file kept inside `--ledger-dir` is never read as a search lane.

## Assess a result before logging it

`assess` is an offline advisory step. It prints JSON and exits 0 when valid input
was assessed, even if its recommended ledger `result` is `blocked` or `partial`.
It does not read or write the ledger, fetch a reference, authenticate evidence,
or prove that the supplied scope or flags are true. Existing `add` and `check`
behaviour and the TSV schema are unchanged; this is not a gate on old callers.

All identifiers here are invented:

```sh
gwt-ledger assess --method ocr --outcome none --access open --coverage full \
  --scope 'Invented collection; births 1800-1801; parish A; query Ana Alfa / Alpha' \
  --ref invented-query-evidence.txt --control-verified --filters-verified
```

Methods are `ocr`, `index`, `images` and `catalog`. Outcomes are `hit` or `none`.
Access must be explicitly `open`; `restricted`, `captcha`, `load-error`,
`maintenance` and `unknown` recommend `blocked`, including for a claimed hit.
Coverage describes the **entire stated scope**, not a site's headline percentage:
`partial`, `outside` and `unknown` recommend `partial` when access is open. Only
`full` can retain the requested outcome. For `ocr` and `index`, both
`--control-verified` and `--filters-verified` are also needed; otherwise the result
is `partial`. These flags are assertions from an actual check, not switches to
make a negative pass. A known positive query checks that the route works; inspect
the response to verify that the requested place, dates and film filters applied.
An unchanged global count is a warning, not proof that a particular film is absent
or untranscribed.

`scope` and `ref` must be non-blank and are preserved verbatim in the JSON. Put
collection, parish/municipality, event type, years, spelling variants and reviewed
image ranges in the scope. The report distinguishes an OCR/index query returning
no match, no entry found in inspected images, and no description found in an
inspected catalogue. None of these says the person or act does not exist.
A `hit` remains a candidate: `kinship_proven` is always false. Check the actual
record and identity separately before proposing any relationship.

After reviewing the assessment, record its result with `add` and the same
recoverable evidence reference. For images, also `mark` the precise range read;
a title date range or a few sampled pages does not mean every image was read.
Do not log an image that failed to load as a negative reading.

## Source and identity checklist

- **Index versus original:** retain place, record type, date type, book, folio,
  identifier and source URL. An index without parents is a lead, not missing
  parentage to fill by inference. A folio is not a viewer image number. Verify
  the book's actual contents, not just its title range.
- **Population registers:** first locate the right volume, district and section;
  build image/folio/place landmarks before a long sweep. A household's presence,
  address and ages alone do not prove parentage. A relationship column can supply
  evidence, but read its header and the complete household context.
- **Namesakes and spellings:** search documented variants, retaining the literal
  reading and source. Shared names, nearby dates or a named child in a parent's
  death act do not identify that child with a same-name person elsewhere.
  Keep candidates separate until a record or documented chain establishes the
  identity. Before creating a person, check both spouses, children and dates.
- **Event dates:** baptism is not birth; burial is not death. Record each explicit
  date separately. An age-derived birth year is estimated, not exact. A marginal
  annotation may belong to a later event, not the main act's year.
- **Press and prison records:** search extracts can truncate before the surname.
  Read the full page, record and final disposition. A cover date is not necessarily
  the record date; imprisonment alone does not establish a political conviction.
  Same-name coverage without identifying details remains an unassigned candidate.
- **Blocked routes:** distinguish contract restrictions, access requirements,
  loading errors and maintenance from absent images. Stop at a captcha,
  throttling or access warning; do not use alternate image hosts to evade it.
  Metadata access does not grant image access. A signed-out empty response is
  unresolved, not an empty collection. See [FamilySearch viewer notes](familysearch-viewer.md).
- **Requests and costs:** check existing requests and replies before contacting
  the custodian. A municipal cemetery request is not a request for a parish
  marriage book. Verify custody, ask for availability and price before paid work,
  and do not assume a centre or subscription unlocks a restricted image. See
  [Archive requests](archive-requests.md).
- **Writes and interrupted runs:** inspect current objects and sources before
  writing. After an uncertain write, read the resulting state before retrying.
  Keep unsupported relationship hypotheses as research notes, not family links.
  Do not publish images or private records without the required rights and consent.

## Tests

```sh
python3 -m unittest discover -s ledger
python3 .github/scripts/run_tests.py --mutants --only ledger   # each guard in ledger/mutants.txt removed in turn
```

## Image ranges: check before opening a book

A sweep reads a digitised book image by image. `check` cannot tell whether images 1 to 30 of a book were already read: a row logged for images 1 to 530 never matches a query for 1 to 300, and nothing works out which images are left. `scan` does that arithmetic over ordinary rows.

```sh
# Before opening the book: which images of 1-300 has nobody read?
gwt-ledger scan check --source familysearch --book 'book-42' --start 1 --end 300 [--person "Ana Example"]

# After reading 1-120, every image read in full, except three that would not load.
gwt-ledger scan add --source familysearch --book 'book-42' --start 1 --end 120 --skip 17,88-89 \
  --result hit --evidence notes/book-42.md --agent lane-7
```

`scan add` writes one ordinary row per run of images read, with the query `<book> img <first> <last>`, normalized like every query: `book 42 img 1 16`, `book 42 img 18 87` and `book 42 img 90 120` above. `--skip` takes the images not read (`17,88-89`), and they stay gaps. Without `--person` the row has no person: every image was read in full, so the read counts for whoever is sought, and its `person_label` is the book. With `--person` (and `--label`) the row belongs to that person, as with `add`. `--result`, `--control-ok`, `--evidence`, `--agent` and `--date` work as on `add`: a `none` without `--control-ok` is stored as `unproven` and its images count as not read, and a row the ledger already holds is skipped.

`scan check` reads the live rows of that source whose normalized query is exactly `<book> img <first> <last>`, the book compared normalized (`Book 42` and `book-42` are one book). With `--person P` it counts P's rows and the rows with no person; without it, every row of the book. A row counts when its result [counts as done](#results) and its `next_date` has not arrived, as for `check`. It prints one JSON object: `gaps`, the image runs nobody read, and `rows`, the overlapping rows with their `id`, `person_key`, `date`, `result`, `agent`, `evidence`, `start` and `end`. Exit 0 when nothing is left to read, 1 when there are gaps, 2 on a usage error.

Number the images as the source's viewer does (image, vue, canvas), and give one book the same id every time: the film, catalogue or item id, not its title. A row of any other shape is simply no scan row, so a row typed by hand can never make `scan check` fail. A row you wrote yourself in the same shape counts: an older log that already says `<book> img <first> <last>` needs no conversion.

The rows are ordinary rows, so `check`, `stats` and `void` see them, and `list --person P` shows the rows logged for P. To retract a wrong read, `void` its query, for instance `void --person '' --source familysearch --query 'book 42 img 1 16' --reason "..."`; `--person ''` takes only the rows with no person.

## gwt-tablon: the shared branch board

The board is an append-only TSV. Each row contains `hora (UTC) | agente | rama | estado | nota`, separated by tabs. The last row for each branch gives its state. Keep private and living people's details off the board.

```
gwt-tablon leer [TABLON] [--rama X] [--abiertos] [--caduca-minutos 60]
gwt-tablon apuntar [TABLON] --agente A --rama R --estado ocupado [--nota "leyendo bautismos 1780-90"]
gwt-tablon resumen [TABLON]
gwt-tablon fusionar A.tsv B.tsv ... [--salida X.tsv]
gwt-tablon nuevas TABLON --base OTRO.tsv
```

`gwt tablon` runs the same tool once the package is installed.

Use one shared file or merge separate boards. `fusionar` joins any number of boards into one: identical rows once, ordered by hora (rows with the same hora keep the order of the files), nothing dropped, so the last row of a branch still wins. A row with fewer than four columns is left out and counted on stderr. `nuevas TABLON --base OTRO.tsv` prints only the rows `OTRO.tsv` lacks: use it for incremental merges. `resumen` counts the branches by state (`ocupado`, `leido`, `libre`) and lists the busy ones with the agent that holds them and since when. Merging is safe to repeat: merging a merged board with its own sources changes nothing.

Each `hora` has microseconds, so quick updates of one branch never write two identical rows. An append first ends a last row left without a newline. `fusionar` orders the rows by time, so `10:00:00.5Z` comes after `10:00:00Z`. With `--salida` it writes a whole new file and renames it into place: naming one of the input boards as the output is safe, and a failed write leaves it as it was. The new file keeps the group and mode of the board it replaces (a shared `0664` board stays `0664`); if it cannot, the board is not replaced and the command exits 2. `apuntar` and `fusionar --salida` take one lock, `<board>.lock` beside the board, from before they read it until their write is done, so a row appended during a merge into the same board is never lost.

Run `gwt-tablon leer` before starting. Append `ocupado` to mark a branch busy, `leido` to mark it read or `libre` to release it. The path defaults to `$GWT_TABLON` or `./tablon.tsv`. A missing board reads as empty. Use `leer --abiertos` to list branches marked `leido` or `libre`. A busy row older than `--caduca-minutos` (default 60) appears as `ocupado?`. Verify its status before resuming work. The board records activity and does not lock a branch.
