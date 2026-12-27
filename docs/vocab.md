---
title: "List the typical words of a parish register: gwt-vocab"
description: "Find the words one register uses often and the others rarely, so you search with the scribe's own terms, and spot where the hand may change."
---

# gwt-vocab

Every parish register has its own vocabulary: one scribe writes `alhaja`, the next book writes `exposita`. An agent that does not know a book's words searches with its own and misses acts. `gwt-vocab` reads a sheet of acts and lists each book's distinctive words: what it says often and the other books say rarely or never.

Standard library only. Run it as `novelty/gwt-vocab` or `python3 novelty/gwt_vocab.py`. It reads only the sheet it is given.

## The sheet

Tab-separated, UTF-8, with a header; a sheet saved from Excel (with a BOM) reads the same. One column names the book (`book`, `libro`, `parroquia`, `parish` or `registro`) and one holds the act text (`text`, `texto`, `acta`, `transcription` or `transcripcion`). Any other columns are ignored. A sheet without both columns is refused, exit code 2.

The transcriptions sheet an agent keeps for a parish is ready to read. The per-view index `gwt-books add --acts` builds is not: its acts column is a short description of what an image holds, not the act's text.

## List each book's vocabulary

```sh
gwt-vocab --rows acts.tsv
gwt-vocab --rows acts.tsv --min 5 --ratio 3 --limit 40 --json
```

A word counts for a book when it appears at least `--min` times (default 3) and at least `--ratio` times more than in all other books together (default 3; a word only this book uses always passes). Pure numbers never count, and neither do the common function words of Spanish, French and English. Words are compared folded (no case, no accents); the first form as written is kept, so the scribe's spelling is what you see.

Output is tab-separated, most frequent first per book, at most `--limit` words per book (default 40). No header line is printed. The columns are book, word (folded), count in the book, count elsewhere and the word as written. A row looks like this:

```
Libro A    alhaja    17    0    alhaja
```

With `--json` the same rows are a JSON object keyed by book.

## Spot a change of scribe (exploratory)

```sh
gwt-vocab scribes --rows acts.tsv --window 8 --min-dist 0.45
```

A new hand brings new habits: different spellings, different formulas. `scribes` slides a window of consecutive acts over each book and measures how much the habitual vocabulary before and after each boundary overlaps (distance 0 = same habits, 1 = no word in common; a boundary with no habits on either side is skipped, since there is no evidence). A boundary at `--min-dist` or more is flagged; suspicious boundaries come in runs around one real change, so only the peak of each run is reported. A word counts as a habit from two occurrences in the window, so a one-off name is not a shift. Images sort by number when they are numbers (`10` after `2`, not before).

This is exploratory: a flag says "worth a look at these images", never that the scribe changed. The sheet needs an image column (`image`, `imagen`, `vue` or `vista`) besides the text; the book column is optional. A book with fewer than two windows of acts is skipped with a note.

Output is tab-separated, with no header line: book, first image of the new hand, distance, words the old hand used, words the new one uses (at most `--show` each, default 5). A row looks like this:

```
Libro A    0042       0.83        bautice, hija, padrinos       sepulte, cuerpo, difunta
```

## Exit codes

- 0: vocabulary found / a boundary flagged
- 1: nothing distinctive at these thresholds / no boundary flagged
- 2: the sheet is missing, lacks the columns or has a cell over 131,072 characters
