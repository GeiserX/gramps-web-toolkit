---
title: "Estimate a birth year from ages in records: gwt-ventanas"
description: "Combine the ages stated in baptism and burial acts into the narrowest birth window for each direct ancestor, and flag ages that contradict."
---

# gwt-ventanas

A tighter birth window for a direct ancestor, from the ages the acts record. A baptism gives the age of the father or mother ("hijo de Delmor Quarvan 37 ans", "Julen Dorvay, 39, tuilier"), a burial the age of the deceased. An age N at an act of year Y means a birth between Y-N-1 and Y-N, and each new mention closes the window a little more. Offline and read-only; it touches no tree and no site. Possibly living people are skipped.

Standard library only. Run it as `gwt-ventanas` once installed, or `python3 kinship/gwt_ventanas.py`.

```sh
gwt-ventanas --dump dump.json[.gz] --root I0001 [--max-gen 30] [--json]
```

## What it prints

One row per direct ancestor of `--root` with at least one age mention: `person`, `gen`, `nacimiento_arbol` (the birth year the tree already holds, if any), `implicado` (the tightest window the mentions intersect in), `buscar` (the window plus five years each side, the range to ask a book for), `fuentes` (how many mentions), `estado`, `ejemplo` (one mention quoted with its act and year), `indicio`, `aproximada` (`aproximada` in TSV / `true` in JSON when the window rests only on ages that may belong to a named party, empty / `false` otherwise) and `motivo` (the machine-readable reason `party_age:<role>:<name>`, semicolon-separated if more than one, or empty when unmarked).

`estado` is `ok` when the tree's birth year falls inside the window, `fuera` when it falls outside (worth a second look at either the tree or the reading), `sin fecha` when the tree holds no birth year, and `contradiccion` when the mentions do not intersect; then `implicado` lists the ranges and `buscar` is empty, because a contradiction is a reading to check, not a window to search. When the contradicting mentions carry two different names the state is `ambigua` instead: two people may have been mixed, so check the attributions first.

When the tree has only a baptism or christening year, `nacimiento_arbol` can show that year. It only bounds the birth from above, so a window that ends before it is `sin fecha`, not `fuera`.

Every window is an indicio built on free text, not a fact.

## How an age is read

Recognised formats include `N anos` (plain or stuck to the word, `37ans`), `N ans`, `edad N`, `age de N` and `nombre, N,` with the occupation after. Ages over 110 are dropped as misreads, and one number is one mention ("edad de 37 anos" is a single age). An age in months, weeks, days or hours ("edad de 5 meses", "age de 3 mois", "age de 6 semaines") is not an age in years and is not read. Only the whole word counts: "edad de 40 mesonero" is an age of 40.

An age only counts when it can be attributed:

- in a birth, baptism or christening act, only the phrase after `madre`, `padre`, `hijo de`, `hija de`, `fils de` or `fille de` is read, so the declarant's age is never taken for the parent's; the mention must be 12 or older, and when two names share one age ("hijo de X y de Y, 25 anos") the age belongs to the nearest name;
- a name that follows a relation word or an office (`casado con`, `mujer`, `esposo de`, `viuda de`, `nieto de`, `abuelos`, `con`, `natural`, `vecino`, `maire`, `oficial`, `testigo`, `declarante`) belongs to the relative or the official, so the mention is dropped: a wife's age never narrows her husband's window;
- what is left must carry the ancestor's surname as the last word, whole (`martin` does not match a "Martin Blot"), and a given name before it must be the ancestor's or a close spelling variant (`javiela` counts for Xaviera; `antonin` is not Pierre): a homonymous brother or official is not the ancestor. A surname alone contradicts no one. A compound surname matches in full ("pedro almarzo velande") or by any one of its words ("pedro velande"), as the acts often keep only one;
- a digit the act doubts is not an age ("agé de 5? ans" is dropped, and a "(margen: N)" note never parses), and a direct ancestor, who by definition has children, cannot die under twelve: such a number is a misread and is dropped. A bare relation word is not a nameless age either: "Julen Dorvay, viudo, 70 anos" in a death act is the declarant, so the mention is dropped;
- in a death or burial act the mention must name the deceased, or use the explicit `edad N` / `age de N` phrasing when nothing names them;
- such a nameless `edad N` or `age de N` is kept and marked approximate (`aproximada`, with `motivo` set to `party_age:<role>:<name>`) when a witness, godparent or declarant introduces a person just before it. The shape is strict:
  - the role word is one of `testigo`, `testigos`, `padrino`, `padrinos`, `madrina`, `declarante`, `declarantes`, `compareciente`, `comparecientes`, `temoin`, `temoins`, `parrain`, `marraine`, `declarant`, `declarants`. Other plurals (`madrinas`, `parrains`, `marraines`) are not read;
  - the role word is in lower case, or it opens the text or a sentence (after a `.`, a `;` or a new line). A capitalised role word anywhere else is part of a name, a nickname or a place (`Delmor Testigo Quarvan`, `alias el Padrino Viejo`, `calle Padrino Alto`);
  - only an article or an honorific may stand between the role word and the name (`testigo D. Juan Ruiz`, `testigo D.ª Rosa Ruiz`, `le temoin M. Jean Valnor`);
  - the rest of the role word's comma part is the name and nothing else: capitalised words written in mixed case, joined by particles (`Juan Ruiz y Pedro de la Vega`). A verb or any other lower-case word ends the rule (`el testigo Juan Ruiz declaro que ...`). A word in capitals is not a name here, so an act written all in capitals never matches (`FALLECIO DELMOR QUARVAN, TESTIGOS DE ESTA VILLA, EDAD 70 ANOS` stays unmarked);
  - the role word sits in the age's own comma part or one of the two parts before it. When it is two parts back, the part between must open in lower case, as a trade or a place does (`labrador`, `vecino de Teruel`), and must hold no article, pronoun or relative word (`el`, `la`, `lo`, `des`, `que`, `quien`, `qui`, `dont`). A part between with no letters at all, such as a year (`, 1890,`), does not stop the rule;
  - from the role word to the age there is no word of the deceased's names in the tree (given names, call name, nickname, surnames, alternate names), so `el declarante Juan Ruiz declaro que Delmor Quarvan, edad 70 anos, fallecio` still gives Delmor 70 unmarked;
  - from the name to the age there is no `;`, full stop, new line, slash, bar (`|`), dash (a spaced ` - `, or an en or em dash with or without spaces) or round or square bracket, and no word for the death or the dead. Those words are the `death` and `burial` words of the `events` tables in any form (`difunta`, `fallecido`, `sepultado`), and `cadaver`, `cuerpo`, `restos`, `obito`, `deceso`, `exequias`, `funeral`, `corps`, `obseques`, `trepas`;
  - after the name's comma part there is no word that speaks of the deceased: a stem from the `deceased_facts` list of the `acts` tables (`sacramentado`, `muni des sacrements`, `testo`, `intestado`, `pobre`, `expiro`, `camposanto`, `cimetiere`). A stem that also starts a witness's trade or place is left out of that list (`confesor`, `dicha villa`), and a trade in `-dor(a)(s)` (`amortajador`) never counts as a deceased fact.

  So `..., testigo Juan Ruiz, edad 40 anos`, `..., padrino Juan Ruiz, labrador, edad 40 anos` and `..., temoin Jean Valnor, age de 40 ans` keep the age and mark the window `aproximada` (`party_age:testigo:Juan Ruiz`, `party_age:padrino:Juan Ruiz`, `party_age:temoin:Jean Valnor`), while `..., testigos de esta villa, edad 70 anos` stays unmarked. The role words come from the `roles` (`witness`, `godparent`) and `acts` (`party`) sections of the `es` and `fr` locale tables, and the honorifics from `acts` (`honorifics`).

We prefer keeping an ambiguous witness-shaped age and marking it approximate over dropping it. In a death act where a named witness, godparent or declarant stands right before a nameless `edad N` / `age de N`, the text alone often cannot prove whose age it is: dropping it loses a real birth window when the age belongs to the deceased, while keeping it with `aproximada` and `motivo` (`party_age:<role>:<name>`) preserves the window and tells readers and downstream tools to verify attribution against the act. An approximate age is used only when the person has no other age: it never narrows, shifts or contradicts a window from a sure age, so a row is marked `aproximada` only when every mention in it is approximate. Cases cleared by the guards above stay unmarked. In the ambiguous shapes below, the 70 is the deceased's own age and is kept with the `aproximada` marker:

- the deceased's own description before the party, with none of their names in between: `Delmor Quarvan, viudo, testigo Juan Ruiz, edad 70 anos` (`party_age:testigo:Juan Ruiz`). This is the exact shape of a witness's age;
- a capitalised role word opening a sentence, followed by a capitalised word: `Fallecio Delmor Quarvan; Padrino Viejo, edad 70 anos` (`party_age:padrino:Viejo`), `Fallecio Delmor Quarvan. Testigo Alto, edad 70 anos` (`party_age:testigo:Alto`);
- witnesses introduced by a phrase: `en presence des temoins Jean Valnor et Pierre Torma, age de 70 ans` (`party_age:temoins:Jean Valnor et Pierre Torma`), `con asistencia de los testigos Juan Ruiz y Pedro Gil, edad 70 anos` (`party_age:testigos:Juan Ruiz y Pedro Gil`);
- an illness or the cause of death after the name: `testigo Juan Ruiz, de pulmonia, edad 70 anos`, `testigo Juan Ruiz, de dicha enfermedad, edad 70 anos` (`party_age:testigo:Juan Ruiz`);
- a word about the deceased that the `deceased_facts` list leaves out because it also starts a witness's trade, place or reference: `testigo Juan Ruiz, confeso, edad 70 anos` (`party_age:testigo:Juan Ruiz`), `temoin Jean Valnor, ledit, age de 70 ans` (`party_age:temoin:Jean Valnor`).

Ages of other people the rule leaves unmarked. The party rule is narrow on purpose: it marks an age approximate only in the shape above, and it never changes a mention that names someone. A wider rule would flag the deceased's own age in common phrasings, so these ages of other people still reach the deceased unmarked. Check such a mention against the act:

- other roles and relatives: an executor (`albacea`), a notary or judge after `ante`, those present (`presentes`, `asistentes`), a spouse or child (`su hijo Juan Quarvan, edad 40 anos`, `viuda Rosa Quarvan, edad 70 anos`), `sur la declaration de`, and a bare name with no role word (`..., Tomas Brenta, edad 40 anos`);
- a role word three or more comma parts back (`testigos Juan Ruiz, natural de Teruel, labrador, casado, edad 40 anos`), a part between with an article (`testigo Juan Ruiz, vecino de la villa, edad 40 anos`), and a capitalised role word after a comma (`..., Testigo Juan Ruiz, edad 40 anos`);
- an act written in capitals, or a name in capitals (`testigo JUAN RUIZ, edad 40 anos`), with an initial (`testigo Juan M. Ruiz, edad 40 anos`) or in lower case (`testigo juan ruiz, edad 40 anos`);
- a party who shares a name with the deceased (`testigo Juan Quarvan, edad 40 anos` for a Delmor Quarvan);
- a second party joined by `y` or `et` after the first one's age (`testigos Juan Ruiz, edad 40 anos, y Pedro Gil, labrador, edad 50 anos` marks the 40 approximate and leaves the 50 unmarked);
- a word for the death or the dead between the name and the age, even one about a third person (`testigo Juan Ruiz, hijo del difunto, edad 40 anos`), a `deceased_facts` stem, an article after the name (`temoin Jean Valnor, marchand des vins, age de 40 ans`), and a slash or a bar, as in a date (`testigo Juan Ruiz, labrador, 3/4/1890, edad 40 anos`);
- a mention that names someone is read as before: `su hijo Delmor Quarvan, 40, labrador`, a son with his father's name, still points at the father.

The quote in `ejemplo` of a nameless age shows only `edad 40`.

A living child's act is never read, so no act year of a living person leaves the tool.

The quote in `ejemplo` names only the person the age belongs to.

Exit 0 when at least one window is printed, 1 when none, 2 on bad input.
