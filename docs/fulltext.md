---
title: "Search old surname spellings in OCR text: gwt-fulltext"
description: "Build full-text search addresses with spelling variants of a surname, and scan saved transcripts and results offline for hits you have not seen."
---

# gwt-fulltext

A FamilySearch film can be searched by words, not only read image by image. This page records the method and a helper that builds the addresses and checks a saved transcript. The helper never touches the network and never carries a session.

## The method (reported by a research agent; check it on the live page each time)

1. Find the film's DGS number: nine digits, leading zeros kept, as a string.
2. Open, in the browser tab where the user is already signed in, an address of the form
   `https://www.familysearch.org/en/search/full-text/results?c.collectionId=on&f.collectionId=<id>&q.text=<phrase>`.
   `gwt-fulltext url` writes it for you.
3. The results list images with a snippet. Open one: the viewer has a TRANSCRIPT button that gives the machine reading of that whole image.
4. Vary the phrase: the surname and its spellings, "hijo de <father> <surname>", a first name next to a surname, a phrase every act of the type shares ("por nombre <first name>").
5. Treat the transcript as a finder, not as a reading. It confuses letters ("Dobas" for "Dobar", "Alomo" for "Alonso") and misreads handwritten digits (an index entry "34" can come out as "54"). A fact needs the image, read with zoom, the margin and the signature.
6. Filters come in pairs: to restrict a search to a collection the page wants both `c.collectionId=on` and `f.collectionId=<id>`; the `c.groupName`/`f.groupName` pair with a film number does not filter. Because the film number does not filter, a surname search answers with hits from the whole collection: keep only the ones of your film or place afterwards (`gwt-fulltext filtra`, below), and never read the total as the film's count.
7. Pace yourself: after about six quick calls in a row the search starts answering empty for a few minutes, which looks like "no hits" and is not. One call every 25 seconds or so keeps it answering (several agents can take turns through `gwt-gate`; `sweep-js` pauses 25 seconds between pages and between queries unless told otherwise). A "Something Went Wrong" page is that limit, not an answer: wait, and do not record it as no results. Quick clicks in the viewer fail the same way: errors or empty results.
8. A page whose scan is too poor for the machine to read is NOT in the full-text index at all, even when the rest of the book is: a missing hit there means nothing. Cross with the book's own handwritten index (often the last images) before giving a person up as absent.

A film that is restricted stays restricted: the full-text search does not open it.

`scan`, `phrase`, `transcript` and `ingest` print the caution of point 8 on standard error every time they find nothing.

## `gwt-fulltext url`

```
gwt-fulltext url --collection 1234567 --text "por nombre Ana" --variants Dobar
```

One address per line: each `--text`, then one for each spelling variant of the surname (the name as written, then a b/v, r/s, z/c, y/i, ll/y, r/l, e/ie, s/z or a/e change, a final un/o change (Edarzun, Edarzo), or a final s added or dropped; then a single r doubled where a Spanish rr can stand, between vowels or at the start of a word, or an rr made single (Maria reaches marria, Rosa reaches rrosa, but never marrti or velarr), and last the article la or el fused or split: it splits off only when the rest still has four or more letters, so Larosa reaches rosa but Elena never gives ena, and it is fused only onto a name of one word, so de la Rosa never gives lade la rosa, and never onto a name that already starts with that same article, so Elena gives laelena but never elelena while Orden still gives laorden; the doubled forms of the article spellings come last of all (larrosa before rosa), and a word split from an article never doubles its first r, so Larosa reaches rosa but not rrosa (Rosa itself still reaches rrosa). The list comes most plausible first, so a cut short list keeps the likeliest spellings; each is one change on the name as written, so Siefre gives Sefre, Zefra gives Sefra, Dorgas gives Dorgaz and Gomundo gives Gomundos, but two changes at once, as in Sefra and Siefre or Chervon and Chavon, are for the table below). `--collection` is the numeric `f.collectionId` of the collection (filter once on the page and copy it from the address). Without it nothing is printed: an address with `q.groupName` and a film number looks filtered and is not.

## Examples of each change (surnames seen in Chile)

A letter with an accent, a diaeresis or a cedilla (also when typed as a letter plus a combining mark) is also tried without it, and the changes are made on that form, so Edarzun written with an acute accent reaches Edarzo; the n with a tilde stays as it is. Each pair below is one change, so the plain `--variants` reaches it from either side. Pairs that need two changes go in the table file.

| Written | Also written | Change |
| --- | --- | --- |
| Zefra | Sefra | s/z |
| Sefra | Sefre | a/e |
| Siefre | Sefre | e/ie |
| Dorgas | Dorgaz | s/z |
| Edarzun | Edarzo | final un/o |
| Gomundo | Gomundos | final s |
| Cardenas | Cardenes | a/e |

Two changes at once, for the table (`variants.json`): `{"Siefre": ["sefra", "zefra"], "Edarzun": ["edarzu"]}`. A name that is not here is not a rule: check it on the image before you trust it.

## `gwt-fulltext cruzar`

```
gwt-fulltext cruzar parejas.csv Sefra
gwt-fulltext cruzar parejas.csv Sefra --table variantes.json > sefra-cruce.csv
```

Before you search an image for a surname, see what the tree already has. `cruzar` reads a couples index CSV (one row per family; the columns `familia_id`, `padre_id`, `padre_nombre`, `padre_apellidos`, `madre_id`, `madre_nombre`, `madre_apellidos`, `boda_anio`, `boda_lugar`, `boda_evento_id`, `n_hijos` and `lado` are required, a file saved with a byte order mark is fine) and prints the families whose father or mother surname is the name or one of its spellings, as a CSV.

- A word of the surname field must equal the name or a spelling, with accents and case ignored. A part of a word does not count: Sefral and Assefra are not Sefra.
- A name of several words (`Sefra Quella`) matches those words in a row in the field, and at most one of them may be a spelling (Zefra Quella, yes; Zefra Queya, no). Words in another order, or with another word between them, do not match. In a `--table`, give each word its own key.
- `via` says `exacto`, or `variante zefra` when the family only carries a spelling. The spellings are the ones `variants` lists, plus `--table`.
- Families of the same couple (the same father and mother IDs) are one group. A family without both IDs stays alone.
- `estado` is `consta con IDs` when a family of the group has both the father and the mother ID, and `consta sin IDs` when a parent is not identified. The first come first. `boda` is a separate column: `con evento` when a family of the group has a wedding event ID, `sin evento` when none has.
- When nothing matches it prints `no consta` and the name, and exits 1. A file without the columns, or a missing file, exits 2.

The couples index holds real people: keep it outside the repository. The result tells you what is in the tree; it does not say the record is right, so read the image before you add anything.

## `gwt-fulltext arkmap-check`

```
gwt-fulltext arkmap-check arkmap.tsv
gwt-fulltext arkmap-check arkmap.tsv --total 1000
```

Check the image map before a scan. `sls-scan-js` reads the arkmap and quietly skips a line it cannot read, so a gap or a bad line only shows up as images that were never scanned. `arkmap-check` reads the same file (image number and reference, one pair per line; a file saved with a byte order mark is fine). The first line is a header only when its first column is a column name (`image`, `imagen`, `im`, `n`, `num`, `number` or `numero`, any case); any other first line is a row. A JSON object of image number to reference is read too, to check a map kept in that form; the scan itself reads only the TSV, and a JSON list is refused and prints one line per problem:

- an image number that is not a whole number, or below 1. The scan skips a line whose first column is not made of the digits 0 to 9 alone, so a number with a space around it or a digit such as a superscript two is reported here, not passed;
- an image number above `--total`, the number of images of the film;
- an image without a reference, or whose reference has spaces around it;
- an image number that appears twice, with the line of its first appearance;
- a reference that belongs to two different images;
- the numbers missing from 1 up to `--total` (or up to the highest number when there is no `--total`), as ranges: `images missing: 3-4, 6`.

With no problem it prints `ok` and the number of rows and exits 0. With any problem it exits 1. A missing or unreadable file, a broken JSON file and a `--total` below 1 exit 2. The lines are counted from the first line of the file, blank lines included. Without `--total` a missing tail cannot be seen: pass the number of images the film has.

It does not open the network and does not check that a reference is real: that is for the scan. A reading agent that saw a scan job vanish when the viewer navigated after a click reports that the tab discards the job; start the header capture and the scan after the last click, not before.

## `gwt-fulltext nuevo`

```
gwt-fulltext nuevo candidatos.csv ya-constan.csv > cruce-nuevo.csv
gwt-fulltext nuevo genae.candidates.json ya-constan.csv > cruce-genae.csv
```

Before you mark an act as new, see whether the tree already holds it. `nuevo` reads a CSV of candidate acts (the columns `persona`, `evento` and `anio` are required; `fecha`, `lugar` and `evento_id` are optional) and the ya-constan CSV (the columns `persona_id`, `persona`, `evento`, `anio`, `fecha`, `lugar` and `evento_id` are required, one row per event; a file saved with a byte order mark is fine). It prints one row per candidate: `estado`, `motivo`, the candidate columns and the `ya_persona_id` and `ya_evento_id` of the act it matched.

`nuevo` also reads a normalized candidates file (a JSON object `{"candidates": [...]}`, the shape [gwt-rank](rank.md) reads and a Genae search writes as `<key>.candidates.json`) in place of the CSV. It never runs a search: give it a file that already exists. Each event of a candidate is one row: `persona` is its `name`, `evento` is the event key with a capital (`birth` is `Birth`, `marriage` is `Marriage`), `anio` is the event `year`, `lugar` is its `place`, `evento_id` is empty. When the candidate has a single event, its `date` in the form day/month/year (the day first: `29/04/1904`) becomes `fecha` as year-month-day if its year is the event year; a candidate with several events gets no date. An event with no four-digit year (or a range of years), and a candidate with no name or with no events (absent, empty or not an object), are skipped, and the error output says how many. A JSON list, or an object with no `candidates` list, exits 2. A date that is not a real day (`45/13/1773`, `31/04/1773`) gives no `fecha`, only the year. A Genae baptism is crossed as `Baptism`, including older Genae candidates that marked it `birth` but whose block can be identified from the role, id prefix or original search endpoint. An old Genae row whose type remains unclear goes to `revisar` as `Unclassified`, not to a birth match. When both `birth` and `baptism` are present, each is crossed separately. A nearby `Birth` alone calls for review, not an exact act match. Read the image before counting a candidate match as the same act. A row Genae marks as a phonetic suggestion keeps the name as the site wrote it, so it is crossed on that name.

- `ya consta`: the candidate has the `evento_id` of a known act, or it has the same person, the same kind of act and the same year, and no date or place contradicts it.
- `revisar`: the person and the kind of act match but something differs. The reason says what: another year, an empty year in ya-constan, a full date that differs, a place that differs, or a name that is the same plus more words in the same year (Juan Sefra and Juan Sefra Quella). A person decides these; none is "new" yet.
- `nuevo`: no known act of that kind has that person. A different kind of act (a death, when only the birth is known) is new.
- The same person means the same words of the name, in any order, with accents and case ignored. A single word alone never matches part of a longer name.
- A year-only date (`1853`) agrees with a full date in that year (`1853-02-19`). Two full dates that differ do not agree. An empty date or place on either side does not contradict.
- `evento` must be the same word in both files after accents and case are ignored. The one exception is the start of a life: Birth, Baptism and Christening are told apart by a person, so a candidate of one of them for a person the tree knows by another of them, in the same year or one year apart, is `revisar` (`mismo nombre, nacimiento y bautismo`), never `ya consta` and never `nuevo`. A Death or a Marriage is a different kind.
- `ya consta` does not rule out two people with the same name. The same name, kind of act and year with no date or place on either side comes out `ya consta`; give `fecha` and `lugar` when you have them, and read the image when the name is a common one.
- A candidate with a bad year stops the whole run with exit 2 before any row is printed.
- The year of a candidate is four digits. A file without the required columns, or a missing file, also exits 2. The counts of each state go to the error output.

The ya-constan file holds real people: keep it outside the repository. A `nuevo` only says the tree has no act that looks like it; read the image before you add anything.

### `nuevo --persons`: one answer per person of a search

```
gwt-fulltext nuevo --persons runs/<key>.persons.tsv --evento Birth ya-constan.csv > cruce-personas.csv
```

`--persons` takes the `<key>.persons.tsv` that `gwt-read familysearch search` writes ([read](read.md)) in place of the candidates file, so a search and the ya-constan file are crossed in one step: one row per person, not one per record. Give only the ya-constan CSV after it. `--evento` is required, because a persons file does not say what kind of act the records are: `Birth`, `Baptism`, `Christening`, `Marriage` or `Death` (accents and case ignored; any other word exits 2). Every person is crossed as that one event, so run it once per kind. The states and their reasons are the ones above. The output has the same columns plus `arks`, the record ids of the person, so the answer can be traced to the records.

- A years range (`1851-1852`) is tried at both ends and the better state is kept; the `anio` column says which year gave it.
- A person with no year, or a year that is not four digits, is `revisar` (`sin anio: nada que cruzar`, `anio ilegible`), never `nuevo`: nothing can be said.
- A person with no name is skipped; the error output counts them.
- The places are not compared: a person holds the places of every record, so a place cannot contradict the tree here.
- A parent already in the tree turns a `nuevo` into `revisar`: the `father`, `mother` and `parents` columns are crossed with the names of the ya-constan file, the same words in any order (accents and case aside), and a name shorter than two words never matches. The reason is `un progenitor ya consta: NAME (ID)` with the parent's tree id, and the `ya_persona_id` and `ya_evento_id` columns stay empty: they hold a match of the person, never of a parent. It only ever upgrades `nuevo`: a `ya consta` or another `revisar` stands as it was.
- A file that does not start with the `name`, `years`, `father` header exits 2. Another argument mix (`--evento` without `--persons`, two files with `--persons`) also exits 2.

## `gwt-fulltext variants`

`gwt-fulltext variants Dobar` lists the spellings on its own.

The variants come most plausible first, so a sweep cut short by the per-turn limit has already spent its calls on the likelier spellings: the combined article plus doubled-r forms are the last to go. For a quick first pass there is `--variants-basic` on `url`, `variants` and `sweep-js`: it skips the article forms and their combined doubled-r spellings (about a quarter fewer queries) and prints a `variants: basic` warning, because a negative from a basic pass is PARTIAL, never firme. When you record that negative, the `variantes` cell must carry the `basica` marker (see `gwt-negative`), or the row can read firmer than the search was. The full sweep stays the default and is the only way to call a surname absent.

Both `url` and `variants` take `--table variants.json`, a local JSON object of name to spellings, the same format as `gwt-fetch variants --file`:

```json
{"Dobar": ["Dobar", "Dovart", "Dobare"]}
```

The entry for the name (key matched ignoring case) is added after the letter changes, each spelling once. Use it for the spellings a person has seen in the registers, which no letter rule can guess. The table is yours and stays outside the repository. A table that is not an object, or spellings that are not a list of strings, exit 2.

## `gwt-fulltext log`

A search costs a call, and the limit in step 7 is real. Keep the hits you have already seen in a CSV so the same one is not looked up twice:

```
gwt-fulltext log hits.csv --group 000000042 --image 12 --name Dobar --phrase "por nombre Ana" --note "clear"
gwt-fulltext log hits.csv --group 000000042 --from seen.tsv
```

The file has the columns `group,image,name,phrase,note` and is created with its header on the first hit. A hit is the same when the film, the image and the name match (the name ignoring case); it is reported as `already logged` and not added again. `--from` reads lines of `image<TAB>name<TAB>phrase<TAB>note` (phrase and note optional) for hits you noted by hand. Exit 0 when something was added, 1 when everything was already there, 2 for a bad film, image, line or a CSV that is not a hits file (it is left untouched). Nothing here calls the network: the hits are the ones you copied yourself from the results page. The CSV holds your research, so keep it outside the repository.

## `gwt-fulltext sweep-js` and `ingest`

A sweep asks the full-text search for a name and its spellings, page after page. The program itself never touches the network. `sweep-js` prints a script that you paste in the console of a familysearch.org tab you are already signed in on (it uses that session, reads only, and sends nothing but search requests):

```
gwt-fulltext sweep-js --collection 1234567 --name Dobar --table variantes.json --pages 4
```

`--collection` is required: the script filters with `c.collectionId=on` and `f.collectionId`. It never writes `q.groupName`, which does not filter, so a sweep covers a collection, not one film: a result from it is not a negative for a film.

The script asks for 100 results at a time, waits 3 seconds between pages and 20 seconds between queries (`--page-pause` and `--query-pause`; below 2 and 10 seconds they are refused), and runs one request at a time. It saves its place in the tab's `sessionStorage`, so after a reload you paste it again and it carries on where it stopped. It stops, and says why in `stopped`, on an HTTP 429 or any other error, on an answer that is not JSON or carries an `errors` list (the service may be failing; nothing is read as an empty result), and on an empty answer after earlier hits (the search may be throttling; run it again to accept the empty answer). When it finishes, `window.gwtSweep` holds `{results: [...], done: true}` and the same object is in `sessionStorage`; save it as a JSON file. The place is not sent as a search parameter (the place parameters make the search answer nothing): filter it afterwards.

```
gwt-fulltext ingest sweep.json hits.csv --group 000000042 --lugar "Villarreal"
```

`ingest` adds one row per result to the hits CSV of `gwt-fulltext log`, skipping what is already there. The `image` column then holds the short ark of the page (the result names a page, not an act), `name` the spelling that was searched, and `note` the type, a year read from the text around the name (`year in text 1861`, to check on the image) and a piece of the text. The volume's `recordDate` range is never used as a date. `--lugar` keeps the results whose record place contains the text, ignoring case and accents. Exit 1 when nothing was added. Everything else in step 5 applies: a hit is a lead, and the act is read on the image.

## `gwt-fulltext sls-scan-js`

Reading the transcript of every image of a film one by one costs about 14 round trips per image. `sls-scan-js` prints a script that does one call per image, inside a signed-in familysearch.org tab, and returns only the lines that contain the name or its spellings. The program itself never touches the network.

```
gwt-fulltext sls-scan-js --arkmap arkmap.tsv --desde 120 --hasta 180 --name Dobar --table variantes.json
```

`--arkmap` is the file `gwt-film arks-save` writes (image number and per-image reference, one pair per line, header skipped). `--desde` (default 1) and `--hasta` pick the images (both included). Without `--hasta` the scan is one batch of 100 images (`--desde` + 99); run it in batches of 60 to 100 images and wait between batches. No row in the range exits 2, and an empty `--name` exits 2. `--name` is repeatable and its spellings are added, as in `sweep-js`. The script needs the tab's own `Authorization` header in `window.__hh` (an object of header name and value that you capture from one of the tab's calls; it stays in the tab, nothing is printed or saved). It reads only, waits `--pause` seconds between images (default 1.5, below 1 is refused), stops on an HTTP 401, 403 or 429 and says so in the last row. Any other failure (another HTTP error, a page that is not JSON, an answer with no transcript lines) is never an empty result: that row carries `err`, and three errors in a row stop the scan with a `stopped` row (an expired session or a failing service would otherwise look like a film with no hits). For each image it returns `{im, nl, hits: [{line, rect, line_rect}]}`, at most 8 hits per image, `rect` being the box of the first matching word and `line_rect` the box of the whole transcribed line, so a reader can open the crop of that line. Both are copied as the service gives them, a string `x,y,w,h` (left, top, width, height, in image pixels); a match that crosses two words can give several boxes in one string, separated by a space (`794,625,73,54 867,625,7,54`). Seen on a real answer (one image of a parish register): `line_rect` was present on every line and each word carried its own `rect`. On the index pages of a book `rect` came back `null`, and so can a match that crosses columns; `null` means no box, never a box at 0,0. The scan only reads the fields `rect` and `bbox` of a word and of a line. A hit is a lead: read the act on the image.

The script keeps its progress in the tab. `window.gwtScan` is the list of rows read so far (the same list the script returns) and `window.gwtScanEnd` is an empty string while the scan runs and becomes `done`, `http` (stopped on a 401, 403 or 429) or `errors` (three errors in a row) when it ends. If the call is cut short (the tool timed out, the answer was lost), read `window.gwtScan` in the same tab, without reloading it: the images already read are there and the one being read is not. An empty `window.gwtScanEnd` with rows in `window.gwtScan` means the scan did not finish; resume with `--desde` set to the next image. Both are lost when the tab is reloaded or closed, and each run starts them again. `done` means the loop ended, not that every image was read: an image that gave a network error or a bad answer is a row with `err` and the scan goes on, so look at the `err` of the rows in `window.gwtScan` before you count an image as read.

## Searching the record index by hand and crossing it with ya-constan

This is a recipe for a person who reads the results page of familysearch.org in a signed-in tab. The program does not search: nothing in this repository calls the site, and a script of this kind is run one search at a time, at the pace the site allows, never as a loop over many names.

The results URL takes the given name, the surname, the surnames of the father and of the mother and a range of years:

```
https://www.familysearch.org/en/search/record/results?q.givenName=Ana&q.surname=Lando&q.fatherSurname=Sefra&q.motherSurname=Quella&q.anyDate.from=1840&q.anyDate.to=1860&count=20
```

These parameter names are the pattern in use; the place filter is fragile, so leave it out and read the place in the rows instead. To follow a branch with no known parents, put the name of the grandfather in the father field and read the rows for a child with that father.

Before you trust a count, check the session:

- The page shows a notice that asks to sign in to see all results when the session has fallen. Count that notice on the page before the search and again after it. A count of zero results is a real zero only when the notice is absent both times; with the notice it is a false zero (it has happened twice).
- A page that comes back with no results heading is not a zero: wait a few seconds and read the same page again, up to three times. If it is still empty, say "page empty", never "0 results".
- The total is in the heading `Results (N)`. Write it down with the search, so a later reader sees which searches were read.

Keep one row per record: the ark, the event, the date, the place, the name, and the list of people with their role (father, mother, spouse, grandfather, witness). To cross the rows with the tree, save one row per event with the columns `persona`, `evento`, `anio` and `lugar` (and `fecha` when the record gives a full date), and run `nuevo` (above) against the latest ya-constan file. The `evento` column must use the same words as the ya-constan file (`Birth`, `Baptism`, `Marriage`, `Death`, as that file writes them; only accents and case are ignored): a row written `Nacimiento` never matches `Birth`, so every such row comes out `nuevo`.

```
gwt-fulltext nuevo filas.csv ya-constan.csv > cruce.csv
```

Read the `estado` column as the verdict for each row: `ya consta` is "known", `nuevo` is "possible new" (the tree holds no act that looks like it), and `revisar` needs the image. A record for a person with a different spelling of the name can come out `nuevo`: try the spellings of `variants` (above) before you call an act new. The rows hold real people, so keep both files outside the repository.

## `gwt-fulltext transcript`

The viewer reads an image's machine transcription from its own request, one answer per image, with no paging. Save that answer from the signed-in tab as a JSON file (the whole answer: a capture cut short is refused) and turn it into the text file `scan` and `phrase` read:

```
gwt-fulltext transcript image.json > transcript.txt
gwt-fulltext transcript image.json --entities
gwt-fulltext transcript image.json --header
```

The text has one line per transcribed line, in the answer's own order (regions, then lines, then words), with commas and full stops joined to the word before, and opening marks (`¿`, `¡`, `(`) joined to the word after. `--entities` prints instead one line per tagged word: line number, type (`PERSON_MALE`, `PERSON_FEMALE`, `LOCALE`), subtype (`GIVEN`, `SURNAME`, or `-`), the word, and the OCR original when it differs (`-` when it does not). `--header` first prints the image id, apid, group, collection, creator and custodian as `#` lines. The line numbers match what `scan` prints for the saved text. Both the bare answer and a saved envelope with the answer under `json` are read. Offline: the Python never fetches, and the answer's tags are the machine's, so a tagged name is a lead and the act is read on the image. Exit 1 when the image has no transcription (an empty answer is the answer), 2 when the file is not an image-records answer or is cut short.

## `gwt-fulltext scan`

Save the text of an image's TRANSCRIPT to a file (or make it with `transcript`), then:

```
gwt-fulltext scan transcript.txt --name Dobar --name Marlén
```

Each line of output is: line number, `exact` or `check on the image`, the word, the name it matched, the line. A word close to a name (default similarity 0.75, change with `--cutoff`) is a doubtful reading, not a finding. Exit 1 when nothing matched.

## `gwt-fulltext phrase`

A search-phrase hit can be false: the OCR joins the last word of one column with the first word of the next, and the search shows them as one phrase. To check a hit against the transcript you saved:

```
gwt-fulltext phrase transcript.txt --phrase "Erbau Sola"
```

Each line of output is: line number, `exact` or `doubtful`, the phrase, and why (`line break`, `wide gap`, or both). The words joined by single spaces on one line are exact; a line break or a wider gap between them means the OCR may have crossed a column, so open the image and look. Exit 1 when the phrase is not there at all.

Nothing is fetched, nothing is written to Gramps, and the tests use invented names and numbers only.

## `gwt-fulltext filtra`

The search answers for the whole collection, so the agent that ran it saves the JSON answer to a file and keeps only the entries that belong to the film or place at hand:

```
gwt-fulltext filtra answer.json --lugar Archena --tipo Burial --desde 1900 --hasta 1910
```

Each output line is the image ARK, the date range, the act type and the place, one per kept entry; `--detalle` adds the first 160 characters of the machine transcript, whitespace collapsed. `--ark-prefix` keeps entries whose image ARK starts with a prefix. The year window intersects each entry's date range: an entry dated "1963-1974" survives `--desde 1970 --hasta 1980` and dies under `--desde 1990`; an entry with no year in its date is dropped as soon as a window is given. The count of kept and total entries goes to stderr. Exit 0 when at least one entry was kept, 1 when none matched, 2 when the file is not a saved search answer. Saving the answer is the agent's job, from the tab already signed in; the tool only reads the file. The transcript text is the machine reading: a name in it is a lead to check on the image, never a finding.

## How far a negative reaches (`cobertura`)

`gwt-fulltext cobertura RESULTS.json [...] --total N` (or `--arkmap FILE`) reads saved results answers or sweep results and says how many images of the group appear in them, and `ruido`: the words present in at least 80 % of those images (`--ruido` changes the share; at least 3 images), such as the priest's surname. An image that is not in the answer has not been shown to lack the name.

## `gwt-fulltext parecido`

`gwt-fulltext parecido lectura-a.txt lectura-b.txt` compares two readings of the same act word by word (case, accents, punctuation and end-of-line hyphens ignored) and prints only the differences: `distinto`, `solo-A` or `solo-B`, then both words and the two words before. Exit 1 when they differ.

## `gwt-fulltext bloqueo`

The search can throttle quietly: empty answers and no 429. Keep a TSV with `time`, `query`, `hits` for your calls; `gwt-fulltext bloqueo calls.tsv --ledger ledger.tsv` lists the empty answers that follow a burst (six calls in 180 seconds by default) and turns the ledger's `none` rows of those searches into `suspect`, with the time. Nothing is erased: the old row is voided. Rerun a `suspect` search through `gwt-gate`. Exit 1 when something is suspect.

## `gwt-fulltext indice-renglon`

For a volume whose index numbers entries or lines instead of margin folios: give two or more verified `NUMBER:IMAGE` anchors and the number the index shows. `gwt-fulltext indice-renglon --anchor 1:10 --anchor 101:15 --entrada 61` answers the image, the convention of the book (`folio` up to 2.5 numbers per image, else `renglon`) and `extrapolado` outside the anchors. Open the image to confirm.

## `gwt-fulltext nombres`

Before writing a name down: `gwt-fulltext nombres dump.json --name Nadal` (a `gwt-check` dump; `--tipo nombre` for given names) says whether the tree holds it and warns of dangerous lookalikes, one letter apart (Nadal/Naval) or with the same consonants (Baster/Bastar). Exit 1 on a warning.
