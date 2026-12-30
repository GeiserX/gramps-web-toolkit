# Changelog

Every release of gramps-web-toolkit, newest first. The format follows https://keepachangelog.com/en/1.1.0/ and the versions follow https://semver.org/. A release is a `v*` tag; PyPI gets the package from it.

Every release has a **Change lists** heading. It names each change that makes a change list that worked before behave differently: an op that is now refused, a field that is now required, a different skip or duplicate rule, a different default. Read it before applying an old list with a new version. "None" is a valid entry; a missing heading is not, and the release workflow stops on it.

## [Unreleased]

### Fixed

- `gwt-book-queue` and `gwt-books` read the column names a reading lane already writes: `persona_o_pareja`, `esposo` and `esposa` name the person of a prepared list; `volumen`, `parroquia`, `desde` and `hasta` are the books sheet's `book`, `place`, `first_year` and `last_year`; and a log kept with `libro`, `vista`, `anio` and `notas` is read as a log of views. A table of acts given where a log of views belongs is named as such, with the command that writes the log, instead of a column count, and a prepared row with no ark says which column to add. A name column wins over a spouse column in the same file, and two spouse columns with no name column are refused instead of one of them being picked.
- An interrupted `gwt-apply --until-done` no longer replays an edit whose record a later op of the same list merged away or deleted and that removal landed: the edit skips, naming the removal, instead of reporting the record as missing and stopping the run.
- `gwt-fetch refetch` no longer waits twice between two requests: `--wait` spaces the requests from the command's own loop and the client it uses is built without a delay, so a run with `--wait 5` waited 10 seconds. A body that is neither text nor an image a reader could use now counts as a refusal, so it is never written over a view; before, it was taken for a view.
- A `merge_family` op whose two families Gramps already joined on its own (the survivor carries the loser's ID as `Merged Gramps ID`) now skips, naming that the server combined them, instead of reporting the loser as missing. Gramps merges two people the same way and that case is not covered yet: a person merged by hand there is still reported as missing, and the same rule has to be ported to the person ops.
- `gwt-books` now follows the direction a book was read in and stops overwriting what a log already recorded. `read-so-far` in a book read downwards names the lowest image read as the last one and opens the image below it, says the reading reached the end of the book instead of naming an image 0, and takes `--total` for a size not recorded. `letter` looks for a missing letter from the earlier letter's image down to the later one in a downward index, names the book's own ends when a neighbouring letter is unknown, and both `letter` and `total` name a block or a size recorded a second time at another image or number, saying that one of the two readings is wrong; `add` names a second, different date for an image the log already holds. `merge` carries what each log keeps beside it (direction, size, years declared missing, what is sought) into the merged log; before, merging two logs from different folders turned a book read downwards into one read upwards, forgot how big it was and dropped the missing years. It names two logs that disagree on a book and keeps the first one read, reads the output log's own notes first like one more log of the merge, and writes the sidecars from scratch: merging twice into the same log neither repeats a note nor changes a criterion the output already had without saying so, and what the output says about a book the merge does not touch is kept. Inside one log the note that holds is the last one written, so a correction made in the output survives a later merge.
- `gwt-report missing-acts` lists a person once, at the lowest pedigree slot, when the same person fills two slots (pedigree collapse). Before, the counts (`ancestors_listed`, `people_missing_acts`, `by_priority`) counted slots, not people.
- `gwt-check` reads a doubled s in a name as one letter, so "Lasa" and "Lassa" count as the same name in the duplicate checks that compare names. "ll" and "rr" stay distinct. This can add duplicate hints for names that differ only by a doubled s.
- The sibling rule of `estimated-years` and `estimated-batch` counts each sibling once (the earliest of the birth, baptism or christening year), so a sibling with both no longer weighs double in the median.
- `gwt-read genae` refuses every command before any request. Genae's robots.txt disallows `/buscar` and `/registro` to robots, so the toolkit does not read the site: a lane reads Genae in its own browser and enters the row with `gwt-acts check`. The refusal names the reason, writes nothing, caches nothing and never touches the shared gate. Before, a search could reach the site, and a `/buscar` page that had moved behind a script was read as a soft block that paused every lane on that gate for 20 minutes.


### Added

- `gwt-fetch enhance --mode showthrough` reads the other face of a sheet as a hint: ink on the back comes through as a faint mirror image, so the view is mirrored (which puts that writing the right way round) and the paper's tone is divided out. The copy is never an act read: the page's own writing is mirrored with it and a stroke that came through is thinner and greyer than the hand that wrote it. Dry run unless `--apply`. Its keep rule is its own, because contrast cannot see what it does: the copy is kept when the page's faint band (ink between 4 and 60 grey levels below the paper) deepens by at least 8 grey levels, measured on the page at the size it was saved in, since a downscaled copy loses exactly the faint strokes the mode exists for; a page with no faint ink is left alone.
- `gwt-fetch enhance --mode stroke` is for a hand that is running out: a pixel whose neighbours run with it in a line has its distance to the paper doubled, while grain, which has no neighbours, and ink that already reads dark are left exactly as they are (only ink between 4 and 60 grey levels below the paper is touched). Judged on the middle grey of the page's faint ink, because contrast cannot see it: kept when that drops by at least 4 levels.
- `gwt-mcp` serves the toolkit as a Model Context Protocol server: a fixed list of tools (`quality`, `enhance`, `straighten`), typed arguments, every path confined to a `--root`, and the two image commands refusing to write unless the server was started with `--allow-write`. Nothing in the list writes to the family tree, and no argument of the caller's choosing ever reaches a command as a shell word.
- `gwt-fetch enhance --mode despeckle` takes the grain and the specks of a microfilm out without eating a stroke one pixel wide: a pixel of ink with fewer than two ink neighbours is grain unless it touches the rest of a stroke, which is how a stroke ends, and the paper left behind is the page's own level, not white. It is judged on its own measure, the share of the ink that is grain (kept when at least `0.02` of the ink was grain and at most half of it is left), because a speck does not move a percentile and the contrast would say nothing about it. Every row of `enhance` now carries the `measure` it was judged on. Dry run unless `--apply`.
- `gwt-fetch enhance --preset FILE [--preset-name NAME]` repeats the numbers a series reads well with instead of editing the tool: a JSON file of named presets sets `blur` (the radius a page is divided by or cut against), `k` (how far below the local mean a pixel counts as ink), and `margin` and `readable` (the two numbers of the keep rule). A file holding one preset needs no name and one holding several refuses to guess; a parameter a preset cannot set, or a number outside its range, is refused by name before a single page is measured.
- `gwt-fetch enhance --mode showthrough` reads the other face of a sheet as a hint: ink on the back comes through as a faint mirror image, so the view is mirrored (which puts that writing the right way round) and the paper's tone is divided out. The copy is never an act read: the page's own writing is mirrored with it and a stroke that came through is thinner and greyer than the hand that wrote it. Dry run unless `--apply`, and the keep rule of the other modes applies.
- `gwt-fetch enhance --mode debleed` takes the other face away: ink on the back of a sheet shows through as a layer only a few grey levels below the paper, so everything within 25 grey levels of the page's own paper is flattened to that paper and the rest is left as it is. It is the counterpart of `showthrough`, which reads the other face instead of removing it. A faint act, darker than the bleed, survives the cut. Because the page may already be readable, it is judged on what it takes away: kept when at least `0.005` of the page was bleed and at most half of that is left.
- `gwt-fetch quality --regions` measures each quarter of a page and names the one a reader should fetch again: a page is rarely soft all over, and the number for the whole view hides the corner where the lens or a fold stood up. The `regions` column carries the four numbers in the order `top-left/top-right/bottom-left/bottom-right`, `worst` names the quarter below `0.6` of the page's own median, and the summary counts the views with a weak quarter. The default table is unchanged.
- `gwt-fetch quality` tells `faint` from `illegible`: the ink contrast is measured on each quarter of the page, and a view whose ink is low in the whole page but still stands out in one quarter is `faint`, while a view where no quarter reaches the contrast threshold is `illegible` and has to be fetched again. The summary counts both. A lane that filters on `faint` keeps matching nothing new; a view that used to read `faint` and has no readable quarter now reads `illegible`.
- `gwt-fetch pxline` says how big the writing on a saved page is: the lines the page has, the distance between them, the height of a line and a `reads`/`tight` verdict against `--min-x` (default 15), in the pixels the file was saved in. It reuses `line_pitch` and `_ink_rows` from `quality` for the pitch and the rows of ink, and computes its own Otsu bands for where the lines are, and adds the number that decides whether a page can be read at all.
- `gwt-fetch enhance` brings faded ink back with three clean-ups (`normalise`, `stretch`, `threshold`) and keeps one only when the page was not readable to begin with and the paper-to-ink distance gains at least 0.05, so `threshold` cannot turn a faint page into a black rectangle: a clean-up that measures worse is not written. The measure is taken on a copy no larger than the 900 px `quality` reads, so the numbers compare, and the copy written keeps every pixel of the page: a 2000x1400 scan gives a 2000x1400 copy. Nothing is overwritten; dry run unless `--apply`.
- `gwt-fetch straighten` turns a saved page level with the skew `quality` measures, cuts the black frame a flatbed leaves around the page (a frame row has to be dark all the way across, so a line of text is not mistaken for one), and finds the fold of a double page as the brightest, emptiest column near the middle, writing `<stem>_left.png` and `<stem>_right.png` beside the copy. Nothing is overwritten: `--out` pointing at the folder itself is refused and so is any name that already exists; dry run unless `--apply`.
- `gwt-fetch refetch` asks again for the views a source refused: it reads the folder's `manifest.tsv`, asks each refused file's own URL again, and replaces the file only when a plausible view arrives, because a refusal is never written over a view and nothing is recorded as empty. Dry run unless `--apply`, stops at `--max`, and waits `--wait` seconds between requests to the same host.
- `gwt-fetch mosaic --detect-overlap` uses the overlap two neighbouring tiles really share instead of the one `image.xml` declares, and says when they differ; `--blend` cross-fades the overlap strip so a seam that shows as a line goes away (it changes those pixels, so it is off by default and the paste stays pixel for pixel); `--tiles-budget` raises the 400-tile cap of one region, to at most 1200, and the refusal names the flag: the cap stays at 400 unless a run asks for more.
- `gwt-fetch quality` measures a downloaded folder before anyone reads it: sharpness (variance of the Laplacian), ink contrast taken from the page's own percentiles, and the skew that makes the rows of ink line up, one row per view, with `soft`/`faint` flags and an `unreadable` flag for a file that is not an image at all. Softness is judged against a threshold and against the folder's own median, so a register scanned soft as a whole does not mark every view. Offline; needs Pillow.
- `gwt-update --check --fetch` answers the freshness question across machines: it fetches `origin <branch>` and compares the checkout with it, so a lane does not depend on a stamp file written in another box's state dir. It writes nothing, and a failed fetch falls back to the stamp and says so.
- `gwt-update` puts the toolkit a lane runs on the current main in one command: it fetches `origin main`, fast-forwards only, refuses a checkout with uncommitted changes or with commits a fast-forward would lose, treats no network (including a fetch that hangs until its timeout) as offline with exit 0, and prints the version in the form the other tools report (`0+checkout+g<sha>`). `--stamp` writes the commit it landed on to `$XDG_STATE_HOME/gwt/main.sha` and `--check` compares a checkout with that stamp without fetching, saying whether it is the stamped main, behind it, ahead of it, or holds a stamp it does not know. `--json` for a lane that parses it.
- `gwt-mailcheck check|row --topic T [--ref R]` also stops a mail to an archive you already wrote to about the same topic or reference, even when the subject or the address changed. The same address blocks; another address of the same organisation domain only warns on the topic (kind `topic?`, one domain may group several archives) while the same reference still blocks; a subdomain is another domain and free mail domains never count. `row` adds tema and referencia columns. Only metadata is compared. Offline.
- `gwt-dispensas --rows acts.tsv` finds the dispensations and kinship impediments written in a sheet of transcribed acts (consanguinity, affinity, dispensation, impediment) with their degrees ("tercero con cuarto", "2o", "2º") and a snippet, to point at a shared ancestor. Offline.
- `gwt-book-gaps --books books.tsv` lists, for each place and kind of register, the years that no book covers (for example baptisms 1796-1802 missing), and `--map` draws the coverage by decade. Offline; it reads only the books sheet.
- `gwt-report estimated-years` and `estimated-batch` gain the `padrino` rules: a person standing as godparent (Padrino or Madrina) at a dated baptism was born at least 15 years before it (a birth bound) and was alive that day (a death bound). The ranges of the `child-25` and `parents-30` estimates now span the 15 to 45 years of a generation.
- `gwt-lease`: a local pool of browser turns so several lanes share one browser politely: at most five seats of ten minutes, granted by priority (direct, blocked, collateral, sweep); a waiting higher priority marks the lowest seat to yield on its next `check`, sweep work never marks anyone, and a `pause` lock refuses every request until a set time passes for when a site warns. State is one JSON file under a flock; it fetches nothing.
- `gwt-sheet check SHEET` checks a marriage transcription sheet (image, act, date, groom, bride, parents, deceased marks, dispensation, notes, confidence) before it is used: missing cells, dates with no year, bad confidence values, the same act twice, the same couple and year twice, and act numbers that go back on a later image. Offline; it reads the file only. For the check against the tree use `gwt-acts check --dump`.
- `gwt-report naming-pattern DUMP --root ID` checks the first-son and first-daughter naming custom for the couples of deceased direct ancestors: for each of the four grandparent slots it says match, miss, or the given name to search when the grandparent is not in the tree. A hint for where to look, not evidence. Offline and read-only.
- `gwt-grandparents --rows acts.tsv` reads baptism rows that name the grandparents and lists each grandparent couple once, with the grandchildren that name it and a window of years in which to look for its marriage (before the earliest grandchild baptism minus 15 years, 45 years wide by default). `gwt-sponsors` rows also accept the four grandparent columns. Offline.
- `gwt-sweep` walks a whole register image by image in small batches: it keeps a local checkpoint, gives the next batch, and a `pause` lock refuses every batch until a set time passes (for when a site warns); a shorter pause never shortens a longer one. Offline: it fetches nothing.
- `gwt-book-queue` joins the missing acts of `gwt report missing-acts` with your indexed books and says, for each person, which book covers the hinted year and which image to open next. Offline; it reads local files and fetches nothing.
- `gwt-report missing-acts DUMP --root ID [--include-private-deceased]` lists, for each deceased direct ancestor, the birth, death and marriage acts still without a citation, with the unproven parent links first and a year and place hint; ids only, no names. Offline and read-only.
- `gwt-report changes OLD NEW` prints what changed between two dumps: counts per kind of object, the ids of new deceased people and of removed deceased people, and the Birth or Death years that moved for deceased people. Offline, read-only, no names, living people only counted.
- `gwt-report estimated-batch DUMP [--min-confidence low|medium|high] [--csv-dir DIR]` lists an estimated birth year, range, rule, confidence and supporting event ids for every deceased person with no dated Birth, in the whole tree. `--csv-dir` writes batches of at most 40 rows (cited Death up to 1920, no conflicts) for a writer to apply as marked estimates. Offline and read-only.
- `gwt-report daily --queue` prints the due tasks under "pendientes ahora" (Spanish) instead of "por vencer", which read as tasks about to fall due; they are the open tasks due now.
- `gwt-report daily` also takes `--queue`: the day report gains the queue state (a count by status and the open tasks due now, highest priority first, at most five in the text; the JSON lists them all), so the evening message covers the day's work and what comes next in one command. A quiet day with a nonempty queue still reports and exits 0.
- `gwt-warn check` also reads death years: `death-before-birth` (error), `born-after-parent-death` (error: after the mother died, or more than a year after the father) and `life-too-long` (warning over `--max-age`, 105). Every rule that compares years now reads the Gramps date modifier (before, after, about, range, span): "after 1778" is only a lower bound, "before 1778" only an upper bound, and a finding built on an about, range or span date is a warning, not an error. Rules taken from comparing it with gedcom_tools; each line is a lead for the researcher, never a change to the tree.
- `gwt-ad37`: the way the Indre-et-Loire archives viewer is built (register page, image list, full image, no cropping, no name index before 1792) and an offline helper that writes the addresses and the two page boxes of a double page. One request at a time; it never fetches.
- `gwt-fulltext`: the method for the FamilySearch full-text search (film number, phrase, TRANSCRIPT of an image) and an offline helper: `url` builds the search addresses with spelling variants, `scan` lists where names appear in a saved transcript and marks near spellings as readings to check on the image. It never fetches and carries no session.
- A method page for the alphabetical table of the Tours Sainte-Croix registers, 1701-1782: its three sections, how to find a surname by halving, why the table gives no year, and year anchors for the main register. Documentation only.
- `gwt-sosa check` validates Sosa numbering on a `gwt-check` dump: the computed rule (father 2n, mother 2n+1, even men, odd women, generation floor(log2 n)) and, with `--sosa FILE.csv` or `--sosa-attribute NAME`, wrong, missing, duplicated or sex-incoherent assigned numbers. A repeated ancestor is a collapse, never an error. Writes nothing; exit 1 on errors.
- `gwt-mailcheck due` takes `--group` (the follow-ups under each recipient, with a count), `--all` (every follow-up with no reply, due or not) and `--ics` (an iCalendar file with one all-day event per follow-up, to import into a calendar; the toolkit still never opens a calendar or a mailbox).
- `gwt-mailcheck render` now treats a field written with a capital, such as `{Persona}`, as a field (names may use letters, digits and `_`, and `{Persona}` and `{persona}` are two fields). Before, a capitalised field was left in the letter as text.
- A test now checks that `gwt-collapse` and the pedigree reports (`pedigree-completeness`, `evidence-fan`) give the same Sosa numbers and generations on invented trees, collapse included.
- `gwt-warn check` lists the incoherences of a `gwt-check` dump: cycles, a child born before a parent, a parent too young or too old at a birth (limits adjustable) and probable duplicates (same name, birth years within a few years, not parent and child). Writes nothing; exit 1 on errors.
- `gwt-couple couple` and `gwt-couple couples` give the kinship between two people or between the spouses of every family in a `gwt-check` dump: closest relation (siblings, half siblings, cousin degree and generations removed, half cousins, Spanish by default or English with `--lang en`), lowest common ancestors and the exact inbreeding coefficient of a child. Writes nothing.
- `gwt-collapse ancestors` lists the ancestors who appear more than once in a person's ancestry (pedigree collapse) with every Sosa number and generation, as text or CSV, from a `gwt-check dump` file. A repeat is marked as a collapse, not an error; a span warning flags the same ancestor in far-apart generations. It writes nothing.
- `kinship` is in the editable-install folders, so `gwt-collapse` runs from a source checkout installed with `pip install -e`, not only from the wheel.
- `gwt-mailcheck render` fills a letter template (two generic ones in `ledger/mail-templates/`: parish baptism, civil-registry certificate) and refuses unfilled, empty or unknown fields, so a half-written letter never goes out.
- `gwt-mailcheck replies` crosses the sent-mail sheet with an inbox export and lists the sent mail that already has an answer (same thread, or the recipient writing back on the same subject), so its follow-up can be closed.
- `gwt-mailcheck row` runs the pre-send check and prints the sent-mail sheet row to add afterwards, with the follow-up date 10 days later (`--days` to change it); it prints nothing and exits 1 when the same mail was already sent.
- `gwt-mailcheck check` tells you before an email to an archive goes out whether the same mail (recipient and subject) was already sent, from exported sent mail or a sent-mail sheet; `gwt-mailcheck due` lists the follow-ups that have come due and have no reply. Offline; the mailbox is never opened.
- `gwt-geneanet` reads saved Geneanet archival-index pages (Cercles marriage records in English and French; birth, baptism, death and burial records in French) into structured records, compares them with a tree dump (`confirms`, `possible`, `conflict`, `new`), queues people with no parents by a closed surname and place list, and exports CSV rows. Offline and read-only. A person stored under another spelling of the surname is found through the parents (`possible`, never `new`), and a `gwt-apply` snapshot file reads as a dump.

### Change lists

- `gwt-apply --private-new` applied again creates a long-dead person public instead of private: a list that already ran is unaffected, but the same list on a fresh tree leaves those people visible to a guest login.
- `gwt-read genae search` and its flags now exit 1 with a refusal message instead of searching: any script that called it gets a refusal, not rows. The search flow and its command-level tests are gone; the parser keeps its unit tests.
### Changed

- `gwt-apply --private-new` no longer leaves a person the run creates private when that person is long dead. The person is saved public, like their same-era equivalents, when the death date puts them outside the cutoff `gwt-check` uses for a possibly living person; someone with no death date, or inside the cutoff, is still created private. A private direct was a direct no guest login and no shared view ever read.
- `gwt-act` refuses a transcript that does not name the native crop the identity lines were read on (`zoom`, for example `4x`). A transcription on its own never certifies an act: an automatic reading called a page "viudo" that the margin denies, and only the native crop settles it.

- The docs build pins `zensical==0.1.8`, the release our pages are written for; ported from upstream #385.
- `gwt-books add --reader NAME` records who read a view, and `gwt-books relevo --all [--reader NAME]` prints one handover page per book in the log, with a summary table first (last view, last date, next image to open, how many notes say what is sought): what a reader taking over a lane needs, where each book stands. A log written before this version still reads; its views carry no reader. Offline.
- `gwt-act` requires a `cotejo` object: the portals where the entry was looked for and, when it names more than one, whether they hold one original (`si`) or different acts (`no`). Two portals with the same entry are one original, so an act is not certified before someone has looked for it in the other portals.

- `gwt-acts check` rejects a `verificado-zoom` card with no `portales`: a certified act names the portals where the entry was looked for, and a card that names more than one has to say `original=si` (one original) or `original=no` (different acts), because two portals with the same entry are one original. A card that is not certified needs neither. Same rule as `gwt-act`, so a change list written by hand cannot skip the cotejo without its card failing first.
- `gwt-book-queue --portadas STATE` gives each book the parish and the years its title page says in the `gwt-sweep` state instead of the sheet's, and names a sheet span the page contradicts (the page wins); `--exigir-portada` leaves out the books with no title page recorded and prints the command that records one, and a title page recorded but incomplete is counted on its own, naming the field it lacks. A `--portadas` file that cannot be read or is not JSON exits 2 naming it. Before, the queue took the catalogue label's years for the book. Offline.

### Change lists

- `gwt-act` now requires `cotejo` in the fields JSON: `{"portales": ["..."], "original": "si"|"no"|"unico"}`. A fields JSON written before this version is refused with exit 2 until the portals are named; a `cotejo` that names two portals without saying `si` or `no` is refused too. The change list itself is unchanged: `cotejo` gates the build and is not written to the tree.

- `gwt-act` now requires `zoom` whenever the act carries a `transcript`. A fields JSON written before this version, without `zoom`, is refused with exit 2 until the crop is named or the transcript dropped. The change list is unchanged: `zoom` gates the build and is not written to the tree.

### CI

- Pull requests run only the mutants for the files they change, within 20 minutes; the full mutant list runs nightly on `main`. `run_tests.py --mutants` gains `--changed-files` and `--budget`.

### Reviewed fork integration (2026-11-20)

- #176 (`ef045c3f`) integrated same-act review candidates, offline scoped-search
  assessment and rendered-record verification guidance, preserving fork safeguards.
- The report-order regression excludes execution timing only, not findings or order.
- #175, #126, #127 and #128 were closed as superseded on 2026-11-22. This is not a
  new release or a tree-data change. #149, #138 and #137 remain held and unmerged.

### Integration contract

- Integrates upstream through `5bb6c89` while retaining fork privacy, conservative place/source merges, image-reading coverage and atomic same-UID ledger storage. Uncontrolled negative search rows become `unproven`; absent removals need explicit `expect` or verified landed-run evidence. Unreadable PARES queries remain distinct from gate denials.

### Fork additions retained
- `gwt-ledger assess`: offline scoped-result advice separating blocked access, incomplete coverage and controlled index/OCR negatives; source and identity checklist.

### Added
- `gwt-check component-evidence` lists the citations, notes and media that two of the family groups `unconnected` reports both hold: a documentary bridge the tree already has between groups it does not link. One line per set of groups, main group first; `--json` and `--limit` as in the other reports. It never sets the exit code.
- `gwt-check` adds information-only same-act person candidates with exact event/citation evidence, conservative spelling compatibility and parent/partner exclusions.
- Offline queue audit, static install doctor with explicit UNKNOWN results, and Retry-After proposals that never alter live gate state.

### Fixed

- Selective ports of GeiserX queue #253 (`269674e`) and #262 (`3b971b6`): refuse JSONL float/bool priorities, preserve queue TSV bytes on exit 2, and leave caller stdin open. Existing fork audit, seed privacy, lease/token and blocked/denied behavior is unchanged. Original upstream priority fix credits OpenDeernet; refusal/stdin fix credits Sergio Fernández. Existing GPL-3.0 licence is unchanged. This is not a full upstream synchronization.

- Vital-pointer checks accept primary Gramps fallback event types when no exact primary Birth/Death exists, without changing tree data or treating fallback dates as exact vital dates. Invalid indices, missing targets, wrong roles and wrong-side events remain findings.


- `gwt-report kin` names offline relationships and `gwt-report digest` lists new objects since the previous family update. Includes wheel packaging, command dispatcher, synthetic fixtures and mutation tests; does not write to Gramps.

- Conservative `merge_place` and `delete_place` operations with explicit reasons, hierarchy/type/fact guards, backlink checks, dry-run planning and place-merge snapshot invalidation. Recovery requires a verified backup.

- Read-only FamilySearch viewer method notes distinguish observed film/image metadata from access and evidence. Undocumented endpoints may change; same-tab session, sequential low-rate access, stop-on-challenge and image rights remain explicit. No live identifiers or downloader code.
- Archive-request drafting guide: keep sourced date/spelling variants, flag impossible book ranges, continue existing institutional threads, request whole household sheets and order direct-line records before optional searches. Synthetic examples only; no send or access authority.

- `gwt-fetch index-locate`: offline exact book/folio/face-or-page to image crosswalk, with separate provenance and explicit viewer index base. No inferred offset, image access, reading or identity claim.

- `gwt-fetch leads extract` reads local French transcriptions as collateral clues with literal evidence, optional subject/declared-parent exclusion and mention counts. `leads match` marks only possible surname matches against a local catalogue with explicit variants. Offline, with formula-safe TSV or JSON; never creates people or relationships. A clause with negation, uncertainty or alternatives (`ne fut pas parrain`, `parrain probable`, `X ou Y`) is reported as `other`/`low` with the whole clause as literal, never as an affirmed role; the word list is fixed and conservative.
- `gwt-ledger mark|query`: offline shared image-reading index in the existing TSV, preserving reader/date/result/reference rows, reporting unread ranges and independent double readings, with an explicitly unknown tail unless `--total` is supplied. Search and reading writers share a canonical sidecar lock and atomic replacement, preserving and verifying owner, group, permissions and ACL/extended attributes or refusing without replacement. Unknown schemas, file symlinks and hardlinked ledgers are refused. Stop and upgrade all writers together before resuming; mixed old/new writers remain unsafe. Same-UID writers only, never multi-UID group/ACL writes.
- `gwt-fetch notarial-plan`: offline candidate research chains for a locality and inclusive year period from user-supplied public catalogue JSON. Preserves office identities and references, reports catalogue gaps, overlaps and unknown dates, and never infers a found contract or kinship. Offline fetch commands bypass the network client.
- `gwt-surname-clusters`: offline suggestions from human-maintained cluster IDs and aliases, preserving spelling and provenance. Shared folded aliases are ambiguous and require human review; no identity proof, automatic clustering or merges. Uses existing names folding; variants integration is deferred.
- `gwt-check` `date-modifier-note`: read-only contradictions between explicit before/after bounds at the same boundary in event dates and event/citation notes. All conflicting origins remain visible; negated or ambiguous prose is skipped. No exact date, correction or write is inferred.
- `gwt-check act-media`: for the persons (and events) you name in a local dump or snapshot, reports apart the media references found (event, event citation, person, person citation and source kept as separate levels; only the first two are candidates, all unverified), the Transcript notes available, and a proposed file name `person_event_date_cote-or-ark_vue` with unknown parts left unknown. Read only: it never renames, uploads or writes, and never fails for a gap.
- `gwt-check` `homonym-birth-gap` (for information only): same-name people whose possible Primary Birth dates are more than ten years apart are flagged for review and withheld from same-name duplicate hints. Shared date intervals preserve uncertainty; unknown births and baptism alone cannot prove the gap. The strict threshold uses civil anniversaries (conservatively March 1 for February 29), not elapsed-day averages. Output is bounded to one row per normalized-name group, with an exact scoped pair count and deterministic witness for larger groups; two-person pair keys are preserved. Every incompatible pair retains the duplicate-hint guard. Homonym interval, civil-anniversary, pair accounting and summary logic lives in small helpers outside `run_checks`, with unchanged findings and scope. No automatic merge.

- `gwt-fetch touraine catalogue "<place>"`: TSV by year and cote with row-level search and ARK provenance, preserving conflicts. Completeness is UNKNOWN and all gap claims are withheld: the repository has no captured positive terminal layout and site-owned no-results marker contract. Empty tables cannot certify completion. Rows, provenance and incomplete reasons remain available; explicit row-place checks remain required. Uses Touraine's pacing, no redirects and no retries; tested with invented mocked pages only.
- `gwt-fetch variants --surname` suggests sorted, unique surname spellings offline, preserving the original. Optional local JSON mappings and bounded, opt-in single-edit rules add suggestions; `--regex` escapes literal spellings for case-insensitive matching on accent-folded text. Suggestions are never identity or merge evidence; no catalogue or ledger integration.
- `gwt-apply` `merge_source`: merges two sources that are one register entered twice, with Gramps' own merge. The dry run names every citation that moves; a loser whose title, author, publication info or abbreviation differs is a conflict, so no text is lost. It answers `dup-source-ark` findings.
- `gwt-fetch touraine search --table`: lists the registers of a place in the site's table mode sorted by cote, with the ark and the cote in the same row (20, 40 or 80 rows a page).
- `gwt-fetch boe search` and `boe fetch` search and download the BOE from 1960 onwards, which `gazeta` does not cover. `gazeta fetch` also reads the PDF link of modern documents. A date with non-ASCII digits or a blank `--text`/`--title` is refused with exit 2, and the form's error box exits 2 instead of printing 0 results.
- `gwt-fetch names` looks a person up in the Gaceta and the BOE under every spelling and both name orders, saves each item and prints the words around the match. Bad arguments (person, dates, limit, spelling) exit 2 before any request; for people confirmed dead.
- `gwt-check` `date-false-precision` (for information only): an event date that is `about` and `estimated` together, or `estimated` with a day.
- `gwt-check` `dup-source-ark` (for information only): two sources that name the same archive ark, so a register entered twice is found before a third copy is made.
- `gwt-fetch coverage`: offline report of which views of a register a sweep read and which it missed, with a warning for a sweep of alternate views (a double-page viewer read at every second view reads half of the register). Exit 1 when views are missing.
- `gwt-acts check`: checks act cards offline (source, literal filiation, zoom mark, Republican date by calculation, "bef" for an issue date) and, with a tree dump, says whether the person is already in the tree, with spelling notes and conflicts reported, never replaced.
- `gwt-acts` accepts `type = matricule` cards (class and register number required, matched to a person, compared with no event). Docs: "Military records", a guide to the public sources.
- `run_tests.py --mutants` puts the other single-file tools on the path of the scratch copy, so a tool that imports a sibling can have mutants.
- `gwt-dates`: converts French Republican dates (an I to an XIV) and old-style month names (`7bre`, `9bre`) to Gregorian and back, offline, by calculation; `--as-note` writes the form `gwt-check republican` reads.
- `gwt-dates bef` prints an issue date as `bef YYYY-MM-DD` (any calendar `gwt-dates` reads); `gwt-dates age` gives the birth range or date from an event date and the age in the act, refusing days that do not exist and ages that leave the calendar.
- `gwt-acts check` keeps independent table and margin readings (`source_kind`, `table_date_iso`, `table_name`, `margin_date_iso`, `margin_name`): a different date or name is a `CONFLICT` (exit 1), both readings stay unchanged, and a table or margin crop cannot set `verificado-zoom`.
- `gwt-books`: for a register on an image viewer with no name index, keeps the dates read on images and says which image to open next (`add`, `next`, `show`). Offline: it never fetches an image.
- `gwt-books status` and `export`; `next` prints the remaining zone and exits 1 when it has no image to suggest.
- Docs: "Finding church and civil registers", a guide to the public sources for Spanish parish and French civil registers.
- `gwt-fetch touraine` (`search`, `pages`): searches the civil registers of the Archives d'Indre-et-Loire, lists the pages of a register and downloads a few, read only, one request a second, at most 30 images a run, stops at the first refusal (no redirects, no retries).
- `gwt-check cite-gaps`: events with no citation whose owner has a citation that writes the event's exact date, with the quote; proposals only, `--ops` writes `attach_existing` ops with an empty ruling. Never fails.
- `gwt-access set --alias`: another name for an archive. `show`, `plan` and `corpus --into` find a row by name or alias, so `corpus --into` no longer adds a second row for an archive that has a short name.
- `gwt-check server` (history, undo-check, relation, search, living) and `gwt-check timeline` ask the Gramps Web server read-only. `gwt-apply --server-backup` stores a server backup before the first write and writes nothing if the server refuses; it never restores. **`--server-backup` has not been tried against a live server**: the login it was developed with got HTTP 403 on `/api/backups/`, so it is tested only against the fake server.

### Fixed

- `.github/scripts/check_wheel.sh` now compares real paths on macOS, imports every source module in the registry, and runs `gwt read <source> --help` for each.

### Changed

- A digest with a root now shows the path counts beside a relationship whenever a link on the path is not confirmed, so also when it is only unmarked. Before, it showed them only for a probable or weak link, and a heading without counts read as a proven path. A relationship without counts now means every link on its path is confirmed.
- Catalogue offline tests now reject denial-title, non-English human-challenge, reCAPTCHA-widget and unmarked empty terminal candidates. Previous synthetic-empty-table positive assertions used an unsafe completion oracle; coverage guard unit tests now explicitly assume completeness without claiming archive compatibility. No live archive validation or invented terminal marker.
- A person with no death born more than 100 years ago is presumed dead (`LIVING_YEARS` 110 to 100 in `gwt-check`), so `living-media-sensitive` and `living-visible` are less strict for people born 100 to 110 years ago. No change list is affected.
- `gwt-read insee search --files F [F ...] --surname S [--surname S2 ...]` reads INSEE's French deaths files ("fichier des personnes décédées", data.gouv.fr) offline: no request, no gate, no cache. Each line whose surname matches any `--surname` (whole words, case and accents folded) becomes a `principal` gwt-rank candidate with a birth event (year, commune and country as written) and a death event (year, place code). The full dates, codes and act number stay as fields gwt-rank does not score. Every line is checked: a line whose columns do not line up (a date that is not eight digits, a sex that is not 1 or 2, a line too short, or one longer than two records) exits 2 with the file and line, and nothing is written. A value INSEE wrote that breaks its own rules (month 13, day 60, a name with no `*`) is kept as written and marked `"malformed"`, and each file's count is in the envelope and on stderr. A file that cannot be read or holds no line exits 1, so it never reads as "no results". Columns count characters. A line that is not valid UTF-8 is read as CP850 or Latin-1, whichever gives more accented letters (CP850 on a tie), since the years differ, and marked `"encoding": "cp850"` or `"latin-1"`.
- `gwt-leads --archives FILE` tells each gap which archive keeps its record and whether its year is online there. The file is a TSV with `match`, `archive`, `series`, `years` and `url` columns, plus an optional `access` (`online`, `browser`, `letter`, `unknown`; empty reads `unknown`). A row matches any level of the gap's event place, whole names folded for case and accents; the deepest level wins, then the first row. `url` takes `{place}` and `{year}` only. A matched gap gets a `where` object in `--format json` and a `where:` part in the `--format queue` note; `online` is unknown for a "before" or "after" year. The file is read as plain UTF-8 tab-separated text, so a quote is an ordinary character, and a gap looks up each level of its place, so a commune-sized file stays fast. A bad file (not UTF-8, a repeated column among others) exits 2. Without the flag the output is unchanged. `examples/archives.tsv` is an invented file.



### Change lists

- `gwt-lint` with no `rules` set (or `--rules` left out) now runs `quarantine` as well, so a list that linted clean before can report `quarantine-namesake` or `quarantine-couple`. Name the rules in `lint.toml` to keep the old set.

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
- `loadtest/` holds a script that runs the toolkit against a disposable Gramps Web tree named `LoadTest` in a memory-capped container and records timings, peak memory and request counts.

### Changed

- `gwt-check insight` keeps `citations`, `discrepancies` and `witnesses`. The `fill` and `frontier` sections, `--archives`, `--searched` and `--csv` are gone: `fill-places` and `gwt-leads` already do that work. `discrepancies` no longer states a status (open, resolved), which could not be read safely from the words of a note, and no longer counts a file name holding `vs` or a negated «no lo contradice».

### Fixed

- The dated checks read a complete French Republican date as the day it falls on, instead of counting it as unread. A month-only, year-only or range date in that calendar stays unread.
- The duplicate search in `gwt-check check` no longer slows down on a tree where many people share a common surname: it walks the shorter of the surname and given-name indexes. On an invented 20,000-person tree the checks went from 22 s to under 2 s; findings are unchanged.
- `gwt-check check` lists findings in the same order on every run (it depended on the hash seed).
- `gwt-check cites` and `links` read text about a quarter faster on a large tree: accent folding is cached per character with a plain-ASCII shortcut, and the act-word patterns are compiled once. Same output (measured on an invented 20,000-person tree: cites 2.65 s to 1.95 s, links 3.07 s to 2.27 s, median of 5).
- `gwt-check` reports `note-marker-no-tag`: a note that says «hipótesis» or «homónimo» without the tag of that name, in a tree that has such a tag. A note that says the hypothesis was discarded, replaced or refuted is not reported.

- `gwt-check repos --classify` sorts the sources with no repository by what they name (a repository the tree has, another institution, nothing), with the institutions grouped so one new repository can serve many sources. It only reports.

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

- Notarial planner rejects duplicate JSON keys and non-JSON constants before planning.
- Isolate homonym reporting behind the existing hygiene hook and a shared duplicate-finding guard; keep inherited run_checks unchanged.
- Variants: normalize explicit local configuration paths and reject non-regular files before reading.

- Report same-person event and citation duplicate candidates without selecting a survivor or changing the tree.

### Offline evidence review tools

- Act evidence packets, transcription contrast, pagination audits and Genae-to-act checklists. All are offline, preserve uncertainty and never verify or write an act automatically.
