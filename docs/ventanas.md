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
- a name that follows a relation word or an office (`casado con`, `mujer`, `esposo de`, `viuda de`, `nieto de`, `abuelos`, `con`, `natural`, `vecino`, `maire`, `oficial`, `testigo`, `declarante`) belongs to the relative or the official, so the mention is dropped: a wife's age never narrows her husband's window;
- in a death or burial act, an `edad N` or `age de N` that names no one (it follows a comma, or only words such as `de` or `fallecio`) is read back through the comma parts before it, to the start of its clause: a `;`, a full stop, a `que` or a word for the death (`fallecio`, `difunto`, `deces`, `sepultura`, `cadaver`). A part with a party word drops the age, because the age is that party's: a witness or godparent (`testigo`, `padrino`, `temoin`, `parrain`), a declarant or someone present (`declarante`, `compareciente`, `albacea`, `presentes`, `asistentes`, `declarant`, `comparant`, `sur la declaration de`), `ante`, or a relative named as one (`su hijo`, `su viuda`, `son fils`). So does a part opened by an honorific (`D.`, `Dª`, `Don`, `Sr.`, `M.`, `Mme`) that has neither the deceased's surname nor their given name (`..., D. Juan Ruiz, presbitero, edad 40 anos`). A part that carries the deceased's surname ends the reading and keeps the age, and so does the start of the clause; other parts (`labrador`, `natural de Teruel`, `Presbitero`) are read past. So `..., testigos Juan Ruiz, natural de Teruel, labrador, casado, edad 40 anos` gives nothing, and `Delmor Quarvan, natural y vecino de Teruel, edad 70 anos` gives 70. Inside one part the party word wins (`su hijo Juan Quarvan, edad 40 anos` is the son's), but only when a name follows it or only an article comes before it: `en presencia de su hijo, edad 70 anos` names no party. A full stop ends a clause after a number or a word of two letters or more that is not an honorific or abbreviation (`Pbro.`, `Ntra.`), so `testigo D. Juan Ruiz` does not end there and `Testigo Juan Ruiz en 1890. Delmor Quarvan` does. A word for the death after `del`, `de la`, `de los`, `al`, `du` or `au`, or with one short word between (`hijo del difunto`, `hijo del ya difunto`), is a third person's kin and ends nothing. The words come from the `acts`, `roles` and `events` sections of the `es` and `fr` locale tables. A birth act's parent clause is not read this way: it already ends where a witness, godparent or declarant starts to speak (now also `temoin`, `parrain`), so `su padre Harlo Quarvan, 37 anos` stays the parent's age;
- a name before an age starts after the last full stop or word for the death (`Testigos Juan y Pedro. Delmor Quarvan, de 70 anos` and `difunto Delmor Quarvan de 70 anos` name Delmor Quarvan), and `Delmor Quarvan, de 70 anos` names the person before the `de`;
- what is left must carry the ancestor's surname as the last word, whole (`martin` does not match a "Martin Blot"), and a given name before it must be the ancestor's or a close spelling variant (`javiela` counts for Xaviera; `antonin` is not Pierre): a homonymous brother or official is not the ancestor. A surname alone contradicts no one. A compound surname matches in full ("pedro almarzo velande") or by any one of its words ("pedro velande"), as the acts often keep only one;
- a digit the act doubts is not an age ("agé de 5? ans" is dropped, and a "(margen: N)" note never parses), and a direct ancestor, who by definition has children, cannot die under twelve: such a number is a misread and is dropped. A bare relation word is not a nameless age either: "Julen Dorvay, viudo, 70 anos" in a death act is the declarant, so the mention is dropped;
- in a death or burial act the mention must name the deceased, or use the explicit `edad N` / `age de N` phrasing with no other name before it, read as above.

Limits. A rule that could cost the deceased an age they get today is left out, so some ages of other people still reach the deceased; check such a mention against the act:

- a bare name with no party word or honorific before it (`..., Tomas Brenta, edad 40 anos`) cannot be told from a trade or place (`..., Labrador, edad 70 anos`, `..., DE ESTA VILLA, EDAD 70 ANOS`), so the age goes to the deceased;
- a relative without `su` (`..., viuda Rosa Quarvan, edad 70 anos`) cannot be told from a description (`..., viudo de Maria Ruiz, edad 70 anos`);
- an office after a name with no `ante` (`..., juez Juan Ruiz, edad 40 anos`) is read as a trade, as the deceased's own office is (`Delmor Quarvan, notario, edad 70 anos`);
- a party that ends at a `que` or a word for the death (`testigo Juan Ruiz, que firma, edad 40 anos`) no longer covers the age;
- a party word in the deceased's own part wins: `Delmor Quarvan, testigo de la boda, edad 70 anos` gives nothing;
- a named mention is read as before: `su hijo Delmor Quarvan, 40, labrador`, a son with his father's name, still points at the father.

A living child's act is never read, so no act year of a living person leaves the tool.

The quote in `ejemplo` names only the person the age belongs to.

Exit 0 when at least one window is printed, 1 when none, 2 on bad input.
