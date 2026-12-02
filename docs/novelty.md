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

Names are compared after folding case, accents and the old-register swaps (`b`/`v`, `ll`/`l`, `y`/`i`, `z`/`s`, silent `h`, `La Rosa`/`Larrosa`). The written form is kept in the output. A parent named with fewer words than the stored person ("Pere" for "Joan Pere") still matches.

The age check compares a baptism year with the age a death act states: a 1847 baptism and "died 1899 aged 40" is a `conflict` (the age implies 1859), so the two records are not one person until something else proves it.

The report always says that a dump holds only what the downloading account can see, and counts the private-flagged people it saw. A `new` is a statement about the dump, not about the tree's writer copy.
