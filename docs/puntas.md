---
title: "Extend a family tree back one more generation"
description: "Work from the last proven couple of a branch: which acts can name their parents, and what must link those people to the tree before you add them."
---

# Working back from the tree tips

A *punta* (tree tip) is the furthest proven couple of a branch: the tree holds them and their children, and no proven parents. Extending the branch one generation means finding who their parents were, and two kinds of acts can name them. This page is the queue discipline for that step; [gwt-siblings](siblings.md) covers the case where the direct person's own baptism cannot be read, and [the research method](spain-research-method.md) covers parish order and coverage.

## The two acts that can name the parents

1. **The couple's own marriage can name both sets of parents.** Look in the bride's parish first, then the groom's, over a window built from the first known child or the couple's ages. The marriage can be earlier or later than the first known birth, so the window is a first sift, not a documentary bound; a year estimated from an age is a search window, never a date.
2. **The baptism of a child can name the grandparents on both sides.** Several children's baptisms can corroborate the same four people, but repetition alone does not make them independent witnesses. The first observed child dates the couple, not their wedding; the marriage can be years earlier.

Whether an act names parents or grandparents at all depends on the era, the parish and the individual act; an act that omits them does not discard the link. Before calling a marriage missing from an index, check the index's declared coverage for that place, record kind and years ([coverage before an index negative](spain-research-method.md#coverage-before-an-index-negative)). A book that cannot be opened is blocked, not a negative ([gwt-books](books.md)).

## Evidence, lead, bridge

Keep three levels apart in the research notes:

- **A lead** is anything not read in the act: an index hit, a folio or ark given by a table, a year estimated from an age. A folio from an index is a locator for the image, not a verified folio.
- **Evidence** is an act read by image and cited (collection, item, image number, ark) for the people it names. An estimated year stays out of the event.
- **A bridge** is what makes the people in the act the same as the people in the tree: the couple named as parents in a baptism is not yet your tip couple. The bridge is a document that connects the already proven descendant to the couple, usually that descendant's own baptism naming the parents, cross-checked on place, chronology and homonyms. Baptisms of other children naming the same grandparents corroborate the bridge; on their own they do not connect the descendant. A homonym exclusion covers only the books, places and years actually read. Until the bridge holds, the grandparents stay a hypothesis and off the direct line. This rule is for new hypotheses: it does not undo filiations already documented in the tree.

## Recording

One queue row per tip couple: both names, the window, the parish and the state of each source (index coverage declared, book open, restricted). Log each swept source in [the ledger](ledger.md) so no index is searched twice, and keep the folio or ark of every index hit as a locator. Record what each act actually proves: the parents it names, the grandparents it names and the bridge check that links them to the tree.

## Example

Invented names. Villaejemplo's baptism books are open by image for 1800-1830; the marriage books are restricted. The tip couple is Pablo Exemple Soler and Martina Exempleshire, whose son Julian, born in 1821, is already documented in the tree. A first sift from Julian's birth year gives a marriage window of 1785-1825, a heuristic with a wide margin and not a documentary bound: the marriage can be earlier or later than the first known birth. Julian's own baptism names his parents Pablo and Martina and four grandparents. That act is the bridge: it connects the documented child to the couple, and it holds after cross-checking place (Julian was baptized in Villaejemplo, like the couple's other children), chronology (his birth fits the sequence of the couple's children) and homonyms (no other Pablo Exemple Soler × Martina Exempleshire couple appears in the Villaejemplo baptism books of 1800-1830, the books actually read). The baptisms of two more of their children name the same four grandparents and corroborate the act, but on their own they would not connect Julian to the couple. The grandparents now join the direct line; until the bridge was read, they stayed a hypothesis. The marriage itself stays a lead until its own act is read by image.

## Offline review of the one-parent cases

`gwt-leads puntas` lists a narrower kind of *punta* for rechecking: someone who is a child or grandchild of a registered direct ancestor of the chosen root and has exactly one recorded birth parent. The root and the direct ancestors themselves are not rows; an unrelated collateral line or a great-grandchild is not in scope. If two paths reach the same person, they appear once at the shortest distance. The command takes a local dump and a current scope file supplied by the person coordinating the review:

```sh
gwt-leads puntas snapshot.json.gz --root I900 --scope review-scope.json
```

The scope file contains only IDs and review dispositions. Example with invented IDs:

```json
{"schema_version":1,"people":[{"person":"I902","status":"eligible"},{"person":"I903","status":"reserved"}]}
```

Only `eligible` rows can enter the result. `reserved`, `protected`, and omitted IDs stay out. This file records the review scope, not a work reservation; check the current register and custody before assigning any row. The dump and the output stay private.

The birth family must agree on both sides of the link, with explicit `Birth` for every occupied slot and one reciprocal parent link per occupied slot, in a well-formed list. A missing slot is an empty field, not a second named record with an unresolved link. An explicitly private child–family link cannot establish an anchor or a candidate. Competing families, dangling links and ambiguous relations are not promoted to candidates. Only an omitted privacy flag or the boolean `false` is public, on an object, link or typed value. The birth relation, vital role, event type and structured date must also pass this check when wrapped. A private primary event reference holds the row, even when its target is public. A missing role on a native event reference is Primary; a selected birth or death reference that is not usable holds the person rather than falling back to another old event. The chosen root and other private people can connect paths inside the local review through otherwise public, reciprocal birth links. Their IDs, vital evidence and parent roles never appear in a result. A malformed privacy flag cannot be used as an anchor. The report omits rows with a private recorded parent and anyone without a consistent, historical set of their own vital events. A recent birth or baptism, contradictory dates, private vital evidence or a date it cannot compare safely holds the row. `--living-after YEAR` can make the default cutoff (this year minus 100) stricter, never more permissive. Only exact or partial Gregorian dates contribute in this report. A link from the person's own birth or baptism to a unique visible citation with a unique visible source is a cue to reconcile existing reading evidence (`review-own-cited-act`), not proof of what the text says. `own-citation-not-verified` is neutral: the structural row remains when citation or source metadata is unresolvable or private, without exposing which case occurred. IDs duplicated anywhere in the input cannot establish this cue, even if a duplicate row has an unusable handle. That is not an instruction to search, nor a claim that an act is missing. This report neither checks images nor establishes the second parent's identity. It has no write, portal, or queue-import step.

## Reviewing direct ancestors offline

`gwt-leads puntas direct` lists direct ancestors from a local dump or snapshot. It does not select collateral relatives, touch the tree, or infer any parents. A private root can anchor the traversal but never appears in the report. Every traversed parent link must be a public reciprocal birth link; a hidden, missing, ambiguous or malformed link cannot count as an empty slot.

```sh
gwt-leads puntas direct tree-dump.json --root I900 --scope direct-scope.json --originals checked-originals.json
```

The scope is the same local positive list as for collateral review. The report lists only eligible, public ancestors with either one documented birth link (`single-recorded-birth-parent`) or a reciprocal family in the dump with two explicitly empty slots (`explicitly-open-filiation`). No recorded family is not evidence of an open filiation. A person must have an own birth or baptism whose latest possible date was more than 100 years ago, or a dated, documented death, burial or cremation verified against the actual act of that person. A public citation alone is not death evidence. Private, conflicting or unclear vital evidence cannot justify inclusion.

`--originals` is optional. In this local file, attest access only after checking the actual original (for example, the exact baptism image), not a search result, index or catalogue. Example with invented IDs:

```json
{"schema_version": 1, "originals": [{"person": "I901", "citation": "C901", "access": "original-checked"}]}
```

The command does not open or certify the original independently. It checks that the entry resolves to a unique public citation and source on the person's own birth, baptism or christening. Only then does it put that candidate first; otherwise it marks access `not-verified`. Within each level of access, candidates are ordered by closest generation, then ID. JSON and `--format tsv` rows show only public ID, generation, reason and access status. No root ID, names, notes, sources, citations, extracts or routes are printed. Keep the input and report local, subject to the usual sharing rules.

Un resultado vacío significa «0 candidatos elegibles», no «0 huecos en el árbol». En JSON, `summary.eligible_candidates` cuenta solo las filas devueltas y `summary.tree_gaps` es siempre `not-assessed`. El TSV conserva sus columnas; cuando no hay filas, el aviso va a stderr, separado de la tabla. No se cuentan, muestran ni caracterizan los huecos excluidos. Para revisar el árbol entero hace falta un censo autorizado aparte.

For the documented-death exception, use `--deaths FILE`. The local reviewer must check that the act names the same person and actually establishes death, before writing an attestation. The event and citation must both be unique and public and bound to that person; an event handle reused by another person or by a family, or a citation used by another event, cannot establish the exception. Without that file, only the age rule is applied. Example with invented IDs:

```json
{"schema_version": 1, "deaths": [{"person": "I901", "event": "E901", "citation": "C910", "evidence": "own-death-checked"}]}
```
