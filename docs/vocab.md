# gwt-vocab

Every parish register has its own vocabulary: one scribe writes `alhaja`, the next book writes `exposita`. An agent that does not know a book's words searches with its own and misses acts. `gwt-vocab` reads a sheet of acts and lists each book's distinctive words: what it says often and the other books say rarely or never.

Standard library only. Run it as `novelty/gwt-vocab` or `python3 novelty/gwt_vocab.py`. It reads only the sheet it is given.

## The sheet

Tab-separated, UTF-8, with a header; a sheet saved from Excel (with a BOM) reads the same. One column names the book (`book`, `libro`, `parroquia`, `parish` or `registro`) and one holds the act text (`text`, `texto`, `acta`, `transcription` or `transcripcion`). Any other columns are ignored. A sheet without both columns is refused, exit code 2.

The transcriptions sheet an agent keeps for a parish is ready to read. The per-view index `gwt-books --acts` builds is not: its acts column is a short description of what an image holds, not the act's text.

## List each book's vocabulary

```sh
gwt-vocab --rows acts.tsv
gwt-vocab --rows acts.tsv --min 5 --ratio 3 --limit 40 --json
```

A word counts for a book when it appears at least `--min` times (default 3) and at least `--ratio` times more than in all other books together (default 3; a word only this book uses always passes). Pure numbers never count, and neither do the common function words of Spanish, French and English. Words are compared folded (no case, no accents); the first form as written is kept, so the scribe's spelling is what you see.

Output is tab-separated, most frequent first per book, at most `--limit` words per book (default 30):

```
book    word    count    elsewhere    as_written
Libro A    alhaja    17    0    alhaja
```

With `--json` the same rows are a JSON object keyed by book.

## Exit codes

- 0: vocabulary found
- 1: nothing distinctive at these thresholds
- 2: the sheet is missing or lacks the two columns
