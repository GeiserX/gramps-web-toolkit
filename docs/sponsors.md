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

Extra columns are ignored; a file with no known column, or no rows, exits `2`. The year is the first plausible year (1500-2099) in the date text, so `folio 1234, 1798` reads as 1798.

### Doubtful readings

A trailing note or question mark (`María Navarro (lectura dudosa)`, `Zorvalo?`), or an unreadable letter left as `_`, marks a doubtful reading. The mark is stripped for grouping, so `María Navarro (lectura dudosa)` joins `María Navarro`, and the group line lists the marked originals in its last field, so the reader knows which acts to re-read. An unreadable letter stays in the key: `T_var` is not `Zorvalo` until someone reads it again.

## sponsors

Groups the acts by sponsor pair, folded, so `Pedro Roldán`, `pedro roldán` and `Pedro Roldan` are one pair with `Lucía Sandoval`. A godparent who stands alone is a pair with an empty half, and godfather and godmother are never swapped: each keeps their own column. Pairs with at least `--min` acts (default 2) print one TSV line each: count, names, then every act as `child (date; book image)`, most frequent first. A repeated pair is kin or close neighbours of every family they sponsor: worth a search of their own, and a strong hint the families are related.

## siblings

Groups the children by parent pair, folded the same way, and sorts each family by year. Couples with at least `--min` children (default 2) print one TSV line each: number of children, parents, every child with date and where the act is, and a `GAP n years between ...` note wherever two consecutive children were born at least `--gap` years apart (default 3). A gap is where a missing sibling or a register lacuna may hide: check the coverage log for those years before assuming the child does not exist. A row with no child (a marriage, a note) never counts as a sibling, and a child without a readable date sorts last.

Both subcommands exit `1` when they report a group and `0` when they report none, so a script can tell "nothing found" apart from "bad input" (`2`).

## What it is not

The groups are reading aids, not proof: two couples can share a pair of names, and a repeated sponsor can be a friend of the family. The output goes into the research queue or the clue register, and a human (or [gwt-lint](lint.md) on a change list) checks it before anything reaches the tree. For clues about one person or couple across books, use [gwt-clues](clues.md); for surname hits that may be misreadings, use `gwt-noise`.
