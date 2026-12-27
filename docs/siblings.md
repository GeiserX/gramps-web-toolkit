---
title: "Find an ancestor's parents through siblings: gwt-siblings"
description: "When a baptism cannot be read, list which weddings, deaths and children's baptisms of the siblings to look for, and which open books may hold them."
---

# gwt-siblings

When the baptism of an ancestor is in a restricted book, the parents can still be reached by the brothers and sisters: their weddings and their deaths name the parents, and the baptisms of their children name the grandparents. `gwt-siblings` turns that route into a queue. It reads a [`gwt-check` dump](check.md) and two small files, offline and read-only. It never reads the server, never fetches an image and writes nothing. It prints ids only, never names, and skips people who may be alive.

Standard library only. Run it as `kinship/gwt-siblings` or `python3 kinship/gwt_siblings.py`.

```sh
gwt-siblings --dump dump.json.gz --person I0001 --books books.tsv [--candidates cand.tsv] [--place Villaverde] [--json]
```

## What it takes

- `--person`: the id of the person whose baptism cannot be read.
- `--dump`: the dump of the tree. The siblings known are the other children of that person's parent families.
- `--candidates`: optional TSV with a header and the columns `person` and `note`: ids of people believed to be brothers or sisters whom the tree does not link yet (found through another act). The note is not printed.
- `--books`: a TSV with a header and the columns `book`, `first_year`, `last_year`, `tipo` (`bautismos`, `matrimonios` or `defunciones`), and optionally `place`, `kind` (`indice`, `transcripcion`, `imagen`) and `acceso` (`abierto` or `restringido`; anything else, such as "sin comprobar", is not proven open). The first word may be followed by a note, as in `abierto (indice e imagen)` from [gwt-fsrestrict](books.md). A label such as `abierto?` stays unverified. A book with `first_year` later than `last_year` exits 2.
- `--place`: keeps the books of that place and the books with no place.

## What it prints

For each sibling it lists what is still to look for and in which open books, weddings first (they name both parents), then deaths, then the baptisms of the sibling's children that the tree does not hold (they name the grandparents), narrowest window of years first:

| need | window of years |
|---|---|
| wedding, when the sibling has none | 16 to 45 years after the birth or baptism; the whole span of the books when no year is known |
| death, when the sibling has no death or burial | from the wedding (or the birth) to 90 years after the birth |
| baptism of a child | one year either side of the child's birth |

Restricted books that would cover a window are printed apart (`# cannot be read: ...`), and unchecked ones as `# not proven open: ...`, so you can see what the restriction hides. The tool leaves out siblings and children who may be alive. It counts only their own events, ignoring roles such as witness or godparent. A recorded death or burial settles the question. Otherwise a birth, baptism or christening must place the person before 1900. With no usable birth year, a non-private person also qualifies when another of their own events falls before 1900 (see [Limits](#limits)). A range uses its latest year and an open-ended “after” date cannot establish that bound.

Exit 0 when at least one open book is listed, 1 when no open book can be read for any need, 2 on bad input.

## Limits

Without a usable birth year, a non-private person can still appear if another personal event places them before 1900. A birth after or from 1900 or a later year, with no last year given, always counts as recent. Private people without a birth year, death or burial stay hidden. Review the input before sharing reports.

A row is a place to look, not a finding: a wedding found there names parents only once the act is read and the person is shown to be the sibling. Other people's trees are clues. A homonym of the sibling in the same book is possible. The windows are ranges, not dates.

## Every blocked direct at once: `--blocked`

```
gwt-siblings --dump dump.json.gz --blocked --root I0001 [--max-gen 30] --books books.tsv [--place P] [--json]
```

`--blocked` walks the direct ancestors of the root specified by `--root` up to `--max-gen` generations (default 30; below 1 exits 2, and so does `--blocked` without `--root`). For each one whose parents the tree does not name (no parent family names a father or a mother who is in the dump) it builds the same queue as `--person`, and prints one table, nearest generation first: A step, foster or sponsor parent is not a direct ancestor: the walk leaves out a parent whose link to the child is `Stepchild`, `Foster` or `Sponsored`. `gwt-ventanas`, `gwt-lugar` and `gwt-lugar-fuentes` use the same walk. The same rule decides the rest. Step, foster or sponsor parents alone do not count as known parents, so that ancestor is still listed. A sibling is a child of a parent family who shares a parent with the person by descent: a step, foster or sponsored child of the family is left out, and so is every child of a family the person was only fostered in. The baptism of a sibling's step, foster or sponsored child is not listed. `Adopted` and a link with no relation count as before.

`person  gen  sibling  need  subject  years  book  kind  access`

An ancestor met on two lines keeps the nearest generation. A possibly living ancestor is skipped, as in `--person`. An ancestor with no open book to read, or with no sibling in the tree, gets one comment line (`# I0020 (gen 2): 0 sibling(s), no open book to read`): that is where `--candidates` work or a new book is needed. `--blocked` does not read `--candidates`: rerun that ancestor with `--person <id> --candidates cand.tsv`. Each book of an ancestor that is restricted or not proven open also gets a comment line (`# I0020 (gen 2) cannot be read: ...` or `not proven open`). `--blocked` and `--person` cannot be given together, and one of them is required. Exit 0 when at least one open book is listed, 1 when none, 2 on bad input. Without `--json`, the count of blocked ancestors goes to stderr. Every row is a place to look, not a finding.

## Which row first: `--rank`

```
gwt-siblings --dump dump.json.gz --person I0001 --books books.tsv --rank
gwt-siblings --dump dump.json.gz --blocked --root I0001 --books books.tsv --rank
```

`--rank` keeps the same rows and the same books, adds a `score` column and orders the rows (of each person, with `--blocked`) from the most to the least promising. It never adds or drops a row, and it also puts `score` in the `--json` rows. The points:

| Part | Points |
|---|---|
| kind of source | `transcripcion` 30, `imagen` 20, `indice` 10, any other word 0; a blank or missing `kind` counts as `imagen`, 20 |
| need | wedding 30 (it names both parents), baptism of a child 20, death 10 |
| window of years | 30 minus one point every 3 years of window, never below 0 |
| surname of the sibling | 20 when two people or fewer in the dump carry it, 10 up to ten, else 0; no surname, 0 |

Equal scores keep the usual order (weddings first, narrowest window first). The score is a guess about where a reading is likely to pay off, not a finding: it does not say the act exists.

## Recipe: an ancestor blocked, reached through the siblings

Use it when the parents of a person are not in the tree and the baptism is in a restricted book. The queue comes from `gwt-siblings`; the reading and the writing stay with people.

1. Run `gwt-siblings` for the person. It lists, for each sibling the tree knows, the wedding, the death and the baptisms of the children that are still to look for, in the open books. Add to `--candidates` the ids of people you believe are siblings but the tree does not link yet.
2. Read the acts of the queue by hand, one search at a time (see the recipe in [fulltext](fulltext.md) for the record index). A wedding names both parents of the sibling; the baptisms of the sibling's children name the grandparents.
3. Before you call an act new, write one row per act (`persona`, `evento`, `anio`, `lugar`) and cross it with the latest ya-constan file with `gwt-fulltext nuevo`. Use the same event words as that file (`Birth`, `Baptism`, `Marriage`, `Death`). Only `nuevo` is a new act; `ya consta` means the tree already holds it; `revisar` needs the image.
4. Take a person as a sibling only when the acts agree on both parents, not on one name: a homonym in the same book is possible. The names of the grandparents are read on the image; a name read from an index or from another person's tree is a lead.
5. Mark who was found: the sibling that is already in the tree goes into `--candidates` until it is linked, and one that is not in the tree yet goes to the person who writes to the tree with the reference of the act. The command leaves all tree updates to a separate review.
6. Run `gwt-siblings` again after the tree is updated: the needs that were found no longer appear.

Keep the real names out of the repository: the dump, the ya-constan file and the rows hold real people, and the program prints ids only.
