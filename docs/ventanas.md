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
- what is left must carry the ancestor's surname as the last word, whole (`martin` does not match a "Martin Blot"), and a given name before it must be the ancestor's or a close spelling variant (`javiela` counts for Xaviera; `antonin` is not Pierre): a homonymous brother or official is not the ancestor. A surname alone contradicts no one. A compound surname matches in full ("pedro almarzo velande") or by any one of its words ("pedro velande"), as the acts often keep only one;
- a digit the act doubts is not an age ("agé de 5? ans" is dropped, and a "(margen: N)" note never parses), and a direct ancestor, who by definition has children, cannot die under twelve: such a number is a misread and is dropped. A bare relation word is not a nameless age either: "Julen Dorvay, viudo, 70 anos" in a death act is the declarant, so the mention is dropped;
- in a death or burial act the mention must name the deceased, or use the explicit `edad N` / `age de N` phrasing when nothing names them;
- such a nameless `edad N` or `age de N` is dropped when a witness, godparent or declarant introduces a person just before it: the role word (`testigo`, `testigos`, `padrino`, `madrina`, `declarante`, `compareciente`, `temoin`, `parrain`, `marraine`, `declarant`) is followed at once by a capitalised name, with only an article or an honorific between (`testigo D. Juan Ruiz`, `le temoin M. Jean Valnor`). The role word must sit in the age's own comma part or one of the two parts before it, and nothing from the name to the age may be a `;`, a full stop or a word for the death (`fallecio`, `difunto`, `deces`, `sepultura`). When the name is two parts back, the part between must open in lower case, as a trade or place does (`labrador`), not with another name. So `..., testigo Juan Ruiz, edad 40 anos`, `..., padrino Juan Ruiz, labrador, edad 40 anos` and `..., temoin Jean Valnor, age de 40 ans` give nothing, and `..., testigos de esta villa, edad 70 anos` still gives 70. The role words come from the `roles` (`witness`, `godparent`) and `acts` (`party`) sections of the `es` and `fr` locale tables, the honorifics from `acts` (`honorifics`), and the words for the death from `events`.

Limits. The party rule is narrow on purpose: it drops an age only in the shape above, and it never changes a mention that names someone. A wider rule cost the deceased their own age in common phrasings, so these ages of other people still reach the deceased. Check such a mention against the act:

- other roles and relatives: an executor (`albacea`), a notary or judge after `ante`, those present (`presentes`, `asistentes`), a spouse or child (`su hijo Juan Quarvan, edad 40 anos`, `viuda Rosa Quarvan, edad 70 anos`), `sur la declaration de`, and a bare name with no role word (`..., Tomas Brenta, edad 40 anos`);
- a role word three or more comma parts back (`testigos Juan Ruiz, natural de Teruel, labrador, casado, edad 40 anos`), or two parts back in an act written all in capitals;
- a second party joined by `y` or `et` after the first one's age (`testigos Juan Ruiz, edad 40 anos, y Pedro Gil, labrador, edad 50 anos` drops the 40 and keeps the 50);
- a word for the death between the name and the age, even one about a third person (`testigo Juan Ruiz, hijo del difunto, edad 40 anos`), a name with an initial (`testigo Juan M. Ruiz, edad 40 anos`) and a name written in lower case (`testigo juan ruiz, edad 40 anos`);
- a mention that names someone is read as before: `su hijo Delmor Quarvan, 40, labrador`, a son with his father's name, still points at the father.

The quote in `ejemplo` of a nameless age shows only `edad 40`.

A living child's act is never read, so no act year of a living person leaves the tool.

The quote in `ejemplo` names only the person the age belongs to.

Exit 0 when at least one window is printed, 1 when none, 2 on bad input.
