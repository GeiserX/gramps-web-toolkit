---
title: "Find the film image for a folio number: gwt-film"
description: "Go from a folio in a parish index to the images to open first, using the anchors you verified, and map which images of a film cover which years."
---

# gwt-film: from an index entry to the right film image

A Spanish parish register often has its own index, ordered by first name, that points at a **folio**:
"baptism of Tomás, f. 160 v". The film is a run of images whose numbers do not match the folios — a cover,
title pages and two-page spreads shift them, and the shift **drifts** inside a single film (image 57 shows
f. 59, but image 159 shows f. 160: the offset went from -2 to -1). `gwt-books` finds a date in a book with no
index; `gwt-film` is for the opposite case: you have the folio from the index and need the image.

It keeps the anchors you have verified and tells you which image to open next, best first, widening the
window where your anchors show drift. It is offline: the Python never fetches an image (`images-js` prints a script for a browser tab, see below). Open the image in the
viewer, read the printed folio, and add it as an anchor.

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
  folio is never suggested — its folio is known, and known is not the target. With `--map`, each image gets
  its reference from the arkmap on the same line. If no candidate remains and one anchor records only the
  facing folio of a possible two-page spread, `locate` prints a manual check on stderr and still exits 1.
  The suggested ordinal is where to inspect the unrecorded side, not a match for the requested folio.
  Record a second anchor only after reading the printed folio and side in the original full view.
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

An arkmap is a TSV with a header row, then one row per image: image number, then the site's per-image
reference (an ark, a manifest id, any string the archive's viewer or API takes). Build it once per film with
the browser (the filmstrip carries every image's reference) and reuse it for every lookup in that film.
`gwt-film` never builds archive URLs: hosts and path shapes change between sessions, so the agent owns URL
construction and this file owns the numbers.

## Listing every image of a film: `arks-js`

An arkmap starts as the archive's own list of the film's images. When the archive serves that list paged and only to a signed-in tab, walk it there, slowly:

```
gwt-film arks-js --url-template 'https://HOST/PATH?offset={offset}' --count 2438
```

You own the address: the tool never knows a host. `{offset}` is where each page's offset goes; the walk requests offsets 0, 100, 200, ... until it has covered `--count` images (`--start` resumes from another offset), one page every `--pause` seconds (default 10, at least 3), at most 300 images per page (`--page-size`, default 100). Paste the printed script in the console of the tab. It stops, and says why in `stopped`, when the tab is on another site, on any status other than 200 (403 and 429 included), and when the answer is not JSON (the challenge came back). It does not try to solve a challenge, send cookies anywhere or retry. `window.gwtArks` holds `{pages: [{offset, body}], stopped, done}`; save it as a JSON file for the step that turns each page's entries into arkmap rows.

## Writing the arkmap: `arks-save`

A saved list result becomes the arkmap itself:

```
gwt-film arks-save result.json --map arkmap.tsv
```

The result is the archive's children body (a list of groups, each with its `childIds`) or a saved `arks-js` walk (`{pages: [...]}`; each page body is a children body or a plain list of reference strings). Images number in list order from 1, the way the viewer counts them, and the reference is the archive's per-image id. Existing rows win: a disagreement between the result and the map is a conflict and nothing is written, an image the map already has with the same reference is kept, and only new images are appended. A re-run with the same result leaves the file byte for byte. A repeated reference, a reference with a character that does not belong in an address, and an empty result are refused.

## Reading a run of images: `images-js` and `images-save`

When an archive protects its images with a challenge that only a real browser passes, read them inside a tab that already passed it and is already open on the archive's site. You give the address shape; the tool never knows a host:

```
gwt-film images-js --film F --map arkmap.tsv --range 684-690 \
  --url-template 'https://HOST/PATH/{ref}/full/{w},/0/default.jpg' --width 2000
```

The `{ref}` of each image comes from the arkmap, `{w}` from `--width` (100 to 4000, default 2000). Paste the printed script in the console of the tab. It reads the images one at a time with the tab's own session, waits `--pause` seconds between them (default 5, at least 3), and reads at most 40 images per script. It stops, and says why in `stopped`, when the tab is on another site, on any status other than 200 (403 and 429 included), when the answer is a page and not an image (the challenge came back), and when a body is under 2000 bytes (the placeholder some archives send past the last image). It does not try to solve a challenge, send cookies anywhere or retry. After a stop, wait before running it again from the first image you do not have. `--region x,y,w,h` (or `pct:x,y,w,h` where the server takes it) fills a `{region}` slot in the template, to read one part at native size; save those into another `--out` so they are not taken for whole pages. `window.gwtImages` holds `{images: {number: data URL}, stopped, done}`; save it as a JSON file (a background job's answer that carries it as a string inside `content` is read too), then:

```
gwt-film images-save result.json --film F --out DIR [--force]
```

It writes `DIR/F-0684.jpg` and so on (the film name keeps letters, digits, dot, dash and underscore), keeps a file that already exists unless `--force`, and writes nothing when any entry is not a number with a base64 image. Exit 1 when nothing was written, 2 on bad input, 3 when a page came back as a copy of another one (see below).

An archive sometimes answers a request for page 711 with the file of page 710. `images-save` takes the sha256 of every image it is given and compares it with the images of the same film already in the folder, from this run or an earlier one. A page whose bytes are the same as another page's is not written. Within one result the lower image number comes first and is kept; against files already in the folder, the saved one is kept even when its number is higher (the message says `already in the folder` and names it). Which of the two is the real page is not decided: the tool only keeps what is there and refuses the second copy, so open both. the copy is named on stderr (`duplicate: image 711 is the same file as image 710 (earlier in this run); not written. Image 710 was kept as it is: open both to see which one is the real page`), it does not exist as a file, so it is not marked as read, and a later `images-save` of the real page writes it. Every run rewrites `DIR/F.hashes.tsv` with the columns `image`, `sha256`, `duplicate_of` (the earlier image with the same bytes, or empty) and `state` (`on disk` or `not written`). To check a folder you already have, with no write at all:

```
gwt-film images-check --film F --out DIR
```

It prints the same table, names every page that is a copy of an earlier one on stderr and exits 3 if there is one, 0 if not, 2 if the folder does not exist. Only files named `F-NNNN.jpg|png|webp|gif` count; another film in the folder is not compared. Two pages that are really different never share a sha256, so a match means the archive served the same file twice; a page that is only blank is a different file each time. Images are read for you to look at in the viewer's own terms: no bulk collection, one range at a time.

A view the server answers with 404 does not stop the run: `images-save` lists it and records it in `F.hashes.tsv` as `no such view`. When two views of one run come back as the same bytes and the address has `{w}`, the script asks both again 100 px narrower; they are refused as a copy only if they match at that size too, and kept when they differ. A copy of a page saved by an earlier run was compared at one size only: read both in one run to confirm.

## Worked example

Anchors from one session on a baptism book: image 57 shows f. 59 r; image 159 shows f. 160 r; image 160
shows f. 160 v and f. 161 r (a spread). The index gives f. 100 r for another entry:

```bash
$ gwt-film locate --film "Bautismos 1812-1817" --folio 100 --side r
f.100 r: offset -1.6 interpolated between f.59 r (image 57, offset -2) and f.160 r (image 159, offset -1); drift 1
open image 98
open image 97
open image 99
```

If image 98 actually shows f.99 r, add that observation, not f.100 r. Then `locate` can suggest image 99
instead. The film image number is the viewer's ordinal; the folio and its side come from the page.
If a possible two-page spread is already partly anchored, inspect the unrecorded side before deciding
whether the requested folio is there. A hint alone never counts as a reading.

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
gwt-viewmap lee --lecturas lecturas.tsv --libro LIBRO-INVENTADO --seccion bautismos --transcripts /tmp/tr --apellido sefra
```

It takes the year of the first date the text writes in words ("mil setecientos noventa y ocho", "mil setecientos diez y siete", "mil setecientos veintitres", "mil setecientos y cinco"). A number in digits ("1799") is read only when the text writes no year in words, and is saved doubtful (`?`) because a folio or entry number such as 1655 looks like a year. A tens word that is only a clipped OCR reading ("Novta" for noventa) saves the row with a trailing `?`, so it is never an anchor. A transcript with no readable year adds nothing and is named on stderr; a view already in the sheet is not added twice; a file not named by its view number is refused. `--apellido` (repeatable) also lists the views that mention that surname, ignoring case and accents. It never opens the network. Exit 0 when at least one reading was added or nothing was unreadable, 1 when some transcript could not be read and none was added, 2 on a folder or sheet it cannot read.

### Folios, turned views and where a book starts

Each keeps its own TSV sheet (`--hoja`); names below are invented.

```bash
gwt-viewmap folio-alta --hoja folios.tsv --libro DEMO --vue 3 --folio 1 --lado v --caras 2
gwt-viewmap folio --hoja folios.tsv --libro DEMO --vue 5            # 3v 4r
gwt-viewmap vista --hoja folios.tsv --libro DEMO --folio 4 --lado r # 5
gwt-viewmap giro --hoja giros.tsv --libro DEMO --vue todas --grados 180
gwt-viewmap giro --hoja giros.tsv --libro DEMO --vue 14
gwt-viewmap corte --hoja cortes.tsv --film DEMO-F --libro DEMO --total 200
gwt-viewmap corte --hoja cortes.tsv --film DEMO-F --libro DEMO --vue 100 --lado antes
```

- `folio` and `vista` answer (exit 0) only when the anchors read on both sides agree, or the view is an anchor. With one side only they print the guess marked `sin confirmar` and exit 1; when the two sides disagree (a leaf missing, extra or filmed twice) they give no answer. `--caras` is how many faces a view shows, the same for the whole book.
- `giro` records how a view is turned (`todas` for a whole unit; a row for one view wins) and answers `0` when nothing is noted. Ask it before calling a page blank; `gwt-fetch crop --rotate 180` reads a turned one.
- `corte` finds the first view of a book inside a film without opening them one by one: it names the next view to open, you note whether it is before the book (`antes`) or in it or past its start (`dentro`), and it halves the range until the two meet.

### Find likely title pages in a mixed volume

`portadillas` looks at the first nonblank line of each numbered TXT transcript already saved for one volume. It recognises a small list of exact Spanish and French headings, such as `Libro de matrimonios`, `Registre des décès` and `Registre des sépultures`. A mention in the body or a mixed heading such as `Baptêmes, mariages et sépultures` does not identify one section. Case, accents and spacing do not affect the match; the output keeps the original heading line.

```bash
gwt-viewmap portadillas --libro DEMO-MIXTO --transcripts /tmp/saved-views --json
gwt-viewmap portadillas --libro DEMO-MIXTO --transcripts /tmp/saved-views --seccion defunciones
```

Each `pista-portadilla` gives the volume, view number, section type and literal heading. Deaths and burials are separate labels here. This is a short list of views to check, not a verified section, range, year, act or search result. Open the original view to confirm the section and use the existing Atlas to record a verified range. Add a Viewmap anchor only after reading a dated entry in a section that Viewmap already supports. The command writes no file, adds no anchor and opens no viewer. Exit `0` means at least one candidate, `1` means none in these saved transcripts (not that the volume has no such section), and `2` means unreadable input, a zero view number or ambiguous duplicate view filenames. Unnumbered files and symlinks are ignored.

## gwt-atlas: which images of a film cover a year

Lanes that page a film keep rediscovering which image range holds which years. The shared atlas TSV records each contiguous stretch once, as the lanes verify it: `film`, `item`, `imagen_desde`, `imagen_hasta`, `anio_desde`, `anio_hasta`, `nota` (a header line; both bounds included). For `--film`, both image and year intervals must be positive integers and in ascending order (the bounds may be equal). An invalid row anywhere in the file exits 2 before filtering, with its physical line and no partial results. This is distinct from exit 1, where a valid atlas has no matching stretch.

```bash
gwt-atlas ATLAS.tsv --film 4E131/1 [--anio 1703] [--json]
```

With only `--film` it prints every stretch of that film, in image order. With `--anio` it prints the stretch whose year range holds it, edges included. A note saying "por confirmar" prints with the row: an unverified bound is a clue, not a wall. Exit 0 when at least one row prints, 1 when nothing matches, 2 on input it cannot use. Offline: it reads the atlas and nothing else, and writes nothing.

### Registers of a parish

```bash
gwt-atlas REGISTROS.tsv --parroquia "Saint-Test" [--tipo BMS] [--acceso legible] [--anio 1703] [--json]
```

A second list answers "what registers does this parish have, and where": a TSV with a header and the columns `parroquia`, `tipo` (BMS, état civil, table décennale), `anios_desde`, `anios_hasta`, `cote`, `ark`, `vistas` (number of views). It prints one line per register, oldest first: `tipo`, years, `cote`, `ark`, `vistas`. The parish and type match ignoring case, accents and hyphens (`Saint-Étienne` and `saint etienne` are the same). `--anio` keeps the registers whose years hold it, edges included. `--parroquia` and `--film` are exclusive, and `--tipo` goes with `--parroquia`. Exit codes as above. The file lists images by view count only: the image range of each register comes from its manifest, not from this list. Three optional columns may follow: `acceso` (`legible`, `restringida` or `bloqueada`), `dgs` (the film number, nine digits) and `fecha` (the day the row was checked). When the file has one, it is printed after `vistas`, in that order; a file without them prints as before. `--acceso legible` keeps only the registers with that access, and exits 2 when the file has no `acceso` column. Keep the real list outside the repository: references, arks and parish lists of a person's research do not belong in it.


### Libros de ArxParrValencia

Consulta una lista de libros comprobados de València u Orihuela-Alicante por parroquia, tipo y año. El comando no se conecta al portal, no busca personas ni originales, no crea cuentas ni escribe en Gramps.

```bash
gwt-atlas builtin:arxparr --arxparr --parroquia Alzira --tipo visita-pastoral --anio 1817 --json
gwt-atlas builtin:arxparr --arxparr --parroquia "San Jerónimo" --localidad Benferri --diocesis orihuela-alicante --tipo bautismo --anio 1740 --acceso solo-inventario
```

`builtin:arxparr` es una muestra pública de dos libros, no un censo de todos los fondos. Sustitúyela por tu TSV revisado para consultar otras parroquias. `--parroquia` compara el nombre completo, sin distinguir mayúsculas, tildes ni separadores. Si hay homónimas, indica `--diocesis` (`valencia` u `orihuela-alicante`) o `--localidad`. El año incluye los extremos publicados. Al filtrar por año, un rótulo con años dudosos o invertidos se conserva como `fechas_sin_confirmar` en JSON; no se corrige ni se usa para confirmar o descartar un año. Sale `0` con libros compatibles, `1` sin coincidencias en el catálogo local (no significa que no exista el acta), `2` ante datos inválidos o parroquia ambigua. Las rutas oficiales se mantienen en JSON aun sin resultados.

| Acceso | Qué se comprobó |
| --- | --- |
| `imagen-abierta` | Una imagen del libro abrió sin sesión en su galería oficial. Que abra una no certifica que estén todos los folios ni que el acta buscada esté ahí. |
| `solo-indice` | Un resultado de índice se cotejó con ese libro y no se comprobó imagen abierta. El índice puede ser parcial y no sustituye el acta. |
| `solo-inventario` | Hay descripción o signatura en la fuente, pero no se ha comprobado ni un índice de ese libro ni una imagen abierta. `Fotografiado` no significa visible en la web. |

Empieza por el [buscador de fondos de València](https://www.arxparrvalencia.org/dio_fondos_buscar.html), con su filtro **Imágenes visibles en la Web**, o el [buscador de Orihuela-Alicante](https://www.arxparrvalencia.org/oriola_alacant/dio_fondos_buscar_nou.php). Abre el enlace de la clasificación de ese libro, si existe, y comprueba una imagen sin iniciar sesión. La [lista de galerías](https://www.arxparrvalencia.org/listados_categorias_nou.php) es una entrada por parroquia, no prueba de que un volumen concreto tenga imágenes. El [buscador genealógico](https://www.arxparrvalencia.org/genealogiac_nou.php) y el [formulario de Orihuela-Alicante](https://www.arxparrvalencia.org/oriola_alacant/formulario_nou.php) sirven para cotejar índices: una estadística por parroquia no demuestra que se indexó un libro. No publiques enlaces a búsquedas con nombres.

**TSV de entrada.** Una fila por libro, UTF-8 con la cabecera en este orden:

```text
diocesis  localidad  parroquia  tipos  clasificacion  signatura  rotulo  fechas  fuente  galeria  imagen_verificada  indice  rotulo_indice  folio_indice  cotejado
```

- Usa tabulaciones, no espacios, y conserva las columnas vacías. Guarda la clasificación o signatura, el rótulo y las fechas tal como los publica el catálogo. Si el índice y el catálogo rotulan el mismo libro de forma distinta, guarda el rótulo del índice aparte en `rotulo_indice`. No enlaces fichas por años parecidos: coteja antes parroquia, clase, volumen y folio. El comando nunca une filas por parecido.
- En `tipos` separa por comas los tipos comprobados: `bautismo`, `matrimonio`, `defuncion`, `confirmacion`, `quinque-libri`, `visita-pastoral` u `otro`. Añade un tipo sacramental a un libro mixto solo si consta que contiene esa serie. `cotejado` es el día de la comprobación (`AAAA-MM-DD`). `fuente` enlaza a la ficha oficial de inventario con `codic` o a la ficha de galería exacta que se cotejó.
- Rellena `galeria` y `imagen_verificada` juntas, con la galería concreta y la vista o folio comprobado (`5`, `003r`). Rellena `indice`, `rotulo_indice` y `folio_indice` juntos solo con evidencia del libro. `indice` apunta al formulario público sin consulta nominal, no a una ficha de persona. No metas nombres, parentescos, datos del árbol, fotos ni transcripciones en este TSV.

Si solo queda el inventario, reúne parroquia y localidad, tipo de acta, año aproximado, clasificación o signatura y, si consta, folio o número de asiento. Para leer el tenor original interesa una imagen o copia íntegra, no un certificado resumido; un certificado puede ser lo adecuado si el trámite lo exige. No pagues por un certificado ni por una búsqueda mientras la imagen abierta o una consulta gratuita cubran tu necesidad. Comprueba con el archivo el alcance, la tarifa y las condiciones antes de encargar nada. La guía no es un aval de un proveedor ni un presupuesto. Para preparar un encargo, consulta la [guía de búsqueda documental](archive-requests.md).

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

## Review a clearer capture of the same original

`gwt-film capture-complement JSON` takes observations of already located images. For example, one scan may show the full date but obscure the parents' names, while a separate capture of the same physical leaf may show both. The tool proposes the latter for rereading. It does not fetch or inspect images, identify an act, accept a reading, or count another independent record.

```json
{
  "schema_version":1,
  "target":{"unit":"UNIT-DEMO","folio":42,"side":"v","entry":"ENTRY-DEMO"},
  "needed":["date","parents"],
  "baseline":{"unit":"UNIT-DEMO","folio":42,"side":"v","entry":"ENTRY-DEMO","capture":"CAP-A",
              "kind":"same-leaf-facsimile","same_original_verified":true,"readable":["date"],
              "sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
  "alternatives":[{"unit":"UNIT-DEMO","folio":42,"side":"v","entry":"ENTRY-DEMO","capture":"CAP-B",
                   "kind":"same-leaf-facsimile","same_original_verified":true,"readable":["date","parents"],
                   "sha256":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}]
}
```

Only attest the same original when the archivist or reader has checked the physical unit, folio, side and act; matching names or numbers alone do not establish it. Use distinct keys for distinct captures; a resize or crop is not a new capture. The digest can come from `images-check`. Identical bytes are not an alternative; conflicting readability claims for identical bytes are left out. Derivative copies and reconstructions never qualify as facsimiles of this leaf. Fields are `date`, `parents`, `spouse`, `place`, `margin`, `signature` and `body`. Only list regions verified as readable, not text thought likely.

This example gives `review-alternative-capture` with `CAP-B` and `parents` to reread. If nothing is missing, provenance fails, or no checked alternative helps, the tool abstains. Only opaque capture IDs and field names are returned; no transcript, path, digest or URL. Valid input returns JSON and exits 0; malformed input exits 2 with no JSON.

## AD37 Touraine: identify one public IIIF view

In the official viewer, select **Partager le média**, then **Copier le lien IIIF**. Pass that manifest URL to `gwt-fetch ad37-iiif URL --vista 1`. The command asks for one public Presentation 3 manifest, validates that the painting and Image Service 3 identify the selected canvas, and prints the viewer link and advertised dimensions. The ordinal is one-based, not a manuscript folio. Keep the archive's notice and call number with your citation.

This is metadata only: no JPEG, crop, login, redirect, retry or fallback. An advertised painting is not a grant to download or republish it. Use the ordinary viewer if the archive offers the download control for that view. A refusal is not proof of an absent record. The public test case was 6NUM6/261/313, Tours Saint-Hilaire, 1724, view 1, with an 18-view manifest. It does not authorize other views or collections.

## gwt-ad41: a single public IIIF view from Loir-et-Cher

A cote can be recorded once with its ark, so the manifest address never has to be copied out of the viewer again: `gwt-ad41 ark --cote DEMO-900/6 --ark vta...` writes the pair into `arks.tsv` (`$GWT_STATE_DIR/arks.tsv`, else the user's state directory, or `--file`), and `gwt-ad41 ark --cote DEMO-900/6` prints that cote's manifest address. One cote keeps one ark: recording the same pair again says `already` and writes nothing, and a different ark for a cote already in the map is a conflict that writes nothing and exits 1. An ark is written as the viewer shows it (`vta...`), and a map row that is not cote, ark and date stops the read instead of sending the reader to another book.

Pass the exact `https://www.archives41.fr/ark:/57457/.../manifest` link from the archive's ordinary viewer. `gwt-ad41 manifest URL` reports the number of canvases; `gwt-ad41 view URL --vista 92` gives the archive, call number, one-based view and the official permalink, without requesting the image. A view number is not a printed folio. The installed dispatcher also accepts `gwt ad41`.

`gwt-ad41 image URL --vista 92 --salida muestra.jpg` writes one bounded JPEG to a new private local file. With `--recorte X,Y,ANCHO,ALTO` it saves that region at native size, up to four million pixels. Coordinates use the image service's dimensions shown by `view`, not the canvas layout. The file result contains the original permalink and the SHA-256 of the saved bytes. Saving images requires the existing `crop` extra (Pillow) to decode the JPEG before writing; the metadata commands need no decoder. The reader does not read an act, transcribe a name, prove kinship or contact Gramps.

`gwt-ad41 views URL` reads the manifest once and lists every view with its label, permalink and full-size image address; a restricted view says why and has no address. A volume can bind loose yearly booklets out of order, so find a year by its booklet cover, never by how far into the volume it should fall. A 403 or 429 stops it.

To turn a box seen on screen into a `--recorte`, `gwt-ad41 caja --caja X,Y,W,H --pantalla X,Y,W,H --tamano 2700x1900` needs where the whole image lies on screen (it may start off screen) and its size from `view`. Each axis gets its own scale, and two scales that differ by more than 1% are warned: the image was not measured whole. No network.

Some units have no manifest (404), only the Image API. `gwt-ad41 info URL.../<unit>_0001.jpg/info.json` gives the size, and with `--ancho-cm` (the width of paper in the picture, measured on the scale or estimated) the pixels per centimetre, to decide before reading whether the unit can certify names or only locate them. `gwt-ad41 count URL` finds the number of views by asking for `info.json` (doubling, then halving; views are assumed to run without gaps), at the same pace as the rest of the tool, so it can take a while; if it stops it prints the `--desde` and `--hasta` to resume with.

`gwt-ad41 url --comuna EXAMPLEVILLE --cote DEMO-900/6 --vue 10` builds the image service address from the call number and the view, with no requests: the unit goes with three digits (`..._900_006`) and the view with four (`_0010`). `--fondo e-depot` (default) or `4e`. Write `--comuna` exactly as the archive's path does. The address is not checked against the archive: add `/info.json` to read it, and use `view` to cite.

**Field note, corrected (28/12).** The service does serve a region at native size, deterministically and without
JavaScript: `.../FRAD041_E_DEPOT_<SERIE>_<UNIDAD>_<VISTA>.jpg/<x>,<y>,<w>,<h>/full/0/default.jpg`, verified on
209/003. What it does not take is a `pct:x,y,w,h` region, and a malformed address answers 404: a 404 here is a
request to fix, not a server that cannot. That is the address `--recorte` builds, so a column or an act is read at
1:1 with `gwt-ad41 image URL --vista N --recorte X,Y,ANCHO,ALTO --salida recorte.jpg`, with the coordinates taken
from the dimensions `view` reports. An earlier version of this note read the 404s as "the region parameter is
ignored and the page is served whole"; that was wrong, and any conclusion drawn from "unreadable at maximum
resolution" should be re-checked against a well-formed region request.

### A 400 or a 404 is first a question about the identifier's level

Team rule from the night of 28/12, after a run of 404s that looked like missing documents: when the viewer
answers 400 or 404, the first thing to check is **the level of the identifier** (fonds, series, parish, cote),
not whether the document exists. A cote is not a path.

The example that settled it: the images of 4 E live under `FRAD041_REGPAROI`, not under `FRAD041_4_E`, and the
cote is written at three digits (`057_020` is 4 E 057/20). The shape that follows from that, with the region
and size the service answers to:

```
.../FRAD041_REGPAROI/<COMUNA>/FRAD041_4_E_057_0NN/FRAD041_4_E_057_0NN_MMMM.jpg/<x>,<y>,<w>,<h>/full/0/default.jpg
```

So: before writing "the archive does not have it", walk the levels once (fonds, series, parish, cote, view) and
say which level the 404 came from. A malformed address answers 404 exactly like a missing document, and the two
are only told apart by fixing the address.

### A 404 with an image is the archive's error picture, not a page

The AD41 viewer answers a 404 with a **256x256 JPEG** of its own, not with an empty body. Any image of exactly
256x256 is that error picture: it is never a page and never a cut. Both readers check it now — `gwt-fetch iiif`
says the archive sent its 256x256 error image and saves nothing, and `gwt-ad41 image` stops with the same reason
before writing a file — so a 404 cannot pass for a small page.

### The municipal fonds share one shape

The municipal `E-depot` series of AD41 uses the same shape for every parish, with region and `size=full` for the
1:1:

```
.../iiif/FRAD041_E_DEPOT/<PARROQUIA>/<COTE>/<COTE>_NNNN.jpg/<x>,<y>,<w>,<h>/full/0/default.jpg
```

Checked on the communes of this list, with the unit each one uses: Almarzo (E-depot 109), Lumbre (007),
Quirell (120), Zorvalo (199), Kalvo (184) and Marvera (228). A complete example with the parish and
the cote spelled out beats a description: change the parish and the cote, keep the rest.

Only the observed AD41 Presentation 2 and same-site Image 2 routes are supported. The manifest and view must positively allow access, and its original-download announcement must identify the same image. Nothing follows redirects, authenticates, requests an alternative image path or retries a refusal. Each command requests at most one manifest and one image. Processes share the existing local request gate for this host (conservative Toolkit caps, not an archive guarantee); 429, server `Retry-After` and recognized challenge pages (including Anubis) are handled by the gate and a restricted or blocked view is never counted as absent. This is local access only: it does not establish rights to republish an image. Confirm the archive's conditions before sharing one. Another archive needs its own verified public example and access rules before adding it.

`gwt-ad41 halves URL --vista N` reads only the manifest and adds `recortes` to the answer of `view`: the `--recorte` boxes of the left and right page of a double page, at native size (`dimensiones_imagen` is the largest the archive announces for that view). A page over the four million pixel limit comes as strips, top to bottom. It splits at the middle: check the gutter on the picture.

## A foliation that is not one folio per image

When two anchors at least 5 folios apart show a rate far from one folio per image, or a rate that changes, `add` and `show` say the folios per image of each stretch. Outside the anchors, `locate` then extrapolates with the measured rate. Anchor near the folio you want.

## `gwt-film fsview`: an address for an ark and an image

`gwt-film fsview --ark 3:1:DEMO-AAAA --image 12 --map arkmap.tsv --tomos tomos.tsv --film DEMO` prints the viewer address, checks that the arkmap gives that ark for that image, and names the volume and waypoint from your `film, first, last, tomo, waypoint` TSV. Nothing is fetched. Exit 1 when it cannot be confirmed.

## `gwt-film folio`: a shared folio map

`gwt-film folio --book DEMO --image 5 --folio 3 --side v --reader ana` notes what you read; `--image 6` alone asks which folios an image shows, `--folio 4 --side r` which image shows a folio. The sheet (`--sheet`, `$GWT_FOLIOS`, `folios.tsv`) is the one `gwt-viewmap` reads, plus who and when; keep it in git. A reading that contradicts an earlier one is refused without `--correct`.

## `gwt-cite fs`: a reference ready to cite

`gwt-cite fs --citation cite.json --map arkmap.tsv --open` takes a Gramps citation whose page or attributes hold the ark and `imagen N` (optionally `xywh=x,y,w,h` and `zoom N`), prints the citation line with the viewer address, and checks it against the arkmap. Exit 1 when it does not resolve. The viewer address does not carry the region or zoom: apply them by hand.

A film can be recorded once with its FamilySearch ark, so the ark is not copied out of the catalogue every time: `gwt-film ark --film DEMO004444232 --ark 3:1:...` writes the pair into `film-arks.tsv` (`$GWT_STATE_DIR/film-arks.tsv`, else the user's state directory, or `--file`), `gwt-film ark --film ...` gives the ark back, and `gwt-film fsview --film ... --image N` builds the viewer address from it. One film keeps one ark: the same pair again says `already`, another ark for the same film is a conflict and writes nothing. The map is not `films.tsv`, which is the anchor log. 

A view also opens from the cote alone, with no ark, no catalogue and no browser: `gwt-ad41 url --cote DEMO-900/6 --comuna ZORVALO --vue 66 --iiif` gives the whole IIIF request (`/full/max/0/default.jpg`). The extension follows the fonds, `.JPG` in the e-depot and `.jpg` in the greffe, because asking with the other one is a 404 that looks like a missing image. Cote numbers do not follow the years: each book is identified by its title page. 
