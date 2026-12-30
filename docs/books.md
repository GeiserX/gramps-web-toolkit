---
title: "Find a date in an unindexed parish register: gwt-books"
description: "Log the date you read on each image and get the next image to open, plus tools for whole-book sweeps, years no book covers and restricted films."
---

# gwt-books

A parish register on an image viewer has no name index, but its images run in date order. To reach one date you open an image, read its date, and decide where to go next. `gwt-books` keeps those readings and says which image to open next, like a binary search that uses every date already seen.

It is offline. It never fetches an image, never talks to a site and never needs a login. A person opens the image and types what it showed. That keeps it inside the terms of image viewers that forbid bulk or automated download.

Standard library only. Run it as `books/gwt-books` or `python3 books/gwt_books.py`.

## The file

A TSV with a header: `book`, `image`, `date`, `note`, `seen`. `book` is any label you choose for one register (a catalogue reference, a roll, a folder). The path comes from `--log`, else `$GWT_BOOKS`, else `./libros.tsv`. Reading an image twice keeps the latest reading.

Dates are `YYYY`, `YYYY-MM` or `YYYY-MM-DD`; a short date means its first day.

## Commands

```sh
# you opened image 120 of the register and it shows March 1905
gwt-books add  --book register-1 --image 120 --date 1905-03 --note "baptisms"

# what the image holds, as read: the per-view index (optional, shown by show and export)
gwt-books add  --book register-1 --image 121 --date 1905-04 --acts "bautismos" --priest "J. Example"

# which image next, for a baptism of 1926? --total is the number of images in the book
gwt-books next --book register-1 --target 1926-05 --total 640

# the landmarks so far, and the window the target is still in
gwt-books show --book register-1 --target 1926-05

# how far the search is: landmarks, dates covered, the next image and the zone left
gwt-books status --book register-1 --target 1926-05 --total 640

# the landmarks as CSV, to a file or to the screen (never over the log file itself)
gwt-books export --book register-1 --out register-1.csv

# how many images the book has, recorded once beside the log, so next and status need no --total
gwt-books total --book register-1 --total 640

# every book in the log, one line each: how much of it is indexed, to pick the next one to work
gwt-books books

# two readers' logs into one: one row per book, image and date, the earliest reading, to a third file
gwt-books merge ana.tsv luis.tsv --out libros.tsv
```

`merge` unites two or more logs into a third: one row per book, image and date, keeping the row that was read **earliest** (its `seen`, and its own note, acts and officiant). A short date and its first day are the same day, so `1789-04` and `1789-04-01` are one view. When two rows of one view disagree on the note, the acts or the officiant, it keeps the earliest and says so on stderr, naming the book, the image and the fields, so a person can look; it never picks silently. It refuses to write over one of the logs it is merging, a file that is not a log of views (naming the file and the line), and fewer than two logs. It takes the same logs as the other commands: a current log, and an older one that stops at note or seen; a first line with any other number of columns is refused. The merged file is a normal log: `read-so-far`, `status` and `books` read it.

`next` picks the image by linear interpolation between the nearest landmarks before and after the target. It never picks an image you already read. With no landmarks it opens the middle of the book (it needs `--total`). With landmarks on one side only it moves toward the other end. It prints the zone still to review (`remaining zone: image 101 to image 199 (99 images)`). A book's size can be recorded once with `gwt-books total --book B --total N`, beside the log in `totales.tsv`, and then `next` and `status` use it as if `--total` had been given; an explicit `--total` still wins. With landmarks on one side only, the zone runs to `--total` or back to image 1; without `--total` it says the zone goes on from the last landmark and asks for the book's size, because the log does not know how long the book is. When no image is left between the landmarks it says `remaining zone: none`. When two images next to each other bracket the target, it says so and stops: the date is on one of those two images, or on a page the images do not show. Review both. A date per image is all it records, so it cannot tell which page of an image holds a given date. It exits 1 when it has no image to suggest. `add` also takes `--acts` (what acts the image holds) and `--priest` (the officiant named on it), the per-view index: `show` and `export` list them. `add` refuses a tab or line break in `--book`, `--note`, `--acts` or `--priest`, an empty book, and an image or `--total` below 1. `books` needs no book: it prints one line per book in the log, by name: landmarks, the images and dates they span, and how many views have their acts and officiant recorded, so the next book to work is easy to pick; on an empty log it says how to start and exits 1.

## Where the images come from

On FamilySearch an unindexed collection is a "Browse Images" collection, grouped in waypoints. The viewer shows the current image number and how many images the group has (that count is your `--total`), and lets you type an image number to jump to it. See [Search unindexed record images](https://www.familysearch.org/en/help/helpcenter/article/how-do-i-find-an-image-in-an-unindexed-collection-in-historical-records). The *Explore Historical Images* tool (Search, then Images) narrows images by place and date before you browse, so use it first to get the right group: [announcement](https://www.familysearch.org/en/blog/explore-historical-images-tool-unlocks-data-in-digital-records).

FamilySearch's terms of use forbid robots, spiders or other automatic devices on the site, which is why this tool only records what a person read. Public scripts that walk image URLs exist; this project does not use them.

## What it does not do

It does not read the image for you. If dates go backwards between two recorded images, `next`, `status --target`, and `show --target` identify the first reversed pair and do not estimate an image or a remaining zone. Equal dates are allowed. `next` exits 1 because it has no suggestion, not because the target is missing. Check the noted dates or split the book into sections with their own landmarks. A log with no observed reversal does not prove the entire book is in date order.

## Which of two adjacent volumes to read first

When consecutive volumes share a year, `gwt-books order-volumes --seam SEAM.json --from 1840-09-20 --to 1840-09-27` reads a locally checked JSON pair. It prints one JSON result and never opens a viewer, writes a log, decides coverage, or excludes a volume. Example (invented):

```json
{
  "schema_version": 1,
  "adjacency_verified": true,
  "left": {"book": "A", "series": "DEMO-1", "parish": "Villazul", "kind": "baptisms", "image": 120, "date": "1840-08-29", "evidence": "read-entry", "boundary_verified": true},
  "right": {"book": "B", "series": "DEMO-1", "parish": "Villazul", "kind": "baptisms", "image": 1, "date": "1840-09-02", "evidence": "read-entry", "boundary_verified": true}
}
```

Only mark boundaries verified when a reader has checked the dated last and first entries of those volumes in the same series, parish and register kind. `heading`, `catalogue` and `unknown` do not qualify as `read-entry`. Image numbers refer to their own volume. Coordinate with the reader and keep source references privately. Short target dates represent the entire month or year; a short date at a boundary cannot establish a day. Do not turn a birth estimate into a date window for a different act.

`start-with` (exit 0) gives both volumes in suggested order, only when the entire target window is on one side of the two exact, ordered entry dates in their shared year. `review-both` (exit 1) keeps both in input order when evidence is insufficient, dates overlap, or the window straddles the boundary. An invalid file or reversed target returns exit 2 without JSON. The suggested order proves neither an act nor a gap. Without this subcommand, existing tools keep their previous behaviour.

## Which book and image for each missing act

```sh
gwt report missing-acts DUMP --root ID --include-private-deceased > missing.json
gwt-book-queue --missing missing.json --books books.tsv --log libros.tsv
```

With `--ready --por-persona` there is one line per person instead of one per view: their first folio still to open, with its act, parish, years and collection.

An index is linked to the volume it describes with an optional `describes` column in the books sheet (the row of `DEMO-IDX` holds `DEMO-TOME`). `--ready` then adds `[indice de DEMO-TOME]` to its collection, and `gwt-books relevo --books` says it on the page of either book, so a negative is never written against the wrong volume.

`gwt-book-queue` joins the list of acts still missing with the books you have indexed. `books.tsv` is yours: a tab-separated sheet with a header and the columns `book`, `place`, `first_year`, `last_year` and `total` (images in the book; leave it empty if unknown). For each person with a year hint it lists every book whose years cover that year with a margin of five, and the image `gwt-books next` would open next in that book for the first day of the year. A book whose own readings fall outside the span its row declares is also noted in `catalogue.tsv`, beside the log's state (`GWT_STATE_DIR`, else `~/.local/state/gwt`), with the declared years, the years the readings show and the images outside them, so the correction can be written for the catalogue without asking again. It is named on stderr as coverage not to trust, and from then on the book covers the union of the two spans, so the years the sheet declares that nothing contradicts keep their rows: an item declared 1743-1746 whose image shows 1750 covers 1743 to 1750, not only 1743-1746 and not only 1750, and `--json` lists it under `unreliable_coverage`. A book with an empty `place`, or a person with no place hint, matches every place; otherwise the places must match without case or accents. Rows come in the order of `missing-acts`: unproven parent links first, then dead ends, then other acts, by generation. People with no year hint are listed on stderr. `--json` prints the rows as JSON, and always adds a `folios` array beside them. With `--filas LISTA.tsv` the tool prints a list already prepared by someone else, one row per person and view, in the order it comes: it reads a header with `nombre` (or `persona`), `sosa`, `gen`, `acta`, `parroquia`, `anios`, `cote` and `ark_vista1` (also accepted as `ark` or `visor`), ignores columns it does not know, and prints `persona`, `sosa`, `generacion`, `acta`, `parroquia`, `años`, `coleccion` and `visor`; a row with no ark prints a dash and the number of them is counted on stderr, because a folio without its address is not ready to open. With `--filas` the two files of the queue are not needed. `--desde-filas` (with `--filas` and `--books`) turns that same lane table into the folios to open without the JSON of `gwt report missing-acts`: the sheet says which book covers the parish and the first year of the row's window (`tramo` is read as `años`, and `1710-1715`, `c. 1710` and `1710/15` all give their first four-digit year), and the view is the one `gwt-books next` would open, so the row is a folio and not a person. A row with no window, a row with no parish (the parish is what picks the book, and a row without one would open another parish's book), a window no book in the sheet covers, and a book of unknown place do not serve that row: it stays out and is named on stderr with the year and the parish; the lane's own ark is not needed for that, and the number of rows without one is counted. `--portadas` and `--exigir-portada` work on this path as they do with `--ready`; `--json`, `--por-persona`, `--queue-jsonl` and `--revisado` are refused (exit 2) instead of being ignored, because this path prints the ready list and nothing else. A route whose last view carries a `parada:` note is resumed at that same view, and `--exigir-relevo`, `--desde-ultima`, `--limite` and the `READY` columns keep the meaning they have with `--ready`, whose output and inputs do not change. `--ready` prints the folios as a reader opens them, one line per view: `persona`, `acta`, `parroquia`, `años`, `fecha`, `porque`, `coleccion`, `vista`, `ultima_vista`, `fiable`, `generacion` and `retomar`, with the next view to open first inside each book and the books in the order the queue gave them. `ultima_vista` is the last image the log has read in that same book, so whoever takes the folio sees where the reader before stopped; a book with no readings prints a dash. By default `--ready` lists only the folios still to open: a folio whose image does not pass the last image the log has read in that same book is left out, and the number left out is named on stderr. `--desde-ultima` brings them back, and `--limite N` keeps only the next N pending folios; a limit below 1 is an input error (exit 2). Every `--ready` row carries `fiable`: `si` when the book's own readings fit the span its sheet row declares, `no` when they contradict it, so the reader sees on the row itself that the declared range is not to be trusted, not only in the warning on stderr. `visor` carries the FamilySearch viewer address already built when the sheet declares the book's `ark` (the viewer counts images from zero, so image 66 is `?i=65`), so the reader opens from the row instead of copying the ark by hand; an index with no image, or a sheet without that column, prints a dash. `fecha` says where the year of the row comes from: `acta` when the person's own act gives it, `estimada` when it was derived from a relative's act, and a dash when the row has no year hint at all. A window opened by an estimated year is a conjecture, so the reader sees on the row that it may be wrong before opening a book. `porque` says which act would fix an estimated year, in the words of the rule that guessed it. With `--exigir-parroquia` the queue leaves out every row whose person carries no parish and counts them on stderr, because a row with no parish matches every book and opens the wrong one. A list that carries the same Gramps id twice keeps its first row and counts the repeats on stderr, so a duplicated row cannot open the same folio twice. `generacion` lists the generation of each person the view serves, in the same order as `persona`, with a dash when a person arrives without one. A note on the last view that starts with `parada:` means the reading stopped there: the queue offers that same view again instead of the next one, because the reader has to resume it, not skip it blind. `sin acta:` stays for a view that was read and held no act, which is not a stop and does not come back. `retomar` carries the note the previous reader left on the last view read in that book, so the handover travels with the folio instead of waiting for someone to open the per-book handover page; a last view with no note prints a dash, and a note on an earlier view is not passed on as if it were the last word. The parish and the collection come from the books sheet (`place` and, when the sheet carries it, the optional `url` column, printed beside the book label); a sheet without them prints a dash rather than a guess. A sheet may also declare that one book is a copy of another with a `copia_de` column: when the original also serves that person, the copy is not offered, because opening both is opening the same original twice; when the original does not serve that person, the copy is offered as usual. A book that names itself is not a copy, and a sheet without the column changes nothing. `--portadas STATE` reads the `gwt-sweep` state and gives each book the parish and the years its title page itself says, because the label on the catalogue card is not the book; a sheet span the page contradicts is named on stderr and the page wins. `--exigir-portada` (with `--portadas`) leaves out the books with no title page recorded and prints the command that records one, since their years are the label's; without it those books stay and are counted on stderr. A title page recorded but incomplete (no place, no from or no to) is not a book without one: it is counted on its own, saying which field is missing, and `--exigir-portada` holds it back too. A `--portadas` file that cannot be read, or that is not JSON, is an input error (exit 2) naming the file, never a traceback.

`--folios` prints that same view as a table: one row per book and image, with the people it serves, so an image three people need is opened once; an index or a transcription has no image, so its people fold into one row per book with every name to look up there. The order of the per-person rows is kept, so each folio comes where its first person came.

Register kind: use the optional `tipo` column (also read by `gwt-book-gaps`) to distinguish which acts a book is declared to contain. `baptisms` / `births` (`bautismos` / `nacimientos`) are candidates for a missing birth, and `burials` / `deaths` (`entierros` / `defunciones`) for a missing death. `marriages` (`matrimonios`) does not match a missing birth or death. `tipo` is independent of `kind` (index, transcription or images). When a known declared type matches only one of several missing acts, the row lists only that act. An empty, mixed or unrecognized type stays eligible as an unclassified lead, as with sheets without the column. This does not verify what the book contains or add couple rows to the queue.

Name index first: the books sheet may have a sixth column `kind`: `indice` (a name index), `transcripcion` or `imagen` (the default). For each person the queue lists the name indexes and transcriptions that cover the hinted year before the images, with no image number: search the name there first, and open an image only when the index does not answer. A person with only image books is listed as before.

If recorded dates go backwards, the queue keeps the candidate book but leaves its suggested image empty and explains which landmarks need checking. It reads three local files and writes nothing. It never fetches an image and never touches the tree. A row is a place to look, not a finding: the act stays a lead until someone reads it.


## gwt-books dup-acts: one original in several portals

The same entry can be in two books, two rolls or two portals. `gwt-books relevo --book LIBRO --estados` adds the state of every view of that book: `leida` when an act was read there, `no leida` when the view was opened and held no act (its note is printed, which is where the reader writes the faces read), and `sin abrir` for the views with no record, counted and listed against the book's size. `gwt-books dup-acts [--log libros.tsv] [--json]` reads the views log and groups the rows by date across different books: when what was read on them folds to the same words (`bautismos, fol. 3` and `BAUTISMOS fol 3` are the same), it says **one original, several copies**; when only the date matches, it says **review**, because a date alone is not identity. One book twice on a date is not a copy of itself, and two rows with nothing read are no evidence either. With `--books books.tsv` it also reads each book's parish from the catalogue sheet: two books of different parishes are two different acts and never a candidate, because one date in two parishes is a coincidence of the calendar. A book the sheet leaves without a parish could be either, so it is still offered against every parish of that day, and without the sheet the grouping is by date alone, as before. With a `portal` column in the same sheet it also says which portals the copies come from: the same entry in two portals is **one original, several portals**, one more reason to trust that it is the same act, while two images of the same portal stay **one original, several copies**. The table carries a `portals` column between `books` and `views`, a dash when the sheet has no such column. With `--tabla` the answer comes as one row per entry and one column per portal, plus `original_read` (`si` when at least one view of that entry carries what was read there, its acts or a note; `no` when nobody has read it yet). Two portals holding the same entry are **one original**, so the table is what stops certifying it twice; a portal with nothing on that entry prints a dash, and a portal that has nothing on any entry is no column.

```
gwt-books dup-acts --log libros.tsv
```

The verdict only says where to look. Two rows are the same act when both have been read, not when a tool compares their labels.

## gwt-sweep: a whole book in small batches

For a sweep of every image of a book, `gwt-sweep` keeps a local checkpoint so a stopped sweep resumes where it was, and a pause lock for when the site warns. It fetches nothing; the agent that opens the images asks it for a batch, reads it, then marks it done.

A sweep does not start on a catalogue label: `start` refuses a book whose **title page** has not been recorded, because the label on the card is not the book and a sweep aimed at the wrong register reads the wrong images from end to end. Read the page and record what it says first, then start:

```
gwt-sweep portada --book register-1 --place "Villa Brumazul" --from 1695 --to 1731 --read-by reader-1
gwt-sweep start  --book register-1 --total 250
gwt-sweep next   --book register-1 --size 10        # refused while paused
gwt-sweep done   --book register-1 --images 1-10
gwt-sweep pause  --hours 6 --reason "site warning"   # no batch until then
gwt-sweep resume
gwt-sweep status
```

The state file is JSON: `--state`, else `$GWT_SWEEP`, else `./barrido.json`.

## gwt-catalogue: the Atlas correction and the notice for the archive

`gwt-catalogue` turns those notes into the two things a wrong ficha needs: the correction for the Atlas and the notice for the archive that published it. It reads `catalogue.tsv` (`GWT_STATE_DIR`, else `~/.local/state/gwt`) and writes drafts into `--out`; it never calls the network and never sends anything.

```
gwt-catalogue drafts --out borradores
```

It writes `atlas-fuentes-propuesta.json` with one row per book the readings contradict, shaped as a `fuentes.json` row: `signatura`, `url`, `desde`, `hasta` (from the images read), `precision_fecha`, `fecha_apta_para_filtro`, `fecha_cotejo` and `nota`, plus `antes` (the years the ficha declares), `imagenes` (the views the readings came from) and `faltan`.

This file is a work list, not a snapshot: it cannot be loaded by `gwt_fetch.catalogo_fuentes.load_snapshot` until a person fills every field named in `faltan` — `codigo_territorio`, `ine`, `archivo`, `nivel`, `acceso`, `relacion_territorial`, `siguiente_paso`, `municipio` and `punto`. They come out as empty strings, never as null and never invented: an Atlas row that invents its archive is worse than no row. The loader wants all thirteen text fields as strings, a two-digit `codigo_territorio` from 01 to 52, an empty or five-digit `ine` with the same province, an `https` URL and an explicit boolean for `fecha_apta_para_filtro`; the tests fill a proposal from `faltan` and load it, so the shape is the loader's, not an imitation. `fecha_apta_para_filtro` is always false, because a span read from images is not a declared continuous coverage.

It also writes `aviso-<signatura>.md`, a draft notice in Spanish that states the span the ficha declares, the span the images show, the views they came from and the ficha's URL, asks only that the description's years be reviewed, and carries no personal data. A person reviews and signs it; the tool never sends it. Two labels that fold to the same file name (`MS/12` and `MS 12`) get one notice each, never one overwriting the other. A note of kind `lacuna` (a gap another copy covers) is not a correction: it goes to `lacunas.md` with no notice. A span that does not read as years, or one that ends before it starts, is refused with its reason, row by row, so a book with one bad row still gets the correction its good rows support.

## A handover for a reader taking over a lane

`gwt-books add --recorte PATH` records the crop of that view beside the log (`recortes.tsv`, next to it: book, image, path and the day). A note that decides a civil status (`viuda`, `casada`, `femme veufve`, `veuf`…) or a day and a month (`11 de enero`, `11/01`, and not a range of views such as `vue 12-14`) is not saved without one: the command refuses with exit 2 and names what the note decides, because a word read without going back to the crop is the reading that goes wrong (`fille` for `femme veufve`, 11 for 5). `--sin-recorte` saves it anyway and counts it on stderr, so the reading exists and the missing crop is on the record. A crop path that is not a file, or is empty, is refused: a crop that is not there is not a crop. `fille` and `femme` are not civil-status words here: `fille de Jean` and `femme de Pierre` are filiation, and a gate that fires on every French baptism is a gate the reader learns to skip.

`gwt-books add --reader NAME` records who read a view, and `gwt-books relevo` answers for more than one book at once:

```sh
gwt-books relevo --all                 # every book in the log, with a summary table first
gwt-books relevo --all --reader lane-a # only the views that reader recorded
```

The summary is one row per book: `libro`, `vistas`, `ultima_vista`, `ultima_fecha`, `siguiente` (the image to open
next, following the book's direction) and `buscado` (how many notes say what is being looked for). Under it comes the
full page of each book, with the last view, the images with no landmark, the declared missing years, the date
contradictions, the letter blocks and what is sought. A reader taking over three books sees where each one stands
before opening anything, and the `reader` column is free text compared without case or space around it. An older log
without the column still reads: those views simply carry no reader, and `--reader` leaves them out.

## gwt-sweep relevo: the handoff between readers

`gwt-sweep relevo --book B [--log libros.tsv] [--target D]` puts the sweep state and the views log together, which is what a reader taking over needs and neither file says alone:

```
gwt-sweep relevo --book DEMO-1 --log libros.tsv --target 1695-06-01
```

It prints the progress of the book, the **last view read** with its date and the acts it holds, the images **still to read** as compressed ranges, the views **already read so it does not read them again** (a dated view the sweep has not marked read is not in that list), and with `--target`, the **window the search still has to look at** and how many views lie between the landmarks. A book with no sweep state says how to start one; a book with no dated view says the next reader starts at the first missing image.

## gwt-book-gaps: the years no book covers

`gwt-book-gaps` reads the same books sheet as `gwt-book-queue`, with an optional `tipo` column (baptisms, marriages, burials; a different name from the queue's `kind`, so one sheet serves both tools), merges the years the books of each place and kind cover, and lists the gaps between them. It never fetches anything and reads no tree.

```
gwt-book-gaps --books books.tsv [--kind baptisms] [--place Villaejemplo] [--from 1700] [--to 1900] [--map] [--json]
```

An effective backwards range (whether the reversed years come from both options or from one option combined with the books) fails with exit 2 and no report.

Without `--from` and `--to` the range is the first to the last covered year. `--map` draws the coverage by decade, one character per year (`#` covered, `.` not). Places and kinds match without case or accents. The exact pairs `baptisms`/`bautismos`, `births`/`nacimientos`, `burials`/`entierros`, `deaths`/`defunciones` and `marriages`/`matrimonios` match and group together; the report shows the first matching book's original label. A `defunciones` book matches `--kind deaths`, not `--kind burials`. Mixed and other labels only match their own wording. It exits 1 when it lists a gap, 0 when there is none. The sheet says what the books cover, not what a volume really holds: a volume with missing leaves still counts as covering its years.

When a town has several parishes, the town report merges their ranges. Add an optional `parish` column and use `--parish NAME` together with `--place`, `--kind`, `--from` and `--to` to check a particular parish. Unlabelled rows and other parishes do not fill its gaps. No matching parish rows means unknown coverage, not an empty register or a negative result. This mode adds `parish` and `status` (`covered`, `gap` or `unknown`) to its JSON and exits 1 for `gap` or `unknown`.


For automation that must tell an empty inventory from a known covered range, add `--require-match` with a specific `--place`, `--kind`, `--from` and `--to`. Without `--parish` this checks the whole town. It returns one result with `status`: `covered` (exit 0), `gap` (exit 1) or `unknown` (exit 1, no matching books); `unknown` is not an empty register or a partial reading. For unknown coverage it prints no map. With `--require-match`, a blank or malformed header is an input error (exit 2, no coverage JSON), not `unknown`. The header needs `book`, `place`, `first_year` and `last_year` exactly once after normalization; if present, `tipo`, legacy `kind` and `parish` cannot be duplicated. In annual `--require-match` mode (with or without `--parish`), a row whose `book` ID is empty or only whitespace does not count as coverage. If no other row matches, the result is `unknown`. A valid header without rows still returns `unknown`. Without the option, the old town listing, JSON shape and exit codes stay the same. Named parish mode already reports unknown coverage. Neither mode verifies an original or claims that any image was read.

### Exact date, by copy

```sh
gwt-book-gaps --books books.tsv --place Zorvalo --parish Quirell --kind burials --on 1669-12-30 --copy-evidence evidence.json --json
```

`--on` is separate from the annual report. It requires an exact day, named parish, place and kind, and does not accept the annual bounds, `--map` or `--require-match`. Each `book` is a distinct ID for a physical copy, not a portal or viewer URL: use one catalogue row per copy in this scope, and include `parish`. The catalogue's first/last years are the title span only.

The optional JSON is a local list of reviewed observations. For example, with the invented catalogue IDs `demo-greffe` and `demo-communal`:

```json
[
  {"book":"demo-greffe","type":"observed-jump","from":"1669-11-12","to":"1670-01-14","left":"v12r line 3","right":"v12r line 4"},
  {"book":"demo-communal","type":"detail-rubric","from":"1645-01-01","to":"1671-12-31","left":"detail-demo","right":"detail-demo"}
]
```

For `observed-jump`, a reader must already have checked the two adjacent date anchors and that the jump belongs to this copy and register type. Do not enter dates from separate calas, an index, uncertain rubric, or nonchronological entries as an observed jump. The dates strictly between the anchors get `observed-gap` in that copy only, with both locators preserved. This does not say pages are missing or that an act is absent. `detail-rubric` is the inclusive scope described by a checked detail rubric, even beyond the title span. Use the same locator twice for one rubric. If another copy has the observed jump, an in-range rubric here yields `candidate-other-copy`; otherwise it yields `rubric-candidate`. It proves neither the exact date nor the original is present. If the same copy has both a rubric and a jump, both are shown, with the jump as its status. `catalogued` means the title alone lists the year. `unknown` means the available observations and title do not locate the date. No rows means an unknown scope, and no output status declares an act absent. Exit 0 means the day report was produced, not that anything was found; 2 means invalid input. The tool does not open an image or make a reservation.

## gwt-fsrestrict: which books FamilySearch will not show

Before opening a film, ask by its number (film or DGS, leading zeros ignored): `gwt-fsrestrict --registro fs.csv --film 000000042`. Exit 1 means restricted; exit 0 with no row means no one has noted it, not that it is open.

Some FamilySearch microfilms are restricted: the images open only from the microfilm in Salt Lake, not at a centre or an affiliate library. Finding that out after planning a search wastes the trip. Agents that catalogue parish books keep one shared CSV, and `gwt-fsrestrict` reads it and says whether the book you are about to need is one of them.

```bash
gwt-fsrestrict --registro fs.csv --pueblo Villaverde --tipo Bautismos --year 1750
```

The CSV has a header and these columns: `pueblo`, `parroquia`, `catalogo_fs`, `tipo_libro`, `anos`, `pelicula`, `dgs`, `ubicacion_fisica`, `acceso`, `tipo_restriccion`, `comprobado_fecha`. `catalogo_fs`, `ubicacion_fisica` and `comprobado_fecha` may be left out of a file, and `tipo_restriccion` may be empty on an open book (the Murcia register has no `ubicacion_fisica` column). `anos` holds one or more ranges (`1781-1863 (con lagunas)`, `1767-1866 y 1893-1955`); a note in brackets is ignored. `acceso` starting with `restringido` is restricted, starting with `abierto` is open, anything else (`sin comprobar`) is unknown: an unchecked book is never reported as open. `tipo_restriccion` says how (`solo microfilm en Salt Lake`), and `comprobado_fecha` when someone looked.

`--pueblo` matches without case or accents, `--tipo` matches the start of the kind (`Matrimonios` also finds `Matrimonios (desordenados)`), and `--year` keeps the rows whose ranges hold it, edges included. Without filters it lists every row, restricted first. Each line has the town, parish, kind, years, film, DGS, the status in capitals and the restriction. `--json` prints the same rows with the date checked. Exit 1 when a matching row is restricted, 0 when none is, 2 for an unreadable file (a directory, bad CSV), a missing column or a header without rows. A register that does not exist yet is an empty one: exit 0 with a note on stderr saying `apuntar` adds rows. Offline: it reads the register and nothing else, and never the site.

The `apuntar` subcommand adds a row, creating the register with its header when it does not exist, so an agent can start the CSV on the fly instead of asking for a shared file:

```bash
gwt-fsrestrict apuntar --registro fs.csv --pueblo Villaverde --parroquia 'San Julian' --tipo Bautismos --anos 1683-1781 --pelicula 1128201 --dgs 7894561 --acceso restringido --tipo-restriccion 'solo microfilm en Salt Lake'
```

`--pelicula` is optional and defaults to `--catalogo-fs`, the number the FS catalog search already gives, so registering a book found through the catalog takes one lookup less. Without either, `apuntar` refuses with exit 2.


`--comprobado-fecha` defaults to today. The default register path is `$GWT_FSRESTRICT`, or `fs-restringidos.csv` in the working directory, and the warning about a missing register names the path being read.

## Review a possible folio discontinuity

`gwt-books review-views JSON` reads two observations from the same volume, viewer edition and section. Choose the two views around the search yourself. It reads only the manifest, without consulting the log or changing the next image, the coverage, or a negative search result.

```json
{
  "schema_version": 1,
  "book_id": "DEMO-B", "edition_id": "DEMO-E", "section_id": "DEMO-S",
  "pagination": "verified-folio-sequence",
  "views": [
    {"image": 210, "legibility": "legible", "whole_view_checked": true, "surfaces": [{"folio": 88, "side": "v"}]},
    {"image": 211, "legibility": "legible", "whole_view_checked": true, "surfaces": [{"folio": 90, "side": "r"}]}
  ]
}
```

`image` is the viewer ordinal, not the written folio. The IDs are opaque labels, not URLs. Only include folio faces you could actually read, in reading order. `whole_view_checked` means the full view was inspected, not just a crop. Set pagination to `unknown` unless the original numbering for this section really runs from recto to verso to the next recto. Do not combine two editions or sections in one manifest.

The example produces `review-folio-run` with inclusive endpoints 89r and 89v to check. If both endpoints are the same, there is just one face to check. It does not certify that a leaf is missing, unphotographed or destroyed. Mark an explicitly unreadable view `partial` or `illegible` for a `review-copy` cue; `unknown` or an unchecked full view cannot support a folio inference. Nonconsecutive viewer ordinals or unverified pagination yield `insufficient`; repeated or reversed faces, irregular pairs, and jumps of more than two unseen faces yield `ambiguous`. `no-discontinuity-detected` means only that these checked faces follow each other, not that the whole register is covered. A valid manifest produces JSON and exits 0, including when the evidence is insufficient; invalid input exits 2 with no JSON. No action is sent to the archive or viewer.

## Review old access checks for outstanding acts

`gwt-fsrestrict recheck --registro fs.csv --pending pending.json --as-of 2026-12-17 --older-than-days 180` compares a local register with explicitly attested outstanding targets. It does not open the site, update the CSV or say that a restriction has lifted.

```json
{
  "schema_version": 1,
  "demands": [{"dgs": "000000042", "film": "900008", "parish": "P-DEMO", "kind": "Bautismos",
               "from_year": 1810, "to_year": 1815, "pending": true, "scope_verified": true}]
}
```

Use invented IDs in examples and omit people and notes. Preserve all DGS digits, including leading zeros. Supply the film, the full parish and book kind, and the complete year span from a verified local plan. Do not use this shortcut if you cannot tell which item or series the DGS identifies. A matching row must cover the whole span within one explicit year range; qualified or ambiguous ranges are not treated as proof of scope. When repeated observations describe the same range, use the latest exact date. A conflict at that date, malformed or future check date, incomplete scope, fresh date, resolved target or recorded open access yields no candidate.

The JSON returns dated **recorded** access for each matching `restricted` or explicitly `sin comprobar` book older than the threshold. An empty list does not establish access. This is a shortlist for a human's separately authorized check, not a network or booking action. Exit 0 with the structured result (including an empty list), or 2 on malformed input with no JSON.

## Blind controls for a sweep batch

After a batch is read, the operator can run `gwt-sweep check-controls --controls controls.json --observations read.json`. Give the reader the normal batch, not the control file. Use private local files. Each manifest has `schema_version: 1` and the same `book`, `edition`, `batch`, `first_image` and `last_image`. The three identifiers are opaque and the image bounds are inclusive. Do not give away, generate or change control positions during the batch.

The operator's `controls` list gives an `image`, `side` (`left`, `right` or `single`) and exact one-based `entry` on that side. Include explicit booleans `legible` and `verified_before_batch`. The reader's `observations` list uses the same three position fields, without any controls or names. For example, view 42, right side, entry 3 is not matched by view 42, right side, entry 4, even when both have the same date. Align the entry positions before the batch, independently of the controls.

The operator's result gives counts only. `controls-observed` means all eligible controls were detected, `review-needed` means at least one was not, and `no-control` means none qualified. `scope-mismatch` gives no score. Repeated records count once and contradictory control attestations are invalid. An unreadable or late control cannot score. It does not read or write `--state`, reopen a negative, make a person-specific finding, or measure which other entries were read. Exit 0 with JSON for a valid comparison and exit 2 with no JSON for malformed input.

## Check a citation view against known anchors

`gwt-books review-locator JSON` compares one visible locator row from the existing `gwt-check show --locators --json` output with a manually checked bracket. Extract just the `locator` row (`id`, `source`, `page`), not the whole person's export. It supports exact `vista N` or `imagen N`, not folios, printed pages, ranges or free text. Use only the same attested book, viewer edition, section and source for the date and anchors. It never guesses an archive URL, moves a citation or opens a viewer.

```json
{
  "schema_version":1,
  "locator":{"id":"C0021","source":"S0007","page":"vista 212"},
  "target":{"book":"B-DEMO","edition":"E-DEMO","section":"S-DEMO","source":"S0007",
            "date":"1825-05-12","date_verified":true},
  "log":{"book":"B-DEMO","edition":"E-DEMO","section":"S-DEMO","source":"S0007","order_verified":true,
         "anchors":[{"image":200,"date":"1826-02-01","verified":true},{"image":220,"date":"1826-06-01","verified":true}]}
}
```

Attest the exact date of the cited act itself, not a date of birth quoted in a baptism or a date of death stated in a burial. Only assert `order_verified` when this section has checked chronological order. An earlier and a later view are both required; the closest anchors must both have verified exact dates. Here `review-view` suggests checking the recorded number, not a replacement view. A date on a bracket edge is `compatible`, which does not confirm the reference. Insufficient provenance, missing exact dates, absent brackets, inverted dates or non-view locators give `insufficient`. No citation IDs or supplied prose are echoed. The tool reads only the given JSON; a valid report exits 0 and malformed input exits 2 with no JSON.

`--log` is accepted before or after the command (`gwt-books --log x next ...` or `gwt-books next --log x ...`); the same holds for `gwt-film`.

## Direction, missing years, letters and the handover page

```sh
gwt-books direction --book DEMO-209/3 descending      # next, status and read-so-far follow a book that runs backwards
gwt-books missing --book DEMO-209/3 --years 1759,1762-1763   # they warn, and next refuses to suggest an image for them
gwt-books letter --book DEMO-IDX --letter J --image 30       # a marriage index by given name: where the J block starts
gwt-books letter --book DEMO-IDX --letter J                  # the images to open
gwt-books sought --book DEMO-209/3 "a baptism of 1745"
gwt-books relevo --book DEMO-209/3 --total 640               # one page to hand the book over
```

These records live in `notas.tsv`, beside the log. The relevo page gives the last view, the images with no landmark, the declared missing years, every pair of dates that goes against the book's direction (which is also how a second, parallel series shows), the letter blocks and what is sought. Missing years are only the ones a person declared: a year with no landmark is not evidence of a gap.

## Which indices a parish has

`gwt-books indices --parish "San Demo" [--year 1710] [--tipo matrimonios] --map indices.tsv` (or `$GWT_INDICES`) reads a map you keep outside this repository, with your real parishes in it. When nothing matches it exits `1` and says the answer is unknown, which is not the same as `no-index`.

The map is a TSV with exactly these columns, in this order:

| Column | Content |
|---|---|
| `parish` | Parish name. Required. Case and accents do not matter. |
| `tipo` | Record type, such as `matrimonios`; `--tipo` must match it exactly. |
| `first_year`, `last_year` | The period, two years, first not after last. |
| `estado` | `index` or `no-index`. |
| `orden` | How the index is ordered. |
| `ref` | Where the index is. |
| `checked` | The date somebody looked. |

An invented example, shown with `|` for the tab:

```text
parish|tipo|first_year|last_year|estado|orden|ref|checked
DEMO-Parish|matrimonios|1700|1750|index|alphabetical by groom|DEMO-1|2026-01-01
```

### One ark or waypoint

`gwt-fsrestrict --registro fs.csv --ark 3:1:DEMO-AAAA` says `RESTRICTED` (exit 1), `OPEN` or `UNKNOWN`, with the date it was checked, before you spend a session on it. After opening one, note it: `gwt-fsrestrict apuntar-ark --registro fs.csv --ark 3:1:DEMO-AAAA --estado restringido`. The notes live beside the register, in `fs-arks.csv` (`--arks`).

## A reviewed round, and the view a portal counts differently

`--ready --revisado RONDA.json` reads the round `ledger/gwt_round_reconcile.py` produces: a reading whose review admitted that leaf (`same-leaf-reviewed`, `other-exemplar-reviewed`) keeps the folio out of the list, and one left as `possible-duplicate` goes out flagged, with `revisado=posible-duplicado` on the row and in the task the queue receives.

A round speaks in the portal's coordinates, and a portal may renumber a view: the FamilySearch viewer counts from zero, so the sheet image 66 is `?i=65`. Declare that with a `view_offset` column in the books sheet (the number to add to the portal's view to reach the sheet image, `1` for that viewer) and the marks are applied to the right image. Without the column nothing is converted, which is only right while the round and the sheet number views the same way.

The run does not guess about labels either: a round naming a unit that is not a book of the sheet stops with exit 2 and says so on stderr, because a round and a sheet that do not share their labels would otherwise drop every mark in silence and hand out folios the round had already decided.
## Hand the folios to the queue, one task per folio

`--ready --queue-jsonl` prints the same folios as JSON lines for `gwt-queue add --jsonl --dedupe`: one task per folio, `kind` `sweep`, `dedupe_key` `<book>:<view>`, the first person the folio serves in `person` and everyone it serves in `label`, and a `note` carrying the view, the last view read in that book, the handover and the viewer address. The note names the book and the view in words (`libro DEMO-1, vista 370`) as well as the key, because the queue normalizes `query`, and it carries the mark the reviewed round left: a folio left as a possible duplicate goes out with `revisado=posible-duplicado` in the note, so the lane that opens it knows why it is repeated. The queue's claim and lease then hold the folio: a folio a lane is reading is not handed to a second lane, and its state changes with `done`, `fail` or `release` instead of the folio being reassigned to someone else. `--fuente` sets the `source` a lane claims these folios for, so a lane signed in to one site takes only its own; without it the tasks carry no source and the command says so on stderr, because a lane that claims by source will not take them. It prints the folios as they are and returns, so `--limite` and `--por-persona` do not apply. The log stays the proof of what was read; the queue is the state of what is left.
The run does not guess about labels either: when the round **decides** on a leaf whose unit is not a book of the sheet, it stops with exit 2 and says so on stderr, because that mark would match no folio and be dropped in silence while the folio is handed out again. A reading of a book the sheet does not have, with no decision on it, is not a reason to stop: a partial sheet is normal. A `view_offset` that is not a whole number is named on stderr and no offset is applied for that book, so a typo cannot shift every mark by a guess.
