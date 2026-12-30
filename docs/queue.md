---
title: "Share research tasks between agents: gwt-queue"
description: "Keep pending genealogy searches in one file, hand them to agents one at a time with a lease, and reopen the tasks that a stopped agent dropped."
---

# gwt-queue

[gwt-ledger](ledger.md) remembers what was already searched. Nothing remembered what comes **next**: each lane picked its own targets, the planner's priorities lived in a brief nobody else could read, and a lane that died mid-task took its claimed work to the grave. `gwt-queue` is one TSV file that holds the pending research tasks, hands them out to lanes one at a time, and reopens the ones a dead lane dropped.

Standard library only, Python 3.8 or newer. Run it as `queue/gwt-queue` (symlink it onto your `PATH` if you like) or `python3 queue/gwt_queue.py`.

## The file

One row per task, tab-separated, with a header line:

| column | meaning |
|---|---|
| `id` | `q1`, `q2`, ... short enough to name in a brief |
| `person_key` | slug of the person to research (or a tree id) |
| `person_label` | readable name |
| `kind` | `search` (one source, one query), `sweep` (one person, every source), `verify` (check a claim against its source), `followup` (act on a hit) |
| `source` | slug of where: `familysearch`, `gaceta`, `ad33`; empty for a sweep |
| `query` | the search, normalized like the ledger does |
| `priority` | integer, higher goes first; suggested: 100 direct ancestor, 50 their sibling, 10 collateral |
| `status` | `open`, `claimed`, `done`, `failed`, `parked` (set by `seed-books`) |
| `lane`, `claimed_at` | who holds it and since when |
| `done_at`, `result`, `evidence` | how it ended; `result` uses the ledger's words: `hit`, `none`, `partial`, `blocked`, `denied` |
| `tries` | attempts so far: a claim adds one, a `release` gives it back, so it counts the attempts that ran |
| `next_at` | not claimable before this instant (a back-off or a cool-down) |
| `note` | free text: why it waits, what a hit should trigger |
| `token` | the claim's fencing token, new on every `claim`; `renew`, `done`, `fail` and `release` must present it |
| `lease_until` | when the claim runs out unless `renew` pushes it out; set by `claim --lease-minutes` (default 120) |
| `dedupe_key` | optional: when set, `--dedupe` matches on this instead of person, kind, source and query |

The queue path comes from `--queue`, else `$GWT_QUEUE`, else `./cola.tsv` in the current directory. Times are UTC; a value with no zone is read as UTC.

Keep the file untracked, and on one host. Successful writing commands replace it whole under a local `flock`, which does not hold across git clones or across machines. A refused command (exit 2) leaves an existing queue file unchanged and does not create a new queue TSV; it may still create the parent directory and sidecar lock. Before an ordinary save, the existing file must have the queue header and no non-empty extra cells. An unreadable file, a different header, or data beyond the declared columns is refused before a task changes. Blank padding and a UTF-8 byte order mark do not prevent a save.

## The loop

A planner (a person, a judge, or `gwt-leads`) seeds the queue. Every lane then loops:

```bash
while row=$(gwt-queue claim --lane lane-2); do
    id=$(cut -f1 <<<"$row"); token=$(cut -f17 <<<"$row")
    # ... run the task, write the evidence file; on a long task, now and then:
    gwt-queue renew --id "$id" --token "$token"
    gwt-queue done --id "$id" --token "$token" --result hit --evidence hits/ana-peiro-fs.txt
done
```

- `claim` takes the highest-priority task that is open and due (at equal priority the older one, `q2` before `q10`), marks it yours with a lease, and prints the row. Column 17 is the claim's token. Exit 1 means nothing is due: `next` says whether that is for good or only for a while.
- `renew` pushes the lease out again. A lane on a task longer than its lease must renew, or the task reopens under it.
- A `claim` with nothing due does not rewrite the queue unless it recovered an expired claim. It still checks under the same local lock and returns 1. A matching claim or an expired-claim recovery is saved as before.
- `done` works only on a task that is `claimed` under your token. A lane whose claim went stale and was handed to another lane holds a dead token: its `done`, `fail` and `release` are refused (exit 2) and change nothing. `fail` and `release` follow the same rule, so a finished task is never reopened. `done` closes the task with a result and the evidence file. Mirror the row into `gwt-ledger` so the negative (or the hit) is never searched twice: the queue tracks the work, the ledger tracks the search.
- `fail` is for an attempt that ran and could not finish: a site block mid-search, a missing login. The task reopens with a back-off of `--backoff-minutes` (default 60) per attempt so far. After `--max-tries` attempts (a top-level option, default 5) it becomes `failed` and waits for a person to read it.
- `release` is only for "nothing ran": the gate was paused, the lane is shutting down before it searched. It reopens the task and gives the try back. `--retry-after MINUTES` keeps it unclaimable for a while, so a lane that keeps finding the gate paused does not re-claim the same task at once. Anything that touched the source must `fail` instead.
- `claim --kind KIND` and `claim --source SOURCE` take only tasks of that kind or for that source, so a lane signed in to one site claims only that site's work.
- `report` is the open-leads list: what is due now, by priority (the first 20; `--limit N` for more), then how much waits and how much failed. Read it at the start of a round; the judge reads it too.
- `next` answers the lane that has just been told nothing is due, with the same `--kind` and `--source` filters as `claim`: `now <n> - -` when n tasks are claimable right now, `wait 0 <iso> <seconds>` with the earliest instant an open task of this lane becomes claimable (a `next-at` cool-down, a `fail` back-off) and how long that is, or `empty 0 - -` when no task of this lane is open at all. A lane sleeps exactly that long, or leaves for good, instead of polling in a loop or stopping while work is still coming.
- `list` prints the rows, filtered with `--status`, `--person`, `--lane` and `--result` (the rows closed with that result, for example `blocked` or `denied`). A blocked or denied row stays in that list for good: `add --dedupe` re-seeds the task as a new row, so the old row is still listed after the new one found something. Check `list --person KEY` before redoing a search by hand.

Two lanes never receive the same task: writing commands run under an exclusive lock on `<queue>.lock`, and successful queue updates replace the queue file atomically (temp file, fsync, rename), so a crash leaves the old queue or the new one, never a half-written file. Keep the `.lock` file next to the queue; do not delete it while lanes run. A lane that dies holding a claim loses it when the claim's own lease runs out: the next `claim`, `report` or `stats` reopens the task. The lease is stored on the row, so no caller can revoke a live claim early. The dead attempt keeps its try, so a task that kills every lane that takes it parks as `failed` after `--max-tries`, like one that keeps failing, and shows up in `report` and `stats`.

For a narrowly reviewed lead, `add --dedupe --keep-existing` admits a new task but leaves a match's existing query, note, label, priority and status intact, including on an open row. For a normal per-gap key, a legacy grouped task for the same person, task kind and source also keeps its place. The same normalized query for that person, kind and source is not added under a new key. These checks run under the queue lock. This option does not read the search ledger. By itself `--keep-existing` is refused.

## Antes de repartir una lectura: principal y suplente

`gwt-queue ready-pair corte.json` lee un corte JSON local preparado por quien
coordina. No lee ni escribe la cola TSV. Tampoco comprueba accesos, reserva
turnos ni reintenta tareas. Ejemplo enteramente ficticio:

```json
{
  "schema_version": 1,
  "observed_at": "2031-01-10T10:00:00Z",
  "valid_until": "2031-01-10T10:10:00Z",
  "candidates": [
    {"id": "q11", "priority": 110, "state": "blocked", "unit_key": "unit-a", "dependencies": ["access-a"], "dependencies_complete": true},
    {"id": "q12", "priority": 90, "state": "ready", "unit_key": "unit-b", "dependencies": ["access-b", "venue-b"], "dependencies_complete": true},
    {"id": "q13", "priority": 80, "state": "ready", "unit_key": "unit-c", "dependencies": ["access-b"], "dependencies_complete": true},
    {"id": "q14", "priority": 70, "state": "ready", "unit_key": "unit-d", "dependencies": ["access-d"], "dependencies_complete": true}
  ]
}
```

Dentro de la ventana del ejemplo sugiere `q12` y un solo suplente, `q14`. `q13` depende del mismo acceso que
`q12`. El orden del corte desempata prioridades. Una unidad marcada `blocked`
o `claimed` no vuelve a sugerirse aunque otra fila la marque `ready`; una fila
`claimed` también excluye candidatas que comparten sus dependencias. Las filas
`unverified` o `closed` no se sugieren. Los recuentos reflejan las anotaciones
recibidas por fila antes de aplicar estos filtros; bloqueo no significa búsqueda
negativa. Sin candidatas compatibles, el identificador correspondiente es `null`.

Marca `ready` solo tras comprobar el localizador, el acceso y las reservas
pertinentes. Usa la misma clave de unidad para todo localizador que lleve al
mismo material y una clave opaca por dependencia real compartida (cuenta,
sede, colección u otro recurso). Anota aparte qué permitiría retomar una
unidad bloqueada y actualiza el corte solo con esa evidencia. Etiquetas
distintas no prueban independencia si omitiste un recurso compartido. La
sugerencia no concede acceso ni equivale a `claim`.

Para planificar varias lecturas a la vez, usa `gwt-queue ready-pair corte.json
--parallel 5`. El tamaño permitido es de 1 a 5. En este modo, la salida cambia
`primary` y `backup` por `requested` y `suggested`: un máximo de N IDs, sin
repetir unidades ni dependencias entre las lecturas sugeridas. Se mantienen los
filtros de vigencia, reservas y dependencias completas. El comando prioriza de
mayor a menor y conserva el orden del corte cuando hay empate. No cambia una
sugerencia de mayor prioridad para llenar más puestos. Una lista corta no
significa que falten navegadores ni demuestra que otra combinación sea
imposible. Son sugerencias para revalidar, no ocupación, reserva ni lectura
iniciada. Sin `--parallel` la salida de principal y suplente no cambia.

Registra en `observed_at` la hora UTC en que cotejaste el acceso y las reservas,
y en `valid_until` su vencimiento, como `YYYY-MM-DDTHH:MM:SSZ`. El plazo es
positivo y no puede exceder una hora. El vencimiento es excluyente. Sin horas
válidas el comando devuelve 2; si el corte está vencido o es futuro, devuelve
su estado y los dos IDs como `null`. No recalcula permisos. Revalida acceso y
reserva justo antes de usar `claim`, también con un corte vigente.

Una fila `ready` requiere `dependencies_complete: true` y una lista no vacía
para ser elegible. Una lista parcial, vacía o sin confirmación explícita se
cuenta en `incomplete_ready` sin quitar de la selección a las otras filas
completas. Si existe una fila `claimed` incompleta, el comando no propone ningún
turno: no puede excluir interferencias desconocidas (`incomplete_claimed`).

El corte admite hasta 4.096 filas, 512 KiB de JSON UTF-8 y prioridades enteras
de 0 a 1000. Usa IDs `q` + entero positivo de hasta 9 cifras y claves opacas de
hasta 64 caracteres en minúsculas, con letras ASCII, números, guiones o guiones
bajos, sin valores como `unknown`. El máximo es 64 dependencias distintas por
fila. No se permiten campos o IDs duplicados, ni dos declaraciones completas
con ámbitos de acceso distintos para la misma unidad. Ante un corte inválido o ilegible, no imprime
resultados y devuelve 2. Con un corte válido devuelve 0 aunque no haya selección.
La salida solo incluye IDs de tareas, estado del corte y recuentos. Conserva
los cortes y salidas reales en privado.

## Reservar la tarea y el recurso juntos

Para el lote coordinado, quien mantiene el reparto indica una tarea exacta, su
unidad y **todos** sus recursos compartidos en un JSON privado. Usa la misma
clave opaca para la misma unidad, y la misma clave de recurso para una cuenta,
un turno o cualquier otra exclusión que no se debe duplicar. No escribas
nombres, credenciales, localizadores ni URL. Ejemplo ficticio:

```json
{"id":"q8","unit_key":"unit-a","resource_keys":["account-x","desk-y"],"complete":true,
 "request_id":"00112233445566778899aabbccddeeff"}
```

Para cada intento independiente usa un `request_id` aleatorio distinto de 32
dígitos hexadecimales. Conserva el mismo archivo privado y el carril hasta
obtener el recibo; no cambies el identificador al comprobar un resultado dudoso.

```sh
gwt-queue claim --lane research-a --lease-minutes 8 --reserve-file reserva-privada.json
```

Bajo el lock habitual del TSV se confirma que la tarea exacta siga abierta y
que ni la unidad ni los recursos estén ya reservados; se asignan juntos en una
sola sustitución del archivo. No hace falta un registro nuevo. El token de la
columna 17 es opaco y vincula la reserva a la reclamación. Pásalo íntegro a
`renew`, `done`, `fail` o `release`. El turno dura entre uno y diez minutos;
para renovar una reserva viva indica de nuevo `--lease-minutes` en ese intervalo.
Un `release` devuelve el intento solo si nada se ejecutó. La caducidad recupera
recursos y tarea juntos, pero conserva el intento consumido y niega el token
vencido. Deja de usar el recurso antes del vencimiento si no tienes renovación.

Salida 1: la tarea exacta no está disponible o algún recurso está ocupado; no se
adjudica otra tarea, no se toma parte de la reserva ni se cobra un intento al
solicitante. Salida 2: declaración incompleta o estado incompatible (por
ejemplo, una reclamación viva sin ámbito de recursos conocido). Un `claim`
normal tampoco abre una tarea nueva mientras haya reclamaciones reservadas.
Los cambios de recuperación de reclamaciones ya vencidas son independientes.

Salida 3: el resultado de guardado es incierto o esa petición ya tiene una
reserva viva sin reconciliar. No abras el recurso ni reintentes la adjudicación
hasta saber qué quedó guardado. Relee la misma petición y el mismo carril:

```sh
gwt-queue claim --lane research-a --reserve-file reserva-privada.json --reconcile-reservation
```

Reconciliar no toma ni renueva nada. Devuelve 0 y el mismo recibo solo si la
fila sigue viva, coinciden la tarea, el carril, la petición y los recursos, y
se confirma la sincronización del directorio. Devuelve 1 si puede constatar
que esa petición no tiene reserva viva, 2 si no coincide con lo guardado, o 3
si no puede comprobarlo. Con 2 o 3 no uses el recurso ni vuelvas a reclamar por
otra vía; requiere revisión o esperar su caducidad. Un fallo antes del reemplazo
no da un recibo. Si el reemplazo ya ocurrió y falla la sincronización, el programa
compara el estado esperado bajo lock antes de intentar confirmarla otra vez;
si no puede acreditarlo no presupone que no hubo cambios. El recibo y su TSV
siguen siendo privados.


No usar con lectores anteriores, rutas de cola distintas, otros hosts o actores
que actúen sin esta cola. La exclusión solo vale para participantes coordinados
que usen la misma cola local y el mismo inventario de claves. Este comando no
abre navegador ni constituye permiso. Se mantienen la reserva operativa del
lector cuando proceda y las comprobaciones de `gwt-gate` antes de reclamar y
antes de una solicitud no cacheada; si hay pausa o no se obtiene el turno,
no abras el recurso. La sugerencia `ready-pair` y su piloto no llaman a este
comando automáticamente.

## Seeding

`add` one task (`--person`, `--label`, `--kind`, `--source`, `--query`, `--priority`, `--note`, `--next-at` for a task not claimable before that instant, `--dedupe-key`), or many with `--jsonl FILE` (`-` for stdin): one JSON object per line with `person` and any of `label`, `kind`, `source`, `query`, `priority`, `note`, `next_at` and `dedupe_key`. A batch runs under one lock and one write, and a bad line stops it before any queue row is written. JSONL priorities reject floats (including `2.0`), booleans and empty strings rather than truncating or coercing them. Integers and integer strings such as `"+5"` are accepted, as with `--priority`. Input read from `--jsonl -` leaves the caller's stdin open.

A JSONL batch reads the queue once, including dedupe checks, rather than once per line.

`--dedupe` skips a task that is already queued, running or done: the same `dedupe_key` when either side has one, else the same person, kind, source and query. A done task counts only when its search ran (`hit`, `none`, `partial` or `out-of-coverage`, the results [gwt-ledger](ledger.md#results) counts as done); one closed as `blocked`, `denied`, `restricted`, `paid`, `in-person` or `unproven` does not stop a re-seed. A `failed` match is skipped too, unless `--retry-failed` is given. On an open match the new label, query, note and priority replace the old ones, so a re-seed carries the latest picture.

```bash
gwt-queue add --person "Ana Peiró Toledo" --label "Ana Peiró Toledo" \
    --kind sweep --priority 100 --note "direct line, round 31" --dedupe
```

`--dedupe` only knows this queue. A search logged in [gwt-ledger](ledger.md) from outside the queue is not seen, so check the ledger before a lane runs a task.

Keep the queue next to the ledger: `buscado.tsv` says what was searched, `cola.tsv` says what is still to do.

## Seeding from the books log

[gwt-books](books.md) knows how much of each book is indexed. `seed-books` turns that picture into work: one task per book that still has views without their acts recorded, the least recorded book first.

```bash
gwt-queue seed-books --log libros.tsv            # one sweep task per unfinished book
gwt-queue seed-books --log libros.tsv --kind search
```

The priority is the share of views still without acts, in percent: 100 for a book with nothing recorded, down to 1 for a book one view short, so `claim` hands out the most unfinished book first. The note carries the counts and the image span (`1/3 views with acts; images 10..12`), and the `dedupe_key` identifies the exact book and its pending image set. An open task is refreshed in place; a claimed task is left unchanged, even if more images appear. After completion, the same pending set stays deduplicated; a changed set can be queued. If the log instead shows a completed or genuinely failed set while another task is open, the command parks the open row as `parked` for review without changing its key or claiming a search ran. Only `seed-books` reopens a system-parked row, and only when that exact pending image set returns without a completed result, genuine failure, or active claim for the book. A real `failed` row is not reopened automatically. A claimed row stays intact. A seed snapshot cannot establish that the entire book is covered. Output contains only counts after a successful save, never task fields or claim tokens. The log must have the canonical `book, image, date, note, seen, acts, priest` TSV header. Invalid arguments, input and queue access errors omit values and local paths. Log and queue must be different files, including aliases; an existing destination must have the queue header. Keep them in a trusted directory. All existing queue rows must have exactly the declared number of columns and unique canonical task IDs (`q` and a positive decimal integer without leading zeroes), including historical rows. IDs with whitespace are refused rather than cleaned. A no-op leaves the queue untouched; changes use a new exclusive temporary file, preserve the mode of an existing queue, and honor the process umask on creation. Expired claims are reconciled only for books in the supplied cut and keep their consumed attempt. One existing claim wins across both key formats and other open rows are parked; two active claims for a book in the log cause the command to refuse the cut without rewriting the queue. Legacy `book:<name>` open or claimed tasks still prevent a duplicate live task. A completed legacy row has no saved pending image set, so it cannot prove that the current set was already assigned and does not suppress a new task. A book explicitly present with no pending images gets no new task, and its open rows are parked for review. Claimed rows and books not present in the log are left alone. A cut that has nothing to assign or park exits 1. This is not a finding of archival coverage. A log line without a book or with an image that is not a number is refused, exit 2.

## gwt-lease: one browser, many lanes

The queue says what to search; several lanes then want the same browser at once. A site warns or an account gets flagged when five agents pile onto it, so `gwt-lease` hands out at most five browser turns of ten minutes each, by priority: `direct` ancestors first, then `blocked` lines, then `collateral`, then `sweep` work.

```bash
gwt-lease request --lane searcher-1 --priority direct --task "Villaejemplo marriages 1780-1799"
# exit 0: your turn, ten minutes. 3: paused. 4: pool full, retry in 150s
gwt-lease check --lane searcher-1     # 0 keep working, 5 release now, 4 still waiting
gwt-lease release --lane searcher-1
gwt-lease pause --minutes 30          # a site warned: refuse every request for 30 minutes
gwt-lease resume
gwt-lease status
```

When the pool is full, a waiting request of higher priority than the lowest seated lane marks that seat `yield`; the lane's next `check` exits 5 and the lane should release early. Sweep work never marks anyone. A seat past its ten minutes is dropped on the next command, so a dead lane never holds the pool; a waiter not heard from for five minutes is dropped the same way. A pause is a lock, not a queue: a shorter pause never shortens a longer one, and `resume` clears it.

The state is one JSON file: `--dir`, else `$GWT_LEASES`, else `./leases`. Run the lanes under the same local OS user. Use a private, trusted directory whose contents and path cannot be changed by other users. Do not use a directory shared for writing. Every command rewrites the state under a local flock. It fetches nothing and opens nothing: it only hands out turns.

### Reservation consistency

A waiting lane reserves at most one seat to yield; a repeated check does not reserve another. A reservation clears if the waiting lane releases it, expires, or a seat becomes free. Pausing clears yield marks; resuming considers only live waiters and seats. The state is checked before and after each command under the same lock. An unreadable, invalid or ambiguous file is not replaced. The state, lock and temporary files are owner-only; errors omit paths and saved data. Existing waits without a separate arrival time keep their original place. These local reservations do not change site access rules or polling limits. Adapted from Sergio Fernández’s [GeiserX #300](https://github.com/GeiserX/gramps-web-toolkit/pull/300).

## A promised deliverable

A crop or a transcription promised to someone is a task too, so it has a state and shows in `report` until it is done:

```bash
gwt-queue add --person I0001 --kind followup --source deliverable --label "crop of the DEMO baptism"
```

`claim` it when you start, `done` when it is delivered.
