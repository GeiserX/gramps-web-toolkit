---
title: "Estimate birth years from a census page: gwt-padron"
description: "Turn the ages in a household list into birth and marriage windows, and match them with transcribed acts to see which records are still missing."
---

# gwt-padron: turn a census page into search leads

A census page (padron) gives each household member a name, a role and an age. Read by hand it answers "who lived here"; read with the year it answers "when was each one born, and which baptism and marriage acts should exist". `gwt-padron` does that arithmetic and crosses the leads with the acts already transcribed, so a lane spends its reading time on the acts still missing instead of re-finding the ones already in the ledger.

```bash
gwt-padron PADRON.tsv --anio 1750 [--cards CARDS.tsv] [--hojas HOJAS.tsv] [--json]
```

The padron TSV has a header and the columns `hogar`, `nombre`, `rol`, `edad`; an empty `edad` leaves no age estimate. An optional date can still provide a window. Rows with an empty `hogar` (or `num_familia` in the Murcia layout) are reported separately; sharing a `paraje` alone does not identify a household, so such a row keeps its `paraje` only as context (`paraje: ...`, never as a household number). Roles map without case or accents: `cabeza`/`marido`/`jefe` is the head, `esposa`/`mujer` the spouse, `hijo`/`hija` a child, anything else stays `otro`.

For a declared age under one year in months, weeks or days, the tool gives only a search window of the census year or the preceding year, never an exact date. Out-of-range infant units provide no age window. An integer age outside 0–130 gets `edad-fuera-de-rango` and produces no age window; this does not discard an independently written date, even if the date is only eligible for display because its search window crosses an allowed boundary. For age alone in years, the birth window is `anio - edad` plus one year each side, edges included (ages on a census are often off by one). For a head with a spouse and children, the marriage window runs from six years before the eldest child's earliest birth year to one year before it. It requires exactly one named, explicitly declared head and one named, explicitly declared spouse; an absent, unnamed or duplicate role, or a name represented by a placeholder or question mark, does not produce a marriage lead. That window is a guess to aim a search, never a fact: a couple can marry earlier or later.

`--cards` crosses a gwt-acts cards file (columns `card`, `type`, `given`, `surname`, `date_iso`, `father`, `mother`): a member whose first given name matches a `bautismo` or `nacimiento` card inside the birth window is printed with that card, its date and its parents, so the filiation can be checked. `buscar` indicates an open local lead, not proof that no act exists or that a search ran. `--hojas` crosses a gwt-sheet file (`imagen`, `acta`, `fecha`, `novio`, `padres_novio`, `novia`, `padres_novia`) against each couple's marriage window the same way. Names match without case or accents, on the first given name only, so a candidate is a lead to verify, not a match. If both sides have readable surname words and none agree after excluding particles such as `de`, `del`, and `la`, the birth or baptism card gets an `apellido distinto` warning (`apellido_difiere: true` in JSON) but remains a candidate. Unknown or questionable surnames and editorial references such as `ídem fila anterior` do not trigger this warning. In the simple layout, the first whitespace-delimited name (including a hyphenated given name) is removed before extracting the surname; the Murcia layout uses the two explicit surname columns.

```
hogar 1
  Tibo Arnal (cabeza, 45) -> nac. 1704-1706 | candidato: card 13 1704-11-20 padres Guillem Arnal y Agnes Vinol
  Rosa Miral (esposa, 40) -> nac. 1709-1711
    siguiente: confirmar lugar de nacimiento antes de buscar nacimiento o bautismo
  Pere Arnal (hijo, 12) -> nac. 1737-1739 | candidato: card 7 1739-03-02 padres Tibo Arnal y Rosa Miral
  matrimonio de Tibo Arnal: ventana 1731-1736 | candidato: acta 4 1733-05-10 con Rosa Miral (padres Guillem Arnal y Agnes / Pere Miral y Joana)
```

`--json` prints the same report as JSON (windows as `[first, last]` pairs). Exit 0 on success, 2 on input it cannot use (a missing file, a missing column, a header without rows). Offline: it reads the three files and nothing else, and writes nothing.

To locate a Murcia census register before transcribing it, see [the Carmesí catalogue recipe](spain-research-method.md#carmesi-find-a-murcia-household-register). `gwt-padron` reads a local transcription; it does not search the catalogue.

## The Murcia census layout and `seguir`

A modern census export (the 1901 layout, PH62/PH80) has its own columns: `distrito`, `seccion_pedania`, `paraje`, `num_familia`, `num_almas`, `rol`, `nombre`, `apellido1`, `apellido2`, `fecha_dia`, `fecha_mes`, `fecha_anio`, `edad`, plus origin, civil state and trade. `gwt-padron` reads it directly: the household is `paraje` + `num_familia` (the number restarts per hamlet), the name is `nombre` + both surnames, and the written date and age are handled as described below. Lines starting with `#` are skipped, so an annotated export reads as-is.

`seguir` follows one person into another census to confirm or discard that they are the same one counted before:

```bash
gwt-padron seguir PADRON.tsv --anio 1910 --nombre Antonio [--apellido Gadro] --nacido-esperado 1894
```

It prints every member whose first given name matches `--nombre` (and, when `--apellido` is given, whose surname contains those whole consecutive words, ignoring case and accents and treating punctuation as word separators. The Murcia layout checks the two surname fields separately; the simple layout removes the first whitespace-delimited name (including a hyphenated given name) before splitting the surname), with at least one retained birth window holding `--nacido-esperado`, including its edges. The output shows the actual matching window and whether its basis was the written date or estimated age. The written date, when known, stays separate. Exit 0 with dated candidates, 1 when nobody fits and no otherwise matching row lacks a usable birth window, 2 on unusable input, and 3 when there are only undated leads. Undated leads produce only an aggregate warning on stderr even when there are also dated candidates. The expected year usually comes from an earlier census (`anio - edad` there); a candidate is a lead to verify against an act, never a match.

## From transcription to birth and baptism work

Run the normal command as soon as the transcription is read. Both TSV layouts accept optional `fecha_dia`, `fecha_mes`, `fecha_anio` and `lugar_nacimiento` columns. Each member's `busqueda_actas` (in `--json`) records the next action. It keeps a written year, month or full day at the supplied precision and puts its year window first. An implausible value is flagged; if the age gives a usable estimate the command does not discard it. When age and date disagree, check the two windows separately, not the years between them. The age estimate is not a correction to the source. The text puts `fecha escrita` first and labels the range `ventana de búsqueda`. In automation, carry the same literal from `busqueda_actas.ventanas[0].fecha` with its `precision`. `nacimiento` is a legacy pair of search years, not the transcribed date. Unnamed and possibly living entries (including windows touching the last 100 years) require prior review and have no actionable target.

1. Save the transcription locally and run `gwt-padron PADRON.tsv --anio YEAR --json` with `--cards` if local act transcriptions are available. Check the written date first and any age-based alternative separately. First-name card matches still need verification.
2. For `confirmar-lugar-de-busqueda`, confirm the birthplace before choosing a record series. A blank, punctuation-only or question-marked entry still needs confirmation, as do editorial markers such as `no consta`, `[ilegible]`, unresolved `ídem` and `s/d`. The source transcription stays unchanged. Residence, plot and census jurisdiction are not substitutes. For `buscar-y-cotejar`, take the independently verified place, birth and baptism windows to the authorized lane. Check the permitted catalogue or inventory and the queue and ledger for coverage and existing work before opening an original. Schedule only the missing work; if there is no checked route or no authority to use it, leave the case pending.
3. Log what was actually inspected, including blocked access, in [gwt-ledger](ledger.md). The padron command produces neither queue entries nor search receipts. It does not read images, open a browser, query a provider or write to the tree.

## Place columns (residencia, parcela, jurisdiccion)

A census row may carry three optional columns, in the simple layout and in the Murcia layout:

| column | meaning |
| --- | --- |
| `residencia` | street and number, or the house, as the census states it |
| `parcela` | the plot or estate |
| `jurisdiccion` | the parish, district or municipality that counted the household |

An unclosed quote, a header or cell spanning lines (including extra cells in companion files), a census row with extra non-empty fields or a file that is not UTF-8 is refused with exit 2 before any report. UTF-8 BOM, CRLF, ordinary quoted cells and trailing empty cells are accepted.

Rules:

- The columns are optional. A file without them reads and prints exactly as before.
- Empty cells are skipped. A household shows a field as definite only when its non-empty values are identical after trimming. Different values (even in case or accents) are all kept, sorted, and none is chosen: the text report prints `residencia: sin determinar (observado: Casa A / Casa B)`, and `--json` omits that key and lists the values under `conflictos`.
- The text report adds ` | residencia: ... | parcela: ... | jurisdiccion: ...` to the `hogar` line, only for the fields the household has.
- `--json` adds the same keys to each household, only when present.
- Values are copied as read (trimmed). The tool does not guess a place, does not normalise it and does not write it anywhere. The windows and the crossings with `--cards` and `--hojas` do not change.

## Planear un tramo antes de abrir el visor

`gwt-padron localizar INDICE.tsv CONSULTAS.tsv` trabaja sin red y devuelve JSON. No deduce letras, no lee imágenes y no declara una búsqueda hecha.

- El índice lleva `unidad`, `seccion`, `sistema`, `mapa`, `criterio`, `inicial`, `desde`, `hasta`, en ese orden. Usa una clave canónica de unidad que incluya archivo y signatura; una misma signatura de dos archivos no identifica la misma unidad. Un mapa distingue la numeración de cada portal o edición. `sistema` admite `folio` o `vista`: son enteros positivos y límites inclusivos. Si el original distingue recto y verso y no hay vistas sencillas verificadas, no los conviertas en números adivinados.
- Marca el criterio cotejado como `nombre`, `apellido` o `cabeza_nombre`; si no está comprobado, déjalo vacío o usa `desconocido`. No uses el nombre de la persona buscada como sustituto del nombre de quien encabeza el hogar. Los marcadores editoriales sin dato, como `no consta`, `s/d` o `[ilegible]`, devuelven `falta_dato` y no proponen una inicial. En el criterio `apellido` se incluyen las marcas de apellido ausente o repetido, como `sin apellido` y `lo mismo`; esto no altera las iniciales de apellidos escritos con partículas. Las vocales acentuadas se comparan sin tilde, y Ñ se mantiene distinta de N incluso si viene descompuesta en Unicode. No se supone una agrupación de letras. Los índices contradictorios se rechazan.
- Las consultas llevan `unidad`, `seccion`, `nombre`, `apellido`, `nombre_cabeza`, en ese orden. La salida identifica las consultas por posición, sin nombres, iniciales, claves de unidad ni direcciones. Una coincidencia de tramo solo se anuncia si coinciden unidad canónica, sistema y mapa. El resultado propone una sola lectura para el tramo común, sin resolver identidades ni cubrir ningún vacío.
