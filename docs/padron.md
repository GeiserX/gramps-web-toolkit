# gwt-padron: turn a census page into search leads

A census page (padron) gives each household member a name, a role and an age. Read by hand it answers "who lived here"; read with the year it answers "when was each one born, and which baptism and marriage acts should exist". `gwt-padron` does that arithmetic and crosses the leads with the acts already transcribed, so you can focus on missing acts. Reports contain names. Keep them as private as the census itself.

```bash
gwt-padron PADRON.tsv --anio 1750 [--cards CARDS.tsv] [--hojas HOJAS.tsv] [--json]
```

The padron TSV has a header and the columns `hogar`, `nombre`, `rol`, `edad`; an empty or negative `edad` lists the member with no window. Rows with the same household key are grouped even when interleaved. Roles ignore case and accents. `cabeza`/`marido`/`jefe` is the head, `esposa`/`mujer` the spouse, `hijo`/`hija` a child, anything else stays `otro`.

A birth window is `anio - edad` plus one year each side, edges included (ages on a census are often off by one). For an explicitly identified head with a spouse and children, the marriage window runs from six years before the eldest child's earliest birth year to one year before it. That window is a guess to aim a search, never a fact: a couple can marry earlier or later.

`--cards` crosses a gwt-acts cards file (columns `card`, `type`, `given`, `surname`, `date_iso`, `father`, `mother`): a member whose first given name matches a `bautismo` or `nacimiento` card inside the birth window is printed with that card, its date and its parents, so the filiation can be checked. No match prints `buscar`: that act is still to be found. `--hojas` crosses a gwt-sheet file (`imagen`, `acta`, `fecha`, `novio`, `padres_novio`, `novia`, `padres_novia`) against each couple's marriage window the same way. Names match without case or accents, on the first given name only, so a candidate is a lead to verify, not a match. A Murcia row with an empty `nombre` has no given name and matches nothing: a surname never stands in for it. A card date must be a year (`1733`, `1733-05` or `1733-05-10`). A date bounded by `bef`, `aft` or `abt` is never put in a window. A sheet `fecha` gives its year wherever the year stands (`10/05/1733` or `1733-05-10`).

```
hogar 1
  Tibo Arnal (cabeza, 45) -> nac. 1704-1706 | candidato: card 13 1704-11-20 padres Guillem Arnal y Agnes Vinol
  Rosa Miral (esposa, 40) -> nac. 1709-1711 | buscar
  Pere Arnal (hijo, 12) -> nac. 1737-1739 | candidato: card 7 1739-03-02 padres Tibo Arnal y Rosa Miral
  matrimonio de Tibo Arnal: ventana 1731-1736 | candidato: acta 4 1733-05-10 con Rosa Miral (padres Guillem Arnal y Agnes / Pere Miral y Joana)
```

`--json` prints the same report as JSON (windows as `[first, last]` pairs). Exit 0 on success, 2 on input it cannot use (a missing file, a missing column, a header without rows). Offline: it reads the three files and nothing else, and writes nothing.

To locate a Murcia census register before transcribing it, see [the Carmesí catalogue recipe](spain-research-method.md#carmesi-find-a-murcia-household-register). `gwt-padron` reads a local transcription; it does not search the catalogue.

## The Murcia census layout and `seguir`

A Murcia census transcription in the 1901 layout has its own columns: `distrito`, `seccion_pedania`, `paraje`, `num_familia`, `num_almas`, `rol`, `nombre`, `apellido1`, `apellido2`, `fecha_dia`, `fecha_mes`, `fecha_anio`, `edad`, plus origin, civil state and trade. `gwt-padron` reads it directly: the household is `distrito` / `seccion_pedania` / `paraje` + `num_familia` (the number restarts per hamlet, and the same hamlet name and number can repeat in another district or section, so all four make the key; empty parts are left out of the label), the name is `nombre` + both surnames, and the birth year comes from `edad` or, when the age is empty, from `fecha_anio`. Lines starting with `#` are skipped, so an annotated export reads as-is.

`seguir` follows one person into another census to confirm or discard that they are the same one counted before:

```bash
gwt-padron seguir PADRON.tsv --anio 1910 --nombre Pere [--apellido Arnal] --nacido-esperado 1894
```

It prints every member whose first given name matches `--nombre`, with a birth window holding `--nacido-esperado`, one year each side, edges included. `--apellido` keeps only members whose stated surnames contain those whole words, ignoring case and accents. The surnames are `apellido1` and `apellido2` in the Murcia layout, or an `apellidos` column in the simple layout. A simple file without `apellidos` cannot tell a second given name from a surname, so `--apellido` on it exits 2. Exit 0 with candidates, 1 when nobody fits, 2 on unusable input. The expected year usually comes from an earlier census (`anio - edad` there); a candidate is a lead to verify against an act, never a match.

## Place columns (residencia, parcela, jurisdiccion)

A census row may carry three optional columns, in the simple layout and in the Murcia layout:

| column | meaning |
| --- | --- |
| `residencia` | street and number, or the house, as the census states it |
| `parcela` | the plot or estate |
| `jurisdiccion` | the parish, district or municipality that counted the household |

Rules:

- The columns are optional. A file without them reads and prints exactly as before.
- A household shows the first non-empty value among its members. Empty cells are skipped.
- The text report adds ` | residencia: ... | parcela: ... | jurisdiccion: ...` to the `hogar` line, only for the fields the household has.
- `--json` adds the same keys to each household, only when present.
- Values are copied as read (trimmed). The tool does not guess a place, does not normalise it and does not write it anywhere. The windows and the crossings with `--cards` and `--hojas` do not change.

## Planear un tramo antes de abrir el visor

`gwt-padron localizar INDICE.tsv CONSULTAS.tsv` trabaja sin red y devuelve JSON. No deduce letras, no lee imágenes y no declara una búsqueda hecha.

- El índice lleva `unidad`, `seccion`, `sistema`, `mapa`, `criterio`, `inicial`, `desde`, `hasta`, en ese orden. Usa una clave canónica de unidad que incluya archivo y signatura; una misma signatura de dos archivos no identifica la misma unidad. Un mapa distingue la numeración de cada portal o edición. `sistema` admite `folio` o `vista`: son enteros positivos y límites inclusivos. Si el original distingue recto y verso y no hay vistas sencillas verificadas, no los conviertas en números adivinados.
- Marca el criterio cotejado como `nombre`, `apellido` o `cabeza_nombre`; si no está comprobado, déjalo vacío o usa `desconocido`. No uses el nombre de la persona buscada como sustituto del nombre de quien encabeza el hogar. Las vocales acentuadas se comparan sin tilde, y Ñ se mantiene distinta de N incluso si viene descompuesta en Unicode. No se supone una agrupación de letras. Los índices contradictorios se rechazan.
- Las consultas llevan `unidad`, `seccion`, `nombre`, `apellido`, `nombre_cabeza`, en ese orden. La salida identifica las consultas por posición, sin nombres, iniciales, claves de unidad ni direcciones. Una coincidencia de tramo solo se anuncia si coinciden unidad canónica, sistema y mapa. El resultado propone una sola lectura para el tramo común, sin resolver identidades ni cubrir ningún vacío.
