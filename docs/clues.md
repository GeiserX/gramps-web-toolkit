---
title: "Keep a running register of family clues: gwt-clues"
description: "Add up the clues about a person or couple over every book you read, and get an alert when it is time to look for the act that would settle it."
---

# gwt-clues

A running register of clues about a person or a couple, summed over every book an agent reads. A clue points at someone without proving who they are: a godfather who appears three times, a witness at a marriage. Each book read alone shows one appearance; the register shows the total, and says when it is time to look for the act that would settle it.

Standard library only. Run it as `novelty/gwt-clues` or `python3 novelty/gwt_clues.py`. It never touches the tree or the network.

```sh
gwt-clues add --file clues.tsv --person "Ana Sample x Luis Example" --kind godmother \
    --book "Sample baptisms 1790-1800" --ark 3:1:AAAA --image 69 --year 1794 --state clue --agent a1
gwt-clues tally --file clues.tsv --threshold 3
gwt-clues list --file clues.tsv --person ana
```

The columns are `person`, `kind`, `book`, `ark`, `image`, `year`, `state`, `note`, `date`, `agent`. `--state` is `clue` or `fact` (`indicio` and `hecho` are read too): a fact is read in the act itself. `add` needs a person, the book and the image, so every clue can be found again. Writers hold a file lock, a repeat of the same clue is not written twice, and tabs and line breaks inside a field are replaced by spaces.

`tally` gives one line per person. Names are compared without case, accents or extra spaces, so `José Sample` and `jose  sample` are one person. A page counts once however many clues it gave, so reading the same image twice adds nothing. It prints an `ALERT` when a person reaches `--threshold` appearances (default 3), when a `marriage` (`boda`, `matrimonio`) turns up, or when a `child` (`hijo`) does. `--json` gives the same as data. An alert says "go and look", not "this is the person": the register has no way to tell two people with one name apart.

Use [gwt-coverage](coverage.md) for which images were read, and [gwt-novelty](novelty.md) before reporting a finding.

## Yearly lists of households

The priest's yearly list (status animarum) goes in with `--kind annual-list` (also `lista-anual`, `status-animarum`, all stored as `annual-list`) and `--state clue`. `--state fact` is refused: it points at a household, it proves nothing. `list` and `tally` show it like any other clue.
