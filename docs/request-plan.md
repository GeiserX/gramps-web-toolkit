---
title: "Plan which records to request from archives: gwt-request-plan"
description: "Join missing acts, archive hints, checked cases and sent mail into one private list, so you see what to request, what is waiting and what is blocked."
---

# gwt-request-plan

One private, offline list for planning archive requests. It does not open a mailbox or a website, edit Gramps, write to any input, draft a message or send one. Keep inputs and output outside the repository. Output includes tree identifiers, checked references and message IDs. It is **not** safe to publish or share simply because it omits names, email addresses, message subjects and catalogue URLs.

```sh
gwt report missing-acts dump.json.gz --root I0001 > gaps.json
gwt-leads --root I0001 --archives builtin:es,fr,xx --format json dump.json.gz > leads.jsonl
gwt-request-plan gaps.json --leads leads.jsonl
# After checking the route and correspondence, enrich the same plan:
gwt-request-plan gaps.json --leads leads.jsonl --cases cases.tsv --sent sent.tsv
```

Use the same tree and snapshot for both reports, and keep one private set of cases and correspondences per tree. IDs can coincide across trees. Use only reports produced from an authorized dump. Do not enable private-person output when generating the inputs. The planner receives reports, not the tree, and cannot verify their provenance, privacy filters, or which tree produced them. The tool joins by exact event kind and tree ID, never by surname, approximate date, shared archive domain or subject. It keeps the source report's meaning: missing from this tree as a cited act, not necessarily missing from the archive or unseen by the researcher. The optional [catalogue](archives.md) only suggests series and access, not a verified custodian, folio or permission. It does not suggest marriage custody. A couple with only one recorded member stays unresolved. Multiple slots for the same pair collapse to one tree gap; review separately if the same pair had more than one marriage.

### Separate hypothesis inventories

If a private inventory contains only unconfirmed family hypotheses, keep it in a separate input file. Set `relationship_status` to `hypothesis_unconfirmed` at the top level and on every person and couple. Do not combine it with the standard `missing-acts` inventory. Missing, inconsistent or unrecognized relationship markers in a marked inventory make the planner return exit 2 without a plan. A normal inventory without markers keeps its existing format.

The plan repeats the fixed marker at the top level and on each request row; `--counts-only` repeats it at the top level. It does not copy private notes or free-text labels from the inventory. A request already made for a hypothesis does not confirm kinship. These counts describe hypotheses, not confirmed ancestors, and they are not permission to share the output or send mail.

### Checked cases (optional)

Start with the unannotated report to copy its exact `key`. A UTF-8 TSV (tab-delimited) has six required columns and the optional `reference_kind` column; blank fields are allowed unless required to support a status. Example is invented:

```tsv
key	custodian	to	route	reference	reviewed_through	reference_kind
birth:I0042	Archivo de Ejemplo	archivo@example.org	mail	Libro X, folio 17v	2026-12-13	act
```

- `route`: `mail` for a checked email route, `wait` to hold for an existing thread or batch, `review` when the owner needs to decide (for example, cost), `blocked` when the route must not be used. Check the actual institution, address and holdings first, applying the local [`gwt-ruta`](ruta.md) policy where available. A catalogue hint or indexed name is not a verified route or reference.
- `reference`: the locator or lead to review. Set `reference_kind` to `act` only after confirming it identifies this act, in the right jurisdiction, with a date supported by the evidence. An index entry is `index`; an archive unit, series, book or folder without this act located inside it is `unit`. Leave the kind blank when unverified. The tool does not infer a kind or verify that a locator is correct. Existing tables without `reference_kind` still load, but their references do not make new candidates until classified. An exact prior request still counts.
- `reviewed_through`: date through which someone checked the relevant actual sent mail and threads across the accounts, previous recipient addresses and other channels used for that case. Leave blank if incomplete. A candidate requires this date to match today (or `--as-of` for an explicit historical run). The export alone, even empty, does not attest to anything. Later export entries to the archive address or its organisation domain require another look. The tool does not know if an export is current or whether a past recipient is an alias.
- Unknown or stale case keys, duplicate case rows and unreadable or malformed required input produce no list. Check stale rows against the latest report; an act now cited may have dropped out of it.

### Requests already made

`--sent` accepts the [mailcheck](ledger.md#before-sending-gwt-mailcheck) formats: tab- or comma-separated tables, a list of JSON objects, or one JSON object per line. A table needs destination, subject, message ID and sent date columns. Each row must have the same number of cells as its header. Ambiguous columns such as both `tema` and `topic`, invalid quoting and malformed rows are refused with exit 2 and no plan. The optional topic column can be omitted entirely or explicitly blank on a row. A row needs a real message ID, recipient and sent date. For CSV or TSV cells, surrounding ASCII spaces are trimmed so a padded ID counts as the same prior request. Tabs, newlines and other control characters in an ID are rejected even at the edges. All other ID characters are kept exactly as exported, including case and forms such as `<request-42@example.org>`. Blank IDs and IDs with any remaining whitespace are rejected. JSON IDs are not trimmed. Gramps IDs may contain accented letters and are matched exactly, without removing accents. Example with one invented request and an orientation email (the `orientacion` value is not an act tag):

```tsv
destino	asunto	id_gmail	fecha	tema
archivo@example.org	Solicitud de acta	m123	2026-12-12	acta/birth:I0042
archivo@example.org	Horario de sala	m124	2026-12-12	orientacion
```

`--as-of` sets the reference date for the report. An exact tag dated later is not evidence that the act was already requested on that date. If it is the only exact hit, the row stays `unverified-history` rather than becoming a new candidate. A same-day or earlier tagged request still counts; later related mail remains a cue to recheck unconfirmed rows.

Use `topic`/`tema` equal to `acta/<key>` **only after opening the real sent message and checking that this exact act was requested**. Mark a request regardless of whether it is pending, answered or delivered. For an email that requested multiple acts, use one annotated row per checked act with the same message ID. Do not reuse an older label from a different tree or turn a question about opening hours, access or catalogue coverage into a request tag. The `acta/` prefix is reserved: malformed keys are refused even in JSON. A valid key not in the current inventory is allowed, for example for an act since cited in the tree. The join deliberately treats address, domain, reference and subject by themselves as insufficient; related-mail counts are review cues. Continue to use `gwt-mailcheck` before any authorized send.

| Status | Meaning |
|---|---|
| `already-requested` | At least one manually tagged sent message for that exact act; do not start a duplicate. An existing restriction remains visible as `route`. |
| `candidate-for-review` | Checked mail route, locator and explicit history review, and no exact sent entry in the supplied data. A person still decides whether to prepare a request. |
| `index-only`, `unit-only` | A lead is recorded, but it does not locate the act. No new candidate. |
| `wait`, `review`, `blocked` | The specified route rule applies; no new request. |
| `unresolved-couple`, `unverified-route`, `unverified-reference`, `unverified-history` | The list lacks the stated check; do not treat this as an unrequested act ready for mail. |

### Counts for planning

Add `--counts-only` to print the same report's total and counts by status without keys, references, custodians or mail IDs. It still checks every input: a malformed history gives exit 2 and no counts or rows. The counts are from the supplied snapshot and are not permission to share private results or send requests.

Negative control with invented data: take the valid sent-table example above and add an extra tab before `acta/birth:I0042` without adding a header column. With that file, rerun the same command (with or without `--counts-only`). Expect exit 2 and no stdout. Do not modify the live sent-mail export to run this check.

## Vías alternativas para actas de Chile

```sh
gwt-request-plan --chile-routes
```

Esta consulta sin conexión no admite otros argumentos. No lee un volcado ni abre
un trámite. Las fichas separan el respaldo público (`respaldo_publico`) del estado
de un caso concreto (`no_verificado`). Una norma histórica, la mención en una
sentencia y un trámite publicado por su prestador son evidencias diferentes.

| Vía | Qué comprobar primero | Qué no prueba |
|---|---|---|
| Otro ejemplar de la inscripción | La [ley de 1884, arts. 2, 6 y 12](https://www.bcn.cl/leychile/navegar?idNorma=266290) estableció tres ejemplares. Comprueba tipo de acta, año, circunscripción histórica, libro y número de inscripción; no confundir el número con folio o imagen. Luego confirma si sobrevive otro ejemplar, signatura, custodio actual y canal de acceso. El [fondo histórico del Registro Civil](https://www.monumentos.gob.cl/monumentos/monumentos-historicos/documentos-emitidos-entre-los-anos-1885-y-1981-contenidos-en-el) orienta, no identifica un tomo particular. | No des por hecha la custodia de hoy ni traslades la convención A/B del [reglamento de 1930, art. 65](https://www.bcn.cl/leychile/Navegar?idNorma=5627&idParte=8499677&idVersion=1993-06-01) a libros sujetos a la ley de 1884. Otro ejemplar no es una inscripción independiente. |
| Certificado de primera filiación | La [sentencia, considerando cuarto](https://www.pjud.cl/prensa-y-comunicaciones/getRulingNew/68909) describe un certificado basado en el primer documento de identificación, que puede orientar hacia la inscripción de nacimiento si hay expediente. Comprueba con el Registro Civil quién puede solicitarlo, qué acreditación necesita, coste vigente y canal. | No garantiza que exista expediente, que lo pueda pedir un descendiente o que se expida desde el extranjero. No sustituye el acta literal. No usar Transparencia como atajo para obtenerlo. |
| Localizador de sepultación | El [Cementerio Municipal Sara Braun (Punta Arenas)](https://cementeriosarabraun.cl/certificados/) publica un certificado de sepultación. Partir de un indicio de entierro allí, y comprobar requisitos y forma de solicitar y retirar. | La ficha no acredita cobertura individual ni atención a distancia. El documento acredita el entierro que identifica, no la fecha de defunción ni la filiación. |

**Registrar y seguir sin duplicar.** Guarda estas vías como `finding` de tipo `texto`,
es decir, `indicio`. El ledger reserva `registro-civil-cl-orientacion` y
`cementerio-sara-braun-orientacion` para esto: solo admiten `texto` y no se pueden
confirmar con un localizador introducido a mano. Los alias y las variantes de
seguimiento que reconoce el registro apuntan al mismo indicio. Si obtienes un acta real, regístrala
a partir de su fuente primaria en una fila aparte. No marques
`hit`, `none`, `reference_kind: act` ni etiquetes un correo `acta/<key>` por descubrir
una vía. Usa el ID de la vía dentro del texto y conserva el localizador y fundamento
concretos en tus notas privadas. Ejemplo sintético; sustituye el ID y la referencia
solo en tu propio ledger privado:

```sh
gwt-ledger --ledger research/privado.tsv finding add --person I9188 --source registro-civil-cl-orientacion \
  --finding 'otro-ejemplar: revisar la referencia privada ejemplo-01' --source-type texto
gwt-ledger --ledger research/privado.tsv finding list --person I9188 --estado indicio
```

Si corresponde una consulta concreta, primero revisa los envíos y el ledger de ese
caso. Usa [orientación oficial](https://www.chileatiende.gob.cl/fichas/110439-consultas-reclamos-felicitaciones-o-sugerencias-ante-el-servicio-de-registro-civil-e-identificacion) para comprobar la vía cuando no esté
clara y aplica las autorizaciones que correspondan fuera de esta herramienta. Para
registrar una consulta efectivamente enviada, usa [`gwt-ledger request`](ledger.md#requests-to-archives)
con su hilo y, si procede, una fecha de seguimiento confirmada; `request due` muestra
lo que toca revisar. Distingue la consulta de orientación de la solicitud de la
inscripción. Si obtienes el acta, registra y coteja esa pieza aparte; no conviertas
el indicio previo en prueba de parentesco.
