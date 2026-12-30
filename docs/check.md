---
title: "Find errors and duplicates in a Gramps Web tree: gwt-check"
description: "Read a whole Gramps Web tree, or a saved dump, and report orphans, dangling links, likely duplicates, dates that clash and what a run changed."
---

# gwt-check

`gwt-check` reads a whole Gramps Web tree and reports what is broken in it: orphans, dangling links, wrong birth and death pointers, repeated references, likely duplicates, dates that contradict each other, and what a run changed compared with an earlier copy. It never writes to the tree.

It runs the [independent check](pipeline.md#the-independent-check) after an apply in one command. Before it, every round's checker wrote throwaway scripts, and no two rounds checked quite the same things.

## Install and run

```sh
pipx install gramps-web-toolkit    # Python 3.11+, see Getting started; `gwt check` = `gwt-check`
gwt-check selftest                 # proves every check can fail (no tree needed)
gwt-check check                    # reads the live tree, runs every check
gwt-check check dump.json.gz       # the same on a saved dump
gwt-check check tree.json.gz       # or on a gwt-apply snapshot, offline, in seconds
gwt-check dump dump.json.gz        # save the live tree (.gz compresses)
```

Without installing, run `check/gwt-check` from a clone.

Settings come from the environment, or from a `KEY=VALUE` file passed with `--config`, the same as [`gwt-apply`](apply.md): `GWT_URL`, `GWT_USERNAME`, `GWT_PASSWORD`, and `GWT_TREE`, the tree id the login must land in. Instead of a username and password, `GWT_TOKEN` takes a persistent Gramps Web access token of scope `sync`, which also works on servers that allow only single sign-on ([how to create and revoke one](getting-started.md#log-in-with-a-token-instead-of-a-password)); it is exchanged at `POST /api/token/sync/` and exchanged again when the short-lived login expires. A trailing `/api` on `GWT_URL` is dropped, and an address without `http://` or `https://` is a settings error. If `GWT_TREE` is set and the token's `tree` claim differs, it stops. One login serves the whole run, and the password or token never reaches the output. Every request carries the User-Agent `gramps-web-toolkit/<version> (gwt-check; +https://github.com/GeiserX/gramps-web-toolkit)`.

It exits `0` with no new findings and `1` with new findings. Findings of a check marked for information only, today `unconnected`, `parent-age`, `marriage-age`, `sibling-spacing`, `lifespan`, `death-age-mismatch`, `marriage-age-mismatch`, `dup-citation`, `dup-source-ark` and `date-false-precision`, are printed as `info` and never count as new. It exits `2` on bad input, which covers a file that is not a dump, missing settings, a failed login, and a live tree that never settles (below).

## Reading a tree that is being written to

A live read takes a while, and an apply may be writing to the tree meanwhile. Reading page by page, a write shifts the pages, so an object comes twice or not at all, and a person read before a note was attached to it makes that note look like an orphan. So `gwt-check` does not trust the pages. After paging through every type it compares the `change` stamp of every object with one list per type, a single request each, and reads again whatever moved, appeared or went away, plus the father, mother and children of every family that moved (writing a family edits their family lists, see [Check after a write](#check-after-a-write)). It repeats that until a pass finds nothing moved.

When writes never stop, a pass can still catch one halfway: a note made and not yet attached is an orphan for a moment. A pass reads the types one after another, so such a write can show in two passes in a row but not in three. While the tree keeps moving, a finding is confirmed when three passes in a row found it, and the read ends once the confirmed set stops changing. A finding only the last two passes found may be a write caught halfway or a real problem made late in the read, so it is reported too, marked `unconfirmed`; run the check again to tell which. A finding only one pass found is left out. Findings for information only, such as `unconnected`, are not part of this comparison: a group that comes and goes while someone writes never keeps the read going, and the report gives them as the last pass found them. The report says how many passes it took (`passes` in the JSON) and how many findings it left out (`in_flight`). If the findings are still changing after 10 passes, it exits `2`. The note a running `gwt-apply` holds the tree with is left out of every check.

On a copy of a real tree (about 10,000 people, 50,000 objects), a quiet tree gives the same 208 findings this way, with `--live`, and on a `gwt-apply` snapshot. While an apply wrote 1,200 ops on the same server, the old read stopped within seconds every time. The new one finished every time (six runs), in 1 to 5 minutes on the loaded server against 9 s on a quiet one, with exactly the 208 findings the tree had once the apply was done. For a check between apply blocks, check the snapshot instead: about 4 s, no server reads.

`--live` keeps the old read: one pass, and a type whose count changes during the read stops it with exit `2`.

A `gwt-apply` snapshot (`gwt-apply --save-snapshot`, or `--save-snapshot NEW --since OLD` right after an apply) is a tree too, for `TREE`, `--since` and `--baseline`. Checking one needs no server and takes seconds. A snapshot from before snapshots kept repositories is refused: take a new one.

## A part of the tree (`dump --only`, `--since`)

```sh
gwt-check dump part.json.gz --only I0001,I0002            # or --only @ids.txt
gwt-check dump part.json.gz --since 2026-03-01
gwt-check dump part.json.gz --input full.json.gz --only I0001   # cut from a dump on disk, no server
```

`--only` takes Gramps IDs and keeps them, the families of those people, the members of those families and everything any of them cites or points at (events, places, citations, sources, media, notes, tags). `--since` starts from the objects changed on or after the date, with the same context; with both, the two sets add up. Without `--input` the live tree is still read whole; only the file is small. The file says it is partial: `check` refuses it (as `TREE`, `--since`, `--from` or `--baseline`), because links that leave the part would read as broken, and so does `gwt-fan`. Other reports read it and see only that part.

## Check after a write

A writer that keeps a dump from before it writes does not need to read the whole tree again to check what it wrote:

```sh
gwt-check dump PRE.json.gz                                # before the write (or keep the last POST)
# ... the apply writes ...
gwt-check check --from PRE.json.gz --save-dump POST.json.gz
```

`--from` loads `PRE` instead of paging through every type, then makes it match the live tree the same way a live read puts its own pages right: one list of `change` stamps per type, a single request each, and a read of whatever moved, appeared or went away. On an unchanged tree that is one request per type, whatever the tree's size; a write adds one request per 100 changed objects of a type, and one for the members of the families it changed. A full read pages through every object, so it grows with the tree. `POST` is then the `PRE` of the next write.

Two kinds of write leave a stamp that says nothing moved, and `--from` reads them again anyway:

- A stamp counts whole seconds, so an object written again in the second the earlier read saw it keeps the stamp the file holds. Every dump `gwt-check` writes records `read_started`, the Unix time its read began, and `--from` reads again every object stamped at or after that moment minus 2 s. A file without it (written by an older `gwt-check`, or a `gwt-apply` snapshot) is taken to have started its read an hour before its `dumped_at` or `taken`, with a warning; one with neither is refused.
- Writing a family edits its members' family lists, and nothing proves their stamps move with it. So the father, mother and children of every family that moved or went away, before and after the write, are read again. A live read does the same on every pass.

Objects read again this way that come back unchanged do not count as moved, so they never add a pass. The one exception is a lock note left behind by a `gwt-apply` that died: `--from` leaves it out of the tree it starts from, so it reads that note again every time and takes one more round of stamp lists. The note is still in the tree, so that reread puts it in `POST`, and the next `--from` pays the same round until the note is removed.

`read_started` comes from the clock of the machine that ran the read and stamps from the server's clock, so keep both in step (NTP).

`--from` refuses a `.gramps` backup, a file of another tree than the one the login lands in, a `TREE` argument and `--live`, all with exit `2`. By default the findings `PRE` already had count as known, so the exit code reflects what the write added.

It trusts the stamps for everything else. A change that reaches the database without moving its object's stamp, outside the two cases above, stays invisible to it. Keep a periodic full read (`gwt-check check` with no `--from`) as the safety net, and start the chain again from its `--save-dump`.

### Optional biological Sosa comparison

`gwt-check check DUMP --root ID --birth-conservative [--since OLD]` is an
explicit alternative to the historical first-parent-family policy. It requires
complete saved JSON cuts and an exact unique root. A correctly linked Birth
parent remains eligible even if an adoptive or unknown family appears first.
A parent without the corresponding reciprocal link is not assigned a number.
With two different Birth candidates on one side, the other side can still be
followed. The report names the policy and includes the blocked Sosa numbers.
On a comparison, any number below a blocked side in either cut is not reported
lost, changed or newly assigned solely because it could not be compared. Counts
are assigned numbers and distinct people, not a claim that a relationship is
proved. The text report flags a partial comparison, even when no new finding
is detected; the existing exit code still counts actionable new findings. Without
the option, no policy or output changes.

## Options of `check`

| Option | What it does |
|---|---|
| `TREE` | A dump file or a `gwt-apply` snapshot. Without it, the live tree is read |
| `--since OLD` | An earlier dump, a `gwt-apply` snapshot, or a `.gramps` backup. Adds the diff, and objects new since `OLD` become the scope |
| `--tag NAME` | Objects carrying this tag become the scope. `gwt-apply --tag` puts the tag only on the objects a run creates, so old objects the run changed are not in it: use `--since` to see those. With `--tag`, the diff counts only tagged objects as changed or new |
| `--root ID` | Gramps ID of the Ahnentafel root. With `--since`, a number that is lost or now holds another person is a finding |
| `--known FILE` | Findings to accept: an earlier `--json` report, or a list of `{"check", "key"}` |
| `--ignore-check NAME` | Leaves a whole check out of the exit code (repeatable). For a check that is noise in your tree, such as `private` after an import that marks every living person private on purpose. The report still counts the findings and prints `ignored NAME: N finding(s)`; a name that is not a check exits 2 |
| `--baseline OLD` | An earlier dump: the findings it already had count as known, so the exit code reflects only what is new since then. The same as running `check OLD --json` and passing that report to `--known`, in one command. The usual call is `--since OLD --baseline OLD`. It runs the checks twice, so a check takes about twice as long |
| `--json FILE` | The full report as JSON (`-` prints it instead of the text) |
| `--save-dump FILE` | Keeps the live dump, to use as `--since` or `--from` next time |
| `--from OLD` | A dump or `gwt-apply` snapshot of the same tree: start from it and read again only what changed since, instead of the whole tree ([below](#check-after-a-write)). Implies `--baseline OLD` unless `--baseline` or `--known` is given |
| `--limit N` | Findings printed per check (default 30); the JSON has all of them |
| `--pagesize`, `--workers` | Objects per request (default 1000) and requests in flight (default 4) |
| `--live` | The old strict read of the live tree, which stops when the tree changes during it |
| `--download` | Live tree only: also read each image's 256 px thumbnail for `media-tiny`, `media-uniform` and `media-dup-page` ([below](#media)). Needs Pillow; without it those three are skipped with a note. `gwt-check dump --download` saves the measures in the dump, so a later offline check of it reports them too |

**Scope.** `homonym-birth-gap` counts a pair only when at least one person is in scope. The structural and dated checks always run on the whole tree. The scoped duplicate checks (`homonym-couple`, `dup-couple-names`, `dup-person-birth`, `dup-person-relative`, `dup-person-fuzzy`, `dup-vital-event`, `dup-citation`, `dup-source-ark`, `dup-media`) report a group only when at least one member is in scope, so a run is not blamed for duplicates that were already there. `place-vs-description` reports only events in scope. Without `--since` or `--tag`, everything is in scope.

**Reasons.** Rows of a known file may carry a `reason`, and the report prints it (`known N0099: kept on purpose`). `gwt-check mark-known REPORT.json --check NAME --key KEY [--key KEY ...] --reason "..." --out known.json` adds findings of a report to a known file with the reason; it refuses a key the report does not have and a blank reason, and adding one twice changes nothing.

**Parent and child.** When one of a same-name pair is a parent of the other in the tree, a shared relative no longer makes them a duplicate (`dup-person-relative`, and the shared-relative branch of `dup-person-fuzzy`): a father and a son with one name share relatives by name across three generations. A shared birth date still does: `dup-person-birth` and "birth within 2 years" report the pair, because a person entered twice and then linked as their own child is a real duplicate.

**Births that cannot overlap.** A shared relative also proves nothing when the two birth dates cannot be one: `dup-person-relative` and the shared-relative branch of `dup-person-fuzzy` leave the pair out. Every Primary Birth event of a person is read as an interval of days, with the same slack the dated checks use (two years either side for `about` and estimated, one for calculated, an open end for `before` and `after`), and the pair is left out only when the two intervals are disjoint. So `before 1750` against 1800 is two people, and `about 1797` against 1800 is still a hint. A baptism alone never sets two people apart (adults were baptized too), and neither does a missing birth or one the date reader cannot read (another calendar, free text): those pairs keep the old rules. `dup-person-birth` does not use this: a birth or baptism in the same year still reports the pair, whatever the other dates say.

**Known findings.** Every finding has a `check` and a `key` built from Gramps IDs, for example `repeated-ref` / `F0012 citation_list C0034`. The key stays the same from run to run while the problem does. Pass the first run's report as `--known` and the exit code then reflects only new problems.

## Citations for events that have none (`cite-gaps`)

`gwt-check cite-gaps [DUMP] [--ops FILE] [--json] [--limit N]` reads a dump (or the live tree) and writes nothing to it. For each event with no citation and a full date (day, month, year), it looks in the page text and the notes of the citations of the event's person or family. A citation that writes the event's exact date, as `5/5/1860`, `1860-05-05`, `5 de mayo de 1860`, `5 mai 1860` or `1er mai 1860`, is proposed, with the words as written. A citation whose page says it is another kind of act or a marginal mention (see `cites`) is listed as held back. Events dated after 1926 are left alone (the living rule). Events with only a year are counted, never proposed. Month words are one table in `citegaps.py`.

```
gwt-check cite-gaps dump.json.gz                      # proposals, with a quote each
gwt-check cite-gaps dump.json.gz --ops cite.jsonl     # also a new file of gwt-apply attach_existing ops, ruling empty
```

`--ops` never replaces a file. The ops have an empty ruling, so `gwt-apply` refuses them until someone has read each record: the same date can be written in an act about someone else. The exit code is always 0.

## Places for events that have none (`fill-places`)

`gwt-check fill-places [DUMP]` reads a dump (or the live tree) and writes nothing to it. For each event with no place, it looks for a place named in the page text and the notes of the event's own citations, and prints the place with the passage that names it.

```sh
gwt-check fill-places dump.json.gz                    # proposals, with a quote each
gwt-check fill-places dump.json.gz --ops fill.jsonl   # the same as gwt-apply ops, for review
gwt-check fill-places dump.json.gz --json             # every proposal and every ambiguous event
```

- A candidate is a place that some event of the tree already uses, so a country or province that only encloses other places is never proposed on its own. Names of fewer than 4 letters are left out.
- Names are compared without case or accents, and only as whole words: `Villaejemplo` does not match inside `Villaejemplonuevo`.
- When the text names a place and also one that encloses it (`Villaejemplo, Provincia Imaginaria`), the enclosing one is dropped. One place left is a proposal. More than one, such as two towns with the same name, is listed as ambiguous with each place ID, and nothing is proposed.
- A place that only a flagged citation names (see `cites` below) is not proposed. It is listed under `held_back` in `--json` and counted in the text output. A place a clean citation of the same event also names is still proposed, from that citation's text.
- A citation can name where the record was made rather than where the event happened: a census town, the parish of a death record, a newspaper's city. Read each proposal against the record before you apply it.

`--ops FILE` writes one [`gwt-apply`](apply.md) `update_event` op per proposal, with `"ruling": ""`. `gwt-apply` refuses an op with no ruling, so the file applies only after someone has read each record, written the ruling and deleted the ops they reject. An `update_event` op replaces whatever place the event has when it is applied, so build the file from a fresh dump and apply it soon after; an event someone has placed in the meantime should have its op deleted. An existing file is never replaced.

The output quotes citations and notes, so it is as private as the tree.

## What the records say about parent links (`links`)

`gwt-check links [DUMP]` lists, for each child of each family, whether the text of the records names both parents. It reads the tree (a dump, or the live tree) and writes nothing. It never sets the exit code and never marks a link probable, proven or wrong.

```sh
gwt-check links dump.json.gz                      # counts per level, then the first rows
gwt-check links dump.json.gz --level flagged      # only the rows with a flag
gwt-check links dump.json.gz --json
```

For each link it looks at the link itself first: a citation on the child_ref (the link between the child and the family) puts the link at the top level, and a note on the child_ref that starts with `[probable]`, `[confirmed]` or `[wrong link]` (the marks `gwt-apply` writes) is shown as the row's `mark`. Then it reads the page text and the notes of the citations of the child's own birth or baptism (events where the child's role is Primary, so a sibling's baptism where the child stood godparent does not count), then of the child's other events, the child's own citations and the family's. Citations and notes marked private are not read. A parent counts as named when one sentence of that text holds the parent's first surname and either every given name, or one of the given names and a filiation word (`hijo`, `hija`, `padres`, `son of`, `filius`...), ignoring case and accents and words of fewer than 3 letters. Old spellings, Latin forms and abbreviations of a name are not matched, so a parent written differently in the record shows a level lower: the matching stays strict on purpose.

| Level | Meaning |
|---|---|
| the link itself is cited | the child_ref carries a citation |
| birth record names both | the citations of the child's birth or baptism name both parents |
| other record names both | both are named, but not both in the birth record |
| a record names one | only one parent is named anywhere |
| cited, names neither | the birth or baptism has a citation that names neither parent |
| no record names a parent | no citation text names a parent |

These are words in text. A record can name two people as parents of someone else, mention them in passing or deny the link, and a link proved by a document that is in no citation (an identity card, a family book) shows as the lowest level. Rows carry a flag to read first when:

- the link is marked `[probable]` or `[wrong link]`;
- the tree marks the relation as anything but by birth (adopted, foster, stepchild); empty and `Unknown` count as by birth, as in the other checks;
- the child has more than one parental family (each is its own row);
- a parent's name has no word of 3 or more letters, so it can never match.

The output holds IDs, levels and flags only, no record text.

## Filiación registrada frente a una nota de descarte

```bash
gwt-check parent-note-conflicts dump.json.gz [--json]
```

Solo lee un volcado JSON local con notas. Se fija en vínculos que tienen al menos
un lado marcado literalmente `Birth`. `Unknown`, vacío y las relaciones no biológicas
no cuentan como `Birth`. No cambia los niveles de `links`, no contacta con Gramps y
no propone operaciones para corregir el árbol.

- `descarte_explicito`: hay una marca `[wrong link]` al inicio de una nota del vínculo
  hijo–familia, o una nota independiente de esa familia cuyo texto completo sea `Filiación I9001
  con I9002: descartada.` o `La hipótesis I9002 y I9003 como padres de I9001 queda
  descartada.` (IDs sintéticos; no se acepta una cita dentro de otra nota). Los IDs deben
  ser inequívocos y pertenecer al mismo hijo y a sus progenitores en esa familia.
  Una marca del vínculo no atribuye el descarte a un lado determinado. Si también
  hay `[confirmed]` en el vínculo, se muestran ambas marcas sin elegir una.
- `con_cita_directa_visible`: no se detectó un descarte explícito y hay una cita visible
  enlazada al vínculo. Es una referencia, no prueba de filiación.
- `sin_cita_directa_visible`: no se detectó un descarte explícito ni se encontró una
  cita visible enlazada al vínculo en este volcado. No descarta que haya documentos
  en eventos, en notas distintas, fuera del volcado o pendientes de lectura.

No toma una discusión, una pregunta, la palabra «descartada» aislada ni el descarte
sobre otro hijo como un fallo. No resuelve texto libre fuera de las formas anteriores.
Omite familias, personas, vínculos, notas y citas privados o con privacidad
indeterminada. Si un atributo de relación es privado o su privacidad no está determinada,
omite la fila entera, también del recuento. Omite además vínculos duplicados y familias
con progenitores registrados que no se pueden identificar sin ambigüedad.
Solo devuelve IDs, estados y lados, nunca nombres ni texto de notas o citas. Incluso así,
la salida de un volcado real no queda autorizada para compartir. El código de salida
es 0 tanto con discordancias como sin ellas; un volcado no apto da 2.

## One act beside the tree (`act`)

`gwt-check act ACT.json DUMP [--person GRAMPS_ID]` sets one transcribed act beside the tree and says, field by field, what agrees. It reads a dump (`gwt-check dump`, or `check --save-dump`) and writes nothing; one act is not worth a whole live read, and one dump serves every act you check that day. It never sets the exit code: a disagreement is something to read, not a failure.

`ACT.json` is written by whoever read the act. Nothing here reads images.

```json
{"kind": "birth", "date": "1900-03-01", "place": "Villaejemplo", "reference": "folio 1",
 "subject": {"given": "Lucia", "surname": "Ortega"},
 "father": {"given": "Mateo", "surname": "Ortega"}, "mother": {"given": "Clara", "surname": "Sanz"}}
```

`date` is the day of the event the act records. `registered` (optional, same shapes) is the day the act was written. It is used only to explain a differing tree date: when the tree's date is that day and not the event's, the report says so. `kind` is `birth`, `baptism`, `death`, `burial` or `marriage` (a marriage names a `spouse` instead of parents). `date` is `YYYY`, `YYYY-MM` or `YYYY-MM-DD`; `place`, `reference`, `father` and `mother` are optional. `place` is one place name, as the tree spells it (`Villaejemplo`, not `Villaejemplo, Provincia Imaginaria`).

```sh
gwt-check act act.json dump.json.gz --person I0001
gwt-check act act.json dump.json.gz --json
```

- `--person` names the tree person the act is about, and no name search is made; the report notes when the act's name does not fit that person. Without it, a person is a candidate when every word of the act's name is in the tree's primary name, ignoring case and accents. The act may give fewer names than the tree. For a marriage act, only namesakes who have a family with the named spouse are kept, unless none has one.
- Only the person's own events count (event refs with role Primary): a godparent's ref to a baptism is not the godparent's baptism.
- For each candidate's matching event, the report says whether the date is the same, compatible but not equal (a year against a day), different, or missing in the tree; whether the place is the same, encloses the tree's place (a province against a village) or differs; whether the parents have names that agree in at least one of the person's parental families (every family is read, and the report names which agree and which do not); and whether the page text or notes of a citation of the event contain the act's `reference` as whole words (`folio 1` does not match `folio 15`). Agreeing names are not proof that two people are the same or related, and a string found in a citation does not show the record was checked against the act.
- A subject who is not in the tree is reported as absent. Nothing proposes a person, a family or a link from one act.
- When the name fits two people, both are listed and neither is chosen. When no one fits but the tree has people whose names are shorter than the act's (the act says "Armand Francois", the tree "Armand"), they are listed with a note and none is taken as the subject.
- A person marked private is counted, so a private namesake still keeps the verdict at "several", but only their ID is shown. Private citations and notes are not searched for the reference.
- The text output lists 30 people (`--limit`); `--json` has all of them.
- The report quotes the tree, so it is as private as the tree.

## Media, transcription and file names for an act (`act-media`)

`gwt-check act-media DUMP --person GRAMPS_ID [--person ...] [--event GRAMPS_ID ...] [--json] [--limit N]` reports, for each own event (role Primary) of the persons you name, three separate answers. It reads a local dump or a `gwt-apply` snapshot only (never the live tree), writes nothing, renames nothing, and has no option that does. Gramps is the source of truth; an Excel workbook is an archived backup and is never read or overwritten here. It never sets the exit code for a gap; bad input (unknown person, an event that is not the person's own, a `.gramps` backup) exits `2`.

- **`media`**: every media reference found, with the exact object that holds it (type, Gramps ID, handle, field), the media's ID, handle, path, mime type and description, and a linkage level. Only `event` (the event itself) and `event-citation` (a citation of the event) are candidates for that event's act, and even then the report says "unverified": no image is read. `person`, `person-citation`, `event-source` and `person-source` are listed apart and never counted as the act's capture; a register's media does not show that this act is attached. Several different media at the candidate levels are reported as ambiguous and none is chosen. "None in this dump" means the dump has no reference, not that no capture exists.
- **`transcription`**: notes of type Transcript, or whose text says "transcripción literal", "transcription littérale" or "literal transcription", found at the same levels (also on the media found there). A Transcript note is reported as available but not checked for being literal; an untyped note that only claims it is "unverified"; an empty Transcript note does not count; a note only on the person, a person citation or a source is "indirect". The note text is never copied into the report, only its ID, handle and type.
- **`filename`**: a proposed stem `person_event_date_ref_vue`, for example `lucia-ortega-sanz_birth_1900-03-01_cote-4e123_vue12`. The cote is read from `cote ...` in the page, title, publication info or attributes of a citation of the event and its source, or from the call number of the source's repository; the ark from `ark:/NNNNN/id` in the same places; the view from `vue N`, `view N` or `image N` in the page. Each part lists where it was read. The ark is used only when no cote is written. A part that is missing, contradictory (two cotes, two views), or a date that is about, before, estimated, not Gregorian, or without a year, is `unknown`: it is never invented and a conflict is never resolved. Only letters, digits and dashes are kept, the parts are capped and joined with `_`, so the stem is valid on Windows, macOS and Linux. It carries no extension. No file is looked for, so a stem may collide with an existing file; renaming is not implemented, and no backed-up execution exists.

A private person, event, citation, source, media object or note is held back (its ID is listed under `held_back`, nothing else), and a handle the dump does not contain is listed as "not in the dump". The report quotes the tree, so it is as private as the tree.

```sh
gwt-check act-media dump.json.gz --person I0001
gwt-check act-media dump.json.gz --person I0001 --person I0002 --event E0001 --json
```

## Checking Republican conversions

`gwt-check republican` reads the notes, citation pages and event descriptions of a dump or the live tree, finds every "`14 germinal an 13 = 04/04/1805`" (day in digits, month name, year in digits or Roman numerals, then an equals sign and a Gregorian day), recomputes the day with the count Gramps uses (years 1 to 14) and lists the ones that differ. It never writes. It exits `1` when a conversion differs or is not a Republican day, `0` otherwise.

```sh
gwt-check republican dump.json.gz
gwt-check republican --json
```

A day off in a hand conversion is easy to make and then gets copied into an event date; this finds it before that. Dates written in words ("le dix germinal an neuf") are not read.

## Finding repositories

`gwt-check repos` reads a dump or the live tree and prints each repository with its source count. It never writes.

```sh
gwt-check repos dump.json.gz --name archives          # part of the name, compared like people's names
gwt-check repos --type Archive --unlinked             # live tree; adds the unlinked lists
gwt-check repos dump.json.gz --json                   # repositories with their sources, call numbers and media types
```

`--unlinked` adds the sources that list no repository and the repositories no source lists. Fix them with `link_repository` and `merge_repository` in [`gwt-apply`](apply.md).

`--suggest` goes one step further and, for each source with no repository, names the one repository its publication info starts with (compared like people's names). A source that names no repository, or more than one, is left out. `--ops FILE` also writes the proposals as `link_repository` ops with an empty ruling: `gwt-apply` refuses the file until someone has read each source and written the ruling, and an existing file is never replaced.


`--classify` stands alone and only reports. It sorts the sources with no repository by what their own title, author and publication info say: sources that name a repository the tree has (by its name as whole words or by its web host; a letter or a request to an archive can name it without being kept there, so read each one before linking), institutions named that are not a repository of the tree (grouped, so one new repository can serve many sources; the opening words are in one table, `INSTITUTION_WORDS` in `gwt_check/repos.py`), and sources that name no institution. An institution's name runs from its opening word to the first comma, colon, semicolon, bracket or dash, and a web address never counts as one. Nothing is written; link with `link_repository` in [`gwt-apply`](apply.md).

## Acts saved and attached to nobody

Every run prints two counters, whatever else it finds:

```
citations marked unattributed or pending: 35 saying nobody decided yet, 371 a candidate or an indication
unattributed acts: 104 citations attached to nobody, 21 naming a person who lacks the parents or spouse the act gives
```

They are counted, not findings, and they are printed in the normal output so nobody has to remember to ask. The
first line reads the writer's own markers on each citation's `page` and notes; the second counts the citations
nothing refers to and, of those, the ones whose note names a person of the tree with the kin the act gives, which
`orphan-citation-candidate` lists by ID. None of it links anything: read the act and decide.

[`gwt-apply`](apply.md) runs the same comparison on the tree as a list would leave it, and refuses to write a list that would leave one of these behind: the check is the same code, so nothing passes the write path and then shows up here.

A run with `--known` writes a baseline of the findings it accepted; after that only new ones come out as `FAIL`,
so a batch that adds a new orphan citation, note or media object fails instead of passing quietly.

## The checks

| Check | Fires on |
|---|---|
| `orphan-event` | An event that no person or family lists |
| `orphan-citation`, `orphan-note`, `orphan-media`, `orphan-repository` | A citation, note, media object or repository nothing refers to |
| `orphan-citation-candidate` | A citation nothing refers to whose own note gives a filiation (`hijo de`, `hija de`, …) or a couple (`viuda de`, `casado con`, …) and names a person of the tree who lacks exactly that: the act would fill the hole. A candidate to read, never a link: a name and a phrase are not proof of who the act belongs to |
| `citation-marked-unattributed` | A citation whose own `page` or note says it is unattributed, pending, a candidate or an indication (`no atribuid`, `sin atribuir`, `atribución pendiente`, `candidat`, `indicio`). It is flagged whether or not something already points at it: the marker is the writer's note to the next reader |
| `dangling-ref` | A handle that points at nothing, in any list or sub-reference: `child_ref`, `event_ref`, names, attributes, `media_ref`, `placeref`, `reporef`, tags, a citation's source, a family's father or mother |
| `place-not-place` | A `place` field that holds a handle of another type, or of nothing |
| `citation-no-source` | A citation with an empty source |
| `birth-death-pointer` | A birth or death pointer out of range, or pointing at an event that is not a `Primary` birth or death; or a `Primary` birth or death with the pointer at -1 |
| `repeated-ref` | The same reference twice in one list: a child in a family, a family in `family_list` or `parent_family_list`, a citation in a `citation_list` |
| `family-backlink` | A person and a family that disagree about who is in it |
| `empty-family` | A family with no father, mother or child |
| `dup-couple` | Two families with the same father and mother |
| `dup-couple-names` | Two families whose couples are different people with the same two names |
| `homonym-couple` | Two couples with the same groom's surname and bride's given name but a different groom, their dates no more than 25 years apart. Possible homonymous couples confused in a merge. Review only |
| `homonym-birth-gap` | For information only. Two people with the same normalized name whose possible Primary Birth dates are more than ten years apart; not a safe merge candidate |
| `dup-person-birth` | Two people with the same name and a birth or baptism in the same year (day and month must not contradict) |
| `dup-person-relative` | Two people with the same name and a parent, spouse or child of the same name, unless their birth years differ or their birth dates cannot overlap (below) |
| `dup-person-fuzzy` | Two people whose names differ only by an extra given name or surname (every word of the shorter given name is in the longer one, and the same for the surnames), born within 2 years of each other, or with a spouse or child of the same name, or a parent of the same name who is a different person. Siblings share their parents, so the same parent does not count. A pair is left out when each side is the birth child of a family with both a father and a mother, and the two fathers have different names and the two mothers have different names: those are namesakes, two people. Only the first family a person is a birth child of counts, and adoptive, step or foster parents never do. If a parent is missing in that family on either side, or one parent's name matches, the pair is still reported. The pairs left out are counted in the report (below) |
| `dup-vital-event` | One person (role `Primary`) or family (role `Family`) with two Birth, Death, Baptism, Burial or Marriage events |
| `living-media-sensitive` | Media of a person with no death or burial event of their own (role `Primary`) who was born within 100 years (a person over 100 with no death is presumed dead) (or has no dated birth), whose path, description or attributes hold an ID number or an ID or address word. Media already private (the person, the media or the reference) is skipped. It reads metadata only, never the image or its notes, and never prints the match. The patterns are Spanish-first: a DNI or NIE counts only with the right check letter, and the words are passport, home-address and ID-card terms in Spanish, English and French, plus `c/` before a street name. Another country adds its ID number to `ID_NUMBERS` and its words to `ID_WORDS` in `check/gwt_check/checks.py`. Accept a false positive with `--known` |
| `private` | Any object or sub-reference marked private |
| `dup-media` | Two media objects with the same file: the same checksum |
| `dup-repository` | Two repositories with the same name, compared like people's names (below) |
| `dup-media` | Two media objects with the same checksum: the same file entered twice, often under another name. A media object whose file was never read has no checksum and is left out. A page scanned twice is two different files and is not found |
| `dup-citation` | For information only. Two or more citations of one source with the same page text, ignoring case and repeated spaces (`folio 12v` and `folio 12` are different pages). Usually one record entered twice; merge them, or keep both with `--known` when they cite different entries on one page |
| `dup-source-ark` | For information only. Two or more sources that name the same archive ark, in the title, abbreviation, publication info, an attribute or a note, written `ark:/NAAN/id` or `ark NAAN/id` (the id is at least 8 letters or digits; case is ignored). Usually one register entered twice. Check before you create a source for an ark, and merge the copies with an act and a backup; sources made one per act can share a register on purpose, so it is not a failure |
| `date-modifier-note` | Contradictory explicit `before` / `after` bounds at the same boundary in an event date, an event note or a note of an attached citation. Modifier 1 is before; modifier 2 is after. Every conflicting origin and note ID is shown; neither event nor citation notes take precedence. Matching bounds stay quiet. No corrections or exact dates are proposed |
| `date-false-precision` | For information only. An event date with the modifier `about` and the quality `estimated` together (it hedges twice), or with the quality `estimated` and a day (an estimate that claims a day nobody read). Both come from a date copied from a table or computed from an age. Say it once: `about` for a round figure, or `estimated` for a guess, and drop the day. `calculated` is a different statement and is left alone. Reports only events in scope |
| `place-no-coords` | A place that an event uses, without latitude or longitude |
| `place-vs-description` | For information only. An event whose description names another place of the tree (whole words, accents and case ignored, names under 4 letters skipped) and does not name its own place or one enclosing it. Typical cause: an import that attached the wrong place to a described event. Naming both is fine. A name is not counted when it is a given name or surname of someone on the event (a person who points at it, or either spouse of a family that does), or when it follows words that say where someone is from or lives: «natural de», «vecino del lugar de», «residente en», «domicilié à», «de la commune de», or a clause that opens with «de» after a comma, semicolon, colon, bracket or quote mark («Juan, de Otropueblo»), never after a dot, which may end «parr.» or «Sra.». On a residence those words name the event's own place, so they count there. «Parroquia de Otropueblo», «en la parr. de Otropueblo», «en la casa de Otropueblo» and «murió en su domicilio de Otropueblo» still count. It still reports a place that is only part of the name of someone who is not on the event, such as a parent, grandparent, godparent or priest («hijo de Juan de Otropueblo», a grandmother «María Otropueblo»), a place after «nacido en» or «né à» (on a birth that is where it happened), an origin phrase with other words before the place («residente en San Pedro de Otropueblo»), and one broken by a comma («natural, y también su mujer, de Otropueblo»). It no longer reports a surname or given name of someone on the event that is also where the event happened, and one word of a compound surname is enough («de la Torre» hides a town «Torre»); nor, on a birth, a «natural de» that gives another birthplace for the subject. It reads the description only, never citations or notes. With `--since` or `--tag` it reports only events in scope (new since `OLD`, or carrying the tag), so an old event the run edited is not checked. A description is often a transcription that names relatives, godparents and where they came from, and many surnames are also town names, so most findings on a real tree are not wrong places |
| `surname-marker` | A surname containing `[`, such as `Vinol [?]` |
| `missing-object` | With `--since`: an object of the earlier tree that is gone |
| `ahnentafel-lost`, `ahnentafel-changed` | With `--since` and `--root`: a number that disappeared, or holds another person |
| `ahnentafel-truncated` | With `--root`: the pedigree passes 100,000 Ahnentafel positions (pedigree collapse, or someone made their own ancestor), so the walk stopped there. With `--since`, only the generations both trees walked in full are compared. It fails the run, in a `--since --root` run and a `--root` run alike; accept it with `--known` and the key `root <ID>` |
| `unconnected` | For information only, it never sets the exit code. A group of people joined to each other by families (as father, mother or child) with no family link to the main group. The main group is the `--root` person's, or without `--root` (or with a root in no family) the largest one, the one with the lowest Gramps ID on a tie. One finding per other group, keyed by its lowest Gramps ID in numeric order (`I9001` before `I10000`), with its size and first five IDs in the detail, so the key holds while the group grows. It finds a batch written with no link to the main family, such as a research branch waiting for a documentary bridge; it does not find a person written into the wrong tree and linked to one of its families, who joins the main group like anyone else. People in no family are left out. A link through an event role (a godparent, a witness) or an association does not count, so a couple tied to the tree only as godparents is its own group. [`component-evidence`](#evidence-two-unconnected-groups-share-component-evidence) lists the citations, notes and media such a group already shares with another. With `--since` or `--tag` it reports only the groups holding a person or a family in scope |
| `event-order` | A person's own dates in an order no reading allows: death before birth or baptism, baptism before birth, burial before death. Dates are compared as intervals (below) |
| `child-before-parent` | A child born before their father or mother |
| `child-after-parent-death` | A child born after the mother's death, or more than 300 days after the father's |
| `baptism-after-child` | A father or mother whose own Baptism is after the birth of a biological child. Review only: an adult baptism is possible |
| `shared-baptism-spouses` | Both spouses of a family with the same Baptism event, or the same exact day and place. Review only |
| `marriage-before-birth`, `marriage-after-death` | A Marriage event before a spouse's birth or after their death (or burial) |
| `own-ancestor` | A person who is their own ancestor through the families' father, mother and child links. Keyed by the IDs in the loop |
| `parent-age` | For information only. A mother under 14 or over 52, or a father under 14 or over 85, at a child's birth |
| `marriage-age` | For information only. A bride under 12 or a groom under 14 at the marriage: the canon-law minimum before 1917. A person of unknown sex is held to 12 |
| `sibling-spacing` | For information only. Two children of one mother born less than 240 days apart and more than a day apart (twins). Birth events with an exact day only: a baptism can be late |
| `note-marker-no-tag` | For information only. A note whose text says «hipótesis» or «homónimo» (any accent, whole word) but carries no tag whose name holds that word. Only where the tree has such a tag: a tree that does not use the convention is not blamed. A mention with «descartada», «refutada», «superada», «sustituida» or «desmentida» within three words after or before it is skipped, unless «no», «ni», «sin» or «nada» comes between them |
| `lifespan` | For information only. A life of more than 105 years, from birth or baptism to death or burial |
| `death-age-mismatch` | For information only. The age a death event states in its description, in an attribute that names the age (such as «Edad»), or in a note, does not fit the birth and death dates, with a year of tolerance for the loose way acts state ages. An age is read only beside a year word («años», «ans», «Jahre») or «aged»/«âgé», so a year or a page number never counts; a baby aged months or days reads as under a year |
| `marriage-age-mismatch` | For information only. An age a marriage event states (same reading as `death-age-mismatch`) fits neither spouse's birth dates, with a year of tolerance. Only when every spouse of the family has a birth or baptism date in the tree: an unmatched age may belong to a spouse whose dates are missing |
| `media-non-viewable` | A media object Gramps Web shows only as a grey icon: MIME `text/*`, `message/*` (a saved mail), JSON, XHTML, or a tar, gzip or zip archive. Without a stored MIME the file name decides. For text or mail: put its text in a Transcript note (`gwt-apply add_transcription`), then detach it. For JSON or an archive: unpack or convert it to an image or PDF, or detach it |
| `media-file-missing` | A media object whose file the server does not have (`GET /api/media/?filemissing=1`). Live tree, or a dump gwt-check saved |
| `media-tiny` | With `--download`. An image whose longer side is under 200 px |
| `media-uniform` | For information only, with `--download`. An image of which 98% or more of the pixels are within 12 grey levels of one tone: a blank page, a grey placeholder, a failed scan |
| `media-dup-page` | For information only, with `--download`. Two media objects with different files on one citation whose thumbnails are 20 bits or fewer apart out of 256 (a difference hash): maybe the same page uploaded twice, for example after a re-scan or a crop. Two different pages of one printed register or form can also come this close, so compare them before detaching one. The same file twice is `dup-media`. Keyed by the citation and both media IDs |

Names are compared lowercased, without accents, with b/v and i/y folded, a doubled s read as one and the particle "de" dropped. `dup-person-fuzzy` also drops "del", "la", "las", "los" and "y", and matches "Pedro Lasa" with "Pedro José Lasa Ibarra". For a pair to count, at least one side must be in scope, or belong to a family that is. That covers an old person the run gave a new spouse or new parents. A doubled s is read as one ("Lasa" matches "Lassa"); other spelling differences are still not matched, and "ll" and "rr" stay distinct. A run that allowed namesakes still needs its homonyms read one by one.

`homonym-birth-gap` uses the same normalized primary name (at least two words) and the shared date intervals, not the year printed in a date. It suppresses each incompatible pair's `dup-person-birth` and `dup-person-relative` hints even if a shared baptism or relative would otherwise match. It is a finding for review, never an automatic merge or proof of separate identities. Absence of this finding never means a merge is safe. Fuzzy-name and couple checks keep their existing rules.

Output is bounded to one informational row per normalized-name group. A two-person group retains its numeric Gramps ID pair key (for example `I9,I10`) and date labels. Groups of three or more use `name:<normalized name>` as the key, with the exact number of incompatible pairs having at least one person in scope, the whole group size, and a witness with both birth labels. The witness is the first qualifying pair in numeric Gramps ID order. This is explicitly a group summary, not a complete pair listing or a claim that every member is incompatible with every other member. The guard still checks every scoped pair; compatible or unknown members keep the existing duplicate-hint rules. Report finding totals count summary rows, not the pairs counted inside them.

Only Primary Birth events count, including the birth type names recognized by the shared date helper. Baptism alone does not establish a birth gap: adult baptisms exist. A year or month covers its whole interval; `about` and estimated dates widen by two years on each side and calculated dates by one, using the shared helper's 366-day slack. Before/after dates keep their open ends. A finding needs the closest possible dates to be more than ten years apart, using a strict civil-anniversary comparison from the earlier interval's latest endpoint to the later interval's earliest endpoint. Exactly ten civil years stays quiet, including 2000-01-01 to 2010-01-01 and 1996-01-01 to 2006-01-01; one more day fires. For February 29, March 1 is the conservative anniversary in a non-leap year: 2000-02-29 to 2010-03-01 stays quiet, and 2010-03-02 fires. Open or unknown endpoints are never converted to invented civil dates; an anniversary outside the supported civil calendar cannot prove a gap. Thus 1800 versus 1810 as years stays quiet, 1800 versus 1820 fires, about 1812 versus 1800 stays quiet, and before 1820 versus 1800 stays quiet. An open bound can still prove a gap, such as after 1820 versus 1800; it is never read as exactly 1820. Overlapping before 1720 and after 1700 intervals stay quiet.

All Primary Birth alternatives widen the possible interval; none is selected just because it makes a gap. If any such date is unknown or unreadable by the shared helper (including unsupported calendars, dual years and unparsed text), this check stays quiet. Those cases need manual review; this check does not change how older duplicate hints handle uncertain dates.

The report also gives, without failing: events without a place (in the whole tree and in scope), the `dup-person-fuzzy` pairs left out because their fathers and mothers differ by name (a count in the text report, the pair keys under `info` in `--json`, so a namesake entered with the wrong parents can still be read), sources without a repository (in a tree that has repositories: a source is linked only when its repository is certain, so some stay unlinked), the objects changed and new since `--since`, the last changed object (it should be the last item applied), and the Ahnentafel counts.

## Media

`media-non-viewable` needs only the tree. The others need what the server says about each file, which an offline dump from another tool does not carry:

```sh
gwt-check check                      # adds media-file-missing: one extra request for the whole tree
gwt-check check --download           # adds media-tiny, media-uniform and media-dup-page: one thumbnail per image
gwt-check dump tree.json --download  # saves all of it; gwt-check check tree.json reports the same findings offline
```

Only `check` and `dump` ask the server about files. A dump keeps the answers beside the objects, under `media_status`, so the objects stay as the server sent them and `gwt-apply --snapshot` or `--revert --pre` can write them back. If the list of missing files fails (a media store that errors or times out), the check goes on and prints `media files not checked: N`.

Gramps Web keeps a list answer in its cache until the tree changes, and a file deleted from the media folder changes nothing in the tree, so `gwt-check` words each request for missing files differently and the server never answers it from the cache. A dump without it, such as a gwt-apply snapshot, reports `media files not checked: N` and skips those kinds; take a new gwt-check dump to check them. `--download` asks for every image's and PDF's 256 px thumbnail (`GET /api/media/<handle>/thumbnail/256`), never the full file, with `--workers` requests in flight, and prints how many it measured. A thumbnail the server will not give (any 4xx but 401 and 429, such as 404 gone, 422 a file it cannot open, or 501 a PDF without poppler) or Pillow cannot read is left out and counted in the report as `media thumbnails not read: N`, never the end of the run. Gramps Web sends AVIF thumbnails, which need Pillow 11.3 or newer. Add Pillow to the tool's own Python: `pipx inject gramps-web-toolkit pillow` after a pipx install, or `pip install pillow` in the same environment as gwt-check; nothing else in gwt-check needs it.

Each finding says what to do: replace the file, detach it from what cites it, or for a text file move its text into a Transcript note. `media-uniform` and `media-dup-page` are for information only, since a blank back page or two takes of one page can be on purpose. `media-tiny` fails the run, since a small image is most often a failed upload; accept a deliberate crop, such as a signature cut from a register, with `mark-known`.

## Dated checks

The dated checks read every date as the interval it may stand for, and report two facts only when their intervals cannot overlap, so a vague date never produces a contradiction. A day is one day, a month or a year is the whole month or year, a range runs from its first day to its last, and "before" and "after" are open on one side. An "about" or estimated date gets 2 years of slack either side, and a calculated one (usually worked out from a stated age) 1 year. A text-only date is read only when it is a plain ISO date (`1878`, `1878-05`, `c. 1878`). A complete French Republican date is read as the day it falls on. Dates in another calendar (or a partial or ranged Republican date), with a new year other than 1 January, dual-dated (`1699/1700`), or "from" and "to" are not read; the report counts them (`dates not read`).

The detail of each finding names the event types, IDs and dates behind it, and ends in `(firm)` when every date is a plain day, month or year, or `(soft)` when one has slack. A person with no Birth event is taken as born up to a year before their baptism, an infant baptism: a mother who died in childbirth and a child baptised the next day is no contradiction. A death with no Death event is bounded by the burial. Parent rules apply to children whose relation to that parent is `Birth`, `Unknown` or blank, so an adopted or stepchild is left out.

Each key is built from Gramps IDs: the family, the parent and the child for the parent rules, the person and both events for `event-order`. Between write blocks, `gwt-check check --baseline <dump before the block>` fails only on the contradictions the block wrote: a child linked to a father who died years before, or to a mother of 9, is the usual mark of a namesake or a godparent linked as a parent. Two Birth or two Death events on one person are left to `dup-vital-event`, whatever their dates.

A year worked out from an age (a marriage index that gives the bride's age) should be written as `calc 1801` or `abt 1801`, never as a plain year: a plain year is read as firm, and one that falls after the person's dated baptism is an `event-order` finding.

## Self-test

`gwt-check selftest` builds an invented three-generation tree, checks that it comes out clean (the positive control), then plants each registered error, one at a time and then all together, and checks that each comes out as its finding. The homonym plant must emit `homonym-birth-gap`. One plant must stay quiet instead: two namesakes whose fathers and mothers have other names must not come out as `dup-person-fuzzy`, and must be listed among the pairs left out. Its counterparts must still fire: the same pair with same-named parents, with only the mother's name or only the father's name in common, and with other-named parents where one side is an adopted child. The test suite also silences each check in turn and requires the self-test to fail, so a check without a planted error cannot slip in.

## Speed

On a tree of 13,035 people, 3,874 families, 10,831 events, 9,120 citations, 5,589 media and 18,294 notes (about 60,000 objects), read over the internet from one Gramps Web server:

| Reading | Requests | Time |
|---|---|---|
| 100 per page, 4 in flight | 620 | 349 s |
| 2000 per page, 4 in flight | 38 | 126 s |
| 1000 per page, 4 in flight (default) | 69 | 109 s |
| 1000 per page, 8 in flight | 69 | 64 s |

The first page of every type goes out together, then every page still missing, `--workers` at a time. On a small tree (about 260 people, 2,000 notes, 10 types) that read took 20 s with the types in a row and 14 s with them together; the rest is the stamp pass that follows, one list per type, which still runs one type after another. `check --from` skips the paged read and runs only that stamp pass, so it is no faster.

Each request costs about 1.3 s before the first object, so small pages waste most of the time. The checks themselves take under a second, and reading a saved dump about one. Large pages are safe without `profile=all`. It was `profile=all` that answered 500 on a whole-tree listing.

A request that fails on the network (a timeout, a reset connection, an SSL read error) is tried again, the same as a 429 or a 5xx: up to 6 tries per request, waiting 5, 10, 20, 40 and then 60 s between them, or as long as a `Retry-After` header says. Only a page that fails all 6 stops the run, with exit code 2 and the last error. On a loaded server, where a 1000-object page can take minutes, read with `--pagesize 100 --workers 1`: smaller pages answer within the timeout, and nothing else competes with them.

## A `.gramps` backup as the earlier tree

`--since` reads a Gramps XML backup (`POST /api/exporters/gramps/file`) as well as a dump. From the backup it takes handles, IDs, change times and family links, which is all the diff and the Ahnentafel need. The checks themselves need a JSON dump, so a backup can only be the earlier tree.

## Citations that do not fit their event (`cites`)

`gwt-check cites [DUMP]` reads a dump (or the live tree) and writes nothing. It never sets the exit code. It lists each event whose citation's page (its title) says the citation is about another kind of act. Read the act before you act on a row.

```sh
gwt-check cites dump.json.gz          # one line per row
gwt-check cites dump.json.gz --json   # the same rows as JSON
```

| rule | fires when |
|---|---|
| `other-act` | the citation's page names a kind of act (birth, death, marriage) and none of them is the event's kind; a birth event cited by a marriage act holds that act's place and date |
| `marginal-mention` | a death or marriage is cited by a marginal mention in another act; the act's place and date are that act's |

- Only the page is read, never the citation's notes, so the rules work on any tree whatever its note style.
- The words that name a kind of act are in one table, `ACT_WORDS`, at the top of `gwt_check/cites.py`, and the words of a marginal mention in `MARGINAL` beside it. A language that is not in them is not read. A word matches as a whole word, singular or plural (`nacimiento`, `nacimientos`), never inside a longer word (`birthplace` is not a birth act).
- `fill-places` holds back every row `cites` lists: a place that only such a citation names is listed under `held_back`, not proposed.

## Evidence two unconnected groups share (`component-evidence`)

`gwt-check component-evidence DUMP [--root GRAMPS_ID]` lists the citations, notes and media that two family groups both hold. The groups are the ones the [`unconnected`](#the-checks) check reports: people joined by a family as father, mother or child, with the same main group. A row is a documentary bridge the tree already holds between groups it does not link, such as a research branch whose baptism cites the same register page as a main-family entry. It reads a dump and writes nothing. It never sets the exit code; it exits `2` only on bad input, such as a `--root` that names no person or a `.gramps` backup.

```sh
gwt-check component-evidence dump.json.gz --root I0001   # one line per set of groups, main group first
gwt-check component-evidence dump.json.gz --json         # every row, with each kind of evidence apart
```

```text
2 sets of family groups share a citation, note or media object (a report; nothing is changed)
  4 groups; main group I0001 has 120 people
  I0001 (120, main) + I0500 (4): C0012, N0031
  I0500 (4) + I0700 (2): O0003
```

Each group is named by its lowest Gramps ID and its size, as in `unconnected`. A citation, note or media object that the same groups hold is on the same row, so one bridge is one line. Rows that touch the main group come first. `--limit` sets how many rows print (default 30).

- A group holds what its people and families list, and what their own events list: events where the person's role is `Primary` or the family's role is `Family`. A godparent, a witness or an informant holds nothing of the act.
- The notes and media of a held citation count too. Sources, repositories and places do not: two acts from one register are not a bridge.
- People in no family are left out, as in `unconnected`. A person's own family list does not join a family that does not list them back (`family-backlink` reports that).
- Evidence on names, attributes, addresses and child references is not read.

A row is a lead to read, not proof that two groups are one family. Read the cited act before you link anyone. The output holds IDs only, no record text.

## Reading the citations and notes (`insight`)

`gwt-check insight [DUMP]` reads a dump (or the live tree) and writes nothing. It is a reading aid for a question the checks do not ask: given what is recorded, what do the citations and notes say, where do they seem to disagree, and where might the next search be worth making. It proves nothing and decides nothing. A reading that cannot be made safely is counted, not guessed. `--only` picks sections, `--json` prints the result, `--limit` caps the lines.

**Its output is as private as the tree.** It quotes the citations and notes themselves and names the people in them, and it does not anonymise anything: the lines can name living people (for example as witnesses or in a note), and no section holds living people back. Keep the output in the same private place as the dump and never publish it, paste it into an issue or a pull request, or use it as a test fixture.

| Section | What it reports |
|---|---|
| `citations` | How many citations state an act number, an image, a year and a link in their free text (and how many have a structured date of their own). Acts that several citations draw on. Possible mismatches to review: citations that say they are a birth, death or marriage act in the form `n°5/1851`, are not margin notes, and carry a year outside the event they back. An act of a child or a marriage can back a parent's event with its own year, so a line is a prompt to look, not an error. |
| `discrepancies` | Notes that carry a conflict word (discrepancy, differs, contradicts, `vs`, `≠`), with the object each sits on, the citations it names and a quote. It does not say whether a conflict is still open: that cannot be read safely from the words of a note, so read the quote. A file name that holds `vs` and a negated phrase such as «no lo contradice» are not counted. |
| `witnesses` | Names transcribed as witnesses or godparents in citations and their notes, and the names that appear in two or more citations. A recurring name may be a namesake and a witness is not a relative: it is a lead to check against the image. |

Place and date proposals live in [`fill-places`](#places-for-events-that-have-none-fill-places) and the search order in [`gwt-leads`](leads.md); `insight` no longer repeats them.

Nothing in the report goes into the tree without a document, through [`gwt-apply`](apply.md).

## Testing at scale

`python -m gwt_check.synth 20000 big.json.gz` writes a seeded, invented tree (families over several generations, events with citations, places, sources, repositories, notes). Run any `gwt-check` command on it to look at time and memory before a change reaches a large tree.

### Rule: every scale test also runs on the real tree

`python -m gwt_check.scale --people 20000 --real real-dump.json.gz` runs `check`, `repos`, `fill-places`, `links`, `cites` and `republican` on an invented tree and on the dump you give it, and prints seconds, peak memory, exit code and the last summary line of each, side by side. The real dump is only read; its path is not stored and nothing from it is written, so the output is counts and times. Use a dump taken with `gwt-check dump`, never the live tree. A change that is fast and correct on the invented tree and wrong or slow on the real one is not done. Child exit code 1 is findings; only 0 and 1 are accepted. Any other child exit code fails the scale run, including a negative return code when a signal terminates a command on POSIX. The remaining commands still run so their results are reported.

## What a guest still sees (`public`)

```bash
gwt-check dump owner.json.gz     # read with an owner login
gwt-check dump guest.json.gz     # the same tree, read with a guest login (the role that cannot see private records)
gwt-check public owner.json.gz guest.json.gz
```

`public` compares the two dumps and never touches the tree. It reports, by Gramps ID and kind and never by the text that leaked:

| Finding | Meaning |
| --- | --- |
| `private-visible` | an object the owner marked private is in the guest dump, or a guest object still carries a sub-object marked private (a name, an event or child reference, an attribute); the row names the path |
| `private-reference` | a visible object still holds the handle of a private one (a family listing a private child, say) |
| `private-name` | a private person's full name is written in a visible note, citation page, event description, media description or path, or source title, author or publication info; punctuation counts as a word break; a name a visible person also bears is not reported, and neither is a name of fewer than 8 characters or one word |
| `living-visible` | a visible person has no death or burial of their own and a birth or baptism of their own less than 100 years ago, read from the owner dump so a hidden burial still counts (the rule of `living-media-sensitive`, which also counts people with no dated birth; here they are left out) |

It exits 1 when there is a finding of the first three kinds: those mean the server shows a guest what the owner hid. `living-visible` is listed but does not set the exit code, because Gramps Web never hides a person for being alive: a guest sees a living person unless the owner marks the person, or their events, private. A guest dump with objects the owner dump lacks, one read from another tree, or an empty one is refused. Dump the owner and the guest one after the other: a tree edited between the two reads shows as differences that are not leaks.

Gramps Web API 3.25 replaced the privacy filter that guests go through with a new access layer, stricter in a few corner cases ([release notes](https://github.com/gramps-project/gramps-web-api/releases/tag/v3.25.0)). The first three kinds are the check that a given server, after an upgrade or a settings change, still hides what the owner marked private; `living-visible` is a list for the owner to review. It cannot see what a guest never gets from the API but could infer, and it does not run a search.



## Asking the server (`server`)

`gwt-check server` asks the Gramps Web server questions it can answer itself. Every subcommand only reads: nothing here changes the tree, and `undo-check` asks whether an undo would conflict but never undoes anything.

```bash
gwt-check server history --limit 5       # newest transactions: id, time, user, number of changes
gwt-check server undo-check 7517         # could this one be undone without a conflict? (asks only)
gwt-check server relation HANDLE1 HANDLE2 [--all]
gwt-check server search "word" --type note --limit 10   # type, Gramps ID and score, never the text
gwt-check server living dump.json.gz     # where the server and the toolkit disagree about who is alive
```

The server's answers are a second opinion, not a replacement for a toolkit rule. `living` lists Gramps IDs in `server_only` (the server says alive, `possibly_living` says no, even counting undated people as possibly alive) and `tool_only`. On a real tree the server called alive some people with a death event and no date; this toolkit's rule does not, so keep the toolkit's rule for privacy and use `living` to look at the differences. Who the server calls living is a server setting and can change: on 2026-12-04 this server moved to calling not living anyone who is the parent of someone with a death recorded or was born before 1900 (before that, some 1490 ancestors with no events of their own came out redacted). Read the `living` differences against the criterion the server has now, not against an older run. `living` exits 1 when `server_only` is not empty. On a big tree the server is asked once per person, which can outlast one run: `--answers FILE` keeps a JSON file (`{"date": "YYYY-MM-DD", "answers": {Gramps ID: true or false}}`) and asks only the people missing from it, writing it after every batch of 50 so a failed run keeps what it already asked; `--limit N` asks at most N new people per run; the report's `asked` and `pending` say how far the batch got. A person whose request failed is listed in `unknown` and asked again next run. The file has no expiry of its own: it keeps the day it was started, and a run on another day warns, because the server's criterion for who is living can change (it did on 2026-12-04), so delete the file and start over to compare against the criterion of today. A file that is not that object, or not readable, stops with exit 2. People never asked are not counted in that run's lists.

The server sends the whole transaction list oldest first and ignores `pagesize` and `sort` on that endpoint, so `history` sorts it itself.

## One person's events in order (`timeline`)

```bash
gwt-check timeline HANDLE [HANDLE ...] [--limit 200]
```

`timeline` asks the server for the events of one or more people (`/api/timelines/people/`) and prints a row for each: the person's Gramps ID, the event's Gramps ID, type, role and date, in the order the server gives them. It never prints a description, a place or a citation, and it never writes to the tree. An event with no date comes back with an empty date.


### Before/after note contradictions

`date-modifier-note` is a read-only finding that counts as new (exit 1) unless
accepted by the normal baseline/known/ignore options. For example, an event with
modifier 1 and year 1700 (`before 1700`) and an attached note `after1700` disagree;
modifier 2 with `before1700` also disagrees. A note that agrees stays quiet.
Contradictory event and citation notes are also reported when the event has no
readable date. The detail names all conflicting event, citation and note IDs,
without choosing one reading. A changed event, attached citation or attached note
puts the comparison in scope.

The parser intentionally accepts only a whole note consisting of `before` or
`after` and a Gregorian ISO boundary (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`), with
optional whitespace and a final period. It also accepts Spanish `antes de` /
`después de` and French `avant` / `après`, using the shared accent/case folding
and note-text helpers. The shared date reader validates boundaries. Dates must
have identical boundary precision and value; different boundaries are outside
this focused rule. Qualified, dual-dated, non-Gregorian or unsupported event
dates are skipped. This does not change the interval semantics of other checks.

Prose, quotations, uncertain statements and negation such as `not after1700`,
`possibly after1700` or `after1700?` are left for human reading. A note with
multiple statements is also skipped, rather than selecting its first date.
This conservative grammar misses narrative assertions by design. No exact date
is inferred and no tree writes, correction operations or proposals are made.

Birth/death pointer proposals are a separate follow-up; this check leaves them
unchanged. That follow-up needs these exact controls: `[Baptism, Birth, Death]`
with birth pointer 0 and death pointer 2 must propose birth index 1 with empty
`ruling` and preserve death index 2; two Primary Birth references must list both
actual indexes and propose neither; a non-Primary Birth must not be selected;
missing, out-of-range and already-correct pointers need separate controls; the
same controls must run for Death with the Birth pointer preserved. No first
candidate may be chosen on ambiguity.
Act-media also respects privacy on MediaRef and EventRef, and does not build a person filename component from a private primary name or surname. Private attributes and repository references do not feed filename reference proposals. Dual-year and non-January newyear dates remain unknown through the shared date reader. This command covers only a person's own Primary events, not family events.
The homonym rule registers through the existing hygiene hook; the inherited whole-tree checker is unchanged. Findings checks duplicate evidence with the same full-interval guard, without retaining a quadratic pair set.

## Same-person duplicate candidates

`same-person-event` is an information-only report for distinct event objects linked to
one person with the same stored type, complete date object, place handle and role.
Unknown dates or places are not identities. Date precision, calendar, before/after
modifiers and quality remain distinct. Birth is never compared with baptism; death
is never compared with burial. A repeated reference to one event is handled by the
existing `repeated-ref` check, not counted as two event objects.

`same-person-citation` reports distinct citations on the same person or one of that
person's event objects, with the same source handle, literal nonempty page and stored
date. It does not collapse citations attached to different events. The broader
`dup-citation` and `dup-vital-event` reports remain available.

These are review hints, not permission to merge or delete. Read descriptions, notes,
media, citation confidence, privacy flags and evidence before deciding. No survivor
is selected and no API write, merge, unlink or delete is performed. Any later cleanup
needs a verified checkpoint and its own reviewed change list. An anniversary screen
alone cannot establish that two underlying objects are duplicates.

## Vital pointer fallbacks

The read-only birth/death pointer check accepts primary Gramps fallback events when no primary exact Birth or Death event exists. Birth fallbacks are Baptism, Christening and Stillbirth; death fallbacks are Burial, Cremation, Cause Of Death, Probate and Stillbirth. These are display fallbacks, not proof of an exact birth/death date. A missing pointer is not required to point at a fallback. A pointer to a missing event, wrong role, unrelated type or invalid index remains a finding. If an exact primary vital event exists, it takes precedence over a fallback. Nothing rewrites events or converts a baptism into a birth.

The fallback types follow Gramps `EventType.is_birth_fallback` and `is_death_fallback`: https://github.com/gramps-project/gramps/blob/master/gramps/gen/lib/eventtype.py .

### Event description headings (review only)

`event-type-description` groups explicit Birth/Baptism/Marriage/Burial/Death headings by event, listing the referring people and families once. A stored Birth with a description beginning `Exampleville, Marriage ...` is a clue to review the cited original before touching type or vital pointers, not a correction proposal. A baptism never establishes a birth date, nor a burial a death date. Negated, uncertain, mixed-kind and incidental wording is left unclassified. This narrow English/French/Spanish heading check does not interpret notes or images, prove an error, or cover every wording. It is informational and does not change the exit status.

## Offline component review before cleanup

```sh
gwt-check component-review tree.json --root I1 > component-review.json
gwt-check component-review tree.json --root I1 --holds holds.json > held-review.json
```

This advisory command reads a full saved JSON dump only. It makes no network requests and
changes no tree objects. It exits 0 for a report, even when links need review, or 2 on bad
input. A `.gramps` file is refused because the toolkit's XML reader omits evidence and
associations. Output is private tree data: keep it outside public repositories and CI logs.

It includes singletons and joins family members using references from either the person or
the family. References present on only one side and dangling references are listed. The
root must be one unique Gramps person ID: there is no largest-component fallback. Structural
connection includes spouses and siblings but is not a verdict that a relationship is proven.

Associations, exact existing person IDs mentioned in notes, and notes, citations or media
shared across components are separate review leads. They do not add family edges or establish
identity. Evidence traversal includes each person, their directly adjacent families (using
either reference direction), and events attached to those people or families, then citations,
notes and media. It does not spread evidence recursively through relatives. People listed for
family evidence are associated members, not exclusive owners or proven relatives. The report
does not quote note text, media paths or treat content as instructions. References attached
to subobjects, unnamed relatives, plain-name mentions, omitted private material and documents
themselves still need review. Sharing only a source, place or repository
is excluded from case-specific evidence: a common register or town proves no kinship.

`safe_to_delete` is always empty. `unlinked_not_assessed` never means unrelated or disposable.
There are no operations, survivor choices, automatic merges or deletion approvals in the output.
The existing `unconnected` check is unchanged; it reports family components, not a complete
person classification.

To preserve reviewed doubts across a component, supply a reviewer-created manifest:

```json
{
  "format": "gwt-component-holds/1",
  "tree_sha256": "COPY_THE_TREE_SHA256_FROM_THE_FIRST_REPORT",
  "holds": [{"person": "I3", "evidence_refs": ["N1: unresolved identity comparison"]}]
}
```

The fingerprint covers canonical object contents, including private flags, not just counts or
modification times. A changed dump, missing/ambiguous person, empty reference, or wrong manifest
format is refused. The report expands each hold to the entire conservative family component;
a hold does not make the component connected to the root. The evidence references are reviewer
assertions, not authenticated or fetched proof. Creating a manifest grants no permission to
share, edit or delete anything. With no manifest, no existing reviews are assumed to be preserved.
Save and reconcile the manifest separately from tree data, and inspect the original references
before any separately authorized action.

### Audit separate branches with reviewed bridges

`gwt check component-review DUMP --root I1 --bridge-audit` lists every component,
including singletons, without turning shared references or names into evidence.
Thus a whole-tree inventory does not mean that all genealogical documents were
reviewed. The number reached by explicit reciprocal `Birth` links includes the
root and counts people, not repeated pedigree positions. Structural reachability
and that narrower ancestry count are distinct. Neither proves the documentary
quality of a link. The historical figure follows every explicit reciprocal
`Birth` link, even competing ones. A separate conservative count and the queue
stop only on a side with distinct competing `Birth` parents; one clear side is
still traversable if the other competes. An `Adopted` or `Unknown` family does
not itself disqualify a separate reciprocal `Birth` link. Repeated references to
the same parent do not multiply people. Competing sides are listed for review,
not treated as loss or fixed automatically. This counts people rather than pairs
of people and pedigree numbers. Unilateral links are not Birth routes.
Families with no link to any resolved person are separately listed as anomalies,
not invented person components; a family with a resolved unilateral link is
still represented and its unilateral reference is counted separately.

`--bridges REVIEWS.json` adds an optional private reviewer manifest, never a file
for public output. Use format `gwt-bridge-reviews/1`, the matching `tree_sha256`
and `root` from the report, and a `reviews` list. Each row has a unique `id`, an
`outside_person` and `inside_person` as unique Gramps IDs in the named components,
`finding` (`literal_relationship` or `bridge_to_verify`), a unique existing
`citation` ID, a `reviewer` label, `next_document` (specific local reference or
null), and `access` (`available`, `blocked`, `unknown`, `not_needed`). A literal
relationship is a reviewed assertion about the document, not a structural link.
An identified candidate bridge needs an actual next reference. Only `available`
review items without a hold on either endpoint component enter the queue, with
root-ancestry cases first. Held components keep their `review_hold` flag and their
review items are listed separately as `manual_hold_reviews`, even if the document
is available; availability does not clear a hold. A listed item still
requires the ordinary admission and deduplication checks; it is not an assignment.

Without a reviewed item a separate component remains `no_reviewed_proof`, never
"unrelated". All rows and reviewer states stay local/private. The CLI verifies the
references against the dump, not the reviewer or document contents, and never
writes to the tree, suggests a merge or changes an established branch. The
normal `component-review` output is unchanged unless `--bridge-audit` is given.

## Same-act person candidates

`same-act-person` reports distinct people whose compatible primary names are
supported by the same Primary individual act: exact event type, complete
unqualified Gregorian day, place handle, source handle and literal nonempty
citation page/image reference. Birth, baptism, death and burial are separate
types. Event-level citations are required: a citation only on a person does not
say which event it supports. Duplicate citation objects can match by their
source and literal page even when their handles differ. Missing or uncertain
fields, alternate source handles, page spelling and folio recto/verso remain
distinct. This deliberately misses some duplicates rather than guessing.

Given names must match after case/accent/space folding. Corresponding primary
surnames must match or differ by at most one insertion, deletion or substitution;
the one-edit allowance requires at least five characters in both surnames.
This is spelling compatibility, not a learned alias or proof that two people
are the same. Different known genders, parent/child pairs and partners in an
existing family are excluded. Family events, marriages and non-Primary roles
are excluded, so parents or witnesses named in one act are not treated as its
subject. Existing relationships may still be wrong; exclusions err toward
manual review. A copied or misattached act, twins, or a page containing several
acts can still produce a false candidate. Read the complete act and compare
parents, spouses, other records and private notes.

The report is information-only and cannot fail the check exit code. It chooses
no survivor, performs no merge and changes nothing. A triple entry yields three
review pairs; it is not a recommendation to merge all three. `--since`/`--tag`
scope requires at least one of the two people in scope. A changed event or
citation alone does not put the pair in scope; use a whole-tree check for that.
A double burial on one person remains the separate `same-person-event` report.

Repeated POSTs in separate research passes can create both duplicate people and
duplicate events. After an interrupted or uncertain POST, read current state
before retrying. Before **any** later merge, take and verify a restorable backup
and a checkpoint of both people, family links, events, citations, notes, media
and privacy; review the full record and a separate change list. Re-read the
survivor and references after cleanup. This report neither authorizes a merge
nor supplies or verifies the backup/checkpoint.

## Looking a person up

`gwt-check find` and `gwt-check show` answer "is this person in the tree, and who are they?" in one call, from a dump or the live tree. They never write.

```bash
gwt-check find gadro dump.json.gz           # every Gadro, with birth, death and parents
gwt-check find "maria dolores" dump.json.gz    # every word must be in the name; accents and case are folded
gwt-check find I1989 dump.json.gz              # a Gramps ID
gwt-check show I1989 dump.json.gz              # parents, spouses, children, events with place and citations, notes
gwt-check show I1989 dump.json.gz --json
gwt-check show I1989 dump.json.gz --cites      # each citation: id, source title and page
gwt-check show I1989 dump.json.gz --locators   # only the citation locators, no note or event text
```

`--cites` adds each citation with its id, source title and page. `--locators` prints only the locators: the public citation and source ids are kept even without a valid page, and the page appears only when it is one strict locator. The two are exclusive; both read, neither writes.

Names are compared as `gwt-check` compares them everywhere else (accents and case gone, b/v and i/y folded, «de» dropped), so "Zorvalo" also finds "Zorbalo" spelled with a v. `find` exits 1 when nobody matches and `show` exits 1 for an ID the tree does not have. A `.gramps` backup is refused: it keeps no event details.

## Ficha de documentos por persona y pareja

`gwt-check documentos VOLCADO [--directos ID] [--evidencia REVISION.json]` lee solo un volcado local de Gramps o una instantánea de `gwt-apply`. No acepta copias XML parciales, no consulta la red ni lee imágenes. `--directos` selecciona la persona raíz y sus ascendientes biológicos, y las familias parentales de ese recorrido (no incorpora relaciones adoptivas ni no marcadas). Una pareja con cónyuge privado no se muestra; el recorrido directo sí puede seguir al otro progenitor por su vínculo biológico visible; sin ese filtro examina todas las personas y familias aptas del archivo recibido; si contiene varios árboles o ramas no autorizadas, hay que separarlos antes de usar el comando. La ficha reduce los datos que devuelve cuando no puede determinar con suficiente confianza que una persona es histórica. El recorrido conserva los ascendientes históricos elegibles. Es una precaución, no una prueba de defunción ni una autorización para compartir el informe. Hay una fila por cada persona o familia incluida: nacimiento, bautismo, defunción y entierro son categorías distintas; el matrimonio pertenece a la pareja. Si consta más de un evento, no se elige uno en su lugar.

Un evento sin cita da `sin_cita`; sin evento visible da `sin_evento`, o `no_verificada` si una referencia no se pudo comprobar. Una cita o imagen adjunta nunca se toma como prueba por sí sola y queda `no_verificada`. Para distinguir `pista`, `indice` y `original_cotejado`, una persona revisora aporta un JSON privado con `dump_sha256` (huella del mismo archivo local) y `revisiones`, lista de objetos `evento`, `cita`, `nivel`. Cada cita debe pertenecer al evento y tener una fuente visible. Si hay varias citas elegibles revisadas, se muestra el nivel más alto de esas citas; no se declara que todas lo alcancen. Un ID dudoso o duplicado, una marca de privacidad que no sea exactamente `false` (si está presente), o una referencia ilegible no permite usar esa evidencia. `original_cotejado` solo se introduce tras inspeccionar el original; el comando no lo autentica, tampoco confirma filiación ni propone cambios. Las claves JSON repetidas invalidan el archivo, igual que los handles repetidos en los registros que usa la ficha. Un tipo de evento o rol ilegible se conserva como indeterminado, no como ausencia. Si el volcado cambió, coteja los pares y actualiza el fichero de revisión; no reutilices marcas por coincidencia de nombres o IDs.

La salida contiene IDs y estados, sin nombres, citas literales, URL o notas, pero sigue siendo privada. No se publica ni se pasa a búsquedas externas. Los estados describen el volcado y el cotejo aportados, no la inexistencia de un documento ni un mandato de buscar registros de personas vivas.

### Estadísticas privadas sin filas personales

`gwt-check documentos VOLCADO --estadisticas-privadas --volcado-autorizado [--directos ID] [--evidencia REVISION.json]` devuelve solo recuentos y denominadores en JSON. Ambas opciones son necesarias, con su nombre completo. Antes de ejecutarlo, comprueba quién está autorizado y prepara un volcado limitado a su árbol y ramas. La opción declara un control previo del operador; el comando no comprueba autorizaciones, no separa árboles ni excluye ramas ajenas por sí solo, y la salida lo dice (`alcance_declarado`, `autorizacion_verificada_por_comando: false`, `solo_uso_privado: true`). No uses un volcado mixto. Los recuentos siguen siendo privados, también los de grupos de una sola persona.

El recuento puede partir de una raíz privada con ID estándar `I` o `P` y tomar en cuenta registros marcados como privados sin mostrar sus IDs, nombres, referencias ni datos por fila. Las marcas malformadas no cuentan como permisos, y las referencias o IDs ambiguos no se usan. `--directos` limita el denominador a la raíz y los ascendientes alcanzables por los vínculos biológicos no ambiguos registrados en el volcado; ese recorrido no prueba la filiación. Un vínculo contradictorio, unidireccional o dudoso no se recorre y se contabiliza en `vinculos_indeterminados`, con el mismo resultado sin importar el orden de las filas. Un ciclo real de ascendencia se detecta por alcanzabilidad sobre el grafo de filiación validado, con el mismo resultado al invertir las filas: todos los enlaces que forman parte del ciclo quedan indeterminados y ninguna familia ni boda que dependa de ellos entra como inequívoca, mientras las ramas independientes válidas se conservan y nadie se cuenta dos veces. Un antepasado compartido por dos ramas, a igual o distinta profundidad, es válido y cuenta una sola vez. Las bodas de las parejas cuya filiación queda sin resolver no entran en el recuento de matrimonios de directos: se separan en `parejas_indeterminadas`, y tampoco aportan citas a la cobertura de bodas. El modo privado exige UTF-8 y aplica los límites de tamaño, profundidad y descompresión sobre el mismo texto que luego se analiza. Una raíz indicada pero vacía o inexistente detiene el comando con error, nunca amplía el alcance al volcado entero. Los errores del modo privado tienen un diagnóstico fijo que no repite valores, rutas ni trazas, y el volcado y el manifiesto tienen límites de tamaño, profundidad y descompresión. Los totales de entrada corresponden al volcado autorizado; no son el denominador de cada acta. Por tipo, cada persona o pareja cuenta una sola vez, con el estado mejor respaldado entre sus eventos elegibles, e indicamos cuántas tienen más de un evento del mismo tipo. Aparte, `evento_registrado`, `evento_con_cita_y_fuente_validas` y `referencia_indeterminada` distinguen un evento asentado, una cita con fuente válida y una referencia a evento ilegible o incompleta, aunque concurran en el mismo sujeto; `referencia_indeterminada` mide enlaces a eventos, no citas rotas, y puede solaparse con los otros contadores, por lo que no se suma como cobertura. Los recuentos de cobertura por tipo no se pueden sumar para obtener personas únicas: la misma persona aparece en varios tipos. Sin manifiesto válido sobre el archivo exacto, ninguna cita cuenta como original cotejado. No se infiere si alguien vive y no se modifican registros.

En el modo de estadísticas privadas se conservan los IDs nativos de evento `E` o `EV`, seguidos de al menos cuatro dígitos ASCII. El manifiesto usa el mismo ID exacto: no se renumera ni se considera que `E` y `EV` identifiquen el mismo evento. La ficha ordinaria conserva su validación de IDs.

Para un volcado JSON de estadísticas privadas, las listas `people`, `families`, `events`, `citations` y `sources` deben conservar los identificadores y las referencias necesarios. Incluye también `places`, `media`, `notes` y `repositories`: pueden ser listas vacías si se omiten sus datos del extracto. `tags` es opcional. Estas listas pueden ir directamente en el objeto raíz o dentro de `objects`. Para `--directos`, conserva `parent_family_list` y `family_list` tal como constan en las personas de origen; no reconstruyas la reciprocidad a partir de las familias. Si el archivo cambia, el manifiesto opcional debe corresponder al SHA-256 del nuevo archivo exacto.


## Ficha única para directos y colaterales { #ficha-directos-colaterales }

```bash
gwt-check ficha arbol-privado.json.gz --raiz I0001 --persona I0042 --persona I0043
```

Una sola salida JSON local, con la misma ficha para cada ID seleccionado. Cada perfil disponible reúne el nombre, los eventos registrados con fecha, lugar y referencias visibles, padres registrados y familias con sus integrantes y bodas visibles. Los documentos conservan el mismo desglose y estados de `documentos`, incluido el matrimonio por pareja; con `--evidencia REVISION.json` se puede incorporar el cotejo humano del mismo volcado, también para IDs de evento `EV`. Una cita adjunta no equivale a original cotejado. La fecha conserva el intervalo, la calidad indicada y el calendario que puede representar el lector común; ante un formato ilegible o no compatible se indica `indeterminada`, sin inventar un año ni convertirlo. `sin_evento` significa que no consta en el archivo revisado; no demuestra que el acta no exista.

La raíz es explícita y el parentesco (`directo`, `colateral`, `descendiente`, `raiz` o `indeterminado`) describe vínculos de nacimiento registrados, recíprocos y visibles, no prueba filiación. Los vínculos privados, contradictorios o marcados como hipótesis no deciden el resultado. Una raíz posiblemente viva puede situar la consulta sin mostrar su perfil. Para decidir si puede mostrar una ficha, una fecha vital oculta o ilegible no acredita antigüedad o defunción, y un evento compartido con otros registros no acredita la antigüedad, aunque sí puede vetar la ficha si revela una fecha reciente o una contradicción. Los perfiles privados, posiblemente vivos o no localizados aparecen indistintamente como `no_disponible`; los nombres y apellidos con marca propia privada o ilegible se omiten incluso si el perfil se puede mostrar. No se imprimen notas, imágenes ni páginas que sean texto libre en vez de un localizador. Una búsqueda sin vínculo verificable no descarta el parentesco. Usa solo un volcado local autorizado y limitado al árbol pertinente: la salida sigue siendo privada aunque se hayan filtrado datos y no está autorizada para publicarse o compartirse por sí sola.

Admite de una a 100 opciones `--persona`; conserva el orden y no repite IDs. Sin red, sin modificar archivos ni el árbol. Exit 0 si entrega alguna ficha, 1 si ninguna está disponible, 2 si la selección, la raíz, el volcado o el manifiesto no son válidos (sin JSON parcial).

### Criba privada de un lote completo

`gwt-check ficha VOLCADO --raiz ID --auditoria LOTE.json [--evidencia REVISION.json]` usa la misma ficha en una pasada. `LOTE.json` contiene `dump_sha256`, `raiz`, `personas` (IDs exactos, de uno a 10.000 sin duplicados), `casos` y `lecturas` (listas vacías si aún no se han revisado las preguntas y sus localizadores). No añade personas al padrón. Las fichas no disponibles aparecen sin motivar el bloqueo ni se cuentan como revisadas. Los estados de una ficha no son excluyentes; sigue habiendo una fila por cada evento y las bodas se cuentan por familia una vez, preservando las fichas asociadas. Tener un original en una casilla no resuelve las demás.

Los casos admitidos por quien revisa reutilizan los campos de `next_documents.Case`, `Route`, `Act` y `Receipt`. No se infieren parentescos, localizadores, acceso o equivalencias: en particular, dos caras de la misma partida solo comparten identidad si se han conciliado antes, y otra partida de la misma fuente no se fusiona. Se da prioridad a las preguntas admitidas que pueden comprobar un progenitor de la línea directa; las demás se conservan. La cola agrupa los casos por asiento exacto y remite al ordinal de opción de la pregunta en el manifiesto; no vuelca el localizador. Una lectura ya registrada del mismo asiento se manda a conciliación, sin atribuir el resultado a otra ficha. En `--auditoria`, `cola_no_operativa: true` y `cola_estado: criba_no_cotejada` distinguen las sugerencias de criba de la cola cotejada: no se usan para emprender búsquedas. Si preguntas admitidas y con privacidad cotejada atribuyen accesos distintos al mismo asiento exacto (`open_verified`, `blocked` o `unknown`), el asiento queda retenido en ambas salidas. No se distingue un ámbito de acceso por el rol de la pregunta ni por su orden: el esquema no aporta esa distinción. Una partida distinta del mismo folio no queda retenida por ese motivo. El informe no sustituye el control de reservas antes de abrir un original.

Opcionalmente `evidencias_por_conciliar` contiene filas `clave`, `personas` (IDs del padrón, o una lista vacía si aún no se pueden atribuir) y `motivo` (`posterior_al_volcado`, `manifiesto_de_otro_volcado` o `sin_enlace_verificado`). Con `acta` opcional se retiene la lectura de ese asiento; si no hay `acta` pero se conocen las fichas, se retienen sus preguntas hasta conciliar esas evidencias. En la cola cotejada también se retiene el asiento exacto de la opción seleccionada si la pregunta está admitida, la ficha está disponible y el ámbito directo y la privacidad están cotejados. Una opción no seleccionada u otro asiento del mismo folio no hereda esa retención. Un puente que no satisface el criterio de la propia pregunta tampoco transmite la retención a otra ficha. Son incidencias separadas: no cambian una casilla ni se cuentan como originales. `--evidencia` solo acepta un manifiesto ligado a los bytes exactos del mismo volcado. Si no está listo, omítelo e identifica los cotejos pendientes en el lote. Ningún `sin_evento` prueba la ausencia de un acta, y ninguna casilla sin cotejar es por sí sola una orden de búsqueda.

#### Recuentos del padrón y cola cotejada: salidas distintas

- `gwt-check ficha VOLCADO --raiz ID --auditoria LOTE.json --auditoria-agregada --volcado-autorizado` devuelve solo recuentos por tipo. Las marcas privadas válidas no excluyen del recuento interno; no se devuelve ninguna ficha, persona ni referencia. Las personas no resueltas quedan aparte; se cuentan matrimonios solo de las parejas con ambos miembros en el padrón y reciprocidad. `original_cotejado` requiere `--evidencia` ligado al archivo exacto; conciliar otro corte es trabajo separado. Si aún no hay pase de preguntas, `cola.estado=no_cotejada` no significa que no haya pendientes.
- `gwt-check ficha VOLCADO --raiz ID --auditoria LOTE.json --cola-cotejada --volcado-autorizado --corte-utc AAAA-MM-DDThh:mm:ssZ` devuelve solo claves opacas y ordinales de opciones; no cambia la visibilidad de fichas ni reconstruye el parentesco de quienes quedan fuera de la vista. El manifiesto añade `pase_doble: {corte_utc, casos}`; cada pase incluye `caso` (`Q` seguido de dígitos, sin IDs genealógicos), `coordinacion: vigente_admitida`, `custodia: cotejada`, `ambito` (`directo_cotejado`, `vinculo_por_probar` o `colateral`), `opcion` (ordinal desde 1) y `reserva` (`libre_cotejada`, `reservada` o `indeterminada`). Se coteja el corte exacto, no se autentica a los revisores ni se comprueba la vigencia contra fuentes vivas. Preparar el manifiesto tras comprobar ambas decisiones y revalidar la reserva antes de abrir. Las preguntas de una ficha no disponible se retienen; las de filiación directa se ordenan primero, preservando cada pregunta y agrupando solo el asiento exacto. No crear una búsqueda a partir de una nota ni de una casilla vacía.

`desfases_cobertura` registra orígenes históricos no comparables como pares `manifiesto_sha256` y `volcado_historico_sha256`, sin convertirlos en cotejos. Si existe tal historial, Custodia añade a cada caso `historial_sin_solape` con las huellas exactas cuya ausencia de solape ya comprobó para ese asiento. Si falta algún cotejo, ese caso queda retenido. `preguntas_con_historial_pendiente` cuenta cada pregunta con doble pase que tenga algún desfase sin cotejar, aunque una reserva figure como su motivo principal. El estado `pendiente_cotejo_historial` no impide incluir otras preguntas con todo su historial cotejado, salvo un bloqueo global. Una incidencia real sin asiento ni persona en `evidencias_por_conciliar` retiene tanto la cola cotejada como la lista de criba (`cola_estado: bloqueada_por_incertidumbre_global`), aunque el historial esté cotejado; la cobertura agregada no cambia. No mover una incertidumbre a `desfases_cobertura` solo para reactivar la cola.

`--volcado-autorizado` declara que el operador ya verificó alcance; no concede permisos y exige uso local. Los recuentos de grupos pequeños siguen siendo privados. Usar `casos: [], lecturas: []` sin `pase_doble` para medir cobertura mientras se prepara, por separado, la lista de preguntas vigentes.

### Conciliación experimental de avisos y recibos

`gwt_check.register_reconcile.reconcile` es una prueba local con entradas en memoria. No añade un comando ni un formato de registro. Recibe avisos del registro y recibos ya cotejados, no filas del buscador, notas o imágenes en bruto. El acta usa `next_documents.Act`: fuente, unidad, localizador, asiento y tipo. Custodia prepara las claves exactas del acta, del alcance de la pregunta y de la identidad atribuida en ese papel; el código no equipara alias, copias, ámbitos ni personas por su cuenta. Sin localizador exacto o alcance acreditado, el aviso queda en `target_review`. Otro asiento de la misma vista no se deduplica.

La coincidencia exige original cotejado, la misma acta y alcance, la identidad atribuida sin conflicto y los tres enlaces exactos: ficha, cita y medio. Un conflicto de identidad del mismo asiento y alcance prevalece sobre cualquier coincidencia. Un índice, pista, revisión parcial o negativo no sustituye esa comprobación. Los recibos retractados no cuentan. La comparación exige horas con zona y las convierte a UTC para distinguir una hora local repetida: un recibo posterior al corte consultado no prueba coincidencia en ese corte. Si el recibo exacto es posterior al corte de evidencia del aviso, marca `stale_notice`; si ya estaba en ese corte, `already_reconciled`. Un aviso sin acta coincidente queda visible; no se declara inexistente ni listo para asignar. Una variación de alcance, enlace o evidencia se devuelve para revisión, no como duplicado.

La salida privada contiene la clave del aviso, el motivo y, cuando procede, claves opacas de recibos. No exporta esos insumos ni cambia el registro, Gramps, las reservas o la cola. La marca de aviso obsoleto ayuda al cotejo, no archiva avisos ni autoriza aperturas. Esta prueba no autentica los recibos: el llamador revisa la proyección de entrada antes de comparar.

## Apellidos de ascendientes directos

`gwt-check apellidos-directos VOLCADO.json.gz --raiz I0001` genera un informe JSON local, de solo lectura. Requiere un corte JSON completo y una raíz exacta. Usa la Sosa Birth recíproca y única por lado: una adopción no ocupa lugar y, si compiten dos Birth en un lado, solo se retiene ese lado. El informe distingue posiciones Sosa (incluye raíz), personas con raíz y ascendientes sin raíz. Cada persona aparece una sola vez, con todas sus posiciones; los recuentos por generación y por rama no son aditivos si la persona participa en más de un grupo. Las ramas 4–7 son las de los abuelos; 2 y 3 identifican únicamente las posiciones de los padres. Un recorrido truncado no se presenta como completo.

Revisa solo los apellidos del nombre principal: vacío, marcador sin letras aprovechables (`N`, `[inconnu]`, `N. N.`, `***`), o apellido escrito con una duda explícita (`[?]`). No interpreta notas sobre otras personas, nombres alternativos ni árboles ajenos. Una ficha o un nombre que no pueden inspeccionarse por privacidad o identidad única se cuentan como omitidos, no como vacíos.

Cada caso propone una pieza de lectura: una cita ya asociada que vale la pena cotejar, un acto de ficha por buscar, o un tipo de acto sin localizador. Considera actos propios, matrimonio propio y actos de un hijo de la línea Birth confirmada por el recorrido; no inventa actas, no lee portales ni prueba apellidos. El informe trae IDs técnicos y posiciones, no nombres ni texto de notas. Solo se usa localmente con el operador autorizado: no es para compartir ni asigna búsquedas.

Para reconciliar también las fichas privadas **en la copia local autorizada**, el operador debe indicar **ambas** opciones: `gwt-check apellidos-directos VOLCADO.json.gz --raiz I0001 --estadisticas-privadas --volcado-autorizado`. El segundo indicador es una declaración del operador, no una verificación por el comando. No amplía acceso, no cambia marcas ni lee el servidor. Solo devuelve recuentos: totales y categorías por generación y rama, incluidos los casos privados con marcas válidas. No devuelve raíz, IDs, posiciones individuales, fichas, motivos, títulos, citas ni piezas documentales. Los recuentos pequeños también son privados: no se consideran aptos para reenviar. Sin esos indicadores sigue la vista visible; su `0` no significa que no existan casos si hubo omisiones.

La vista visible exige que cada posición listada tenga una ruta visible desde la raíz: cada persona, familia y referencia de hijo de esa ruta debe pasar su propio control. Una posición retenida no sigue por detrás de un vínculo privado o mal marcado. La ocultación tampoco elige un progenitor entre rivales Birth. Para la pieza documental, se excluye un acto que también esté asociado a una ficha, familia o referencia privada o no verificable, aunque otra de sus asociaciones parezca visible. Los denominadores estructurales siguen siendo agregados, no son una lista publicable.

Un vínculo recíproco visible requiere listas de familias válidas a ambos extremos; una clave de un objeto JSON, una cadena suelta o una lista con referencias mal formadas no lo acreditan. Un rol de evento ausente, mal formado o privado basta para retener el acto si se detecta esa asociación, incluso cuando otro vínculo al mismo acto sea visible.

Si el propio valor tipado de la relación Birth tiene privacidad privada o mal formada, se oculta ese lado, no el otro. Y un matrimonio no sirve como pieza familiar visible si no se verifican ambos contrayentes y sus referencias recíprocas de pareja en listas válidas.

## Compare a marriage with baptisms from index entries (`cruza-boda-bautismo`)

`gwt check cruza-boda-bautismo BATCH.json` takes marriage and baptism entries you already transcribed and says which baptism may belong to an adult who married. It opens no site, image or tree, and it writes nothing. The keys and states are in Spanish; the comparison works for records of any country. You prepare the batch by hand or with your own script:

```json
{"schema_version": 1,
 "objetivos": [{"id": "Q1", "adulto": "Zorvalo Almarzo", "conyuge": "Quirell Brineda", "rol": "novio",
                "nombres_bautismales_cotejados": ["Zorvalo"]}],
 "bodas": [{"id": "M1", "fecha": "1827-06-12",
            "asiento": {"archivo": "ARCH-1", "parroquia": "VILLAZUL", "libro": "LM-1", "folio": "059v", "asiento": "2"},
            "novio": {"nombre": "Zorvalo Almarzo", "origen": "VILLAZUL", "padre": "Tirso Almarzo", "madre": "Liria Quemada"},
            "novia": {"nombre": "Quirell Brineda", "origen": null, "padre": null, "madre": null}}],
 "bautismos": [{"id": "B1", "fecha": "1798",
                "asiento": {"archivo": "ARCH-1", "parroquia": "VILLAZUL", "libro": "LB-1", "folio": null, "asiento": null},
                "persona": {"nombre": "Zorvalo", "origen": "VILLAZUL", "padre": "Tirso", "madre": "Liria Quemada"}}]}
```

`resultados` in the output then holds one entry per target. Here the father has no surname in the baptism, so nothing is confirmed or ruled out:

```json
{"objetivo": "Q1", "estado": "sin_cruce_suficiente", "veredicto": "competir", "anclas": {"bodas": 1, "bautismos_candidatos": 0, "bautismos_que_compiten": 1, "fechas_derivadas": false, "depende_de_otra_acta": false}, "cruces_compatibles": 0, "bodas": [{"boda_indice": {"asiento": {"archivo": "ARCH-1", "parroquia": "VILLAZUL", "libro": "LM-1", "folio": "059v", "asiento": "2"}, "fichas": ["M1"]}, "bautismos": [{"asiento": {"archivo": "ARCH-1", "parroquia": "VILLAZUL", "libro": "LB-1", "folio": null, "asiento": null}, "fichas": ["B1"], "estado": "faltan_datos", "diferencias": [], "faltan": [], "dudosos": ["padre"], "coinciden": ["origen", "madre"], "veredicto": "competir", "anclas": {"coinciden": ["origen", "madre"], "diferencias": [], "faltan": [], "dudosos": ["padre"], "fechas_derivadas": false, "depende_de_otra_acta": false}}], "conyuge_coincide": true, "estado": "cruce_realizado", "diana_bautismo": {"origen_declarado": "VILLAZUL", "anterior_a": "1827-06-12", "requiere_localizar_fuente": true}, "anclas": {"coinciden": [], "diferencias": [], "faltan": [], "dudosos": [], "fechas_derivadas": false, "depende_de_otra_acta": false}}]}
```

**Verdict.** Besides `estado`, each target and each baptism carries `veredicto`, derived from the states and never replacing them: `candidato` (one baptism fits and nothing competes), `competir` (it fits but something holds it back: a missing or doubtful field, a rival, conflicting cards, or an act that depends on another) and `insuficiente` (it does not fit or there is nothing to compare). A marriage row has its own `veredicto` only when no baptism comparison was made. When `estado` is `cruce_realizado`, read the individual baptism verdicts and the target verdict. `anclas` is on every target, marriage row and baptism row: for a baptism or a marriage it lists the fields that agree, differ, are missing or doubtful, and whether a date was derived or an act depends on another; for the target it counts the marriages, the candidates and the competitors. No verdict confirms parentage; the original still decides.

**Input.** Every key must be there except `depende_de`; write `null` where the record says nothing.

| Key | Meaning |
| --- | --- |
| `objetivos` | the targets: `adulto` (the adult), `conyuge` (the spouse), `rol` (`novio` for the groom, `novia` for the bride) and `nombres_bautismales_cotejados`, other baptismal names you already checked, or an empty list. Another marriage of the same person is another target |
| `bodas` | marriage rows with `novio` and `novia` |
| `bautismos` | baptism rows with `persona` |
| `id` | your own ID for the row or target, never repeated in its list |
| `asiento` | where the act is: `archivo` (archive), `parroquia` (parish), `libro` (book), `folio` and `asiento` (entry number). The last three can be `null` |
| `fecha` | `YYYY`, `YYYY-MM`, `YYYY-MM-DD` or `null`. Two derived forms are also read: `AAAA/AAAA` for an act dated between two consecutive years, and `rep:AN`, `rep:AN:mes` or `rep:AN:mes:DD` for the French Republican calendar (years 1 to 14, months without accents, such as `rep:4:brumaire:12`; the calendar ended after 10 nivôse of year 14, 31 December 1805, and the Gregorian calendar returned on 1 January 1806 ([FranceArchives](https://francearchives.gouv.fr/pages_histoire/38811)), so a later day or month is refused and a part month is cut there). A derived date is widened to the days it may mean and shows in `anclas.fechas_derivadas`; it never passes for the date written on the act |
| `depende_de` | optional. The `id` of another row of the batch that this act refers to, such as a marginal note, a dispensation or an act copied from another. It can only hold a verdict back, never raise it. It cannot name its own act or its other cards, and an id that exists in both `bodas` and `bautismos` is refused as ambiguous |
| `nombre`, `padre`, `madre` | the person, the father and the mother, given name first |
| `origen` | your own key for the place of origin, a parish or a town |

- IDs, `origen` and the parts of `asiento` are keys: 1 to 80 ASCII letters, digits or `_.:-`, starting with a letter or digit, with no spaces (`188v`, not `188 v`). Do not use an image number as the folio.
- Rows with the same five parts of `asiento` are cards of one act. Two cards that disagree are reported as a conflict, and neither is chosen. A row with a part missing is never joined to another, so two such cards of one act count as two.
- Fill `origen` only from what the act says, never from the search filter, the title of the book or the parish of the ceremony. Use the same key in both records only when you know it is the same place, and the same kind of place in both. An index with no origin column can reach `faltan_datos` with `origen` in `faltan`, and no further.

**How names compare.** Case, spaces, punctuation and accents do not count, but `ñ` is not `n`. A name is doubtful (`dudosos`), neither equal nor different, when one text can be a shorter form of the other (`Tirso` and `Tirso Almarzo`), has an abbreviation (`M.`, `Mª`, `Fco.`, even when both texts have it), joins two words of the other (`Jeanpierre` and `Jean-Pierre`), has a `?`, square brackets or an ellipsis, or differs in each word by at most `ñ`/`n` or one letter in words of five or more. Any other difference is a difference, such as `Vela` and `Bela`, which have fewer than five letters. No equivalence is guessed: a doubtful name never makes a match, and it never rules a record out.

**How dates compare.** The baptism must come before the wedding. Without one of the dates, `fecha` is in `faltan`. A baptism less than 14 or more than 90 years before the wedding, whatever day a partial date means, gets `edad_inverosimil` in `diferencias`: it stays visible, for example for an adult baptism, but does not count.

| Target state | Meaning | Next step |
| --- | --- | --- |
| `candidato_pendiente_de_original` | one baptism agrees in name, origin, both parents and date, and no other row competes | read both originals |
| `ambiguo` | more than one agrees, or one agrees and another row cannot be ruled out | compare the listed rows |
| `sin_cruce_suficiente` | a marriage was found and no baptism agrees in everything | look at `faltan`, `dudosos` and `diferencias` |
| `falta_boda` | no marriage row for this adult | check `rol` and the spelling of `adulto` and `conyuge` |

| Marriage state | Meaning |
| --- | --- |
| `cruce_realizado` | compared with the baptisms listed |
| `bautismo_no_aportado` | no baptism in the batch may be this one; it does not say that none exists |
| `conyuge_incompatible`, `conyuge_dudoso`, `falta_conyuge` | the spouse is another name, a doubtful one, or missing |
| `nombre_contrayente_distinto`, `nombre_contrayente_no_transcrito` | the adult has a doubtful name, another name or none in this row, and nothing rules out the same marriage. Another name needs the same family and a spouse who may agree; no name needs the same family. Without a name, `campos_coinciden`, `campos_faltan` and `campos_dudosos` say how the other fields compare |
| `caras_de_boda_en_conflicto` | cards of this act disagree in `campos` |

| Baptism state | Meaning |
| --- | --- |
| `compatible_pendiente_de_original` | name, origin, both parents and date agree |
| `faltan_datos` | nothing contradicts it, but something is missing or doubtful |
| `discrepancia` | at least one field in `diferencias` contradicts it |
| `nombre_bautismal_dudoso`, `nombre_bautismal_no_transcrito` | same origin, both parents present with none contradicted, and the name is close to the adult's (or starts with the same given name) or is missing: it competes |
| `nombre_bautismal_distinto` | same origin and parents, another name: often a sibling, so it is listed and does not compete. Rows found only by their family are left out when they are not earlier than the wedding |
| `fichas_bautismales_en_conflicto` | cards of this act disagree in `campos` |

`diana_bautismo` is what to look for next: the origin the marriage states and `anterior_a`, the last day the wedding can have been. It does not say that the book exists or is open.

No state confirms a parent: read the original before you record one. The output has no names, but it has your IDs and locators, so keep it as private as the batch.

Rows saved by [Genae](read.md#genae) are not ready to use. They have no field for book, folio, entry number or origin, and a marriage row does not say which parent is the father. Find the act first, or leave those keys `null`.

Limits: 512 KiB, 50 targets, 20 checked names per target, 1,200 rows per list, and 300 marriages or 600 baptisms listed per target. A result speaks only for the rows in its batch, so when you split one, keep every possible row for a target together. Exits: 0 report printed, even with no candidate; 2 unusable batch, with no output and a message that gives the list, row number and field, never the value.

## Compare readings from citations offline

`gwt-check evidence-conflicts PACKET.json` compares literal statements already attributed by a reviewer. It does not open an image, check identities, connect to the tree or apply a decision. Establish identities and comparable spellings or date precision before making the packet. If uncertain, leave the reading unassigned rather than guessing.

Use `version: 1` and a `claims` array. Each claim has `subject` (a packet-local positive integer), `occurrence` (a local integer identifying the occurrence being checked), `field`, `recorded` (comparable text or `null`) and `readings`. Fields: `birth_date`, `birth_place`, `death_date`, `death_place`, `person_name`, `father_name`, `mother_name`, `marriage_date`, `marriage_place`. A reading has `document` (packet-local positive integer, shared by an index entry and its original), `subject` (the attributed person or `null`), `source` (`original`, `index`, `unknown`), `event` (`birth`, `baptism`, `marriage`, `death`, `burial`), `role` (`child` for birth/baptism, `partner_a`/`partner_b` for marriage, `deceased` for death/burial, or `mentioned`/`unknown`), `fact` (a field it literally states or `null` when not established), `occurrence` (the local occurrence it refers to, or `null` when not linked), `state` (`literal`, `silent`, `unknown`) and `value` (nonempty comparable text for `literal`, otherwise `null`). An optional `cited_separately: true` marks a fact about another occurrence mentioned by this document.

An attributed statement counts only for the same subject, fact, occurrence and eligible role. Give distinct marriages distinct occurrences, even for the same person. Two records can refer to the same occurrence only if the reviewer has already linked them. Occurrence numbers refer to the fact being compared, not to the record containing the statement. A date printed on a baptism or burial is not necessarily the birth or death date. Use `silent` when the reading was made for the specified person and field but the source did not state it; use `unknown` when either source or reading is uncertain. Two literal readings that assign the marriage documented by the same act to different occurrence numbers make that attribution ambiguous. Unlinked or unread statements stay unknown, and an otherwise comparable silent reading stays silent. This rule only applies to principal readings of the act’s own marriage date or place; a separately cited marriage or a birth mentioned in the act does not constrain its own marriage occurrence. Different readings of the same document may disagree. They never count as two documents or prove an independent corroboration.

Keep the packet and any report private. The default shows only a fixed status message. `--private-report FILE` writes a new mode-0600 JSON file with ordinal rows, categories and counts, which can still identify a packet when combined with other context. Neither output chooses a value. Exits: 0 no detected difference with some comparable agreement for every claim, 1 difference to review, 2 unusable input or output, 3 insufficient comparable evidence, 4 ambiguous attribution. Ambiguity takes priority for the exit code. If a separate comparable difference also exists, the fixed message reports both conditions without counts or values. Exit 0 does not prove a claim.

## Which tree was checked: the date of the dump

`gwt-check check DUMP` prints on standard error when the dump was read and how old it is. With `--fresh --config FILE` it also asks the server for its last transaction and refuses (exit 2, nothing checked) a dump read before it, naming that transaction. Dump again with `gwt-check dump NEW.json.gz`. `--fresh` needs a login that can read the transaction history.

## Bulk tags and dates with no citation

`gwt-check tags` and `gwt-check uncited` read a dump and write [gwt-apply](apply.md) change lists. Neither touches the tree: dry-run the list, apply it, and keep its log, which is the trace `--revert` works from.

```
gwt-check tags list DUMP
gwt-check tags merge DUMP --from names.txt --into NAME --out merge.jsonl --ruling TEXT [--trace trace.tsv]
gwt-check tags delete DUMP --from names.txt --out delete.jsonl --ruling TEXT [--trace trace.tsv]
gwt-check uncited DUMP [--mark-estimated mark.jsonl --note TEXT --ruling TEXT]
```

`names.txt` holds one tag name per line. `merge` adds the tag that stays, removes the others and deletes them; `delete` removes and deletes them. A name the dump lacks stops the whole command. `--trace` writes tag, new tag, kind and Gramps ID of every change. Outputs are new files, never overwritten.

`uncited` lists every event that has a date and no citation. With `--mark-estimated`, each one that has no quality yet and whose date can be written back (Gregorian, no dual year) gets `update_event` to `estimated` and a note with `--note`; the rest show `markable no`.

## One dump for several readers (`dump --max-age`)

`gwt-check dump shared.json.gz --max-age 60` keeps the file if it is a full dump of the same tree (`GWT_TREE`) read at most 60 minutes ago, and says its age; otherwise it reads the tree and replaces the file in one step. A second reader that arrives meanwhile waits for the first, through `shared.json.gz.lock`, and reuses its dump.
