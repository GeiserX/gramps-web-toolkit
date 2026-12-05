# gwt-acts

A reader of a register hands over what an act says. Before any of it goes into the tree, `gwt-acts` checks the card and, with a tree dump, says whether the person is already there. It reads a TSV and a [`gwt-check` dump](check.md) and writes nothing, to a tree or anywhere else. It never fetches.

Run it as `acts/gwt-acts` or `python3 acts/gwt_acts.py`, or install the package for `gwt-acts`. It uses [gwt-cross](cross.md) to match names and [gwt-dates](dates.md) to convert Republican dates, both in this repository.

```sh
gwt-acts check cards.tsv                 # is every card complete and consistent?
gwt-acts check cards.tsv --dump dump.json   # and is the person already in the tree?
```

## The card

One row per act, with a header. Columns, in any order: `card`, `type`, `given`, `surname`, `date`, `date_iso`, `republican`, `father`, `mother`, `state`, `cote`, `ark`, `url`, `filiation`, `zoom`, `place`, `notes`.

A card is **rejected** when:

- `cote`, `ark`, `url`, `filiation` or `date_iso` is empty;
- `state` is not `verificado-zoom`, `dudoso` or `por-confirmar-acta`;
- `state` is `verificado-zoom` and `zoom` is empty (the crop the identity lines were read on), or a name carries a `(?)`;
- `republican` is set and `gwt-dates` does not give `date_iso` for it;
- the date or the notes say "acte délivré" and `date_iso` does not start with `bef `: an issue date is not the date of the event.

A card with `father` or `mother` and any state other than `verificado-zoom` is marked **read-only**: its parents are not to be written.

## Looking the person up

With `--dump`, each card that was not rejected gets one verdict from the tree:

- `nouveau`: nobody in the tree fits;
- `already as P000123`: the surname, the full given name and the exact year agree (the place only adds weight); a tree date with a modifier, another calendar, a quality or a span is never used for the year;
- `possible duplicate (?) P000123`: they agree in part. Several ids mean equal scores, never a pick.

The score is the one `gwt-cross` uses, so spelling variants count (a surname that matches only by sound gets a `spelling:` note naming the tree's spelling). When the person is found and the act's full day differs from the tree's for the same kind of event (baptism or birth, burial or death), the line says `CONFLICT P000123 Birth: the act says ..., the tree says ...`. A tree date that is vaguer but contains the act's day (a month, a year) is not a conflict. Nothing is replaced: the conflict is for a person to decide.

## Output

A TSV on standard output: `card`, `verdict`, `detail`. Cells have no tab or newline and a leading `=`, `+`, `-` or `@` is neutralised. Exit 0 when no card was rejected and no conflict was found, 1 otherwise, 2 when a file cannot be read, or when its header has none of the card columns (a transcription sheet with its own column names): that is one line on stderr naming the columns it has, not a rejection per row. Header names read the same in any letter case and with space around them (`Type` is the `type` column).

This is a lead for the reader, not an identification: a match is two sets of words that look alike.

## Independent table and margin readings

Optional fields `source_kind` (`act-body`, `decennial-table`, `margin`),
`table_date_iso`, `table_name`, `margin_date_iso`, and `margin_name` retain independent
readings. A table or margin crop cannot establish `verificado-zoom`; that state
requires reading the act body. Missing `source_kind` keeps older cards compatible,
but is not proof that their source is an act body.

A secondary date must use the card's ISO date syntax. Keep an ambiguous `idem` in
notes until the referent is read. Different dates or names produce `CONFLICT`, also
without a dump, with exit 1. Both readings remain unchanged. A partial date versus
an exact date is flagged conservatively for review, not automatically corrected.
Name comparison ignores case and accents, not spelling differences. This checker
reports conflicts; it does not authenticate a document or apply a correction.

## Checking a whole marriage sheet: gwt-sheet

`gwt-sheet check SHEET [--json]` reads a marriage transcription sheet (CSV or TSV) with columns `imagen`, `acta`, `fecha`, `novio`, `padres_novio`, `novia`, `padres_novia`, `difunto`, `dispensa`, `notas`, `confianza`. It needs `imagen`, `novio`, `novia` and `fecha` in every row and reports, by row number (the header is row 1): `missing`, `year` (no year from 1500 to 2099), `confianza` (not alta, media or baja), `repeat-act` (same image and act number), `repeat-pair` (same groom, bride and year) and `act-order` (an act number lower than the one before it on a later image). A repeated pair can be a real homonym couple: it says "look", not "duplicate". Exit 0 clean, 1 findings, 2 unreadable file. It never touches a tree or the network; use `gwt-acts check --dump` to look the people up in a tree dump.
