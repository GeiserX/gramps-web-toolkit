# gwt-independent

A hypothesis about a relative is worth only as many acts as stand behind it. The same wedding is often indexed twice (the husband's card and the wife's card have different ARKs), and a parent's card can point at that same wedding. Those are one clue. `gwt-independent` counts the acts, not the profiles. It reads one TSV, offline and read-only, and never touches a tree or a site.

Standard library only. Run it as `gwt-independent` once installed, or `python3 kinship/gwt_independent.py`.

```sh
gwt-independent --clues clues.tsv [--json]
```

## What it takes

A TSV with a header and the columns `hypothesis`, `ark`, `place`, `date`, `tipo`, `folio` and `nivel`. `nivel` is `acta` when the act itself was read and `indice` when only the index card was seen.

An optional `original_id` column names the original you have verified: the act itself, not the address of a copy, an image or an index card. Give every copy of one original the same ID, and give two originals different IDs only once you have told them apart. An ID is up to 128 ASCII letters, digits, dots, hyphens, underscores and colons, starting with a letter or digit; case and spaces around it do not count. Leave it blank when in doubt. The tool does not check an ID against any archive.

## How it counts

- Clues of one hypothesis with the same place, date and tipo are shown as one act, unless both give a folio and the folios differ. Case, accents and marks do not count (`Saint-Arnoult` is `Saint Arnoult`), `boda` and `matrimonio` are one tipo, and a date is read as a day: `1805-05-02`, `2 May 1805`, `2 mayo 1805` and `02/05/1805` (day first) are the same day. The same wedding under two ARKs counts once.
- A row that bridges two compatible groups joins them. However, a merge is rejected if any pair of rows across the two groups has conflicting folios: when clues share a place, date and tipo and include both conflicting folios (such as `12r` and `12v`) and a blank folio, row order decides which folio group the blank-folio row joins and can change the checked count and verdict. Review such conflicting-folio cases manually.
- A clue from another relative's act, with another folio, is shown as another act. Two spellings of one folio are one folio, but only plain ones: a number, with `f.`, `fº`, `fol.` or `folio` before it and `r`, `ro`, `rº` or `recto` (or `v`, `vo`, `vº`, `vto`, `vuelto` or `verso`) after it. `f. 12 recto`, `fº 12 r`, `12 rº` and `12r` are all folio 12, recto. A number with no side (`f. 12`, `12`) is the same folio as that number with either side, so it never adds an act; `12r` and `12v` are two folios. (With the `original_id` column, an ID's own copy on one side can pin its unsided copy to that side: see the last point.) Any other form (`libro 2 f. 12 r`, `acta 7`, `12r bis`) is compared as written, so a book prefix is never cut off; different spellings can split one act into two. Check book and act references before relying on the count.
- A date that never existed (`1805-02-31`, `31/02/1805`, day 0) is not read: that clue is never grouped and never counted. A leap day is read only in a leap year of the Gregorian calendar, also before 1582 (29 February 1500 is refused): conservative, give such a clue by hand if the register is Julian.
- Only a clue with `nivel` `acta` checks a group. A folio on an index card tells acts apart and proves nothing: two index cards with folios 12 and 14 are two acts, none of them checked.
- A group with no act is printed as `independencia no comprobada` and does not count.
- A clue with an empty place, date or tipo, or an uncertain or unreadable date (`circa 1805`, `before 1805-05-02`, `2 May 1805?`), forms its own singleton group: it is included in the reported `acts` total, but excluded from the `checked` count and verdict, and printed as `fecha no normalizada o datos vacios, revisar a mano`.
- `acts` counts the groups shown and `checked` the groups with a read act and a usable place, date and tipo. Neither proves independence. `independent` is the count behind the verdict: with two or more the hypothesis is `corroborada`, otherwise it stays `hipotesis`. Duplicates never lift a hypothesis to a certainty.
- Without the `original_id` column, `independent` counts at most one original per place, day and tipo, however many folios the clues give: a different ARK, cota or folio does not prove a different original, since copies can carry their own. A read act is printed with `identidad del original no comprobada`. Use IDs when same-day acts are demonstrably distinct, or when the copies' own details may differ.
- With the column, only read acts (`nivel` `acta`) with an ID count, once per ID, even when the copies have different ARKs and folios. An index card never supplies an ID, and a read act without one does not count. An ID counts for nothing, and prints `identidad en conflicto, revisar a mano`, when its copies disagree on place, day or tipo anywhere in the file, under any hypothesis, or when another ID claims the same ARK and folio. A folio written without a side, `12`, is the same folio as `12r` and as `12v`, so two different IDs at `12` and `12r` of one ARK conflict and both count for nothing. One exception: when an ID also has a copy on exactly one side of that folio on the same ARK, and all its copies agree on a readable place, day and tipo, its unsided `12` is pinned to that side. So `12` with `id-a`, `12v` with `id-a` and `12r` with `id-b` count 2. An ID with copies on both sides, or whose copies disagree or have an unreadable date, pins nothing, and its unsided copy still conflicts with any other ID on either side. If several acts share a folio, write a locator that names the entry too (`folio 12r acta 4`, `folio 12r acta 5`). Sharing only a book's ARK is not a conflict. A copy with an unreadable date stops its ID from counting.

Exit 0 when it printed, 2 on a file it cannot read or a malformed row: a column named twice, an invalid `original_id`, or, with that column, a row with too few or too many cells.

## Distinguir las menciones de sus raíces documentales

`gwt-independent reference-roots expediente-privado.json` es una revisión
local de afirmaciones, no un veredicto genealógico. Un acta que dice que se
presentó otra acta prueba la mención, pero no que quien revisa haya leído ese
original ni que el original diga quiénes eran los padres. El recuento por
raíces no equivale a independencia entre testigos o documentos.

Ejemplo inventado: dos bodas hacen referencia a una misma defunción. La
identidad tiene dos menciones, una raíz enlazada y cero originales leídos que
formulan la afirmación. La filiación es una afirmación distinta con su propio
recuento: no hereda las menciones de identidad.

```json
{"schema_version":1,"assertions":[
 {"id":"identity-demo","type":"identity","mentions":[
    {"item_id":"wedding-a","role":"refers-to","root_ids":["death-demo"]},
    {"item_id":"wedding-b","role":"refers-to","root_ids":["death-demo"]}]},
 {"id":"parentage-demo","type":"parentage","mentions":[]}
]}
```

Usa claves locales opacas con el mismo formato que `original_id`; no incluyas
nombres, citas literales, folios ni direcciones. Asigna una raíz solo después
de identificar el documento exacto. Una fila por pieza y afirmación; si
refiere a varias raíces verificables, se declaran en la misma lista, hasta
ocho. Los tipos (`identity`, `parentage`, `spelling`) se tratan por separado:

- `original-states`: quien revisa leyó el original y confirma que este enuncia
  explícitamente **esa afirmación**. Su única raíz es la propia pieza.
- `refers-to`: quien revisa identificó la raíz referida; no cuenta como una
  declaración directa del original, aunque la referencia se haya leído.
- `index-only` y `unverified`: conservan el recuento de menciones, pero la
  lista de raíces debe estar vacía.

Si una pieza del mismo expediente aparece solo como índice, intermediaria o
no comprobada para esa afirmación, no puede declararse también su raíz: revisa
el corte y nombra la pieza de origen sin encadenar intermediarios.

La salida usa la posición y tipo de la afirmación, no sus claves ni texto.
`linked_roots` incluye raíces identificadas; `direct_roots` cuenta únicamente
las que el expediente declara leídas y explícitas para esa afirmación. La
herramienta no ve imágenes, no verifica las relaciones declaradas y no concede
una filiación, una independencia o una escritura en Gramps. No modifica el
expediente ni el recuento de hipótesis del modo TSV anterior. Entrada ambigua o
inválida: salida 2 sin resultados. Guarda expediente y salida real en privado.
