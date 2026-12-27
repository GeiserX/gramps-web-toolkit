---
title: "Is this finding new to the family tree? gwt-novelty"
description: "Compare candidate people with a tree dump and get one verdict each: already present, possible, in conflict or new. It works offline and read-only."
---

# gwt-novelty

Before an agent reports a finding, `gwt-novelty` says whether the tree already has it. It is offline and never writes to the tree.

Standard library only. Run it as `novelty/gwt-novelty --dump DUMP --candidates FILE`, where `DUMP` is the file `gwt-check dump` writes (gzipped or not) and `FILE` is JSON Lines, one candidate per line. Take the dump just before you run it: a stale dump calls things new that were added since. A dump with no people exits `2` instead of calling everything new.

A candidate has a `name` and, when the record gives them, `father`, `mother`, `year` (baptism or birth), `ark`, `place`, `death_year` and `age_at_death`.

| verdict | meaning |
|---|---|
| `present` | the record id is already cited in the tree, or the same name with the same parents is |
| `possible` | the same name is in the tree but nothing proves it is the same person; a person decides |
| `conflict` | the same name is in the tree and the parents, the birth year or the age at death disagree |
| `new` | no person with this name or a spelling variant |

The checker evaluates namesakes separately. It reports the strongest verdict and lists the IDs that support that verdict in `refs`. When the strongest verdict is `possible`, a namesake that disagrees is never hidden: its ID joins `refs` after the possible ones and its reason joins `why` (Ana Fota with the right father but born 1790, next to an Ana Fota with no parents, gives `possible` with both IDs and the birth-year note). All named parents must match within one family to establish a match by parentage. A missing parent leaves the match in doubt. A different parent counts as a conflict even when the other parent agrees. A candidate without a usable name or a cited record ID is `possible`.

Names are compared after folding case, accents and the old-register swaps (`b`/`v`, `ll`/`l`, `y`/`i`, `z`/`s`, silent `h`, `La Fota`/`Lafota`). The written form is kept in the output. A parent named with fewer words than the stored person ("Pere" for "Joan Pere") still matches.

Set `year_kind` to `baptism` or `christening` when the year is approximate evidence for birth. A difference from the recorded birth year alone then leaves a note without triggering a conflict. The age check compares the stored birth year, when the tree has one, with the age a death act states. With no stored birth year it uses the candidate's baptism year instead. So, for a person with no stored birth year, a 1847 baptism and "died 1899 aged 40" is a `conflict` (the age implies 1859), and the two records are not one person until something else proves it.

## One answer per person: `--persons`

`gwt-read saved search --input SEARCH.json --out results/` writes a `<key>.persons.tsv` with one line per person, the records that look like one person grouped ([read](read.md)). Give it to `gwt-novelty` instead of `--candidates`:

```
novelty/gwt-novelty --dump DUMP --persons runs/<key>.persons.tsv [--only-new] > runs/<key>.answers.tsv
```

The answer uses `father` and `mother`. The `parents` column of that file (parents the index gave without saying which is which) is kept there but is not used by the answer.

The TSV on stdout has the columns `name`, `years`, `records`, `arks`, `answer`, `verdict`, `refs` and `why`. `answer` has three values: `known` (a record id of the person is already cited in the tree, or the same name with the same parents is there), `new` (nobody in the tree has the name or a spelling variant) and `doubtful` (the name is there and nothing proves it is the same person, or something disagrees). `verdict` is the exact verdict of the table above. A person with no name is `doubtful`, never `new`: nothing can be said about it. When `years` is a range, both ends are tried and the better verdict is kept. The warning about what a dump can see goes to stderr, so the TSV stays clean. `--persons` and `--candidates` are exclusive; `--only-new` keeps only the `new` persons. Nothing is written to the tree and there is no network. Crossing with a list of what is already known outside the tree (the `ya-constan` file) is still done by the `nuevo` command of [fulltext](fulltext.md); this answer is about the tree only.

The report always says that a dump holds only what the downloading account can see, and counts the private-flagged people it saw. A `new` is a statement about the dump, not about the tree's writer copy.
