---
title: "Estimate birth years from a census page: gwt-padron"
description: "Turn the ages in a household list into birth and marriage windows, and match them with transcribed acts to see which records are still missing."
---

# gwt-padron: turn a census page into search leads

A census page (padron) gives each household member a name, a role and an age. Read by hand it answers "who lived here"; read with the year it answers "when was each one born, and which baptism and marriage acts should exist". `gwt-padron` does that arithmetic and crosses the leads with the acts already transcribed, so you can focus on missing acts. Reports contain names. Keep them as private as the census itself.

```bash
gwt-padron PADRON.tsv --anio 1750 [--cards CARDS.tsv] [--hojas HOJAS.tsv] [--json]
gwt-padron localizar INDICE.tsv CONSULTAS.tsv
```

The padron TSV has a header and the columns `hogar`, `nombre`, `rol`, `edad`; an empty `edad` lists the member with no window. Rows with the same household key are grouped even when interleaved. A row with no household number stays alone, shown as `(sin número)` (`sin_numero` in the JSON): nothing says it belongs with the next one. Roles ignore case and accents. `cabeza`/`marido`/`jefe` is the head, `esposa`/`mujer` the spouse, `hijo`/`hija` a child, anything else stays `otro`.

A birth window is `anio - edad` plus one year each side, edges included (ages on a census are often off by one). An age may carry its unit: `45 años`, `6 meses`, `3 semanas`, `15 días`, `1 año y 6 meses`. A child counted in months, weeks or days gets the two years it can have been born in (`6 meses` in 1750 gives 1749-1750): a window to search, never a date. An age below 0 or above 130 gives no window and is flagged `edad fuera de rango`; an age the tool cannot read is kept as written and flagged `edad no leída`. For a household with exactly one head and one spouse, both named, and children, the marriage window runs from six years before the eldest child's earliest birth year to one year before it. That window is a guess to aim a search, never a fact: a couple can marry earlier or later.

`--cards` crosses a gwt-acts cards file (columns `card`, `type`, `given`, `surname`, `date_iso`, `father`, `mother`): a member whose first given name matches a `bautismo` or `nacimiento` card inside the birth window is printed with that card, its date and its parents, so the filiation can be checked. No match prints `buscar`: that act is still to be found. `--hojas` crosses a gwt-sheet file (`imagen`, `acta`, `fecha`, `novio`, `padres_novio`, `novia`, `padres_novia`) against each couple's marriage window the same way. Names match without case or accents, on the first given name only, so a candidate is a lead to verify, not a match. When the row and the card both state surnames and share none, the candidate is still listed, with `apellido distinto` (`apellido_distinto` in the JSON). That needs the Murcia layout or an `apellidos` column. A Murcia row with an empty `nombre` has no given name and matches nothing: a surname never stands in for it. An editorial placeholder at the start of a cell, such as `sin nombre` or `ídem fila anterior`, counts as an empty name or surname. The report still prints it as written. The words are in the `acts` table of [each language](rules.md). A doubted name such as `María?` is still a name. A card date must be a year (`1733`, `1733-05` or `1733-05-10`). A date bounded by `bef`, `aft` or `abt` is never put in a window. A sheet `fecha` gives its year wherever the year stands (`10/05/1733` or `1733-05-10`).

```
hogar 1
  Tibo Arnal (cabeza, 45) -> nac. 1704-1706 | candidato: card 13 1704-11-20 padres Guillem Arnal y Agnes Vinol
  Rosa Miral (esposa, 40) -> nac. 1709-1711 | buscar
  Pere Arnal (hijo, 12) -> nac. 1737-1739 | candidato: card 7 1739-03-02 padres Tibo Arnal y Rosa Miral
  matrimonio de Tibo Arnal: ventana 1731-1736 | candidato: acta 4 1733-05-10 con Rosa Miral (padres Guillem Arnal y Agnes / Pere Miral y Joana)
```

`--json` prints the same report as JSON (windows as `[first, last]` pairs). Exit 0 on success, 2 on input it cannot use (a missing file, a missing column, a header without rows, or a line that does not fit its header).

The files must be UTF-8 text. A line with more filled cells than the header, a quoted cell that runs into the next cell or line, a quote mark that is never closed, or a repeated column stops the run with the line number and prints no report, because a shifted cell would give one person the age of another. A line may stop early, since spreadsheets drop empty last cells: a cell that is missing in the middle cannot be told apart from that, so check rows that come out `sin edad`. Offline: it reads the three files and nothing else, and writes nothing.

To locate a Murcia census register before transcribing it, see [the Carmesí catalogue recipe](spain-research-method.md#carmesi-find-a-murcia-household-register). `gwt-padron` reads a local transcription; it does not search the catalogue.

## The Murcia census layout and `seguir`

A Murcia census transcription in the 1901 layout has its own columns: `distrito`, `seccion_pedania`, `paraje`, `num_familia`, `num_almas`, `rol`, `nombre`, `apellido1`, `apellido2`, `fecha_dia`, `fecha_mes`, `fecha_anio`, `edad`, plus origin, civil state and trade. `gwt-padron` reads it directly: the household is `distrito` / `seccion_pedania` / `paraje` + `num_familia` (the number restarts per hamlet, and the same hamlet name and number can repeat in another district or section, so all four make the key; empty parts are left out of the label), the name is `nombre` + both surnames, and the birth year comes from `fecha_anio` when it holds a year, else from `edad`. The date is printed as written (`fecha escrita 12 marzo 1850`). When its year is outside the window the age gives, both are shown (`por edad 1875-1877 | fecha y edad no coinciden`), and the cards, the marriage and `seguir` are searched on both. Lines starting with `#` are skipped, so an annotated export reads as-is.

`seguir` follows one person into another census to confirm or discard that they are the same one counted before:

```bash
gwt-padron seguir PADRON.tsv --anio 1910 --nombre Pere [--apellido Arnal] --nacido-esperado 1894
```

It prints every member whose first given name matches `--nombre`, with a birth window holding `--nacido-esperado`, one year each side, edges included. `--apellido` keeps only members whose stated surnames contain those whole words, ignoring case and accents. The surnames are `apellido1` and `apellido2` in the Murcia layout, or an `apellidos` column in the simple layout. A simple file without `apellidos` cannot tell a second given name from a surname, so `--apellido` on it exits 2. Rows that match the name but have no age or birth year to compare are counted on stderr, with no names: read them by hand before you discard the household. Exit 0 with candidates, 1 when nobody fits, 2 on unusable input. The expected year usually comes from an earlier census (`anio - edad` there); a candidate is a lead to verify against an act, never a match.

## Place columns (residencia, parcela, jurisdiccion)

A census row may carry three optional columns, in the simple layout and in the Murcia layout:

| column | meaning |
| --- | --- |
| `residencia` | street and number, or the house, as the census states it |
| `parcela` | the plot or estate |
| `jurisdiccion` | the parish, district or municipality that counted the household |

Rules:

- The columns are optional. A file without them reads and prints exactly as before.
- A household shows the first value its members state. Empty cells and ditto marks (`id.`, `ídem`, `"`, `—`) are skipped.
- When members state different values, all are shown: `residencia: Casa A / Casa B (no coinciden)`. Case, accents and spaces do not count as a difference. The JSON keeps the first value in the field and lists every value under `conflictos`.
- The text report adds ` | residencia: ... | parcela: ... | jurisdiccion: ...` to the `hogar` line, only for the fields the household has.
- `--json` adds the same keys to each household, only when present.
- Values are copied as read (trimmed). The tool does not guess a place, does not normalise it and does not write it anywhere. The windows and the crossings with `--cards` and `--hojas` do not change.

## Plan a range before you open the viewer

`gwt-padron localizar INDICE.tsv CONSULTAS.tsv` works offline and prints JSON. It does not guess letters, does not read images and never marks a search as done.

- The index has the columns `unidad`, `seccion`, `sistema`, `mapa`, `criterio`, `inicial`, `desde`, `hasta`, in that order. Use a canonical unit key that includes the archive and the shelf mark: the same shelf mark in two archives is not the same unit. `mapa` tells apart the numbering of each portal or edition. `sistema` is `folio` or `vista` (image number); `desde` and `hasta` are positive integers and both limits are included. If the original tells recto from verso and no single images are verified, do not turn them into guessed numbers.
- Mark the checked criterion as `nombre` (given name), `apellido` (surname) or `cabeza_nombre` (given name of the household head). If it is not checked, leave it empty or write `desconocido`. Never use the given name of the person you look for in place of the given name of the head of the household. An editorial placeholder in the field of the criterion (`ídem`, `sin nombre`, `no consta`, `N. N.`) gives `falta_dato`: the tool never takes its first letter as an initial. Accented vowels compare without the accent, and Ñ stays distinct from N, also when Unicode decomposes it. No grouping of letters is assumed. A contradictory index is rejected.
- The queries have the columns `unidad`, `seccion`, `nombre`, `apellido`, `nombre_cabeza`, in that order. The output names each query by its position, with no names, initials, unit keys or addresses. A shared range is reported only when the canonical unit, the system and the map all match, and it is cut to the pages both ranges hold. The result proposes one reading for the shared range. It does not resolve identities and does not cover any gap.

Exit 0 when it printed the plan, 2 on an index or query file it cannot read or that is not valid.
