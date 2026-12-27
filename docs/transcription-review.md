---
title: "Compare two transcriptions of the same act, word by word"
description: "Compare two independent readings of one record image, field by field, and get a packet of matches, disagreements and unclear words to review."
---

# Transcription review

`acts/gwt_transcription_review.py` compares **two independent transcriptions**
of one act image, entirely offline, and produces a **writer-review packet**.
It runs no OCR/HTR engine, calls no network or paid service, reads only the
JSON file you give it, and writes no tree data.

## Input (JSON)

```json
{
  "image_sha256": "<64 lowercase hex of the image or crop>",
  "crop": "optional free-text description of the crop",
  "transcriptions": [
    {"engine": "name", "version": "optional", "reader": "name or 'none'",
     "fields": {"given_names": "...", "surname": "...", "date": "...",
                "act_type": "...", "father": "...", "mother": "..."}},
    {"engine": "...", "reader": "...", "fields": {}}
  ]
}
```

Exactly two transcriptions are required; `engine`, `reader` and the hash are
mandatory and explicit. Unknown field names are rejected. The hash is recorded,
not checked against any file.

Optional `occupation` compares the literal occupation of the same subject fixed for both readers.
If neither reading supplies the field, existing output is unchanged. Missing or agreeing text
is not a finding or permission to write; review it against the original image first.

## Behaviour

- Each field is split on whitespace and compared token by token, **exactly**:
  case, accents, spelling, digits and date format all count. `9 mars 1771` vs
  `09/03/1771` is a disagreement, not a match. No name, identity or date
  normalisation is done.
- Text is compared after Unicode NFC composition only, so a decomposed `E` + U+0301
  equals a precomposed `É`; `É` vs `E` or `é` is still a disagreement.
- Input is type- and size-checked: engine, reader, version, crop and field values
  must be strings (field values may be null); fields are limited to 2000 characters
  and 300 tokens, metadata to 500 characters, the file to 1,000,000 characters.
  The hash must be fully lowercase hex (no trailing newline). A field of exactly
  300 tokens is accepted; 301 tokens is rejected (in either transcription).
- Per field status: `match`, `disagree`, `missing` (one side empty),
  `uncertain`.
- Differences are `mismatch`, `missing_in_a` or `missing_in_b`, with token
  ranges.
- Tokens such as `[illegible]`, `[unclear]`, `illegible,`, `[...]`, `???`, `…` or any
  token containing `?` (including fullwidth `？`) are listed as uncertain. Two
  outputs sharing the same marker are **not** a match: nobody read the word.
  In given names, surnames and parents' names, `[ilegible]` and `[illisible]`
  are also uncertainty markers. The bracketed spelling is shown as supplied; the
  same words without brackets are not added to the list of markers.
- Original text is always shown unchanged. The only normalisation is whitespace
  splitting and NFC composition; `nfc_recomposed` flags fields where NFC changed
  the text, and the packet `notes` disclose this.
- A reader of `none`, `unknown`, `n/a` and similar placeholders is never a trusted
  identity: two such readers are not reported as "the same reader", and
  `unknown`/`n/a` raises a warning that independence cannot be established.
- Duplicate JSON keys (at any level) are rejected.
- Warnings are raised (never hidden) when both sides share engine and reader, when
  both share the same reader other than `none`, or when the transcriptions are
  identical. Engine/reader identity ignores case, spacing, compatibility forms and
  invisible format characters, so `Human-1 ` and `human-1` count as the same reader.
- The packet always has `"auto_verified": false` and status
  `needs-writer-review`. `auto_verify()` raises `PermissionError`. Even full
  agreement is not verification; two outputs can share the same error.

## Usage

```
python acts/gwt_transcription_review.py input.json [--out packet.json] [--overwrite] [--text]
```

`--text` output includes crop, sources, status counts, warnings, uncertain tokens
and notes, not just the field comparison. Output is fully encoded before any file
is touched, written to a temp file and atomically published. An existing `--out`
file is refused unless `--overwrite` is given. Output that cannot be encoded
(e.g. lone surrogates) or a stdout encoding that cannot represent it exits 2
without truncating anything.

Exit code 2 on malformed input, unwritable output, or when `--out` is the same
file as the input (including via symlink or hard link); the input is never
overwritten.

## Possible future local-engine adapter (not implemented)

A later, separate adapter could run a locally installed engine (see
`docs/ocr-bench.md`) on a crop and emit the input JSON above, filling `engine`
and `version` from the tool itself. It would be optional, would need explicit
user opt-in, and would keep this comparison module free of engine imports. The
review packet and its refusal to auto-verify would not change.

## Limits

This tool makes **no claim about handwriting recognition accuracy** for any
engine or reader, and none has been measured here. It surfaces disagreement and
uncertainty for a human writer to resolve against the image. Tests use
synthetic fixtures only.

## Demonstration

`acts/demo_transcription_review.py` runs the real module on one invented
two-reading fixture (all data synthetic, offline, nothing persisted; temp files
are removed on exit):

```
python3 acts/demo_transcription_review.py
```

Expected result for the base fixture: packet status `needs-writer-review`,
`auto_verified` false, and status counts of **4 disagree, 1 match, 1 uncertain**
(`given_names`, `surname`, `date`, `father` disagree; `act_type` matches;
`mother` is uncertain because both sides carry `[illegible]`). One warning is
raised: the two readers are the same after case/space normalisation of reader
identity.

The demo also checks **5 variants** of that fixture:

1. Same engine and reader on both sides: shared engine/reader warning.
2. Both readers `unknown`: two "not identified" warnings, no "same reader" claim.
3. Reader differing only by an invisible zero-width character: same-reader warning.
4. Identical fields on both sides: identical-transcriptions warning; everything
   matches except the uncertain `mother`.
5. Same text in NFC and decomposed form: no differences, `nfc_recomposed`
   flagged on one side only.

It also exercises the CLI in a temp directory (JSON and `--text` output,
refusal to overwrite, refusal of a symlink alias of the input or a dangling
symlink as `--out`), and asserts the rejections on captured stderr. The demo
shows tool behaviour only; it makes no claim about which reading is correct and
reports no accuracy figure.

## Check who signed, without inferring literacy

`gwt-transcription-review signature-check JSON` records a distinction a reader already checked on the original. It is not handwriting recognition, does not interpret a vague clause, and never edits a packet or a tree. The target takes opaque `act` and `subject` keys. Each observation carries its own exact `act`, `subject`, `evidence`, `kind`, `signer`, `original_checked` and `attribution_verified`.

```json
{
  "schema_version":1,"act":"ACT-1","subject":"SUB-DEMO",
  "observations":[{"act":"ACT-1","subject":"SUB-DEMO","evidence":"EV-1","signer":"OTHER-DEMO",
                   "kind":"proxy","original_checked":true,"attribution_verified":true}]
}
```

The result is `proxy-only`, not a signature or literacy finding for `SUB-DEMO`. `own` requires an explicitly attributed signature by the subject; `proxy` requires an explicitly attributed signature by a distinct person for the subject. For `mark` or `no-signature`, leave `signer` null; the reader must verify the position or clause, not assume that a blank edge is evidence. `unknown`, a different act or person, unchecked evidence, or incompatible attribution does not qualify. Different observations for the same act can coexist and give `review-mixed`; the command does not pick one. Identical repeated evidence counts once and conflicting descriptions of one evidence key are rejected. No person or evidence keys or literal text appear in the output. Valid reports exit 0; malformed inputs exit 2 with no JSON.

## Compare bilingual columns of one checked act

`gwt-transcription-review parallel-columns JSON` groups the corresponding clauses of two visually checked columns. It does not translate, publish or merge the transcriptions, or treat the columns as two originals. Supply `schema_version: 1`, an explicit `paired_verified` flag, and `left` and `right` objects. Each column needs the same opaque `book`, `edition`, `entry` and numbered `image`, its actual `column` (`left` or `right`), its distinct `language`, a `full_column_checked` flag and a `fields` object.

For example, the keys of `fields` may be `act-date`, `father`, `mother`, `spouse`, `birth-place`, `residence`, `occupation` or `margin`. For each role enter `{ "state": "present", "value_id": "DEMO-VALUE" }` only after assigning an opaque comparable key to that reading. Assign the same key only when a human has verified equivalence. Use `not-stated`, `unreadable` or `unchecked` with no value otherwise. A blank or unreadable clause is not an omission unless the relevant column was fully checked and the reader attests `not-stated`.

A checked pair returns each role's comparison cue, such as `only-left`, `review-unread` or `review-difference`, without clause text or person/value identifiers. Unverified pairing, differing scope or repeated sides are `keep-separate`; never join based on matching headings alone. The program reads only the provided file. Valid input returns JSON, exit 0; malformed input exits 2 without JSON.

## Ficha local de resolución de un acta

`gwt-transcription-review resolution FICHA.json` organiza una lectura del cuerpo del
acta. Separa el texto literal y los roles anotados por el lector de sus propuestas
sobre identidad o parentesco. No compara con un árbol, no autentica la lectura y no
convierte una propuesta en hecho. Solo imprime JSON en la salida estándar; no abre
imágenes ni enlaces, no modifica archivos y no publica la ficha. El resultado puede
contener datos privados: guárdalo localmente y no lo incorpores a una exportación pública.

Ejemplo sintético:

```json
{
  "schema_version": 1,
  "acta": {
    "tipo_fuente": "cuerpo-acta",
    "cita": "Libro ficticio de Villazul, vista 3",
    "texto_literal": "Asiste Hugo Zorvalo, padre del novio. Firma Hugo Zorvalo, testigo."
  },
  "roles": [
    {"mencion": "padre", "rol_anotado": "padre del novio", "cita_literal": "Hugo Zorvalo, padre del novio"},
    {"mencion": "testigo", "rol_anotado": "testigo", "cita_literal": "Hugo Zorvalo, testigo"}
  ],
  "inferencias": [
    {
      "propuesta": "El testigo es hermano del novio.",
      "estado": "no-resuelto",
      "menciones": ["testigo"],
      "motivo": "El acta no dice que sea su hermano."
    }
  ]
}
```

Cada mención tiene su propio identificador. La cita literal debe aparecer una sola
vez en el texto y no puede solaparse con otra cita; si el nombre se repite, incluye
palabras cercanas para señalar el pasaje. La validación comprueba la coincidencia del
texto, no si el lector interpretó bien el rol. Cada propuesta lleva un motivo y su
estado: `no-resuelto`, `hipotesis` o `respaldada-por-lector`. Las dos últimas deben
referirse al menos a una mención del acta. El estado de la ficha completa siempre es
`revision-humana` y `identidades_verificadas` siempre es `false`, aunque el lector haya
marcado una propuesta como respaldada. Un índice o una nota marginal no puede entrar
como cuerpo del acta. Una ficha inválida no produce JSON y devuelve código 2.
