# gwt-ventanas

A tighter birth window for a direct ancestor, from the ages the acts record. A baptism gives the age of the father or mother ("hijo de Delmor Quarvan 37 ans", "Julen Dorvay, 39, tuilier"), a burial the age of the deceased. An age N at an act of year Y means a birth between Y-N-1 and Y-N, and each new mention closes the window a little more. Offline and read-only; it touches no tree and no site. Possibly living people are skipped.

Standard library only. Run it as `gwt-ventanas` once installed, or `python3 kinship/gwt_ventanas.py`.

```sh
gwt-ventanas --dump dump.json[.gz] --root I0001 [--max-gen 30] [--json]
```

## What it prints

One row per direct ancestor of `--root` with at least one age mention: `person`, `gen`, `nacimiento_arbol` (the birth year the tree already holds, if any), `implicado` (the tightest window the mentions intersect in), `buscar` (the window plus five years each side, the range to ask a book for), `fuentes` (how many mentions), `estado` and `ejemplo` (one mention quoted with its act and year).

`estado` is `ok` when the tree's birth year falls inside the window, `fuera` when it falls outside (worth a second look at either the tree or the reading), `sin fecha` when the tree holds no birth year, and `contradiccion` when the mentions do not intersect; then `implicado` lists the ranges and `buscar` is empty, because a contradiction is a reading to check, not a window to search. When the contradicting mentions carry two different names the state is `ambigua` instead: two people may have been mixed, so check the attributions first.

When the tree has only a baptism or christening year, `nacimiento_arbol` can show that year. It only bounds the birth from above, so a window that ends before it is `sin fecha`, not `fuera`.

Every window is an indicio built on free text, not a fact.

## How an age is read

Recognised formats include `N anos` (plain or stuck to the word, `37ans`), `N ans`, `edad N`, `age de N` and `nombre, N,` with the occupation after. Ages over 110 are dropped as misreads, and one number is one mention ("edad de 37 anos" is a single age).

An age only counts when it can be attributed:

- in a birth, baptism or christening act, only the phrase after `madre`, `padre`, `hijo de`, `hija de`, `fils de` or `fille de` is read, so the declarant's age is never taken for the parent's; the mention must be 12 or older, and when two names share one age ("hijo de X y de Y, 25 anos") the age belongs to the nearest name;
- a name that follows a relation word or an office (`casado con`, `mujer`, `esposo de`, `viuda de`, `nieto de`, `abuelos`, `con`, `natural`, `vecino`, `maire`, `oficial`) belongs to the relative or the official, so the mention is dropped: a wife's age never narrows her husband's window;
- an age in the two comma parts after someone who is not the subject of the act is theirs and is dropped: a witness or godparent (`testigo`, `padrino`, `temoin`, `parrain`), a declarant (`declarante`, `compareciente`, `albacea`, `presentes`, `declarant`, `comparant`) or a relative introduced as one (`su hijo`, `su viuda`, `son fils`). A priest or an office (`cura`, `juez`, `notario`, `alcalde`, `juge`, `notaire`) counts only after other words in its comma part (`ante el juez Juan Ruiz`); when it opens the part (`Delmor Quarvan, notario, edad 70 anos`) it is the deceased's own trade. So `..., testigo Tomas Brenta, labrador, edad 40 anos` and `..., ante el juez Juan Ruiz, labrador, edad 40 anos` give nothing. That reach ends early at a `;`, a full stop after a word of two letters or more that is not an abbreviation (`Testigo Juan Gil. Delmor Quarvan, edad 70 anos` ends there, `testigo D. Juan Ruiz` does not), a `que` or a word for the death (`fallecio`, `difunto`, `deces`, `sepultura`, `cadaver`); such a word after `del`, `de la`, `de los`, `al`, `du` or `au`, or with one short word between (`hijo del difunto`, `hijo del ya difunto`), is a third person's kin and ends nothing. The words come from the `acts`, `roles` and `events` sections of the `es` and `fr` locale tables. A birth act's parent clause is not read this way: it already ends where a witness or declarant starts to speak, so `su padre Harlo Quarvan, 37 anos` stays the parent's age;
- the name starts after the last `que`, `a`, full stop or word for the death before the age, and, in a text that uses capitals, at the first capitalised word when only lower-case words that are not particles come before it (`fallecio ayer en esta villa Delmor Quarvan`). So `Le maire declare que Delmor Quarvan, age de 70 ans` and `se dio sepultura a Delmor Quarvan, edad 70` name the deceased, not the mayor;
- what is left must carry the ancestor's surname as the last word, whole (`martin` does not match a "Martin Blot"), and a given name before it must be the ancestor's or a close spelling variant (`javiela` counts for Xaviera; `antonin` is not Pierre): a homonymous brother or official is not the ancestor. A surname alone contradicts no one. A compound surname matches in full ("pedro almarzo velande") or by any one of its words ("pedro velande"), as the acts often keep only one;
- a digit the act doubts is not an age ("agé de 5? ans" is dropped, and a "(margen: N)" note never parses), and a direct ancestor, who by definition has children, cannot die under twelve: such a number is a misread and is dropped. A bare relation word is not a nameless age either: "Julen Dorvay, viudo, 70 anos" in a death act is the declarant, so the mention is dropped;
- in a death or burial act the mention must name the deceased (`fallecio Delmor Quarvan, de edad de 70 anos`, `difunto Delmor Quarvan de 70 anos`), or use the explicit `edad N` / `age de N` phrasing when nothing else names someone before it (`de edad de 70 anos`). An `edad N` or `age de N` right after a comma reads the comma part before it as the name when that part names a person: it has a capitalised word that is not a particle (`..., Tomas Brenta, edad 40 anos` names Tomas Brenta, so the 40 is not the deceased's). A part that opens with a description (`natural de`, `vecino de`, `viudo de`, `casado con`, `hijo de`, `fils de`, `originaire de`) or has no capital (`labrador`, `officier en retraite`) only describes the person before it, so `Delmor Quarvan, natural de Teruel, edad 70 anos` still gives the deceased 70. In a text all of one case, a part of two words or more counts as a name;

Limits. An office or priest that opens its own comma part is read as the deceased's trade, so `..., juez Juan Ruiz, labrador, edad 40 anos` gives the deceased 40; with `el` or `ante el` before it the age is dropped. In a text all of one case, a phrase such as `fallecio ayer en esta villa delmor quarvan, edad 70 anos` reads `ayer` as the given name, so the age is dropped. A capitalised trade or place written as its own comma part (`Delmor Quarvan, Labrador, edad 70 anos`) reads as a name, so the age is dropped too. A role farther back than two comma parts no longer covers an age, so `testigo Tomas Brenta, labrador, vecino de Teruel, edad 40 anos` gives the deceased 40; check such a mention against the act.

A living child's act is never read, so no act year of a living person leaves the tool.

The quote in `ejemplo` names only the person the age belongs to.

Exit 0 when at least one window is printed, 1 when none, 2 on bad input.
