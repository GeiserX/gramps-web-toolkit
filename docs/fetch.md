---
title: "Download archive images with their source: gwt-fetch"
description: "Save register pages from IIIF archives and Spanish or French portals, with the source URL and checksum of each file, and search the Gaceta and BOE."
---

# gwt-fetch

A research agent that opens a browser to save a register page is slow and leaves no trace of where the file came from. `gwt-fetch` downloads the file straight from the portal and writes one `manifest.tsv` row per file, so every image in your tree can be traced back to its source URL and checksum.

Use Python 3.11 or newer and install `requests` for downloads. The offline commands `coverage`, `viewmap` and `notarial-plan` can run with the standard library. If you install Pillow, `viewmap` can also check image dimensions.

Run [`fetch/gwt-fetch`](https://github.com/GeiserX/gramps-web-toolkit/blob/main/fetch/gwt-fetch) directly or put a symlink on your `PATH`. To use both `gwt fetch` and `gwt-fetch`, install the package with `pipx install gramps-web-toolkit` (see [Getting started](getting-started.md)). The code is in [`fetch/gwt_fetch/`](https://github.com/GeiserX/gramps-web-toolkit/tree/main/fetch/gwt_fetch). Run the tests with `cd fetch && python3 -m pytest`.

`iiif` works with any IIIF archive in any country. `digibib`, `gazeta`, `boe` and `geo` cover Spanish sources only. `europeana` searches every provider in any country; `--provider Hispana` narrows it to Spain.

```
gwt-fetch iiif URL [--pages 1-5,9] [--labels REGEX] [--native] [--region X,Y,W,H] [--out DIR] [--list]
gwt-fetch iiif --image-base URL/info.json [--pages 1-20] [--out DIR] [--list]
gwt-fetch crop IMG [...] (--box x,y,w,h [--from-size WxH] | --grid 2x3 [--overlap 10%] | --half left|right | --frac X,Y,W,H [--of-half left|right]) [--max 1600] [--out DIR]
gwt-fetch digibib URL [--pages ...] [--out DIR] [--list]
gwt-fetch touraine search QUERY [--start N] [--limit N]
gwt-fetch touraine catalogue "<place>" [--per-page 20|40|80] [--max-pages N]
gwt-fetch touraine pages ARK [--pages 1-5,9] [--max N] [--out DIR] [--list]
gwt-fetch murcia pages ID --pages 55-60 [--out DIR] [--list]
gwt-fetch murcia sheet ID --pages 55-114 --out SHEET.jpg [--top 0.2] [--width 300] [--cols 6] [--threads 1]
gwt-fetch murcia letter TABLE.csv BOOK LETTER
gwt-fetch gazeta search (--text WORDS | --title WORDS) [--from YYYY-MM-DD] [--to YYYY-MM-DD] [--limit N]
gwt-fetch gazeta fetch BOE-A-YYYY-N [...] [--out DIR]
gwt-fetch boe search (--text WORDS | --title WORDS) [--from YYYY-MM-DD] [--to YYYY-MM-DD] [--limit N]
gwt-fetch boe fetch BOE-A-YYYY-N [...] [--out DIR]
gwt-fetch names Given/Surname1\ Surname2 [...] [--spell OTHER] [--source gazeta|boe] [--from Y-M-D] [--to Y-M-D] [--out DIR]
gwt-fetch europeana QUERY [--provider any|NAME] [--data-provider NAME] [--country NAME] [--year-from Y] [--year-to Y] [--iiif-only] [--rows N]
gwt-fetch notarial-plan CATALOGUE.json --locality PLACE --from YEAR --to YEAR
gwt-fetch archive-map fuentes.json --sha256 HASH [--territory CODE] [--municipality INE] [--year YEAR] [--level LEVEL] [--agent-json] [--orientation [--context contexto-municipal.json --context-sha256 HASH] [--historical-place LABEL]]
gwt-fetch geo PLACE [...] [--types Municipio,poblacion] [--province NAME] [--limit N]
gwt-fetch geo-fr PLACE [...] [--department CODE] [--insee-code CODE] [--limit N]
gwt-fetch --delay 2 ...   # seconds between requests to one host, default 1
gwt-fetch iiif URL --out DIR --rawstore   # also digibib and gazeta fetch: images go to the bucket
```

## What every download does

- **One row per file** in `DIR/manifest.tsv`: `file`, `label` (the canvas label or document title), `image_url` (the exact URL that served the bytes), `manifest_url` (the manifest or document page), `sha256`, `fetched_at` (UTC).
- **It never overwrites.** Files are written as `*.part` and renamed when complete, so a finished file on disk is always whole. Each write has its own `.part` file, and the folder is locked while a file is put in place and its row is added, so two runs that save into one folder do not share a temp file or lose a manifest row. That lock needs POSIX file locks on the folder: where the system or the file system has none, or the folder may be written but not listed, `gwt-fetch` works without it, and then only one run at a time may save into the folder. A file found on disk with no row gets one only after the manifest is read again under that lock, so a file that another run recorded meanwhile keeps its one row. A file the run downloads gets its row under the same lock that puts the file in place. If you delete a scan and download it again, the manifest keeps the old row and gets a new one with the new checksum: the last row for a file name is the current one. If that second download was cut off before its row, the next run of the same download adds it. A command with another address or label for the same file name leaves the old row, whose checksum then does not match the file: it did not write those bytes.
- **Re-running is resuming.** The same command skips finished files. A finished file without a row (the run died between rename and append) gets its row on the next run. A file listed in the folder's `rawstore.tsv` counts as finished even when it is no longer on disk, so images moved to the bucket are not downloaded again.
- **`--rawstore` keeps images out of the working tree.** After the run, every binary file `gwt-fetch` wrote in `--out` (images, PDF) is uploaded with [gwt-rawstore](rawstore.md) and deleted locally once a `HEAD` confirms the object, its size and its sha256. Text files stay. A file the bucket does not confirm stays on disk, has no `rawstore.tsv` row, and the run exits 1; the next `--rawstore` run tries it again. The bucket settings are gwt-rawstore's, and a missing one stops the run before anything is downloaded.
- **Polite by default.** One request per second per host; a longer `--delay` is kept. Retries on 500, 502, 503 and 504 (and on a dropped connection or a timeout) with backoff, unless a source turns retries off.
- **A refusal stops the run.** HTTP 401, 403 or 429, or any error response that carries `Retry-After`, is never retried: the run stops at once, prints `ArchiveRefused: HTTP <status> on <url>; stopped without retry` and exits 2. Files saved before it stay, so the same command resumes later. Wait at least as long as the archive's `Retry-After` asks (or until it lets you in again) before you run it again, and raise `--delay` if it refused for speed.
- **Identity.** The user agent is `Mozilla/5.0 (compatible; gwt-fetch/0.1; +https://github.com/GeiserX/gramps-web-toolkit)`; Antenati refuses agents that don't start with `Mozilla/5.0`.
- **Exit status.** 0 when everything selected was fetched, 1 when some item failed (each failure is printed with the URLs tried and the HTTP status), 2 on a refusal, a network error or a parse error.

Keep downloads out of the repo. Point `--out` at your research folder or `/tmp`.

## `iiif`: any IIIF manifest, or a viewer URL it knows

Give it a IIIF Presentation manifest URL (v2 or v3), or a viewer URL from a portal below. It downloads each selected canvas through the Image API at `full/max` (the largest size the server allows), falling back to `full/full` on v2 servers and then to the static image named in the manifest.

`--pages` takes 1-based canvas positions (`1-5,9,12-`); `--labels` takes a regular expression matched against the canvas label (`--labels '^pag\. (1|2)$'`). `--list` prints position, label and URL and downloads nothing.

`gwt-fetch iiif URL --pages 2-5 --list --locators` prints a JSON array instead, one item per selected canvas: `index` (1-based), `label`, `canvas_id`, `permalink` (the `ligeoPermalink` some archives put on a canvas, as some AD41 manifests do) and `call_number` (the archive's call number from a Ligeo manifest's `ligeoClasseur.unitid`, such as `3 E 149/12`; empty when absent, longer than 120 characters or not printable). A canvas ID with no scheme or path (`canvas-a`, `libro.7`) is kept as written. An ID with URL or path syntax, and any permalink, is kept only when it is an absolute `http(s)` URL with a host and no credentials, spaces or control characters; anything else is emptied, never followed or repaired. This is not a secret scanner: a URL can still carry an access parameter, so check links before you share them. `--locators` needs `--list` and a Presentation manifest or viewer URL, not `--image-base`. It opens no permalink, downloads no image, creates no folder, and the usual `--list` TSV is unchanged.

`full/max` is not always the native size: Antenati caps it at 10 megapixels. `--native` reads each canvas's `info.json` and asks for `full/<width>,/0/default.jpg` at the width it gives. The run checks the width of the image that comes back, and when the server sent another width (rescaled up or down) it saves nothing for that canvas, prints both widths and exits 1. Read names and dates at native width: a preview is for finding the act, not for reading it. A canvas already saved from `full/max` in the same `--out` folder is kept, and the native file goes beside it as `NNNN_<label>_native.jpg`; a canvas already saved at native width is skipped without a request. With `--list`, `--native` prints each canvas's `info.json` URL.

Before any pixel request, `--native` checks the request against the service's `maxWidth`, `maxHeight` and `maxArea` in `info.json`. A request above one of them fails for that canvas before the image request. A service that gives `maxWidth` without `maxHeight` caps the height at the same value. Use the size the archive offers by default. `--native` is slow on servers that already take seconds per image: use it for the pages you will read, not for whole registers.

### `--region`: read one column, not the whole page

`--region x,y,w,h` (pixels, `1850,500,1850,280`) or `--region pct:x,y,w,h` (percent, `pct:50,0,50,100` for the right half) has the server cut that part of each page. It is a plain IIIF Image API parameter. To read a margin column across a register this is several times less time and bandwidth than whole pages. A canvas served only as a static image has no server to cut it, so it arrives whole. When a canvas has an image service, the static image is never tried as a fallback for a cut: if the cut fails, the canvas is reported as failed. Existing files are not relabelled or replaced; if an older run may have saved a whole image as a cut, check its manifest URL and retry into a new output folder.

The cut is saved beside the whole page as `NNNN_<label>_<region>.jpg`, never over it. The region is written with `-` for each comma and `p` for a decimal point (`pct:0,0,33.3,100` becomes `pct-0-0-33p3-100`), so two different regions never share a file. A name part longer than 64 characters keeps its first 46, then `-h` and 16 hexadecimal characters of a SHA-256 of the whole region; a readable name never holds an `h`, so a shortened name cannot match one. `--list` prints the cut URLs, except with `--image-base` or `--native`: then it prints each page's `info.json` URL, since the cut URL depends on the width read from it. `--region` works with `--image-base` too:

```
gwt-fetch iiif URL --pages 81-150 --region pct:0,0,12,100 --out DIR   # the margin column of every page
```

With `--native` the width check is against the cut's width, so a rescaled cut is still refused. A pixel cut is clipped at the page's right edge. A percent cut can round to either of two widths; the request asks for the smaller one, because asking for the larger would make a server whose cut is the smaller enlarge it.

A region needs four ASCII numbers, with integer pixel values or exact decimal percentages. Width and height must be positive, and a percentage rectangle must stay within the 0–100 bounds. A separate 1,024-character input limit bounds parsing cost before arithmetic (excessive input has its own diagnostic). Decimals and leading zeroes within the limit keep their original spelling in the request. Malformed rectangles are refused before any request; valid pixel rectangles can still be clipped at the page edge.

### `--image-base`: an Image API with no manifest

Some viewers serve a IIIF Image API (`.../info.json`) and no Presentation manifest; French departmental archives are the common case. Their `full/max` and `full/full` can redirect to the HTML viewer, and a width above the native one comes back upscaled without an error. `--image-base` takes the image's base URL or its `info.json` and fetches it at native width, with the same width check as `--native`. Put `{page}` where the page number goes and give `--pages` with an end (`1-20`, not `12-`), since there is no manifest to count the pages:

```
gwt-fetch iiif --image-base 'https://archives.example.fr/iiif/ark:/00000/abc/f{page}/info.json' --pages 10-12 --out /tmp/reg
```

Where the archive pads its page numbers (`f_0007`), write `{page:04}` (or `{page:04d}`), or give `--pad 4` with a plain `{page}`; an explicit width in the URL wins over `--pad`. The width must be 0 to 32 digits; a wider or negative one (`{page:33}`, `{page:-1}`, `--pad 40`) stops before any request or output. Do not fix the zeros in the URL (`f00{page}`): that only works up to page 99. `--pages` without `{page}` in the URL, a range that selects nothing, and `--labels` stop with a message. A padded recipe checked in the field (Archives départementales de Loir-et-Cher):

```
gwt-fetch --delay 4 --stop-on-refusal iiif --image-base 'https://www.archives41.fr/iiif/FRAD041_REGPAROI/MONTOIRE_SUR_LE_LOIR/FRAD041_4_E_149_012//FRAD041_4_E_149_012_{page:04}.jpg/info.json' --pages 81 --out DIR
```

Each file is `NNNN_<last path part>.jpg` (`0010_f10.jpg`), and its row has the `info.json` URL as `manifest_url`. A missing `info.json` fails that page. An access refusal stops the whole run. Passing an `info.json` as the plain URL stops with a message that points here.

| Portal | Works | Viewer URL to manifest |
|---|---|---|
| Portale Antenati (Italy) | IIIF | Use a public manifest provided by the viewer. Respect the size limits published by the archive. |
| Canadiana (Canada, LAC microfilm) | Yes, tested | `https://heritage.canadiana.ca/view/{id}/{page}` becomes `https://heritage.canadiana.ca/iiif/{id}/manifest` (Presentation 3). A reel's manifest is several megabytes. The site's robots.txt asks for 10 seconds between requests, so `gwt-fetch` waits at least that long on a Canadiana run; a longer `--delay` is kept. |
| Memòria Digital de Catalunya (and any CONTENTdm site) | Yes, tested | `https://mdc.csuc.cat/digital/collection/{alias}/id/{id}` becomes `https://mdc.csuc.cat/iiif/2/{alias}:{id}/manifest.json`. Images arrive at native size. |
| Europeana | Yes, tested | `https://www.europeana.eu/{lang}/item/{collection}/{id}` becomes `https://iiif.europeana.eu/presentation/{collection}/{id}/manifest`. When the provider has no Image API, Europeana's manifest points at its own thumbnail proxy (`api.europeana.eu/thumbnail/v2/url.json?uri=...`); `gwt-fetch` takes the original file from `uri` instead. The original can be a PDF. |
| Any Mirador or Universal Viewer link | Yes | A `?manifest=` or `?iiif-content=` parameter is used as the manifest. |
| Biblioteca Virtual de Prensa Histórica (BVPH) | No IIIF; use `digibib` | DIGIBIB viewer, no IIIF endpoint. |
| Biblioteca Virtual de Defensa | No IIIF; use `digibib` | DIGIBIB viewer, no IIIF endpoint. |
| Galiciana, Biblioteca Dixital de Galicia | Needs a browser | `biblioteca.galiciana.gal` answers record pages, viewer pages and image URLs with a JavaScript challenge page, also via Europeana's original-file links. `gwt-fetch` stops with a clear message; it does not solve the challenge. |
| Galiciana, Arquivo Dixital de Galicia | Yes, through `digibib` or Europeana | `arquivo.galiciana.gal/arpadweb` has no challenge; its single-file objects come back as PDF. |
| Biblioteca Digital Hispánica (BNE) | Needs a browser | Stop if the archive refuses scripted requests. |

These archives serve plain manifests that `gwt-fetch iiif` reads as they are; build the URL from the item's id. Each template answered with a manifest in November 2026:

| Archive | Manifest URL |
|---|---|
| Riksarkivet (Sweden) | `https://lbiiif.riksarkivet.se/arkis!{bildid}/manifest` |
| ANNO, Austrian National Library newspapers | `https://iiif.onb.ac.at/presentation/ANNO/{code}{yyyymmdd}/manifest/` |
| Bayerische Staatsbibliothek (digitale-sammlungen) | `https://api.digitale-sammlungen.de/iiif/presentation/v2/{bsb_id}/manifest` |
| National Diet Library (Japan) | `https://dl.ndl.go.jp/api/iiif/{pid}/manifest.json` |
| Internet Archive | `https://iiif.archive.org/iiif/{identifier}/manifest.json` |
| Archives départementales de Loir-et-Cher (AD41, France) | `https://www.archives41.fr/ark:/57457/{ark}/manifest` |

For AD37 and AD41, `iiif` sends the archive's home page as the `Referer` on manifest and image requests. This also applies to `--image-base`.

For public AD41 manifests, `--list` gives the canvas table and `--region` selects a column. The optional `--stop-on-refusal` flag before `iiif` preserves the default behavior. A refusal or an HTML response in place of an image stops the batch. Files already verified and their manifest rows remain.

AD41 runs on Ligeo, which writes its reuse terms into the manifest. When a manifest has a `ligeoReUseProfil`, or any view has a `ligeo` field, `gwt-fetch iiif` downloads a view only when the manifest says `"ligeoReUseProfil": {"manifestDownloadable": true}` and the view says `"ligeoRestrictedAccess": false`. A missing or malformed term counts as no permission. Each refused view gets a line on stderr and no request, not even for a `--region` cut. Unlike an HTTP refusal, which stops the batch, the other views still download, and the run exits 1. `--list` and `--locators` still show every view. `--image-base` reads no manifest, so it cannot check these terms: use it only for a view the manifest allows.

### Selecting pages in an Italian register

- A canvas label is only `pag. N`. To find an act, list the canvases (`--list`), fetch a few pages around the estimate into `/tmp`, read the «Num. d'ordine» on each, then fetch just the right page into your research folder.

## `touraine`: civil registers of Indre-et-Loire (AD37)

`archives.touraine.fr` serves its digitised civil registers (cotes `6NUM...`) without a browser. `search` lists registers and `pages` lists or downloads their images. It is read only and keeps to one request a second whatever `--delay` says.

```
gwt-fetch touraine search "Commune 1793-1802"      # ark, title, dates, cote (80 results a page, --start for the next)
gwt-fetch touraine search --table "Commune naissances" --page 1   # table mode sorted by cote: ark, cote, date, place, kind, medias, title
gwt-fetch touraine catalogue "Exampleville"        # year and cote, with source provenance; mocked fixtures only so far
gwt-fetch touraine pages ARK --list                # page number, page URL, page uuid
gwt-fetch touraine pages ARK --pages 40-44 --out /tmp/reg
```

- `pages` uses 1-based image ordinals: image 1 is API index 0. The API uses inclusive zero-based ranges and may return a list for the first range or an object keyed by index for later ranges. Requested page ranges are clipped to the available ordinals before enumeration. These ordinals are not manuscript folio labels or proof of historical `vNNN` citations. Compare the exact image UUID before citing. Older downloads made before this correction omitted the first image and had shifted `pNNNN` filenames; do not reuse those filenames as view evidence or silently relabel old manifests.
- `search --table` asks for the site's table mode sorted by cote (`mode=table`, `sort=referencecode_asc`), 20, 40 or 80 rows a page (`--per-page`, `--page` from 1; the stderr line names the next page). The ark and the cote stand in the same row, so the registers of one place are listed in cote order without opening each record. The site's own `-` for an empty cell becomes an empty cell; any other cell starting with `=`, `+`, `-` or `@` gets a leading quote. `--start` and `--limit` belong to the list mode and are refused with `--table`, as are `--page` and `--per-page` without it, whatever their value, even the default one (exit 2, before any request). In list mode `--limit` must be nonnegative; 0 prints only the header. A result count above 10 000 is shown as such by the site, so narrow the query.
- `catalogue "<place>"` follows the same table search from page 1, with 20 rows requested per page by default. It sends the place as a query value unchanged, including a leading `=`. Output is TSV sorted by numeric year, cote and ARK: `year`, `cote`, `ark`, `date`, `place`, `kind`, `medias`, `title`, `conflict`, `query`, `record_url`, `source_url`, `source_page`, `source_row`. Each register has a row for each year of its inclusive range; unknown dates have one `year=unknown` row. Rows are emitted in that order without holding the full register-by-year expansion in memory. Source page and row are 1-based; the source URL includes the query and pagination parameters. If a row repeats, the catalogue keeps its first source location and finishes reading that page before it stops. It reports incomplete pagination. The catalogue keeps and flags both records when different ARKs share a cote. Different metadata for one ARK also flags a conflict. All TSV cells have whitespace flattened and leading spreadsheet formula characters quoted.
- Catalogue completeness is currently **UNKNOWN**: this repository has no captured positive terminal-page contract for Touraine. Certification would require the expected complete site layout/structure together with a site-owned terminal/no-results marker established by captured source fixtures. Neither an empty (or header-only) `results-table`, nor absence of a `next` relation or known challenge wording proves completion. No live-site marker has been guessed. The parser stops at an empty table, retains earlier rows and provenance, and gives the missing contract as its incomplete reason. **All catalogue gap claims are withheld**, with exit 1, `pagination=incomplete`, `completeness=UNKNOWN`, `coverage=incomplete`, and no `uncovered=` output.
- Every table row must be a parsed record, its recognised following context row, or a header containing only header cells. Unrecognised or partly parsed tables, next links on empty tables, repeated rows, transport errors and refusals stop collection with a reason and retain previous rows. After a short page of new records, the catalogue requests the next page. `--max-pages` is a request ceiling from 1 to 100 (default 100), including the terminal-page candidate; reaching it leaves pagination incomplete. `--per-page` accepts 20, 40 or 80. Blank places and invalid options exit 2 before any request. Requests use the shared host pacing, follow no redirects and retry no refusals.
- Coverage also requires a nonempty result set whose dates are all exact four-digit ASCII years or ascending inclusive ranges (`1700-1702`, also with an en dash), present cotes, no conflicts, and explicit row `Lieu` metadata establishing one place throughout. Place identity uses Unicode NFC, case folding and collapsed whitespace only; accents, punctuation and spelling differences remain significant. Missing or mixed places, list separators or conjunctions, repeated place labels, line breaks or multiple place links withhold gaps. Query text and titles never establish place scope. Unknown or approximate dates withhold gaps. These checks remain necessary even if a terminal-page contract is established later; they do not prove survival, digitisation, every record type's coverage, or anything outside the returned dated span.
- Validation is **offline parser proof, not actual archive compatibility**. Existing Touraine table snippets are invented and do not capture a legitimate complete terminal page. Earlier positive tests incorrectly certified synthetic empty tables; that oracle was unsafe because denial and challenge pages can contain the same table. Independent denial-title, non-English human-challenge, reCAPTCHA-widget and unmarked-empty-table cases now all withhold gaps while preserving rows/provenance. No terminal positive control was added without source evidence. Date-union and explicit-place guard unit tests use an assumed completeness input solely to exercise those guards; they do not establish parser completion. No archive was fetched.

## `murcia`: demographic registers of Murcia city archive

`archivo.murcia.es` serves the page images of the Registros demográficos de Murcia (1841 to about 1880) without a session, at `https://archivo.murcia.es/fondos/pdf.raw?query=id:"00<id>"&page=<n>&jpeg=true`. Each book has an index of first names, and the letter you want sits in a different place in each book. Opening every page to find it is slow; a contact sheet is not. `pages` and `sheet` take a book ID of four to ten ASCII digits (`0`–`9`) and pad it to ten digits.

- `murcia pages ID --pages 55-60` downloads up to 200 pages per run. Both `pages` and `sheet` take at most 200 distinct pages: overlapping ranges count each page once, in the order first asked, and a larger selection is refused before any request or output file is opened. Each finished page gets a manifest row and is skipped on resume. A redirect, a refusal or an unexpected non-image response stops the run. Missing pages (404 or 504), empty images, the archive’s 31,251-byte error notice and scans identical to the preceding saved page get `--page-retries` extra rounds (default 2) with `--retry-wait` seconds between rounds (finite and 0 or more, default 10). Pages still missing are listed and the run exits 1. When two pages in a row are missing, the archive repeats the same scan for both: the second is compared with the scan the first one repeated, so it is a gap too and is not saved as a page.
- `murcia sheet ID --pages 55-114 --out sheet.jpg` writes one JPEG: the top fifth of every page, scaled to 300 pixels wide, six tiles a row, the page number in red. The letter headers and the point where the index turns into acts are readable on it. Open only the pages of your letter afterwards, two side by side. It needs Pillow. Downloads run one at a time. The only accepted value for `--threads` is 1.
- `murcia letter TABLE.csv RD1031 S` prints where a letter starts from a table you keep, with the columns `libro_RD,id_pdf_raw,letra,pagina_inicio,paginas_indice_letra`. A book or letter that is not in the table exits 1 and tells you to sweep it with `sheet` and add a row. The table is yours: the tool never writes it.

Exit status follows the rest of `gwt-fetch`: 0 when everything asked was done, 1 when a page failed.

## `viewmap`: check for refused views and blank pages

Run `viewmap` before you read a register. It checks local files offline. An archive may have sent an error page or a challenge image in place of a scan. Blank endpapers and printed cards also tend to be smaller than pages with writing.

```
gwt-fetch viewmap --folder /tmp/reg                 # table on stdout, count on stderr
gwt-fetch viewmap --folder /tmp/reg --threshold 0.4 --write   # also saves viewmap.tsv in the folder
```

The TSV columns are `file`, `bytes`, `ratio_to_median` and `flag`. The ratio is the file size divided by the folder median, to three decimal places. The command reports separate counts on stderr and prints the refusal count when it finds any.

- `refused` means the file looks like HTML or plain text in the first 256 bytes. With Pillow, the same flag covers possible challenge images up to 64,000 bytes and 320 pixels on the longer side. The shorter side must measure at least 90% of the longer side.
- `suspect_blank` means the ratio falls below `--threshold` (default 0.55) and the file has no refusal flag. A ratio equal to the threshold passes.
- When more than half the files are empty, the median is zero. Empty files get `suspect_blank`. Other files have a blank ratio and keep any `refused` flag.

Check each flagged view before you report a range as read. A small scan can contain faint writing, and ink from the other side can make a blank page look full. Use `coverage` to record what you read.

If `manifest.tsv` lists files, `viewmap` uses those names. Otherwise it checks every file with a supported extension, in any letter case (`.jpg`, `.jpeg`, `.jp2`, `.png`, `.tif`, `.gif`, `.webp`, `.pdf`). It skips missing files, unsupported extensions, duplicate names and paths such as `../x.jpg`, `sub/x.jpg` or absolute paths. The report preserves each file name. Use a TSV reader that understands quoted fields, since names can contain tabs, line breaks or quotes.

Use a trusted folder and keep the output private. The TSV and stdout can contain private file names. Import names into spreadsheets as text to prevent the spreadsheet from running them as formulas.

By default the command writes to stdout and creates no file. With `--write`, it also saves `viewmap.tsv` with mode `0600` and refuses a link at that path. The CLI writes the same UTF-8 bytes to both outputs regardless of terminal encoding. A missing folder or a read or write error gives exit code 2. Error messages omit local paths. If stdout fails after the CLI saves the report, the file stays in place and the CLI reports the error.

## `coverage`: which views of a register a sweep read

Some portals show every view as a double page, and the views are consecutive. A sweep that opens only the odd views, or the first of each pair, reads half of the register and raises no error. `coverage` is offline: it reads numbers, never a page.

```
gwt-fetch coverage 240 --read 1-100,150,200-       # views read by hand
gwt-fetch coverage 240 --dir /tmp/reg              # files named NNNN_label.jpg count as that view
```

- It prints how many views were read, which ranges are missing, and a warning when every missing view is even (or odd) and every other one was read.
- Exit 0 when every view was read, 1 when some are missing, 2 for a bad number, a view outside `1-total`, a backwards range or no `--read`/`--dir`.
- `--dir` counts only non-empty files whose name starts with four or more digits and an underscore, leaving out the downloader's `.part` files. It does not check that a file is a complete image.

## `notarial-plan`: local catalogue research chain

Plan which supplied catalogue entries to consult for a locality and an inclusive year period. This command reads one local JSON file and prints one JSON object to stdout. It never constructs a network client, follows an archive reference, fetches an image, writes a file, or touches a tree. It works for any country; the input must be user-supplied public catalogue metadata, without family, customer or secret data.

From a checkout, the invented fixture can be used directly:

```bash
fetch/gwt-fetch notarial-plan fetch/tests/data/notarial_catalogue.json \
  --locality Villaejemplo --from 1800 --to 1806
```

The file has this shape (all names and references here are invented):

```json
{
  "format": "gwt-notarial-catalogue/1",
  "entries": [
    {
      "id": "CAT-A",
      "locality": "Villaejemplo",
      "notary": "NotarioEjemplo",
      "office": "OfficeAlfa",
      "archive_ref": "ArchivoEjemplo/REF-A",
      "cote": "COTE-A",
      "start": 1798,
      "end": 1802,
      "certainty": "exact"
    }
  ]
}
```

Every entry requires a unique nonblank `id`, nonblank `locality`, `notary`, `office`, `archive_ref` and `cote`, both date keys, and `certainty` (`exact` or `uncertain`). Years are integers from 1 to 9999, inclusive; an unknown endpoint is `null`. Optional `date_text` preserves a literal catalogue date such as `about 1803-1805`. Mark approximate, estimated or disputed dates `uncertain`; text is never parsed into exact coverage. Reversed ranges, duplicate IDs, missing references and malformed values exit 2 without a partial plan. An empty entries list is valid.

Only whole locality names match, ignoring case, accents and outer whitespace through the existing place helper, with the shared Unicode-preserving normalizer guarding letters the Spanish helper drops. There is no fuzzy, nearby-place or jurisdiction inference. For places sharing a name, supply distinct qualified locality labels and query the intended one. Office identity comes only from the supplied `office` value: no succession, transfer, continuity or same-name identity is inferred. Each row stays separate with its original metadata; two entries naming the same notary in OfficeAlfa and OfficeBeta remain two candidates.

The complete fixture supplies these entries:

| ID | Office | Inclusive dates | Certainty | Archive reference | Cote |
|---|---|---|---|---|---|
| CAT-A | OfficeAlfa | 1798–1802 | exact | ArchivoEjemplo/REF-A | COTE-A |
| CAT-B | OfficeBeta | 1802–1803 | exact | ArchivoEjemplo/REF-B | COTE-B |
| CAT-C | OfficeAlfa | 1805–1810 | exact | ArchivoEjemplo/REF-C | COTE-C |
| CAT-U | OfficeBeta | about 1803–1805 | uncertain | ArchivoEjemplo/REF-U | COTE-U |

For 1800–1806, `chain` orders CAT-A (1800–1802), CAT-B (1802–1803), CAT-C (1805–1806), then CAT-U (unknown search period). Exact rows entirely outside the requested period are omitted. Uncertain or partly undated rows for the locality remain candidates requiring date verification, even when their tentative bounds are outside the period; those bounds cannot safely exclude them.

`catalogue_coverage` is `1800-1803,1805-1806`; `catalogue_gaps` is `1804`. Both reuse the existing inclusive-range helpers. `overlaps` identifies 1802 with CAT-A and CAT-B; adjacent overlap segments combine only when their catalogue IDs agree. `unknown_coverage` lists CAT-U, whose tentative dates never fill 1804. Gaps are years without exact coverage in the supplied metadata, not evidence that records were lost or never existed. With no matching entries, the entire period is a catalogue gap.

Every chain entry has `status: "candidate"`, its clipped `search_period` (or `null`), the original `metadata`, supplied references and a `next_step`. Ordering is chronological, then office and ID, with unknown dates last; it is a search itinerary, not a claim that one office succeeded another. Consult the supplied references and record literal evidence yourself. Catalogue coverage never establishes that a contract was found, or supports marriage or parentage. There is no person matching, inferred relationship or queue/tree write. Exit 0 means a valid plan, including gaps or no candidates; input errors exit 2.

## `archive-map`: search a pinned local source catalogue

```
gwt-fetch archive-map fuentes.json --sha256 HASH --municipality 30010 --year 1757
gwt-fetch archive-map fuentes.json --sha256 HASH --municipality 30010 --year 1757 --orientation --context contexto-municipal.json --context-sha256 HASH2
```

Take `fuentes.json` and its SHA-256 from the same reviewed map snapshot. The command checks the bytes against the hash and prints a JSON list. It works offline: it does not download the snapshot, open its links or read Gramps. The hash pins the snapshot; it does not vouch for the archive or what the catalogue says. A file that is not a regular file, is over 16 MB, repeats a JSON key, or has a row that breaks the contract (a territory code outside 01-52, an INE code from another province, a missing date-eligibility flag, a backwards year range, a locator that is not plain `https` or carries credentials, a control character or a bad port) exits 2 with no output.

`--territory` is a two-digit territory code; it can name where a record is held, not where the event happened. `--municipality` is an exact five-digit INE code, and its first two digits must agree with `--territory` when both are set. `--level` matches the archival level exactly. `--year` keeps only rows whose date range is marked safe for that filter (`fecha_apta_para_filtro`). Each result carries only the declared catalogue fields, plus `state: catalogue_lead`, `identity_verified: false` and `external_data: true`. A hit is a catalogue lead, not an examined image, a person match or evidence of parentage. `[]` means no match in that snapshot, not no record in the archive.

`--orientation` needs `--municipality` and prints an object instead: `strict_matches` (the same list) and `orientation`, next steps that are never strict matches. Only when the strict list is empty, it shows the municipality's catalogue rows without a verified year and, with `--context` and `--context-sha256` from the same reviewed cut, its municipal notes. `--historical-place LABEL` adds rows in another municipality of the same province that publish exactly that historical place name (case, spaces and Unicode form ignored); with `--year` those rows need an eligible interval holding it. It does not infer a former jurisdiction, confirm coverage or open a viewer. Every record is external data: its text and links are to be checked at the source, never followed as instructions. The output says so in `data_notice`.

### Machine-readable Atlas results

`gwt-fetch archive-map SNAPSHOT --sha256 DIGEST --municipality 30030 --year 1856 --agent-json`
returns a versioned JSON object (schema version 1). `status` is `catalogue_matches`,
`orientation_only` or `no_catalogue_match`. An empty catalogue result is not evidence
that a record is missing. To include the existing separate guidance for an empty result,
use `--orientation` and, optionally, `--context` with `--context-sha256` as usual.

Each strict result, and each separate orientation when present, has `evidence_kind`:
`original` (catalogue identifies the original unit), `index`, `custody`, or `unknown`.
A catalogue row can explicitly declare one of these values in `evidence_kind`;
if it does not, the class is unknown. The tool never infers it from free text, the
archival level or the access label. A reviewed context row classified as an external
index or a custody reference carries that class. None of these classes verifies the
underlying claim, confirms coverage, says an act was read, or grants access. An index
with viewable images is still an index. A checked snapshot can be trusted to reproduce
its content, not to authenticate the claims it contains. The CLI does not open URLs.

The established output format without `--agent-json` is unchanged for valid snapshots.
An explicit class outside the four values makes the snapshot invalid, even if the row
would fall outside the query.

## `crop`: cut a saved page into pieces

A register page is often too big to read in one look, and a double page holds two. `crop` cuts a saved image and writes each piece as a JPEG beside it:

- `--box x,y,w,h` cuts one box, in the image's pixels. With `--from-size WxH` the box was measured on a preview of that size and is scaled to the real image. A box that reaches past the edge is refused.
- `--frac x,y,w,h` cuts one box given as fractions of the image (0 to 1), e.g. `0.1,0.4,0.5,0.2`. With `--of-half left|right` the fractions are measured on that half of a double page. A box that rounds to less than one pixel wide or high is refused.
- `--grid 2x3` cuts 2 columns by 3 rows. `--overlap 10%` makes each tile reach 10% of its size into its neighbours, so a line on a tile edge is whole in one of them.
- `--half left|right` cuts the left or right half of a double page.
- `--frac X,Y,W,H` cuts a box given as fractions of the image (0 to 1), so a reader who sees a doubtful word a third of the way down needs no pixel arithmetic: `--frac 0.1,0.33,0.5,0.1`. With `--of-half left|right` the fractions are measured on that half of a double page, and the manifest row still names the box in the source image's pixels.
- `--max 1600` shrinks each piece so its longest side is at most 1600 px. Leave it out to keep native pixels.

`--from-size` without `--box`, `--of-half` without `--frac`, and `--overlap` without `--grid`, are refused rather than ignored.

```
$ gwt-fetch crop /tmp/reg/0012_f12.jpg --grid 2x3 --overlap 10%
/tmp/reg/0012_f12_grid2x3-r1c1.jpg
...
```

Pieces are named `<original>_box-x-y-w-h.jpg`, `<original>_frac-x-y-w-h.jpg` (the box `--frac` resolves to, in the original's pixels), `<original>_grid2x3-r1c2.jpg` or `<original>_left.jpg`. Each gets a row in the same folder's `manifest.tsv`, with the same columns as a download: `label` is `crop x,y,w,h of <original> sha256:<original's sha256>`, `image_url` is the original's URL from its own row (or its file name) with `#xywh=x,y,w,h` in the original's pixels, and `manifest_url` is the original's. Cropping a piece again keeps one `#xywh=` on the original: the new box is moved and scaled (after `--max`) into the original's pixels. Like a download, a piece is never overwritten, and re-running skips finished ones. If that folder's `manifest.tsv` was written by another tool (other columns), `crop` refuses to add to it; `--out DIR` writes the pieces and their rows to another folder, and `image_url` then names the original by its path from there.

`crop` needs Pillow: `pipx install 'gramps-web-toolkit[crop]'`, or `pip install Pillow` beside a clone. Without it, `crop` prints how to install it and exits 2.

## `digibib`: DIGIBIB viewers without IIIF

DIGIBÍS's DIGIBIB runs BVPH, the Biblioteca Virtual de Defensa, Galiciana and many regional digital libraries. None of these installs serve IIIF. The viewer URL is `.../catalogo_imagenes/grupo.do?path=N`. Each page view (`&presentacion=pagina&posicion=K`) names one image as `imagen_id.do?idImagen=M`, and that URL with `&formato=jpg` returns the full JPEG. `gwt-fetch digibib` walks those page views. When the object is a single file, `grupo.do` serves the file itself (often a PDF); it is saved as `0001_document.pdf`.

Tested: Biblioteca Virtual de Defensa (`grupo.do?path=359360`, 17 pages, 3764×2443 JPEGs), BVPH (`grupo.do?path=1000178404`, 72 pages), Galiciana Arquivo Dixital (`grupo.do?path=264703`, one PDF).

A 429 from a Spanish digital library stops the run. Respect the site’s waiting period and access rules.

## `gazeta`: the historical Gaceta de Madrid

The BOE open data API (`/datosabiertos/api/`) covers consolidated legislation and the modern BOE and BORME summaries only, with no endpoint for the «Gazeta» colección histórica (1661-1959). `gwt-fetch` therefore uses the public pages, whose URLs are stable:

- Search: `GET https://www.boe.es/buscar/gazeta.php` with the form's own fields as query parameters. Each field is a `campo[i]`/`dato[i]` pair, joined by `operador[i]` (`and`, `or`, `not`):

  | Field | `campo[i]` | `dato[i]` | gwt-fetch flag |
  |---|---|---|---|
  | Full text | `campo[4]=DOC` | words; wrap a phrase in double quotes | `--text` |
  | Title | `campo[1]=TITULOS` | words | `--title` |
  | Gazette title | `campo[6]=GAZ.ID` | 7 = Gaceta de Madrid, 4 = Gaceta de la República, 8 = BOE, and 12 more in the form | `--gazette` |
  | Publication date | `campo[8]=FPU` | `dato[8][0]` and `dato[8][1]`, `YYYY-MM-DD`, 1661-01-01 to 1959-12-31 | `--from`, `--to` |
  | Also | `campo[0]=ID_HIST`, `campo[2]=RNG.ID`, `campo[3]=DEM.ID`, `campo[7]=NBO` | rank, department, issue number (`n/aaaa`) | not exposed |

  Plus `page_hits` (only 50, 200, 500, 1000 or 2000), `sort_field[0]=FPU`, `sort_order[0]=asc` and `accion=Buscar`. Results are `<li class="resultado-busqueda">` blocks with the title, «núm. N, de DD/MM/AAAA, página(s) P», the department and the item PDF with its reference. The output is TSV: `ref`, `date`, `gazette`, `number`, `page`, `department`, `title`, `pdf_url`, `issue`, `issue_pdf`. The site returns at most 2000 hits per search; narrow the dates for more. `--from` and `--to` must be real dates written `YYYY-MM-DD`: the form returns nothing for any other value, so the command refuses it before any request (exit 2). When the site answers with its error box, the command says so and exits 2: that is not a result of 0.
- Whole issue: for the Gaceta de Madrid, `issue` is `GMD-{year}-{number}` and `issue_pdf` is `https://www.boe.es/gazeta/dias/{YYYY}/{MM}/{DD}/pdfs/GMD-{year}-{number}.pdf`, with the number unpadded (`GMD-1870-40`, not `-040`).
- Document by reference: `https://www.boe.es/buscar/doc.php?id=BOE-A-1870-1111` (title, «Publicado en», a link to the PDF).
- PDF: `https://www.boe.es/datos/pdfs/BOE//{year}/{issue:03}/A{first:05}-{last:05}.pdf`, the scanned page or pages of the original issue.

Traps we hit with real searches:

- `--text Surname1 Surname2` matches the two words anywhere in the item, so a two-surname search returns several times more hits than it should, mostly noise. `--text '"Surname1 Surname2"'` is the phrase, and returns the same hits the BOE search form returns in a browser.
- References are not all `BOE-A-`: `BOE-I-1892-51060` and `BOE-B-1957-12194` came back from the same search. `gazeta fetch` takes any `BOE-<letter>-<year>-<n>`.
- An item's title can hide what matters. `BOE-A-1864-10018` is titled «Gobierno de la provincia de Zaragoza. Registro de la Propiedad de Yeste.», yet its two pages are a long list of farms in Moratalla and Nerpio with every owner's name. The full-text search finds such names; the title never would. Read the PDF before you call a hit a homonym.
- The search does not index the annexes «Anuncios, avisos y Administración de Justicia» of many years. For those, download the whole issue (`issue_pdf`) and search its text.

To rank the acts that name one person as `gwt-rank` mentions, with a verdict from the birth year and the parents, use [`gwt-read boe search`](read.md#boe-and-gaceta-de-madrid).

`gazeta fetch REF` saves `REF.pdf` and `REF_text.txt`. The text is the HTML text when the BOE has transcribed it. Otherwise it is the PDF's own OCR layer through `pdftotext` (poppler), when that is installed. That OCR is rough on 19th-century type but good enough to search.

```
$ gwt-fetch gazeta search --text Betanzos --from 1890-01-01 --to 1890-03-31 --limit 3
ref	date	gazette	number	page	department	title	pdf_url
BOE-A-1890-676	1890-02-02	Gaceta de Madrid	33	325	Ministerio de la Gobernación	Estación Central de Telégrafos.- Telegramas recibidos ...	https://www.boe.es/datos/pdfs/BOE//1890/033/A00325-00325.pdf
$ gwt-fetch gazeta fetch BOE-A-1890-676 --out research/raw/fuentes/gaceta
```

## `boe`: the modern BOE, 1960 onwards

`gazeta` stops at 1959. From 1960 the BOE has its own search form, `GET https://www.boe.es/buscar/boe.php`, with a different result layout. `boe search` drives it and prints one TSV row per hit: `ref`, `date`, `number`, `department`, `title`, `doc_url`. `--text` takes words, or a phrase in double quotes; `--from` and `--to` take `YYYY-MM-DD`; `--limit` is rounded up to 50, 200, 500, 1000 or 2000 hits per request.

- The form rejects a request that leaves out fields ("los valores de búsqueda enviados son incorrectos"). `boe search` sends all of them, empty ones included, and the origin boxes `dato[0][1..5]` and `dato[0][T]`. A URL built by hand with only the text field fails.
- The full-text field is `campo[3]=DOC`, the title is `campo[1]=TITULOS`, the date range is `campo[6]=FPU` with `dato[6][0]` and `dato[6][1]` in `YYYY-MM-DD`. A `DD/MM/YYYY` range returns nothing, so `boe search` refuses any other form (and a date that does not exist, a range that ends before it starts, a `--limit` outside 1-2000, a blank `--text` or `--title`, digits that are not ASCII) with exit 2 before it asks the site. When the form answers 200 with its error box ("Los valores de búsqueda enviados son incorrectos"), `boe search` exits 2 with a message; it never reports that as 0 results.
- The search ignores accents: `Garcia` and `García` return the same hits.
- Some items (section B notices) come back with an empty `department` and `title`. The reference and date are still right.
- `boe fetch REF` is `gazeta fetch REF`. A modern document page marks its PDF `puntoPDF2`, and `gazeta fetch` now reads both markings. Many items say «Texto no disponible» and carry only the PDF; the text then comes from `pdftotext`.

```
$ gwt-fetch boe search --text '"Surname1 Surname2, Name"' --from 1975-01-01
$ gwt-fetch boe fetch BOE-A-1978-478 --out research/raw/fuentes/boe
```

## `names`: one person, every spelling, both collections

`names` is the search a person-first researcher repeats by hand: one person, the spellings of the surname, the Gaceta and the modern BOE. Write each person as `Given/Surname1 Surname2`; add `--spell` for another spelling of the first surname (the search already ignores accents, so `Garcia` and `García` are one query).

For every spelling it searches the two orders the gazettes print names in, `"Given Sur1 Sur2"` and `"Sur1 Sur2, Given"`, in `gazeta` and `boe`, merges the hits by reference, downloads each item (PDF and text, as `gazeta fetch` does) and prints the words around the match. Columns: `person`, `ref`, `date`, `source`, `query`, `context`.

- When locating a name in OCR text, `names` ignores accents but treats `ñ` and `n` as distinct letters. The excerpt keeps the original spelling even when the OCR stores accents as separate characters.
- A hit says that the words occur in the item. `context` is the text around the first place the whole given name stands next to the full surname, in either order (`Given Sur1 Sur2` or `Sur1 Sur2, Given`), matching whole words only: `Juanita` is not `Juan` and `Ejemplote` is not `Ejemplo`. `(given name not adjacent)` means the full surname appears but not next to that given name; `(surname not in the OCR text: open the PDF)` means the OCR missed it, so read the page. None of this proves kinship; the command says so on every run.
- If the OCR text has moved to rawstore and is no longer local, the hit remains in the TSV with `(no text: open the PDF)`. The command does not retrieve the stored OCR to generate the snippet.
- A common name returns many items. Narrow with `--from` and `--to` rather than reading all of them.
- Search a person only when the tree already treats them as dead. The command does not check.
- Bad arguments (a person without `/`, a date that is not `YYYY-MM-DD` or does not exist, `--from` after `--to`, `--limit` outside 1-2000, an empty `--spell`) exit 2 before any request. A failed download exits 1. Every TSV cell is one line.

```
$ gwt-fetch names 'Given/Surname1 Surname2' --spell Surnameone --from 1940-01-01 --to 1946-12-31 --out research/raw/fuentes/boe
```

## `variants`: offline surname search suggestions

`gwt-fetch variants --surname Alfa` prints one literal spelling per line, unique and
sorted by Unicode code point, always preserving the original exactly. Without
`--file` or `--rules`, even an unknown surname returns only the original. No default
file is read. This command makes no requests and creates no HTTP client.

Pass `--file variants.json` to read a local UTF-8 JSON object. Keys match exactly,
including accents and case; values are lists of literal spellings. This invented
example is also in `fetch/variants.example.json` in the source checkout:

```json
{
  "Alfa": ["Alfa", "Alpha", "Alfha"],
  "Beta": ["Beta", "Bheta"]
}
```

```text
gwt-fetch variants --surname Alfa --file variants.json
Alfa
Alfha
Alpha
```

Duplicate spellings, blank spellings and empty lists warn on stderr; duplicates and
blank spellings are ignored. Missing/unreadable files, invalid JSON, duplicate JSON
keys, invalid entry types and invalid surnames exit 2 with no stdout. Files are
limited to 1 MiB. Input surnames, config keys and nonblank config spellings must be
1–128 characters, without control characters or line separators. Empty or
whitespace-only `--surname` exits 2. No spelling is evaluated as code or shell text.
An apostrophe such as in `D'Alfa` is literal; pass it as a quoted shell argument,
for example `--surname "D'Alfa"`.

`--rules` explicitly enables these heuristic ASCII substitutions in both directions:

- `s` ↔ `z`, `c` ↔ `s`, `ph` ↔ `f`, `y` ↔ `i`.
- Double a single ASCII consonant (`bcdfghjklmnpqrstvwxyz`), or shorten an adjacent
  doubled consonant. A consonant already next to the same letter is not doubled.

Each suggestion makes **one edit at one position in the original**. Rules never
process their own output or configured spellings. There are at most `1 + 6*n`
rule spellings for an input of `n` characters (at most 769 including the original);
configured spellings are added separately. Rule output may be one character longer
than the input limit. Uppercase and initial capitals are retained; accented letters
and punctuation are not substituted. For example, `Besa --rules` includes `Besa`,
`Beza` and `Bessa`, but does not combine edits to produce `Bbeza` or `Bezza`.

`--regex` replaces the list with one Python regex: `(?i)(?:alfa|alfha|alpha)` for
the config example. Every alternative is escaped with `re.escape`, so `.`, `*`,
`[`, `|`, backslashes and all other regex metacharacters in a surname remain literal.
`(?i)` supplies case-insensitive matching. **Regex alone does not fold accents**:
apply the existing `gwt_fetch.names.fold` helper to the text first (NFKD
normalization, lowercase, remove combining marks). That also handles decomposed
accents. For example, within Python:

```python
import re
from gwt_fetch.names import fold

pattern = re.compile(r"(?i)(?:alfa|alfha|alpha)")  # literal CLI output
assert pattern.fullmatch(fold("ÁLFA"))
```

Use `fullmatch` for a whole surname or `search` for occurrences within text; the
pattern adds no word boundaries. Do not pass regex output through shell `eval`.
Plain output retains the original accents and case. Every successful run reminds
the caller on stderr: these are **search suggestions only, never identity or merge
evidence**. There is no catalogue or ledger integration.

## `europeana`: Spanish records with a manifest

The Europeana Search API needs a free key: get one at https://pro.europeana.eu/pages/get-api and `export EUROPEANA_KEY=...`. Without a key, the command prints a message and exits 0, so pipelines carry on. An error message never shows the key: the value after `wskey=`, and the key itself wherever it appears, is printed as `***`. This also holds when Europeana's own answer repeats the key, and for any message a command stops with.

By default it searches every provider. `--provider NAME` filters to one aggregator, for example `--provider Hispana` for Spain (4.5 million records: BVPH, Galiciana, BNE, the regional digital libraries and more). Use `--data-provider` to narrow to one institution as Europeana names it, for example `"Galiciana: Digital Library of Galicia"` or `"Virtual Library of Historical Press"`. `--country spain` keeps records whose Europeana country is that one, whoever provided them. Output is TSV with a `manifest` column for each record, which `gwt-fetch iiif` can fetch.

`--iiif-only` adds `sv_dcterms_conformsTo:*iiif*`, keeping only records whose provider serves a real Image API. In October 2026 that returns zero Hispana records: no Spanish provider exposes IIIF through Europeana, while France, Austria and the UK expose millions. For Spanish records, use the Europeana manifest without `--iiif-only`; `iiif` swaps each thumbnail for the provider's original file. Where that provider blocks scripted clients (Galiciana's library, BNE), you still need the browser.

## `geo`: Spanish places to coordinates and INE code

CartoCiudad's geocoder (IGN/CNIG, `https://www.cartociudad.es/geocoder/api/geocoder/candidates` then `/find`) turns a place name into coordinates, and every result carries the INE municipality code (`muniCode`, five digits: province plus municipality). No key needed.

```
$ gwt-fetch geo Betanzos Ortigueira --province "A Coruña" --limit 1
query	type	name	municipality	ine_code	province	lat	lng	cartociudad_id
Betanzos	poblacion	Betanzos	Betanzos	15009	A Coruña	43.278535	-8.213380	1200023058
Ortigueira	poblacion	Ortigueira	Ortigueira	15061	A Coruña	43.684475	-7.850976	1200024424
```

`--types` picks CartoCiudad result types: `Municipio` (the municipality, centroid), `poblacion` (a settlement), `toponimo` (named places such as churches and parish cemeteries, useful for parishes) and `callejero` (streets). Historical names that no longer exist won't match; geocode the modern municipality and keep the historical name in your own record.

## `geo-fr`: French communes to coordinates and INSEE code

The French government's commune API (`https://geo.api.gouv.fr/communes`) turns a place name into today's communes with that name, each with its INSEE code, department and centre point. No key needed. It only reads: it never writes the tree.

```
$ gwt-fetch geo-fr Exemple-sur-Loire --department 37
query	status	name	insee_code	department	lat	lng	source	requires_human_review	current_commune_only
Exemple-sur-Loire	matched	Exemple-sur-Loire	37001	37	47.400000	0.800000	https://geo.api.gouv.fr/communes/37001	True	True
```

- `--department CODE` keeps communes of that department only (two or three digits, or `2A`/`2B` for Corsica).
- `--insee-code CODE` asks for that one commune by its five-character code.
- `--limit N` prints at most N candidates per place, 1 to 30, default 10.

`status` says how far a row can be trusted:

- `matched`: the API returned one commune, and its name equals the query (case, accents and punctuation ignored).
- `ambiguous`: several communes came back, or the only one has another name. Nothing is picked for you, not even the largest commune.
- `truncated-review`: more communes came back than `--limit`; only the first ones are printed, and you must narrow the query or raise the limit before choosing.

Every row says `requires_human_review` and `current_commune_only`. The API knows today's communes only: a commune that merged, split or changed name since the record was written may match the wrong place, or none. A `matched` row is a candidate to check against the record, never proof of where it was written. A place with no candidate is printed on stderr; the exit status is 0 when any place had a candidate, 1 when none did.

## Spanish open-data projects we looked at

From the awesome-spain list (https://github.com/GeiserX/awesome-spain):

- **CartoCiudad / pycartociudad / caRtociudad**: used. `geo` calls the same public API directly, so it needs no extra dependency.
- **INE municipality codes** (municipios-provincias-comunidades-INE-spain, ccaa-provincias-municipios): not needed, because CartoCiudad already returns the INE code with each match.
- **spanish-names-surnames** (INE name and surname frequencies): not a fetch source. It may help a name-normalising step later.
- **boe-mcp, MCP-BOE, rOpenSpain/BOE, Datania BOE**: they wrap the modern BOE open data API, which does not cover the Gazeta collection. `gazeta` is the part that does.
- **API-CNIG, mapSpain, es-atlas**: map display and boundaries, outside what fetch does.


## `index-locate`: an index clue is not an image number

`gwt-fetch index-locate reference.json [--mapping mapping.json]` reads local JSON
and prints a manual navigation target. It never opens an archive, downloads an
image, changes a ledger or establishes that an act was examined.

A reference explicitly names `book_id`, `reference_kind` (`folio` or `page`),
`number`, `side`, `source_url` and `checked_on`. Folios require `recto` or `verso`;
pages require `side: null`. Source URLs must be HTTP(S), without credentials or
whitespace, and consultation dates must be real `YYYY-MM-DD` dates. Identifiers
are caller-resolved labels, not inferred archive identities.

Synthetic reference, not a real book or record:

```json
{"book_id":"BookA","reference_kind":"folio","number":12,"side":"recto","source_url":"https://example.invalid/index","checked_on":"2026-01-01"}
```

Without a mapping the result is `mapping_needed`. A mapping has those exact
reference fields plus `image_number` and `index_base` (`zero` or `one`), and its
own source URL and consultation date. Book, kind, number and face must all match.
There is no guessed arithmetic offset and no equivalence between page 12,
folio 12 recto and viewer image 12. The declared base is returned unchanged.

A target remains a clue: `act_examined` and `identity_verified` are always false.
The caller must verify the original full image, citation and identity context.
This module validates structure, not actual URL contents, access or source truth.
Duplicate JSON fields and malformed metadata are refused before output (exit 2).
Synthetic CLI result, rendered as a Spanish review card (not a browser or archive screenshot):

![Synthetic index-locator review card](assets/index-locator-terminal-es.png)

## `leads`: collateral people in local transcriptions

This offline command extracts clues for a human to check. It never creates a person,
relationship or change list, reads a tree, or contacts an archive. It uses fixed French
patterns, not a general language parser. `gwt-fetch leads` is separate from `gwt-leads`,
which ranks gaps in a tree.

```text
gwt-fetch leads extract --in transcription.txt --format tsv
gwt-fetch leads extract --in transcription.txt --subject "Jean Alfa" --format json
gwt-fetch leads extract --in transcription.txt --group-by name --format json
gwt-fetch leads match --leads leads.tsv --catalogue-names names.txt
```

`gwt fetch leads ...` is the equivalent unified command. In a source checkout,
`python fetch/gwt-fetch leads ...` also works. `gwt_fetch` is the Python package;
the installed executable uses a hyphen: `gwt-fetch`.

Input is local UTF-8 text. Each act starts with exactly one `ref: <cote>/<image>`
and one `date: YYYY-MM-DD` header (either order); separate acts with a line `---`.
Dates must be valid calendar dates. All examples below are invented, including the
references; they do not describe archive images.

```text
ref: SYN-A/001
date: 1719-05-09
mariage de Jean Alfa fils de feu Jean Alfa; presence de Paul Beta et Luc Gamma amis de l'epoux
---
ref: SYN-B/002
date: 1720-06-10
parrain Paul Beta, marraine Anne Delta
frere de l'epouse Marc Epsilon
```

The default TSV has `ref`, `date`, `name`, `role`, `declared_relation`, `confidence`,
and `literal` columns. JSON is an array of objects with the same fields.
`declared_relation` retains the matched French wording, including a recognised
trailing `amis de l'epoux` or `amis de l'epouse`. `literal` is an exact contiguous
fragment of the transcription containing the name and its recognised evidence.
Shared evidence may include another named witness from the same list. A comma immediately before the collective friendship phrase is allowed, including with nonbreaking spaces. The separator is kept in the verbatim evidence, not in the relationship field. A new role marker, sentence or intervening prose ends that list; a later friendship declaration does not apply to earlier witnesses. TSV uses CSV quoting for embedded
tabs and newlines; read it with a TSV/CSV reader. Every cell starting with `=`, `+`,
`-` or `@` gets an apostrophe to prevent spreadsheet formulas; JSON preserves the raw
text. TSV matching preserves that protective apostrophe.

| Wording before a name | Role |
| --- | --- |
| `parrain`, `marraine` | `godparent` |
| `temoin(s)`, `present(s)`, `presence de`, `amis` | `witness` |
| `frere`, optionally `de l'epouse` or `de l'epoux` | `sibling` |
| `fils de`, `fille de` | `parent` |
| `grand-pere`, `grand-mere` | `grandparent` |
| `veuf de`, `veuve de` | `spouse` (the named spouse) |
| `fils de feu`, `fille de feue` | `deceased_parent` |
| `oncle`, `cousin`, isolated `feu`/`feue`, other named mentions | `other`, `low` |

Accented forms such as `témoin`, `présents`, `frère` and `grand-mère` work too.
The `(s)` in this table means an optional plural letter, not literal parentheses.
An isolated `feu X` says X is deceased, not whose parent X is, so it stays `other`.
Recognised patterns receive `high` unless the mention contains `(?)`; unknown roles
and uncertain mentions receive `low`. Confidence describes pattern recognition,
never the truth of the transcription or a genealogical identification.

Conservative limit: if the clause (between literal `.`/`;` marks, excluding the semicolon that closes a recognized entity such as `&amp;`) holding a name
contains negation (`ne`, `n'`, `pas`, `sans`, `non`, `jamais`, `ni`, `aucun`),
uncertainty (`probable`, `peut-être`, `possible`, `semble`, `douteux`,
`sous réserve de confirmation`, `?`) or an
alternative (`ou`, `soit`), every name in it becomes `other`/`low` and `literal` is
the whole clause. For example `ne fut pas parrain Paul Beta`, `parrain probable Paul
Beta` and `parrain Paul Beta ou Luc Gamma` never yield `godparent`/`high`. This is a
fixed word list, not a parser: it over-withdraws (any `ou`, `pas`…) and can miss
other phrasings, so check every literal. Lowercase `présumé` (and its feminine and plural
forms), `serait` and `seraient` count only between a recognised role and a name, as in
`témoin présumé Léon Zifron` or `le témoin serait Léon Zifron`. A capitalised `Présumé`
inside a name does not lower the role, and neither does a conditional about something else,
as in `témoin Léon Zifron, qui serait du hameau voisin`.

Names must contain at least two capitalised words, with optional particles,
hyphens, apostrophes and `(?)`. Lists joined by `et` or commas share the preceding
role within their clause. Event subjects introduced by `mariage de`, `baptême de`
or `inhumation de` are skipped. `--subject` also excludes exact names after
case/accent folding, and explicitly declared parents in that subject's immediate
clause, including `et de` continuations. It does not remove an unrelated parent in
another clause/act or a separate witness with the same name as a declared parent. Subject matching treats tabs and repeated spaces between the same words alike, without changing any evidence literal.
Negated, doubtful or alternative parent mentions stay as `other`/`low` clues with
their whole clause as evidence, even when `--subject` is supplied.
No ancestry is inferred from a surname, an uncle, or a repeated appearance.
Unusual order, lowercase names, one-word names and complex narrative syntax may
be missed or assigned `other`; human validation against every literal is required.

Separate acts retain separate rows even for the same witness. `--group-by name`
replaces evidence rows with `name`, `count`, counting exact transcribed spellings
across all acts (mentions, not distinct people or distinct acts). Keep the original
ungrouped output to inspect evidence; grouped output is not accepted by `match`.

`match` reads the ungrouped TSV and adds a `match` column. The optional UTF-8 catalogue
contains one surname per line; explicit variants share a line separated by `|`, for
example `Beta|Betta`. Case and accents are folded using the existing name helper.
A complete surname suffix after the first given name must agree; no fuzzy or
substring matching is used. Compound given names and surnames remain ambiguous.
The only nonempty mark is **`posible coincidencia`**, never an identity claim.
With no catalogue, or an empty catalogue, all marks are empty.

Exit status is 0 for valid input, including zero people (JSON `[]`, TSV header only).
Empty input, a missing/duplicate header, an invalid date, an unreadable file or malformed
TSV exits 2 with no partial result. All input blocks are validated before output.
Notarial catalogue JSON rejects duplicate keys at every nesting level and NaN/Infinity constants before output (exit2).

## Pure bounded search plans

`gwt_fetch.search_plan.build(given, original, selected, sources)` returns a plan
without searching, opening files, downloading pages or writing to a tree. It
reuses `variants.suggest(..., rules=False)` and `names.queries`; existing APIs and
CLI behavior are unchanged. This is a Python helper, with no executor or new CLI.

```python
from gwt_fetch.search_plan import build

plan = build(
    "Nuvio",
    {"spelling": "Zunexa de Molquix Talvex", "provenance": "synthetic original reading"},
    [{"spelling": "Zúnexa de Molquix Talvex", "provenance": "synthetic selected alternative"}],
    ["gazeta", "boe"],
)
assert plan["status"] == "planned" and plan["executed"] is False
```

Each spelling is a **complete surname string**, including compound and second
surnames. The helper does not guess surname boundaries. Select alternatives
explicitly, including any proposed OCR glyph confusions, with their provenance.
Resolve ambiguous cluster suggestions before selecting: the helper accepts no
cluster documents, configuration maps or automatic observation-to-alias rules.
There is no reverse or transitive expansion and no identity or filiation claim.
Provenance records the supplied assertion; the helper does not verify it.

Both existing query orders are planned. Entries are grouped by source and
`names.fold(query)`. The original supplies the representative literal when it
collides; other selections sort by literal spelling and provenance. Source order
is `gazeta`, then `boe`. Every contribution retains `spelling`, `provenance` and
its exact `query`, including accent/case alternatives that folding groups. Only
identical spelling/provenance pairs are deduplicated. This is local grouping, not
a guarantee of a remote service's matching semantics. An executor would send
`entry["query"]`, not silently send every contributing alternative as well.

Inputs require nonblank single-line text, at most 128 characters per query term
and 512 per provenance. Query terms require canonical single spaces, no outer
spaces, no double quotes and nonempty folded text. Controls, Unicode surrogates
and unknown selection fields are rejected. `selected` and `sources` must be
lists: at most eight alternatives plus the original, one or two distinct sources
from `gazeta`/`boe`, at most 36 logical source/query entries. Excess is rejected,
never truncated. Input order does not change the plan; inputs are not mutated.

Each entry has `status: planned` and `coverage_status: unknown`. No timestamps,
hits, tried status, negative result or image-viewed status are generated. A plan
does not establish access permission. The logical entry bound is not an HTTP
request budget; execution, pagination, retries and permission gates are separate
future work. For a later authorized manual review, propose only **6–8 explicitly
selected pages per batch**, preserving their supplied numbering and provenance.
This helper neither selects pages nor emits download or lease commands.

Keep coverage observations separate by source, record type and year, with an
observation date and evidence reference. Existing [access coverage](access-coverage.md)
retains supplied access assertions and conflicts; access status does not establish
search completeness or an absence. This planner does not ingest or reinterpret
those assertions. Public index hits, OCR references and persistent locators are
leads: they prove neither viewed images nor confirmed people. A confirmed claim
requires an actual act citation supporting that claim; an unverified hypothesis
link without an act must remain explicitly marked **hypothesis — no act**.
Restricted resources remain restricted; retain the custodian's requirements.

## `geo-fr`: current French commune candidates, read-only

`gwt-fetch geo-fr "Vouvray" --department 37` queries the [official commune API](https://geo.api.gouv.fr/decoupage-administratif/communes). `--insee-code` selects an exact current administrative code; `--limit` accepts 1 to 30. No token, Gramps credentials, apply option or tree write. This command only prints a dry-run candidate table, as `geo` does for Spain.

The API centre is a current commune centre in WGS84, not an act's address or proof that a historical place was this commune. Coordinates are read as longitude/latitude and printed latitude/longitude. Homonyms and fuzzy results stay ambiguous; population is never used to choose a winner. Department filters are exact. Truncation is explicit, never a complete-result claim. The TSV appends `requires_human_review` and `current_commune_only`, both `True` for every candidate, including an exact current match. Consumers of the table should read columns by header rather than assume a fixed column count. Old/merged communes such as Chemillé may need historical administrative evidence and a current code, not the first fuzzy hit. Compare department, spelling and source act before a separate writer proposes a small backed-up place edit.
