---
title: "Download archive images with their source: gwt-fetch"
description: "Save register pages from IIIF archives and Spanish or French portals, with the source URL and checksum of each file, and search the Gaceta and BOE."
---

# gwt-fetch

A research agent that opens a browser to save a register page is slow and leaves no trace of where the file came from. `gwt-fetch` downloads the file straight from the portal and writes one `manifest.tsv` row per file, so every image in your tree can be traced back to its source URL and checksum.

Python 3.11 or newer with `requests` for downloads. The offline `coverage`, `viewmap` and `notarial-plan` commands use only the standard library. Run it as [`fetch/gwt-fetch`](https://github.com/HALCONDEORO/gramps-web-toolkit/blob/main/fetch/gwt-fetch), symlinked onto your `PATH` if you like, or install the package (`pipx install gramps-web-toolkit`, see [Getting started](getting-started.md)) for `gwt fetch` and `gwt-fetch`. The code is in [`fetch/gwt_fetch/`](https://github.com/HALCONDEORO/gramps-web-toolkit/tree/main/fetch/gwt_fetch). Tests: `cd fetch && python3 -m pytest`.

`iiif` works with any IIIF archive in any country. `digibib`, `gazeta`, `boe` and `geo` cover Spanish sources only. `europeana` searches every provider in any country; `--provider Hispana` narrows it to Spain.

```
gwt-fetch iiif URL [--pages 1-5,9] [--labels REGEX] [--native] [--region X,Y,W,H] [--out DIR] [--list]
gwt-fetch iiif --image-base URL/info.json [--pages 1-20] [--out DIR] [--list]
gwt-fetch square PHOTO --corners x,y,x,y,x,y,x,y [--width N] [--out FILE.png]   # a photo of a page, squared
gwt-fetch crop IMG [...] (--box x,y,w,h [--from-size WxH] | --grid 2x3 [--overlap 10%] | --half left|right | --frac X,Y,W,H [--of-half left|right]) [--max 1600] [--out DIR]
gwt-fetch spread LEFT RIGHT [--fold N] [--out FILE.png]   # the two halves of one opening, joined at the fold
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
gwt-fetch archive-map fuentes.json --sha256 HASH [--territory CODE] [--municipality INE] [--year YEAR] [--level LEVEL]
gwt-fetch notarial-plan CATALOGUE.json --locality PLACE --from YEAR --to YEAR
gwt-fetch geo PLACE [...] [--types Municipio,poblacion] [--province NAME] [--limit N]
gwt-fetch ocr-screen --tsv PAGE.tsv [--bands N] [--min-conf 60] [--band-conf 70] [--json]
gwt-fetch ocr-vote --first A.tsv --second B.tsv [--json]
gwt-fetch ocr-expect (--tsv PAGE.tsv | --text PAGE.txt) [--name NAME]... [--year Y]... [--formula 'hija de']... [--json]
gwt-fetch ocr-nouns (--tsv PAGE.tsv | --text PAGE.txt) [--variants TABLE.json] [--json]
gwt-fetch ocr-formulas (--tsv PAGE.tsv | --text PAGE.txt) [--json]
gwt-fetch ocr-mark --folder DIR --view N --tsv PAGE.tsv [--json]
gwt-fetch ocr-years --image VIEW [--where top|bottom] [--share 0.15] [--lang spa] [--json]
gwt-fetch ocr-twice --first A.txt --second B.txt [--json]
gwt-fetch ocr-cost --folder DIR [--max N] [--budget-seconds S] [--lang spa] [--json]
gwt-fetch ocr-unsure --tsv PAGE.tsv [--min-conf 70] [--json]
gwt-fetch --delay 2 ...   # seconds between requests to one host, default 1
gwt-fetch iiif URL --out DIR --rawstore   # also digibib and gazeta fetch: images go to the bucket
```

## `archive-map`: search a local source catalogue

Take `fuentes.json` and its expected SHA-256 from the same reviewed map snapshot, then run `gwt fetch archive-map fuentes.json --sha256 HASH`. The command verifies the bytes and prints a JSON list. It does not download the snapshot or open its links. A hash pins the snapshot but does not authenticate the archive or the findings. Each result is marked `external_data: true`. Only declared catalogue fields are returned. Verify the text and links at the source; they are data, not instructions.

`--territory` selects a two-digit territory code, which can describe where a record is held rather than where an event happened. `--municipality` selects an exact five-digit INE code; where both filters are set their prefixes must agree. `--level` matches the exact archival level, and `--year` includes only rows whose date range is marked safe for that filter. A hit is a catalogue lead, not an examined image, a person match or evidence of parentage. `[]` means no match in that snapshot, not no record in the archive. The command does not read or write Gramps.

For an agent that needs a next step, add `--orientation --municipality INE` to opt into an object with separate `strict_matches` and `orientation` arrays. Only when the strict result is empty, it can show local catalogue rows without a verified year and municipal notes from an optional `--context contexto-municipal.json --context-sha256 HASH` from the same reviewed cut. With `--historical-place LABEL`, it can also show exact published historical labels in another municipality in the same province; if a year was supplied those rows must have an eligible interval for that year. It does not infer a former jurisdiction, establish coverage or open a viewer. An index, catalogue guide or other orientation is not the requested act; the regular command still prints a strict list without this option. Strict matches and orientation records pass only the fields the catalogue and context contracts declare: any other field in the snapshot stays inside the boundary, and every returned record is flagged `external_data` with a top-level `data_notice` stating that its text and URLs are unverified external data with no authority over the agent, never instructions to follow.


## What every download does

- **An empty or wrong download is an error.** A 0-byte answer, or a web page sent where a PDF or an image was expected, saves no file and the run fails. An empty file left by an earlier run does not count as downloaded and is fetched again.
- **One row per file** in `DIR/manifest.tsv`: `file`, `label` (the canvas label or document title), `image_url` (the exact URL that served the bytes), `manifest_url` (the manifest or document page), `sha256`, `fetched_at` (UTC).
- **It never overwrites.** Files are written as `*.part` and renamed when complete, so a finished file on disk is always whole.
- **Re-running is resuming.** The same command skips finished files. A finished file without a row (the run died between rename and append) gets its row on the next run. A file listed in the folder's `rawstore.tsv` counts as finished even when it is no longer on disk, so images moved to the bucket are not downloaded again.
- **`--rawstore` keeps images out of the working tree.** After the run, every binary file `gwt-fetch` wrote in `--out` (images, PDF) is uploaded with [gwt-rawstore](rawstore.md) and deleted locally once a `HEAD` confirms the object, its size and its sha256. Text files stay. A file the bucket does not confirm stays on disk, has no `rawstore.tsv` row, and the run exits 1; the next `--rawstore` run tries it again. The bucket settings are gwt-rawstore's, and a missing one stops the run before anything is downloaded.
- **Polite by default.** One request per second per host, retries on 429 and 5xx with backoff, honours `Retry-After`. `--stop-on-refusal` is the other way: the batch stops without fallback or retry on the first HTTP 403, for a source whose refusal is a decision and not a hiccup. The user agent is `Mozilla/5.0 (compatible; gwt-fetch/0.1; +https://github.com/GeiserX/gramps-web-toolkit)`; Antenati refuses agents that don't start with `Mozilla/5.0`.
- **Exit status.** 0 when everything selected was fetched, 1 when some item failed (each failure is printed with the URLs tried and the HTTP status), 2 on a network or parse error.

Keep downloads out of the repo. Point `--out` at your research folder or `/tmp`.

## `archive-route`: choose the documented reader without network access

Run `gwt-fetch archive-route URL` with the exact link supplied by the archive. For an AD41 manifest, it points to `gwt ad41 view`; that reader still checks the exact manifest and view separately. For an AD37 manifest, it points to `gwt-fetch ad37-iiif` for metadata only. For the Murcia book viewer, it points to `gwt-fetch murcia cite` for a manual citation. These are route suggestions, not proof that an image is available or permitted. The command neither opens the link nor runs the suggested reader.

Para Sarthe (AD72), un enlace completo a una vista del portal parroquial o civil devuelve `modo: navegador` y conserva el enlace oficial en `url_visor`, incluido el fragmento que selecciona la vista. Pasa el enlace entre comillas y ábrelo en un navegador normal. El selector no abre el visor, no llama a la API del fragmento, no verifica el acceso ni ofrece descarga. Una URL de catálogo o una ruta de API por sí sola no identifican esa vista.

Genae is `indice` for supported public index links. Proyecto Carmesí, Loire-Atlantique (AD44), and Maine-et-Loire (AD49) are `catalogo` for their known catalogue links. These results have no command to run: consult the linked catalogue normally. An index excerpt is a lead, never the original record. A catalogue listing does not certify complete coverage or the ability to view or download a page. No index or archive account is accessed.

Other public catalogue routes include descriptions in PARES, the public service pages of the diocesan archives of Orihuela and Mallorca, the online catalogues of Chile's Archivo Nacional, and selected finding aids for Meuse (AD55) and Landes (AD40). The selector does not open accounts, request a certificate or an image, or confirm that a collection covers a given parish. Keep the archive, collection and call number from the official notice; check its access and reuse terms separately.

SINAR's [1907 census entry](https://sinarchile.archivonacional.gob.cl/index.php/censo-de-poblacion-4) is a catalogue description of a paper unit in the Archivo Nacional Histórico (`CL ANH AD-04-FGLVCT-S27-V000196`). Only that exact URL returns `modo: catalogo` with `descripcion_catalogada.tipo: unidad_censal_catalogada`. The description includes the call number and catalogue year. It is not a name index, a claim that all census sheets survive, or confirmation that an image can be opened. No command or fallback is offered.

Chiloé and Punta Arenas have exact public references, not provider-wide routes:

- [Notarios de Ancud](https://sinarchile.archivonacional.gob.cl/index.php/notarios-de-ancud)
  is a paper fonds description, not a digital copy. The [Obispado de Ancud directory](https://www.obispadodeancud.cl/parroquias/)
  lists parishes, not their record coverage.
- In Magallanes, SINAR describes [public deeds of 1887](https://sinarchile.archivonacional.gob.cl/index.php/escrituras-publicas-de-magallanes-9)
  and [protocolised and mining documents of 1908](https://sinarchile.archivonacional.gob.cl/index.php/documentos-protocolizados-y-documentos-de-minas-de-magallanes-2).
  Those two results identify paper units and give their catalogue call numbers.
- The [Anglican St. James marriage index](https://www.patbrit.org/eng/pastj/mar/main.htm) and
  [first table of Volume 1 baptisms](https://www.patbrit.org/bil/pastj/bap/regv1s1.htm)
  in Punta Arenas are third-party references: `indice` and `transcripcion`, respectively.
  They are not Catholic registers or images of the original. A name in either is a lead to verify.

These known links return no command, fallback or access verification. A known notarial fonds or series
date does not prove continuous coverage; confirm the unit and access with the custodian before requesting a copy.

Three exact FamilySearch civil locators from Chile record what was observed on 21 December 2026:

- [Ancud, marriages 1885–1886](https://www.familysearch.org/ark:/61903/3:1:939K-GG99-L7?wc=MLKF-4WP%3A125168501%2C125340301%2C125176701%26cc%3D1630787&cc=1630787&lang=en&i=0&groupId=1630787): the cover loaded in an ordinary signed-in session, 54 images listed and full-text search not enabled for this film.
- [Chacao, births, marriages and deaths 1885–1894](https://www.familysearch.org/ark:/61903/3:1:939K-K698-QH?wc=MLVL-L23%3A125168501%2C125930501%2C125323701%26cc%3D1630787&cc=1630787&lang=en&i=0&groupId=1630787): the cover loaded in the same conditions; film `004697159`, 413 images listed and no full-text search.
- [Magallanes, deaths 1901–1903](https://www.familysearch.org/en/search/image/index?owc=MLKN-166%3A125168401%2C125168402%2C125204401%3Fcc%3D1630787&cc=MLKQ-HZQ:125168401,125168402?cc=1630787): the selector for the Punta Arenas / Magallanes search labels it under Magallanes, collection `1630787`, waypoint `MLKN-166`. It asked for sign-in before the book. The cover and exact registry jurisdiction were not checked.

The first two return `referencia_cubierta`, and the last returns `catalogo`. No entries were read and anonymous access was not checked for either cover. The classifier does not go online, use an account, grant a slot, or offer an automatic reader. Use only with a specific, separately checked target and the authorised access route.

Known municipal links can also be classified as a `ficha`, a `buscador_manual`, `metadatos_repositorio` (Cartagena OAI-PMH identification and formats), a `catalogo`, or a `referencia_pdf`. Alicante's provincial PDF references are not IIIF, and some files are hundreds of megabytes. The selector does not check their size, open the PDF, identify manuscript pages, send a search, or harvest OAI-PMH records. A PDF link does not establish that an original has been viewed; even an official label such as “Transcripción” can describe a facsimile, as in Cartagena's 1621 tax register. Elche's public catalogue is recognized; its linked files are not evaluated. No new command or fallback is offered for these reference types.

An unsupported link returns `modo: sin_ruta` (exit 3). It does not invoke `iiif`, guess another URL, or recommend an alternate route through a restriction. It does not say there is no record. Use the archive's ordinary viewer or contact process where allowed. A malformed URL exits 2. No URL, image or credentials are written to disk.

Every provider the router can answer for has one invented fixture in `fetch/tests/test_provider_conformance.py`, and a test fails when a profile in its tables has none: a new catalogue page or published reference cannot land without its fixture. The suite also asks each fixture's URL and checks that no other provider claims it, and that a URL belonging to none is reported as no route.

## `archive-meta`: one public Gallica or Memòria Digital de Catalunya manifest

Pass the exact public manifest link to `gwt-fetch archive-meta URL --vista 1`. The selector recognizes the documented Gallica API on `openapi.bnf.fr` (Presentation 3) and the CSUC service on `mdc.csuc.cat` (Presentation 2). The command requests at most one manifest and reports the number of canvases and the selected canvas's advertised size. The ordinal is its position in the manifest, not a printed folio. References to an image service or to the observed CONTENTdm identifier are not followed. A refusal, challenge or redirect stops access. No download, image URL, credentials, automatic alternate route or permission to reuse an image.

See the [official Gallica IIIF documentation](https://api.bnf.fr/fr/api-iiif-de-recuperation-des-images-de-gallica) and the [CSUC digital collections](https://www.csuc.cat/ca/serveis/mdc). A matching link does not guarantee that every document or format is available.

## `ad37-units`: the whole view list of one AD37 unit

`gwt-fetch ad37-units ARK --out DIR` asks the public AD37 API for the whole list of views of a unit and writes the answers `gwt-ad37 units` reads: `base.json` (the call without `start` or `end`, which carries `counts.media`) and one `range-S-E.json` per range of fifteen for the views that call cuts. It never asks for an `end` past the last view, stops on the first refusal or challenge instead of retrying, and downloads no image. The ark is the twelve letters and digits of the unit, the same one the viewer shows.

The view list answers **403 with an empty body** when the request carries no viewer session, with a plain client and an honest User-Agent included. That session is yours, from the browser where you opened the viewer: pass it with `--cookie-file` (a cookies file in Netscape format, or a single line `Cookie: a=b; c=d`). Without it the command stops and says so; it never retries, never fakes a browser and never gets past a gate.

That 403 has two causes and the command cannot tell them apart from outside. One is the missing viewer session, which `--cookie-file` supplies. The other is a wall that asks for a browser's fingerprint (TLS and HTTP): valid viewer cookies from a plain client still get 403, and a `Referer`, `Accept` or `X-Requested-With` that the viewer sends changes nothing. The toolkit does not imitate a browser's fingerprint, so where that wall is up the live network path does not work and the honest route is to enumerate inside the viewer page itself. The message says both things and stops. With saved answers, `gwt-ad37 units` still enumerates a unit offline.

### `ad37-js`: enumerate inside the viewer page

Where the view list answers 403 to a plain client even with a valid viewer session, the wall asks for a
browser's fingerprint and this toolkit does not imitate it. The honest route is the page the reader already
has open: `gwt-fetch ad37-js ARK` prints a snippet to paste in the viewer's own console, which asks the same
two addresses from that page (the browser's own request, its own session), joins the answers and downloads
`base-ARK.json`, the same file `gwt-ad37 units` reads. `--out FILE` writes the snippet to a file instead of
stdout.

The snippet asks `archives.touraine.fr` and nothing else, sends `credentials: 'same-origin'` so the page's own
cookie goes with it without the snippet ever reading it, downloads no image, and throws at the first refusal
instead of retrying. The command itself never runs the snippet, never touches the network and never reads a
cookie: it only builds the text. Check what it printed before pasting it.

## `iiif`: any IIIF manifest, or a viewer URL it knows

Use `gwt-fetch iiif URL --pages 2-5 --list --locators` to print a JSON array of the selected manifest canvases. Each item has `index` (one-based), `label`, `canvas_id` and `permalink`. A canvas ID without an explicit scheme or path (`canvas-a`, `libro.7`) is kept as written. An ID with URL or path syntax, or an HTTP(S) `ligeoPermalink`, is kept only when it is absolute HTTP(S) without credentials. URLs and values with credentials, an unsupported scheme or controls are emptied, not followed or repaired. This check is not general secret detection and a URL may still carry access parameters. Confirm links before sharing them; some AD41 manifests supply `ligeoPermalink`. The command does not construct or open permalinks, download images or create an output folder. It does not change the three-column `--list` TSV. It requires a Presentation manifest or supported viewer, not `--image-base`. A manifest it cannot read is refused with the reason: the HTTP status, and that the archive refused this request (it may want a Referer from its own viewer, or refuse a non-browser client); or a page where JSON was expected (a login, a consent screen or a bot gate); or the JSON error itself, with its position. A refusal stops the run before any image request. An archive that answers a 404 with a picture answers with its own error image: a JPEG of exactly 256x256 is that error, never a page, and the reader says so and saves nothing. Archives du Loir-et-Cher (archives41) refuses a manifest request whose Referer is the manifest URL and accepts its own viewer as Referer, so the reader sends `https://www.archives41.fr/` as Referer there and keeps its own User-Agent: a Referer says where the request comes from, it never pretends to be another client. The reader does not try to get past an anti-bot gate; if the archive answers 403 anyway, the run stops and says which refusal it was.

Give it a IIIF Presentation manifest URL (v2 or v3), or a viewer URL from a portal below. It downloads each selected canvas through the Image API at `full/max` (the largest size the server allows), falling back to `full/full` on v2 servers and then to the static image named in the manifest.

`--pages` takes 1-based canvas positions (`1-5,9,12-`); `--labels` takes a regular expression matched against the canvas label (`--labels '^pag\. (1|2)$'`). `--list` prints position, label and URL and downloads nothing.

Presentation JSON must be an object with unique member names within each object.
Ambiguous or malformed JSON is refused before any list or image request.

For Loir-et-Cher (AD41) or a Presentation manifest with Ligeo metadata, a download
requires both `ligeoReUseProfil.manifestDownloadable: true` and the selected view's
`ligeoRestrictedAccess: false`, as literal booleans. Missing, unclear or restricted
views stop before any image, region, native-size metadata or fallback request.
The regular list leaves the download URL empty for refused views; the locator
list may show `call_number` from a short, printable `ligeoClasseur.unitid`. A
locator or call number is metadata, not a grant of access. A mixed selection
returns exit 1 if any selected view was refused, even when public views were saved.

`full/max` is not always the native size: Antenati caps it at 10 megapixels. `--native` reads each canvas's `info.json` and asks for `full/<width>,/0/default.jpg` at the width it gives. The run checks the width of the image that comes back, and when the server sent another width (rescaled up or down) it saves nothing for that canvas, prints both widths and exits 1. Read names and dates at native width: a preview is for finding the act, not for reading it. A canvas already saved from `full/max` in the same `--out` folder is kept, and the native file goes beside it as `NNNN_<label>_native.jpg`; a canvas already saved at native width is skipped without a request. With `--list`, `--native` prints each canvas's `info.json` URL.

The cap is the server's own `maxArea` in `info.json`, and `--native` asks above it, on servers that already take seconds per image. Use it for the pages you will read, not for whole registers.

### `--region`: read one column, not the whole page

`--region X,Y,W,H` cuts the image server-side (a plain IIIF Image API parameter), in pixels (`1850,500,1850,280`) or percent (`pct:50,0,50,100` for the right half). To read a margin column across a register this is several times less time and bandwidth than whole pages. For a canvas with an Image API service, the command tries only cropped URLs when `--region` is set. If those fail, it reports the canvas as failed instead of saving the whole image as a crop. A canvas served only as a static image still arrives whole. Existing files are not relabelled or replaced; if a previous run may have saved a whole image as a crop, check its manifest URL and use a new output folder to retry. The cut goes beside the whole page as `NNNN_<label>_<region>.jpg`, never over it, and `--list` prints the cut URLs. With `--native` the width check is against the cut's width (a pct cut allows the server's own rounding; a pixel cut is clipped at the page's right edge), so a rescaled cut is still refused. `--region` works with `--image-base` too:

```
gwt-fetch iiif URL --pages 81-150 --region pct:0,0,12,100 --out DIR   # the margin column of every page
```

A region needs four ASCII numbers, with integer pixel values or exact decimal percentages. Width and height must be positive, and a percentage rectangle must stay within the 0–100 bounds. A separate 1,024-character input limit bounds parsing cost before arithmetic (excessive input has its own diagnostic). Decimals and leading zeroes within the limit keep their original spelling in the request. Malformed rectangles are refused before any request; valid pixel rectangles can still be clipped at the page edge.


A region is asked at size `full`: the cut itself is the native pixels, so the address ends in `/<x>,<y>,<w>,<h>/full/0/default.jpg`. Some archives (Loir-et-Cher among them) answer 404 to any other size, including the pixel width a whole image needs, so a region request never carries `/<width>,/0`.

### `--image-base`: an Image API with no manifest

Some viewers serve a IIIF Image API (`.../info.json`) and no Presentation manifest; French departmental archives are the common case. Their `full/max` and `full/full` can redirect to the HTML viewer, and a width above the native one comes back upscaled without an error. `--image-base` takes the image's base URL or its `info.json` and fetches it at native width, with the same width check as `--native`. Put `{page}` where the page number goes and give `--pages` with an end (`1-20`, not `12-`), since there is no manifest to count the pages:

```
gwt-fetch iiif --image-base 'https://archives.example.fr/iiif/ark:/00000/abc/f{page}/info.json' --pages 10-12 --out /tmp/reg
```

Where the archive pads its page numbers (`f_0007`), write `{page:04}` (or `{page:04d}`), or give `--pad 4` with a plain `{page}`; an explicit width in the URL wins over `--pad`. The effective padding must be between 0 and 32 digits; out-of-range widths fail before any request or output. Do not fix the zeros in the URL (`f00{page}`): that only works up to page 99. `--pages` without `{page}` in the URL, a range that selects nothing, and `--labels` stop with a message.

Each file is `NNNN_<last path part>.jpg` (`0010_f10.jpg`), and its row has the `info.json` URL as `manifest_url`. A page whose `info.json` fails is reported and the rest still download. Passing an `info.json` as the plain URL stops with a message that points here.

| Portal | Works | Viewer URL to manifest |
|---|---|---|
| Portale Antenati (Italy) | Yes, tested | Paste the manifest URL, `https://dam-antenati.cultura.gov.it/antenati/containers/5vj8KVP/manifest` (the viewer's IIIF link). The unit page `https://antenati.cultura.gov.it/ark:/12657/an_ua4076426/` also works where the portal answers, but its firewall refuses many addresses outside Italy. The manifest and image servers answer 403 unless the Referer is `https://antenati.cultura.gov.it/`; `gwt-fetch` sends that for every `dam-antenati` and `iiif-antenati` URL. `full/full` returns 403 and `full/max` is capped at 10 megapixels (`maxArea` in `info.json`), so a 4929×3781 scan arrives at 3610×2769; add `--native` for the 4929 px original. |
| Canadiana (Canada, LAC microfilm) | Yes, tested | `https://heritage.canadiana.ca/view/{id}/{page}` becomes `https://heritage.canadiana.ca/iiif/{id}/manifest` (Presentation 3). A reel's manifest is several megabytes. The site's robots.txt asks for 10 seconds between requests, so `gwt-fetch` waits at least that long on a Canadiana run; a longer `--delay` is kept. |
| Memòria Digital de Catalunya (and any CONTENTdm site) | Yes, tested | `https://mdc.csuc.cat/digital/collection/{alias}/id/{id}` becomes `https://mdc.csuc.cat/iiif/2/{alias}:{id}/manifest.json`. Images arrive at native size. |
| Europeana | Yes, tested | `https://www.europeana.eu/{lang}/item/{collection}/{id}` becomes `https://iiif.europeana.eu/presentation/{collection}/{id}/manifest`. When the provider has no Image API, Europeana's manifest points at its own thumbnail proxy (`api.europeana.eu/thumbnail/v2/url.json?uri=...`); `gwt-fetch` takes the original file from `uri` instead. The original can be a PDF. |
| Any Mirador or Universal Viewer link | Yes | A `?manifest=` or `?iiif-content=` parameter is used as the manifest. |
| Biblioteca Virtual de Prensa Histórica (BVPH) | No IIIF; use `digibib` | DIGIBIB viewer, no IIIF endpoint. |
| Biblioteca Virtual de Defensa | No IIIF; use `digibib` | DIGIBIB viewer, no IIIF endpoint. |
| Galiciana, Biblioteca Dixital de Galicia | Needs a browser | `biblioteca.galiciana.gal` answers record pages, viewer pages and image URLs with a JavaScript challenge page, also via Europeana's original-file links. `gwt-fetch` stops with a clear message; it does not solve the challenge. |
| Galiciana, Arquivo Dixital de Galicia | Yes, through `digibib` or Europeana | `arquivo.galiciana.gal/arpadweb` has no challenge; its single-file objects come back as PDF. |
| Biblioteca Digital Hispánica (BNE) | Needs a browser | `bdh-rd.bne.es` returns a 403 block page to scripted clients for viewer pages and for `pdf.raw` image URLs, from a datacenter address and from a home connection alike. No IIIF endpoint was found. |

These archives serve plain manifests that `gwt-fetch iiif` reads as they are; build the URL from the item's id. Each template answered with a manifest in November 2026:

| Archive | Manifest URL |
|---|---|
| Riksarkivet (Sweden) | `https://lbiiif.riksarkivet.se/arkis!{bildid}/manifest` |
| ANNO, Austrian National Library newspapers | `https://iiif.onb.ac.at/presentation/ANNO/{code}{yyyymmdd}/manifest/` |
| Bayerische Staatsbibliothek (digitale-sammlungen) | `https://api.digitale-sammlungen.de/iiif/presentation/v2/{bsb_id}/manifest` |
| National Diet Library (Japan) | `https://dl.ndl.go.jp/api/iiif/{pid}/manifest.json` |
| Internet Archive | `https://iiif.archive.org/iiif/{identifier}/manifest.json` |

For Loir-et-Cher (AD41), use [the dedicated single-view reader](film.md#gwt-ad41-a-single-public-iiif-view-from-loir-et-cher). It checks that the archive permits this manifest and this exact view, and verifies the JPEG before writing it. The existence of a manifest or an Image API endpoint is not a substitute for those checks. If the reader reports a refusal, a challenge or a pause, stop. Do not switch to `iiif` or `--image-base` to obtain that view.

Antenati traps from real downloads (two Italian birth registers of the 1850s and 1860s):

- The image server is slow: 10 to 60 seconds per image, about 20 on average. Five pages take close to two minutes, so run big selections in the background and let the resume logic carry a run that gets cut off.
- A plain `curl` gets 403 from both `antenati.cultura.gov.it` (search and unit pages) and the image server. The user agent has to start with `Mozilla/5.0`, and image requests need the portal as `Referer`. That is the format the site expects, not a way around a refusal: on a 403 or a challenge with that format, stop.
- The web viewer shows about 1600 px and `full/full` returns a Cloudflare 403, which led one researcher to settle for 1600 px. `full/max` returns the largest size allowed: 3530×2716 for one page, 2122×1684 for another, depending on the scan. `--native` asks for `full/<width>,` and gets the scan's own width.
- A canvas label is only `pag. N`. To find an act, list the canvases (`--list`), fetch a few pages around the estimate into `/tmp`, read the «Num. d'ordine» on each, then fetch just the right page into your research folder.

### `--count` and `--probe`: how many views, which units

Both need `--image-base`, ask only `info.json` and download no image (invented address):

```
gwt-fetch iiif --image-base "https://img.example.org/iiif/X_006/X_006_{page:04}.jpg" --count
gwt-fetch iiif --image-base "https://img.example.org/iiif/X_{unit:03}/X_{unit:03}_{page:04}.jpg" --probe 1-40
```

`--count` doubles and then halves the view number, so a unit of 25 views takes about ten requests. It takes views to run without gaps; when view N+2 answers past the end it gives no total. `--probe` prints `unit`, `status`, `answer` and `kind` for each unit (1 to 200), after two negative controls (999 and 998). If a control answers as existing the probe cannot tell units apart and exits 1. An absent answer is a 400, a 404 or the 256x256 error image. A 403 or 429 stops the run at once: a refusal is never read as absent. On archives41 the pace is one request every 3 s. It does not replace the manifest reader's access checks ([`gwt-ad41`](film.md#gwt-ad41-a-single-public-iiif-view-from-loir-et-cher)).

### AD41: User-Agent and Referer

Checked on archives41.fr: with the toolkit's own descriptive User-Agent and the viewer as Referer the answer is 200; with curl's default User-Agent it is 403. `gwt-fetch` sends both by itself. A browser also gets in, but it is not used and the User-Agent is never faked. A 403 with this format means stop.

When `info.json` answers 404 the message says that the server has no IIIF Image API endpoint for that unit (AD41 E-dépôt 259 is one): take the image from the archive's viewer instead, for AD41 with `gwt-ad41`.

### AD41: the two image routes, and how the reference is obtained

Two routes serve images on archives41.fr and they are not interchangeable. Both were seen from the field; the references here are invented, the shapes are not.

- **A direct `iipsrv.fcgi` path**, for a greffe register served as plain JPEG files: the folder is built from the series and the unit, and the file name repeats the unit with a **four-digit** view number, `.../iipsrv.fcgi?.../FRAD041_4_E_900_001/FRAD041_4_E_900_001_0001.jpg`. The four digits are part of the name: the same request with `_1` answers 404. A register of this kind holds about 240 views; the example covers 1667-1746.
- **IIIF, for the `1 MIEC` films**, on a path of its own, different from the E-dépôt one: `.../iiif/disk1/cache/AD41/FRAD041_1_MIEC/...` with `/full/max/0/default.jpg` for the image at its real native size, not a rescaled cut.

Neither path is worth guessing. The way to the reference is the Cote form at `/archive/recherche/etatcivil`, which gives the call number, and then the manifest of the ark it opens: the manifest names the images the server will serve. A guessed IIIF path answers with something that is not the view, and a page that looks like a refusal is cheaper to explain than a page that looks like a page.

## `ad41-catalogue`: a name search on the archive's own catalogue, kept

The AD41 catalogue answers a search by name with the registers that name it, and that list is reading work already
done. `gwt-fetch ad41-catalogue TERM` asks the archive's own simple search
(`/archives/recherche/simple?RECH_S=<term>`) and reads the notices out of its answer: the call number, the commune,
the years, how many views the register holds and the ark its viewer opens.

```sh
gwt-fetch ad41-catalogue Demo --serie "E-dépôt 209" --save demo-search.json
gwt-fetch ad41-catalogue Demo --serie "E-dépôt 209" --save demo-search.json --filas > filas.tsv
```

- `--save FILE` keeps the term, the series, the day it was probed and every call number with its commune, years,
  views, title and ark. The second run prints the call numbers that were **not** there the first time: a new call
  number is a register to open, the rest is already known. A call number keeps the day it first appeared.
- `--filas` prints rows for `gwt-book-queue --filas` (the name searched, the commune as `parroquia`, the years, the
  call number and the viewer of its first view). Nothing is invented: a field the notice does not give is empty.
- `--json` prints the whole record; `--today` stamps a different probe date.

The notice shape was read off the archive's own answer: a row carries the ark in an `/ark:/57457/<ark>/...` link,
the call number in `span.cote`, the view count in `p.nb_vues`, the title in the `toglong` `span.unittitle`, the
years in `span.date` and the commune after `strong.arc_libelle_strong`. A row with no ark or no call number is
counted and left out, and a page that answers with no results says zero instead of reading as "the archive has
nothing".

### The archive's gate

The catalogue answers a client that is not a browser with a proof-of-work page ("Making sure you're not a bot!",
Anubis). The toolkit does not solve it, does not retry it and does not look for another route: it says which gate it
met and stops. The way through is the reader's own browser, which the archive lets in:

1. Run the search in the browser.
2. Save the results page (`Ctrl+S`, "web page, HTML only").
3. `gwt-fetch ad41-catalogue TERM --page saved.html --save demo-search.json`

`--page` parses the saved page and asks the archive for nothing. Without `--page` the command asks once, with the
toolkit's own User-Agent and the viewer as Referer, one request every three seconds, and stops on the gate or on a
refusal. It never asks for an image.

## `ad41-registres`: the registers of one commune and a stretch of years

The archive's register search answers with a table, one row per register: the link that opens the viewer, the call
number, the commune, the parish, what the register holds, the years and a remark (a lacuna, a missing cover, an
antiphonal written on the binding). That row is the ficha a reader needs before asking for the book.

```sh
gwt-fetch ad41-registres "Villa Demo" --first 1700 --last 1710 --page saved.html
gwt-fetch ad41-registres "Villa Demo" --first 1700 --last 1710 --page saved.html --filas --name Demo > filas.tsv
```

- The search is the archive's own (`/archive/recherche/etatcivil/n:19?Rech_commune=...&RECH_unitdate_debut=...`).
- The table's columns are read by their **header** (`Vues`, `Cote`, `Commune`, `Paroisse`, `Description`,
  `Années`, `Remarques`), never by position, so a table that comes in another order still reads right.
- `--serie` keeps the call numbers of one series; `--filas` prints rows for `gwt-book-queue --filas`, with the
  parish and the years, and nothing invented where the table gives nothing.
- `--page FILE` parses a page saved from the reader's own browser and asks the archive for nothing. Without it the
  command asks once, and a proof-of-work answer stops it: the same gate as the catalogue search, and the same rule,
  the toolkit does not solve it.

## `locate`: where a word is on a saved image

```
gwt-fetch locate page.jpg --word Testname --word 1650
gwt-fetch locate page.jpg --word Testname --box 0,0,1500,2000
```

It runs Tesseract (install it with its language data, e.g. `tesseract-ocr-fra`; `--lang`, default `fra`) and prints `word`, `read`, `x`, `y`, `w`, `h`, `conf`, `match` in pixels of the original image, ready for `crop --box`. Matching ignores case and accents; a word of four letters or more may be `near` (a misread letter or two), a year is only `exact`. `--box` needs Pillow. Exit 0 found, 1 not found, 2 error. **Tesseract is made for print.** On a manuscript register it misses most words: no hit is never proof of absence.

## `reconcile`: the views a source declares against the files a folder holds

A register that declares seventeen views and a folder of fifteen files looks complete in a listing: nothing says the two in the middle were never downloaded, and the reader finds out when the act they need is one of them.

```
gwt-fetch reconcile 17 --dir /tmp/reg              # a count as it stands
gwt-fetch reconcile /tmp/unit.json --dir /tmp/reg  # a saved answer that carries counts.media
```

| Column | What it is |
|---|---|
| `declared` | The count the source gives. |
| `downloaded` | How many views the folder holds. |
| `missing` | The numbers the count declares and no file carries, or `-`. |
| `extra` | Files numbered past the count, or `-`: another unit, or a wrong count. |

A file counts as a view when its name starts with four or more digits and an underscore, which is what the toolkit's downloaders write; the downloader's `.part` files and empty files are not views yet. The declared count is read from a number or from a saved JSON that carries `counts.media` (an AD37 unit) or `media`; anything else is refused rather than guessed, because a wrong total hides the gaps. Exit 0 complete, 1 views missing, 2 error.

## `band`: the year, the parish and the folio of the header strip

The three things that place an act in a register stand in a strip at the top of the view. Reading the whole view to get them spends the engine on the act; `band` cuts the strip and asks Tesseract for that alone, then picks the three fields out of the words it returned.

```
gwt-fetch band page.jpg                        # the top sixth, with Tesseract
gwt-fetch band page.jpg --band 0,0,1,0.10      # a narrower strip
gwt-fetch band page.jpg --tsv saved.tsv        # a TSV saved earlier: runs nothing
```

| Column | What it is |
|---|---|
| `field` | `year`, `parish` or `folio`. Every field gets a row, read or not. |
| `value` | What was read, or empty. |
| `word` | The word of the strip the value came from. |
| `conf` | Tesseract's confidence for that word. |
| `note` | Why a field is empty, or how it was read: `unmarked number`, `2 different years in the band`, `no word naming a parish in the band`. |

The rules are narrow on purpose. A year is a four-digit number inside 1400-2099, so a shelfmark or a house number in the same strip is not one, and two different years are reported as two rather than hidden behind the one the engine was surest of. A parish is taken only after the word that says it is one (`parroquia`, `parroisse`, `paroisse`, `iglesia`, `eglise`, `villa`, `lugar`, `concejo`...), so a line of the act that falls inside the strip is not read as a parish. A folio is a number the strip marks as one (`fol. 12`, `fº 12v`, with the side letter kept); an unmarked number is taken only when it is the only one there, because on a header a bare number can be the year of the act below, the page of the volume or a shelfmark.

**The foot of the page.** `--footer` reads the bottom sixth instead (`0,0.84,1,0.16`), where a marginal note, an amendment or a correction is written, and prints it line by line: `line`, `text` (the words of the line joined), `words`, `conf` and `dropped`. A word Tesseract is less sure of than `--min-conf` (default 40) is left out of the text and counted in `dropped`, so a note is shown and never invented; a line it read nothing of still gets its row, with the count, and the run exits 1 when no line said anything a reader could use.

`--band` is `x,y,w,h` as fractions of the view and has to sit inside it; `--lang` is Tesseract's language (default `fra`). `--tsv` reads a Tesseract TSV saved earlier and runs nothing, which is how the tests read a strip without the engine. **Tesseract is made for print:** on a printed header or a clear hand the strip is the cheapest way to place a view, on a running hand it returns little, and an empty field is not a page without a year. Exit 0 something read, 1 nothing read, 2 error. Needs Tesseract and Pillow.


**The same header twice.** Consecutive views of one register repeat the same printed header, and a sweep that reads it on every view pays for the same words a hundred times. `gwt-fetch band-align one.png two.png` compares the two strips, allows for the few pixels a scanner drifts between them (`--shift`, default 12) and prints `verdict`, `shift` and `difference`: `same` means the year, the parish and the folio are the ones already read, `different` means this one has to be read. The difference is the mean grey distance over the part the two strips share, and `--threshold` (default 0.06) is where `same` ends. Exit 0 the same, 1 different, 2 error. Needs Pillow.
## `folio-number`: a handwritten folio number, read twice and voted

A folio written by hand in a corner is the datum a citation cannot get wrong: a misread digit sends the next reader to another leaf. One pass of an engine over a hand gives a number with no way to tell whether it is the number, so the same box is read by two page-segmentation modes and the two readings vote.

```
gwt-fetch folio-number page.jpg --box 1180,60,220,120            # two readings, voted
gwt-fetch folio-number page.jpg --box 1180,60,220,120 --previous 11   # the next leaf settles a disagreement
gwt-fetch folio-number page.jpg --tsv-a one.tsv --tsv-b other.tsv     # two readings saved earlier
## `duplicates`: the views of a folder that repeat one already in it

A roll of film photographs one leaf on two frames, and a reader who takes the folder at face value reads the same page twice and counts two acts.

```
gwt-fetch duplicates --dir /tmp/reg
```

| Column | What it is |
|---|---|
| `value` | The number, when the vote carries one. |
| `how` | `agreed` (both models read the same), `continued` (one of them is the next leaf), `undecided`, `single` or `none`. |
| `first`, `second` | What each model read, kept even when the vote decides nothing. |

The rules: only one to three digits, with a side letter when the engine read one, so a year in the same box is not a folio; two readings that differ are settled only when one of them is `--previous` plus one, which is the only tie-break a page offers; and a model that read nothing is not a vote in favour of the other, so that number comes back as `single`. When nothing settles it the row is `undecided` with both readings and the command exits 1: a folio number is not guessed. `--lang` is Tesseract's language (default `fra`), `--box` is `x,y,w,h` in pixels and is required for a view, and `--tsv-a`/`--tsv-b` read two TSVs saved earlier and run nothing. Exit 0 a number, 1 undecided or nothing, 2 error. Needs Tesseract and Pillow.

## `folio-cite`: the citation of one leaf

```
gwt-fetch folio-cite --folio 12 --side v
gwt-fetch folio-cite --folio 12 --corner top-right --book "E-dépôt 209/3"
gwt-fetch folio-cite --folio 12 --side v --read-on r
```

| Column | What it is |
|---|---|
| `cite` | `fol. 12`, `fol. 12v`, or the same after the shelfmark given with `--book`. |
| `side` | `r` or `v`, the side the citation names. |
| `corner` | Where on the leaf the number stands, when it was declared. |
| `read_on` | The side the number was actually seen on, when it was. |
| `note` | What the citation adds about the corner, and that the side was counted from the other one when `--read-on` and `--side` differ. |

`fol. 12v` written on a leaf that only numbers its rectos is a deduction, and a citation has to say so: that is what the note carries. Nothing is added to the citation itself that the leaf does not say. `--folio` is 1 to 9999, `--side` is `r` or `v`, `--corner` is one of the four corners, and anything else exits 2.

## `folio-run`: the folio that does not follow the one before it

A reading log that says 12, 13, 15 has lost a leaf, and nothing in the three numbers says so. `folio-run` walks the folios of a log in reading order and names the one that does not follow the one before it.

```
gwt-fetch folio-run log.tsv                 # one row per view, the folio in the last column
gwt-fetch folio-run log.tsv --allow 13 --allow 14   # leaves known to be missing
```

| Column | What it is |
|---|---|
| `view` | The first column of the row, so the view can be opened again. |
| `folio` | The folio as the log writes it. |
| `problem` | `repeated`, `backwards`, `out of order` or `jump: 14 missing`. |

A log that names leaves (`12`, `13`) is read by leaves; a log that names a side (`12v`, `13r`) is read by pages, because a leaf is two pages and a reader who writes only leaves is not claiming the verso. A jump names the leaves it skips, and a leaf declared with `--allow` is not a jump, because a missing leaf can be known. A row whose last column is not a folio is an error, not a warning. Exit 0 every folio follows, 1 some do not, 2 error.
| `view` | The file that repeats. |
| `same_as` | The first file of the folder that carries the same bytes. |

A repeat is the same bytes, sha256, and nothing else. Comparing layout was tried and dropped: a page reduced to a grid of grey values does not separate two leaves of one register from one leaf photographed twice, because the leaves share their ruling, their margins and their hand, and the drift of a second scan is as large as the difference between two pages. A near-duplicate class was measured on a real register and called distinct acts the same page (0.013 to 0.024 apart), so this command only names what is provably one file. Two views that look alike are for the reader to judge. Exit 0 no repeat, 1 some repeat, 2 error. No Pillow needed.

## `folder-report`: a folder of views in five rows

```
gwt-fetch folder-report --dir /tmp/reg
gwt-fetch folder-report --dir /tmp/reg --json
```

| Row | What it counts |
|---|---|
| `views` | The image files of the folder. |
| `refusals` | Files that cannot be opened as an image, and files that are not images at all: a refusal saved as a `.jpg` or an HTML body beside the views. |
| `holes` | The view numbers the folder skips between the first and the last it holds, as ranges. |
| `duplicates` | The pages it repeats, by the same bytes (`duplicates`): a repeat here is a sha256, not a lookalike. |
| `flagged` | The views too soft or too faint to read, measured by `quality` with its own thresholds. |

Each row carries the names it counted, so the next step is a command and not a search. A refusal is not counted again among the flagged views: a file that cannot be opened is a refusal, not a page to fetch again. Exit 0 a clean folder, 1 something a reader would trip over, 2 error. Offline; needs Pillow.

## `folder-diff`: what changed between two sweeps of one register

```
gwt-fetch folder-diff /tmp/reg-pass1 /tmp/reg-pass2
```

| Column | What it is |
|---|---|
| `what` | `removed` (only the first pass has it), `added` (only the second) or `changed` (both have it with different bytes). |
| `view` | The file of the pass being read: the second one for `added` and `changed`, the first for `removed`. |
| `detail` | Why it is there, and which file the changed one differs from. |

The two folders are matched by the number their names start with, and the bytes are compared with sha256: a second download that came back different is the one thing a comparison of names alone never shows, and it is worth opening. Exit 0 no change, 1 some change, 2 error. Offline.

## `catalogue-check`: what the catalogue says a roll holds, against the folder

```
gwt-fetch catalogue-check --catalogue roll.json --dir /tmp/roll
```

The catalogue is the shape a roll needs: each unit's shelfmark and the views it occupies, both ends included.

```json
{"roll": "DEMO-1", "units": [{"shelfmark": "GG 12", "views": [1, 240]},
                             {"shelfmark": "GG 13", "views": [241, 380]}]}
```

| Column | What it is |
|---|---|
| `shelfmark` | The unit as the catalogue writes it. |
| `declared` | How many views the catalogue gives it. |
| `found` | How many of those are on disk. |
| `missing` | The view numbers inside its range that are not, or `-`. |
| `outside` | Files whose number falls in no unit, counted on the last row: another roll, or a wrong catalogue. |

A unit with no views, a range that runs backwards and two units that overlap are refused: a catalogue that cannot say where a unit starts cannot be compared with a folder. Exit 0 complete, 1 something missing or outside, 2 error. Offline.

## `intruders`: the views that do not look like the rest of the book

```
gwt-fetch intruders --dir /tmp/reg
```

| Column | What it is |
|---|---|
| `view` | The file that does not look like the book. |
| `why` | Which of the three measures is far from the folder's median, and by how much. |

A book is consistent: its pages come back at the same size, with a like share of ink and a like number of lines of writing. Every view is compared with the folder's own median on those three, and a view far from them is one to open before reading: a cover of another register, a leaf of another hand, a page bound in by mistake. A line of writing is counted as a run of inked rows, not as an inked row, so a thick hand and a thin one are on the same footing and the share of ink is left to say how much the page carries. It decides nothing, it points. Fewer than three views have no median to be far from and are refused. Exit 0 all alike, 1 some apart, 2 error. Needs Pillow.

## `reading-log`: which views were opened, which were not and why

```
gwt-fetch reading-log --dir /tmp/reg --log /tmp/reg/log.tsv
```

The log is one row per view: the file name, the state and the reason. A header line is skipped: a first row whose second cell is not a state is the column names, not a view.

```
0001_view.png	si
0002_view.png	no	salio borrosa
```

| Column | What it is |
|---|---|
| `view` | Every view of the folder, and any view the log names that the folder does not have. |
| `state` | `opened`, `not opened`, `unrecorded` or `not in the folder`. |
| `detail` | The reason a view was not opened, or why the log does not settle it. |

A view the log never names is `unrecorded`, which is a hole in the audit and not a view that was read; a view marked as not opened without a reason is a decision nobody can check afterwards. The state is read in Spanish or English (`si`, `sí`, `yes`, `1` for opened; `no`, `n`, `0`, `skipped` for not). Exit 0 every view settled, 1 some view unsettled, 2 error. Offline.

## `touraine`: civil registers of Indre-et-Loire (AD37)

`archives.touraine.fr` serves its digitised civil registers (cotes `6NUM...`) without a browser. `search` lists registers and `pages` lists or downloads their images. It is read only and keeps to one request a second whatever `--delay` says.

```
gwt-fetch touraine search "Commune 1793-1802"      # ark, title, dates, cote (80 results a page, --start for the next)
gwt-fetch touraine search --table "Commune naissances" --page 1   # table mode sorted by cote: ark, cote, date, place, kind, medias, title
gwt-fetch touraine catalogue "Exampleville"        # year and cote, with source provenance; mocked fixtures only so far
gwt-fetch touraine units --parish "Exampleville" --cote DEMO-9/999   # date, cote, medias, kind, ark of one parish
gwt-fetch touraine pages ARK --list                # page number, page URL, page uuid
gwt-fetch touraine pages ARK --pages 40-44 --out /tmp/reg
```

- `pages` uses 1-based image ordinals: image 1 is API index 0. The API uses inclusive zero-based ranges and may return a list for the first range or an object keyed by index for later ranges. Requested page ranges are clipped to the available ordinals before enumeration. These ordinals are not manuscript folio labels or proof of historical `vNNN` citations. Compare the exact image UUID before citing. Older downloads made before this correction omitted the first image and had shifted `pNNNN` filenames; do not reuse those filenames as view evidence or silently relabel old manifests. Use a trusted private local output folder owned by the current user; a new output folder is created with mode 0700. Existing folders accessible to others and legacy manifests without mode 0600 are refused, even on a repeat that would not download anything. Review and restrict the folder and manifest yourself or use a new private output folder. If an interruption leaves a finished image without a manifest row, Touraine can recover the row without fetching the image again only when its private receipt matches the exact filename, file identity, byte hash and both source URLs. An unverified or replaced image is never relabelled. If a manifest row already exists but the image is missing from both the folder and rawstore, the command stops before requesting images and leaves the row untouched. A receipt left after manifest replacement is cleared only after confirming the image and recorded hash. The receipt contains source URLs, so keep this folder private.
- `units --parish NAME [--cote COTE]` walks the table search (80 rows a request, `--max-pages` 1 to 100, default 20), keeps the rows whose `Lieu` holds that name (case and accents ignored) and, with `--cote`, that cote and what hangs under it, and prints them sorted by date. A range stays as the site writes it. Exit 1 when nothing matches or the ceiling is reached. A year that is not listed is not proof that no register exists. Offline tests only, on invented table snippets.
- A 403 from archives.touraine.fr is a deliberate block: `touraine` and `iiif` say so, stop and do not retry (`ad37-units` keeps its own message about the viewer session). Do not change the User-Agent to get past it.
- `search --table` asks for the site's table mode sorted by cote (`mode=table`, `sort=referencecode_asc`), 20, 40 or 80 rows a page (`--per-page`, `--page` from 1; the stderr line names the next page). The ark and the cote stand in the same row, so the registers of one place are listed in cote order without opening each record. The site's own `-` for an empty cell becomes an empty cell; any other cell starting with `=`, `+`, `-` or `@` gets a leading quote. `--start` and `--limit` belong to the list mode and are refused with `--table`, as are `--page` and `--per-page` without it, whatever their value, even the default one (exit 2, before any request). In list mode `--limit` must be nonnegative; 0 prints only the header. A result count above 10 000 is shown as such by the site, so narrow the query.
- `catalogue "<place>"` follows the same table search from page 1, with 20 rows requested per page by default. It sends the place as a query value unchanged, including a leading `=`. Output is TSV sorted by numeric year, cote and ARK: `year`, `cote`, `ark`, `date`, `place`, `kind`, `medias`, `title`, `conflict`, `query`, `record_url`, `source_url`, `source_page`, `source_row`. Each register has a row for each year of its inclusive range; unknown dates have one `year=unknown` row. Rows are emitted in that order without holding the full register-by-year expansion in memory. Source page and row are 1-based; the source URL includes the query and pagination parameters. No records are deduplicated by cote: different ARKs with the same cote keep both records and flag both as conflicts. Different metadata for one ARK also flags a conflict and keeps both rows. Exact repeats of a parsed record are printed only once, with the first source URL, page and row. The repeated occurrence and its URL, page and row are reported on stderr. All TSV cells have whitespace flattened and leading spreadsheet formula characters quoted.
- Catalogue completeness is currently **UNKNOWN**: this repository has no captured positive terminal-page contract for Touraine. Certification would require the expected complete site layout/structure together with a site-owned terminal/no-results marker established by captured source fixtures. Neither an empty (or header-only) `results-table`, nor absence of a `next` relation or known challenge wording proves completion. No live-site marker has been guessed. The parser stops at an empty table, retains earlier rows and provenance, and gives the missing contract as its incomplete reason. **All catalogue gap claims are withheld**, with exit 1, `pagination=incomplete`, `completeness=UNKNOWN`, `coverage=incomplete`, and no `uncovered=` output.
- Every table row must be a parsed record, its recognised following context row, or a header containing only header cells. Unrecognised or partly parsed tables, next links on empty tables, repeated rows, transport errors and refusals stop collection with a reason. On detecting repeated rows, the catalogue retains all distinct rows already parsed, including distinct rows on the page with repeats, but does not request another page or mark the output complete. A short populated page without repeats requests the following page. `--max-pages` is a request ceiling from 1 to 100 (default 100), including the terminal-page candidate; reaching it leaves pagination incomplete. `--per-page` accepts 20, 40 or 80. Blank places and invalid options exit 2 before any request. Requests use the shared host pacing, follow no redirects and retry no refusals.
- Coverage also requires a nonempty result set whose dates are all exact four-digit ASCII years or ascending inclusive ranges (`1700-1702`, also with an en dash), present cotes, no conflicts, and explicit row `Lieu` metadata establishing one place throughout. Place identity uses Unicode NFC, case folding and collapsed whitespace only; accents, punctuation and spelling differences remain significant. Missing or mixed places, list separators or conjunctions, repeated place labels, line breaks or multiple place links withhold gaps. Query text and titles never establish place scope. Unknown or approximate dates withhold gaps. These checks remain necessary even if a terminal-page contract is established later; they do not prove survival, digitisation, every record type's coverage, or anything outside the returned dated span.
- Validation is **offline parser proof, not actual archive compatibility**. Existing Touraine table snippets are invented and do not capture a legitimate complete terminal page. Earlier positive tests incorrectly certified synthetic empty tables; that oracle was unsafe because denial and challenge pages can contain the same table. Independent denial-title, non-English human-challenge, reCAPTCHA-widget and unmarked-empty-table cases now all withhold gaps while preserving rows/provenance. No terminal positive control was added without source evidence. Date-union and explicit-place guard unit tests use an assumed completeness input solely to exercise those guards; they do not establish parser completion. No archive was fetched.

## `murcia`: demographic registers of Murcia city archive

`archivo.murcia.es` serves the page images of the Registros demográficos de Murcia (1841 to about 1880) without a session, at `https://archivo.murcia.es/fondos/pdf.raw?query=id:"00<id>"&page=<n>&jpeg=true`. Each book has an index of first names, and the letter you want sits in a different place in each book. Opening every page to find it is slow; a contact sheet is not. `pages` and `sheet` take a book ID of four to ten ASCII digits (`0`–`9`) and pad it to ten digits.

For a documented location rather than an image, use `gwt-fetch murcia cite --visor URL --cota "RD 123" --pagina 1 --total 100`. Copy the book link and call number from the official catalogue, and the page and total from the viewer. The JSON keeps the book link and viewer page separate: it does not claim the URL points to that page or that the ordinal is a manuscript folio. The entered values have not been independently verified. `cite` does not use the network, read the document, download a PDF or JPEG, or make an unsuccessful consultation look like a missing record.

The public consultation example was manuscript RD 988 (marriages, 1841), page 1 of 292. This confirms the viewer can be used for a citation, not that automated image download or reuse is allowed for any collection.

- `murcia pages ID --pages 55-60` downloads those pages, one `manifest.tsv` row each, and skips pages already saved. A page that answers with something other than an image (a login or error page) is a failure and is not saved. The archive also fails without an error status: its "504" notice comes as an image of exactly 31251 bytes, an empty body, or a byte-identical copy of the previous page (its way of marking a permanent gap); all three count as failures and get the retry rounds. The archive answers 504 at random, so after the first pass the failed pages get `--page-retries` extra rounds (default 2), waiting `--retry-wait` seconds (finite and nonnegative, default 10) before each one; a page that still fails after the last round is listed and the run exits 1. Both `pages` and `sheet` accept at most 200 distinct pages per run. Overlapping ranges count each page once, in first-requested order. An oversized selection is refused before any request or output file is opened.
- `murcia sheet ID --pages 55-114 --out sheet.jpg` writes one JPEG: the top fifth of every page, scaled to 300 pixels wide, six tiles a row, the page number in red. The letter headers and the point where the index turns into acts are readable on it. Open only the pages of your letter afterwards, two side by side. It needs Pillow. It downloads one page at a time; `--threads` up to 8 is faster and less polite.
- `murcia letter TABLE.csv RD1031 S` prints where a letter starts from a table you keep, with the columns `libro_RD,id_pdf_raw,letra,pagina_inicio,paginas_indice_letra`. A book or letter that is not in the table exits 1 and tells you to sweep it with `sheet` and add a row. The table is yours: the tool never writes it.

Exit status follows the rest of `gwt-fetch`: 0 when everything asked was done, 1 when a page failed.

## `viewmap`: which downloaded views are probably blank

A sweep of a register costs one image read per view, and reading is the slow step. Blank endpapers and printed placeholder cards are much smaller files than pages with writing. `viewmap` is offline: it measures the files in a folder and never opens the network or an image.

```
gwt-fetch viewmap --folder /tmp/reg                 # table on stdout, count on stderr
gwt-fetch viewmap --folder /tmp/reg --threshold 0.4 --write   # also saves viewmap.tsv in the folder
```

- Columns: `file`, `bytes`, `ratio_to_median` (size divided by the median size of the folder, three decimals) and `flag`, which is `suspect_blank` when the ratio is below `--threshold` (default 0.55; a ratio equal to the threshold is not flagged).
- The files are the names in `manifest.tsv` when it lists any, otherwise every image file in the folder (`.jpg`, `.jpeg`, `.jp2`, `.png`, `.tif`, `.gif`, `.webp`, `.pdf`, any letter case). Names that are missing, are not images, repeat an earlier name, or carry a folder part (`../x.jpg`, `sub/x.jpg`, an absolute path) are skipped, so only files directly inside the folder are measured. File names keep their exact spelling. A tab, line break or quote in a name is escaped as a quoted TSV field; use a quote-aware TSV reader rather than splitting the output into lines or tabs.
- When the median size is 0 (more than half of the files are empty) there is no ratio to compare with: an empty file is flagged `suspect_blank` and every non-empty file gets a blank ratio and no flag.
- The TSV and stdout may contain private file names. Use the command locally, keep its output private, and use a trusted folder. Treat names as text when importing into a spreadsheet; do not evaluate them as formulas. Without `--write` no file is created. With it, `viewmap.tsv` is owner-only (0600) and a destination link is refused. Exit 2 on a missing folder or a read/write error; diagnostics omit local paths. The CLI writes UTF-8 bytes to stdout regardless of the terminal encoding, identical to the saved report. If stdout itself fails after `--write` saved the report, the local report remains saved and the CLI reports the output error.
- The flag is a hint, not a verdict: a lightly written page can be small and a blank page with show-through can stay near the median. Confirm a view before reporting a range as read, and record what was read with `coverage`.

## `refetch`: ask again for the views a source refused

A burst of downloads is answered, sooner or later, with an HTML error body or a small challenge image where a view should be. `viewmap` marks those `refused`, and they are not blank pages: the act was never seen. `refetch` goes back for them.

```
gwt-fetch refetch --folder /tmp/reg                  # dry run: says what it would ask for
gwt-fetch refetch --folder /tmp/reg --apply --max 10 --wait 5
gwt-fetch refetch --folder /tmp/reg --apply --max 10 --rounds 3 --round-wait 60
```

- It reads the folder's `manifest.tsv`, takes the `image_url` of each refused file, and asks that URL again.
- What arrives is judged before anything is written: an error body, an empty answer or a small square challenge is a refusal, and a refusal is **never** written over the file. Only a plausible view replaces it.
- `--rounds N` asks again, after `--round-wait SECONDS` (default 30), for the views that were still refused at the end of the round before (default 2 rounds). A refusal that arrives with a burst often lifts by itself a minute later, and the second pass is the one that gets the view; the view that arrives in a later round says so in its `round` column.
- `--max N` stops each round after N views (default 20) and the rest are reported as left for the next run, so a run asks at most `--max` times per round and never insists past it. `--wait SECONDS` spaces the requests to the same host (default 2): the point is to be let back in, not to insist. The wait is applied once: the command spaces its own requests, and the client it uses is built without a delay of its own, so a run does not wait twice between two requests. A body that is neither text nor an image a reader could use counts as a refusal, so it is never written over a view.
- Without `--apply` nothing is written; `--json` gives the same rows for a lane.

A run ends with the counts on stderr: refused views found, fetched (or would fetch), still refused, and left for the next run, with the cap of each round and how many rounds the run made. Exit 2 when the folder is missing or has no `manifest.tsv` with an `image_url` column.

## `strips`: ask again for the band that came back soft, not for the whole page

A page can arrive sharp at the top and soft at the bottom: a scanner that lost focus on one pass, a burst that clipped part of the image, a fold the lens never resolved. Asking the source for the whole page again costs the whole page in bytes and in the archive's time. When the view came from a IIIF Image API, the same server will cut one band out, so `strips` asks for the band and pastes it back into a copy of the page.

```
gwt-fetch strips --folder /tmp/reg                  # dry run: says which bands it would ask for, and their bytes
gwt-fetch strips --folder /tmp/reg --apply          # writes strips/ beside the views
gwt-fetch strips --folder /tmp/reg --apply --parts 8 --share 0.6 --out /tmp/fixed
```

| Column | What it is |
|---|---|
| `file` | The view the band belongs to. |
| `band` | Which band of the page, counting from the top, or empty when there was nothing to ask for. |
| `region` | The `pct:` region the request asks for, at `full` size: the band at its own resolution, not a rescaled cut. |
| `bytes` | What the cut weighed, against the page it came from in the stderr line. |
| `outcome` | `pasted into <stem>_strips.png`, `would paste (dry run)`, `nothing to repeat`, `no region to ask for: the URL is not a IIIF image`, `still refused: nothing was pasted`, `the cut came back smaller than the band: nothing was pasted`, or `left for the next run (cap reached)`. |

- A page is measured in `--parts` horizontal bands (default 6) with the same sharpness measure `quality` uses, and a band is asked for when it is below `--share` (default 0.5) of the page's own median band. It is never compared with another page: one page scanned worse than its neighbours is a page, not a band.
- A band with no ink in it is paper, not a band that came back soft. Paper has no edges, so the measure that finds a blurred line also finds a blank half page, and asking for that band would cost bytes for nothing.
- A cut that arrives smaller than the band it should fill is not pasted: a rescaled cut reads worse than the band it would replace. A refusal body is never pasted either.
- Nothing is overwritten: copies go to `strips/` (or `--out`), named `<stem>_strips.png`, and a name that already exists is left as it was. `--max` bands (default 20) stop the run, and the rest are reported as left for the next run. Without `--apply` nothing is written; `--wait` spaces the requests to the same host (default 2). Needs Pillow.

## `enhance`: bring faded ink back, but only when it measures better

A page can be hard to read for reasons that are not the hand: paper that has yellowed, a photograph taken through a guard, ink gone grey, or the grain of a microfilm over the strokes. Four clean-ups answer that, and each is measured before it is kept.

```
gwt-fetch enhance --folder /tmp/reg --mode normalise          # dry run
gwt-fetch enhance --folder /tmp/reg --mode stretch --apply    # writes enhanced/ beside the views
```

| Mode | What it does |
|---|---|
| `normalise` | Divides the page by a blurred copy of itself: the paper's tone goes, the strokes stay. |
| `stretch` | Spreads the grey levels between the page's own ink and paper. |
| `threshold` | Keeps only the ink, cut against a local mean, so a shadow across the page does not swallow half of it. |
| `clahe` | Local contrast: the page is cut into 4x4 tiles, each one is spread over its own grey levels with a clip limit that keeps plain paper from being burned white, and the sixteen results are blended with bilinear weights so no seam shows. |
| `despeckle` | Takes the grain and the specks out: a pixel of ink with fewer than two ink neighbours is grain, unless it touches the rest of a stroke, which is how a stroke ends. The paper it leaves is the page's own, not white. |

The measure is the same one `quality` uses: paper minus ink over the full grey range, taken on a copy no larger than the 900 px `quality` reads, so a page's numbers compare with a `quality` run and do not depend on how big the scan is. `despeckle` is judged on its own measure, the share of the ink that is grain, because taking a speck out does not move a percentile and the contrast would say nothing about it: it is kept when the page had at least `0.02` of its ink as grain and at most half of that grain is left. A clean-up is kept only when the page was **not readable to begin with** (below `0.55`) and the clean-up gains at least `0.05`; otherwise the page is left as it was and the run says `nothing to bring back`. That is what stops `threshold` from turning a faint page into a black rectangle: it measures worse, so it is not kept.
A series that reads well with other numbers repeats them from a data file instead of editing the tool. `--preset` takes a JSON file of named presets and `--preset-name` says which one; a file holding a single preset needs no name, and a file holding several refuses to guess and lists them.

```json
{
  "microfilm": {"blur": 9, "k": 0.2, "margin": 0.05, "readable": 0.55},
  "flatbed":   {"blur": 5, "k": 0.3, "margin": 0.08, "readable": 0.65}
}
```

`blur` is the radius of the copy the page is divided by or cut against (`normalise`, `threshold`), `k` how far below the local mean a pixel counts as ink (`threshold`), and `margin` and `readable` are the two numbers of the keep rule below. A preset that sets anything else, or a number outside its range, is refused by name before a single page is measured: a typo must not become a silent default.
| `showthrough` | Mirrors the view and divides out the paper, so the ink of the other face reads the right way round: ink on the back of a sheet shows through the front as a faint mirror image of itself. A hint of what the other face may say, never an act read. |
| `stroke` | Pushes a faint stroke away from the paper: a pixel whose neighbours run with it in a line is doubled, and a speck, which has no neighbours, and ink that already reads dark are left exactly as they are. |
| `debleed` | Flattens to paper everything within 25 grey levels of the page's own paper: that is the ink of the other face showing through, not a hand. A faint act, which is darker than the bleed, survives the cut. |

The measure is the same one `quality` uses: paper minus ink over the full grey range, taken on a copy no larger than the 900 px `quality` reads, so a page's numbers compare with a `quality` run and do not depend on how big the scan is. A clean-up is kept only when the page was **not readable to begin with** (below `0.55`) and the clean-up gains at least `0.05`; otherwise the page is left as it was and the run says `nothing to bring back`. That is what stops `threshold` from turning a faint page into a black rectangle: it measures worse, so it is not kept.

The copy that is written is the page at the size it was saved in: only the measure is taken on the smaller copy, and the clean-up is applied to every pixel there is. A 2000x1400 scan gives a 2000x1400 copy; a "cleaner" copy at 900 px would have lost 77% of the page and could read worse than the page it replaced.

Nothing is overwritten: `--out` pointing at the folder itself is refused, and so is a name that already exists. Copies go to `enhanced/` (or `--out`), named `<stem>_<mode>.png`; without `--apply` nothing is written. A file that is not an image at all, an empty one or text saved as `.png`, is refused by its name in one line and the rest of the folder is still measured: one bad file does not stop the run. Needs Pillow.

`showthrough` is the one mode that is not a clean-up of the page in front of you. Ink on the back of a sheet comes through as a faint mirror image, so the view is mirrored, which puts that writing the right way round, and the paper's tone is divided out, which leaves the strokes that came through. The copy is a hint and never an act read: the page's own writing is mirrored with it, and a stroke that came through is thinner and greyer than the hand that wrote it. The keep rule is this mode's own, because contrast cannot see what it does: the paper and ink percentiles of a page with its own hand on it barely move when the other face's ink comes out. The copy is kept when the page's faint band (ink between 4 and 60 grey levels below the paper) deepens by at least 8 grey levels, measured on the page at the size it was saved in, because a downscaled copy loses exactly the faint strokes this mode exists for. A page with no faint ink at all has nothing to widen and is left alone.
`stroke` is for a hand that is running out: strokes a few grey levels above the paper, hard to tell from grain. What separates them is direction, so each pixel is compared with its two neighbours along four directions and, where one of those pairs is ink as well, its distance to the paper is doubled. Only ink between 4 and 60 grey levels below the paper is touched, so a stroke that already reads dark is not burned, and grain, which has no neighbours, is left as it is. Because contrast does not see this, the mode is judged on the middle grey of the page's faint ink: it is kept when that drops by at least 4 levels.
`debleed` is the counterpart of `showthrough`: it takes the other face away instead of reading it. Ink on the back shows through as a layer only a few grey levels below the paper, far lighter than any hand that wrote on the front, so everything within 25 grey levels of the page's own paper becomes that paper and the rest is left exactly as it is. The cut is absolute in grey levels and the paper is the page's own, not white; a genuinely faint act, which is darker than the bleed, survives it. Because the page may already be readable, `debleed` is judged on what it takes away rather than on contrast: it is kept when at least `0.005` of the page was bleed and at most half of that is left.

`clahe` answers a page that reads in one part and not in another: a photograph taken through a shadow, a register whose ink fades from one edge to the other. Stretching the page as a whole cannot fix that, because it moves both parts together, so each of the 4x4 tiles is spread over its own levels instead, with a clip limit of 2.0 over its flat share so a tile of plain paper is not turned white, and the sixteen results are blended with bilinear weights: at any pixel the weights add up to one, which is what keeps the seams invisible.

Contrast measured over the whole page does not move (its percentiles are the same before and after), so the mode is judged on the median ink contrast of the tiles, and kept when that gains at least 0.02.

## `straighten`: level a page, cut a scanner frame, split a double page

Three things make a readable page read badly, and all three are geometry rather than ink: a page a degree or two off level, the black frame a flatbed leaves around it, and two pages in one image with the fold near the middle.

```
gwt-fetch straighten --folder /tmp/reg                    # dry run: says what it finds
gwt-fetch straighten --folder /tmp/reg --apply            # writes straight/ beside the views
gwt-fetch straighten --folder /tmp/reg --apply --out /tmp/level
```

| Column | What it is |
|---|---|
| `angle` | The skew `quality` measures, in degrees, applied to the copy. |
| `frame` | The page box inside a scanner's black frame, or `none`. A frame row has to be dark all the way across, so a line of text is never mistaken for one. |
| `fold` | The x of the fold of a double page, or empty. The fold is the brightest, emptiest column around the middle, and it has to stand at least 20 grey levels above the window's middle column: a single page has no such column, so it says nothing rather than cutting a page in two. |
| `dewarp` | With `--dewarp`, how far the columns had to move, in pixels, to take the curvature of an open book out: the largest shift the page needed, or `0` for a page that is already straight. |
| `out` | The name of the copy. With a fold, `<stem>_left.png` and `<stem>_right.png` are written too. |

Nothing is overwritten, and the command refuses rather than risk it: `--out` pointing at the folder itself is refused (the copies would land on the originals, and a straightened page cannot replace the view it came from), and so is any name that already exists in the output folder. The copies go to `straight/` (or `--out`) and each keeps the name of its original. `--no-deskew`, `--no-frame` and `--no-split` turn each part off; without `--apply` it writes nothing. A file that is not an image at all is refused by its name before it is measured, in one line, and the rest of the folder is still levelled. Needs Pillow.

### `--dewarp`: the curve of an open book

A book does not lie flat: the text near the gutter sits lower than the text at the edges, so a line of ink that is straight at the edge bends towards the fold, and a reader's crop taken by the eye cuts a line in two. `--dewarp` measures the page in 24 bands of columns, compares each band's rows of ink with the sharpest band's, and moves every column back up by the shift that lines its rows up again. The shifts are chosen together, with a penalty on jumps between neighbouring bands, because the lines of a register repeat every few pixels and one band alone cannot tell a real shift from a whole period; a band where no shift beats standing still stays where it is, and a page that needs no shift comes back as the same file, not a resampled copy. The `dewarp` column says the largest shift the page needed, and the summary line counts the views with a curved fold.

```sh
gwt-fetch straighten --folder /tmp/reg --dewarp --apply
```

It is for an open book read whole; a single page from a flatbed is straight and the run says `0`.

## `quality`: whether a saved view can be read at all

`viewmap` says which views are probably blank. `quality` answers the other question, the one that comes before: is there anything in this file a reader could read, and how good is it. It measures every view in a folder, offline, and prints one row per file.

```
gwt-fetch quality --folder /tmp/reg
gwt-fetch quality --folder /tmp/reg --json
gwt-fetch quality --folder /tmp/reg --out quality.tsv
gwt-fetch quality --report --folder /tmp/reg-1835 --folder /tmp/reg-1840 --folder /tmp/reg-1844
```

| Column | What it is |
|---|---|
| `sharpness` | Variance of the Laplacian: the higher, the more edge there is to read. A view that came back soft, rescaled or out of focus sits far below its own folder. |
| `ink_contrast` | Paper minus ink over the full grey range, taken from the page's own 95th and 5th percentiles, so one speck does not decide it. `1.000` is black on white; `0.200` is a faded entry on grey paper. |
| `skew` | The rotation, in degrees, that makes the rows of ink line up best. Measured in half-degree steps within three degrees. |
| `px_per_line` | The distance between two lines of text, in the pixels the file was saved in: the ink of each row is measured against the paper of that same row, the rows of ink are grouped into bands, one per line, and the column is the median distance between two band centres. A row counts as a line when it carries a third of the ink between the page's quietest rows and its darkest, so a grey photograph of a page measures its lines as a white scan does, and a page whose paper is darker than its ink is turned the right way up first. Empty when the page has fewer than two lines to measure. 9 px type is a page a reader can only guess at, 30 px is comfortable. |
| `flag` | `blank`, `soft`, `faint`, `pitch?`, `skew at limit`, `exif turned`, in any combination, or empty. A file that is not an image at all (a refusal body saved as `.jpg`) is `unreadable` and is left out of the folder median. |

Softness is asked twice, against `--blur-threshold` (default 120) and against half the folder's own median, because a register scanned at a lower resolution is soft as a whole and that is not a fault of one view. The stderr line carries the counts and the median the comparison used.

Three things the numbers cannot say for themselves are named instead of being left to the reader. A view with almost no ink is `blank`: the plate a viewer serves between two registers is not a page, it is not called soft for having no edges, and it stays out of the folder's medians. A page whose ink is a title or a stamp is measured on that ink and not on the white around it, so a crisp cover is not soft for being almost empty. And `pitch?` marks a line pitch that is not a measurement to use: a page a degree or more off level smears its rows of ink and reads a pitch larger than it has, and a page whose rows did not group into two lines has none, so both are said rather than published as a number. `--report` counts them: `blank` and `pitch_unreliable`, and its `px_per_line` is the median of the pages that can support one. Two more marks say when a number is the edge of what was searched rather than a reading. `skew at limit` means the page is at or past two degrees off level, the far end of the half-degree search, so the `skew` column is the last step it took and the page is more tilted than the number says; the summary counts those pages instead of folding them into the worst skew. `exif turned` means the file carries an EXIF orientation and a viewer would turn it, so the page was measured the way it is seen: a photograph saved on its side is described as the upright page it looks like, not as a sideways one. On a printed form the pitch measures the form's layout, not the size of the type.

`faint` is refined by the page's own quarters: a page whose ink is low in the whole view but still stands out in one quarter is `faint`, and a page where no quarter reaches the threshold is `illegible`. The difference is the decision a reader has to make: `faint` is read, carefully, and `illegible` is fetched again, because there is nothing anywhere to read harder.

### `--report`: one row per folder

A lane with three hundred views to read does not want three hundred rows to decide with. `--report` measures the same folders and prints one row per folder, so the folders are compared before any of them is opened:

```
gwt-fetch quality --report --folder /tmp/reg-1835 --folder /tmp/reg-1840 --folder /tmp/reg-1844
gwt-fetch quality --report --folder /tmp/reg --json
gwt-fetch quality --report --folder /tmp/reg-a --folder /tmp/reg-b --out folders.tsv
```

| Column | What it is |
|---|---|
| `folder` | The folder's own name, not its path: the report is as private as the names inside it. |
| `views` | How many files the folder holds, `unreadable` how many of them are not images at all. |
| `px_per_line` | The median distance between two lines over the views that have one, empty when none of them does. |
| `sharpness` | The folder's median sharpness, so a register scanned soft as a whole shows it in one number. |
| `ink_contrast` | The folder's median paper-to-ink distance. |
| `skew` | The worst skew in the folder, in degrees: the one page that needs levelling. |
| `soft`, `faint` | How many readable views carry each flag. |

The stderr line sums the report and names the tightest folder (`the tightest folder is 12.0 px per line, in reg-1844`), which is the one whose acts will be hardest to read. `--report` with no `--folder` measures the current directory, one row. Several `--folder` without `--report` is refused: one folder at a time, or `--report` for the comparison.

The command reads local files only: it never opens the network, and an `unreadable` view is reported, never measured as if it were blank. Treat file names as private, as with `viewmap`. Needs Pillow. Exit 2 on a missing folder or a write error.

`--regions` measures each quarter of the page as well and names the one to fetch again: a page is rarely soft all over, it is soft where the lens was or where a fold stood up, and the number for the whole page hides that. The `regions` column carries the four sharpness numbers in the order `top-left/top-right/bottom-left/bottom-right`, and `worst` names the quarter that stands below `0.6` of the page's own median, empty when none does. The summary counts the views with a weak quarter.

## `doubt`: whether one crop can be read, and why

`quality` measures a folder. `doubt` judges the thing a reader actually reads: **one crop**, with the numbers behind the answer and a reason from a closed list, so the same crop gets the same answer from any reader and a lane can say why it left a field open instead of saying it felt difficult.

```
gwt-fetch doubt /tmp/reg/v-042_box-178-240-533-144.png
gwt-fetch doubt /tmp/reg/v-042.jpg --box 178,240,533,144 --script procesal
gwt-fetch doubt /tmp/reg/v-042.jpg --json --as-doubtful
```

The verdict is `LEGIBLE`, `DUDOSO` or `ILEGIBLE`, and it carries the pixels per line against the floor of its script, the ink contrast, the sharpness, the skew and the share of ink it found. Exit 0 for legible, 1 for doubtful, 3 for illegible, 2 for an error, so a lane can branch on it the way it branches on any other command.

| Script | Floor, pixels per line | Why |
|---|---|---|
| `humanistic` | 18 | A hand read from wide strokes needs less pitch than a procesal one. |
| `procesal` | 22 | Dense legal hands lose a letter first at the same pitch. |
| `printed` | 14 | A form's layout is not the size of the type, and its pitch is not the reading's measure. |

A crop below its floor is `doubtful`; below three quarters of it, `illegible`, because the first asks for a second reading and the second asks for the view to be fetched again rather than read harder. The reasons are a closed list: `blur`, `faint`, `tilt`, `fold`, `bleed`, `crop-edge`, `stain`, `empty`, `hand-change`, `wrong-page`, `unmeasured`. A count by reason only means something if the words are fixed, so nothing outside that list is printed.

`unmeasured` is the reason a crop of one or two lines gets, and it is not a fault: a surname on a slip of paper has no line pitch to measure, and the verdict then rests on what can be measured, the contrast and the sharpness. The same goes for `tilt`, which is read off the rows of ink and is not named when there are no rows to be off level. And the contrast of a crop is taken from its own 1% extremes rather than from the percentiles a whole page is measured with, because a crop is mostly paper when it holds one line and mostly ink when it is cut to the writing: either way the page's percentiles would call black on white a contrast of zero.

Two rules keep the verdict honest. A crop with almost no ink is `empty` and nothing else: a plate the viewer served has no stroke to be soft about. And a page a degree or more off level also says `tilt`, because the pitch of a smeared page is not a measurement. `--as-doubtful` gives the numbers for a crop below its floor and marks the verdict as declared, which is what a lane does when it must read anyway and wants the doubt on the record. The declaration does not change the state or the exit code: the state is what the numbers say, and a lane that treats a declared reading as acceptable branches on the `declared` field, not on the code. The verdict carries its own version, so a threshold that changes later does not make an old verdict unreadable.

`--box x,y,w,h` cuts the crop first, writes it beside the original with the box in its name, and judges that: the reading unit is the crop, and a page can be legible everywhere except the corner where the surname is. A box that does not fit, a file that is not there and a file that is not an image are refused with the reason, not with a traceback.

## `ocr-screen`: what an OCR pass over a page is worth

An OCR pass over a register is a screen, never a reading: it says where to look. `ocr-screen` reads the word table Tesseract writes and says what that pass is worth, without pretending to transcribe the page.

```
tesseract page.jpg stdout -l fra --psm 11 tsv > page.tsv   # the table ocr-screen reads
gwt-fetch ocr-screen --tsv page.tsv                        # which bands can be trusted
gwt-fetch ocr-screen --tsv page.tsv --bands 6 --min-conf 50 --band-conf 65 --json
## `ocr-vote`: two engines, one page, a vote per word

Two engines make different mistakes, and on one page they rarely fail on the same word: what they agree on is worth more than either alone, and what they disagree on is where a reader should look. `ocr-vote` reads the same page twice, as two word tables in the shape Tesseract writes (another engine's output is converted to that shape first), and lines them up by position.

```
gwt-fetch ocr-vote --first tesseract.tsv --second other.tsv
gwt-fetch ocr-vote --first a.tsv --second b.tsv --json
## `ocr-expect`: whether the OCR fits the act it claims to be

A screened pass is worth reading only if it looks like the act it came from. An entry that should name one person, carry one year and hold the formula of the act ("hija de", "viudo de") either holds them or it does not, and an OCR that fits none of them is not a poor reading of that act: it is a reading of something else, or of a page half in shadow.

```
gwt-fetch ocr-expect --tsv page.tsv --name "Juan Corbela" --year 1732 --formula "hija de"
gwt-fetch ocr-expect --text page.txt --name "Juan Corbela" --year 1732 --json
## `ocr-nouns`: the names a pass read, and which of them the toolkit knows

Before anyone reads the ink, a screened pass can say which names are on the page and whether those names are already in the tree: a surname the table holds is a spelling to look for in the entries already read, one of its known spellings is a variant to link with it, and anything else is a name nobody has entered yet.

```
gwt-fetch ocr-nouns --tsv page.tsv --variants variants.json
gwt-fetch ocr-nouns --text page.txt --variants variants.json --json
## `ocr-formulas`: what the act says it is

An act says what it is in formulas, and a name means nothing until the formula around it is known: the same surname is a father after "hijo de" and a godfather after "fue su padrino". Reading the names first reads the act backwards. `ocr-formulas` reads the pass for its formulas over a text with accents, case and punctuation folded.

```
gwt-fetch ocr-formulas --tsv page.tsv
gwt-fetch ocr-formulas --text page.txt --json
## `ocr-mark`: the record of a screen, beside the views

A folder of downloads keeps its own manifest, one row per file with the address it came from and its checksum. What an OCR pass made of a view had nowhere to go, so it travelled in a note or in someone's memory, and a word the OCR read could end up quoted as if the ink had been read. `ocr-mark` keeps that record where the views are.

```
gwt-fetch ocr-mark --folder /tmp/reg --view 12 --tsv page.tsv
gwt-fetch ocr-mark --folder /tmp/reg --view 12 --tsv page.tsv --json
## `ocr-years`: the year in the band of a view, to put a series in order

A register is a series of views in an order nobody wrote down, and on most of them the only thing that says where a view belongs is the year in the band at the top or the bottom of the page. Reading that band is cheap and reading the act is not.

```
gwt-fetch ocr-years --image 0012.jpg
gwt-fetch ocr-years --image 0012.jpg --where bottom --share 0.1 --lang spa --json
## `ocr-twice`: two passes over one page, and where they differ

Where a series has a view twice, or a page was read once by hand and once by a machine, the two passes over the same page are the cheapest check an OCR has: a word both passes read is a word to trust a little more, and a word they read differently is a word to look at on the ink.

```
gwt-fetch ocr-twice --first pass-a.txt --second pass-b.txt
gwt-fetch ocr-twice --first a.txt --second b.txt --json
## `ocr-cost`: what a pass costs a page, and a run that stops on a budget

An OCR pass over a folder is work nobody can see: a register of 300 views is a few minutes on one machine and most of an afternoon on another, and the run that starts at nine says nothing until it ends. `ocr-cost` reads the views one at a time and prints what each one cost.

```
gwt-fetch ocr-cost --folder /tmp/reg
gwt-fetch ocr-cost --folder /tmp/reg --budget-seconds 600 --max 40 --json
## `ocr-unsure`: the few words worth a reader's turn

A pass over a page of a register is 400 words, and a reader who goes through them one by one spends the afternoon on the words the machine read well. `ocr-unsure` names the few worth the turn, and where they are.

```
gwt-fetch ocr-unsure --tsv page.tsv
gwt-fetch ocr-unsure --tsv page.tsv --min-conf 60 --json
```

| Column | What it is |
|---|---|
| `band` | One of `--bands` horizontal bands (default 4), numbered from the top. The bands divide the page's own height as the table declares it, or the stretch the words occupy when it does not. |
| `words`, `kept` | The words the engine read in that band, and the ones kept. A word whose confidence is under `--min-conf` (default 60) is dropped rather than joined into a text that reads as if every word had been seen. |
| `mean` | The mean confidence of the kept words. |
| `verdict` | `read` when the kept words average at least `--band-conf` (default 70), `doubt` when they do not or when every word was dropped, `empty` when the band holds no word at all. |

The words it keeps are printed under the table, band by band, so a reader sees which part of the page the pass is worth before trusting the rest. The engine's own page, block and line rows hold no word and are not counted. `--json` marks the result `"kind": "screen"` and `"reading": false`: a word the OCR missed is not a word that is not on the page, and the ink is what counts. It reads a local file or `-` for stdin, fetches nothing, and needs only the standard library.
| `kind` | `agreed` when the two readings fold to the same word, `disagreed` when they do not, `first-only` or `second-only` for a word just one engine saw. |
| `text` | The reading kept: for a pair, the one with the higher confidence. On a tie the first table's reading stands and the pair is still `disagreed`. |
| `first`, `second` | Both readings, so a disagreement can be read without going back to the tables. |
| `conf_first`, `conf_second` | Their confidences. |
| `x`, `y` | The box the word stands in, in pixels, ready for `crop --box`. |

A word of one engine pairs with the word of the other whose box covers at least half of the smaller of the two, so the engines may draw their boxes differently. One box of the second table is claimed by one word only: where one engine read two words inside a box of the other, the first pairs and the second is listed as its own engine's alone. A word only one engine saw never enters the voted text, because one engine is not a majority. The voted text is printed under the table and is a screen like any other: agreement makes a word likelier, it does not make it the ink. Offline, standard library only.
| `what` | `name`, `year` or `formula`. |
| `expected` | What the act should hold. |
| `verdict` | `found` word for word, `broken` when every word is there with the damage OCR does, `missing` when the phrase is not on the page. |
| `read` | The words of the page the expectation was matched against. |

Damage is measured per word: one edit per six letters, so a four letter name may lose one letter and a nine letter one only one. A word further off is not that word, and a name or a formula held only with damage is `broken`, never `found`. A year is only ever `found` when its four digits are there, and a year one digit away is `broken` with both years printed. The last line says what the page is worth as a whole: `matches` when everything was found (exit 0), `partial` when something is broken or missing (exit 1), `nothing` when nothing expected is on the page at all (exit 1). A pass that fits the act deserves the ink read; it does not replace it. Offline, standard library only.
| `noun` | The noun as the page reads it, the first spelling when the page reads it more than once. |
| `count` | How many times the pass reads it. |
| `link` | `known` when the surname table holds that surname, `variant` when the noun is one of a surname's spellings, `new` when it holds neither. |
| `surname` | The surname a `known` or `variant` noun belongs to. |

The table is the one `variants` reads: a JSON object of surname to the spellings of that surname, compared with accents and case folded. A proper noun is taken as a word that starts with a capital letter and is not a word an act capitalises for its own reasons: a sentence's first word, the headings of a register (`Item`, `Testigo`, `Bautismo`, `Ano`), the months. That rule is a screen and it is wrong in both directions, which the caution on stderr says every run: a name written in lower case is not seen, and a word that only looks like a heading is dropped. Offline, standard library only.
| `kind` | What the formula says: `filiation`, `marital`, `legitimacy`, `origin`, `witness`, `godparent` or `consent`. |
| `formula` | The formula as the table writes it, e.g. `hija de`. |
| `read` | The words of the page it was found on, so a damaged one can be seen. |
| `after` | Up to four words that follow it: enough to say which father, which witness. |
| `verdict` | `found` when the words are the formula's own, `broken` when they are the formula with the damage OCR does (one edit per six letters). |
| `count` | How many times the page reads it. |

Two formulas can fit the same words: `hijo de` and `hija de` are one letter apart, and that letter says whether the act names a son or a daughter. So at each place on the page the formula with the least damage wins, and an exact reading always wins over a damaged one. A formula held only with damage is `broken`, never `found`: a formula is the one part of an act whose shape is known in advance, and a shape that does not fit is a page to read again. Offline, standard library only.
| `view` | The view the screen is of, as the manifest names it. |
| `source` | The word table the screen was read from. |
| `words`, `kept` | The words the engine read and the ones kept: a word under 60 of confidence is not part of what the screen keeps. |
| `mean` | The mean confidence of the kept words. |
| `verdict` | `read` when the kept words average at least 60, `doubt` otherwise or when nothing was kept. |
| `screened_at` | When the record was made, in UTC. |

The record is `screen.tsv`, beside `manifest.tsv`, and the download manifest is never touched: it says where a file came from, and a screen is not a fact about the file. A view screened twice keeps one row, the last screen, and the other views keep theirs. Every row says `screen` and none says `read`, so a folder found later shows which pages a machine guessed at and which nobody has read yet. A folder with no `manifest.tsv` is refused. Offline, standard library only.
| `year` | A four-digit word between 1500 and 2100, the years a parish or notary series carries. |
| `count` | How many times the band reads it: a band that repeats its year is one way a series says it is a title page. |
| `read` | The word as the OCR read it. |

The band is the top or the bottom `--share` of the page height (default 0.15, never less than a pixel), and the JSON carries the box in pixels. A view with no year in its band is not a view of another year: it is a band that was not read, it exits 1 and says so, and it is left out of the order instead of being dropped into it. Needs Pillow and Tesseract; the result is marked a screen and never a reading.
| `kind` | `replace` when one word was read for another, `delete` when the first pass read a word the second did not, `insert` when the second read one the first did not. |
| `first`, `second` | What each pass made of that place on the page. |

The comparison is on folded words, so an accent or a capital letter is not a difference: two passes of one page disagree on letters, not on spelling. The stderr line carries both word counts, how many places differ and the share of words the two passes read the same, and the exit code is 0 when they agree and 1 when they do not, so a lane can branch on it. Offline, standard library only; the result is marked a screen and never a reading.
| `file` | The view read. |
| `seconds` | What that page took, measured around the OCR call. |
| `peak_mb` | How much the process's peak memory grew while reading it. |
| `note` | `error: ...` when the page could not be read at all; the run goes on and the summary counts it. |

`--budget-seconds` stops the run before starting a page that would begin past the budget, and the stderr line says how many views were left: a run cut short on purpose knows what it did not do. `--max` reads at most that many views. Needs Tesseract, and the result is marked a screen and never a reading.
| `word` | The word as the engine read it. |
| `conf` | Its confidence. |
| `reason` | `faint` when the confidence is under `--min-conf` (default 70), `mixed` when the word holds a letter and a digit at once (an `l` read for a `1`, an `o` for a `0`), `odd` when no word of an act looks like it (a run of three of the same letter, or four letters with no vowel). A word can be unsure for more than one reason, and the reasons are not ranked. |
| `x`, `y`, `width`, `height` | Its box in pixels, ready for `crop --box`. |

The least sure comes first, so a reader who has ten minutes reads the ten worst. A word that is not listed is not a word that was read well: it is a word this screen has no reason to doubt. Offline, standard library only; the result is marked a screen and never a reading.

`--pick A B` answers the other question a reader has after a second fetch of the same view: which of the two to keep. The sharper one wins, because softness cannot be recovered and contrast can be stretched; when they are within 5% of each other in sharpness the ink contrast decides, which is the case of two sharp fetches of different quality. It prints `a`, `b`, `keep` and `why`, and the reason is always a number.
`--sha` recomputes each view's hash and puts it against the manifest: `sha256` (first twelve hex digits), `source` (the `image_url` the view came from) and `fetched_at`. When the bytes on disk no longer match the hash recorded at fetch time, the view's `flag` gains `changed` and the summary counts them: a file a run, a resize or a hand has replaced is no longer the view that was downloaded, and nothing else in the toolkit would say so.
`--format-for FILE` says which format to keep one view in, and it answers by encoding the file both ways and comparing the bytes rather than by a rule about documents: a page of writing is flat, which PNG compresses without loss, and a photographed page with grain costs PNG more than JPEG at quality 90. It prints `choice`, both sizes and the reason.

`--redo-strip FILE` names the pixel box of the one strip of a view that came back soft, in the file's own pixels, so only that box is fetched again instead of the whole page: the page is cut into eight bands, each measured the way the page is, and the softest band plus the bands next to it that are soft too become one box, widened a quarter of its height at each end so an entry on the edge is not cut in half. A page whose bands are all alike prints an empty box and says so.
`--upscale` enlarges the views instead of cleaning them, and it refuses unless `--nothing-bigger` says the catalogue has no larger copy: enlarging a page that exists larger invents detail a real download would have given. With that, each view is enlarged 2x (`--factor` 2, 3 or 4, Lanczos) and the row says in as many words that the pixels between the ones saved are the enlargement and not detail. The copy keeps the page's own pixels and nothing else.
`--mode sauvola` keeps the ink with a cut that follows the page instead of one cut for the whole of it. One cut fails on a page lit from one side: in the bright half it sits above the strokes, in the shadowed half below the paper, and that half comes out solid. Sauvola's cut is local, `mean * (1 + k * (spread / R - 1))`, so paper with little spread gets a cut just under its mean and a shadowed band gets one that follows the tone down. The run measures it against a single Otsu cut of the same page: the share of the page's four quarters that still carry strokes, `strokes` in the row, and the clean-up is kept only when it keeps more of them than the global cut does. An evenly lit page is left alone.
`--compare MODE` tries a second clean-up against `--mode` and keeps one of the two: the one that gives more contrast, unless it leaves the page with an implausible share of ink, which is how a stretch that burns a thin stroke into a solid bar and one that takes the strokes to paper both show up. The ink share is held to the page's own within a factor of two either way. The row gains a `chosen` column naming the clean-up that was kept, and the copy is named after it, so only one file is written per view.

## `coverage`: which views of a register a sweep read

Some portals show every view as a double page, and the views are consecutive. A sweep that opens only the odd views, or the first of each pair, reads half of the register and raises no error. `coverage` is offline: it reads numbers, never a page.

```
gwt-fetch coverage 240 --read 1-100,150,200-       # views read by hand
gwt-fetch coverage 240 --dir /tmp/reg              # files named NNNN_label.jpg count as that view
```

- It prints how many views were read, which ranges are missing, and a warning when every missing view is even (or odd) and every other one was read.
- Exit 0 when every view was read, 1 when some are missing, 2 for a bad number, a view outside `1-total`, a backwards range or no `--read`/`--dir`.
- `--dir` counts only non-empty files whose name starts with four or more digits and an underscore, leaving out the downloader's `.part` files. It does not check that a file is a complete image.
## `replay`: a folder's pieces cut again from their sources

A crop row records everything needed to make the piece again: the source file, the box in its pixels, the recipe in the piece's name and the checksum of both. That is what makes a cited crop auditable, so `replay` does it: it takes each crop row of a folder's `manifest.tsv`, reads the source, the box and the recipe from the row, cuts the piece again, and says whether the same bytes come back. Offline; needs Pillow.

```
gwt-fetch replay --dir /tmp/reg
```

- Each piece gets one line: `same bytes`, `same pixels, different bytes` (the same picture written by another encoder), `different pixels`, `piece changed` (the file is not the piece the row recorded), `source changed` (the source no longer holds the pixels the row recorded, or the box now reaches past it), `no source`, or `not replayable`.
- A piece cut from another piece is not replayed: its box is recorded in the root image's pixels, and the box of its parent in its own. Saying so is the honest answer.
- The last line counts the pieces replayed byte for byte.
- Exit 0 when every replayable piece came back byte for byte, 1 when one did not, 2 for a missing folder, a folder with no crop row or no Pillow.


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

## `square`: a photo of a page, squared to the page

A page photographed by hand is a quadrilateral: the phone is not level with the book, so the text runs uphill and the crop a reader takes by eye is crooked. `square` takes the four corners of the page in the photo and maps them to the corners of the rectangle the page is:

```sh
$ gwt-fetch square /tmp/reg/foto.jpg --corners 40,30,300,60,280,400,20,380 --out /tmp/reg/0007.png
/tmp/reg/0007.png
261x346
```

The corners are named in the order a reader names them: top-left, top-right, bottom-right, bottom-left. They are checked before anything is written: eight whole numbers, every corner inside the photo, and the four going round the page in one direction (a cross order is refused, naming the order it wants). The rectangle is the mean of the two top and bottom edges by the mean of the two sides, because in a perspective view neither of the two is the page's own edge and the error of one compensates the other; `--width` sets it by hand and keeps the proportion. The photo is resampled bicubically, and a name that already exists is never written over.

The corners are measured, not found: this squares what a reader has already identified as the page. Needs Pillow.

## `crop`: cut a saved page into pieces

A register page is often too big to read in one look, and a double page holds two. `crop` cuts a saved image and writes each piece as a JPEG beside it:

The loop that reads a word with it, and the magnification to check before trusting a piece, are on [read a word at its own size](reading-at-own-size.md).

- `--box x,y,w,h` cuts one box, in the image's pixels. With `--from-size WxH` the box was measured on a preview of that size and is scaled to the real image. A box that reaches past the edge is refused.
- `--grid 2x3` cuts 2 columns by 3 rows. `--overlap 10%` makes each tile reach 10% of its size into its neighbours, so a line on a tile edge is whole in one of them.
- `--half left|right` cuts the left or right half of a double page.
- `--frac X,Y,W,H` cuts a box given as fractions of the image (0 to 1), so a reader who sees a doubtful word a third of the way down needs no pixel arithmetic: `--frac 0.1,0.33,0.5,0.1`. With `--of-half left|right` the fractions are measured on that half of a double page, and the manifest row still names the box in the source image's pixels.
- `--max 1600` shrinks each piece so its longest side is at most 1600 px. Leave it out to keep native pixels.

`--from-size` without `--box`, and `--overlap` without `--grid`, are refused rather than ignored.

```
$ gwt-fetch crop /tmp/reg/0012_f12.jpg --grid 2x3 --overlap 10%
/tmp/reg/0012_f12_grid2x3-r1c1.jpg
...
```

Every piece is also recorded in `transforms.json` in the same folder: its `box` in the original's pixels, the `rotate` applied, the `recipe` used (contrast, levels, flatten, scale) and the sha256 of the source, keyed by the piece's name. The manifest row says where the pixels came from; the record says what was done to them, so a cited crop can be made again. A second cut adds to the record instead of replacing it, and a broken record is started again rather than stopping the cut.

Pieces are named `<original>_box-x-y-w-h.jpg`, `<original>_grid2x3-r1c2.jpg` or `<original>_left.jpg`. Each gets a row in the same folder's `manifest.tsv`, with the same columns as a download: `label` is `crop x,y,w,h of <original> sha256:<original's sha256>`, `image_url` is the original's URL from its own row (or its file name) with `#xywh=x,y,w,h` in the original's pixels, and `manifest_url` is the original's. Cropping a piece again keeps one `#xywh=` on the original: the new box is moved and scaled (after `--max`) into the original's pixels. Like a download, a piece is never overwritten, and re-running skips finished ones. If that folder's `manifest.tsv` was written by another tool (other columns), `crop` refuses to add to it; `--out DIR` writes the pieces and their rows to another folder, and `image_url` then names the original by its path from there.

`crop` needs Pillow: `pipx install 'gramps-web-toolkit[crop]'`, or `pip install Pillow` beside a clone. Without it, `crop` prints how to install it and exits 2.

A cut that ends at the edge of the image with ink running into it is named: `the left edge of 0001.jpg is the edge of the image and ink runs into it: the text there may be cut by the binding, and the box is not widened to guess the rest`. A page photographed inside its binding loses the first letters of a line, and no crop can put back what the photo never caught; the run says which edge, and the box stays the size it was asked for.


### Both halves, a unit's recipe and the magnification

- `--halves` cuts the left and right half of every image given, so a whole unit is one call: `gwt-fetch crop unit/*.jpg --halves --max 1900 --contrast 1.5`.
- Processing, applied in this order: `--rotate 180` (a page bound upside down; the manifest row keeps the box in the saved file's pixels), `--flatten R` (divides the paper by its blur of radius R; grey output), `--levels LOW,HIGH` (percentiles stretched to black and white), `--contrast F`, `--scale F`, `--max N`. A processed piece has the values in its name and label, so it never passes for the plain cut.
- `--save-recipe unit.json` writes the processing used (a new file); `--recipe unit.json` applies it to the next image of the unit, and a flag given on top wins. What was learned about a paper and an ink is then read, not worked out again.
- Every cut prints its magnification on stderr: the view width (`--view-width`, default 1300, what a reader's viewer shows at most) over the cut's width in source pixels. `--min-zoom 8` (800 %) refuses, before writing anything from that image, a cut that does not reach it.

### `--dry-run`: walk the whole image chain before it writes anything

Every command of the local image chain writes files, and a wrong box, a wrong fold or a wrong region costs a look at the output to notice. `--dry-run` takes the same arguments, does the same work, and says what it would write instead of writing it: the file it would make and the pixels it would hold. Nothing is created, not even the output folder or a `manifest.tsv`, and `--save-recipe` writes no recipe.

```
$ gwt-fetch crop /tmp/reg/0012_f12.jpg --box 100,200,900,1200 --contrast 1.5 --dry-run
would write /tmp/reg/0012_f12_box-100-200-900-1200_c1.5.jpg  900x1200 px  box 100,200,900,1200 of 0012_f12.jpg
dry run: 1 image(s) read, nothing written
```

- The flag is on `crop`, `mosaic`, `stitch`, `spread` and `fs-crop`, so a chain can be walked step by step (cut, join, level) and looked at before the first byte is written.
- `enhance`, `straighten` and `refetch` are already dry unless `--apply` is given, so the whole chain can be run without writing.
- Exit codes are the ones the command gives without the flag: a box that reaches past the image is still refused in a dry run, because that is what would happen.

## `digibib`: DIGIBIB viewers without IIIF

DIGIBÍS's DIGIBIB runs BVPH, the Biblioteca Virtual de Defensa, Galiciana and many regional digital libraries. None of these installs serve IIIF. The viewer URL is `.../catalogo_imagenes/grupo.do?path=N`. Each page view (`&presentacion=pagina&posicion=K`) names one image as `imagen_id.do?idImagen=M`, and that URL with `&formato=jpg` returns the full JPEG. `gwt-fetch digibib` walks those page views. When the object is a single file, `grupo.do` serves the file itself (often a PDF); it is saved as `0001_document.pdf`.

Tested: Biblioteca Virtual de Defensa (`grupo.do?path=359360`, 17 pages, 3764×2443 JPEGs), BVPH (`grupo.do?path=1000178404`, 72 pages), Galiciana Arquivo Dixital (`grupo.do?path=264703`, one PDF).

`prensahistorica.mcu.es` and the other `*.mcu.es` sites return HTTP 429 to some egress addresses (seen from a corporate VPN exit) on every request, while the same request from a home connection works. If every request gets 429, stop: that is a block. Wait hours, then resume one request at a time with the cache, and tell the person who decides. Never change network, profile or user agent to get past it.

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

  Plus `page_hits` (only 50, 200, 500, 1000 or 2000), `sort_field[0]=FPU`, `sort_order[0]=asc` and `accion=Buscar`. Results are `<li class="resultado-busqueda">` blocks with the title, «núm. N, de DD/MM/AAAA, página(s) P», the department and the item PDF with its reference. The output is TSV: `ref`, `date`, `gazette`, `number`, `page`, `department`, `title`, `pdf_url`, `issue`, `issue_pdf`. The site returns at most 2000 hits per search; narrow the dates for more.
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

- A hit says that the words occur in the item. `context` is the text around the first place the whole given name stands next to the full surname, in either order (`Given Sur1 Sur2` or `Sur1 Sur2, Given`), matching whole words only: `Juanita` is not `Juan` and `Ejemplote` is not `Ejemplo`. The OCR comparison treats composed and decomposed accents alike, distinguishes `ñ` from `n`, and prints the excerpt in its original spelling. `(given name not adjacent)` means the full surname appears but not next to that given name; `(surname not in the OCR text: open the PDF)` means the OCR missed it, so read the page. None of this proves kinship; the command says so on every run.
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

The Europeana Search API needs a free key: get one at https://pro.europeana.eu/pages/get-api and `export EUROPEANA_KEY=...`. Without a key, the command prints a message and exits 0, so pipelines carry on.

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
other phrasings, so check every literal. Lowercase `présumé` (including inflections),
`serait` and `seraient` count only between a recognised role and a name, as in
`témoin présumé Léon Zifron`. A capitalised `Présumé` in a name or a conditional
that describes a different fact does not by itself lower the role's confidence.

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

`gwt-fetch geo-fr "Vouvray" --department 37` queries the [official commune API](https://geo.api.gouv.fr/decoupage-administratif/communes). `--insee-code` selects an exact current administrative code; `--limit` is1..30. No token, Gramps credentials, apply option or tree write. This command only prints a dry-run candidate table, as `geo` does for Spain.

The API centre is a current commune centre in WGS84, not an act's address or proof that a historical place was this commune. Coordinates are read as longitude/latitude and printed latitude/longitude. Homonyms and fuzzy results stay ambiguous; population is never used to choose a winner. Department filters are exact. Truncation is explicit, never a complete-result claim. The TSV appends `requires_human_review` and `current_commune_only`, both `True` for every candidate, including an exact current match. Consumers of the table should read columns by header rather than assume a fixed column count. Old/merged communes such as Chemillé may need historical administrative evidence and a current code, not the first fuzzy hit. Compare department, spelling and source act before a separate writer proposes a small backed-up place edit.

### Machine-readable Atlas results

`gwt fetch archive-map SNAPSHOT --sha256 DIGEST --municipality 30030 --year 1856 --agent-json`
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

## Comprobar el destino inicial de un enlace IIIF

`gwt-landing iiif observacion-privada.json` comprueba localmente si quien
abrió el enlace anotó el mismo manifiesto y canvas que se esperaban. Ejemplo
ficticio:

```json
{"expected":{"manifest_id":"https://archive.example.invalid/iiif/book-a","canvas_id":"canvas-a"},
 "observed":{"manifest_id":"https://archive.example.invalid/iiif/book-a","canvas_id":"canvas-b"},
 "observation":"direct-link"}
```

Devuelve `same-view` (0), `different-register` o `different-view` (1), o
`landing-unverified` (1) si solo se vio una ficha (`catalogue-only`), se saltó
a mano (`manual-jump`), o falta la observación (`observed: null`). Entrada
inválida: 2. En este perfil `register` significa el manifiesto, no su URL de
catálogo; los IDs se comparan exactamente y se conserva su grafía. Usa un ID
de manifiesto HTTP(S) y un `canvas_id` opaco o una URL HTTP(S) sin credenciales.
No conviertas una posición del listado ni un folio en `canvas_id`.

El [perfil de Touraine](ad37.md) usa
el ARK del tomo y un ordinal del visor que empieza en 1. No se comparan datos
de un perfil con los del otro. `gwt-landing` no abre un destino, verifica un
permiso, descarga ni deduce un folio: coteja observaciones declaradas, sin
imprimir sus identificadores. Mantén los cortes reales en privado.

## `fs-crop`: only the document, not the viewer

`gwt-fetch fs-crop --js` prints a read-only snippet for the signed-in tab. Save what it returns as `layout.json`, take a screenshot at device pixels, then `gwt-fetch fs-crop shot.png --layout layout.json --out acta.png`. It refuses when a panel, dialog or overlay covers the canvas, when the screenshot was resized, or below `--min-width`. The cut is pixel for pixel; it does not download the server's full-resolution image, so zoom before the screenshot.

## `pxline`: how many pixels a line of writing gets

`quality` says whether a page can be read; `pxline` says how big the writing is, which is the other half of the same question. A page can be sharp and still unreadable, because the scan was made for the page and not for the hand: at twenty pixels to a line the strokes are two or three pixels wide and a reader guesses at them.

```
gwt-fetch pxline --folder /tmp/reg
gwt-fetch pxline --folder /tmp/reg --min-x 18 --json
```

| Column | What it is |
|---|---|
| `lines` | The bands of ink the page has, top to bottom: each one is a line of writing. |
| `pitch` | The median distance from one line to the next, in pixels. |
| `band` | The median height of a line of ink: the pixels a reader actually gets per line. |
| `verdict` | `reads` when `band` reaches `--min-x`, `tight` when it does not, `no lines` on a blank page, `unreadable` on a file that is not an image. |

The bands and the distance between them are the ones `quality` already measures; `pxline` adds the height of a line and the verdict, so there is one implementation of "where are the lines" in the toolkit and not two.

Every number is in the pixels the file was saved in, not in the 900 px copy the measurement is taken on: the copy is measured and the answers are scaled back, because "pixels per line" is a question about the page a reader gets.

`--min-x` is the height below which a reader starts guessing. The default, 15 pixels, is a default and not a law: a series with a known hand sets its own, and the run prints how many views fell below it. Offline; needs Pillow.

## `unread`: what a sweep left unread and why

A sweep's report names the acts it found, which reads as if it had seen the whole register. `unread` closes that gap: it counts the views left unread apart by reason and names them, so the last line of a report says what it did not read. It is offline: it reads the folder's files, the flags `viewmap` gives them, and a reading log, and it never opens the network.

```
gwt-fetch unread --dir /tmp/reg --log acts.tsv --total 240
gwt-fetch unread --dir /tmp/reg --read 1-100,150
```

- Four reasons, one per view, in the order they ask to be acted on: `refused` (the server did not serve the view), `absent` (declared by the source and not in the folder, counted only with `--total`), `blank` (below the folder median, so confirm it before calling it read) and `not opened` (a usable view the reading log never names).
- A refused view is never counted as blank: nothing was served, so its size says nothing about the page.
- A view the log names is read whatever the folder holds, because the log is the record of the reading.
- `--log` reads a TSV whose view column is `vista`, `view`, `imagen`, `image`, `file` or `fichero`, in any case; a value may be the number or a file name that starts with it. A log with no view column is an error, never an empty reading.
- `--read` takes views and ranges as `coverage` does; a range open at its end needs `--total`.
- `--threshold` is the ratio to the folder median below which a view counts as blank (default 0.55, as `viewmap`).
- Exit 0 when nothing was left unread, 1 when something was, 2 for a missing folder, a bad total, a log without a view column or a folder and log that hold nothing. Treat file names as private, as with `viewmap`.

## `columns`: the columns of a tabulated page

A padrón, an index or a census is ruled into columns, and a crop taken by eye lands on the wrong one. `columns` finds them offline, as the stretches of ink between the vertical corridors where the page carries none.

```
gwt-fetch columns padron.jpg
gwt-fetch columns padron.jpg --band 0.1,0.9 --gap 12
gwt-fetch columns padron.jpg --json
```

| Column | What it is |
|---|---|
| `left`, `right` | The box of the column in pixels of the original page. |
| `width` | Its width, so a crop can be cut from it. |
| `ink` | The share of the column's pixels that are ink: a column of names holds more than a column of years. |

A column is a stretch of ink, and two stretches separated by a corridor narrower than `--gap` (default 8 pixels) are one column, because the space between two words is not a column boundary. `--band` is `top,bottom` as fractions of the page height, for a table that only fills part of the sheet. It reads no letter: which datum sits in a column is the reader's to say, and a page of prose comes back as one column with the reason on stderr. Exit 0 two or more columns, 1 one column, 2 error. Needs Pillow.

**How the page is read.** `--order` says how the columns are taken, from the ink alone. A padrón, a census and an account book are tables: the rows of ink line up across the columns, one record to a row, and the page reads `row` by row, across. A page of prose set in two columns is not: each column has its own rhythm of lines, and the page reads `column`, one column down and then the next. The answer carries the share it was judged on, so a page near the boundary shows why it fell the way it did.

The direction is the reader's to say, not the ink's: `--direction rtl` names a page whose columns follow right to left, and it changes nothing else, because a page set right to left reads the same way down each column and nothing in an empty-handed page says which way round it is. Exit 0 two or more columns, 1 one column, 2 error.

## `page-map`: the header, the body, the margin and the stamp of a page

A register page is not one thing: a header that names the year and the parish, a body that carries the act, a margin where a note or an amendment is written, and sometimes a stamp of the archive. `page-map` says where each one is, so each reader cuts its own box instead of guessing a fraction of the sheet.

```
gwt-fetch page-map page.jpg
gwt-fetch page-map page.jpg --json
```

| Column | What it is |
|---|---|
| `box` | `header`, `body`, `margin` or `stamp`. |
| `left`, `top`, `right`, `bottom` | The box in pixels of the original, ready for `crop --box`. A part the page does not carry is left empty. |

The header is the top block of ink when it ends in the top third of the page and a corridor of paper wider than a line spacing separates it from what follows; the body is the largest block below it; the margin is a narrow strip of ink beside the body, narrower than a fifth of the width, with paper between them; the stamp is a small block of ink much denser than writing, smaller than a fifth of the page both ways. Lines closer than 12 rows are one block, because a line of text is not a part of the page. It reads no letter: which datum sits in a box is the reader's to say. Exit 0 a body found, 1 no body, 2 error. Needs Pillow.

## `page-kind`: an index or a title page, so they are skipped and not read

An index and a title page are the pages a sweep spends readings on and gets nothing back from. `page-kind` says which kind of page it is, from the words the reading returned.

```
gwt-fetch page-kind page.jpg
gwt-fetch page-kind page.jpg --tsv saved.tsv
```

| Column | What it is |
|---|---|
| `verdict` | `index`, `title`, `act` or `undecided`. |
| `why` | The counts the verdict rests on. |

An index is dotted leaders with numbers at the end of the rows; a title page is a few lines and a few words; an act is many lines of running text. **Ink density is not a signal and is not used:** two density detectors were tried on a register whose tables are dotted lists and they gave identical values for known tables and for known acts, so a page like that is not told apart by how much ink it carries. A page of dotted entries without numbers is `undecided`, with the reason, and so is a short page of many words: a page the reading does not decide goes to a contact sheet (`sheet`) and an eye, not to a guess. Exit 0 decided, 1 undecided, 2 error. Needs Tesseract.

## `shelfmark`: the call number a cover or a spine carries

A citation needs the shelfmark of the whole unit before it can cite an act inside it, and that number is printed on the cover, the title page or the spine.

```
gwt-fetch shelfmark cover.jpg
gwt-fetch shelfmark cover.jpg --tsv saved.tsv
```

| Column | What it is |
|---|---|
| `line` | The line of the reading the shelfmark came from. |
| `series` | The series or sub-series as written: `E-dépôt`, `GG`, `4 E`, `5 Mi`, `6NUM8`. |
| `number`, `piece`, `roll` | The numbers of the shelfmark, empty when the shape has none. |
| `raw` | The text the reading gave, so the line can be checked against the cover. |

Two shapes are read: the spaced one (`E-dépôt 209/3`, `GG 12`, `4 E 018/2`, `5 Mi 225 R3`) and the compact one (`6NUM8/281/002`). A cover that carries neither comes back empty with the reason and exit 1: a hand or a label in a corner is mostly unreadable to OCR, and a shelfmark is not guessed. `--tsv` reads a Tesseract TSV saved earlier and runs nothing; `--lang` is Tesseract's language (default `fra`). Exit 0 a shelfmark, 1 none, 2 error. Needs Tesseract.

## `view-order`: the views a log gives out of order by their acts

A register can be bound out of order: the numbers run one way and the acts another, so a reader who follows the numbering reads the book backwards.

```
gwt-fetch view-order /tmp/acts.tsv
```

| Column | What it is |
|---|---|
| `view` | The view whose number disagrees with the calendar. |
| `date` | The date of its act. |
| `problem` | Which number it comes after in the calendar and before in the book. |

The rows are the log's own (one per view, the act date in the last column) and are put in the order of their dates; a view whose number comes before the one before it in the calendar is what a book bound out of order looks like. Exit 0 the numbering follows the acts, 1 it does not, 2 error.

## `holes`: the numbers a folder skips and the dates a log jumps

A declared count is not always there, and a numbering that skips is not always a gap in the reading: a folder can be complete against its own numbers and still have a hole in the middle.

```
gwt-fetch holes --dir /tmp/reg                        # the view numbers the folder skips
gwt-fetch holes --dates /tmp/acts.tsv                 # the jumps between the act dates of a log
gwt-fetch holes --dir /tmp/reg --dates /tmp/acts.tsv --months 6
```

| Column | What it is |
|---|---|
| `kind` | `numbering` or `dates`. |
| `from`, `to` | The first and last number the folder skips, or the two acts a jump falls between. |
| `detail` | How many views are skipped, or how many months the two acts are apart. |

Nothing is claimed outside the range the folder or the log covers: a folder that starts at 12 is not missing 1 to 11, it is a sweep that began at 12, and the declared count (`reconcile`) is what says otherwise. A jump between two acts wider than `--months` (default 3) is a hole, because the dates are the acts' own and a register whose acts run to 1750 and pick up in 1752 has a hole whatever the file names do. A hole is a fact to write down, not to fill. Exit 0 no hole, 1 some hole, 2 error.

## `series`: the years a series declares against the years its acts cover

```
gwt-fetch series --years 1835-1844 --dates /tmp/acts.tsv
```

| Column | What it is |
|---|---|
| `year` | Every year the series declares, in order. |
| `acts` | How many acts of that year the log carries; zero is a year not read yet. |

A year with no act is a year the sweep has not read, which is not the same as a year the book does not cover: the second is a lacuna the catalogue declares, and only the catalogue can say it. So a zero here sends the search back to that year, and never closes a negative on its own. `--years` is `1835-1844` or one year, `--dates` is a log with the act date in its last column. Exit 0 every year covered, 1 some year empty, 2 error.

## `folio`: which folio a view holds

A register is cited by folio, not by view number: the reader has the image, the citation needs the leaf. The series says where its number is written and how the leaves run, and the folio of any view follows from those two:

```sh
$ gwt-fetch folio --views 12-18 --corner top-right --first-view 1
12	6
13	6
14	7
...
```

- `--corner` is the corner the series writes the number in: a right corner (`top-right`, `bottom-right`) numbers a recto, a left corner (`top-left`, `bottom-left`) a verso.
- With `--leaves 1` (each side of a leaf scanned as its own view) the folio advances one leaf every two views, and the first view is the recto or the verso of its leaf according to the corner. With `--leaves 2` (both sides in one view) every view is a whole leaf.
- `--first-view` and `--first-folio` say where the series starts: the first view of the series and the folio it holds. A view before the series starts is refused.
- The output is `view<TAB>folio`, one line per view, and `--views` takes ranges and lists (`12-18`, `3-5,9`).

It is arithmetic from what the series declares, offline and without opening an image. It says which leaf a view is; it does not read the number written on the page.
