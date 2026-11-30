# Research method for Spanish registers

Working rules learned from reading Spanish parish and civil books by image. They add to [Finding church and civil registers](finding-registers.md) and [FamilySearch viewer notes](familysearch-viewer.md). Nothing here copies data from any archive.

## Order of work

1. **Census first, then the act.** Use the census or household list (the Spanish *padrón* and the ten-year *decennale* lists, where they exist) to learn names, ages and the likely parish. Then open the act. The list does not replace the act: it gives the target, the act gives the proof.
2. **Try the bride's parish and the groom's parish.** A marriage is usually in the bride's parish. If it is not there, read the groom's before you call it missing.
3. **Follow the chain to the end before closing a branch.** A prison or pension record gives a place and a date. A marriage gives a birth. A birth gives parents and grandparents. A pension gives children. Keep going until the chain stops on its own.
4. **Newspapers confirm side facts.** Digitised newspapers record causes, accidents and trials that parish and civil books leave out. Treat them as support for a collateral fact, not as a filiation.
5. **Unindexed collections are read by section.** Archive series described only in an online catalogue (prisons, courts, welfare) are not indexed by name in the usual search engines. Walk the series section by section and open the images. Record the full shelf mark and the detail-page URL of each file so it can be cited.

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
