---
title: "Track unproven relatives in a family tree: gwt-hipotesis"
description: "List the people tagged as hypotheses with their evidence, write the change list that adds new ones, and promote one when its act confirms it."
---

# gwt-hipotesis: hypotheses as first-class citizens of the tree

A hypothesis is a person who MIGHT be a relative: a reviewed change list tags it (default tag `Hipotesis`, change it with `--etiqueta`), with a Research note saying the evidence and which act would confirm or refute it, and leaves it unlinked. `gwt-hipotesis` lists them with their evidence, writes the change list that loads them, and writes the one that promotes a confirmed one to a fact. Nothing here decides identity: a hypothesis stays a guess until its act is read, and a reviewer decides whether to apply the changes.

```bash
gwt-hipotesis listar --dump DUMP [--etiqueta Hipotesis] [--json]
gwt-hipotesis cargar CANDIDATOS.tsv --ruling R [--etiqueta Hipotesis] > hipotesis.jsonl
gwt-hipotesis promover --persona I0042 --acta REF --motivo "..." --ruling R [--etiqueta Hipotesis] > promocion.jsonl
```

All three commands take `--etiqueta`. Its spaces at the ends are trimmed, as gwt-apply trims them, so the three always name the same tag. A blank tag exits 2.

`listar` reads a plain or gzipped (`.gz`) gwt-check dump (or a gwt-apply snapshot, whose singular capitalized keys it also takes) and prints every tagged person: Gramps ID, name, the years of their own birth, baptism and death, evidence notes and the act that would settle it, read from the note's `Acta que confirmaría:` line (the convention `cargar` writes). A Witness or Godparent reference is someone else's event, so its year is not shown. Two flags: `SIN-NOTA` (no nonblank attached note at all; any nonblank note, including a General note with no evidence, suppresses this flag, so its absence does not prove evidence exists) and `ENLAZADA-COMO-PADRE` (tagged but in a parent role, against the convention). Exit 0 when it lists one, 1 when none, 2 on bad input.

`cargar` reads a TSV with header and columns `first_name`, `surname`, `gender`, `evidencia`, `acta_que_confirma`, and writes the gwt-apply change list loading each row as a hypothesis: `add_person` with the tag, then a `Research` note on it with the evidence and the act that would settle it. Each key includes the row number and a short hash of the row values (not the file name). Different rows in separate files with the same person name do not share a key, and running the same file again gives the same keys, but identical rows at the same position in two different files produce the same key.

Supply at least one name part and both evidence fields for each candidate. Gender takes `M`, `F`, `U` or a blank for unknown. An invalid row rejects the whole input with exit 2 and no change list.

`promover` writes the change list that turns a confirmed hypothesis into a fact: `remove_tag` with `expect: present` (a person who already lost the tag is a conflict, never a silent pass) and a `Research` note "Confirmada por <acta>: <motivo>". Linking as a child and raising citation confidence require separate review (`link_child`, `update_child_ref confirm_probable`, `update_citation`), and the tool says so on stderr.

Before loading a hypothesis around a known person, check the ledger (`gwt-ledger check --person ...`): what was already searched for them, where, when and what came of it, so the same search is never paid twice. Offline: `listar` prints plain text by default or one indented JSON object with `--json`, while `cargar` and `promover` write JSONL; the tool never touches the tree or the network.
