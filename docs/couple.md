---
title: "How are two people related? Kinship check: gwt-couple"
description: "Get the closest relation, common ancestors and inbreeding coefficient for two people, or list every couple in the tree that shares an ancestor."
---

# gwt-couple

Kinship between two people, or between the spouses of every family. Offline, on a `gwt-check` dump; it never writes to Gramps.

```bash
gwt-check dump tree.json
gwt-couple couple tree.json I0010 I0011
gwt-couple couples tree.json --csv
gwt-couple couples tree.json --every
```

For a pair it prints the closest relation in Spanish by default, English with `--lang en`, the lowest common ancestors with the generations from each person, and the inbreeding coefficient a child of the two would have.

- Relation: siblings, half siblings (one shared parent), direct line, uncle/niece line, or cousins of degree k with r generations removed (first cousins are degree 1, two generations from the shared grandparents). It is read from the closest common ancestor. Cousins who share only one ancestor at that level (not a couple) are half cousins. A person against themselves is an error, not a couple.
- Coefficient: the kinship coefficient, an exact fraction and a percent (siblings 1/4, first cousins 1/16, half siblings 1/8). It counts every line, so it includes collapse that the closest ancestor alone would hide.
- Only birth relations are followed, as in `gwt-collapse`. The first birth father and the first birth mother are each found on their own, over all the families a person is a child of. So a birth mother from a later family still counts toward the relation and the coefficient.

`couples` goes through every family with both spouses and lists those with a common ancestor, the closest kin first. `--every` adds the unrelated couples. `--csv` gives one row per pair with the columns family, a, a_name, b, b_name, degree, removed, relation_en, relation_es, common_ancestors (`id:generations from a/generations from b`), coefficient and percent. A summary goes to stderr.

Exit code 2: a file that is not a dump, an unknown person, or a person who is their own ancestor.
