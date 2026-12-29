---
title: "Check transcribed parish and civil acts: gwt-acts"
description: "Check that each act card is complete and consistent, and see whether its person is already in a Gramps Web tree dump. It never writes to the tree."
---

# gwt-acts

A reader of a register hands over what an act says. Before any of it goes into the tree, `gwt-acts` checks the card and, with a tree dump, says whether the person is already there. It reads a TSV and a [`gwt-check` dump](check.md) and writes nothing, to a tree or anywhere else. It never fetches.

Run it as `acts/gwt-acts` or `python3 acts/gwt_acts.py`, or install the package for `gwt-acts`. It uses [gwt-cross](cross.md) to match names and [gwt-dates](dates.md) to convert Republican dates, both in this repository.

```sh
gwt-acts check cards.tsv                 # is every card complete and consistent?
gwt-acts check cards.tsv --dump dump.json   # and is the person already in the tree?
gwt-acts check new-cards.tsv --require-act-body
```

## When the act names a curator

```sh
gwt-acts check cards.tsv                       # the leads come out on their own, on stderr, with the verdicts
gwt-acts check cards.tsv --no-hints            # the verdicts alone
gwt-acts hints cards.tsv                       # the same leads as a table of their own
gwt-acts hints cards.tsv --country es --majority 25
```

A marriage that names a **curator or guardian** (`curateur`, `curatelle`, `tuteur`, `tutelle`, `curador`, `curadora`, `curatela`, `tutor`, `tutela`, with or without accents and in any case) may be the marriage of a minor. That is a **lead, not a fact**: the act may name the curator for another reason, and the command says nothing about the person and writes nothing to a tree. The words are looked for in the card's free text (`notes`, and `text` or `detail` when the sheet carries those columns).

`check` prints them by itself, one line on stderr per lead, next to the card's verdict: nothing has to be asked for, and `--no-hints` turns them off. `hints` prints the same leads as a table with `card`, `persona`, `fecha`, `pista` and `por_que`:

| lead | what it proposes |
|---|---|
| `menor-con-curador` | the act names a curator: the person may be a minor, this is not asserted. Two mentions are counted as two, and when the act says whose curator it is (`curateur de la future`) the lead says so |
| `ventana-bautismo` | the baptism falls between the marriage minus the age of majority and the marriage minus 12, the youngest age at which the Church married; only when the card carries `date_iso` |
| `entierro-padre-madre` | look for the burials of the parents before the marriage; **probable, not certain**, because a minor may be emancipated and a missing burial proves nothing |
| `acta-tutela-curatela` | the guardianship record of the local court, which usually names the guardian and says why |
| `contrato-matrimonial` | the marriage contract before a notary, of the same year or the one before |
| `parentesco-del-curador` | the curator's kinship to the person: an uncle or a cousin usually means the father has died. When the act itself says it (`cousin et curateur`, `son oncle`, `su tio`), the lead says the act already gives it and names the word, so nothing more is searched for it |

The age of majority comes from `--country`: 25 in France under the ancien regime and 25 in Spain, where the curator ad litem also exists for a minor's court acts. `--majority N` sets another age for another time or country; below 12 the command refuses (exit 2), because the window would make no sense.

A card whose `type` is a marriage (`boda`, `mariage`, `marriage`, `matrimonio`, `casamiento`) is a Marriage event and is checked like the other acts. In `hints`, a card that names another act gives nothing, and a card with no `type` at all is still looked at, so a sheet that leaves the column out gets its leads. `hints` exits 0 when there are leads, 1 when there are none, 2 when the cards cannot be read or the arguments do not hold. It reads no tree, writes nothing and searches no archive: it says what to look for, not what is there.

## The card

One row per act, with a header. Columns, in any order: `card`, `type`, `given`, `surname`, `date`, `date_iso`, `republican`, `father`, `mother`, `state`, `cote`, `ark`, `url`, `filiation`, `zoom`, `portales`, `original`, `place`, `notes`.

The `type` names the act: `bautismo`, `nacimiento`, `entierro`, `defuncion`, `matricule`, and a marriage under `boda`, `mariage`, `marriage`, `matrimonio` or `casamiento` (a Marriage event). Any other type is rejected.

A card is **rejected** when:

- `cote`, `ark`, `url`, `filiation` or `date_iso` is empty;
- `state` is not `verificado-zoom`, `dudoso` or `por-confirmar-acta`;
- `state` is `verificado-zoom` and `zoom` is empty (the crop the identity lines were read on), or a name carries a `(?)`;
- `state` is `verificado-zoom` and `portales` is empty: a certified act says where the entry was looked for. The
  portals are separated by `;` or `,` and read without case or repeats, so `FamilySearch` and ` familysearch ` are
  one portal. When `portales` names more than one, `original` must say `si` (they hold one original) or `no`
  (different acts), because two portals with the same entry are one original; `unico` is a verdict about one
  portal only, and a card that is not certified needs neither column;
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

For new cards, pass `--require-act-body` to reject any `verificado-zoom` card
without an explicit `source_kind=act-body`. An absent column, empty cell, or
whitespace-only value is missing. The card still needs `zoom`, and table or
margin readings remain insufficient. The option does not change card states:
`dudoso` and `por-confirmar-acta` can still be checked and any stated parents
remain read-only. Omit the flag to retain the default behavior for older cards.

A secondary date must use the card's ISO date syntax. Keep an ambiguous `idem` in
notes until the referent is read. Different dates or names produce `CONFLICT`, also
without a dump, with exit 1. Both readings remain unchanged. A partial date versus
an exact date is flagged conservatively for review, not automatically corrected.
Name comparison ignores case and accents, not spelling differences. This checker
reports conflicts; it does not authenticate a document or apply a correction.

## Checking a whole marriage sheet: gwt-sheet

`gwt-sheet check SHEET [--json]` reads a marriage transcription sheet (CSV or TSV) with columns `imagen`, `acta`, `fecha`, `novio`, `padres_novio`, `novia`, `padres_novia`, `difunto`, `dispensa`, `notas`, `confianza`. It needs `imagen`, `novio`, `novia` and `fecha` in every row and reports, by row number (the header is row 1): `missing`, `year` (no year from 1500 to 2099), `confianza` (not alta, media or baja), `repeat-act` (same image and act number), `repeat-pair` (same groom, bride and year) and `act-order` (an act number lower than the one before it on a later image). A repeated pair can be a real homonym couple: it says "look", not "duplicate". Exit 0 clean, 1 findings, 2 unreadable file. It never touches a tree or the network; use `gwt-acts check --dump` to look the people up in a tree dump.

## One question to the tree: gwt-who

`gwt-acts who --dump DUMP --given "Isabel" --surname Zamora --year 1850 [--place P] [--father "Hugo Zamora"] [--mother "Ines Gadro"] [--grandparents "Mateo Zamora; Clara Nieto"] [--json]` (also installed as `gwt-who`) asks the question a search agent has after reading an act: is this person already in the tree, is it a namesake, and do the parents and grandparents fit? It reads a `gwt-check dump` file (JSON, gzipped or not), writes nothing and never uses the network.

The first lines give the date of the dump and the verdict of the best-scored candidate. When another candidate is `YA CONSTA`, the header says so (`HOMONIMO (hay otro candidato YA CONSTA: I16)`), so a reader of the header alone never concludes that the person is new. In `--json` the `verdict` field stays one clean word and `also_ya_consta` lists those IDs. A declared parent matches when the first word of the name is any of the given names in the tree (Maria or Jose left out, or in another order) and a surname agrees. If the dump is more than 24 hours old it warns you to ask for a new one, because people added since do not appear.

| Verdict | Meaning |
| --- | --- |
| `YA CONSTA` | full given name and exact year agree and no declared parent contradicts the tree |
| `POSIBLE DUPLICADO` | the name agrees but the full name, the exact year or the parents are missing |
| `HOMONIMO` | the same name, but a declared parent differs from the tree's, or the years are more than 3 apart |
| `NUEVO` | nobody agrees on the name (exit 1) |

Each candidate is followed by its parents, partner, children and grandparents with their years. Each declared grandparent is marked as matching or not matching a grandparent of the candidate. Each declared parent is looked up in the tree with his or her own parents, and every family of the tree with those parents is listed with its children, so the same child under another year shows up.

A surname also matches by sound and by common spelling variants (Corbelan, Corvelan and Corbela; Jara and Xara; Vidal and Bidal). A match that rests only on a variant scores one point less and says `variante`. The check is loose on purpose: it says "look", not "same person". Possibly living people are never described, only `ID (posiblemente vivo)`. The living check is the one of `gwt-consulta` and `gwt-siblings` (events, privacy flag, birth year); it is not verified against any record, so a candidate shown only as an ID can still carry the verdict `YA CONSTA`. A dump with no readable `dumped_at` (or `taken`) prints `sello ilegible` and a warning instead of a date, and a dump without events is refused with exit 2. Exit 0 when a candidate is found, 1 for `NUEVO`, 2 when the dump cannot be read.

## Choose the next field to check when candidates share a name

`gwt-who discriminant JSON` accepts a separate, local shortlist of rival candidates and the possible checks a reader already located. It does not call ordinary `gwt-who` matching, load a tree, grade a person's identity, or modify any date or relationship.

```json
{
  "schema_version": 1,
  "candidates": [
    {"candidate_id":"DEMO-A","facts":{"father-occupation":{"value_id":"O-A","verified":true}}},
    {"candidate_id":"DEMO-B","facts":{"father-occupation":{"value_id":"O-B","verified":true}}}
  ],
  "known_fields": [],
  "checks": [{"field":"father-occupation","source_key":"ACT-P","images":1,"locator_verified":true,"comparable":true}]
}
```

Enter only opaque keys, not names, URLs or the quoted words of an act. Give equivalent readings the same value key. A verified check means the locator is known and its field is comparable across the candidates and the target: the same role, and a relevant period (especially for an occupation that could change). The command does not prove either attestation. A field needs a verified, distinct value for **every** candidate and must still be unchecked for the target. Supported fields are `father`, `mother`, `spouse`, `father-occupation`, `mother-occupation`, `father-origin`, `mother-origin` and `birth-place`.

The result lists the least image work among those single-field checks, keeping ties. It lists only the field, check key and image count, never the candidate IDs or evidence values. In the example, the next check is the father's occupation on `ACT-P`. This does not prove that any candidate is the target. If every choice is unverified, shared or missing for at least one candidate, the status is `no-single-verified-check`. Exit 0 with JSON for a valid manifest; exit 2 with no JSON for invalid input.

## Compare two fragments of an act split across views

`gwt-acts continuation JSON` prepares a reading packet from two already checked fragments. It does not fetch or combine images, join transcriptions, write a new citation, or confirm that this is one act. Enter opaque local keys, not URLs or text from either fragment. Attest continuity only after visually checking both image edges and finding a discriminating continuity cue, not because the views happen to be adjacent.

```json
{
  "schema_version":1, "layout":"spread", "continuity_verified":true,
  "tail":{"book":"B-DEMO","edition":"E-DEMO","section":"S-DEMO","image":111,"side":"right",
          "edge":"tail-open","evidence":"EV-DEMO","source_key":"FRAG-A","original_image":true},
  "head":{"book":"B-DEMO","edition":"E-DEMO","section":"S-DEMO","image":112,"side":"left",
          "edge":"head-continuation","evidence":"EV-DEMO","source_key":"FRAG-B","original_image":true}
}
```

For a known `spread`, the left side can continue on the right side of the same view, and the right side on the left side of the next view. For a checked `single`-page layout require the next view and `single` on both sides. `unknown` never yields a packet. A closed ending, new act, unseen view between fragments, different section or edition, duplicate fragment key, unreadable continuity cue or transcription-only input keeps the fragments separate. `evidence` names the checked shared cue; the CLI does not establish its truth.

A valid manifest returns `review-together` with two fragment references or `keep-separate` without them. Treat these as local review aids only. Exit 0 with JSON or 2 for invalid input, with no JSON.

## Locate a printed erratum and the notice it cites

`gwt-acts erratum JSON` checks the exact printed reference in an already read correction. Use this when a later issue says which earlier notice it corrects. The tool does not search a newspaper, apply the corrected fact or infer a person match from similar names or wording.

Supply `schema_version: 1`, the `notice` to check and a `corrections` list. The notice uses `periodical`, `series`, `edition`, `issue`, `publication_day` (`YYYY-MM-DD`), `page` (positive integer) and `notice` (opaque local notice key). Each correction has a `location` with that same schema, a `printed_reference` with the exact original location it really cites, and `reference_verified` and `correction_verified` booleans. Don't fill a missing printed discriminator by guessing. The current comparison requires the same periodical, series and edition, with a later publication day; if two issues have the same day, this tool cannot settle their order.

A single checked match gives `review-erratum` with the two locations. More than one gives `review-multiple`, without selecting the latest as true; no exact match gives `insufficient`. The JSON contains only locations, never the notice's prose or the proposed replacement fact. The command reads only the supplied file. Valid input returns JSON and exits 0; malformed input exits 2 with no JSON.

## Cuando la tinta y el catalogo no dicen lo mismo

Una hoja puede llevar escrita una signatura que no es la del catalogo: hoy mismo, en el AD41, las hojas 4 a 6 del
228/45 van rotuladas a tinta "228/46" y "228/48", y el 228/41 esta rotulado "228/42". La ficha guarda en `cote` la
signatura del catalogo, que es la que va en la cita, y admite una columna opcional `cote_ink` con lo que dice la
propia hoja. Cuando las dos discrepan, `gwt-acts check` lo avisa por stderr con el identificador de la ficha y los
dos valores, y la ficha sigue siendo valida: los codigos de salida no cambian y la tabla de salida tampoco. Si
`cote_ink` falta, viene vacia o solo difiere en mayusculas y espacios, no se dice nada.

## A floor for names and ages

`gwt-acts check CARDS.tsv --min-line-px N` rejects a `verificado-zoom` card whose `line_px` column (height in pixels of a line of text in the image it was read on) is missing or below `N`. A name or an age read at page resolution is not a reading. `$GWT_MIN_LINE_PX` sets `N` for every run; the flag wins. The toolkit ships no value of its own, so the floor is off until you set one, and `check` says on stderr when `verificado-zoom` cards record `line_px` that nothing checks.

## Opening date and body date

A card may carry `opening_date`: the date in the margin, heading or index. When it differs from `date_iso`, which is what the body of the act says, `gwt-acts` warns on stderr, comparing at the precision both share. The card is not rejected.
