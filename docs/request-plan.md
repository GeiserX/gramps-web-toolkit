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

### Checked cases (optional)

Start with the unannotated report to copy its exact `key`. A UTF-8 TSV (tab-delimited) has these six named columns; blank fields are allowed unless required to support a status. Example is invented:

```tsv
key	custodian	to	route	reference	reviewed_through
birth:I0042	Archivo de Ejemplo	archivo@example.org	mail	Libro X, folio 17v	2026-12-13
```

- `route`: `mail` for a checked email route, `wait` to hold for an existing thread or batch, `review` when the owner needs to decide (for example, cost), `blocked` when the route must not be used. Check the actual institution, address and holdings first, applying the local [`gwt-ruta`](ruta.md) policy where available. A catalogue hint or indexed name is not a verified route or reference.
- `reference`: the checked locator for this act, not a date guessed from the tree, a series name alone, or an identifier lifted from an unverified index. Open searches with no checked locator stay for review rather than becoming new candidates automatically.
- `reviewed_through`: date through which someone checked the relevant actual sent mail and threads across the accounts, previous recipient addresses and other channels used for that case. Leave blank if incomplete. A candidate requires this date to match today (or `--as-of` for an explicit historical run). The export alone, even empty, does not attest to anything. Later export entries to the archive address or its organisation domain require another look. The tool does not know if an export is current or whether a past recipient is an alias.
- Unknown or stale case keys, duplicate case rows and unreadable or malformed required input produce no list. Check stale rows against the latest report; an act now cited may have dropped out of it.

### Requests already made

`--sent` accepts the [mailcheck](ledger.md#before-sending-gwt-mailcheck) formats: tab- or comma-separated tables, a list of JSON objects, or one JSON object per line. A table needs destination, subject, message ID and sent date columns. Each row must have the same number of cells as its header. Ambiguous columns such as both `tema` and `topic`, invalid quoting and malformed rows are refused with exit 2 and no plan. The optional topic column can be omitted entirely or explicitly blank on a row. A row needs a real message ID, recipient and sent date. Example with one invented request and an orientation email (the `orientacion` value is not an act tag):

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
| `wait`, `review`, `blocked` | The specified route rule applies; no new request. |
| `unresolved-couple`, `unverified-route`, `unverified-reference`, `unverified-history` | The list lacks the stated check; do not treat this as an unrequested act ready for mail. |
