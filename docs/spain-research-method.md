---
title: "How to research ancestors in Spanish registers"
description: "A working order for Spanish parish and civil books: census first, both spouses' parishes, marriage files, index coverage and reading by image."
---

# Research method for Spanish registers

Working rules learned from reading Spanish parish and civil books by image. They add to [Finding church and civil registers](finding-registers.md) and [FamilySearch viewer notes](familysearch-viewer.md). Nothing here copies data from any archive.

## Order of work

1. **Census first, then the act.** Use the census or household list (the Spanish *padrón* and the ten-year *decennale* lists, where they exist) to learn names, ages and the likely parish. Then open the act. The list does not replace the act: it gives the target, the act gives the proof.
2. **Try the bride's parish and the groom's parish.** A marriage is usually in the bride's parish. If it is not there, read the groom's before you call it missing.
3. **Follow the chain to the end before closing a branch.** A prison or pension record gives a place and a date. A marriage gives a birth. A birth gives parents and grandparents. A pension gives children. Keep going until the chain stops on its own. For the tree tips themselves, [working back from the tree tips](puntas.md) turns that chain into a queue per couple.
4. **Newspapers confirm side facts.** Digitised newspapers record causes, accidents and trials that parish and civil books leave out. Treat them as support for a collateral fact, not as a filiation.
5. **Unindexed collections are read by section.** Archive series described only in an online catalogue (prisons, courts, welfare) are not indexed by name in the usual search engines. Walk the series section by section and open the images. Record the full shelf mark and the detail-page URL of each file so it can be cited.

## Two sources to try when the parish trail stops

Before opening a new source, check [gwt-ledger](ledger.md) for the same place, years and kind of search. A previous name-index query does not cover the underlying images. If a sibling's record might give the parents, use the existing [sibling research recipe](siblings.md#recipe-an-ancestor-blocked-reached-through-the-siblings) or search an exported baptism index [by both parents](fsindex.md); neither route identifies a sibling by name alone. In the private research notes, keep one row per known or candidate child: source and locator, whether it is an original read in image, an index entry or a link from another record, and the parents actually named. Leave the parent link unverified where there is no supporting act, and record discrepancies without merging candidates.

### Carmesí: find a Murcia household register

The [Carmesí project inventory](https://www.regmurcia.com/servlet/s.Sl?r=ReP-8585-DETALLE_REPORTAJES&sit=c%2C373%2Cm%2C139) lists digitisation batches that include *padrones de vecindario*. It is not a census index covering all of Murcia. Start with the municipality or historical district and the household's date range. Use the [catalogue's archive, series, title and date filters](https://www.regmurcia.com/servlet/s.Sl?r=ReP-26564-DETALLE_REPORTAJES&sit=c%2C373%2Cm%2C139%2Cserv%2CCarmesi) to look for *padrones de vecindario* or *padrones de habitantes*. If Carmesí does not list the target place or year, check the municipal archive's own catalogue. The catalogue’s *Personas* filter searches authority entries, not the residents recorded on census pages. A keyword miss in a catalogue is not a negative household search. For example, the [Santomera household register dated 1786](https://www.regmurcia.com/servlet/s.Sl?METHOD=DETALLE&id=6728&sit=c%2C373%2Cm%2C139%2Cserv%2CCarmesi) is listed under Archivo Municipal de Murcia, *Padrones de vecindario*, shelf mark `AMMU LEG-1060-N-2-1`. That identifies a register, not a household or a page read.

Note the holding archive, series, shelf mark, place, years and whether the catalogue entry or the images were actually checked. If a copy can be read, record the image or page when transcribing the household. Then use [gwt-padron](padron.md) on the transcription to plan the next record search. Co-residence or an estimated age can guide that search; neither proves a parent-child link.

### Church marriage files: search for the file as well as the act

If a parish wedding is missing, inaccessible or known only from an index, look for an *expediente matrimonial* or *información matrimonial*. [Genealogía Hispana's guide](https://www.genealogiahispana.com/archivos/los-expedientes-matrimoniales-eclesiasticos/) explains why ordinary files may remain with the parish and why cases needing a dispensation may have gone to the diocese. Start with the parish or its successor for the ordinary file. Separately, if there is evidence of a dispensation, look for the diocesan series that handled it. Check the relevant historical jurisdiction and year for each route. In the Diocese of Cartagena, start with the parish for ordinary parish files. The regional archive directory identifies the [Archivo del Obispado de Cartagena](https://archivogeneral.carm.es/archivoGeneral/arg.contenido?detalle=77&idsec=660); the Ministry of Culture’s [Censo-Guía](http://censoarchivos.mcu.es/CensoGuia/fondoDetail.htm?id=588398) describes the surviving historical fonds there as a partial collection of documents from 1690 to 1902. Do not assume that it has a dispensation for every year in that range, or use its dates to infer a gap in parish records. Record the timespan, parish, both spouses, file type and any shelf mark the catalogue supplies. If no public finding aid resolves it, leave the file unverified and prepare a separate [archive request](archive-requests.md) rather than marking the source searched or sending an enquiry automatically.

[Gwt-dispensas](sponsors.md#gwt-dispensas-find-dispensations-and-kinship-impediments) flags wording in a transcription; it does not find a file. Distinguish a dispensation for kinship from one for banns. A catalogue entry, a petition or a granted dispensation is not proof that the ceremony took place. In the file itself, cite the relevant page and distinguish a statement by a witness from an enclosed baptism certificate or other original record. Treat any proposed filiation as a lead until the people and the relationship are supported by the documents.

## Coverage before an index negative

An empty index result counts as a negative only where the index says it covers the record. Volunteer indexes publish what they hold: [Genae's coverage pages](https://genae.org/cobertura) give the year ranges indexed for each locality, by baptisms, marriages and deaths, and the [Raíces Reino de Valencia parish table](https://www.raicesreinovalencia.com/sala/murcia/trabajos/parroquias.php) marks the transcription state of each parish series. Read the declaration for the place, record type and years before searching, and keep what it actually says as rows in the local access file: `online` only for ranges the index declares indexed, each with the coverage page as `evidence_ref` and the day it was checked. A range listed as pending or in progress, or not listed at all, gets no row: [gwt-access coverage](access-coverage.md) then answers `unknown`, which is the honest state, because an unindexed range is not proof that the records were not digitised somewhere else. A member-only table is different again: when the public page marks a series finished without giving years, record the series-level restriction in the research notes and treat the source as blocked; do not invent per-year coverage.

Log the cases differently. A search inside a declared indexed range that finds nothing is an index negative and can go in [the ledger](ledger.md) as `none` with its control run. A range with no declaration is `unknown`: the search says nothing about those years, so log only the years the index actually covers. A restricted table is `blocked`, not `none`: a source that cannot be opened is never a negative. Coverage is the portal's own dated claim, so re-check it when the portal updates, and never derive it from a "not found" result. Coverage also says what the index holds, not what the parish keeps: an index negative leaves out everything the indexers never saw.

For acts read by image the test is different: [gwt-negative](negative.md) judges whether the reading was complete. Which localities a private tree checks stays in the private notes; the access rows are a local file.

## Reading by image

- **FamilySearch** needs a signed-in session for images. When a book has no index, go by item and year: open any ark of the book, type the image number in the viewer, read the transcription, and bisect by date (three or four jumps usually land on a year).
- **A search hit is a lead.** Full-text search is fuzzy. Open each hit and check the act by text and by image before you count it. A miss in full-text search is not a negative result.
- **Murcia city archive** (`archivo.murcia.es`) serves the demographic registers of 1841 to about 1880 without a session. Each book has an alphabetic index by first name; keep a table of the page where each letter starts, per book, so the next search jumps straight there.
- **Some regional archive viewers** can be read without a browser: fetch the viewer with `start=N-1` and the page image under `images/<uuid>.jpg` with curl. Others need a wait of a few seconds between requests. Check the viewer's own behaviour first and respect its pace (see [gwt-gate](gate.md)).
- **Put slow or signed-in sources at the end of a batch**, so a session or a wait does not stall the work that needs neither.

## Recording

- **Negative coverage.** Log every book you swept without finding the act (book, years, names searched, how: image or index) with [gwt-ledger](ledger.md). A later search then starts where the last one stopped and does not repeat it.
- **A read act** is image plus transcription checked against each other (date, names, place). Cite the collection, item, image number and ark.
- **Doubtful readings** are marked as doubtful in the name field and the note, with the variant spelling kept. Do not merge people on a reading.
- **Before any write to Gramps**, take a labelled backup, apply with [gwt-apply](apply.md), and give every new fact a citation that links to the image.
- **Contradictions between acts** (for example, a burial that calls a man a widower while his wife's later burial calls her his widow) are recorded as a contradiction. Neither act is loaded as proof until the image has been read for who it names.
