# gwt-film: from an index entry to the right film image

A Spanish parish register often has its own index, ordered by first name, that points at a **folio**:
"baptism of Tomás, f. 160 v". The film is a run of images whose numbers do not match the folios — a cover,
title pages and two-page spreads shift them, and the shift **drifts** inside a single film (image 57 shows
f. 59, but image 159 shows f. 160: the offset went from -2 to -1). `gwt-books` finds a date in a book with no
index; `gwt-film` is for the opposite case: you have the folio from the index and need the image.

It keeps the anchors you have verified and tells you which image to open next, best first, widening the
window where your anchors show drift. Open the image yourself, read the printed folio, and add it as an anchor. The tool works offline.

## Commands

```bash
gwt-film add    --film B --image 57 --folio 59 --side r --note "printed folio top right"
gwt-film locate --film B --folio 160 --side v --map bautismos-arkmap.tsv
gwt-film locate --film B --folio 160 --one-per-folio
gwt-film show   --film B
gwt-film arks   --film B --map bautismos-arkmap.tsv --image 158 159 160
gwt-film arks   --film B --map bautismos-arkmap.tsv --range 684-899
```

- `add` records that an image shows a folio. `--side` is `r` (recto) or `v` (verso); a two-page spread shows
  one verso (left) and one recto (right), so one image can carry two anchors. Re-adding the same folio and
  side with a different image corrects it: the latest row wins.
- `locate` prints the images to open, best first. Between two anchors it interpolates the offset
  image-minus-folio; the drift between the anchors widens the window. An image already anchored to another
  folio is never suggested. On a spread that image may still show the target on its other page: record both
  sides of every spread you open (two `add` rows), or check the anchored spreads next to the window yourself.
  With `--map`, each image gets
  its reference from the arkmap on the same line. If no image is left to suggest and one anchor records only
  the facing folio of a possible spread (f.N v on the left, f.N+1 r on the right), `locate` prints a manual
  check on stderr and still exits 1. That image is where to read the unrecorded side, not a match for the
  folio asked for: add a second anchor only after reading its printed folio and side.
- `locate --one-per-folio` is for a book where each image shows one folio (say image = 1105 + folio). It
  prints one image, not a window, and only when every anchor gives the same offset image-minus-folio. One
  anchor that disagrees means the book drifts or has spreads: it exits 1 and says to use plain `locate`.
  `--side` is not needed with it. Add two anchors far apart first, so a drift cannot hide.
- `show` lists the anchors in folio order with their offsets and flags where the offset moves: that is where
  the film drifts.
- `arks` prints the map reference of each image and exits 1 if any image is missing from the map. With
  `--range A-B` (both ends included) it prints every image of the range that the map has, and on stderr names
  the images it lacks as ranges ("3 image(s) not in map.tsv: 709-711"). Run it over a whole book once after
  building the arkmap: a permanent gap shows up as a range, not as a surprise at lookup time.

The log is a TSV: `--log`, else `$GWT_FILM`, else `./films.tsv`.

## Arkmaps

An arkmap is a TSV with a header row, then one row per image with its number and the archive reference. Keep a separate file per film. You can make it by hand or import a local image list.

## Writing the arkmap: `arks-save`

A saved list result becomes the arkmap itself:

```
gwt-film arks-save result.json --map arkmap.tsv
```

Use a JSON list of reference strings, groups with `childIds` arrays, or a `pages` array whose entries each hold such a list in `body`. For example, `{"pages":[{"offset":0,"body":["DEMO-A","DEMO-B"]}]}` maps images 1 and 2. Offsets, when present, must start at zero and follow the preceding references without gaps. An existing map must have the columns `image` and `ref` in that order. Existing entries must agree. Both import commands reject repeated JSON keys. A repeated reference, malformed entry or empty input leaves the map untouched. Running the same import again leaves the file unchanged.

## Saving images from a local file

`images-save` unpacks images you already have permission to use. Supply JSON of the form `{"images":{"684":"data:image/jpeg;base64,..."}}` with full base64 data for each image. The supported formats are JPEG, PNG, WebP and GIF. Image numbers are positive integers. Keep files with personal data outside the repository.

```
gwt-film images-save result.json --film F --out DIR [--force]
```

It writes `DIR/F-0684.jpg` and so on (the film name keeps letters, digits, dot, dash and underscore), keeps a file that already exists unless `--force`, and writes nothing when any entry is not a number with a base64 image. Exit 1 when nothing was written, 2 on bad input, 3 when a page came back as a copy of another one (see below).

The command compares SHA-256 hashes within the film. It processes imports in numerical order, skipping a copy of another page and reporting both numbers. After a forced replacement, the old contents count as a duplicate only if another file still holds them. Check both pages before drawing any conclusions about the contents. Each run writes `DIR/F.hashes.tsv` with `image`, `sha256`, `duplicate_of` and `state` (`on disk` or `not written`). To check an existing folder without changing it, run the following command.

```
gwt-film images-check --film F --out DIR
```

The check prints the same table and reports duplicates on stderr. It exits 3 for duplicates, 0 for distinct files and 2 for a missing folder. It compares files for the named film with at least four digits in the image number, such as `F-0001.jpg` or `F-10000.png`.

## Worked example

In this fictional baptism book, image 57 shows f. 59 r, image 159 shows f. 160 r and image 160
shows f. 160 v and f. 161 r (a spread). The index gives f. 100 r for another entry:

```bash
$ gwt-film locate --film "Bautismos 1812-1817" --folio 100 --side r
f.100 r: offset -1.6 interpolated between f.59 r (image 57, offset -2) and f.160 r (image 159, offset -1); drift 1
open image 98
open image 97
open image 99
```

Open image 98, read its printed folio, add it, and the next `locate` brackets tighter. If image 98 actually
shows f. 99 r, add that, not f. 100 r: the image number is the viewer's position, the folio and side come
from the page. A manual-check hint alone never counts as a reading.

## gwt-owc: read a catalogue reference without mangling it

Agents walking a FamilySearch catalogue pass around `owc` waypoints, viewer URLs that carry one, and image
arks. `gwt-owc` takes each apart offline, checks the shape and prints one canonical form, so two agents compare
the same text. It never fetches, builds no archive URL and holds no cookie.

```bash
gwt-owc parse 'AAAA-BBB:111111111,222222222?cc=999999' 'https://example.org/ark:/61903/3:1:AAAA-BBB-CC?i=3'
gwt-owc chain 'AAAA-BBB:111111111,222222222?cc=999999'
```

A bad string exits 1 with an error that does not repeat the string. A well-formed reference is not permission
to open an image: access stays the viewer's.

## gwt-viewmap: a book that is not one chronological series

A viewer book can hold sections that run in different directions: the baptisms from view 1 forward, the marriages from the last view backward. A plain binary search on the views then reads the book backwards. `gwt-viewmap` keeps the dated views already read (a TSV: libro, seccion, vue, ano; a trailing `?` marks a doubtful reading, never an anchor), works out each section's direction, flags the anchors that contradict it, and says which view to open next to reach a year:

```
gwt-viewmap mapa --lecturas lecturas.tsv
gwt-viewmap siguiente --lecturas lecturas.tsv --libro LIBRO-INVENTADO --seccion bautismos --ano 1655
gwt-viewmap alta --lecturas lecturas.tsv --libro LIBRO-INVENTADO --seccion matrimonios --vue 303 --ano 1658 --dudosa
```

(invented book and views). The next view is the middle of the anchor gap that encloses the year, with the comparison inverted in an inverse section. seccion is bautismos, matrimonios or entierros. Offline.

Limits: `siguiente` skips an anchor that `mapa` marks CONTRADICCION (with a warning on stderr), so a misread view cannot pull the search away. A year outside the years read, or with a single anchor of another year, exits 1 and says "extrapola desde vue X": it never hands back a view already read. `alta` refuses a view below 1 or a year outside 1400-1950, and warns when the new reading contradicts its section; the row is still saved, so repeat the reading or mark it `--dudosa`.

`lee` fills the sheet from saved transcripts, so the readings need no hand typing. Save the transcript of each view you read as `N.txt`, N being the view number, then:

```
gwt-viewmap lee --lecturas lecturas.tsv --libro LIBRO-INVENTADO --seccion bautismos --transcripts transcripts --apellido sefra
```

It takes the year of the first date the text writes in words ("mil setecientos noventa y ocho", "mil setecientos diez y siete", "mil setecientos veintitres", "mil setecientos y cinco"). A number in digits ("1799") is read only when the text writes no year in words, and is saved doubtful (`?`) because a folio or entry number such as 1655 looks like a year. A tens word that is only a clipped OCR reading ("Novta" for noventa) saves the row with a trailing `?`, so it is never an anchor. A transcript with no readable year adds nothing and is named on stderr; a view already in the sheet is not added twice; a file not named by its view number is refused. `--apellido` (repeatable) also lists the views that mention that surname, ignoring case and accents. It never opens the network. Exit 0 when at least one reading was added or nothing was unreadable, 1 when some transcript could not be read and none was added, 2 on a folder or sheet it cannot read.

## gwt-atlas: which images of a film cover a year

Lanes that page a film keep rediscovering which image range holds which years. The shared atlas TSV records each contiguous stretch once, as the lanes verify it: `film`, `item`, `imagen_desde`, `imagen_hasta`, `anio_desde`, `anio_hasta`, `nota` (a header line; both bounds included). For `--film`, both image and year intervals must be positive integers and in ascending order (the bounds may be equal). An invalid row anywhere in the file exits 2 before filtering, with its physical line and no partial results. This is distinct from exit 1, where a valid atlas has no matching stretch.

```bash
gwt-atlas ATLAS.tsv --film DEMO-0004 [--anio 1703] [--json]
```

With only `--film` it prints every stretch of that film, in image order. With `--anio` it prints the stretch whose year range holds it, edges included. A note saying "por confirmar" prints with the row: an unverified bound is a clue, not a wall. Exit 0 when at least one row prints, 1 when nothing matches, 2 on input it cannot use: a missing or unreadable file, a missing column, or a row with an empty required cell (the message names its line; `nota` and the optional columns may be empty). Offline: it reads the atlas and nothing else, and writes nothing.

### Registers of a parish

```bash
gwt-atlas REGISTROS.tsv --parroquia "Saint-Test" [--tipo BMS] [--acceso legible] [--anio 1703] [--json]
```

A second list answers "what registers does this parish have, and where": a TSV with a header and the columns `parroquia`, `tipo` (BMS, état civil, table décennale), `anios_desde`, `anios_hasta`, `cote`, `ark`, `vistas` (number of views). It prints one line per register, oldest first: `tipo`, years, `cote`, `ark`, `vistas`. The parish and type match ignoring case, accents and hyphens (`Saint-Étienne` and `saint etienne` are the same). `--anio` keeps the registers whose years hold it, edges included. `--parroquia` and `--film` are exclusive, and `--tipo` goes with `--parroquia`. Exit codes as above. The file lists images by view count only: the image range of each register comes from its manifest, not from this list. Three optional columns may follow: `acceso` (`legible`, `restringida` or `bloqueada`), `dgs` (the film number, nine digits) and `fecha` (the day the row was checked). When the file has one, it is printed after `vistas`, in that order; a file without them prints as before. `--acceso legible` keeps only the registers with that access, and exits 2 when the file has no `acceso` column. Keep the real list outside the repository: references, arks and parish lists of a person's research do not belong in it.


### Private handoff when the catalogue and the images disagree

Keep one short note per item in the private research workspace. Use it to pass on what was checked and choose the next offline check, rather than reopening the viewer to reconstruct someone else's work. The note is not an atlas entry or a claim of coverage.

| Field | Fictional example |
| --- | --- |
| Source and item | Example Parish, reel `DEMO-0004`, item `02`. Keep the exact identifiers. |
| Catalogue label | `Marriages 1740–1750`, from the saved item list (`inventory-note-02`). |
| Observed content | Item view 8: burial, sample only; item view 11: burial, one entry. Both views are linked to item `02` in the saved reading note. Roll frame 8: content uncertain, link to item `02` unconfirmed. |
| Record sought and locator | Marriage in 1744. The index gives marriage book 3, folio 12 verso. No independent reference links that book or folio to this copy. |
| Next offline check | Check the saved parish inventory for a shelfmark or a concordance linking book 3 to a specific copy and item. If it only repeats the book title, leave the copy locator pending. |
| Do not repeat or infer | Do not rerun the same index search or reopen views 8 and 11 just to check the label. The observations do not exclude marriages elsewhere in the item or show that the requested act is missing. |

For each observation, record the numbering system (item view, roll frame, or canvas), number, kind of record seen, scope (one entry, sample, or full view), and a reference to the local evidence. Keep the link to the item explicit. An unlinked observation or mixed or uncertain content cannot settle a disagreement. Even a confirmed full view is not a full item, and a folio is not a view number. Keep real research notes, references and images out of the repository.

## gwt-ad41: a single public IIIF view from Loir-et-Cher

Pass the exact `https://www.archives41.fr/ark:/57457/.../manifest` link from the archive's ordinary viewer. `gwt-ad41 manifest URL` reports the number of views. `gwt-ad41 view URL --view 92` gives the archive, the call number, the one-based view, the official permalink and the image size, without requesting the image. It also says whether the archive announces an original download for that view (`download_announced`). A view number is not a printed folio. The installed dispatcher also accepts `gwt ad41`.

`gwt-ad41 image URL --view 92 --out sample.jpg` writes one bounded JPEG, at most 1600 pixels wide and four million pixels, to a new private local file. With `--crop X,Y,WIDTH,HEIGHT` it saves that region at native size, up to four million pixels; a full-resolution page takes several crops. Coordinates use the image service's size shown by `view`, not the canvas layout. The result adds the byte count, the SHA-256 of the saved bytes and the output path. An existing `--out` file is refused and never overwritten, and a missing or read-only output folder is refused before any request. Saving images needs the existing `crop` extra (Pillow) to decode the JPEG before writing; the metadata commands need no decoder. The reader does not read an act, transcribe a name, prove kinship or contact Gramps.

Only the observed AD41 Presentation 2 and same-site Image 2 routes are supported. The manifest and the view must positively allow access, and `image` also needs the view's original-download announcement to name the same image. Nothing follows redirects, authenticates, requests an alternative image path or retries a refusal. Each command requests at most one manifest and one image. A refusal names its reason: exit 2 for input or a manifest the tool cannot verify, exit 3 when the archive refuses, pauses or does not answer in full, exit 4 when the local file cannot be written.

Every process shares one request gate in `~/.cache/gwt-gate-ad41` (`--gate-dir` moves it): at most 30 requests an hour and two in any 12 seconds, a conservative toolkit cap and not an archive guarantee. A 429, a server `Retry-After` or a recognised challenge page (Anubis included) pauses the gate. A 401 or 403 stops every AD41 call for 24 hours. A paused run prints the reason and the time left; `gwt-gate --dir ~/.cache/gwt-gate-ad41 clear REASON` ends the pause early. A restricted or blocked view is never counted as absent. This is local access only: it does not establish rights to republish an image. Confirm the archive's conditions before sharing one. Another archive needs its own verified public example and access rules before adding it.
