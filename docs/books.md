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

The first line must be the header that `gwt-books` writes. The current header also has `acts` and `priest`. An old log that stops at `note` or at `seen` still works. Every command, `add` included, refuses any other file with one line on stderr and exit 2. It does the same for a file that is not UTF-8 text, and for a row whose image is not a whole number of 1 or more, and names the line of that row. `add` checks the whole log before it writes, so it never adds a row to a log that the other commands refuse. `gwt-book-queue` applies the same check to its `--log`.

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

# every book in the log, one line each: how much of it is indexed, to pick the next one to work
gwt-books books
```

`next` picks the image by linear interpolation between the nearest landmarks before and after the target. It never picks an image you already read. With no landmarks it opens the middle of the book (it needs `--total`). With landmarks on one side only it moves toward the other end. It prints the zone still to review (`remaining zone: image 101 to image 199 (99 images)`). With landmarks on one side only, the zone runs to `--total` or back to image 1. The log does not know how many images the book has. When every landmark is earlier than the target and you give no `--total`, `next` says so and asks for it. When no image is left between the landmarks it says `remaining zone: none`. When two images next to each other bracket the target, it says so and stops: the date is on one of those two images, or on a page the images do not show. Review both. A date per image is all it records, so it cannot tell which page of an image holds a given date. It exits 1 when it has no image to suggest. `add` also takes `--acts` (what acts the image holds) and `--priest` (the officiant named on it), the per-view index: `show` and `export` list them. `add` refuses a tab or line break in `--book`, `--note`, `--acts` or `--priest`, an empty book, and an image or `--total` below 1. `books` needs no book: it prints one line per book in the log, by name: landmarks, the images and dates they span, and how many views have their acts and officiant recorded, so the next book to work is easy to pick; on an empty log it says how to start and exits 1.

## Where the images come from

On FamilySearch an unindexed collection is a "Browse Images" collection, grouped in waypoints. The viewer shows the current image number and how many images the group has (that count is your `--total`), and lets you type an image number to jump to it. See [Search unindexed record images](https://www.familysearch.org/en/help/helpcenter/article/how-do-i-find-an-image-in-an-unindexed-collection-in-historical-records). The *Explore Historical Images* tool (Search, then Images) narrows images by place and date before you browse, so use it first to get the right group: [announcement](https://www.familysearch.org/en/blog/explore-historical-images-tool-unlocks-data-in-digital-records).

Record what you have read manually and follow the conditions of the archive.

## When dates go backwards

You read the images. The tool checks the latest date you recorded for each image, in image order. Equal dates are fine. The tool cannot check the order of pages you have yet to read.

`next` reports the first pair of images whose dates go backwards. It shows both image numbers and dates. It exits 1 without suggesting an image or a search zone. With `--target`, `show` and `status` still list or summarize the landmarks but give no search window. `gwt-book-queue` gives the same warning and prints `-` for the image (`null` in JSON).

Check both readings. Use `add` to correct a date. If the register starts a new section, track each section under a separate book label.

## Which book and image for each missing act

```sh
gwt report missing-acts DUMP --root ID --include-private-deceased > missing.json
gwt-book-queue --missing missing.json --books books.tsv --log libros.tsv
```

`gwt-book-queue` joins the list of acts still missing with the books you have indexed. `books.tsv` is yours: a tab-separated sheet with a header and the columns `book`, `place`, `first_year`, `last_year` and `total` (images in the book; leave it empty if unknown, and provide a total at least as high as any marked image). For each person with a year hint it lists every book whose years cover that year with a margin of five, and the image `gwt-books next` would open next in that book for the first day of the year. A book with an empty `place`, or a person with no place hint, matches every place; otherwise the places must match without case or accents. Rows come in the order of `missing-acts`: unproven parent links first, then dead ends, then other acts, by generation. People with no year hint are listed on stderr. `--json` prints the rows as JSON.

Name index first: the books sheet may have a sixth column `kind`: `indice` (a name index), `transcripcion` or `imagen` (the default). For each person the queue lists the name indexes and transcriptions that cover the hinted year before the images, with no image number: search the name there first, and open an image only when the index does not answer. A person with only image books is listed as before.

The log can show a year outside the years that the sheet declares. For example, the sheet says 1801-1810 and image 95 shows 1816. The queue then covers 1801 to 1816, with the same margin of five, and names the book on stderr. `--json` lists the book in `unreliable_coverage` with its `sheet_years` and `log_years`. When several rows of the sheet share the book, for example one row per place, only the row next to the logged year is extended. That is the first row for a year before all of them, and the last row for a year after all of them. A year between two rows extends both, up to that year. The other rows keep their years. `sheet_years` and `log_years` are those of the extended row. Check both, because the sheet or a reading is wrong.

It reads three local files and writes nothing. It never fetches an image and never touches the tree. A row is a place to look, not a finding: the act stays a lead until someone reads it.


## gwt-sweep: a whole book in small batches

For a sweep of every image of a book, `gwt-sweep` keeps a local checkpoint so a stopped sweep resumes where it was, and a pause lock for when the site warns. It fetches nothing; request a batch of local images, review them and mark them done.

```
gwt-sweep start  --book register-1 --total 250 --first 1
gwt-sweep next   --book register-1 --size 10        # refused while paused
gwt-sweep done   --book register-1 --images 1-10
gwt-sweep pause  --hours 6 --reason "site warning"   # no batch until then
gwt-sweep resume
gwt-sweep status
```

`start` accepts `--first N` (default `1`) when the sweep starts at a later image number rather than image 1. The state file is JSON: `--state`, else `$GWT_SWEEP`, else `./barrido.json`.

## gwt-book-gaps: the years no book covers

`gwt-book-gaps` reads the same books sheet as `gwt-book-queue`, with an optional `tipo` column (baptisms, marriages, burials; a different name from the queue's `kind`, so one sheet serves both tools), merges the years the books of each place and kind cover, and lists the gaps between them. It never fetches anything and reads no tree.

```
gwt-book-gaps --books books.tsv [--kind baptisms] [--place Exampleville] [--from 1700] [--to 1900] [--map] [--json]
```

Without `--from` and `--to` the range is the first to the last year of the books. A reversed range exits 2 with no report, whether both bounds come from `--from` and `--to` or one comes from the books. `--map` draws the coverage by decade, one character per year (`#` covered, `.` not). Places and kinds match without case or accents. It exits 1 when it lists a gap, 0 when there is none. When no book of the sheet matches `--place` and `--kind`, it prints `coverage unknown` on stderr and exits 2: a mistyped place is not a place without gaps. The sheet says what the books cover, not what a volume really holds: a volume with missing leaves still counts as covering its years. Its remarks can declare the exceptions.

Kinds also match across the languages of the toolkit, in the singular or with a plural in `-s` or `-es`. `Bautismos`, `baptisms` and `baptêmes` are one kind, and the report shows the label of the first book. Baptisms stay apart from births, and burials from deaths. Any other label, such as `banns` or `baptisms and burials`, only matches itself.

An optional `remarks` or `remarques` column can declare missing years, as in `lacune 1812-1819`, `Lacunes 1812-19, 1842`, `falta 1843-1847` or `missing 1861-1868`. Those years do not count as covered by that book. They are a gap unless another book of the same place and kind covers them. The text line ends with the book that declares them, and `--json` lists them in `declared_lacunae`. The years must follow the word for the gap in the same clause. Only words such as `the years`, `los años` or `dans les registres` may stand between them. The words are in the `books` table of [each language](rules.md).

Any other year in the remarks changes nothing. The date in `Missing cover restored in 1840` is not a missing year. A clause that denies the gap (`No known gaps 1830-1840`, `Sin lagunas conocidas 1830-1840`) or says that it was repaired leaves the years covered. The tool names each of these years on stderr (and in `warnings` with `--json`) so that you can check it.

When a town has several parishes, the town report merges their ranges. Add an optional `parish` column and use `--parish NAME` together with `--place`, `--kind`, `--from` and `--to` to check a particular parish. Unlabelled rows and other parishes do not fill its gaps. No matching parish rows means unknown coverage, not an empty register or a negative result. This mode adds `parish` and `status` (`covered`, `gap` or `unknown`) to its JSON and exits 1 for `gap` or `unknown`.

## gwt-fsrestrict: which books FamilySearch will not show

Some FamilySearch microfilms are restricted: the images open only from the microfilm in Salt Lake, not at a centre or an affiliate library. Finding that out after planning a search wastes the trip. Agents that catalogue parish books keep one shared CSV, and `gwt-fsrestrict` reads it and says whether the book you are about to need is one of them.

```bash
gwt-fsrestrict --registro fs.csv --pueblo Villaverde --tipo Bautismos --year 1750
```

The CSV has a header and these columns: `pueblo`, `parroquia`, `catalogo_fs`, `tipo_libro`, `anos`, `pelicula`, `dgs`, `ubicacion_fisica`, `acceso`, `tipo_restriccion`, `comprobado_fecha`. `catalogo_fs`, `ubicacion_fisica` and `comprobado_fecha` may be left out of a file, and `tipo_restriccion` may be empty on an open book. `anos` holds one or more ranges (`1781-1863 (con lagunas)`, `1767-1866 y 1893-1955`); a note in brackets is ignored. `acceso` starting with `restringido` is restricted, starting with `abierto` is open, anything else (`sin comprobar`) is unknown: an unchecked book is never reported as open. `tipo_restriccion` says how (`solo microfilm en Salt Lake`), and `comprobado_fecha` when someone looked.

`--pueblo` matches without case or accents, `--tipo` matches the start of the kind (`Matrimonios` also finds `Matrimonios (desordenados)`), and `--year` keeps the rows whose ranges hold it, edges included. Without filters it lists every row, restricted first. Each line has the town, parish, kind, years, film, DGS, the status in capitals and the restriction. `--json` prints the same rows with the date checked. Exit 1 when a matching row is restricted, 0 when none is, 2 for an unreadable file (a directory, bad CSV), a missing column or a header without rows. A register that does not exist yet is an empty one: exit 0 with a note on stderr saying `apuntar` adds rows. Offline: it reads the register and nothing else, and never the site.

The `apuntar` subcommand adds a row. It writes a header for a missing or empty register and follows the existing column order for a populated file. Values for optional columns absent from the header are omitted. It refuses a malformed register before appending.

```bash
gwt-fsrestrict apuntar --registro fs.csv --pueblo Villaverde --parroquia 'San Julian' --tipo Bautismos --anos 1683-1781 --pelicula 111 --dgs 000000042 --acceso restringido --tipo-restriccion 'solo microfilm en Salt Lake'
```

`--pelicula` is optional and defaults to `--catalogo-fs`, the number the FS catalog search already gives, so registering a book found through the catalog takes one lookup less. Without either, `apuntar` refuses with exit 2. Optional `--ubicacion-fisica` records the physical archive or shelf location (`ubicacion_fisica` column) when that column is present in the register.

`--comprobado-fecha` defaults to today. The default register path is `$GWT_FSRESTRICT`, or `fs-restringidos.csv` in the working directory, and the warning about a missing register names the path being read.
