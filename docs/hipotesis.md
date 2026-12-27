---
title: "Track unproven relatives in a family tree: gwt-hipotesis"
description: "List the people tagged as hypotheses with their evidence, write the change list that adds new ones, and promote one when its act confirms it."
---

# gwt-hipotesis: hypotheses as first-class citizens of the tree

A hypothesis is a person who MIGHT be a relative: the server loads it tagged (default tag `Hipotesis`, change it with `--etiqueta`), with a Research note saying the evidence and which act would confirm or refute it, low confidence and never linked as a parent. `gwt-hipotesis` lists them with their evidence, writes the change list that loads them, and writes the one that promotes a confirmed one to a fact. Nothing here decides identity: a hypothesis stays a guess until its act is read, and only the server agent applies change lists to the tree.

```bash
gwt-hipotesis listar --dump DUMP [--etiqueta Hipotesis] [--json]
gwt-hipotesis cargar CANDIDATOS.tsv --ruling R > hipotesis.jsonl
gwt-hipotesis promover --persona I0042 --acta REF --motivo "..." --ruling R > promocion.jsonl
```

`listar` reads a gwt-check dump (or a gwt-apply snapshot, whose singular capitalized keys it also takes) and prints every tagged person: Gramps ID, name, event years, evidence notes and the act that would settle it, read from the note's `Acta que confirmaría:` line (the convention `cargar` writes). Two flags: `SIN-NOTA` (no evidence note: an ungrounded hypothesis) and `ENLAZADA-COMO-PADRE` (tagged but in a parent role, against the convention). Exit 0 when it lists one, 1 when none, 2 on bad input.

`cargar` reads a TSV with header and columns `first_name`, `surname`, `gender`, `evidencia`, `acta_que_confirma`, and writes the gwt-apply change list loading each row as a hypothesis: `add_person` with the tag, then a `Research` note on it with the evidence and the act that would settle it.
`evidencia` and `acta_que_confirma` must both contain non-whitespace text in every row. Missing or blank text in either field rejects the entire input before writing any JSONL. Duplicate headers, rows with too few or too many fields, and malformed quoting also reject the entire input. An unused column can be empty, but its field must still be present.

`promover` writes the change list that turns a confirmed hypothesis into a fact: `remove_tag` with `expect: present` (a person who already lost the tag is a conflict, never a silent pass) and a `Research` note "Confirmada por <acta>: <motivo>". A blank or whitespace-only `--acta` or `--motivo` is rejected before any plan is written; both fields record a human decision, not an automated verification. Linking as a child and raising citation confidence stay with the server agent (`link_child`, `update_child_ref confirm_probable`, `update_citation`), and the tool says so on stderr.

Before loading a hypothesis around a known person, check the ledger (`gwt-ledger check --person ...`): what was already searched for them, where, when and what came of it, so the same search is never paid twice. Offline: the tool reads the dump or the TSV and writes JSONL; it never touches the tree or the network.
