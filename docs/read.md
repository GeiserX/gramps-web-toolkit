# gwt-read

```bash
gwt read pares search --given Ana --surname Zorvalo --out runs/     # public, no account
gwt rank runs/<key>.candidates.json --given Ana --surname Zorvalo --facts "by=1851 bp=Villazul"
gwt read pares record 9000001 --out runs/
gwt read genae search --given Ana --surname Zorvalo --out runs/    # public, no account
gwt read boe search --name "Ana Zorvalo Quemada" --out runs/      # public, no account
gwt read insee search --files deces-1985.txt deces-1986.txt --surname Ortega --surname Sanz --out runs/   # offline
```

`gwt-read` runs a record search, or reads one record, on a record site, and writes the answer in the shape every record-site reader in the toolkit shares. It reads three sites: [PARES](#pares), the catalogue of the Spanish state archives, [Genae](#genae), a volunteer index of parish records that `gwt-read` only searches: its rows are leads, not records, and the [BOE and Gaceta de Madrid](#boe-and-gaceta-de-madrid) text search, whose hits are mentions of a name in an official act. It also reads one source offline: [INSEE's French deaths files](#insee-french-deaths-files), downloaded once and read with no request at all. It is slow on purpose and cached. It has no [FamilySearch](#familysearch) source.

It never logs in and never asks for a password. PARES, Genae, the BOE and the INSEE files need no account. Standard library only.

## The reader shape

[gwt-mh](myheritage.md) (MyHeritage) and `gwt-read` (PARES, Genae, BOE, INSEE) write the same files, from `read/gwt_reader.py`:

| File | What it holds |
|---|---|
| `<out>/<key>.json` | the envelope: `url`, `final_url`, `captured_at`, and the answer as `text` (a page) or `json` (an API answer), plus the site's own keys (gwt-mh adds `html`, `graphql`, `plan`) |
| `<out>/<key>.candidates.json` | `{"candidates": [...]}`, the normalized records [gwt-rank](rank.md#the-candidate-record) reads |
| `manifest.tsv` | one row per file saved beside a record (an original image, a record page), in the columns [gwt-rawstore](rawstore.md) keeps |

Each command prints the lines a lane needs for its ledger row, one per line, tab-separated:

```text
source	pares
evidence	runs/pares-ana-zorvalo-1a2b3c4d5e.json
candidates	runs/pares-ana-zorvalo-1a2b3c4d5e.candidates.json
results	2 total, 2 read
```

A reader never writes the ledger: the lane runs `gwt-ledger check` before the search and `gwt-ledger add` after, with that `source` and `evidence`.

Every request goes the same way (the INSEE source makes none). A fresh answer in [gwt-fscache](fscache.md) is served from disk with no network call and no wait. Only on a miss does the request wait for its slot in [gwt-gate](gate.md), then leave. An answer that is not a result stops the run: nothing is written, nothing is cached, and the gate hears about it so every lane on the account pauses.

| The site answers | gwt-read does | Exit |
|---|---|---|
| HTTP 2xx with the JSON it expects, or a page with the record text it asked for | writes the envelope and the candidates | 0, or 2 with no results |
| HTTP 403 | blocks the site's gate for 24 h | 3 |
| HTTP 429, a captcha or block page | pauses every lane (20 min) and triples the gap | 3 |
| HTTP 200 with an empty body, a page that is not JSON from a JSON site, or a page without the record text from a page site (an empty frame, an Imperva block inside an iframe, the site's own error page) | read as a block: pauses every lane (on PARES, only once the source's canary has failed to answer too) | 3 |
| an empty or unreadable results page on PARES whose canary answers (checked once, live, at the gate's pace) | the query's own problem, not a block: the unreadable query is neither saved nor cached (the successful form and canary answers may be), and the gate hears nothing; record the row as `unproven` in gwt-ledger, never `none`, and carry on with the batch | 7 |
| HTTP 401, or a sign-in page | pauses every lane; stop and tell the person who decides | 4 |
| JSON of an unexpected shape, or another HTTP error | nothing saved, the gate is not told | 1 |
| the gate is paused | no request at all | 6 |

## Canary controls

A search that finds nothing proves nothing unless the site could have answered. A site under a soft block can answer HTTP 200 with an empty page skeleton, a site can change its "no results" wording, and a filter can stop working. Each source therefore declares canary searches: public, neutral queries that any working copy of the site answers with at least a known number of rows.

```bash
gwt read pares control                                         # run the canaries now
gwt read boe search --name "Ana Zorvalo Quemada" --controls both --out runs/   # canaries before and after
```

`control` runs each canary without the cache, through the gate like any request, and prints one line each. It exits 0 when every canary reads at least its minimum, and 3 with a `void` line otherwise:

```text
control	control	--given Cristóbal --surname Colón	25 read, want at least 10	ok
```

A PARES search that gets an empty page checks it once against the canary before it counts as a wall, at the gate's normal spacing. When the canary answers, the problem is that query, not the site: the search exits 7 (`unreadable`), the unreadable query is neither saved nor cached (the successful form and canary answers may be) and the gate hears nothing, so one odd query no longer pauses every lane or voids its batch. Record the row as `unproven` in gwt-ledger (open, to retry or narrow), never `none`. When the canary is empty too, reads short of its minimum, cannot be reached or meets a paused gate, the wall stands as before, and an empty page on the canary search itself is always a wall; a canary that answered short may be cached, and the probe always reads it live.

`--controls before|after|both` on `search` runs the canaries around that search, and reads the search itself without the cache, since the canaries only prove the site works now. A short canary before the search means no search. A short canary after it, or one stopped by a block or a captcha, makes the run void (exit 3): the envelope and candidates files the search wrote are removed (one `removed` line each), and so are the answers it cached, so nothing on disk reads as "none" and the next run asks the site again. To bracket a batch, run `control` before the first search and after the last one: a canary costs one search, which is two requests on PARES (the search form, then the search), so do not add it to every search.

| Source | Canary | Minimum rows |
|---|---|---|
| `pares` | `--given Cristóbal --surname Colón` (a surname alone is too broad: the site answers "too many results") | 10 |
| `genae` | none: the site's robots.txt disallows its search pages for every robot, so gwt-read adds no automated searches there | |
| `boe` | `--name "Manuel Rodríguez"` | 10 |
| `insee` | none: it reads files you downloaded, offline | |

A source added through the registry also names the marks of its results page: a row of results (`hits`), or the site's own words for "nothing found" (`none`). A page with neither is `unknown`, and `unknown` is a STOP, exit 3, never zero results. PARES, Genae and the BOE apply the same rule through their own page checks. [gwt-read sources](sources/index.md) explains how a new source declares all this.

## FamilySearch

`gwt-read` has no FamilySearch source. Nothing in the toolkit asks FamilySearch for anything with a person's session: no search, no record read, no token variable, no token file. A reader that took the `fssessionid` cookie as a Bearer token was removed for that reason.

What stays is offline. A FamilySearch record a person saved by hand as GEDCOM X JSON can still be read by [gwt-lint](lint-evidence.md), without any request. For the pace and access rules that apply to anything done on the site itself, see [hard-won lessons](hard-won.md) 1 to 5.

## PARES

PARES (Portal de Archivos Españoles, https://pares.cultura.gob.es) is the catalogue of the Spanish state archives: the Archivo Histórico Nacional, Simancas, the Archivo General de Indias, the Corona de Aragón and others. A search finds archival descriptions (a lawsuit, a file of proofs of nobility, a licence to sail to the Indies), not indexed people. It is public: no account, no token.

### Commands

| Command | What it does |
|---|---|
| `search [--given G] [--surname S [--surname S2]] [--words "W ..."] --out DIR` | the site's simple search: every word anywhere in a description, accents and case ignored. The words are the given name, the surnames, then `--words` |
| `record ID --out DIR` | one description, by its id or its `https://pares.cultura.gob.es/ParesBusquedas20/catalogo/description/<id>` URL |

| Option (before the command) | Default | |
|---|---|---|
| `--gate-dir DIR` | `~/.cache/gwt-gate-pares` | the site's pace, shared by every lane on the machine |
| `--cache-dir DIR` | `$GWT_FSCACHE_DIR` or `~/.cache/gwt-fscache` | the same cache `gwt-fscache` uses |
| `--lane NAME` | `$GWT_AGENT` or `gwt-read` | who asked, for the gate log |
| `--user-agent UA` | `$GWT_PARES_USER_AGENT` or `gramps-web-toolkit (+repo URL)` | the User-Agent header |
| `--refresh` | off | skip the cache; the requests still wait for the gate |

### What a candidate is

A PARES candidate is one description. Its title is the `name` gwt-rank matches the person's names against; a long title the results page cuts is read whole from the link. Each also carries `archive`, `dates` (of the file, as written), `reference` (the signatura) and `url`, and a `record` adds `fields`: every field on the description page, labelled as the site words them. A description is never the record's principal and carries no birth or death, because the dates of a file are not a person's: gwt-rank orders PARES results by how well the names match and never calls one strong. Open the description and read it before any fact goes into the tree.

### Requests, pace and cache

The site answers a search only inside a session. Without one it answered its own error page in our test, so a search that is not in the cache first fetches the search form for the session cookie, then the results: two requests, each waiting for its slot in the gate. The cookie lives in memory for that run only and never reaches the cache or a file. A `record` needs no session and costs one request. Requests ask for Spanish pages (`Accept-Language: es`).

The gate starts at one request every 15 seconds, never faster than one every 10, and a hit triples the gap up to one every 120 (`PACE` in `read/gwt_pares.py`). Searches stay in the cache for 7 days and descriptions for 90 (`PARES_RULES` in [gwt-fscache](fscache.md#freshness)). A page that is not the one asked for (no results block on a search page, no title on a description page) is a STOP like a block: nothing written, nothing cached, every lane pauses.

### Terms we rely on

- robots.txt (read 2026-10-25) has one group, `User-agent: *`, which disallows only `/*docroot/` and some language paths under `/man/`. The search (`/ParesBusquedas20/catalogo/find`) and the descriptions are not disallowed.
- The legal notice (https://pares.cultura.gob.es/comunes/aviso-legal.html) licenses reuse of the portal's content under Real Decreto 1495/2011, including copying and "extracción, reordenación y combinación de la información", on condition that the meaning is not distorted, the source is cited ("Origen de los datos: Ministerio de Cultura") and no endorsement is implied. It has no clause against automated access.
- Some images carry their own restrictions. `gwt-read` reads descriptions only, never images.

### What each kind of access sees

| Access | Descriptions and search | Images |
|---|---|---|
| Anyone, no account | every published description | the digitized images the archive publishes |
| Registered PARES user (free) | the same | the same; registration adds a notebook (agenda) and saved searches (*unconfirmed*) |

PARES has no paid tier.

### Not yet

No advanced search (dates, archive, fonds, reference number) and no second page of results: a search reads the first page the site gives (25 rows). No image download; [gwt-fetch](fetch.md) downloads archive images.

## Genae

Genae (https://genae.org) is a free volunteer index of parish baptisms, marriages and burials of the Region of Murcia and nearby villages of Albacete, Alicante, Almería and Granada. It is public: no account, no token. `genae search` asks the site's own search for the four blocks it shows (baptisms, grooms, brides, burials) and merges them into one candidates file for [gwt-rank](rank.md).

```bash
gwt read genae search --given Ana --surname Zorvalo --province mu --out runs/
```

| Option | Meaning |
| --- | --- |
| `--given`, `--surname` (twice for both surnames) | the name as the site's `n`, `a1`, `a2` fields; at least one is needed |
| `--province` | `mu` (default), `ab`, `al`, `am`, `gr` |
| `--locality` | the site's numeric locality id (its own `l=` field), or its listed name. Both are checked against the site's search form for `--province` first (the form is cached and never refetched by `--refresh`), and the run prints `locality<TAB><id><TAB><name>`. A blank value, an id the province does not list, or a name with no exact match (case, accents, hyphens and spacing aside) stops the search with exit 64; a name is never taken as a prefix, and the near names are offered instead. A form that lists no locality for the province exits 1: the site changed its form. With the flag left out the search is regional on purpose, because the site silently ignores an `l` it does not know. With a locality the site leaves out the place column, so candidates carry no place |
| `--from`, `--to` | year range |

Each row becomes a candidate. A baptism gives the child with the parents' first names. A marriage gives two candidates, one per spouse, with the full name only (the site does not split it) and the other spouse as a relative. A burial gives a death event. A marriage both spouses match appears in the groom and the bride blocks; it is written once. Rows the site marks as phonetic suggestions carry `phonetic: true`. gwt-rank reads neither the marriage event nor the phonetic mark, so a groom or bride ranks on names and spouse only, and the lane reads `phonetic` itself. Only the first page of each block is read (15 rows); a block that fills it prints as `15+ (cut: narrow the search)`. The gate keeps one request every 20 seconds at best (`PACE` in `read/gwt_genae.py`), so one search costs about a minute. Searches stay in the cache for 7 days (`GENAE_RULES`); when all four blocks come from the cache, the `results` line ends in ` (cache)` and the evidence has `from_cache: true`.

A page that is not the block asked for (an empty frame, the search form, a captcha) is a STOP: nothing written, nothing cached, every lane pauses. A block the site answers with its notice that no books are indexed for those years in that place is a real answer with no rows.

Genae publishes no terms for scripted use, and its robots.txt disallows `/buscar/` for crawlers. The reader keeps to a person's pace: one search of four requests a minute at most, each answer cached for a week, and it never pages. For the same reason Genae has no canary: `gwt read genae control` and `--controls` do not exist, so a Genae zero carries no proof the site could have answered. Genae rows are an index made by volunteers: a hit is a lead, and the act or the image behind it is the evidence.

## BOE and Gaceta de Madrid

The BOE's open-data API (https://boe.es/datosabiertos/api/api.php) answers by date and by law, never by a person's name, and its daily summaries start in 1961. The site's own search (https://www.boe.es/buscar/gazeta.php) takes a phrase in the text of the acts of the Gaceta de Madrid and the BOE. The collection starts in 1661, but the site says its text search works only from 1836 to 1959, and gives approximate results. It is public: no account, no token. `boe search` asks it for one phrase and reads the first page.

```bash
gwt read boe search --name "Ana Zorvalo Quemada" --born 1880 --out runs/
gwt read boe search --name "Ana Zorvalo Quemada" --born 1880 --parents "Juan y Antonia" --pdf-context 2 --out runs/
```

The phrase is always sent in quotes, so the site reads it as one name; it ignores accents. Each result becomes a candidate of role `mention`, never a principal, with the act's title in the note. A mention in an official act (a pardon, a pension, a call for places, an appointment) says a name was printed there. It does not say which person it is, and a common name hits many namesakes, so `gwt-rank` never ranks a mention above `weak`. A row whose title holds the whole name is marked `[name in title]`; the others matched in the act's text only.

| Option | Meaning |
| --- | --- |
| `--name` | given name and surname(s), sent as one phrase; at least two words |
| `--from`, `--to` | first and last publication, a year or `yyyy-mm-dd`; text search covers 1836 to 1959 |
| `--pages N` | read up to N pages of 50 results (1 to 5, default 1); `results` prints how many rows were read and how many the site found, and ends in ` (cache)` when every page came from the cache (the envelope's `from_cache`) |
| `--born YEAR` | the person's birth year: a row published before that year or more than 100 years after it is marked `IMPLAUSIBLE`, never hidden. A child is not ruled out: pension lists name orphans |
| `--parents "Father y Mother"` | the parents' first names the tree holds; with `--pdf-context`, an act that writes the parents after the name (the draft lists do: "Ana Zorvalo, de Juan y Antonia") is marked as the tree's parents or as other ones. Each parent is compared by first given name, so "José María" matches "José" |
| `--pdf-context N` | read the PDF of the first N rows `--born` has not ruled out (0 to 10, default 0), one request each, and add the words around the name to the note; needs `pdftotext` (poppler-utils), and without it nothing is fetched |
| `--near WORD` | mark a row whose title or department holds the word (a place, a trade); it marks, never hides. Repeat for more |
| `--out DIR` | where the envelope and candidates files go; another `--born`, `--parents` or `--near` writes another file |

Every act gets a `verdict` (also at the start of its note), and the search prints the three counts:

- `excluded`: published before the birth or over 100 years after it, or the act writes other parents at every place the name stands.
- `consistent`: the act writes the tree's parents after the name at least once.
- `open`: anything else.

No act is dropped and no verdict is proof. The name must stand as whole words ("Ana Zorvalo" is not inside "Juana Zorvalo"); a rank or title before it ("al Cabo Ana Zorvalo") changes nothing. When the text layer of the PDF does not hold the whole name (edicts and lists split names across columns), the note says `[name not whole in the text layer: open the PDF]`. The BOE prints in two or three columns, so the words around a name can mix lines of the next column; read them as a pointer to the page, never as the sentence.

The search does not index the annexes «Anuncios, avisos y Administración de Justicia» of many years, where edicts and requisitorias sit. Zero hits does not mean the person was never printed: [`gwt-fetch gazeta`](fetch.md#gazeta-the-historical-gaceta-de-madrid) downloads whole issues to search their text. `gwt-read boe` ranks a person's mentions; `gwt-fetch gazeta` lists and downloads acts and issues.

The BOE's robots.txt disallows `/buscar/gazeta.php?` and `/datos/pdfs/` for crawlers. The reader keeps to a person's pace: one search typed by a person at a time, one request every 6 s at best and never faster (`PACE` in `read/gwt_boe.py`), searches cached 7 days and PDFs 90 days (`BOE_RULES`), no parallel requests and no batch mode. The results link each act's PDF under `/datos/pdfs/`; the reader fetches the same file from `/gazeta/dias/yyyy/mm/dd/pdfs/`, which robots.txt allows, and uses the site's link only for a row without a date. To search several names, loop over `search` and rank the files together: `gwt rank runs/*.candidates.json`.

A page that is not a results page (the search form, a captcha) is a STOP: nothing written, nothing cached. So is an HTML page served at a PDF URL.

## INSEE French deaths files

INSEE publishes the "fichier des personnes décédées", every death registered in France since 1970, as one fixed-width text file per year, and per quarter and per month for recent years, under the Licence Ouverte: https://www.data.gouv.fr/datasets/fichier-des-personnes-decedees/ . You download the years you need once. `insee search` reads those files on your machine and never touches the network, so it has no gate and no cache. Each line whose surname matches a `--surname` becomes a candidate for [gwt-rank](rank.md):

```bash
gwt read insee search --files deces-1985.txt deces-1986.txt --surname Ortega --surname Sanz --out runs/
gwt rank runs/<key>.candidates.json --given Tomás --surname Ortega --facts "by=1921 bp=Villazul"
```

| Option | Meaning |
| --- | --- |
| `--files` | one or more INSEE files, read in the order given |
| `--surname` | a surname to keep. Repeat it: a line matching any of them is kept, so one pass over decades of files serves a whole branch; each line looks its surname up, so hundreds of `--surname` cost about what one does. Case and accents are folded and the surname must stand as whole words: `Ortega` keeps `ORTEGA` and `ORTEGA SANZ`, never `ORTEGAS`. At least one is needed |
| `--out` | where the envelope and candidates files go |

To try it without a download, `read/fixtures/insee-deces-1985.txt` holds six invented lines in the layout: `--files read/fixtures/insee-deces-1985.txt`.

Which files to pass:

- **Never mix a year's file with its quarter or month files.** They overlap, so the same death comes back twice with the same `id`, and gwt-rank lists both rows. Use the yearly file for a closed year, and the quarter or month files only for the year still running. The same file given twice does the same.
- **A death can sit in a later year's file.** A file holds the deaths registered that year, and a late registration carries an earlier death date (a 1997 death in the 1999 file). Pass every year from the earliest possible death year onward.

Here `--surname` is a list of surnames to keep, not the first and second surname it is for the other sources. To find who to look for, `gwt-leads --kinds missing-vital --format json` lists everyone with no death event (gap `death-missing`). gwt-leads holds back anyone who may still be alive, and those are often the people a post-1970 deaths file can answer: matching them against a file on your own machine is the private use `--include-living` is for. Never feed that list into searches on outside sites.

The layout is the one the dataset page gives ("Dessin d'enregistrement"), positions counted from 1:

| Positions | Field | Becomes |
| --- | --- | --- |
| 1-80 | name, `NOM*PRENOMS`, often closed by `/` | `surnames` (the part before `*`), `given`, `name` |
| 81 | sex, `1` male, `2` female | `sex` (`M`, `F`) |
| 82-89 | birth date `AAAAMMJJ`, `0000`, `00`, `00` when the year, month or day is unknown | `events.birth.year`, and `birth_date` as written |
| 90-94 | birth place code (the official geographic code; `99xxx` is a country) | `birth_place_code` |
| 95-124 | birth commune as written | `events.birth.place`, and `birth_commune` |
| 125-154 | birth country as written, blank for France | added to `events.birth.place` after a comma, and `birth_country` |
| 155-162 | death date `AAAAMMJJ` | `events.death.year`, and `death_date` |
| 163-167 | death place code | `events.death.place`, and `death_place_code` |
| 168-176 | death act number | `act` |

Every candidate is the `principal` of its line, with role `Principal`. Its `id` is the death date, place code and act number, which is how INSEE itself names a death. The full dates, the codes, the country, the act number, the `file` and its `line` stay in the candidate as fields gwt-rank does not score: gwt-rank scores years, and a year plus the birthplace is already enough for `strong`. A `strong` row is a lead for the verifier, never an identification. The reader writes no change list: the verifier reads the line and writes the [gwt-apply](apply.md) change. INSEE warns that its files are published once and never corrected, and that 1970 to 1975 may have gaps.

INSEE gives no death commune name, only its code, so `events.death.place` is the code: give gwt-rank `dp=<code>`, or leave `dp` out. A `dp=<town name>` never scores.

INSEE also publishes, in the same dataset, the "fichier des oppositions": deaths whose publication someone has opposed, listed by death date, death place code and act number, which is exactly the candidate `id`. The reader does not read it. Before anything you publish, drop the candidates whose `id` is in that file.

Every line of every file is checked, matched or not. A line whose columns do not line up stops the run with exit 2, the file and line in the message, and nothing written: a date that is not eight digits, a sex that is not `1` or `2`, a line too short to hold the death date (162 characters), or longer than two records (352 characters: two records glued on one line, or a file whose lines end in a carriage return alone, which would otherwise lose every record after the first). Real lines are 198 characters. A UTF-8 byte order mark at the start of a file is dropped. Blank lines are skipped. The death place code and the act number may be cut short, since the dataset page warns that some lines end in meaningless characters.

Some lines break INSEE's own rules with every column still in place. Dates are kept as written: INSEE's files hold days that never existed (29 February of a common year). They also hold a month 13 (1996), a day 60 (1991) and a full 80-character name with no `*` (2012), one line each in those years. These are what INSEE wrote, so the line is kept, never skipped and never fatal: the year is the date's first four digits, a name with no `*` is the surname whole with no given name, and the candidate lists the field under `"malformed"` (`["birth_date"]`, `["name"]`). The envelope gives each file's count of such lines under `malformed`, matched or not, and stderr names the file and the count.

The files are ASCII in practice: names and communes in upper case, without accents. The columns count characters, not bytes. A few lines, mostly foreign birthplaces, are not ASCII, and the encoding differs between years:

| Seen in | Encoding of the non-ASCII lines | Examples |
| --- | --- | --- |
| 2005, 2010 | the DOS code page CP850 | 0xA5 Ñ, 0xC7 Ã, 0xE0 Ó, 0xF8 the degree sign in `PARIS 12°` |
| 1999 | CP850 and Latin-1 lines mixed in one file | Latin-1 0xF1 ñ, 0xD1 Ñ, 0xB0 °, 0xE9 é |
| 2021, 2022 | a few UTF-8 lines | `°`, `²`, `é` |

So each line is read as UTF-8 when it is valid UTF-8 (plain ASCII is). Otherwise it is read both as CP850 and as Latin-1, and the reading with more accented letters of the French, Spanish and Portuguese alphabets (and `°`) wins; a tie goes to CP850. Such a candidate carries `"encoding": "cp850"` or `"encoding": "latin-1"`: its odd characters are our guess, so read them against the file.

The envelope lists each file with its sha256, its line count and how many lines matched, and the surnames asked for. The `results` line prints `N of M lines in K files`.

| Exit | Meaning | Files written |
| --- | --- | --- |
| 0 | at least one line matched | envelope and candidates |
| 2 | no line matched | envelope and an empty candidates file |
| 2 | a line out of the layout (the message names the file and line) | none |
| 1 | a file that cannot be read, or holds no line (a failed download) | none |
| 64 | no `--surname` | none |

So exit 2 means "none found" only when the candidates file was written. A download cut short at a line boundary cannot be seen from the file alone: compare the sha256 and line count the envelope lists for each file with the download.

## Tests

```bash
cd read && python3 -m unittest -v test_gwt_read test_gwt_pares test_gwt_genae test_gwt_boe test_gwt_insee test_registry test_controls
```

`test_registry` checks every source against the registry's shape, the three-state page classifier on fixture pages (a skeleton page is `unknown`, a STOP). `test_controls` checks that a canary skips the cache, that a short one voids the run, and that `--controls` brackets a search.

Invented people, descriptions and ids (the PARES pages in `read/fixtures/` keep the site's markup with invented content), a fake transport and a fake gate: the tests make no request to any site. They check that a search writes an envelope and candidates `gwt-rank` ranks, that a repeated search is served from the cache with no network call, that the gate is asked before every request, that a 403, 429, captcha, sign-in page or empty frame stops the run with nothing written or cached, that an empty PARES page its canary answers is unreadable (exit 7, no gate hit or denial) and stays a wall when the canary cannot answer either or is the search itself. The INSEE tests use invented fixed-width lines (`read/fixtures/insee-deces-1985.txt`, and lines built in the test). They check that the source asks for no gate, cache or network, that each line out of the layout exits 2 with nothing written, and that a value INSEE wrote out of its own rules is kept and marked.
