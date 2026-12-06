# gwt-fsindex: query an exported index by the parents

An index export (the open FamilySearch indexes, a parish index, a CSV passed round as TSV) lists one act per row with the child and both parents. Searched by the parents it answers two things at once: which children of the couple are already indexed, and where a child is probably missing, because siblings on a baptism index tend to arrive every one to three years.

```bash
gwt-fsindex INDEX.tsv --padre "Tibo Arnal" --madre "Rosa Miral" [--hueco-meses 36] [--variantes variantes.json] [--json]
```

The index TSV has a header and the columns `given`, `surname`, `father`, `mother`, `date_iso` (`YYYY` or `YYYY-MM-DD`), `type`, `place`, `ref`; only `given`, `father`, `mother` and `date_iso` are required. Names match without case or accents, on the first given name and the first surname (a father recorded with a second surname still matches "given first-surname"), so a hit is a lead to verify against the act, never a match.

`--variantes variantes.json` reads a local JSON object of surname to spellings, the same format as `gwt-fulltext --table` and `gwt-fetch variants --file`: `{"Tevar": ["Tevar", "Tebar", "Tobar", "Tovar"]}`. A parent then also matches when the index spells the first surname as a listed variant (the table key ignores case and accents). The first given name must still match, and both parents must match. Only the parent's surname you ask for is widened, so a surname missing from the table matches exactly as before. A table that is not an object of lists of strings, or that cannot be read, exits 2. Keep your table outside the repository.

The children found print ordered by date (a year-only date sorts mid-year). Two siblings more than `--hueco-meses` apart (default 36) leave a gap worth a search, printed as `hueco: posible hijo no indexado`; a gap of exactly the limit is not a lead. Two siblings less than nine months apart cannot both be right and print `revisar fechas`; exactly nine months is fine. `--hueco-meses` under 9 is refused: it would hide real gaps. `--json` prints the children and the warnings as JSON. Exit 0 with children found, 1 when the couple has none in the index, 2 on input it cannot use (a missing file, a missing column, a header without rows). Offline: it reads the file and nothing else, and writes nothing.

```
1730-03-02	Pere Arnal Miral	bautismo	Villarreal Inventada	r1
1732-01-15	Marta Arnal Miral	bautismo	Villarreal Inventada	r2
1732-06-20	Joana Arnal Miral	bautismo	Villarreal Inventada	r3
1737-11-05	Tibo Arnal Miral	bautismo	Villarreal Inventada	r4
revisar fechas: 5 meses entre 1732-01-15 y 1732-06-20
hueco 1732-06-20..1737-11-05 (65 meses): posible hijo no indexado
```
