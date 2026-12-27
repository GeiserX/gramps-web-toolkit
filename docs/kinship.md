---
title: "Label how relatives connect to one person: gwt-kinship"
description: "Read a local JSON graph and mark each person as a direct ancestor, descendant, collateral, in-law or unconnected, with the path to the root."
---

# gwt-kinship

Label relatives of one person in a local JSON graph. The tool prints JSON on standard output. It never updates the tree. Keep the report private because it includes identifiers and can include values from your research notes.

```sh
gwt-kinship graph.json I1
gwt-kinship export.json I1 --gramps
gwt-kinship graph.json I1 --rows facts.json --checks readings.json
```

A small graph for the first command follows.

```json
{
  "people": {"I1": {"parents": "F1"}, "I2": {}},
  "families": {"F1": {"father": "I2", "children": ["I1"], "verified": true}}
}
```

Here I2 is a direct ancestor (`directo`) one generation above I1. The path uses P for father and M for mother. Other labels distinguish the root, descendants, collateral relatives, in-laws and people without a known connection. A confirmed path depends on the recorded verification of the family links. Check the source images before marking a family verified.

With `--gramps`, supply raw person objects in `records` and family objects in `families`. The optional `events` and `tags` arrays provide dates and verification tags. Use the root's Gramps ID.

The optional files contain JSON arrays. For example, a fact row such as `{"id":"I2","field":"birth","value":1800,"state":"verificado"}` appears in the confirmed lists only when the relationship is confirmed too. A reading such as `{"kind":"person","id":"I2","birth":1800,"death":1790}` triggers an age warning under `alertas`.
