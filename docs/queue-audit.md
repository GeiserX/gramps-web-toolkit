---
title: "Find broken or stale tasks in a research queue file"
description: "Audit a gwt-queue file without changing it: duplicate ids, lapsed claims, old blocked tasks, missing prerequisites and tasks that wait in a loop."
---

# Queue audit

`queue/gwt_queue_audit.py` is an offline, read-only audit of a `gwt_queue` TSV file. It reports problems and
suggests what a person might review. It never changes the queue.

```
python3 queue/gwt_queue_audit.py --queue cola.tsv [--stale-days 14] [--format json|tsv] \
    [--json-out report.json] [--tsv-out report.tsv]
```

The queue path defaults to `$GWT_QUEUE`, then `./cola.tsv`, as in `gwt-queue`. Exit status: `0` no findings,
`1` findings, `2` the queue could not be read. The report files must not be the queue file.

## Read-only guarantee

The queue is opened for reading only: no lock file, no rewrite, no reopening of expired claims, no
reordering, no completing. Standard library only, no network. Every finding has `review_only: true` and a
`suggested_action` starting with `REVIEW ONLY:`; nothing is applied.

## Checks

| code | severity | meaning |
|---|---|---|
| `schema-header` | error | header missing or different from the `gwt_queue` columns |
| `schema-columns` | error | row does not have 19 columns |
| `schema-value` | error | status/kind/result outside the allowed words; priority/tries not integers; bad ISO instants |
| `id-missing` / `id-format` | error / info | empty id; id not `q<number>` |
| `id-duplicate` | error | the same id on several rows |
| `id-collision` | warning | ids that differ only by case or spaces |
| `dedupe-collision` | warning | one `dedupe_key` on several open/claimed rows |
| `stale-blocked` | warning | done as `blocked`/`denied` for at least `--stale-days` (or undated) |
| `stale-claim` | warning | claimed with a lapsed or missing lease (reported only, not reopened) |
| `done-state` | error | done without result or valid `done_at`, holding a token/lease, `done_at` in the future or before `claimed_at`, no recorded try |
| `open-state` | warning | open/claimed/failed row holding done-only fields, or claimed without token |
| `provenance` | warning | empty `source` or `person_key`; `hit` without `evidence` |
| `prereq-missing` / `prereq-self` | error | prerequisite id not in the queue; task waits on itself |
| `prereq-cycle` | error | tasks wait on each other (one finding per member row) |

## Prerequisites

The queue has no prerequisite column. By convention a row lists them in `note` as `needs:q1,q2`
(`after:` and `prereq:` also work). Separate IDs with commas. Spaces around commas are allowed,
but whitespace without a comma ends the list. For example, `needs:q1 private` records one
prerequisite and keeps `private` as a privacy flag.

## Source and private flags

`source` is echoed as found. A row is `private` when its note contains the word `private` or its source
starts with `private`; the flag is echoed in every finding. Messages never quote query, evidence or note
text, so a private row leaks nothing beyond id, line, status and source.

## Output

JSON: `queue`, `read_only`, `rows`, `stale_days`, `summary` (`findings`, `by_severity`, `by_code`) and
`findings`, each with `finding`, `code`, `severity`, `task_id`, `line`, `status`, `source`, `private`,
`message`, `review_only`, `suggested_action`.

TSV: header line, then one line per finding with columns `finding severity code task_id line status source
private message review_only suggested_action` (booleans as `yes`/`no`).

Writing `--json-out` and `--tsv-out`: both reports are written to temp files first, then renamed into
place. If a rename fails, the files already replaced are restored from a snapshot taken beforehand
(best effort). This is not a global transaction: if the process dies (kill, power loss) between two
renames, or a restore itself fails, one report may be new and the other old.

## Tests

`python3 -m unittest queue/test_queue_audit.py` — synthetic rows only, written to temporary files.

## Revisar búsquedas de un original que ya podría estar citado

`gwt-queue-audit cited-events --queue cola.tsv --cut corte-privado.json` compara
la cola local con un corte de **un solo árbol** que preparó quien revisó sus
citas. Solo propone revisar tareas abiertas de tipo `search` cuyo objetivo
explícito sea localizar el original. Exige que coincidan exactamente el ID opaco
del evento y su tipo, y que el corte declare una cita del original ya leído con
su SHA-256. Que alguien figure con el mismo nombre o que haya una pista de índice
no basta. Si el encuentro se marcó `disputed`, no se sugiere aunque haya una
mención de original leído. Nunca reasigna, aparca ni cierra la tarea.

El corte se refiere a los bytes exactos de un TSV local, no a una cola que podría
haber cambiado. Usa `observed_at` y `valid_until` en UTC, en formato
`YYYY-MM-DDTHH:MM:SSZ`, con una duración positiva de hasta una hora. Si la cola
cambia, o el corte está vencido o viene del futuro, no devuelve sugerencias.
Revisa de nuevo el estado y la evidencia antes de decidir por tu cuenta.

Ejemplo sintético de estructura. Las dos huellas son marcadores de ejemplo;
para un uso real conserva las huellas de los bytes efectivamente cotejados.

```json
{
  "version": 1,
  "observed_at": "2031-02-03T10:10:00Z",
  "valid_until": "2031-02-03T10:20:00Z",
  "queue_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
  "assignments": [{"id":"q1","event_id":"event-a","event_type":"marriage","goal":"locate-original"}],
  "citations": [{"event_id":"event-a","event_type":"marriage","phase":"original-read",
                 "original_sha256":"1111111111111111111111111111111111111111111111111111111111111111"}]
}
```

- Los identificadores de tarea tienen el formato `q` y hasta 9 cifras; los de
  evento son claves opacas de hasta 64 caracteres ASCII en minúscula,
  incluyendo letras, números, guiones y guiones bajos. Conserva la misma clave
  solo para el mismo evento. Si cualquier ID declara tipos contradictorios
  entre las asignaciones o las citas, se rechaza todo el corte. Tipos: `birth`, `baptism`, `marriage`, `death`, `burial`.
- `goal` distingue `locate-original`, `verify-original` y `other`. Una nueva
  lectura o una comprobación distinta no se marcan como duplicadas.
- `phase` distingue `original-read`, `index-only`, `unverified` y `disputed`.
  Solo `original-read` lleva huella, las demás usan `null`. La declaración
  la hace quien cotejó la cita; el programa no obtiene ni verifica los bytes
  del original ni lee Gramps. No infiere coincidencias por nombres.
- Admite hasta 4.096 asignaciones y 4.096 citas y un JSON de hasta 1 MiB. No
  admite nombres duplicados dentro de objetos JSON ni dos asignaciones para
  la misma tarea. Una entrada inválida o ilegible devuelve 2 sin resultados.

Salida 1 significa que hay candidatos a revisar o que el corte no corresponde
al TSV o al instante; el campo `state` distingue el caso. Salida 0 significa
corte vigente sin candidatos, no que no exista el original. Los recuentos
separan búsqueda sin asignación, objetivo distinto y evento sin coincidencia.
La salida solo muestra los IDs de tareas candidatas, el estado y los recuentos,
sin rutas, fuentes ni huellas. Conserva la entrada y la salida reales en privado.
La auditoría no crea lock, escribe la cola, hace consultas ni cambia Gramps.
