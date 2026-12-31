---
title: "Make an ancestor fan chart as an SVG file: gwt-fan"
description: "Draw a fan chart of one person's direct ancestors from a tree dump, with gaps and new ancestors marked and layouts made for a phone screen."
---

# gwt-fan

A fan chart of the direct ancestors of one person, as an SVG file. Offline and read-only, on a `gwt-check dump` file; standard library only.

```bash
gwt-fan --dump tree.json.gz --root I0001 --out fan.svg
gwt-fan --dump tree.json.gz --root I0001 --out fan.svg --generations 14 --new new.txt --table fan.tsv
gwt-fan --dump tree.json.gz --root I0001 --out fan.svg --mobile --generations 7
```

From a checkout, without installing: `python3 kinship/gwt_fan.py --help`.

## What the image shows

- The root is always in the centre. Ring 1 holds the parents, ring 2 the grandparents, ring 3 the great-grandparents, and so on.
- Each cell is one place of the Sosa numbering (the father of n is 2n and the mother is 2n+1). The number is not written in the cell: hover over a cell for its Sosa number, or read it in `--table`. Rings 1 to 3 write the tree id first, then the name and the years; from ring 4 a cell writes the name and the years only, so the type can be larger. A cell that does not fit drops the years, then the name.
- The four lines of the grandparents have four colours, lighter ring by ring (the father in blue, the mother in violet at ring 1). The centre is grey.
- Amber: an ancestor named in `--new` (a text file of tree ids or Sosa numbers, one per line or separated by commas or spaces). A gap, a parent that is not in the tree while the child is, is dark grey with diagonal lines, so it is never read as a person.
- Two neighbouring cells of one line and ring differ a little in shade, a thin line separates the four grandparent lines, and every label has a faint outline in the opposite shade so small type stays readable.
- The top of the image carries its own legend: what a ring and a number are, the colour of each line named after its grandparent, the number of new ancestors and gaps (the new count is the amber cells, and it gives the people behind them when one ancestor holds two of them, as in a cousin marriage: `Nuevo (2 personas, 4 casillas)`, because two people are not four), the direct ancestors known, a count per ring (known/possible, and +new), and the date and mark of the dump.
- Years carry what the tree says about them: `hacia`, `antes de`, `después de`, `entre … y …`, `de … a …`, `desde`, `hasta`, `est.` and `calc.`. A plain date wins over a qualified one of the same kind (birth and baptism; death and burial). A person shown with a qualified year has status `estimado`, never `consta`.
- The legend ends with the date and the **mark** of the dump, 12 hex digits of its people, families and events: two fans with the same mark come from the same data. The mark is also in the SVG (`data-dump-mark`) and in the header of `--table` and `--tips`. The date is `--dumped-at`, else the one in the dump, else the date of the dump file, written `(fecha del fichero)`. A partial dump (`gwt-check dump --only/--since`) is refused: its missing people would be drawn as gaps.
- A cell marked as new carries the amber fill and an amber border of at least 6 units: in a deep ring the wedge is only a few pixels wide and the fill alone does not show at real size.
- A person who is an ancestor along two lines (cousins who married) keeps one cell on each line, with the ascendants of both lines drawn. The second and later cells have a dashed border and name the same person again (the hover text says which number came first); they are not gaps. The legend counts them, and `--table` gives that first number in its `repetido` column, without losing the status. A person who would be their own ancestor (a loop in the data) is left out of that line.
- Labels need room. Up to ring 9 a label is at least 9 px; from ring 10 it may go down to 5 px (zoom the SVG to read it), and a cell too narrow even for that has no label. At 14 rings the cells of the last rings are only a few px wide, so use `--table` to read them. The outer margin is 2% of the chart radius (20 px at least), so the last ring is never cut at the edge.
- If the chart has more cells than the file limit (40000), the cells past the limit are not drawn, the legend says how many, and a warning goes to stderr. Use fewer `--generations`.
- The canvas is computed from the number of rings, so nothing is cut. A cell whose text would be smaller than 9 px is left blank: use `--table` for the full list.

Possibly living people are never named: their cell shows only the id, in the image and in the table. One case is named: a person the tree calls possibly living only because the person has no events at all, in ring 4 or beyond (`--names-from`), when the nearest person below on the same line with a birth year was born before 1900. Nobody above that person can be alive. The cell is named, the table status is `sin fechas`, and there are no years to show. A person with any event, a private one included, keeps the rule of the tree, and so does everybody when no one below on the line has a birth year. A person marked private is never named this way.

## Options

| Option | Meaning |
|---|---|
| `--dump` | a `gwt-check dump` file, gzipped or not |
| `--root` | tree id of the person in the centre |
| `--out` | the SVG file to write (never the dump or the `--table` file) |
| `--generations N` | rings to draw, 1 to 20 (default 12) |
| `--auto` | read every known generation (up to 20) and draw one empty ring beyond the deepest known ancestor, so the next generation to search shows as a ring of empty cells; replaces `--generations` (an explicit `--generations` is ignored, with a warning on stderr); stderr also says how many generations were read and how many empty cells the extra ring has |
| `--new FILE` | ids or Sosa numbers to draw in amber. A plain list, one per line or separated by commas or spaces. A table with a header is also accepted when the header names a `gramps_id` (or `id`) column: only that column is read, so a `sosa` column beside it is not counted as tree ids. A file with several columns and no such header is refused with a message and exit code 2, like the other input errors, instead of counting every number |
| `--theme dark\|light` | dark (default) or light background |
| `--mobile` | a 1080 px wide image with type of at least 24 px |
| `--names-from N` | ring from which that case is named (default 4; a number above `--generations` turns it off; 1 or more) |
| `--outer-from N` | from ring N on the cells are drawn in colour only, with no text (1 or more; default: off, every ring that fits a label keeps it). The names of those cells stay in `--table`. Useful past ring 10, where a cell is only a few px wide |
| `--png FILE` | rasterise the SVG to this PNG with ImageMagick (`magick` must be on the PATH) and refuse to deliver it if it lost the colour: at least 0.2 % of the sampled pixels must carry colour and at least 200 distinct colours must appear. A rasteriser that drops every fill still writes a plausible dark PNG with the labels in place, so the file is deleted and the command fails instead of handing over a fan without branches. It is also refused if it is cropped or shrunk: the PNG must keep the SVG's proportions and be at least its size, so never capture the SVG with a fixed-size window. Needs the `crop` extra (Pillow) to read the pixels. Not with `--mobile`, which writes more than one SVG |
| `--table FILE` | every cell as TSV: sosa, id, name, years, status (`consta`, `estimado`, `sin fechas`, `vivo` or `nuevo`) and `repetido` (the first Sosa of the same person, else empty); the header ends with `marca` and the dump mark; tabs and line breaks in names become spaces. With `--private` living people are named here too |
| `--tips FILE` | a TSV that crosses the tips of the fan with the dump and with `--states`: sosa, id, name, `padres` (`ninguno`, `falta el padre`, `falta la madre`, `hueco`, `los dos`), estado, `persona_tabla` and `aviso`. The `aviso` says when a row of `--states` points at a place with both parents, outside the fan, or at another person (by its `gramps_id` column, else its `persona` column), and where that person is. The counts go to stderr; it never changes the exit code |
With `--states-from-dump`, `--tips` also writes a `derivado` column (the state the dump gives that tip) and a `de_donde` column saying whether it comes from the private note or from the tip's own act, so the review table says the same as the image and where it got it.
| `--dumped-at YYYY-MM-DD` | the date to stamp, instead of the one in the dump |
| `--against FILE` | an earlier fan SVG, `--table` or `--tips` file: warns on stderr when its mark is not this dump's |
| `--states FILE` | a TSV of tip states (`sosa`, `estado` and the reason in the other columns): paints the state of each tip in its cell and in a thick ring just outside it, and counts every state in the legend. A state goes on a tip (a person with no parents); anything else is not painted, and stderr ends with one summary: how many painted, how many not, and each Sosa with the reason. A range such as `852-855` paints every Sosa number in it. An unknown state stops the run instead of painting something doubtful. See the state table below |
| `--states-from-dump` | reads each tip's state from the dump itself, with no separate table: the private state note of the person (the format below), its `Fecha de cierre` and any `Reapertura` that replaces it, and when there is no note, the tip's own birth or baptism citation: `Acta propia leída` when that citation carries a source, `Enlace sin evaluar` when it carries none or the person has no event, `Falta su propia acta` when the tree cites nothing. A row of `--states` still wins over the dump |
| `--no-ids` | no cell writes the tree id: name and years only |
| `--private` | a private export for the owner alone: living people are named too. Without it the usual rule stands and a possibly living person shows only the id |

## On a phone

With `--mobile` and up to 6 rings the chart is one image 1080 px wide. With more rings it writes one image per grandparent line (`fan-1.svg` to `fan-4.svg`, named after `--out`), each a quarter of the fan with the inner rings left out, so the cells stay large. Names only appear where they fit at 24 px, so a quarter with 6 or 7 rings shows names for most cells and a deeper one leaves the farthest cells blank; the TSV from `--table` has the rest.

An SVG opens in any browser. To send a PNG, convert it with any SVG tool (for example `magick -density 100 fan.svg fan.png`).

Exit code 0 when the image is written, 2 for a bad dump, an unknown root, a bad number of rings, an unreadable `--new` file, or a `--new` table with several columns and no header naming its id column.

### Full fan for a phone

`--compact` keeps every selected generation in one 1080 px wide image. It reduces the margin and replaces the long header with a short caption above the circle. If `--new` marks positions in one ring, the caption gives their count and generation, with the root counted as generation 1, and names the people when they are fewer than the cells. When the selected depth exceeds the known ancestry, slim circles outline the empty outer rings without adding people. `--auto` still picks the depth from the tree. The branch colours and amber highlights stay the same. For a small batch (up to 12 new positions), amber dots keep narrow highlighted cells visible at phone size. Nearby positions share one numbered callout with a short line to the group; every selected cell remains amber. The long legend is still available in the default layout. For readable detail on deep lines, use `--mobile` instead or zoom into the SVG; `--table` still works with either layout.

Use `--root-label LABEL` only for a private export whose owner approved that label. It replaces the centre text and is also the title of the legend. Without it, the normal rules about displaying the root apply.

## Guía de diseño: puntas por estado

Esta guía documenta la vista que pinta `gwt-fan --states` desde la tabla de puntas. No cambia personas, relaciones ni notas de Gramps: solo colorea la posición de cada punta y lo dice en la leyenda.

La muestra mantiene el círculo completo, fondo oscuro y 15 generaciones, con la persona de partida en el centro, nombres donde caben y sin números Sosa en las celdas (`--no-ids`). Se colorea la **posición** del vínculo o el hueco inmediato que queda por investigar, no toda la rama. Si una persona figura dos veces, se revisa cada posición y su ámbito por separado. Si un estado y el ámbar de persona nueva coinciden, prevalece el estado en esa posición; las demás altas conservan su ámbar. La leyenda separa «hipótesis» (magenta con puntos) de «nuevo hoy» (ámbar sólido) por color y por trama, no solo por el tono, y añade una línea que dice que los colores de estado son solo de las puntas. Una marca en un hueco no añade ni da nombre a un progenitor.

| Color | Qué significa |
|---|---|
| Verde, sólido | `GUARDADA`: ese vínculo de filiación está acreditado por un acta: original leído o copia íntegra verificada, identidad comprobada, filiación explícita y cita precisa (archivo, unidad y folio o vista). Un acta que solo nombra a un progenitor acredita solo ese vínculo. |
| Azul claro | Hay un enlace en el árbol; su documentación no se ha evaluado. Ni dos progenitores enlazados, ni `Birth`, ni la presencia de citas, por sí solos, dan derecho a marcarlo en verde. |
| Turquesa, sólido | `PEDIDA`: el acto o la vía está localizada y la solicitud ya salió, pero la copia no ha llegado. Va en turquesa y no en rojo porque no es un muro: es una gestión en curso, y el rojo queda reservado para lo que el archivo no deja leer. |
| Rojo, sólido | `BLOQUEADA` o `CERRADA POR ACCESO`: hay un acto o una vía localizada, pero el archivo no da acceso al cuerpo del acta. La leyenda separa los dos casos con su nombre y su recuento sin cambiar de color. |
| Amarillo vivo con rayas negras | `LIMITE DE ARCHIVO`: hay un límite de conservación o cobertura acreditado para ese ámbito exacto. La leyenda da un motivo breve revisado, no el texto de la nota privada. |
| Magenta con puntos | `HIPOTESIS`: indicio identificado y cotejado para el vínculo y el ámbito de esa posición. El color no crea ni verifica una relación. |
| Blanco | Sin evaluar. No afirma que la rama esté abierta, cerrada o agotada. |
| Gris con rayas finas | El hueco de siempre: no consta el progenitor. No es un estado de la tabla y no se pinta desde `--states`. |
| Ámbar, sólido | Solo lo nuevo de hoy (`--new`). No es un estado de la tabla: si una posición lleva estado, manda el estado. |

El turquesa de `PEDIDA` es una decisión de Marco del 28/12/2026, confirmada en su abanico: separa de un vistazo lo que ya se ha pedido de lo que sigue cerrado. `BLOQUEADA` y `CERRADA POR ACCESO` siguen en rojo.

El verde no significa «generación completa». Para afirmar que un tramo está documentado habría que definir sus límites y acreditar por separado todos los vínculos pertinentes.

### Marcas privadas en Gramps

La fuente es una `Note` privada (`private=true`), de tipo `General`, enlazada solo desde `Person.note_list` de la persona en la punta. El enlace identifica a la persona; no se usan nombres ni IDs escritos en el cuerpo para identificarla. `Note.text.string` ocupa una línea, con el separador literal ` | ` y sin `|` dentro de los valores:

```text
Estado: <estado> | Ámbito: <acto, lugar o unidad e intervalo> | Fuentes y años: <fondo o signatura, serie, años y límites cotejados> | Fecha de cierre: <DD/MM/AAAA> | Motivo: <hecho y condición de reapertura>
Reapertura: <DD/MM/AAAA> | Ámbito: <mismo literal> | Cierre previo: <ID Gramps de la nota> | Motivo: <nuevo localizador o motivo>
```

La reapertura se guarda como una nota nueva. No se edita ni se borra el cierre. Debe corresponder a la misma persona, al mismo ámbito literal y al ID exacto de la nota previa, con fecha no anterior a la del cierre. Si solo se reabre parte del ámbito, se crea una marca nueva para el resto que sigue cerrado.

- `BLOQUEADA-CON-LOCALIZADOR`: la marca acredita el bloqueo, no el envío. Para distinguir «por pedir» (`planned`) de «pedida, sin copia» (`sent` sin copia) se coteja el registro privado de Solicitudes o su `requests.tsv` por **acto, archivo y cota**. No basta que coincida la persona. Sin coincidencia clara, queda «envío no acreditado». `paid` y `answered` no prueban por sí solos que haya llegado el cuerpo.
- `AGOTADA-LIMITE-ARCHIVO`: solo da gris con marca activa y límite acreditado en ese acto, unidad y tramo. La falta de acceso, una solicitud sin respuesta o una búsqueda bloqueada no acreditan un límite de archivo.
- `NEGATIVO-DE-INDICE`: vale únicamente para el índice, la serie, los años y filtros revisados. No agota la consulta de originales, otros fondos, actos o ramas, ni da gris por sí solo.

Ejemplo **inventado**: si la serie de bautismos de Villa Brumazul empieza en 1705 y consta que no cubre 1700–1704, el hueco de ese tramo puede llevar gris, con el motivo «La serie conservada empieza después del tramo». Si se localiza la cota de una copia aún no leída, corresponde revisar el cierre y evaluar la nueva situación; no se da por recibida la copia ni por probada la filiación.

### Antes de usar datos reales

El candidato local `gwt-coverage closed-branches` filtraba a personas no privadas, pero las marcas pueden estar en fichas privadas y en notas privadas. Una salida vacía de ese candidato **no** significa «rama abierta». No se cambia la privacidad para que aparezcan las marcas. Antes de conectarlo al abanico hay que resolver esa incompatibilidad y comprobar, en un entorno privado autorizado, el enlace, el ámbito y la vigencia de cada marca. No se vuelcan notas, nombres, IDs, citas ni localizadores privados a GitHub. La guía y sus pruebas públicas solo usan ejemplos inventados.
