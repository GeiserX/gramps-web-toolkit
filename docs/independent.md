---
title: "Count the independent acts behind a claim: gwt-independent"
description: "Group clues that point to the same act, so one wedding indexed twice counts once, and see whether a hypothesis has two or more acts behind it."
---

# gwt-independent

A hypothesis about a relative is worth only as many acts as stand behind it. The same wedding is often indexed twice (the husband's card and the wife's card have different ARKs), and a parent's card can point at that same wedding. Those are one clue. `gwt-independent` counts the acts, not the profiles. It reads one TSV, offline and read-only, and never touches a tree or a site.

Standard library only. Run it as `gwt-independent` once installed, or `python3 kinship/gwt_independent.py`.

```sh
gwt-independent --clues clues.tsv [--json]
```

## What it takes

A TSV with a header and the columns `hypothesis`, `ark`, `place`, `date`, `tipo`, `folio` and `nivel`. `nivel` is `acta` when the act itself was read and `indice` when only the index card was seen.

Add the optional `original_id` column to count only expressly identified originals. Use a stable, locally assigned ID after verifying the identity of the act itself, not the address of a copy, image or index card. Give copies of an original the same ID. Only use different IDs if the underlying originals have been distinguished. IDs are case-insensitive and take up to 128 ASCII letters, digits, dots, hyphens, underscores and colons, starting with a letter or digit. Leave it blank when in doubt. The tool does not verify these assertions against an archive.

## How it counts

- `acts` counts displayed groups of clues and `checked` counts groups with a reading and usable place, date and type. Neither field is proof of independence. `independent` is the count used for the verdict. With at least two it prints `corroborada`; otherwise `hipotesis`.
- With the `original_id` column, only `acta` rows with an ID count toward independence. Rows sharing an ID count once even if the copies have different ARKs and folios. If their normalized place, date or type disagrees anywhere in the worksheet, including under another hypothesis, that ID does not count. An unreadable date cannot count. Approximate, uncertain or ranged dates are not read as exact days. Index rows never supply identity or bridge groups of identified originals. Different IDs at the same ARK and the same normalized local locator are flagged as conflicting; if several different acts share a folio, supply a local locator that also identifies the entry (for example `folio 12r acta 4` and `folio 12r acta 5`). Sharing only a book ARK does not trigger a conflict.
- Without the column, the legacy worksheet remains readable. The tool counts at most one candidate original per normalized place, day and type, regardless of the number of folios. The figure is based on those fields, not on verified identities; use explicit IDs if the metadata of copies may itself differ or if same-day acts are demonstrably distinct.
- For clues without verified identity, place, date, type and folio help form display groups. Case, accents and marks in place names do not count; `boda` and `matrimonio` are one type, and `1805-05-02`, `2 May 1805`, `2 mayo 1805` and `02/05/1805` are the same day. Empty or unreadable keys do not count. Dates use the Gregorian calendar.
- Pairs with incompatible explicit folios do not group even if a third clue lacks a folio or folio side. The side of `12r` and `12v` is kept; `12` is compatible with either one. Unrecognized folio forms are compared as written, keeping any book prefix. A different ARK, cota or folio does not establish a different original by itself.

Exit 0 when it printed, 2 on bad input or a file it cannot read.

## Check whether two portals serve the same index lookup

`gwt-independent index-reuse JSON` compares one completed index lookup with a proposed lookup in another portal. It does not run either lookup, change a ledger or say that an act was absent from the originals.

```json
{
  "schema_version":1,
  "previous":{"portal":"PORTAL-A","dataset":"DATA-DEMO","version":"ED-3","scope":"FULL-DEMO","behavior":"EXACT-DEMO",
              "query":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","mode":"index-only",
              "origin_verified":true,"equivalent_behavior":true,"completed_verified":true},
  "planned":{"portal":"PORTAL-B","dataset":"DATA-DEMO","version":"ED-3","scope":"FULL-DEMO","behavior":"EXACT-DEMO",
             "query":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","mode":"index-only",
             "origin_verified":true,"equivalent_behavior":true}
}
```

The identifiers are local opaque tokens and the query value is a SHA-256 fingerprint of a comparable search description, not the query text. An operator must check the common dataset, exact version, scope, filter and match behavior in both portals. Equal query hashes don't prove equal search semantics. Require evidence that the previous lookup actually completed in that scope. The result is `review-reuse` only for two verified, distinct portal views of that same index search, or `insufficient` otherwise. It does not copy the outcome, skip the next search automatically or close the images. No portal ID, digest or query text is returned. Valid input returns JSON and exits 0; malformed input exits 2 without JSON.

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
