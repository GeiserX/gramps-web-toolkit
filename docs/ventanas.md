---
title: "Estimate a birth year from ages in records: gwt-ventanas"
description: "Combine the ages stated in baptism and burial acts into the narrowest birth window for each direct ancestor, and flag ages that contradict."
---

# gwt-ventanas

A tighter birth window for a direct ancestor, from the ages the acts record. A baptism gives the age of the father or mother ("hijo de Delmor Quarvan 37 ans", "Julen Dorvay, 39, tuilier"), a burial the age of the deceased. An age N at an act of year Y means a birth between Y-N-1 and Y-N, and each new mention closes the window a little more. Offline and read-only; it touches no tree and no site. Possibly living people are skipped.

Standard library only. Run it as `gwt-ventanas` once installed, or `python3 kinship/gwt_ventanas.py`.

```sh
gwt-ventanas --dump dump.json[.gz] [--root P000001] [--max-gen 30] [--json]
```

## What it prints

One row per direct ancestor of `--root` with at least one age mention: `person`, `gen`, `nacimiento_arbol` (the birth year the tree already holds, if any), `implicado` (the tightest window the mentions intersect in), `buscar` (the window plus five years each side, the range to ask a book for), `fuentes` (how many mentions), `estado` and `ejemplo` (one mention quoted with its act and year).

`estado` is `ok` when the tree's birth year falls inside the window, `fuera` when it falls outside (worth a second look at either the tree or the reading), `sin fecha` when the tree holds no birth year, and `contradiccion` when the mentions do not intersect; then `implicado` lists the ranges and `buscar` is empty, because a contradiction is a reading to check, not a window to search. When the contradicting mentions carry two different names the state is `ambigua` instead: two people may have been mixed, so check the attributions first.

When the tree has only a baptism or christening year, `nacimiento_arbol` can show that year. It only bounds the birth from above, so a window that ends before it is `sin fecha`, not `fuera`.

Every window is an indicio built on free text, not a fact. Clause boundaries alone cannot prove who spoke. Dates recorded as uncertain intervals are not compared as intervals here; check the act and the tree date before using the status to discard a possibility.

## How an age is read

Recognised formats include `N anos` (plain or stuck to the word, `37ans`), `N ans`, `edad N`, `age de N` and `nombre, N,` with the occupation after. Ages over 110 are dropped as misreads, and one number is one mention ("edad de 37 anos" is a single age).

An explicit age followed immediately by a whole unit shorter than a year (months, weeks, days or hours, including Spanish or French labels with an English unit) does not create a birth window. An occupation beginning with the same letters, such as `mesonero`, does not count as a unit. The explicit age formats read the whole number: `edad de 1000 días` cannot be truncated to 100 years.

An age only counts when it can be attributed:

- in a birth, baptism or christening act, only the phrase after `madre`, `padre`, `hijo de`, `hija de`, `fils de` or `fille de` is read, up to a semicolon or a declarant, witness or godparent starting to speak; the mention must be 12 or older, and when two names share one age ("hijo de X y de Y, 25 anos") the age belongs to the nearest name;
- a name that follows a relation word or an office (`casado con`, `mujer`, `esposo de`, `viuda de`, `nieto de`, `abuelos`, `con`, `natural`, `vecino`, `maire`, `oficial`, `testigo`, `declarante`) belongs to the relative or the official, so the mention is dropped: a wife's age never narrows her husband's window;
- what is left must carry the ancestor's surname as the last word, whole (`martin` does not match a "Martin Blot"), and a given name before it must be the ancestor's or a close spelling variant (`javiela` counts for Xaviera; `antonin` is not Pierre): a homonymous brother or official is not the ancestor. A surname alone contradicts no one. A compound surname matches in full ("pedro almarzo velande") or by any one of its words ("pedro velande"), as the acts often keep only one;
- a digit the act doubts is not an age ("agé de 5? ans" is dropped, and a "(margen: N)" note never parses), and a direct ancestor, who by definition has children, cannot die under twelve: such a number is a misread and is dropped. A bare relation word is not a nameless age either: "Julen Dorvay, viudo, 70 anos" in a death act is the declarant, so the mention is dropped;
- in a death or burial act the mention must name the deceased, or use the explicit `edad N` / `age de N` phrasing when nothing names them. An explicit age does not take its name from before a sentence-ending period. A line break alone does not end the sentence. An initial inside a name is not a sentence break. The recognised titles `D.`, `M.`, `Sr.`, `Sra.`, `Dña.`, `Dr.`, `Dra.`, `Pbro.`, `Mme.`, `Mlle.` and `Rev.` keep the full name in its clause. The recognised occupation or residence abbreviations `labr.`, `vec.`, `cultiv.`, `domic.` and `empl.` do not make an age anonymous. Other abbreviations are not resolved by this rule.
- such a nameless `edad N` or `age de N` is dropped when a witness, godparent or declarant introduces a person just before it. The shape is strict:
  - the role word is one of `testigo`, `testigos`, `padrino`, `padrinos`, `madrina`, `declarante`, `declarantes`, `compareciente`, `comparecientes`, `temoin`, `temoins`, `parrain`, `marraine`, `declarant`, `declarants`. Other plurals (`madrinas`, `parrains`, `marraines`) are not read;
  - the role word is in lower case, or it opens the text or a sentence (after a `.`, a `;` or a new line). A capitalised role word anywhere else is part of a name, a nickname or a place (`Delmor Testigo Quarvan`, `alias el Padrino Viejo`, `calle Padrino Alto`);
  - only an article or an honorific may stand between the role word and the name (`testigo D. Juan Ruiz`, `testigo D.ª Rosa Ruiz`, `le temoin M. Jean Valnor`);
  - the rest of the role word's comma part is the name and nothing else: capitalised words written in mixed case, joined by particles (`Juan Ruiz y Pedro de la Vega`). A verb or any other lower-case word ends the rule (`el testigo Juan Ruiz declaro que ...`). A word in capitals is not a name here, so an act written all in capitals never matches (`FALLECIO DELMOR QUARVAN, TESTIGOS DE ESTA VILLA, EDAD 70 ANOS` gives 70);
  - the role word sits in the age's own comma part or one of the two parts before it. When it is two parts back, the part between must open in lower case, as a trade or a place does (`labrador`, `vecino de Teruel`), and must hold no article, pronoun or relative word (`el`, `la`, `lo`, `des`, `que`, `quien`, `qui`, `dont`). A part between with no letters at all, such as a year (`, 1890,`), does not stop the rule;
  - from the role word to the age there is no word of the deceased's names in the tree (given names, call name, nickname, surnames, alternate names), so `el declarante Juan Ruiz declaro que Delmor Quarvan, edad 70 anos, fallecio` still gives Delmor 70;
  - from the name to the age there is no `;`, full stop, new line, slash, bar (`|`), dash (a spaced ` - `, or an en or em dash with or without spaces) or round or square bracket, and no word for the death or the dead. Those words are the `death` and `burial` words of the `events` tables in any form (`difunta`, `fallecido`, `sepultado`), and `cadaver`, `cuerpo`, `restos`, `obito`, `deceso`, `exequias`, `funeral`, `corps`, `obseques`, `trepas`;
  - after the name's comma part there is no word that speaks of the deceased: a stem from the `deceased_facts` list of the `acts` tables (`sacramentado`, `muni des sacrements`, `testo`, `intestado`, `pobre`, `expiro`, `camposanto`, `cimetiere`). A stem that also starts a witness's trade or place is left out of that list (`confesor`, `dicha villa`).

  So `..., testigo Juan Ruiz, edad 40 anos`, `..., padrino Juan Ruiz, labrador, edad 40 anos` and `..., temoin Jean Valnor, age de 40 ans` give nothing, and `..., testigos de esta villa, edad 70 anos` still gives 70. The role words come from the `roles` (`witness`, `godparent`) and `acts` (`party`) sections of the `es` and `fr` locale tables, and the honorifics from `acts` (`honorifics`).

We prefer losing an age to giving a wrong one. A lost age only means no window from that act; a wrong age gives a birth window that points the research at the wrong person. So the party rule only ever removes an age: it never adds one and never changes one. In most texts it removes a witness's age that the deceased would otherwise get. In the shapes listed below the text does not say whose age it is, or a guard wide enough to keep the age would also keep witness ages, so the rule can remove the deceased's own age. Each shape has one example; in each the 70 is the deceased's and is dropped:

- the deceased's own description before the party, with none of their names in between: `Delmor Quarvan, viudo, testigo Juan Ruiz, edad 70 anos`. This is the exact shape of a witness's age;
- a capitalised role word opening a sentence, followed by a capitalised word: `Fallecio Delmor Quarvan; Padrino Viejo, edad 70 anos`, `Fallecio Delmor Quarvan. Testigo Alto, edad 70 anos`;
- witnesses introduced by a phrase: `en presence des temoins Jean Valnor et Pierre Torma, age de 70 ans`, `con asistencia de los testigos Juan Ruiz y Pedro Gil, edad 70 anos`;
- an illness or the cause of death after the name: `testigo Juan Ruiz, de pulmonia, edad 70 anos`, `testigo Juan Ruiz, de dicha enfermedad, edad 70 anos`;
- a word about the deceased that the `deceased_facts` list leaves out because it also starts a witness's trade, place or reference: `testigo Juan Ruiz, confeso, edad 70 anos`, `temoin Jean Valnor, ledit, age de 70 ans`.

Ages of other people the rule keeps. The party rule is narrow on purpose: it drops an age only in the shape above, and it never changes a mention that names someone. A wider rule cost the deceased their own age in common phrasings, so these ages of other people still reach the deceased. Check such a mention against the act:

- other roles and relatives: an executor (`albacea`), a notary or judge after `ante`, those present (`presentes`, `asistentes`), a spouse or child (`su hijo Juan Quarvan, edad 40 anos`, `viuda Rosa Quarvan, edad 70 anos`), `sur la declaration de`, and a bare name with no role word (`..., Tomas Brenta, edad 40 anos`);
- a role word three or more comma parts back (`testigos Juan Ruiz, natural de Teruel, labrador, casado, edad 40 anos`), a part between with an article (`testigo Juan Ruiz, vecino de la villa, edad 40 anos`), and a capitalised role word after a comma (`..., Testigo Juan Ruiz, edad 40 anos`);
- an act written in capitals, or a name in capitals (`testigo JUAN RUIZ, edad 40 anos`), with an initial (`testigo Juan M. Ruiz, edad 40 anos`) or in lower case (`testigo juan ruiz, edad 40 anos`);
- a party who shares a name with the deceased (`testigo Juan Quarvan, edad 40 anos` for a Delmor Quarvan);
- a second party joined by `y` or `et` after the first one's age (`testigos Juan Ruiz, edad 40 anos, y Pedro Gil, labrador, edad 50 anos` drops the 40 and keeps the 50);
- a word for the death or the dead between the name and the age, even one about a third person (`testigo Juan Ruiz, hijo del difunto, edad 40 anos`), a `deceased_facts` stem, an article after the name (`temoin Jean Valnor, marchand des vins, age de 40 ans`), and a slash or a bar, as in a date (`testigo Juan Ruiz, labrador, 3/4/1890, edad 40 anos`);
- a mention that names someone is read as before: `su hijo Delmor Quarvan, 40, labrador`, a son with his father's name, still points at the father.

The quote in `ejemplo` of a nameless age shows only `edad 40`.

Only the person's own events (primary or legacy unlabelled references) can support an age or show that the person is deceased. A witness's event is not proof of death. A living child's act is never read, so no act year of a living person leaves the tool.

The quote in `ejemplo` names only the person the age belongs to.

### Review unattributed ages without using them

Add `--json --review-ambiguous` to include a separate `review_only` list. For each subject it supplies the tree ID, generation, the fixed reason `party_age_unattributed`, and `mentions`: the number of distinct age mentions the existing party rule excluded in the subject's own dated death or burial records. Repeated references to the same event do not add to the count. The notice does not count distinct people or acts and does not find every ambiguous wording. It does not include those ages, names, excerpts or event IDs or years. The notice uses the same possibly-living guard as the report and skips private subjects, references and events. The result still contains private tree IDs and may contain the usual private quotes in `rows`; it is not an export for sharing.

No notice creates or changes a window, search range, source count, example or status. Even if notices are printed with no windows, the exit status is 1. `--review-ambiguous` without `--json` exits 2. Without the option, the report keeps its previous format.

Exit 0 when at least one window is printed, 1 when none, 2 on bad input.
