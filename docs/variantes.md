---
title: "Match old Spanish spellings of the same name: variantes.py"
description: "Tell whether a name is the same, a spelling variant or new, with old forms such as Joseph and Ximeno, and cache image readings by shelf mark."
---

# Spelling variants for the `new` check, and a per-shelfmark cache

`cross/variantes.py` has two small helpers. Both use only the standard library and do no network access. They are not wired into `gwt-fulltext nuevo` yet.

## clasificar(name, already_known)

Compares a name with the "already known" list and returns a pair `(label, match)`. The label is `igual` (same name), `variante` (differs only in spelling) or `nuevo` (no match). The match is the known name that matched, or `None` with `nuevo`. Compare the first element of the pair, not the pair, with a label.

One accent rule, the same as `nuevo`: accents and capitals are ignored, but the n with a tilde keeps its tilde. So a name with an accent and the same name without it are `igual`, and Pena with a tilde on the n is a different name from Pena without it (`nuevo`).

`variante` is a hint. It means "check by hand", it never merges two people.

- Covered: old forms (Joseph, Josep and Jose; Pasqual and Pascual; Ysabel and Isabel), particles (de, del, la), and x/g in surnames (Ximeno and Gimeno).
- Every word of a compound name is checked against both the given-name table and the surname table, so `Maria Joseph Garcia` matches `Maria Jose Garcia`.
- Similar surnames such as Lovar, Levar and Lobar stay different on purpose.

## CacheCota

A JSON file keyed by shelfmark (ark) and folio. `leer(cota, reader, folio)` calls the reader only when the entry is missing, so an image is read once.

- A file that cannot be read, or that holds JSON which is not an object, is treated as empty.
- A reader that returns nothing (None) is saved as null, so it is not read again.
- A value that cannot be written as JSON raises `TypeError`, or `ValueError` for a circular value, and leaves the cache, in memory and on disk, as it was.
- The file is written to a temporary file and then renamed, so a crash never leaves half a file.
- The shelfmark `a#1` and shelfmark `a` with folio 1 are different entries.

## Tests

`python3 .github/scripts/run_tests.py --only cross`. Mutant rows are in `cross/mutants.d/variantes.txt`. All test data is invented.
