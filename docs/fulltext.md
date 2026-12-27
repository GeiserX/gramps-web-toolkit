---
title: "Search old surname spellings in OCR text: gwt-fulltext"
description: "Build full-text search addresses with spelling variants of a surname, and scan saved transcripts and results offline for hits you have not seen."
---

# gwt-fulltext

`gwt-fulltext` works offline. It formats search addresses for manual use and reads saved transcripts, results and local research tables. Use files you are allowed to keep and store personal data outside the repository.

Keep all nine digits of the film's DGS number, including leading zeros. Check each result's film and place because a search can include other collections. Verify the name, date and relationships against the original image. Handwriting recognition can miss entries, join text from different columns or confuse digits. A blank page, an access restriction or a failed search leaves coverage unknown.

## `gwt-fulltext url`

```
gwt-fulltext url --group 000000042 --text "por nombre Ana" --variants Dobar
```

Prints one address per line: each `--text`, followed by one for each spelling variant of the surname, ordered most plausible first so a shortened list keeps the likeliest spellings. Each generated variant applies a single change to the name as written (two changes at once, as in `Sefra`/`Siefre` or `Chervon`/`Chavon`, belong in the table below):

1. The name as written.
2. Single-letter and ending swaps: `b`/`v`, `r`/`s`, `z`/`c`, `y`/`i`, `ll`/`y`, `r`/`l`, `e`/`ie`, `s`/`z`, `a`/`e`, final `un`/`o` (`Edarzun`, `Edarzo`), or a final `s` added or dropped (`Siefre` -> `Sefre`, `Zefra` -> `Sefra`, `Dorgas` -> `Dorgaz`, `Gomundo` -> `Gomundos`).
3. Spanish `r`/`rr` changes: a single `r` doubled where a Spanish `rr` can stand (between vowels or at the start of a word), or `rr` made single (`Maria` -> `marria`, `Rosa` -> `rrosa`, never `marrti` or `velarr`).
4. Article fusion and splitting (`la`, `el`): an article splits off only when the remainder still has four or more letters (`Larosa` -> `rosa`, never `Elena` -> `ena`). An article fuses only onto a single-word name (`de la Rosa` never gives `lade la rosa`) and never onto a name that already starts with the same article (`Elena` gives `laelena`, never `elelena`, while `Orden` gives `laorden`).
5. Doubled `rr` forms of article spellings come last (`larrosa` before `rosa`). A word split from an article never doubles its initial `r` (`Larosa` -> `rosa`, not `rrosa`, while `Rosa` itself still reaches `rrosa`).

The `--group` value must be nine digits; anything else is refused instead of padded.

## Examples of spelling changes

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

Check a TSV with one image number and reference per line. A leading byte order mark is fine. A TSV must start with a header row whose first cell is `image`, `imagen`, `im`, `n`, `num`, `number` or `numero` (any case); without a header the checker reports it as a problem, because `gwt-film` skips the first line. A JSON object mapping image numbers to text references also works. Repeated JSON keys count as repeated image numbers. The checker reports each problem separately.

- an image number below 1 or containing anything except ASCII digits, including surrounding spaces,
- an image number above `--total`, the number of images of the film;
- an image without a reference, or whose reference has spaces around it;
- an image number that appears twice, with the line of its first appearance;
- a reference that belongs to two different images;
- the numbers missing from 1 up to `--total` (or up to the highest number when there is no `--total`), as ranges: `images missing: 3-4, 6`.

With no problem it prints `ok` and the number of rows and exits 0. With any problem it exits 1. A missing or unreadable file, a broken JSON file and a `--total` below 1 exit 2. The lines are counted from the first line of the file, blank lines included. Without `--total` a missing tail cannot be seen: pass the number of images the film has.

The check is local. It cannot tell you whether the archive recognizes a reference.

## `gwt-fulltext nuevo`

```
gwt-fulltext nuevo candidatos.csv ya-constan.csv > cruce-nuevo.csv
gwt-fulltext nuevo genae.candidates.json ya-constan.csv > cruce-genae.csv
```

Before you mark an act as new, see whether the tree already holds it. `nuevo` reads a CSV of candidate acts (the columns `persona`, `evento` and `anio` are required; `fecha`, `lugar` and `evento_id` are optional) and the ya-constan CSV (the columns `persona_id`, `persona`, `evento`, `anio`, `fecha`, `lugar` and `evento_id` are required, one row per event; a file saved with a byte order mark is fine). It prints one row per candidate: `estado`, `motivo`, the candidate columns and the `ya_persona_id` and `ya_evento_id` of the act it matched.

`nuevo` also reads a normalized candidates file (a JSON object `{"candidates": [...]}`, the shape [gwt-rank](rank.md) reads and a Genae search writes as `<key>.candidates.json`) in place of the CSV. It never runs a search: give it a file that already exists. Each event of a candidate is one row: `persona` is its `name`, `evento` is the event key with a capital (`birth` is `Birth`, `marriage` is `Marriage`), `anio` is the event `year`, `lugar` is its `place`, `evento_id` is empty. When the candidate has a single event, its `date` in the form day/month/year (the day first: `29/04/1904`) becomes `fecha` as year-month-day if its year is the event year; a candidate with several events gets no date. An event with no four-digit year (or a range of years), and a candidate with no name or with no events (absent, empty or not an object), are skipped, and the error output says how many. A JSON list, or an object with no `candidates` list, exits 2. A date that is not a real day (`45/13/1773`, `31/04/1773`) gives no `fecha`, only the year. A Genae baptism is crossed as `Baptism`, including older Genae candidates that marked it `birth` but whose block can be identified from the role, id prefix or original search endpoint. An old Genae row whose type remains unclear goes to `revisar` as `Unclassified`, not to a birth match. When both `birth` and `baptism` are present, each is crossed separately. A nearby `Birth` alone calls for review, not an exact act match. Read the image before counting a candidate match as the same act. A row Genae marks as a phonetic suggestion keeps the name as the site wrote it, so it is crossed on that name.

- `ya consta`: only with real corroboration. The candidate has the `evento_id` of a known act, or it has the same person with a name of two words or more, the same kind of act and the same complete date (year-month-day on both sides, a real day in the event year), and no place contradicts it.
- `revisar`: the person and the kind of act match but that does not prove the same act, or something differs. The reason says what: a one-word name (`nombre de una palabra, mismo acto y anio`), a year or a partial date only on either side (`mismo nombre, acto y anio, sin fecha completa`), another year, an empty year in ya-constan, a full date that differs, a place that differs, or a name that is the same plus more words in the same year (Juan Sefra and Juan Sefra Quella). The id columns name the known act it resembles. A person decides these; none is "new" yet.
- `nuevo`: no known act of that kind has that person. A different kind of act (a death, when only the birth is known) is new.
- The same person means the same words of the name, in any order, with accents and case ignored. A single word alone never matches part of a longer name.
- A year-only or partial date (`1853`, `1853-02`) does not contradict a full date in that year (`1853-02-19`), but it is not enough for `ya consta` either: it comes out `revisar`. Two full dates that differ do not agree. An empty date or place on either side does not contradict.
- `evento` must be the same word in both files after accents and case are ignored. The one exception is the start of a life: Birth, Baptism and Christening are told apart by a person, so a candidate of one of them for a person the tree knows by another of them, in the same year or one year apart, is `revisar` (`mismo nombre, nacimiento y bautismo`), never `ya consta` and never `nuevo`. A Death or a Marriage is a different kind.
- Two people with the same name in the same year are never hidden: the same name, kind of act and year with no complete date on both sides comes out `revisar`, never `ya consta`. Give `fecha` (and `lugar`) when you have them, and read the image when the name is a common one.
- A candidate with a bad year stops the whole run with exit 2 before any row is printed.
- The year of a candidate is four digits. A file without the required columns, or a missing file, also exits 2. The counts of each state go to the error output.

The ya-constan file holds real people: keep it outside the repository. A `nuevo` only says the tree has no act that looks like it; read the image before you add anything.

### `nuevo --persons`: one answer per person of a search

```
gwt-fulltext nuevo --persons runs/<key>.persons.tsv --evento Birth ya-constan.csv > cruce-personas.csv
```

`--persons` takes the `<key>.persons.tsv` that `gwt-read saved search --input SEARCH.json --out results/` writes ([read](read.md)) in place of the candidates file, so a search and the ya-constan file are crossed in one step: one row per person, not one per record. Give only the ya-constan CSV after it. `--evento` is required, because a persons file does not say what kind of act the records are: `Birth`, `Baptism` or `Christening` (accents and case ignored; any other word, including `Marriage` or `Death`, exits 2 because a persons file holds birth years — use a candidates file for marriages and deaths). Every person is crossed as that one event, so run it once per kind. The states and their reasons are the ones above. A persons file has no dates, so a name and a year alone are never `ya consta` here: the best a person reaches is `revisar` (`mismo nombre, acto y anio, sin fecha completa`) with the tree id of the act it resembles. The output has the same columns plus `arks`, the record ids of the person, so the answer can be traced to the records.

- A years range (`1851-1852`) is tried at both ends and the better state is kept; the `anio` column says which year gave it.
- A person with no year, or a year that is not four digits, is `revisar` (`sin anio: nada que cruzar`, `anio ilegible`), never `nuevo`: nothing can be said.
- A person with no name is skipped; the error output counts them.
- The places are not compared: a person holds the places of every record, so a place cannot contradict the tree here.
- A parent already in the tree turns a `nuevo` into `revisar`: the `father`, `mother` and `parents` columns are crossed with the names of the ya-constan file, the same words in any order (accents and case aside), and a name shorter than two words never matches. The reason is `un progenitor ya consta: NAME (ID)` with the parent's tree id, and the `ya_persona_id` and `ya_evento_id` columns stay empty: they hold a match of the person, never of a parent. It only ever upgrades `nuevo`: another `revisar` stands as it was.
- A file that does not start with the `name`, `years`, `father` header exits 2. Another argument mix (`--evento` without `--persons`, two files with `--persons`) also exits 2.

## `gwt-fulltext variants`

`gwt-fulltext variants Dobar` lists the spellings on its own.

`--variants-basic` on `url` and `variants` skips article forms and the doubled-r spellings derived from them. It warns that a negative from this shorter list is partial. Record `basica` in the `variantes` field of a negative search. The default includes the full list.

Both `url` and `variants` take `--table variants.json`, a local JSON object of name to spellings, the same format as `gwt-fetch variants --file`:

```json
{"Dobar": ["Dobar", "Dovart", "Dobare"]}
```

The entry for the name (key matched ignoring case) is added after the letter changes, each spelling once. Use it for the spellings a person has seen in the registers, which no letter rule can guess. The table is yours and stays outside the repository. A table that is not an object, or spellings that are not a list of strings, exit 2.

## `gwt-fulltext log`

Keep the hits you have already seen in a CSV so the same one is not looked up twice.

```
gwt-fulltext log hits.csv --group 000000042 --image 12 --name Dobar --phrase "por nombre Ana" --note "clear"
gwt-fulltext log hits.csv --group 000000042 --from seen.tsv
```

The file has the columns `group,image,name,phrase,note` and is created with its header on the first hit. A hit is the same when the film, the image and the name match (the name ignoring case); it is reported as `already logged` and not added again. `--from` reads lines of `image<TAB>name<TAB>phrase<TAB>note` (phrase and note optional) for hits you noted by hand. Exit 0 when something was added, 1 when everything was already there, 2 for a bad film, image, line or a CSV that is not a hits file (it is left untouched). Nothing here calls the network: the hits are the ones you copied yourself from the results page. The CSV holds your research, so keep it outside the repository.

## `gwt-fulltext ingest`

Import a local JSON file of saved hits. Each result needs nonempty text in both `id` and `query`. The optional fields `recordType`, `recordPlace` and `fragment` describe the hit and accept text or null. A malformed result stops the import before the CSV changes.

```json
{"results":[{"id":"3:1:AAAA-1","query":"Dobar","recordPlace":"Villarreal Inventada","fragment":"Ana Dobar, 1861"}]}
```

```
gwt-fulltext ingest sweep.json hits.csv --group 000000042 --lugar "Villarreal"
```

`ingest` adds one row per result to the hits CSV of `gwt-fulltext log`, skipping what is already there. The `image` column then holds the short ark of the page (the result names a page, not an act), `name` the spelling that was searched, and `note` the type, a year read from the text around the name (`year in text 1861`, to check on the image) and a piece of the text. The volume's `recordDate` range is never used as a date. `--lugar` keeps the results whose record place contains the text, ignoring case and accents. Exit 1 when nothing was added. Verify each lead on the image.

## Comparing saved records with the tree


```
gwt-fulltext nuevo filas.csv ya-constan.csv > cruce.csv
```

Read the `estado` column as the verdict for each row: `ya consta` is "known", `nuevo` is "possible new" (the tree holds no act that looks like it), and `revisar` needs the image. A record for a person with a different spelling of the name can come out `nuevo`: try the spellings of `variants` (above) before you call an act new. The rows hold real people, so keep both files outside the repository.

## `gwt-fulltext transcript`

For a local image-records JSON file containing `stuff.regions`, extract machine text for `scan` and `phrase`.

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

Filter a local results JSON file by place, record type, date or image reference.

```
gwt-fulltext filtra answer.json --lugar Exampleville --tipo Burial --desde 1900 --hasta 1910
```

Each output line is the image ARK, the date range, the act type and the place, one per kept entry; `--detalle` adds the first 160 characters of the machine transcript, whitespace collapsed. `--ark-prefix` keeps entries whose image ARK starts with a prefix. The year window intersects each entry's date range: an entry dated "1963-1974" survives `--desde 1970 --hasta 1980` and dies under `--desde 1990`; an entry with no year in its date is dropped as soon as a window is given. The count of kept and total entries goes to stderr. Exit 0 when at least one entry was kept, 1 when none matched, 2 when the file is not a saved search answer. The transcript text is the machine reading: a name in it is a lead to check on the image, never a finding.
