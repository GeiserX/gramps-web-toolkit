---
title: "Sort surname hits from other families: gwt-noise"
description: "Write rules once for misread spellings and nearby names, then sort search hits into noise, doubtful and worth a close second reading of the image."
---

# gwt-noise

When an agent searches a book for a surname, most hits are another family: Zorvolo for Zorvalo, Fouquet for Foucher. A deep re-read of each one is slow. `gwt-noise` sorts the hits with rules the researcher writes once: which spellings are probably noise, which names next to them make a hit worth a deep re-read, and which names must never be mixed in one finding.

Standard library only. Run it as `novelty/gwt-noise` or `python3 novelty/gwt_noise.py`. It reads the rules and the text it is given, and nothing else.

## The rules file

JSON, one entry per family. The names below are invented.

```json
{
  "families": [
    {"name": "Sample", "noise": ["Samble", "Sampel"], "anchors": ["Anchorton", "Old Mill"]}
  ],
  "distinct": [["Foxe", "Fox"], ["Gale", "Gail", "Gayle"]]
}
```

- `name` is the surname you are looking for.
- `noise` lists spellings that usually turn out to be someone else.
- `anchors` lists names (a surname, a place, a priest) that make a noise hit worth a second look when they stand next to it.
- `distinct` lists groups of names that are different families and must stay apart.

## Classify hits

```sh
gwt-noise classify --rules rules.json --in hits.tsv
gwt-noise classify --rules rules.json --surname Samble --context "godmother Mary, of Anchorton"
```

`hits.tsv` has a header with `surname` and `context`. A file that cannot be read, or that has a cell over 131,072 characters, exits 2. Each hit prints `surname`, a verdict and the reason:

| Verdict | Meaning |
| --- | --- |
| `keep` | The surname is a family's own name. Handle it as an ordinary hit. |
| `noise` | A listed misreading, with no anchor in the context. Probably another family. |
| `deep-read` | A listed misreading with an anchor in the context. Worth a deep re-read. |
| `doubtful` | A reading the reader marked as uncertain that fits a family, with no anchor near. Read it again; never drop it. |
| `unknown` | In no family of the rules. |

A reading you are not sure of is written with `_` for a letter you could not read (`T_var`), `*` for several, or a closing `?` (`Zorvalo?`). It is never `noise`: if it fits a family's name or one of its listed spellings it is `deep-read` when an anchor stands near it and `doubtful` otherwise; if it fits nothing it is `unknown`.

Names are compared without case or accents, as whole words (an anchor inside a longer word does not count). An anchor of several words matches as a phrase.

## Keep families apart

```sh
gwt-noise mixed --rules rules.json "Foxe and Fox in one finding"
```

Prints one line per `distinct` group with two or more of its names in the text, and exits 1. Exit 0 when none. Run it on a finding before sending it.

A verdict is a lead for the reader. A `noise` hit can still be your family, and an anchor next to a name proves nothing by itself.
