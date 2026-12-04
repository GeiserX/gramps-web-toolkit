# gwt-doubts

A transcription marks what the reader could not be sure of: `T_var` for an unreadable letter, a closing `?` for a guessed word. Reviewing a whole book means opening every image again, when only a handful of words need a second look. `gwt-doubts` reads the transcriptions sheet and writes one small sheet per image that has a doubt: the acts in full at the top, then the doubtful words, each with its reading and the words around it. The reviewer opens the image once and checks only what is marked. The crop of each doubt is the reviewer's step with its own viewer; `gwt-doubts` never touches an image.

Standard library only. Run it as `novelty/gwt-doubts` or `python3 novelty/gwt_doubts.py`. It reads only the sheet it is given.

## The sheet

Tab-separated, UTF-8, with a header. One column names the image (`image`, `imagen`, `vue`, `vista`) and one holds the act text (`text`, `texto`, `acta`, `transcription`, `transcripcion`); a date column (`date`, `fecha`) and a book column (`book`, `libro`) are used when present. Any other columns are ignored. A sheet without both columns is refused, exit code 2.

## Write the reading sheets

```sh
gwt-doubts --rows acts.tsv --outdir review/
gwt-doubts --rows acts.tsv --outdir review/ --context 3
```

For every image with at least one doubtful word, one file `<image>.txt` in the output directory:

```
vista: 0042
libro: Libro A

acta (12 mars 1793):
bautice a Maria alh_ja tevar hija de luis y de ana lopez

dudas:
palabra    leida_como    fecha           contexto
alh_ja     alh_ja        12 mars 1793    bautice a Maria alh_ja tevar hija de luis y
```

`--context` is the number of words kept on each side of a doubt (default 5), cut at the act's edges. The reading (`leida_como`) keeps the `_`, because `T_var` is not `Tevar`: the unreadable letter is part of what the reviewer checks. An image name becomes a safe file name (`vue 12/34` becomes `vue_12_34.txt`). Two views whose names clean to the same file name (`vue 1/2` and `vue_1_2`) both keep their sheet: the later one gets a `-2` (`-3`, ...) suffix.

Stdout is the index of what was written, tab-separated: image, acts, doubts, file.

## Exit codes

- 0: sheets written
- 1: no doubtful words
- 2: the sheet is missing or lacks the two columns
