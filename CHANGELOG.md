# Changelog

Every release of gramps-web-toolkit, newest first. The format follows https://keepachangelog.com/en/1.1.0/ and the versions follow https://semver.org/. A release is a `v*` tag; PyPI gets the package from it.

Every release has a **Change lists** heading. It names each change that makes a change list that worked before behave differently: an op that is now refused, a field that is now required, a different skip or duplicate rule, a different default. Read it before applying an old list with a new version. "None" is a valid entry; a missing heading is not, and the release workflow stops on it.

## [Unreleased]

## [1.13.0] - 2026-12-31

### Change lists

- None.

### Added

- `gwt-film ark` records a film and its FamilySearch ARK once in `film-arks.tsv` with `0600` permissions and symlink checks, and looks up a film by ID. `gwt-film fsview` builds the viewer URL from `--film` or `--ark` and checks it against `--map` when given. Without `--map`, it prints an unchecked URL and exits 1. `gwt_vueread.ad41` adds `HEADER_STRIP`, `HEADER_WIDTH`, `header_region`, and `region_url` to scale the heading strip and build the IIIF Image API cut URL. Based on work by Marco Tevar (HALCONDEORO).

### Fixed

- `gwt-books` and `gwt-book-queue` refuse a file that is not a `gwt-books` log, or a row with no image number, with one clear line and exit 2. Before, `gwt-books books` crashed on such a file, and `add` could write a row into it. Without `--total`, `next` and `status` say that the log does not know its size and ask for `--total`. `gwt-book-queue` covers both the sheet years and the logged years. When they disagree, it warns on stderr and lists the book in `unreliable_coverage` with `--json`. `gwt-book-gaps` matches register kinds across all 11 core locales and subtracts years declared missing in `remarks` or `remarques`. Based on work by Marco Tevar (HALCONDEORO).
- `gwt-padron localizar` returns `falta_dato` for an editorial placeholder such as `ídem` or `sin nombre`, and stops treating placeholders as names during matching, marriage windows, or `seguir`. `gwt-transcription-review` reports a field as `uncertain` when both readers wrote the same marker in any of the 11 core locales. `gwt` commands load `subprocess` and `importlib.metadata` only when a version is requested. Based on work by Marco Tevar (HALCONDEORO).
- `gwt-mailcheck` reconciles duplicate sent exports across date formats and timezones, flags conflicting copies, and keeps account-scoped ICS reminder UIDs distinct and stable. `gwt-spanish-poller` rejects invalid search periods and timeouts with one error line and exit 2. The Chilean civil registry catalogue lists separate links for birth, marriage, and death certificates. Based on work by Marco Tevar (HALCONDEORO).
- `gwt-fetch` keeps each distinct row across overlapping Touraine catalogue pages and preserves Spanish `ñ` distinct from `n` in OCR excerpts. `gwt-import-gedcom export` reports truncated fields and omits blank citation pages and event notes. `gwt-rawstore` reuses unchanged manifests across multi-file downloads. `gwt-report` reuses each person's events and child birth years within a single row. Based on work by Marco Tevar (HALCONDEORO).

## [1.12.2] - 2026-12-29

### Change lists

- None.

### Fixed

- `gwt-apply` no longer reports `readback differs` (or refuses `--revert`) when Gramps Web adds display text or default `newyear: 0` to a structured date, such as `before 1717` for `bef 1717`. It compares the values, calendar, modifier, quality, and non-zero new-year day of the date. For a date that is only text, the text must still match. Based on work by Marco Tevar (HALCONDEORO).
- `gwt-report kin` and `digest` now reach every shared ancestor in a pedigree with more than 2,000 paths instead of dropping deeper ancestors past the cap. The cap drops only extra paths to ancestors already found, keeping `truncated` and half-sibling classification accurate. Based on work by Marco Tevar (HALCONDEORO).
- `gwt-fsindex` replaces a lone carriage return inside a TSV field with a space so the rest of the row stays aligned. CRLF line endings and UTF-8 BOM handling stay intact. Based on work by Marco Tevar (HALCONDEORO).
- `gwt-fetch viewmap` flags HTML or plain-text error responses (skipping valid `%PDF-` headers) and small square challenge images as `refused`, reported separately from `suspect_blank`. Pillow remains optional. Based on work by Marco Tevar (HALCONDEORO).
- `gwt-fetch iiif` sends the archive viewer home page as `Referer` for AD37 (`archives.touraine.fr`) and AD41 (`www.archives41.fr`), keeping the toolkit's compatible self-identifying `User-Agent`. Based on work by Marco Tevar (HALCONDEORO).

## [1.12.1] - 2026-12-28

### Change lists

- `gwt-apply` accepts server-computed date fields and empty spouse handles, recovers interrupted spouse notes, and recognizes edits followed by merges or deletions. An explicit log can confirm unchanged removals in a corrected list. Resuming checks linked siblings and automatic family merges, and a reused single-parent family refuses a second distinct marriage.
- `gwt-apply` refuses year 0 in every calendar and any reversed date range or span (`bet` or `from`). It also stops with a conflict when an `add_citation` key already made a citation for another source or page, instead of attaching it to the new act. A rerun still skips a citation that a later `update_citation` in the same list updates (by `key:` or Gramps ID). Based on work by Marco Tevar (HALCONDEORO).

### Changed

- Every page of the documentation site has its own title and description for search results. Before, all pages shared one description and the home page was titled "Home". The site check fails when a page lacks either one or repeats another page's.

### Fixed

- `gwt-siblings` and `gwt-fan` could show a living person when an old baptism was linked to them by mistake. A birth, baptism, or christening in 1900 or later now keeps a person with no death or burial hidden, whatever an older event says. Based on work by Marco Tevar (HALCONDEORO).
- `gwt-georef` checks the recorded province before it proposes coordinates for places with the same name. Based on work by Marco Tevar (HALCONDEORO).
- `gwt-geneanet` reads Spanish event labels, section headings, and dates (including forms like `7bre` through `10bre`), keeps colon-delimited source lines separate from events, and still parses events after a sources block. Based on work by Marco Tevar (HALCONDEORO).
- When dates go backwards, `gwt-books` and `gwt-book-queue` report the first conflicting pair of images and stop suggesting images. Based on work by Marco Tevar (HALCONDEORO).
- `gwt-check` prints `changed: none` and `new: none` for an empty diff, and writes `--json` before the summary so a failed write exits 2 without printing `OK`. Every `--limit` of `gwt-check`, and that of `gwt-queue report`, refuses a negative number with exit 2. Based on work by Marco Tevar (HALCONDEORO).

## [1.12.0] - 2026-12-25

### Change lists

- `gwt-apply` refuses more lists that worked before. `--apply --snapshot` stops when an object the list names was deleted or got another Gramps ID since the snapshot, also when the list only names it. `delete`, `delete_place` and `merge_repository` end in a conflict when the live object changed since the snapshot or changed after an earlier unanswered delete attempt (a retry reports the deletion as done when the earlier attempt already succeeded). With `--retry-guard`, which `gwt-run` passes, an op is a conflict when its Gramps ID or `key:` names another object than in an earlier try of the list, or in the plan of that try, also when it named none then, and when it finds its own change in place on an object that someone else changed after a write without an answer. `add_event` looks at the role: a birth the person only witnessed is no longer reused or counted as their own, so the op makes the event (it was a skip), and it is a conflict when the event of this very key is on the person in another role. `gwt-lint` now has findings for an edit that reaches a protected person through `link_event`, through `key:x` of an earlier list, or through an event an earlier op of the list links to them. `gwt-run` stops with exit 4, and does not try again, when someone changed an object after a write or a delete of the list got no answer.
- `gwt-import-excel`: a person with an open-ended birth date such as `aft 1850` and no death or dated baptism is now treated as possibly living and omitted from the generated change list unless `--allow-living` is passed, and workbooks with self-contradictory worksheets are refused.

### Changed

- Commands that slowed down with the square of the tree size now look things up in an index, with the same output. CPU time measured on synthetic trees: `gwt-kinship` on 20,000 people 42 s to 0.4 s; `gwt-import-gedcom` on 10,000 people 149 s to 24 s and its audit 28 s to 0.7 s; the similar-name check of `gwt-check` on 40,000 people 58 s to 13 s, and `gwt-check component-review` 13 s to 4 s; a `gwt-apply` dry run of 1,000 `add_citation` ops 36 s to 0.9 s and of 6,000 `add_note` ops 14 s to 2.8 s; the `living` rule of `gwt-lint` on 4,000 citations 23 s to 1.9 s. `gwt-fulltext phrase` and a rerun of `gwt-fetch` on a finished folder also stop slowing down with every hit and every file.
- Shared name-folding helpers, reader construction, and novelty utilities were deduplicated, dead code was removed, living documentation (`AGENTS.md`, `README.md`, `CONTRIBUTING.md`, and tool pages) was refreshed to match current commands and Python 3.11+, and mechanical regression guards were added in CI.

### Fixed

- `gwt-run` no longer tries a write again when it may already be on the tree and someone else changed the object since; it stops with exit 4 and names the object, also when the try, or gwt-run itself, was ended before it knew how the write went. It also keeps passing `--snapshot` until a write begins, so a server that is busy at the login no longer skips the check. `gwt-apply` refuses a list that names an object deleted since the snapshot, and `delete`, `delete_place` and `merge_repository` look at the live object first, and again before they repeat a delete that got no answer. A witness of someone else's birth no longer counts as having a birth. `--revert` keeps an object someone added to after the run, also while a busy server makes it repeat the delete, and leaves an object whose first Gramps ID the log does not hold to a person. `gwt-lint` finds a protected person reached through `link_event` or named by the key of an earlier list, and `gwt-gate` sends one notice when several lanes report a captcha together, and one for each parking when two begin in the same second; a lane with no `--notify` command leaves the notice to a lane that has one. Logins and writes are not sent on to another server after a redirect, a `Retry-After` date is read, a redirect that names the standard port is the same server, snapshots, results, new run folders and the files gwt-run writes are readable by their owner only, and a change list or `--config` file that cannot be read exits 2.
- `gwt-mailcheck replies` no longer matches a mail to a request sent later the same day. It now reads times with an offset (`2026-12-04T16:00:30+01:00`, `+0100`, `Z`) and mail `Date:` headers, and compares them to the minute, second or fraction of a second that both have. A time without an offset, or beside a plain date, used to skip the order check. Now an answer dated two or more days before the sending is left out. A mail in the thread of a sent row no longer goes to a request recorded in another thread when the date rules that row out. The copy of a sent mail in the inbox export no longer answers any request when its `id` is that of a sent row and its sender is the address in the row's `cuenta`/`account` column, which sheets can now have. Without that address, it is a copy when its sender is not the recipient, its subject is the one sent and the two dates agree. `gwt-request-plan --sent` accepts the same dates instead of refusing the sheet. By Marco Tevar (HALCONDEORO), #372.
- Fixes from Marco Tevar's fork (HALCONDEORO), rewritten here with tests. `gwt-rawstore` refuses a damaged `rawstore.tsv` line instead of erasing it or using its hash as a path, and a file named twice is stored once. `gwt-rank` keeps ranges and open dates (`1900-1910`, `avant 1880`), matches `ø æ œ ł đ ß`, and ranks the records of the Geneteka, FreeCEN, FreeREG, HisKi, Dokuklik and Digitalarkivet readers. `gwt-import-excel` refuses worksheets that contradict themselves, reads `aft 1850` as a date with no last year, skips phonetic guides and stages both output files before it replaces either. `gwt-padron` refuses shifted rows, keeps rows with no household number apart, shows a written date beside an age that disagrees, reads ages in months or days, and flags impossible ages, conflicting places and cards of another surname. `gwt-fscache` treats a damaged or future-dated entry as a miss, and `gwt-book-gaps` exits 2 when no book matches the place. The Spanish archive list has the two ArxParrValencia search pages.
- Corrected living checks for open and ranged births, protected credentials on redirects, and fixed reader validation, poller state writes and clock-change gaps. `gwt-check` now handles HTTP-date `Retry-After` values and exits 2 on malformed dumps, reports or settings, also on a `--known` file with no findings list. Dumps, JSON reports and poller files are owner-only when written. Existing files keep their old modes until rewritten, a file whose mode cannot be changed keeps its contents, and the file a symbolic link points at keeps its mode. `gwt-siblings` takes a person born «from 1950» as possibly living, whatever older event is linked to them.
- Research tools no longer lose or misread data in a set of verified cases. `gwt-queue` refuses to write to a TSV that is not a queue and exits 2 on an unreadable queue instead of looking like a finished lane. `gwt-fetch` never prints the Europeana key, saves no repeated scan for the second of two missing Murcia pages, and reports the Gazeta error box as an error, not as 0 results. `gwt-import-gedcom` reads a `CHAR` line in a file with CR line ends, signed decimal coordinates and colliding record ids, and `split` rewraps long values. The kinship tools and `gwt report` read a French Republican year as its Gregorian year, read a relation or event type written as an object, leave step, foster and sponsor parents out of ancestor walks, and exit 2 on a dump cut short. `gwt-cross` counts only a person's own events. `gwt-graves` keeps the year of a date with a qualifier, `gwt-import-dna` names a match whose name cells are placeholders, `gwt-ledger` reads a ledger with a byte order mark, `gwt-geocode` keeps an earlier change list when a run stops, `gwt-film` and `gwt-access` keep the file mode and `gwt-film add` locks the log, `gwt-mh` keeps every record inside the output folder, and `gwt-blog`, `gwt-batch`, `gwt-geneanet` and the novelty tools exit 2 with one line on files they cannot read. `gwt-corpus` exits 2 with one line when `sweep --names`, `sweep --dump` or `xref` cannot read its input, or when the index cannot be read; `gwt-corpus update` reports unreadable files (by path when reading fails, or as a count when `pdftotext` fails), goes on and exits 0. A link under the output folder can no longer move a `gwt-mh` record or a `gwt-batch` page or log outside it. `gwt-geocode` writes nothing to `--out` when no provider answers (exit 3; a place found in a `--geonames` dump is an answer), follows a link given as `--out`, and keeps its staged file private. `gwt-fetch` also cuts the Europeana key out of an answer that repeats it, and two runs never give one file two manifest rows where the output folder can be locked (without POSIX file locks, one run at a time). `gwt-import-gedcom` refuses an id that reads like a key made for another record, such as a note `@S1-TEXT@` beside the `TEXT` of `@S1@`. `gwt-siblings` leaves step, foster and sponsored children out of the siblings and does not take such parents for known parents, `gwt-cross` gives no place points for a witnessed event, and `gwt-ventanas` reads an age in French weeks as no age in years. A dump with a null where a list belongs, verdicts or records of another shape in `gwt-geneanet export`, a coverage log `gwt-coverage add` cannot read and a queue lock that cannot be taken are one line and exit 2. `gwt-geocode` refuses an `--out` that ends in a path separator instead of replacing the file of that name. `gwt-fetch` gives a scan that is downloaded again after it was deleted a new manifest row with the new checksum. `gwt-batch` checks every page and log for a link that leaves `--out` before it deletes the logs of an earlier run or marks a task, and checks each log again whenever it adds a row. `gwt-import-gedcom` keeps every `TEXT` reading of a citation as its own note. A dump whose `surname_list` holds something other than objects, and a queue on a file system that gives no lock, are one line and exit 2. `gwt-fetch` puts a new checksum in the manifest only for the download the old row names, and keeps the provenance note of a Touraine image until its row is there. `gwt-batch --adopt` logs a page before it reopens the task, and `--resume` hands to `manual.tsv` a blocked task the earlier run only logged. `gwt report estimated-batch` gives no estimate for a birth dated in a calendar year it cannot convert, and `gwt-ventanas` keeps an age before a word such as `mesonero`. `gwt-batch` writes a broken answer of a server to its logs as one cell, so it cannot close a task on `--resume`, and exits 2 before any request when `--queue` is not a queue. `gwt-film add` lets everyone who may read the log open its lock. `gwt-geocode` gives a new change list the permissions a new file gets in that folder, default ACL included, and a change list that cannot be put in place is one line and exit 2. `gwt report estimated-years` keeps a Birth or Death dated in a calendar it cannot convert as a dated event.

## [1.11.0] - 2026-12-23

### Change lists

- `gwt-lint` (`living-quote`): a quotation or transcript on a citation or source that reaches someone who may be living — directly or through their events or families — or an `update_note` whose effective note type is `Transcript` or whose text carries a quotation on a note attached to a family, citation, or source (unquoted `General` text stays allowed), is now refused where it passed before.
- `gwt-apply` (`If-Match` on Gramps Web API 3.26.0 and later): when the final pre-write `GET` returns an `ETag`, an update whose target object changed on the server between that final read and the `PUT` now ends with status `conflict` (HTTP 412) and is not retried across `--until-done` or `gwt-run` passes, instead of overwriting the concurrent edit. Changes detected before that final read still follow the normal retry path, and a pre-write `GET` with no `ETag` falls back to an unconditional `PUT`.
- `gwt-apply` (expired lock on servers older than Gramps Web API 3.26.0): an expired tree lock is no longer taken over automatically; the run stops and asks for `--break-lock` after verifying the previous holder has stopped.
- `gwt-geocode --recheck`: the minimum move before emitting an `update_place` op changed from 50 m to 2 km (`--min-move KM` overrides it; `--overrides` rows still emit at any distance).

### Added

- `docs/finding-registers.md` has a Chile section: where church, civil and notarial records are kept, how to visit the Archivo Nacional since May 2026, and how to order copies from home. Based on #334 by Marco Tevar (HALCONDEORO).
- `gwt check cruza-boda-bautismo` compares transcribed marriage and baptism index entries offline: it joins the cards of one act, checks spouse, origin, both parents and dates, and lists what agrees, what is missing or doubtful and what differs. It never confirms a parent. By Marco Tevar (HALCONDEORO), #333.
- `gwt-ledger mark --scope transcription` records images whose text was searched while the original image is still unread. These marks never count as coverage or a second reading, and `query` lists them under `transcriptions`. `gwt-ledger query --resume` splits the unread ranges into those with a text search and those with neither mark. Ported from Marco Tevar's fork (HALCONDEORO).

### Changed

- `gwt-check check` compares descriptions with place names about ten times faster on a large tree (`place-vs-description`, measured on 20,000 people and 4,000 places). It looks up the words of each description in an index of place names instead of trying every place against every event. The findings are the same.
- `gwt-geocode --recheck` no longer writes an op for a move shorter than 2 km; before, the limit was 50 m. Short moves are mostly two gazetteers placing the same town differently, and they replaced good points with municipal centroids. They stay in the report as `below-min-move`, with the distance and the tree's point. `--min-move KM` sets another limit, and an `--overrides` row is written however short its move is.
- `gwt-novelty --candidates`, `gwt-geneanet match`, `gwt-fulltext scan` and `gwt-cross` run several times faster on large inputs, with the same output: a batch folds each stored name once, a scan scores each repeated word once, and `gwt-cross` skips the full comparison for names too different to match. Ported from Marco Tevar's (HALCONDEORO) fork.
- `gwt-check server history` downloads only the transactions it prints. It used to download the whole history of the tree and drop the rest: for 3 rows, 340 KB instead of 6.9 KB on one tree. The request now asks for one page, newest first (`page=1`, `pagesize`, `sort=-id`; checked on Gramps Web API 3.26.0 and 3.27.2). A server that ignores these parameters still gives the same rows. Two transactions with the same time are now listed with the higher id first.

### Fixed

- On Gramps Web API 3.26.0 and later (Gramps Web 26.11.3), when the final pre-write `GET` returns an `ETag`, `gwt-apply` sends it as `If-Match` on the `PUT`, so the server refuses the write when someone else changed the object between that read and the `PUT`. Their change used to be overwritten without a word. The op now ends as a `conflict` naming the object, and it is not tried again. The server version is read once per run; an older server, or a pre-write `GET` without an `ETag`, gets an unconditional `PUT` as before.
- Two `gwt-apply --apply` runs that find the same expired tree lock can no longer both take it. The second one used to delete the lock the first had just made, and both wrote. On Gramps Web API 3.26.0 and later (Gramps Web 26.11.3) the takeover is one conditional `PUT` on the lock note, so one run wins and the other stops. An older server cannot do that: there an expired lock is no longer taken over by itself, and the run asks for `--break-lock` after you have checked that the holder stopped. A run whose own lease ran out no longer deletes the lock of the run that took over when it ends.
- `gwt-check --root` numbers ancestors by birth. It used to follow the first parent family listed, so a person whose adoptive family came first got the adoptive parents' line. Now each side takes the first parent linked as `Birth`, and the mother and the father may come from two families. A link that is `Unknown` or empty is still followed when no `Birth` link decides that side, but not when it belongs to another family than the birth one. Adoptive, step, foster and sponsored parents get no number, even when they are the only family. A `.gramps` backup given to `--since` reads each `<childref>`'s `frel` and `mrel` attributes directly, falling back to the newer dump only when the backup omits them. Surfaced by Marco Tevar (HALCONDEORO) in his fork.
- `gwt-dispensas` reads the older Spanish spelling `quarto` as fourth degree without changing the quoted text.
- `gwt-gate` no longer allows a call when `state.json` is corrupt, cut short, unreadable, or missing from a directory that was used before. Such a file used to be replaced by a fresh state, which ended a running pause, block or captcha parking in silence. Every command that needs the state now exits 2 (`StateError`, a kind of `Paused`, in Python) until someone checks `calls.log` and runs `clear`, which keeps the damaged file as `state.json.bad`. State writes are synced to disk before and after the rename.
- `gwt-import-gedcom` and `gwt-import-gedcom export` refuse a directory as `--report` with exit 2 before they write `--out`, even with `--force`. Before, the change list or GEDCOM file was written or overwritten first, and then the command failed. Ported from #653 in the fork of Marco Tevar (HALCONDEORO).
- `gwt-geocode` no longer proposes a French commune of the same name in another département. A BAN answer is kept only when its own département is the one in the tree, so `Vienne` no longer matches `Haute-Vienne`. Former names (`Côtes-du-Nord`), labels with a number (`Loir-et-Cher (41)`) and départements typed as `Province` are checked too. Based on work by Marco Tevar (HALCONDEORO).
- `gwt-fetch leads` keeps French roles marked `présumé`, `serait` or `sous réserve de confirmation` as low-confidence clues with the whole clause, instead of declaring them with high confidence. Ported from a fix by Marco Tevar (HALCONDEORO).
- `gwt-lint`'s `living` rule follows citations and sources: a quotation or transcript on a citation or source that reaches someone who may be living, directly or through their events or families, is now `living-quote`. Before, only a note on the person, family or event itself was judged, so such a list passed. An `update_note` is also judged by the families, citations and sources that carry the note.
- `gwt-mailcheck replies` no longer gives one received mail to several requests. A mail that fits more than one is reported with one `ambiguous` line per candidate request, and a request with no answer stays in `due`. An answer from the sending day, or after a reminder in the same thread, is still matched. Inspired by #702 in Marco Tevar's fork (HALCONDEORO).
- `gwt-apply --save-snapshot` no longer loses a live object when something is deleted while it pages through the tree: it compares what it read with the tree and reads again until nothing moves, and writes no file if the tree never stops changing. `--since` now also reads again objects written twice in the same second and the members of every family that changed, so the new snapshot holds no stale copy, and it no longer slows down with the square of the number of changes. Snapshots and `gwt-check` dumps are written several times faster, with the same content.

## [1.10.0] - 2026-12-21

### Change lists

None.

### Added

- `gwt-fetch iiif` no longer downloads a view that a Ligeo manifest (AD41 and others) marks restricted or not downloadable, and `--list --locators` adds each view's `call_number`. `gwt-gate challenge` now names the Anubis challenge page. Based on #327 by Marco Tevar (HALCONDEORO).

### Fixed

- `gwt report estimated-years` and `gwt report estimated-batch` no longer take a birth year, a bound or a source event from another couple's marriage, or from a child or sibling whose family link is one-sided. `gwt report missing-acts` now reads the same shared rule.
- `gwt report missing-acts` no longer takes a year hint from another couple's marriage, or from a child or sibling whose family link is one-sided. Ported from Marco Tevar's fork.
- `gwt-request-plan` refuses a `--sent` sent-history file with exit 2 and no plan when a message ID contains whitespace or control characters inside it, and trims outer spaces around an ID so a padded spreadsheet cell still loads and counts as the same message. Ported from Marco Tevar's fork.

## [1.9.0] - 2026-12-15

### Change lists

None.

### Added

- `gwt-request-plan` joins missing-acts reports, catalogue leads and reviewed sent-mail history offline without sending anything, distinguishing confirmed acts from indexes and archival units and supporting `--counts-only`. `gwt-padron localizar` plans checked folio or view ranges offline from a local index and query sheet, reporting overlapping spans without printing names or unit IDs. `gwt-negative` checks the optional `rango_leido` column against the planned `rango` span and numbering unit, with `--require-read-range` to enforce it on every row. `gwt-fetch archive-map --agent-json` returns versioned JSON with an explicit query status and `evidence_kind`. Ported from Marco Tevar's fork.
- `gwt-request-plan` accepts a separate, hand-written inventory of unconfirmed family hypotheses marked `relationship_status: hypothesis_unconfirmed` at the top level and on every person and couple. It repeats the marker in the plan, on each request row and in `--counts-only` output, so a marked inventory's hypothesis counts are never read as confirmed-ancestor counts. In an inventory that has a marker at any level, a missing, mixed or unknown marker gives exit 2 and no output. An inventory with no marker at any level is read as an ordinary report, and its output carries no marker. Ported from Marco Tevar's fork.

### Changed

- `gwt-independent` lets an unsided folio copy resolve to its recto or verso when the same `original_id` appears on one explicit side with consistent readable metadata, so it no longer invalidates a distinct original on the opposite side. Ported from Marco Tevar's fork.
- Move the hard-coded language word lists, date qualifiers, elided date prepositions, column aliases, name-joining particles and note/sheet/coverage labels in the `novelty` tools and the French patterns in `gwt-fetch leads` into `core/gwt_core/locales/<lang>.toml`, loaded lazily through `gwt_core.rules.load_locale` with per-language empty-list guards, preserved module exports (`__all__`/`__dir__`), and raw plus differential parity tests.

### Fixed

- `gwt-dispensas` ignores Spanish and French named-month dates when reading kinship degrees and keeps combining accents attached to their base letters when trimming excerpts. `gwt-atlas --film` refuses inverted, zero or non-numeric image and year intervals before filtering, naming the physical line. Ported from Marco Tevar's fork.
- `gwt-ventanas` no longer gives the deceased the age of a witness, godparent or declarant named just before it as if it were sure (`..., testigo Juan Ruiz, edad 40 anos`, `..., temoin Jean Valnor, cultivateur, age de 40 ans`). The text often does not say whose age that is, so the tool keeps it and marks the window approximate: `aproximada` in TSV / `"aproximada": true` in JSON, with a `motivo` such as `party_age:testigo:Juan Ruiz` naming the role and the person. An approximate age is used only when the person has no other age, so it never narrows, shifts or contradicts a window from a sure age. The age stays unmarked when the deceased is named between the party and the age, when the act is in capitals, when a role word is part of a name or a place (`alias el Padrino Viejo`), when a slash, bar, dash, bracket or new line comes between, and when a word after the name speaks of the deceased (`sacramentado`, `testó`, `muni des sacrements`). TSV output gains two columns at the end, `aproximada` and `motivo`. Witness and godparent words come from `roles.witness`, `roles.godparent` and `acts.party`. Words about the deceased come from `acts.deceased_facts`. Both are in the locale tables (#314).

## [1.8.2] - 2026-12-14

### Change lists

None.

### Added

- `gwt-fetch archive-map` searches a pinned local source catalogue offline: it checks the snapshot's SHA-256, returns only declared fields marked as external data, and with `--orientation` suggests next steps for an empty search. `gwt-fetch iiif --list --locators` prints each selected canvas's ID and archive permalink as JSON, emptying any locator with credentials or control characters. When no image is left to suggest and the facing page is the only one recorded on its image, `gwt-film locate` names the unrecorded side of that spread to check by hand. Ported from Marco Tevar's fork.

### Changed

- `gwt-independent` counts originals, not folios: without an `original_id` column one place, day and tipo counts once; with that column only rows with an ID count, each verified original once, ignoring IDs whose copies disagree or that share an ARK and folio. Ported from Marco Tevar's fork.

### Fixed

- `gwt-check documentos` also reads the dates of a person's vital events, so an open-ended or second recent birth, a death that may still be ahead, an undated birth or baptism with no dated death or burial, or dates out of order withhold the row (an undated death proves nothing, so the birth dates decide), and an event a withheld person or couple links keeps its ID out of the report. `gwt-fetch iiif --image-base` refuses a negative or oversized page width before any request. `gwt-atlas` refuses a file with an empty required cell or an unparsable row, naming the line. `gwt-import-gedcom export` writes a baptism as the standard `BAPM` tag. Ported from Marco Tevar's fork.

## [1.8.1] - 2026-12-14

### Change lists

None.

### Added

- `gwt-check documentos` lists, for each person and couple in a local dump, which birth, baptism, death, burial and marriage events are recorded and how far their citations were reviewed. Possibly living people, couples with a possibly living or private partner, and private records get no row. Ported from Marco Tevar's fork.

### Changed

- `gwt-queue seed-books` now prints only counts, keys a book by its exact name and pending images, parks an open task when the log shows its images finished or gone, and refuses a log with a wrong header or two active claims on one book; an open or claimed task under an older `book:` key still blocks a duplicate, and a finished `book:<name>:<images>` task still covers the same pending images, but a finished bare `book:<name>` task saved no image set and does not block a new task. `gwt-lease` refuses a malformed or ambiguous state file instead of overwriting it, keeps its files owner-only and clears yield marks on pause. `gwt-fetch viewmap --write` writes an owner-only file and will not follow a link. Ported from Marco Tevar's fork.

### Fixed

- A waiting `gwt-lease` lane no longer reserves more than one seat. `gwt-fetch iiif --region` compares percentages exactly, so a cut that ends at 100% is not refused by float rounding. `gwt-fetch viewmap` quotes a carriage return in a file name. `gwt-fetch leads` keeps «amis de l'époux» after a comma and within its own witness list, and only a real HTML entity's semicolon is ignored as a clause end. `gwt-fetch names` keeps a hit whose OCR text moved to rawstore. `gwt-fetch murcia` accepts only ASCII digits in a book ID and refuses an oversized page span before walking it. A zero `gwt-fscache` TTL no longer opens an old cached entry. Ported from Marco Tevar's fork.

## [1.8.0] - 2026-12-13

### Change lists

- A failed operation now holds back later operations that depend on its key. A rerun checks the existing log and the objects on the server before it resumes. Reverting a child link repair restores the previous link.
- A place deletion refuses an ID reassigned after a merge in the list. Verification and logged reruns recognize a completed deletion. An unexplained absence still stops the list.

### Added

- Thanks to Marco Tevar for contributing the research tools, tree maintenance, reports and development checks that form this release.
- The wheel check now finds missing tools. Documentation tests check command names and selected examples against the installed options. Run `python3 .github/scripts/run_tests.py --rows` to check mutation targets before running the tests.
- `gwt-apply` can repair links, update vital event pointers, record estimated years, maintain places and run reviewed recipes. Progress and tally reports show which operations still need attention.
- `gwt-check` can compare readings offline, find gaps in citations and propose repository links. The generated proposals need a ruling before they can be applied.
- `gwt-report links` distinguishes reciprocal family links, one-sided references and people outside the root's group. Other reports cover occupations, missing records, estimated years and publication checks.
- Draft checks, an installation diagnostic and an isolated restore rehearsal.
- `gwt-ledger` records search coverage, archive correspondence and image readings. A crop stays separate from whole-page coverage, even when two people review it. Queue, batch and access tools coordinate searches and record when a service asks the reader to stop.
- `gwt-read saved` works from local JSON. Other tools index downloaded books, compare transcriptions, track which images still need review and distinguish a new finding from a possible namesake.
- `gwt-kinship` labels relatives in a local graph or export. The research commands also cover pedigree gaps, ancestor charts, census households, parish records, variant spellings, place suggestions, French Republican dates and feast days.
- A French archive worksheet groups research gaps by surname and checks the shared ledger. Contributors can collect release notes in `changelog.d/`.
- Offline tree search. `gwt-trees` plans one search per person, site and surname variant on Geneanet, WikiTree, MyHeritage and FamilySearch, then judges the saved results. `gwt-geneanet` reads saved Geneanet index pages and compares them with the tree. `gwt-graves` reads saved Find a Grave and BillionGraves pages into a graves table, matches names against it and exports candidates for `gwt-fulltext nuevo`. `gwt-hipotesis` writes change lists that load possible relatives as tagged, unlinked people and promote one once its act is read; linking them is a separate operation. `gwt-padron` turns a census page into birth and marriage search windows.
- Research guides and documentation for every tool, checked against the code. Related tools share a page.

### Changed

- Estimated-year reports use schema v3 and give a count for ancestors who may be living. Check consumers of older reports before updating.

### Fixed

- Importers report malformed rows without long tracebacks. Publication checks and estimates withhold private details. A lost acknowledgement during a restore no longer authorizes a second apply.
- `gwt-ledger finding add` refuses a finding made only of punctuation, such as `---`.
- Search planning excludes private evidence. An uncertain year or a shared first name alone cannot establish that an act is already in the tree. Census rows from different districts stay separate.

## [1.7.1] - 2026-12-11

### Change lists

- A rerun of a merge whose loser's Gramps ID now names another object skips. For example, a list merges I0005 into I0004, and a new, unrelated person got I0005 after the run. Before, the rerun merged that person into I0004. Now the merge note records the loser's handle on its last line, so the rerun sees that the new I0005 is not the loser and skips the merge. A line a person adds to the note after that one, or blank lines at its end, do not hide the handle. It holds for every merge op, with no other op before the merge, and also when the loser is the `key:` of an add in the list: an object that got the freed Gramps ID and has the add's fields is no longer reused by the add and merged. An op before the merge that names I0005 now stops instead of changing the new I0005, and `--verify` reads it on I0004. A merge note that an earlier version wrote records no handle: there the rerun skips only when the log of an earlier `--apply` of the list shows the merge as done, and otherwise merges as before (#277).
- A rerun of `add_event`, `add_citation` or `add_family` that the list merged away skips when the list also merged away the person or family the event is on, the source the citation cites, or a parent of the family. Before, the rerun stopped with `no Person with Gramps ID ...` (#277).

### Fixed

- A second `gwt-apply --apply` of a list with a merge no longer merges an unrelated object that got the loser's Gramps ID after the first run. The merge note now records the loser's handle, and the rerun compares it with the object that has the ID now (#277). This holds when the first run used 1.7.1 or later. A merge note written by 1.7.0 or earlier has no handle; the Change lists entry above says how a rerun treats it.

## [1.7.0] - 2026-12-09

### Change lists

None.

### Added

- `gwt-check component-evidence` lists the citations, notes and media that two of the family groups `unconnected` reports both hold: a documentary bridge the tree already has between groups it does not link. One line per set of groups, main group first; `--json` and `--limit` as in the other reports. It never sets the exit code.

### Changed

- A digest with a root now shows the path counts beside a relationship whenever a link on the path is not confirmed, so also when it is only unmarked. Before, it showed them only for a probable or weak link, and a heading without counts read as a proven path. A relationship without counts now means every link on its path is confirmed.

### Fixed

- `gwt-read genae search --locality` works again. genae.org moved the province of each locality from the locality to its group on the search form, so the toolkit read no localities and took the form for a blocked page: the search exited 3 and the shared gate paused every Genae lane for 20 minutes. It now reads the province from either place. When the search form loads but not one of its localities can be read, the search now exits 1 as a read error, and the form is neither cached nor reported to the gate. A form that shows a login or a rate limit, and a real block (403, 429, a CAPTCHA, an empty answer), still reach the gate as before (#286).

## [1.6.0] - 2026-11-26

### Change lists

- A rerun of a list that merges a winner away again (`merge_person` I0005 into I0004, then I0004 into I0001) now skips each merge that landed. Before, it stopped at the first merge with `no Person with Gramps ID I0004`. When the list also made the first loser (`add_person` with key `p-new`, then `merge_person` with loser `key:p-new` into I0004), the rerun made that person again before it stopped, so a second `--apply` left a duplicate in the tree. The skip of a merge holds for every merge op, and so does the skip of the add, as the next entry says.
- A rerun of a list that makes an object and then merges it away now skips the add for every class with a merge op. `add_event`, `add_place`, `add_source`, `add_repository` and `add_citation` now do what `add_person` and `add_family` already did. Before, the rerun made the object again, or reused the winner when it had the same fields, and then merged again or stopped at the merge. A new `gwt run` of such a list now stops at its dry run (exit 3), since the add is a skip and not a no-op. Before, it wrote a duplicate. Pass `--accept-skip KEY` when the rerun is meant.
- A rerun of a list whose merge winner's Gramps ID now names another object reads the merge on the one object that holds its merge note. For example, `add_person` with key `p-new`, `merge_person` with loser `key:p-new` into I0004, then I0004 into I0001, and a new person got I0004 later. Before, the rerun made `p-new` again, merged it into the new I0004, and then merged that unrelated person into I0001. Now the three ops skip, and an op of the list that names I0004 stops instead of changing the new I0004, also when it comes before the merges.

### Fixed

- The apply docs said a Gramps Web `GET` ETag never works as `If-Match`. That is no longer true from Gramps Web API 3.26.0 (Gramps Web 26.11.3), where a plain `GET` returns the object's own hash; it works as `If-Match` once the `:gzip` or `:br` suffix a compressed response adds is removed. gwt-apply did not change: it still reads the object again before each `PUT`, which works on every server version and was checked against 26.11.2 and 26.11.3.
- `gwt-spanish-poller` no longer prints `0 pending notifications` or `no changes` for a DEHú inbox it did not read. Before, an accepted list that read fewer rows than its tab counter failed the whole DEHú read, and the summary then showed the kept snapshot from an earlier poll as if it were new, while the inbox had two pending notifications. Now each DEHú list is checked against its tab counter on its own, a short accepted or communications list no longer throws the pending list away, and a side or list that was not read says `NOT READ` in the summary, also when there is no earlier snapshot of it. A short list of any kind still exits 2. The first DEHú read that works after failed ones reports its pending notifications. A sede search that answers «Página no encontrada» is named as such.
- The `gwt-spanish-poller` DEHú login failed about half the time and reported it as «did not reach the inbox (https://dehu.redsara.es/)», which read as a stop on the public page. DEHú and Cl@ve leave about one request in a hundred unanswered, from any network. When the lost request was a script of the DEHú app, the page stayed blank and the login waited out its 6 minutes. When it was a page load, the login stopped at once. Now a page load that times out is tried again, a login page that stays the same for about 18 seconds is loaded again, and a failed login says whether it showed a blank page, the public page or an unknown page.
- A second `gwt-apply --apply` of a list with chained merges no longer makes a person or family the list already merged away, and no longer stops at the first merge. A merge whose winner is gone is read on the one object that holds its merge note now (#263).
- A second `gwt-apply --apply` no longer makes an event, place, source, repository or citation again when the list made it and then merged it away (#267). This holds also when another object of the class got the Gramps ID the merged object had, unless the add would reuse that object.
- `merge_person`, `merge_event` and `merge_family` stop with `winner and loser are the same` when the loser `key:<key>` names the winner, for example when the list's `add_event` reused the winner itself. Before, the server merged the object into itself, which can delete it. `merge_place`, `merge_source`, `merge_citation` and `merge_repository` already stopped.
- A second `gwt-apply --apply` no longer merges an unrelated object that got the Gramps ID of a merge winner the list merged away. The merge is read on the one object that holds its merge note (#268).

## [1.5.0] - 2026-11-10

### Change lists

- A list that makes a person or a family (`add_person`, `add_family`) and then merges it into another with its own `merge_person` or `merge_family` (loser `key:<key>`) now skips both ops on a rerun or a `--verify` once the merge landed, and so does every op between them that names `key:<key>`. Before, the rerun made the object again and merged it a second time, and `--verify` reported both ops as not in the tree.

### Added

- `gwt-ledger check --jsonl FILE|-` answers many checks against one read of the ledger: one JSON object per line in, one JSON answer per line out, with `done` and the matching rows. A sweep that checks hundreds of searches no longer reads and normalises the whole ledger for each one. Each line goes through the same code as a single `check`, so the answers are the same. A bad line stops the batch with exit 2 and names the line. The single `check` does not change.
- `gwt-ledger scan add` and `scan check` log which images of a book were read and print the ones nobody read yet, so a lane does not sweep the same images twice. The rows are ordinary ledger rows with the query `<book> img <first> <last>`; a read with no `--person` counts for everyone, and `--skip` keeps unread images as gaps. `gwt-ledger void --person ''` retracts only the rows logged with no person (#255).
- `gwt-apply` `update_person`, `update_event`, `update_place` and `update_family` take an optional `expect` object: for fields of `set`, the value the object had when the list was written. A field someone changed since is a conflict in the dry run and in `--apply`, and nothing of the op is written; the conflict line shows the value the tree has now. A field that already has the new value is a skip, so a rerun and `--verify` of a landed list still pass. Dates compare as dates and places by the place they name. `update_family` takes no `father` or `mother` in `expect`, since it never replaces a parent. A list without `expect` behaves as before.

### Changed

- `gwt-ledger check`, `add` and `void` run about a third faster on a large ledger. `normalize` skips the accent strip for ASCII text, and the typo match sorts its candidate words once per query instead of once per word. The output is the same (#261).

### Fixed

- A refused `gwt-queue` command (exit 2) no longer writes the queue file. A rejected `add --jsonl` batch used to create a header-only queue on a new path, and every refused command rewrote an existing queue with the same rows. The file now keeps its bytes, and a queue that did not exist is not created. `add --jsonl -` also leaves stdin open for the caller.
- `gwt-ledger` reads a row written by hand with `found`, `negative`, `nothing`, `miss` or another word of the `import-tsv` synonym map as that result. Before, every reader took such a row as not searched, so a lane ran a found record again; `stats` now counts these rows under `hit`, `none` or `unproven` instead of under their own words. The file and the row ids do not change. A result outside the vocabulary and a `next_date` that is not `YYYY-MM-DD` now get one note on stderr per command, with the count and the first `file:line`; such a `next_date` is never due, where before it was compared as text.
- `gwt-queue add --jsonl` no longer slows down with the square of the batch. It looked for the highest task id, and with `--dedupe` scanned the whole queue for a match, once per line. It now reads the queue once per batch: 20,000 lines into an empty queue take under a second instead of half a minute. Ids, order, dedupe decisions and output are the same as before.
- `gwt-queue add --jsonl` reads `priority` the way `--priority` does. A float or a bool (2.9, 2.0, 1e2, true) now stops the batch with exit 2 and writes nothing. Before, it was cut to an integer (2.9 became 2, true became 1). An integer string such as `"+5"` is still accepted, and an empty string is still refused (#253).
- `gwt-apply --verify` and a rerun of a list that makes a person or family and then merges it into another no longer report the add and the merge as missing, and a second `--apply` writes nothing. The add skips when the winner carries the note of that merge.

## [1.4.0] - 2026-11-09

### Change lists

None.

### Added

- `gwt-apply --server-backup` can make the backup with a second login: `GWT_BACKUP_USERNAME` and `GWT_BACKUP_PASSWORD` of an owner or admin of the same tree, in `--config` or the environment. The writer stays an editor and keeps the lock and every write; the backup login gets only the backup calls and follows no redirect. `GWT_BACKUP_TOKEN` or only one of the two keys exits 2 before any request. `gwt-run` passes the keys through its `--config` with no change (#251).

## [1.3.3] - 2026-11-07

### Change lists

None.

### Fixed

- `gwt-read genae search --locality` now checks the value against the site's search form for the province: a listed name becomes its id, and an id is confirmed to belong to that province. Before, a name or an unknown id went out as `l=` and the site silently ignored it, so the search looked filtered but returned the whole province. An unknown, ambiguous or blank value now exits 64 (`--locality ''` used to search the whole province), and the run prints which locality it searched (#246).
- `gwt-read pares search` no longer pauses every lane when one query gets an empty or unreadable page. It reads the source's canary once, live, through the gate; when the canary answers with at least its minimum, the search exits 7 (`unreadable`, new), saves and caches nothing for that query, and the gate only logs it. A canary that is empty, short, walled, unreachable or the search itself keeps the wall (exit 3). Record an exit 7 as `unproven`, never `none` (#237).
- `gwt-ledger add` and `import-tsv` no longer create `./buscado.tsv` when no ledger is named. With neither `--ledger` nor `$GWT_LEDGER`, no `--ledger-dir` or `$GWT_LEDGER_DIR`, and no `./buscado.tsv` in the current folder, they exit 2, name the path and write nothing. Before, a logger run without its variables wrote its rows into a new `buscado.tsv` wherever it ran, outside the lane files, and its rerun was then refused as already logged. A `./buscado.tsv` that already exists is still used, and lane files under a ledger directory are written as before.

## [1.3.2] - 2026-11-07

### Change lists

None.

### Fixed

- `gwt-read genae search` now marks a cached answer like every other reader: the `results` line ends in ` (cache)` and the evidence has `from_cache: true` when all four blocks came from the cache. Before, a cached zero printed exactly like a live one, so a lane could log it as a search it never sent (#241).
- `gwt-ledger add` no longer logs the same search twice. A row the ledger already holds, in any lane file (same person, source, query, date and result), is skipped with a note on stderr naming it, and `add` exits 0. Before, a lane that ran its logger a second time doubled every row, as `import-tsv` already refused to do.

## [1.3.1] - 2026-11-06

### Change lists

None.

### Fixed

- `gwt-read boe search` now marks a cached answer like every other reader: the `results` line ends in ` (cache)` and the evidence has `from_cache: true` when every page came from the cache. Before, a cached zero printed `0 of 0` exactly like a live one, so a lane could log it as a search it never sent (#239).

## [1.3.0] - 2026-11-05

### Change lists

None.

### Added

- `gwt-ledger void` retracts the rows of one exact search (same person, source and normalized query) with a reason. Before it a wrong row could not be taken back: `check` kept counting it as done, and a void was only words in a note. `check`, `due`, `stats` and `coverage` ignore the retracted rows; `list` still shows them, ending each row with its id and `voided` on a retracted one, and a later row of that search counts again, through `add` or `import-tsv`. A void that names a row no longer there (a voided line edited by hand) warns on stderr.

### Fixed

- `gwt-run`: a step that runs again rewrites its `<step>.out` and keeps the attempt before as `<step>.out.prev`, so after a resume `gate.out` no longer shows the old `FAIL` above the new `OK` (#228).
- `gwt-run`: a step that passes on a rerun no longer keeps the exit code and findings of the failure before it in `run.json`, and a resumed run that finishes no longer keeps the run's own `exit` and `why` from the stop before it. Run folders written by an earlier version keep the old values on steps that were already ok, because a resume skips those steps.
- `gwt-run`: the gate no longer fails on `place-no-coords` for a place the list's own apply created, which geocoding fills after the run; a list that adds a place and an event on it used to stop with exit 7. Those places are named at the end of `gate.out` and under the gate's `geocode` in `run.json`. A place that was in the tree before the run, or that someone else added during it, still fails the gate.

## [1.2.0] - 2026-11-04

### Change lists

- `gwt-lint --rules principal`: a citation of a FamilySearch record hung on someone the record does not name gets `principal-unnamed` now and exits 1, where it used to lint clean.
- `add_person` accepts an empty `first_name` when `surname` is known, without guessed placeholders. Both fields remain required and a wholly blank name is refused.
- `update_person` refuses a `set` whose `first_name` or `surname` is not text, or that would leave the person with no first name and no surname. A list that blanked both, or set either to a number or `null`, now stops.

### Added

- `gwt-apply`: `update_place` clears a place's point with `"set": {"lat": "", "long": ""}`, so a place no event uses can lose an old point inside a reviewed list, with its dry run, log, `--verify` and `--revert`. Both go together: one empty and one set is still refused, and `add_place` still needs numbers. A place with no point is skipped.
- `gwt-import-gedcom export` writes a GEDCOM 5.5.1 file from an offline tree file (a `gwt-check dump` or a `gwt-apply` snapshot) without touching Gramps. People who may be living become a `Living` placeholder, private objects and private parts of objects are left out, and only sources an exported citation points at are written. Names of the living quoted in free-text notes are not redacted; the report counts those notes.
- `gwt-rawstore migrate --dry-run` shows what the run would upload, untrack and delete before it does any of it. Each binary gets a line saying whether it would be uploaded or the store already holds it, and whether its `rawstore.tsv` already has a matching row; totals follow, and with `--remove` or `--evict` the files and bytes that would leave git or the disk, by extension. It sends only `HEAD` requests and writes nothing: no upload, no manifest or `.gitignore`, no `git rm` or `git add`, no deleted file. It refuses a sparse checkout like the real run, and exits 1 on any file the real run could not store: one it cannot read, a failed `HEAD`, or an object whose stored sha256 does not match.

### Fixed

- `gwt-apply` names the kinds that can carry a citation, media or note when it refuses an attach or detach, and points a citation it refuses at `add_note`.
- `gwt-lint --rules principal` checks every person a record's citation hangs on: a person, an event's primary people, a family's parents, a child_ref's child. Each one must be a persona of the saved record by name (alternate names count, and words compare as an index spells them: b/v, y/i, one letter changed, dropped or swapped), or the op gets `principal-unnamed`. It used to check only the page, so a baptism attached to someone it never names passed. One person the record names covers no other, and a candidate row, which holds one persona only, never makes anyone unnamed.
- `gwt-lint --rules role` reads the direction of «de», «di» and «of»: «Ana, hija de Luis» calls Ana the child and Luis a parent. It used to call Luis the child, so every «hija de», «hijo legítimo de», «figlio di» or «marido de» note was a false `role-mismatch`. The words are the new `of` entry of each locale's `roles` section. When the other side of «de» names another persona of the record («Luis, marido de Rosa»), neither is judged, since the words say nothing of how they stand to the principal; nor is a father named on both sides, inside his namesake son's name and after «de». `principal` still excuses a persona named with any role word, whichever way «de» points.
- `gwt-lint --rules weak`: a `tag` on a `merge_*` op is no longer `weak-inert-tag`. `gwt-apply` writes a merge note on the winner and gives it the op's tags.
- `gwt-lint --rules protect`: an `update_event` that sets only what a protected person's event already has (the same date, by what it means, the same place, type or description) is no longer a finding; `gwt-apply` skips it. When it changes something, the code names the field it changes.
- `gwt-lint --rules count`: a number right before a comma («acta 5, imágenes ya en el árbol») is a record's number, not a count of the tree.
- `gwt-corpus update` indexes `.tsv`, `.csv` and `.eml` files now; it used to pass over them in silence, so a search said «not downloaded yet» for tables and saved mail already on disk. A TSV or CSV is one row per line, so a hit points at its row (`people.tsv p.2`). A mail is its decoded headers and its text parts, each in its own charset; attachments that are not text stay out, and the HTML copy of a plain part is not read twice. A TSV with a `person_key` column (a gwt-ledger or gwt-queue file) is left out, because a person would find the query asked for them. The request a saved search table repeats on every row (its `query`, `q`, `params` and `url` columns) is left out, as a JSON answer's is, so a row never matches the name it was asked for. A mail whose `From` or `Content-Type` Python's parser breaks on (an unclosed quote) is still read, with that header as raw text, and never stops the update.
- `gwt-corpus update` reads a list of hits under a JSON key `links` now, one row per hit with the hit's own `h`, `href` or `url`, so each hit points at its record. Every value under `links` used to be dropped, so a saved search answer of that shape was indexed with no text. A GEDCOM X `links` object (hrefs) is still left out.
- `gwt-ledger`: a `none` logged before 1.1.0, with no `control` column, now reads as `unproven`, the way `add` stores a `none` with no `--control-ok` since 1.1.0. Before, `check` counted it as done and lanes skipped the rerun 1.1.0 meant to send those rows to. `coverage`, `list`, `due` and `stats` read it the same way. The ledger file is not rewritten: a rerun logged with a control run is what makes the search count again.

## [1.1.0] - 2026-11-03

### Change lists

- `gwt-apply`: an `add_person` whose key already names a person in the tree with a different first name, surname, or given gender or Gramps ID is a conflict now, not a skip, so evidence that follows it is never hung on someone else. Updates in the same list and a rerun proven by the list's own apply log still pass. The conflict names each differing field: make the op match the tree, or give it a new key.

### Added

- An agent skill, `skills/gramps-web-toolkit/SKILL.md` in the Agent Skills format. It teaches an AI agent the safe order of steps for changing a tree (snapshot, change list, lint, dry run, `gwt run`, verify) and the traps, and points to `--help` and the docs for the rest. Install it with `npx skills add GeiserX/gramps-web-toolkit --skill gramps-web-toolkit` or `gh skill install`. A test in `skills/` fails when the skill names a tool, subcommand or option the tools do not have, or links a docs page or heading that does not exist.

### Changed

- `gwt-report digest --lang es|fr` translates the digest's own text now: title, side headings, item labels, confidence, `[weak]` and the cut note, not only the relationship names. Event types, sources, places and descriptions stay as the tree stores them. English output is unchanged.
- `gwt-apply`: an apply that finds the tree locked says how many seconds are left on the holder's lease, and to pass `--break-lock` only after checking on the holder's host that it stopped, since a PID checked on another machine proves nothing.

### Fixed

- `gwt-apply LIST --apply --save-snapshot FILE` exits 2 now. It used to save the snapshot, skip the list and exit 0, so the caller read a write that never happened. Save the snapshot, then apply in a second command.
- `gwt report digest` no longer prints a web address twice on one line when the item's text already shows it, as a citation page that holds the record's address does. Only whole addresses count, so a shorter address that starts the same way is still listed. In `--format html` an address inside the text is now a link where it stands.

## [1.0.0] - 2026-11-03

### Change lists

- `gwt-apply`: `detach`, `remove_tag` and `unlink_child` of something the target does not have are a conflict now, not a skip, so a mistyped ID no longer passes a dry run. Add `expect: "absent"` to an op that may find it already gone; `--verify` still reads it as landed. A rerun of the same list after a crash skips the removals an earlier `--apply` of it logged as done. The skip line of an `update_source` or `update_family` that changes nothing now reads `already has those values`. `attach_existing` is unchanged unless it says `expect: "absent"`.
- `gwt-apply` dates: `julian ...` and `french ...` dates (`julian 1700-02-11`, `french an XII-01-01`) and `text: ...` text-only dates are read now; they used to be refused. Two dates with the same numbers in different calendars, or two text-only dates with different texts, are now different dates when an op compares them (the event reuse of `add_event`, `merge_event`, `update_*` skips), where they used to count as the same. Gregorian dates compare as before.

### Added

- `gwt-rawstore doctor [--repo PATH] [--json]` checks how a research repo uses the disk and prints the fix for each finding: too many packs (`--max-packs`, default 500), more than 50 packs outside the multi-pack-index, more than 100 promisor packs written in a day (lazy fetching), tracked binaries over `--max-binary-gb` (default 1), scratch or cache folders inside the work tree over `--max-tmp-gb` (default 1), and on macOS big folders Time Machine still backs up. It is read-only and never fetches. Exit 0 clean, 1 findings, 2 cannot run. Hard-won lessons 55 to 57 explain the partial-clone rules behind it.
- `gwt-leads --archives builtin:es,fr` (country codes, or `builtin:all`) reads a catalogue of about 200 archives and record portals in 79 countries that ships with the tool, one TSV per country under `leads/archives/` (`xx` holds the sources that span countries). A gap's record gets every row whose place names match a level of its place, whose record types hold it and whose years and `coverage_places` include it: the first as `where`, the rest as `also` (deepest level first, online sources first within a level, and a region row only for places in its own country), and the rows that match the place but cannot hold this record under `outside` with why, so a search there is not counted as a negative. The queue note lists up to three. Catalogue urls take `{given}`, `{surname}`, `{code}`, `{year_from}` and `{year_to}` besides `{place}` and `{year}`, every value URL-encoded. `gwt-leads archives probe [--country CC]` checks the urls live (robots.txt first, two seconds between requests) and dates the ones that answer; it is for maintainers and never runs in CI. `--archives FILE` reads your own file exactly as before.
- `gwt-apply` ops for what lists used to write by hand through the API: `update_media` (description, date, path, private, and the file itself against its current MD5), `delete` (only an object nothing points at; `--revert` makes it again), `merge_place`, `merge_source` and `merge_citation` (the server's merge), `reorder_refs`, `add_alternate_name` and `remove_alternate_name` (people and places), `set_external_id` (FamilySearch in `_FSFTID`). `private` in every `update_*`; `call_name`, `nickname`, `title`, `suffix` in `update_person`; `father` and `mother` in `update_family` for a family that lacks one; `source` with `expect_source` in `update_citation`; a region (`rect`) on `add_media` and `attach_existing`; `add_media` refuses text, HTML, JSON and mail files unless `force`. `ops_table()` lists every op with its fields.
- `gwt-geocode`, a new tool that puts coordinates on the places a tree's events use, so the Gramps Web map is not empty. `gwt-geocode --snapshot DUMP --out changes.jsonl` reads a `gwt-check dump` or `gwt-apply` snapshot offline and writes `update_place` ops with `lat` and `long` for `gwt-apply`, plus a TSV report (match, provider, confidence, distance). Places no event uses never get a point. Each place is looked up with its hierarchy through CartoCiudad (Spain), the BAN (France), a GeoNames dump you downloaded (any country) and Nominatim (anywhere, one request a second, cached on disk). A church, building or cemetery must lie within 5 km of its town (a street within 2 km), else it gets the town's point and the report says why; a church never matches a namesake that only shares its words; an `--overrides` file always wins; a point already in the tree is kept unless `--recheck` asks again, and even then a church's own point is never replaced by its town's.
- `gwt-read <source> control` runs the source's canary searches (public, neutral queries with a known minimum of rows) without the cache, and exits 3 with a `void` line when one reads less. `search --controls before|after|both` runs them around one search, read without the cache: a short canary before means no search, after means the run is void, and the files and cached answers the search left are removed. Each source declares the marks of a page with rows and the site's own "nothing found" words; `gwt_reader.classify()` calls any other page `unknown`, a STOP. Sources now come from one registry (`gwt_reader.SOURCE_MODULES`, `read/_template.py`, [gwt-read sources](https://geiserx.github.io/gramps-web-toolkit/sources/)), and `run_tests.py --mutants` also reads `<pkg>/mutants.d/*.txt`. Existing commands, options and output are unchanged, except the new optional `place_orig` key on FamilySearch candidates (below).
- `gwt-read familysearch record`: a 403 whose answer says `Access to artifact denied` or names the record's permissions without `ThemisPrmAnyone`, or a 403 while the `--control-ark` record still answers, is `restricted` (exit 5, an envelope with `access: restricted`), and the gate only logs it as a denial. A plain 403 with no `--control-ark`, or one whose control read fails, is still a block.
- `gwt-fscache`: `FSCache.forget(method, url, headers)` drops one stored answer.
- `gwt-read familysearch` candidates carry `place_orig`, the event place as the index typed it, when the record has one: the `_ORIG` place and parish fields, and the typed place some collections keep inside `EXT_DATA` or `FS_UNSUPPORTED`.
- `gwt-report`, a new tool that reads an offline dump or snapshot. `gwt-report kin DUMP A B` lists every blood path between two people (through Birth, Adopted or Unknown parent links, never a marriage or a step link), the common ancestors with their Ahnentafel numbers from each side, the relationship name in English, Spanish and French (cousins of any degree and removal, half relations), how many links of each path are confirmed, probable, weak-tagged or unmarked, and implex in either pedigree. `gwt-report digest --from OLD --to NEW` lists the new people, events, citations and media by person and, with `--root`, by side and kin distance, with Gramps Web links (`--base-url`) and the web addresses their citations hold; `--told FILE --audience NAME` leaves out what that audience was told, and `--mark` records what it shows. Double cousins get both relationships, a big pedigree keeps both sides (the path cap drops the most distant paths first, and a digest says when it cut), tags that say `débil` or `faible` are weak by default, a digest of two different trees exits 2, and `--format html` keeps to the inline tags chat apps accept.
- `gwt-fetch --rawstore` (on `iiif`, `digibib` and `gazeta fetch`) moves each downloaded image or PDF to the gwt-rawstore bucket and deletes the local copy once a `HEAD` confirms it. `gwt-rawstore migrate --evict` does the same for images already committed: upload, `git rm --cached`, then delete the local copies, once every upload is confirmed.
- `gwt-check` finds media Gramps Web cannot show. `media-non-viewable`: a text, JSON, HTML, mail or archive file, shown only as a grey icon. `media-file-missing`: a media object whose file the server does not have (one request on a live check). With `--download`, which reads each image's 256 px thumbnail and needs Pillow: `media-tiny` (longer side under 200 px), `media-uniform` (a blank, grey or failed image) and `media-dup-page` (the same page twice on one citation, as different files). Without Pillow those three are skipped with a note. `gwt-check dump --download` keeps the measures in the dump for an offline check. `media-uniform` and `media-dup-page` are for information only. The answers sit in the dump under `media_status`, beside the objects, so gwt-apply can still write objects from a dump back. An offline check of a dump without them (an older dump, a gwt-apply snapshot) now prints `media files not checked: N`.
- `gwt_core.rules`, the shared rules new tools import: `possibly_living()` returns whether a person may be alive with the reason (`child-born-1990`, `dna-match`) and the latest year they can have been born, inferring from any dated event of the person's own and of their children, grandchildren, spouses, siblings and parents, reading every date by the latest year it allows (the end of a range, no end for «after», other calendars through their day number), and counting a DNA match with no dates as living; `find_ids()` finds a Spanish, French, Italian or US identity number with a right check digit in text of any language; `fold()` folds names with a language's spelling pairs and particles; `read_date()` reads gwt-apply's date grammar and, with a language, written dates such as «12 de marzo de 1890». Word tables (months, record roles, life events, church-name abbreviations) for es, en, fr, it, pt, de, nl, ca, eu, gl and la ship in the package. No tool uses them yet; nothing changes for existing tools.
- `gwt-ledger` keeps one name per source, proof for every negative, and requests to archives. `ledger/sources.tsv` is a shipped registry of sources (id, aliases, country, kind, covered years), extended by your own file (`--registry` or `$GWT_LEDGER_SOURCES`); `add` and `check` store and match the canonical id, so `fs` and `familysearch-index` rows answer a check for `familysearch` (the ids match `gwt read`'s), and a source close to a known name (a typo, a spelling drift) exits 2 unless `--new-source`; a source far from every known name is kept as its slug with a note. New results `restricted`, `paid`, `in-person`, `out-of-coverage` and `unproven`; `add --result none` without `--control-ok RUN` (a passing `gwt read <source> control` output, or a run id; a path that names no file is refused) is stored as `unproven` and counts as not done. `check` takes `--agent`, `--label` and `--date` like `add`, and works with `--person` and `--source` alone. New: `stats --by source` (hit, partial and blocked rates), `coverage --dump --sources [--root]` (a person by source matrix with `n/a` outside a source's years; rows keyed by Gramps id, `<id>-...` or a name only one person has), `import-tsv FILE --map [--control-ok RUN]` (column-mapped import with a synonym map for results, the same control check as `add`, and rows already in the ledger skipped), `request add|update|list|due` and `costs --by payer|archive|person` (requests with channel, thread, due date, cost, currency and payer), and `due --ics` (an iCalendar file of every pending date). The ledger gains a tenth column, `control`; older files read as before, and `list` and `check` print it. `gwt-queue done` takes the new results too. Breaking for scripts: a source name close to a registry name exits 2 (use the known name, add an alias in a `--registry` file, or pass `--new-source`), and a `none` with no control run is stored as `unproven`. A copy of `gwt_ledger.py` outside the package needs `sources.tsv` beside it.
- Four new `gwt-read` sources, open APIs with no account: `openarch` (Open Archives: person records from Dutch, Belgian and other archives; `record ARCHIVE:UUID [--gedcom]` reads every person of a record and can save its GEDCOM), `wikitree` (WikiTree public profiles; `record ID --ancestors N`), `archiveorg` (Internet Archive catalogue, or `--fulltext` inside the scanned text, with each item's IIIF manifest and OCR link) and `matchid` (France's deaths since 1970, the online twin of `insee`, optional `$MATCHID_TOKEN`). Each has its own gate, cache rules and canary, reads "none" only from the API's own zero count, and treats an answer of any other shape as a STOP. A 5xx or no answer from these APIs is an outage, exit 3, through the new `gwt_reader.get_api()`. Pages: [gwt-read sources](https://geiserx.github.io/gramps-web-toolkit/sources/).
- `gwt-fetch iiif --image-base URL/info.json` fetches a IIIF Image API base with no Presentation manifest (French departmental archives) at the native width from `info.json`; `{page}` in the URL takes each `--pages` number. `--native` does the same for each canvas of a manifest, past `full/max` caps such as Antenati's 10 megapixels. Both refuse an image whose width is not the one `info.json` gives, so an upscaled or shrunk file is never saved. Re-running a `full/max` download with `--native` in the same folder adds `<name>_native.jpg` beside each capped page.
- `gwt-fetch iiif` turns a Canadiana viewer URL (`heritage.canadiana.ca/view/<id>`) into its manifest. A Canadiana run waits the 10 seconds between requests that its robots.txt asks for. The fetch page lists manifest URL templates for Riksarkivet, ANNO, the Bayerische Staatsbibliothek, the National Diet Library and the Internet Archive.
- `gwt-fetch crop IMG (--box x,y,w,h [--from-size WxH] | --grid 2x3 [--overlap 10%] | --half left|right) [--max N] [--out DIR]` cuts a saved page into JPEG pieces beside it (or in `--out`), each with a `manifest.tsv` row that names the source file, its sha256 and the box. It never adds rows to a `manifest.tsv` another tool wrote. Needs Pillow (extra `crop`); without it the command exits 2.
- `gwt-import-gedcom`, a new tool. `gwt import-gedcom FILE --tree SNAPSHOT --batch NAME --out LIST` turns a GEDCOM 5.5.1 or 7 file into a gwt-apply change list (people, families, events, places as a hierarchy matched against the tree, sources, repositories, citations, notes, external ids), with keys from the file's SHA-256 and each record's id. A person who looks like someone in the tree is held until `--same @I3@=I0042` or `--different "@I3@=why"`, people who may be living are held unless `--allow-living`, and Julian and French Republican dates keep their calendar. `audit FILE` reports encodings (each line read in another encoding than declared), look-alike records, impossible dates, orphans and broken pointers; `split FILE --root ... --out-dir DIR` writes one GEDCOM per root with spouses as stubs. A character an exporter cut across a `CONC` line is put back together, a bare line inside a note is kept as a new line of it, a Windows file labelled ANSEL or UTF-8 labelled UNICODE is read as what it is and reported, a person whose `_UID` is on a tree person is held as that person (new people get their `_UID`), look-alike couples inside the file are kept apart like look-alike people, `_MARNM` becomes a Married Name, and `--decisions FILE` / `--write-decisions FILE` carry hundreds of `--same`/`--different` decisions. People and places are matched through indexes, so large files and trees take seconds; gwt-apply's preflight compares new people the same way.
- `gwt-gate human <lane> <what> --url U` parks every lane until a person solves a captcha, triples the gap like a hit, and runs the `--notify` command template (`{site}`, `{lane}`, `{url}`, `{what}`, no shell) once per parking. `gwt-gate wait-clear --probe CMD` ends the parking when the probe exits 0, reminds once after `--timeout`, then exits 5 still parked. `gwt-gate auth-expired <lane> --account A --session FILE` parks only the lanes that `wait --account A`, leaves the gap alone, and lets them go when the session file changes. `--profile HOST` applies a site's published limits from `gate/profiles.tsv` (per hour, burst and cooldown; each row cites its source). `gwt-gate eta <n>` estimates how long n requests take, and `gwt_gate.challenge()` / `gwt-gate challenge FILE` names the bot wall (Radware perfdrive, Imperva, Cloudflare, hCaptcha, reCAPTCHA) in a saved answer (exit 2 when it cannot read the file). `clear` also releases expired accounts, and a notice that fails makes `human` exit 1. Existing calls behave as before.
- `gwt-run`, a new tool: `gwt run LIST --config FILE` takes one change list through a backup (`gwt-apply --save-snapshot`, read back whole, md5 kept), a dry run on that backup, the apply, a verify and a `gwt-check check --from` gate against the backup and `--known`, and writes `run.json` with every step's status. It reads the steps' JSON, never their printed lines. A conflict, an error, or a dry-run skip that is not a no-op stops it before any write (exit 3) unless the skip is named with `--accept-skip`; an apply that fails on a busy server is tried again up to `--apply-tries` times without writing anything twice; a step with no output and no API call for `--stall` seconds is ended (exit 5, naming the last call). Until the apply writes, running the same command again starts over from a backup that reads only what changed (an edited list is accepted); after that it goes on from the first step that is not done, and refuses a changed list, another server or tree, or a changed backup. `--server-backup` stays on until the server confirms a backup, so nothing is written without one. Ctrl-C or SIGTERM on gwt-run ends the running step too. `gwt-apply --save-snapshot` now prints one progress line per page on stderr, and its snapshots record `read_started`, so `gwt-check --from` on one no longer guesses when the read began.
- `gwt-import-dna`, a new tool: `gwt-import-dna --site myheritage|ftdna|gedmatch|livingdna|ancestry|other --tested I0001 --snapshot DUMP --out changes.jsonl FILE...` turns a site's match list and segment file (CSV) into a change list: per match an `add_person` tagged `dna-match` (unless the match is already in the tree), an `add_association` with relation `DNA`, a Research note whose first line marks the site, the match and its cM, and a segment note in the format Gramps Web's DNA view parses (pinned in the tests to a string the server was seen to accept). A match already in the tree is found by `--id-map`, by an earlier import of the same site, or by another site's import with the same name and a close cM (20 cM and up); contact, e-mail, country and location columns are never read; output splits into files of at most `--batch` ops without splitting a match.
- Four more `gwt-read` sources, open APIs with no account: `riksarkivet` (Sweden's National Archives: scanned church books and other volumes by parish or series, each with its reference code and IIIF manifest for `gwt fetch iiif`), `tna` (The National Archives (UK) Discovery: wills, service records and the catalogues of 2,500 UK archives, with `archive` lines naming which archives hold matching entries, and `record ID`; the gate keeps it to 120 calls an hour, under the API's daily limit), `census1950` (the 1950 US census name index for every state and Puerto Rico: one row per matching schedule line with its enumeration district, line and page scan in NARA's public S3 bucket, marked `machine: true` when only the handwriting-recognition index read it) and `digitalnz` (Papers Past, New Zealand newspapers from 1839, through the DigitalNZ API, with each article's link and the words around the query). Each reads "none" only from the API's own zero count and stops on an answer of any other shape. Pages: [gwt-read sources](https://geiserx.github.io/gramps-web-toolkit/sources/).
- `gwt-lint`, a new tool: `gwt-lint LIST --snapshot DUMP` checks a change list against the tree before it is applied, with rules for scope (blood relatives of `--root` and their spouses, through birth, adoptive or unknown parent links only), protected people, possibly living people (exact dates, places, quotations, marriages, identity numbers), overlap with open lists and updates already applied, the weak tag on weak claims, and text that counts what the tree holds. Every finding has a stable code; it exits 0 clean, 1 on findings and 2 when a rule had nothing to check. `gwt-lint --prove LIST` runs every rule on its own broken copy of the list, under your own settings, and fails unless each could look and fires its own code.
- `gwt-corpus`, a new tool that searches everything already downloaded before an agent goes back to a site. `gwt-corpus update ROOT...` indexes gwt-fscache answers, reader envelopes, text files and PDF pages (with `pdftotext`) into one SQLite FTS5 file, each row with its URL, sha256 and page. `search` folds accents, needs every word near the others (never OR, and a `+` stays a separator), and answers 0 hits with «not downloaded yet»; a raw `--fts` expression needs a `--control` that matches. `sweep` looks for every person of a TSV or dump with control names checked before and after (a lost control voids the run) and can write gwt-ledger rows: a match is `partial` (a lead), a miss is `none` due again at once, so a corpus miss never stops the search on the site. Particles (de, la, van) are never a surname, and two-word names, pairs and surname-and-town matches count only when rare. `xref` crosses a book or gazette with a dump (full name, surname pair, surname and town; dictionary headings «SURNAME, Given» flipped) and writes gwt-rank candidates with page and md5. Standard library only.
- Four new `gwt-read` sources for historical newspapers, searched inside their text: `bvph` (Spain's Biblioteca Virtual de Prensa Histórica), `delpher` (Dutch newspapers 1618-1995, through the KB's open SRU API, with each article's OCR text), `trove` (Australian newspapers, with your own free API key in `$GWT_TROVE_KEY`; without it, exit 4) and `kramerius` (the MZK and NKP Czech digital libraries, public pages only, with each page's image URL and, at the MZK, its IIIF service for `gwt fetch iiif`). A row is a page or an article that mentions the words, role `mention`, never a person, with the words around them in `text`. `bvph` takes only a phrase in double quotes, walks every results page up to `--pages` (6) and prints a `capped` line when it stops there; a 429, the HTTP 200 skeleton the site serves when it soft-blocks, or "No hay resultados" on a later page is exit 3, never zero results. A page that shows hits but whose rows cannot be read is a STOP too, and an issue dated only in its title keeps that date. `delpher` and `trove` put the query in brackets when `--from`/`--to` add a date filter, so a quoted phrase or an `OR` keeps its meaning. Each source has its own gate, cache rules and canary. Pages: [gwt-read sources](https://geiserx.github.io/gramps-web-toolkit/sources/).
- `gwt-lint` evidence rules, read from the records you saved (`--records DIR` or `records` in lint.toml; nothing is fetched): `quote` (every quotation of four words or more is in a field of the cited record or a saved transcription, after NFC only, and shorter spans next to a cited record too; a quotation with only an image behind it needs a signed row in `--readings`), `principal` (every FamilySearch ark in an op, note text and reasons included, is the record's principal, of the right event; the fix is the principal's ark), `role` (the family role the list gives a persona matches the record; two parents of one sex) and `placement` (sacraments on a church the record's typed place names, civil events off churches). An ark with no saved record makes the rule exit 2. With no `--rules`, these run too; a list that cites no record and quotes nothing needs no saved records. See https://geiserx.github.io/gramps-web-toolkit/lint-evidence/
- Five new `gwt-read` sources for open parish and census indexes with no API: `dokuklik` (the Basque archive's index of baptisms, marriages and burials in Araba, Bizkaia and Gipuzkoa), `hiski` (Finnish parish registers, one parish and book at a time), `digitalarkivet` (Norway's transcribed censuses, church books and emigrant lists), `geneteka` (Polish parish and civil registers; one request every 2 minutes, as its robots.txt asks, so never in bulk) and `freeukgen` (FreeREG parish registers and FreeCEN censuses, `--site`). Every row is an index entry, a lead to the record. Each source has its own gate at its site's pace, cache rules and canary; "none" is only the site's own count or words, and any other page is a STOP. `Reader.get(..., data=b'...')` and `get_api(..., data=...)` send a POST, for a site whose search is a form or a JSON body. A page that carries Cloudflare's ordinary beacon script is no longer read as a wall; a real Cloudflare challenge still is. `gwt_reader.rows_check` makes a results page a STOP when it shows a row the reader cannot read, so a markup change never reads as fewer rows or none. A mistake in the search that the site itself answers (a HisKi book the parish does not keep, a FreeREG search with no county, type or years) exits 64 without pausing the gate. Pages: [gwt-read sources](https://geiserx.github.io/gramps-web-toolkit/sources/).

### Changed

- `gwt-rawstore migrate --remove` writes one `.gitignore` pattern per extension (`*.jpg`) in the migrated folder instead of one line per file in every subfolder.
- `gwt-check`: `dup-person-relative` and the shared-relative branch of `dup-person-fuzzy` leave out two namesakes whose Primary Birth dates cannot overlap. Before, a birth that was open (`before 1750`), a range, estimated or calculated was ignored, so a grandfather and a grandson with one name and same-named fathers came out as a duplicate. The dates are read as intervals with the slack `about`, estimated and calculated dates already get; a baptism alone, an unknown birth or an unreadable birth date never sets two people apart. `dup-person-birth` is unchanged: a shared birth or baptism year still reports the pair.

### Fixed

- `.github/scripts/check_wheel.sh` failed on macOS: it compared the venv path from `mktemp` (`/var/...`) with the module paths Python reports (`/private/var/...`). It now compares real paths, imports every source module the registry names, and runs `gwt read <source> --help` for each.
- `gwt-fetch` no longer downloads again a file that was moved to the bucket: a row in the folder's `rawstore.tsv` counts as finished.
- `gwt-fetch iiif` fetches Portale Antenati again. A pasted manifest URL was sent as its own Referer, and Antenati's firewall answers 403 to anything but `Referer: https://antenati.cultura.gov.it/`; every `dam-antenati` and `iiif-antenati` URL now gets the portal as Referer. Other archives get the Referer they got before.

## [0.3.0] - 2026-10-31

### Change lists

None. `--private-new` and `--server-backup` are off unless asked for, and `gwt-leads` output without `--archives` is byte-identical to 0.2.12.

### Added

- `gwt-read insee search --files F [F ...] --surname S [--surname S2 ...]` reads INSEE's French deaths files ("fichier des personnes décédées", data.gouv.fr) offline: no request, no gate, no cache. Each line whose surname matches any `--surname` (whole words, case and accents folded) becomes a `principal` gwt-rank candidate with a birth event (year, commune and country as written) and a death event (year, place code). The full dates, codes and act number stay as fields gwt-rank does not score. Every line is checked: a line whose columns do not line up (a date that is not eight digits, a sex that is not 1 or 2, a line too short, or one longer than two records) exits 2 with the file and line, and nothing is written. A value INSEE wrote that breaks its own rules (month 13, day 60, a name with no `*`) is kept as written and marked `"malformed"`, and each file's count is in the envelope and on stderr. A file that cannot be read or holds no line exits 1, so it never reads as "no results". Columns count characters. A line that is not valid UTF-8 is read as CP850 or Latin-1, whichever gives more accented letters (CP850 on a tie), since the years differ, and marked `"encoding": "cp850"` or `"latin-1"`.
- `gwt-apply --server-backup` asks the Gramps Web server to store a backup of the tree (`POST /api/backups/`) after the tree lock is taken and the plan has passed its checks, and before the first write. If the server does not store a restorable backup, nothing is written and the run exits 1. It only creates a backup: `gwt-apply` never restores one. It needs `--apply` and an owner or admin login. The server may answer 202 with a task; the run waits for that task, checks that the new backup is listed and restorable, and never repeats the POST. A refusal names the server's reason (403 role, 429 daily backup limit, 501 no backup directory). `--revert` does not count the backup request as a write.
- `gwt-apply --private-new` saves every object the run creates as private, so a guest login never sees a new person, family, event, place, source, citation, media object or note. Objects that already exist keep their own value. Off by default; nothing about existing change lists changes.
- `gwt-leads --archives FILE` tells each gap which archive keeps its record and whether its year is online there. The file is a TSV with `match`, `archive`, `series`, `years` and `url` columns, plus an optional `access` (`online`, `browser`, `letter`, `unknown`; empty reads `unknown`). A row matches any level of the gap's event place, whole names folded for case and accents; the deepest level wins, then the first row. `url` takes `{place}` and `{year}` only. A matched gap gets a `where` object in `--format json` and a `where:` part in the `--format queue` note; `online` is unknown for a "before" or "after" year. The file is read as plain UTF-8 tab-separated text, so a quote is an ordinary character, and a gap looks up each level of its place, so a commune-sized file stays fast. A bad file (not UTF-8, a repeated column among others) exits 2. Without the flag the output is unchanged. `examples/archives.tsv` is an invented file.
- `gwt-queue list --result R` prints only the rows closed with that result, so the searches that came back `blocked` or `denied` can be listed on their own.

### Fixed

- `gwt-rawstore put` names the file that failed. A FAIL line now gives the path and the error type (a bare `TimeoutError()` used to print an empty line), and a last line on stderr and stdout lists every file not stored, so a log of stdout alone shows it. A transient error (network, 5xx, 429, a body that changed while it was read, an object the store did not confirm) is retried, three attempts in all with the file hashed again each time; a 403 or a missing file is not.

## [0.2.12] - 2026-10-30

### Change lists

None. The summary line keeps its form; a run with skips prints one more line after it.

### Added

- `gwt-apply` `update_source` corrects a source's title. Like `update_citation`'s page, the new title needs `expect`, the title the source has now, so a source renamed since it was read is a conflict and is never overwritten; a title another source with the same author and publication info already has is a conflict too.
- `gwt-apply` tells a no-op skip (an `update_*`, `add_tag`, `remove_tag` or `set_attribute` that found the object already as it asks) from a rerun skip: a `NOOP: <n> of <m> skip(s) ...` line after the summary, and `"noop": true` with the skip line as `reason` in `--json`. A chain that wants a first dry run with no skips can accept these and still stop on a list that already ran.

## [0.2.11] - 2026-10-29

### Change lists

None.

### Added

- `gwt-read boe search`: a name in the text of the Gaceta de Madrid and the BOE (https://www.boe.es/buscar/gazeta.php, text search 1836-1959), over plain HTTP. Each hit becomes a candidate of role `mention`, never a principal, so `gwt-rank` keeps it at `weak`. The phrase is sent in quotes; own gate (one request every 6 s, never faster), 7-day cache for searches and 90-day for PDFs (`BOE_RULES`); a page that is not a results page (search form, captcha) is a STOP. `--from`/`--to` narrow the dates, `--pages` reads up to 5 pages, `--near` marks rows without hiding any. `--born` marks an act published before the birth or over 100 years after it; `--pdf-context N` reads the PDF of the first N plausible hits with `pdftotext`, from the `/gazeta/dias/` path robots.txt allows, adds the words around the whole name and, with `--parents`, compares the parents the act writes with the tree's. Every act gets a verdict (`excluded`, `consistent`, `open`).

## [0.2.10] - 2026-10-29

### Change lists

None.

### Added

- `gwt-read genae search`: name search on Genae (https://genae.org), the volunteer index of parish baptisms, marriages and burials of the Region of Murcia and nearby villages of Albacete, Alicante, Almería and Granada. It reads the baptism, groom, bride and burial blocks over plain HTTP and writes one candidates file `gwt-rank` ranks. Own gate (one request every 20 s at best), 7-day cache (`GENAE_RULES`), phonetic rows marked, a block cut at the site's page size flagged, and a page that is not the block asked for (empty frame, search form, captcha) is a STOP; a block the site says has no indexed books is zero rows.

## [0.2.9] - 2026-10-29

### Change lists

None.

### Added

- `gwt-check public OWNER GUEST`: compares a dump read with an owner login and one read with a guest login, and reports what a guest still sees: a private object, a visible object that points at a private one, a private person's name in a visible text, a possibly living person with a recent dated birth or baptism. IDs and kinds only. Exits 1 when the server shows a guest something private; possibly living people are listed but do not set the exit code. Read-only.

## [0.2.8] - 2026-10-29

### Change lists

None.

### Added

- `gwt-apply` `remove_tag` takes one tag off an object the tree already has, for example a weak mark once a document proves the fact. The tag stays in the tree; a name the tree has no tag for is a conflict.
- `gwt-apply` `move_event` moves an event reference, with its citations and notes, from one person or family to another; a move between a person and a family swaps the roles `Primary` and `Family`, and `role` sets another one. It writes the new owner first, so a stop in between leaves the event on both and a rerun finishes the move, and it keeps each person's birth and death indexes on the right events.

### Fixed

- `gwt-check check` `place-vs-description` no longer counts a place name that is a given name or surname of someone on the event, or that follows words saying where someone is from or lives («natural de», «vecino de», «domicilié à», «de la commune de», a clause opening with «de» after a comma or quote mark, not after an abbreviation dot such as «parr.»). On a residence those words still count, because there they name the event's place. On one real tree this halved the findings; none of the dropped events that were read had happened elsewhere. «Parroquia de Otropueblo», «en la casa de Otropueblo» and «murió en su domicilio de Otropueblo» still count.

## [0.2.7] - 2026-10-28

### Change lists

None.

### Added

- `gwt-apply` `add_tag` puts a tag on an object the tree already has, for example a research mark such as `Hypothesis` on a person, an event or a note.
- `gwt-check check` reports `note-marker-no-tag`: a note that says «hipótesis» or «homónimo» without the tag of that name, in a tree that has such a tag. For information only: it never sets the exit code. A mention with «descartada», «refutada» or a like word next to it in the same sentence is not reported, unless a «no» comes between them. A tree with no such tag is never blamed.
- `gwt-check check` reports `place-vs-description`: an event whose description names another place of the tree and not its own place or one enclosing it. Names are compared without accents, as whole words, and names under four letters are skipped. It is for information only (it never sets the exit code) and reports only events in scope with `--since` or `--tag`.

## [0.2.6] - 2026-10-28

### Change lists

None.

### Fixed

- `gwt-check check`: a finding key that lists several IDs (`dup-media`, `dup-citation`, `own-ancestor` and the others sorted by ID) no longer depends on the order the dump lists the objects in when two IDs have the same number (`O01` and `O001`). The ID itself breaks the tie, so `--known` and `--baseline` keep matching. `gwt-leads` orders such IDs the same way.

## [0.2.5] - 2026-10-28

### Change lists

None.

### Added

- `gwt-apply` `update_place` takes `name` in `set`: it renames a place and keeps the date and language of its name. A sibling of the same type that already has the name is a conflict, a rerun is a skip, and `--verify` reports a place renamed back as differing.

## [0.2.4] - 2026-10-28

### Change lists

None.

### Added

- `gwt-apply` `update_place` takes `enclosed_by` in `set`: it moves a place under another parent, refusing a parent that does not exist or one inside the place. A rerun is a skip, and `--verify` reports a place moved back as differing.
- `gwt-check repos --classify` sorts the sources with no repository by what they name (a repository the tree has, another institution, nothing), with the institutions grouped so one new repository can serve many sources. It only reports.
- `gwt-check check` reports `dup-media`: two media objects with the same checksum, the same file entered twice.

## [0.2.3] - 2026-10-26

### Change lists

None.

### Changed

- `gwt-check dump` and `check` read the first page of every type together, then the remaining pages, instead of one type after another; the dump holds the same objects. `check --from` does not page the tree, so it gains nothing. The per-type progress lines now appear together once the read ends. On a 260-person tree the read went from 20 s to 14 s.
- `gwt-leads` says how many of the people it held back are marked private and how many may be living, instead of one count for both.

### Fixed

- `gwt-leads --links` no longer stops with exit 2 on a links report that has a link that is itself cited (`the link itself is cited`), the first level `gwt-check links` writes.

## [0.2.2] - 2026-10-26

### Change lists

None.

### Changed

- `gwt-apply --snapshot` and `--since` accept a `gwt-check` dump as well as a snapshot, so `gwt-apply LIST --verify --snapshot POST` works on the `--save-dump` of `gwt-check check --from PRE`. Before, a dump was refused with "is not a gwt-apply snapshot".

### Fixed

- apply: a timeout or busy answer in the whole-tree list reads before the first op is retried like an op's read (`--retries`, `--retry-wait`): the duplicate check's, and on an `--apply --snapshot` the check of what changed since the snapshot. Before, one slow read ended the run with exit 1 before any op ran.
- apply: a timeout on the run's first login is retried the same way; only a login inside an op was retried before.
- apply: `--retries` below 1 is refused with exit 2. With 0, a run took no lock, ran no op and reported every op done.

## [0.2.1] - 2026-10-26

### Change lists

None.

### Added

- `gwt-check links`: a read-only report of which parent links have a source, on the link itself or in a record whose text names both parents. It never sets the exit code.
- `gwt-check cites`: events whose citation's page names another kind of act (a marriage act under a birth) or a marginal mention in another act; a report that never fails.
- `gwt-check act`: sets one transcribed act beside a dump and says, field by field, whether the tree's event agrees on date, place, parents and citation reference; `--person` names the subject. A report that always exits 0.
- `gwt-leads --links FILE`: an opt-in `unsupported-link` kind that turns birth links no cited record supports, read from `gwt-check links --json`, into verify tasks. A report from another tree or an older dump stops with exit 2.

### Changed

- `gwt-check fill-places` no longer proposes a place that only a citation of another kind of act or a marginal mention names; the event appears under `held_back` instead, so an `--ops` file has fewer ops than before.

## [0.2.0] - 2026-10-26

The first release: everything since the first public commit.

### Change lists

Lists written for the first public commit of `gwt-apply` behave differently in these ways:

- `allow_namesake` needs `namesake_reason` and `namesake_of`; a namesake without them is refused.
- Two ops in one list that make the same change are refused, and a pre-flight read reports every likely duplicate person before the first write.
- `add_transcription` is refused without `margin_reading` (what the margins say, or `none` once looked).
- `--apply` holds a lock in the tree; a second `--apply` on the same tree stops before writing and names the holder.
- A list planned on a snapshot is refused when the tree moved since the snapshot.
- Every object a run creates carries the run's tag. An empty run tag is refused, and a tag the server reports as created but does not keep stops the op.
- A Gramps ID with a suffix (`I0042-b`) is accepted in every op; a bare handle is still refused.
- A person with one name and no surname is accepted.
- `namesake_of` by `key:` resolves people an earlier list created.
- A value of the wrong kind, a citation `confidence` outside 0-4, or a full date that is not a real calendar day (`1890-02-31`) is refused before the first write.
- A write whose answer was lost (timeout, dropped connection, 5xx) but which landed reports `done` instead of `skip`.
- `gwt-import-excel` stops with exit 2 on an unknown mapping field instead of dropping that column.
- An `add_family` with both parents whose couple looks like a tree family's couple, or another `add_family` of the list, is flagged before the first write even when each parent carries `allow_namesake`; `allow_new_couple` with `new_couple_reason` and `new_couple_of` clears it.
- New op `unlink_child` takes a child out of a family; a list that used it was refused as an unknown op before. `--revert` now makes a note the run deleted again instead of sending it to the backup.

### Added

- `gwt`, one command for every Python tool (`gwt <tool> ...`), installed with one `pip install gramps-web-toolkit`; each `gwt-<tool>` command stays.
- `gwt-apply --verify` proves a list landed: a dry run that exits 1 when any op would write, conflicts or errs, and names each missing object and each field that differs; a Gramps ID merged away is read on its winner. `--json FILE` writes one result per op. A dry-run op retried after a server error no longer reads its own first try's plan as already in the tree.
- `gwt-apply`: offline planning on a snapshot (`--save-snapshot`, `--since`), merges of people, families and events through Gramps' own merge, DNA matches as associations, `attach_existing`, `dedupe_list`, `update_place`, repositories, `update_note`, `update_citation`, `update_family`, `update_child_ref`, `detach`, `unlink_child`, and `--revert` to undo one run from its log.
- `gwt-check`: read-only whole-tree checks, `--baseline`, `--ignore-check`, accepted findings with a reason, disconnected family components, contradictory dates, living-people privacy checks, missing event places found in their citations, citations entered twice, and offline checks of saved snapshots.
- `gwt-ledger` (shared search ledger, one file per lane), `gwt-gate` (one request pace per machine), `gwt-queue` (search tasks for parallel lanes), `gwt-leads` (tree gaps as queue tasks), `gwt-rank` (orders FamilySearch results), `gwt-import-excel` (workbooks to change lists), `gwt-rawstore` (originals in S3) and `gwt-mh` (MyHeritage through a signed-in browser).
- Both Gramps Web clients send a toolkit User-Agent and log in with a sync token (`GWT_TOKEN`).
- A documentation site at https://geiserx.github.io/gramps-web-toolkit/.
- Tagged releases publish to PyPI, and `gwt --version` in a clone prints a version read from git.
- `gwt-read familysearch`: FamilySearch record search and records with your own session token, through the cache and a slow per-account gate (one request every 30 s at best), stopping on a 403, 429, captcha, sign-in page or empty frame; it writes the same envelope and candidates files as `gwt-mh`, whose shared parts now live in `read/gwt_reader.py`.
- `gwt-read pares`: search and descriptions from PARES, the Spanish state archives' catalogue, on the same reader shape, cache (`PARES_RULES`: searches 7 days, descriptions 90 days) and STOP rules, with its own gate (one request every 15 s at best); a page without the record text it asked for (an empty frame, the site's error page) is a STOP.

### Changed

- `gwt-fetch` searches every Europeana provider by default.
- `poller` is now `spanish-poller`.
- `gwt-apply` runs about 30% faster, writes a person's associations once, and checks an apply on an updated snapshot instead of the server.
- `gwt-check` after a write refreshes a saved tree file instead of reading the whole tree again.
- `gwt-apply` logs a real run under `$XDG_STATE_HOME/gwt-apply/<tree>/` instead of the working directory, and a dry run or `--save-snapshot` keeps no log unless `--log` is given. Each log opens with a `start` line (arguments, change list hash, tree) and closes with an `end` line (counts, exit code), records refusals, marks dry-run writes `planned`, and names the Gramps ID of each object created.

### Fixed

- `gwt-apply`: a missing or unreadable change list is one line and exit 2 instead of a traceback, and a run whose login fails still prints its run id.
- `gwt-check`: timeouts are retried, a pedigree-collapsed Ahnentafel walk is bounded and a truncated walk fails, info findings no longer hold a read open, writes during a check no longer abort it, and namesakes with differently named parents are no longer fuzzy duplicates.
- `gwt-ledger`: a shared catalogue prefix no longer hides a different search, an unreadable ledger exits 2, and non-Latin and blocked queries are found again.
- `gwt-gate`: a dead session or a permission refusal is no longer reported as a rate limit.
- `gwt-leads`, `gwt-rank`, `gwt-import-excel` and `gwt-queue`: fixes to living-person detection, surname-first rows and lease handling.
