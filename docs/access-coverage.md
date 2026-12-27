---
title: "Check which parish register years are online: gwt-access"
description: "Turn a local table of access notes into a year-by-year report for one parish: online, restricted, not digitised, unknown or in conflict."
---

# Parish/year access coverage

`gwt-access coverage` reports access assertions supplied in an explicit local TSV.
It reads that file only, does not load the archive access map, fetch references,
contact services, create a missing input, or write a report file. The existing
`--map`, `set`, `show`, `list`, `plan`, and `corpus` behavior is unchanged.

```sh
python3 -B access/gwt_access.py coverage supplied.tsv \
  --parish 'Saint Test' --type baptisms --year-from 1799 --year-to 1803
```

The TSV must have exactly these eight unique column names, in any order. Every
cell must be present and contain non-whitespace text. UTF-8 and standard TSV
quoting are supported. A header-only file is valid and produces unknown years.

| Column | Meaning |
| --- | --- |
| `archive` | Archive/source identity, preserved verbatim. |
| `parish` | Exact parish name. |
| `record_type` | Exact record type, such as `baptisms`. |
| `year_from` | First included year, four ASCII digits, 1000–2100. |
| `year_to` | Last included year, four ASCII digits, 1000–2100; must be at least `year_from`. |
| `status` | Exactly `online`, `restricted`, `not_digitised`, or `unknown`. |
| `evidence_ref` | Explicit nonempty source reference: e.g. a local inventory identifier, citation, or URL. Opaque text; never opened or fetched. |
| `checked` | Supplied valid calendar date, exactly `YYYY-MM-DD`. Preserved without freshness ranking. |

Synthetic example (the separators below are literal tabs):

```tsv
archive	parish	record_type	year_from	year_to	status	evidence_ref	checked
Archive A	Saint Test	baptisms	1800	1801	online	local:inventory/7	2020-02-29
Archive B	Saint Test	baptisms	1801	1802	restricted	local:catalogue/9	2025-01-01
Archive A	Saint Test	baptisms	1803	1803	not_digitised	local:inventory/10	2020-02-29
```

Parish and record type match literally, including case, accents, and whitespace.
There is no alias, substring, geographic, or record-type expansion. Year bounds
are inclusive. Queries require both bounds, within 1000–2100, and a maximum of
500 included years. This fixed domain bounds parish-register queries; it does
not claim coverage outside that domain. Source ranges use the same year domain
and may exceed the query span; they are preserved rather than clipped.

The command emits one JSON object on stdout, with sorted keys, two-space
indentation, UTF-8 text and a final newline. Schema version 1 has `schema_version`,
`parish`, `record_type`, `year_from`, `year_to`, and `years`. Each ascending year
entry contains `year`, `status`, `statuses`, and `sources`:

- No matching assertions: `status: "unknown"`, `statuses: []`, `sources: []`.
- One distinct supplied status: that status, with every supporting assertion.
- Multiple distinct supplied statuses: `status: "conflict"`, with all distinct
  statuses sorted lexically and every assertion retained. An explicit `unknown`
  alongside `online` also conflicts. A later checked date never overrides another
  assertion, even from the same archive.

Each source contains all eight input fields, with year bounds represented as
integers. Sources sort lexically by the documented column sequence, using integer
years. Only identical eight-field assertions are deduplicated. Input order,
column order and repeated identical rows do not affect the report. Distinct
archives, references, dates, ranges or statuses remain distinct, even when the
overall status agrees.

The example yields unknown for 1799, online for 1800, conflict for 1801,
restricted for 1802, and not_digitised for 1803. These are supplied assertions
with their checked dates and provenance, **not automatic claims of current
availability**. Missing entries, viewer settings, CAPTCHA, free text, image
search failures and “not found” results never establish an access status.
Image readability or image-reading negatives are outside this feature.

Success exits 0, including all-unknown results. Missing/unreadable input,
malformed UTF-8/TSV, missing/duplicate/extra columns, incomplete rows, invalid
statuses/dates/ranges and invalid queries exit 2 with a diagnostic on stderr
and no partial JSON. Every row is validated, including rows outside the query.
The Python function `coverage_report(path, parish, record_type, year_from,
year_to)` returns the same object; bounds must be actual integers (not booleans,
floats or numeric strings). It raises validation/read errors for callers to handle.

Local synthetic regressions, including subprocess CLI execution:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s access -p 'test*.py'
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s access -p test_gwt_access.py -k coverage
```

Validation on 2026-11-02: before implementation, the new regressions produced
4 failures and 1 error against the original CLI; all 6 legacy tests passed.
After implementation, all 12 tests passed (6 legacy, 6 coverage), as did the
6-test focused run. Ten in-memory mutants were detected: exclusive range end,
case-folded parish matching, ignored record type, hidden conflicts, online gaps,
discarded provenance, retained duplicates, disabled span limit, invalid calendar
dates, and empty evidence. No mutant files were written. The legacy tests still
emit their existing unclosed-file ResourceWarnings.

## Comprobante de cobertura, búsqueda y lectura

`gwt-access search-receipt --coverage cobertura.tsv --observation registro-privado.json`
reúne la cobertura declarada, el resultado del índice y el estado del original
sin mezclarlos. Reutiliza el mismo TSV de `gwt-access coverage` y el juez de
calidad de `gwt-negative` con rango leído explícito. Ejemplo ficticio de una
consulta sin resultados y cobertura del índice sin comprobar:

```json
{"schema_version":1,"checked":"2031-01-20",
 "scope":{"archive":"Portal-A","dataset":"invented-index","version":null,
          "parish":"Villa Ficticia","record_type":"burial","year_from":1724,"year_to":1726},
 "index":{"state":"zero","control":"unverified"},
 "original":{"state":"not-opened","location":null,"reading_date":null,"negative":null}}
```

- `scope.archive` nombra la fuente de cobertura del índice; junto con `parish`
  y `record_type`, debe coincidir literalmente con el TSV. No presta la cobertura de otra fuente aunque tenga el mismo lugar y año.
  El resumen conserva por año los estados y fechas de sus afirmaciones; esas
  fechas no prueban disponibilidad actual. `dataset` identifica el índice
  concreto y `version` usa `null` cuando no se conoce. La cobertura del TSV
  por archivo no verifica la versión o cobertura del índice por sí sola.
- `index.state` admite `not-checked`, `blocked`, `zero`, `hits`. Declara
  `same-scope-verified` en `control` solo después de comprobar por separado el
  mismo índice, lugar, tipo y periodo; en otro caso usa `unverified`. Un cero
  sin ese control conserva `zero-coverage-unverified`. Con control sigue siendo
  `zero-index-only`, nunca ausencia del acta.
- `original.state` distingue `not-opened` (sin original vinculado), `located`
  (localizado sin abrir), `blocked`, `opened` y `read`. Para un original
  identificado, da `location` con `archive`, `parish`, `record_type`, `year_from`,
  `year_to` y `register`: el lugar y tipo deben coincidir literalmente con la
  consulta y el tramo atribuido debe estar dentro de sus años. `location.archive`
  nombra al custodio del original y puede ser distinto de `scope.archive`, por
  ejemplo una pista en el índice ficticio Portal-A y su registro en el archivo
  ficticio Custodio-B. La cobertura sigue correspondiendo a Portal-A. Para
  `read`, `reading_date` debe ser una fecha real no posterior al comprobante;
  en otros estados vale `null`.
- En `read`, opcionalmente da `negative` como `{ "location": ..., "row": ... }`
  con el ámbito del original que consta en la revisión y una fila de
  [gwt-negative](negative.md), incluido `rango_leido`. Si ese ámbito no es
  idéntico al del original, o difieren `registro` o `fecha`, no se emite un
  comprobante parcial. No inventes el ámbito de la fila para conseguir una
  coincidencia. Se cotejan declaraciones locales: solo se califica el rango
  de lectura declarado, no se verifica la identidad archivística ni se
  confirma que no exista el acta.

Salida 0 significa que pudo leer los insumos locales, no que el fondo esté
cubierto. Salida 2 indica entrada inválida/ilegible, sin salida parcial. No hace
consultas web, no cambia cobertura, cola, diario ni Gramps. No imprime nombres,
fuentes, consultas, rutas ni referencias: conserva fichero y recibo en privado.

## Copias listas para leer (`ready`)

```sh
gwt access ready --coverage coverage.tsv --queue queue.tsv --evidence evidence.tsv --targets targets.tsv
```

También puedes usar el ejecutable directo `gwt-access ready`, con las mismas opciones.

`targets.tsv` define cada diana por separado de la copia: `task`, `commune`, `parish` (la parroquia histórica), `record_type`, `year_from`, `year_to`. Usa la misma identificación literal en los dos ficheros tras comprobarla en el catálogo o encabezado. Un municipio puede incluir varias parroquias; coincidir en `commune` no basta. El campo `scope_match` muestra por separado comuna, parroquia y tipo.

Columnas de `evidence.tsv`: `task`, `archive`, `parish`, `record_type`, `year_from`, `year_to`, `book`, `level`, `locator_kind`, `first`, `last`, `checked` (`AAAA-MM-DD`), `evidence_ref`, `commune`, `shelfmark`, `permalink`, `first_unread`, `rubric`, `resume`.

- Da el tipo y tramo **efectivos** vistos en esta copia, no el nombre general del libro ni lo que promete el inventario. Si hay un hueco, divide la cobertura; una fila no debe declarar continuidad a través de ese hueco. Solo sale lista si cubre todo el tramo pedido. El cruce temporal de esta versión tiene precisión de año.
- Anota una cota del archivo (`shelfmark`), un permalink de la copia (`permalink`), o ambos. `locator_kind` es `image` o `folio`; `first` y `last` acotan el tramo abierto. Si son folios, ambos llevan cara explícita (`12r`, `14v`); un número sin cara se rechaza. En `first_unread` pon la vista o folio con cara de la primera rúbrica del tramo aún sin lectura de cuerpo, separada del primer punto de la copia. En `rubric` pon el encabezado que la sitúa. Usa `rubric-confirmed-unread` cuando se haya podido situar; si solo es un salto para buscar el encabezado, marca `bounded-jump`. Ese salto no se da por listo.
- Una fila `access` requiere apertura de la copia. `index`, `inventory` y `restriction` quedan pendientes, incluso con cota. No se deduce acceso de un índice ni se invalida una apertura por faltar cobertura en el mapa. Sí se retiene si el mapa muestra restricción, falta de digitalización o contradicción en el tramo pedido, o si otra fila restringe esa misma copia en el tramo solicitado. Una fila con cota y permalink declara que ambos identifican la misma copia. La restricción sigue esos vínculos explícitos dentro del mismo archivo, municipio, parroquia y tipo, incluso por varias filas. No se enlazan por nombre de libro ni por año, y una restricción ajena al tramo solicitado no se propaga a ese tramo.
- Una ficha, miniatura o catálogo visible no comprueba que abra el facsímil. Si la comprobación ordinaria del recurso del visor devolvió HTTP 403, anota `facsimile-forbidden` con el `permalink` exacto de esa ruta y sin rúbrica ni cursor. Si solo falló una vista (o folio con cara), pon `first` y `last` iguales en ese sistema; déjalos vacíos junto con `locator_kind` solo si la entrada al visor de esa copia quedó bloqueada antes de poder precisar una vista. El bloqueo no se extiende al portal ni a otro permalink que sí abre. La cota sola no basta para escoger una ruta cuando hay un bloqueo coincidente; tampoco se deduce la equivalencia entre vista y folio. No es una búsqueda negativa. Retira o revisa la anotación solo con nueva comprobación ordinaria del mismo recurso; el comando no abre enlaces ni reintenta el acceso.
- Si el visor devuelve temporalmente HTTP 503 antes de mostrar el manuscrito, registra `facsimile-unavailable` con esas mismas cotas de ruta o vista, sin rúbrica ni cursor. No es una prohibición ni una lectura: aparta ese recurso de la cola de este corte, conserva las demás copias/vistas y no reintenta ni autoriza un turno. Cambiar los años de la diana no vuelve a abrir un URL exacto fallido en el mismo ámbito; si se sabe qué vista falló, las demás vistas precisas no quedan vetadas. Una signatura sin URL exacto no prueba identidad de la ruta. Solo un nuevo cotejo ordinario del recurso puede retirar esa anotación. Un 403 comprobado se registra por separado.
- Cota, permalink, folio y rúbrica sirven para repartir lectura, no para declarar que dos rutas cuentan como un solo acto. Solo comparte una clave de `original_id` cuando hayas cotejado que las rutas reproducen el mismo asiento físico, con volumen, folio, cara, número de asiento y tipo. Que dos rutas coincidan en municipio, parroquia, año o nombre no acredita esa identidad. Conserva las rutas como referencias alternativas.

El comando solo compara lo declarado en los cuatro TSV locales: no abre enlaces, no lee cuerpos, no cambia reservas y no escribe en el árbol. Una diana, cota o rúbrica no comprobada queda en `not_ready`; eso no demuestra que falte el documento. Las filas `ready` incluyen referencias y el dato pendiente: consérvalos en privado. Las filas `not_ready` solo muestran el ID opaco de la tarea, el motivo y, cuando existen, las banderas de coincidencia de ámbito. Un `next_at` no vacío pero ilegible mantiene la tarea pendiente (`invalid-next-at`), no la ofrece como disponible.

Para un reparto en paralelo, coteja las candidatas con la cola y el diario que
usa el equipo. Tras verificar dependencias y accesos actuales, prepara el corte
revisado para [gwt-queue ready-pair](queue.md#antes-de-repartir-una-lectura-principal-y-suplente)
con `--parallel 5`. La salida de `ready` no es ese corte y no se convierte a
él automáticamente. Dos rutas hacia el mismo material usan la misma clave de
unidad revisada. Una sugerencia o una reserva no prueban lectura. Si se bloquea
una ruta, actualiza el corte con ese bloqueo y revalida la siguiente.

Si se leyó un cuerpo, conserva el comprobante y coteja el asiento antes de
contarlo. Para conciliar duplicados entre portales, usa la proyección local
revisada de `ledger/gwt_round_reconcile.py`; para retomar dentro de una vista,
usa el corte congelado y el cursor revisado de `ledger/gwt_handoff_point.py`.
Un recorte de relevo no cierra una vista; un número de vista no equivale al
folio o al asiento. Si no se lee el folio impreso y se ha cotejado el cursor en
una copia, deja `folio` y `face` en `null`. Solo se admite continuar en la
misma vista y lado de pantalla, en el asiento siguiente. Sirve para relevar la
lectura, no para identificar el asiento físico ni conciliar dos portales. Si
falta la constancia del cursor exacto, no lo inventes.
Las entradas inválidas a `ready` no imprimen rutas, filas ni resultados parciales.

## Dos signaturas, un solo original

Un mismo libro puede estar digitalizado dos veces, con signatura distinta en cada archivo o portal, y entonces el
lector abre dos veces los mismos asientos. `gwt-access ready --same-original copias.tsv` recibe un TSV con cabecera
`group`, `archive`, `shelfmark` y una fila por copia, y marca cada original listo con lo que hace falta para no
repetir: `same_original` dice que otras copias existen, con archivo y signatura, y `same_original_preferred` nombra
la copia que va mas avanzada, que es la que conviene abrir. La copia que va mas avanzada no lleva
`same_original_preferred`, porque es ella.

Lo declara una persona, no lo adivina el programa: un grupo necesita dos copias distintas, una signatura solo puede
estar en un grupo, y un grupo de una sola copia se rechaza (salida 2, sin informe). Sin el fichero, la salida es
exactamente la de antes. El aviso es informativo: no se descarta ninguna fila, porque una copia descartada en
silencio es una lectura que nadie hace.
