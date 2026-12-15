# gwt-ventanas

A tighter birth window for a direct ancestor, from the ages the acts record. A baptism gives the age of the father or mother ("hijo de Delmor Quarvan 37 ans", "Julen Dorvay, 39, tuilier"), a burial the age of the deceased. An age N at an act of year Y means a birth between Y-N-1 and Y-N, and each new mention closes the window a little more. Offline and read-only; it touches no tree and no site. Possibly living people are skipped.

Standard library only. Run it as `gwt-ventanas` once installed, or `python3 kinship/gwt_ventanas.py`.

```sh
gwt-ventanas --dump dump.json[.gz] [--root P000001] [--max-gen 30] [--json]
```

## What it prints

One row per direct ancestor of `--root` with at least one age mention: `person`, `gen`, `nacimiento_arbol` (the birth year the tree already holds, if any), `implicado` (the tightest window the mentions intersect in), `buscar` (the window plus five years each side, the range to ask a book for), `fuentes` (how many mentions), `estado` and `ejemplo` (one mention quoted with its act and year).

`estado` is `ok` when the tree's birth year falls inside the window, `fuera` when it falls outside (worth a second look at either the tree or the reading), `sin fecha` when the tree holds no birth year, and `contradiccion` when the mentions do not intersect; then `implicado` lists the ranges and `buscar` is empty, because a contradiction is a reading to check, not a window to search. When the contradicting mentions carry two different names the state is `ambigua` instead: two people may have been mixed, so check the attributions first.

When the tree has a baptism or christening year but no Birth year, that year only bounds birth from above. A window ending before it is `sin fecha`, not a contradiction.

Every window is an indicio built on free text, not a fact. Clause boundaries alone cannot prove who spoke. Dates recorded as uncertain intervals are not compared as intervals here; check the act and the tree date before using the status to discard a possibility.

## How an age is read

The formats measured on the tree: `N anos` (plain or stuck to the word, `37ans`), `N ans`, `edad N`, `age de N` and `nombre, N,` with the occupation after. Ages over 110 are dropped as misreads, and one number is one mention ("edad de 37 anos" is a single age).

An age only counts when it can be attributed:

- in a birth, baptism or christening act, only the phrase after `madre`, `padre`, `hijo de`, `hija de`, `fils de` or `fille de` is read, up to a semicolon or a declarant, witness or godparent starting to speak; the mention must be 12 or older, and when two names share one age ("hijo de X y de Y, 25 anos") the age belongs to the nearest name;
- a name that follows a relation word or an office (`casado con`, `mujer`, `esposo de`, `viuda de`, `nieto de`, `abuelos`, `con`, `natural`, `vecino`, `maire`, `oficial`, `testigo`, `declarante`) belongs to the relative or the official, so the mention is dropped: a wife's age never narrows her husband's window;
- what is left must carry the ancestor's surname as the last word, whole (`martin` does not match a "Martin Blot"), and a given name before it must be the ancestor's or a close spelling variant (`javiela` counts for Xaviera; `antonin` is not Pierre): a homonymous brother or official is not the ancestor. A surname alone contradicts no one. A compound surname matches in full ("pedro almarzo velande") or by any one of its words ("pedro velande"), as the acts often keep only one;
- a digit the act doubts is not an age ("agé de 5? ans" is dropped, and a "(margen: N)" note never parses), and a direct ancestor, who by definition has children, cannot die under twelve: such a number is a misread and is dropped. A bare relation word is not a nameless age either: "Julen Dorvay, viudo, 70 anos" in a death act is the declarant, so the mention is dropped;
- in a death or burial act the mention must name the deceased, or use the explicit `edad N` / `age de N` phrasing when nothing names them. An explicit age does not take its name from before a sentence-ending period. A line break alone does not end the sentence. An initial inside a name is not a sentence break. The recognised titles `D.`, `M.`, `Sr.`, `Sra.`, `Dña.`, `Dr.`, `Dra.`, `Pbro.`, `Mme.`, `Mlle.` and `Rev.` keep the full name in its clause. The recognised occupation or residence abbreviations `labr.`, `vec.`, `cultiv.`, `domic.` and `empl.` do not make an age anonymous. Other abbreviations are not resolved by this rule.

Only the person's own events (primary or legacy unlabelled references) can support an age or show that the person is deceased. A witness's event is not proof of death. A living child's act is never read, so no act year of a living person leaves the tool.

The quote in `ejemplo` names only the person the age belongs to.

Exit 0 when at least one window is printed, 1 when none, 2 on bad input.
