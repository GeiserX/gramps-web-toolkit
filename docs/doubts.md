---
title: "Review doubtful words in transcriptions: gwt-doubts"
description: "Write one small review sheet per image that has a doubtful word, then apply the corrections to a new sheet that keeps each original reading."
---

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
bautice a Maria alh_ja zorvalo hija de luis y de ana querlex

dudas:
palabra    leida_como    fecha           contexto
alh_ja     alh_ja        12 mars 1793    bautice a Maria alh_ja zorvalo hija de luis y
```

`--context` is the number of words kept on each side of a doubt (default 5), cut at the act's edges. The reading (`leida_como`) keeps the `_`, because `T_var` is not `Zorvalo`: the unreadable letter is part of what the reviewer checks. An image name becomes a safe file name (`vue 12/34` becomes `vue_12_34.txt`). Two views whose names clean to the same file name (`vue 1/2` and `vue_1_2`) both keep their sheet: the later one gets a `-2` (`-3`, ...) suffix. This also applies when the names differ only in case. The tool refuses to write a review sheet over its input or through a symlink.

Stdout is the index of what was written, tab-separated: image, acts, doubts, file.

## Resolve the doubts

The reviewer supplies one row per correction with the image, marked word and correction. Copy the marked word from `palabra`, including a final `?` and omitting surrounding punctuation. For example, use `Garci?` for `(Garci?),`. Incomplete rows cause exit 2.

```
vista    palabra    correccion
0042     alh_ja     alhaja
```

```sh
gwt-doubts resolve --rows acts.tsv --fixes fixes.tsv --out acts-resolved.tsv
```

`resolve` writes a new sheet. If `--out` names either input, even through a symlink or hard link, the command exits 2. Every column and every act of the original is carried over. A correction replaces every occurrence of the marked word in its image and keeps the original reading in a note after the corrected word: `bautice a Maria alhaja (antes: alh_ja) zorvalo ...`. Edge punctuation stays where it was (`T_var,` becomes `Zorvalo, (antes: T_var)`). Only the corrected word loses its mark: every other doubtful word stays marked, and a word nobody doubted is never touched.

The `(antes: ...)` notes are not scanned again when the new sheet goes through `gwt-doubts`: the corrected word is gone from the doubts, the rest stay.

The act keeps its original spacing: only the marked tokens change. And the `(antes: ...)` notes are opaque to `resolve` itself: running it again over an already resolved sheet corrects nothing, so the earlier corrections simply match no doubt and the command exits 2 without writing. A correction is never applied twice, and a note never nests inside another.

A correction that matches no doubtful word in its image is an error, exit code 2, and nothing is written: the reviewer finds out instead of losing a correction in silence. The same holds for a correction aimed at a word nobody doubted, or at an image the sheet does not have.

Stdout is the index of what was applied, tab-separated: image, word, correction, occurrences.

## Exit codes

- 0: sheets written / corrections applied
- 1: no doubtful words / the fixes file holds no correction
- 2: the sheet is missing or lacks the two columns; the fixes file is missing or lacks its three columns; a correction matches no doubt; `--out` is the sheet itself
