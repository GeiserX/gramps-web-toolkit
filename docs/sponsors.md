---
title: "Find repeated godparents and birth gaps: gwt-sponsors"
description: "Group baptism rows by godparents or by parents to see who sponsors again and again, and where a gap between children may hide a missing sibling."
---

# gwt-sponsors

Reading a parish book act by act, nobody sees the patterns that only show up across acts: the godfather who stands at the font for the fifth time, the couple whose children come every two years and then stop for four. `gwt-sponsors` reads a TSV of transcription rows and finds both, offline. It never touches the tree or the network.

Standard library only. Run it as `novelty/gwt-sponsors` or `python3 novelty/gwt_sponsors.py`.

```sh
gwt-sponsors sponsors --rows acts.tsv [--min 2] [--json]
gwt-sponsors siblings --rows acts.tsv [--gap 3] [--min 2] [--json]
```

## The rows file

One row per act, tab-separated, with a header. Columns are matched folded (no case, accents or extra spaces), Spanish or English:

| canonical | accepted headers |
|---|---|
| child | `child`, `hijo`, `hija`, `nombre` |
| father | `father`, `padre` |
| mother | `mother`, `madre` |
| godfather | `godfather`, `padrino` |
| godmother | `godmother`, `madrina` |
| date | `date`, `fecha` |
| book | `book`, `libro` |
| image | `image`, `imagen`, `vue` |
| ark | `ark` |

Extra columns are ignored; a file with no known column, no rows, or a cell over the 131,072 characters the reader takes exits `2`. The year is the first plausible year (1500-2099) in the date text, so `folio 1234, 1798` reads as 1798.

### Doubtful readings

A trailing note or question mark (`María Navarro (lectura dudosa)`, `Zorvalo?`), or an unreadable letter left as `_`, marks a doubtful reading. The mark is stripped for grouping, so `María Navarro (lectura dudosa)` joins `María Navarro`, and the group line lists the marked originals in its last field, so the reader knows which acts to re-read. An unreadable letter stays in the key: `T_var` is not `Zorvalo` until someone reads it again.

## sponsors

Groups the acts by sponsor pair, folded, so `Pedro Roldán`, `pedro roldán` and `Pedro Roldan` are one pair with `Lucía Sandoval`. A godparent who stands alone is a pair with an empty half, and godfather and godmother are never swapped: each keeps their own column. Pairs with at least `--min` acts (default 2) print one TSV line each: count, names, then every act as `child (date; book image)`, most frequent first. A repeated pair is kin or close neighbours of every family they sponsor: worth a search of their own, and a strong hint the families are related.

## siblings

Groups the children by parent pair, folded the same way, and sorts each family by year. Couples with at least `--min` children (default 2) print one TSV line each: number of children, parents, every child with date and where the act is, and a `GAP n years between ...` note wherever two consecutive children were born at least `--gap` years apart (default 3). A gap is where a missing sibling or a register lacuna may hide: check the coverage log for those years before assuming the child does not exist. A row with no child (a marriage, a note) never counts as a sibling, and a child without a readable date sorts last.

Both subcommands exit `1` when they report a group and `0` when they report none, so a script can tell "nothing found" apart from "bad input" (`2`).

## What it is not

The groups are reading aids, not proof: two couples can share a pair of names, and a repeated sponsor can be a friend of the family. The output goes into the research queue or the clue register, and a human (or [gwt-lint](lint.md) on a change list) checks it before anything reaches the tree. For clues about one person or couple across books, use [gwt-clues](clues.md); for surname hits that may be misreadings, use `gwt-noise`.

## gwt-grandparents: marriages to look for, from the grandchildren

Many baptism acts name the grandparents: the father's parents and the mother's parents. `gwt-grandparents` reads the same TSV, with up to four more columns (`paternal_grandfather`, `paternal_grandmother`, `maternal_grandfather`, `maternal_grandmother`, or `abuelo paterno`, `abuela paterna`, `abuelo materno`, `abuela materna`), and groups appearances by the names as a reading aid, ranked: couples with both names first, then the one named by the most grandchildren. For each it gives the grandchildren that name it (and through which parent) and a window of years to search: from `--span` years (default 45) before, up to the earliest grandchild year minus `--min-parent-age` (default 15).

```
gwt-grandparents --rows acts.tsv [--span 45] [--min-parent-age 15] [--json | --with-origins]
```

A name with a trailing `?` or `(note)` is read as doubtful and grouped under its clean name. A couple with one name only is marked "one name only". It never touches the tree: to see whether a couple is already known, cross the list with `gwt-novelty`. The window is a rule of thumb, not a date. Optional origin columns such as `maternal_grandmother_origin` keep the origin as given in each appearance. An omitted origin stays unknown even if another act names one. Different declared origins are flagged for comparison. A group is based only on the names, never a claim that those people are the same. Empty, missing and whitespace-only cells mean unknown (`""` per appearance). Nonempty origin text keeps its spacing and punctuation, even in quoted TSV cells.

The default five-column text output is unchanged. `--json` includes literal origins and a `window_heuristic` flag. `--with-origins` marks the window `heuristic` and adds a sixth column containing JSON for the group and its appearances. The first five fields in that mode escape backslash, tab, carriage return and newline; the JSON column escapes its own control characters. This keeps one physical line per group.

Limits to keep in mind when reading the `gwt-grandparents` list:

- It groups by the two names, so two different couples with the same names (homonyms) appear in one reading group, with their separate appearances retained. A window much wider than the spread of the grandchildren, or grandchildren from places far apart, is a sign of that.
- The window is a hint for where to start, not a bound on the truth: a child born before the wedding (named in the act, or a known earlier birth) puts the marriage outside it.
- A couple known from one grandchild only gives one end of the window; the other end is the default span, not knowledge.

## gwt-dispensas: find dispensations and kinship impediments

A marriage act that says the couple were related ("dispensa de consanguinidad en tercer grado", "dispensa de segundo con tercero") points at a shared ancestor the tree may not have yet, and the degree says how far up to look. `gwt-dispensas` scans every text cell of a TSV (a marriage sheet, transcription notes) for those words and lists the rows that carry them, with the kind, the degree and a snippet. It reads the sheet and nothing else. A sheet that cannot be read, or that has a cell over 131,072 characters, exits `2`.

```
gwt-dispensas --rows acts.tsv [--json]
```

Any column can hold the text. The columns `groom`/`novio`, `bride`/`novia`, `child`/`hijo`, `date`/`fecha`, `book`/`libro`, `image`/`imagen` and `ark`, when present, say which act it is. Kinds: `consanguinity`, `affinity` (spiritual kinship counts here), `dispensation`, `impediment`, `banns`. A dispensation from the banns (amonestaciones, proclamas) is `banns`, not `dispensation`, so it is not taken for a kinship impediment. Degrees are first to fifth, written as words or as `2o`, `2.o`, `2º`, alone or as a pair ("tercero con cuarto"); a bare number such as a year is never a degree. Limits: a degree word in a cell that also has a kinship word is read as a degree even when it means something else ("el tercero de los hijos"), so treat the degrees as a hint and read the act. A kinship word in other wording (for example "deudo") is not found.

The old Spanish spelling `quarto` means fourth degree. The snippet keeps the spelling from the transcription, and a date such as `quarto de mayo` does not count as a degree.

To locate the separate parish or diocesan file, see [Church marriage files](spain-research-method.md#church-marriage-files-search-for-the-file-as-well-as-the-act).

## gwt-contradict: where two readings disagree about the same grandparent

Brothers and sisters are baptised in different books, by different priests, read by different people, and each act names the grandparents of the child. When the acts of the same father (or mother) name a grandfather or grandmother with names that differ, one reading is wrong, or there are two people. `gwt-contradict` reads the same TSV as `gwt-grandparents` and, for each parent that appears in more than one act, compares what every act says about each grandparent. A pair of readings that differ in one word is the likely misreading (Zorvalo / Zorbalo, a different second given name); a pair that differs in more words may be another person. For each disagreement it prints the readings, the words that differ and the images to read again, once each.

```
gwt-contradict --rows acts.tsv [--json]
```

Names are compared without accents, case or doubt marks (a trailing ? or note); a doubtful reading is listed as doubtful. Pairs that differ in one word print first. Exits `1` when it lists a disagreement, `0` when none, `2` on bad input. Offline: it touches neither the tree nor the network.

## gwt-deaths: bound a parent's death from the children's weddings

A marriage act names the parents of the groom and of the bride, and says "difunto" or "difunta" (in French "feu", "feue", "défunt", "décédé") for those who were dead on the wedding day. So a parent marked dead died before that date, and a parent named without the mark was most likely alive on it: a scribe can leave the mark out. `gwt-deaths` reads a TSV of marriage rows and, across the weddings of one couple's children, gives each parent a window: named without the mark at the latest wedding, dead by the earliest wedding where they are marked. No burial has to be read.

```
gwt-deaths --rows weddings.tsv [--json]
```

Columns: `groom` (`novio`), `bride` (`novia`), `groom_father` (`padre del novio`), `groom_mother` (`madre del novio`), `bride_father` (`padre de la novia`), `bride_mother` (`madre de la novia`), `date` (`fecha`), and optionally `book`, `image`, `ark`. A parent written with "difunto", "difunta", "finado", "finada", "feu", "feue", "defunt", "defunte", "décédé", "décédée" (with or without accents, plural too), a cross or "(+)" is marked dead; the mark is not part of the name. A parent is the same person when the name and the spouse's name match without case, accents or extra spaces, so two couples that share a husband's name stay apart. A parent named without the mark after a wedding that marks them dead is listed first as `CONFLICT`: a misreading or two people. Named without the mark and marked dead in the same year is not a conflict, since the order within the year is unknown. The output keys are `named_without_mark` and `dead_by`; they are what the acts say, not a death date. A family actually called "Feu" would be read as marked dead on every row. Then no row is unmarked, so no `CONFLICT` shows, and `dead_by` can be a false bound. Read the act by hand for that surname.
