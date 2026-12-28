---
title: "Look up a person or surname in a tree dump: gwt-consulta"
description: "Print one person's card with the acts it cites, list everyone with a surname, show a couple, or see how someone relates to the root, offline."
---

# gwt-consulta

Before a search, ask the tree: is this person already there? `gwt-consulta` answers from a [`gwt-check` dump](check.md), offline and read-only. It never reads the server and never fetches an image. Standard library only. Run it as `gwt consulta` once installed, or as `kinship/gwt-consulta` from a clone.

```
gwt-consulta --dump dump.json.gz --persona I0001
gwt-consulta --dump dump.json.gz --apellido Garcia [--variantes variantes.json]
gwt-consulta --dump dump.json.gz --pareja I0001 I0002
gwt-consulta --dump dump.json.gz --ancestro I0001 [--raiz P000001]
gwt-consulta --dump dump.json.gz --homonimos ["Ana Inventada"]
```

- `--persona` prints one card: the name, each event with year and place and the acts it cites (source and page), the parents, the spouses with the wedding, and the children.
- `--apellido` lists who carries a whole surname (accents and case do not matter; `garci` does not match `garcia`), with the birth year. `--variantes variantes.json` reads a local JSON object of surname to spellings, the same format as [`gwt-fsindex --variantes`](fsindex.md): `{"Sefra": ["Siefre", "Zefra"]}`. A search for `Sefra` then also lists people with any listed spelling (the table key ignores case and accents; each spelling is still matched as a whole surname). A surname missing from the table matches exactly as before, and a living person still prints only the mark. A table that is not an object of lists of strings, or cannot be read, exits 2, and so does `--variantes` without `--apellido`. Keep your table outside the repository.
- `--pareja` prints the two cards, and only when a family in the dump lists them as spouses. For two people who are not, use `--persona` twice.
- `--homonimos` is the check to run before naming somebody in a report: with a name, everybody whose full name has all its words; without one, every full name two or more people carry. Each person gets years, birth place, parents and spouses. The possibly living show only as `ID (posiblemente vivo)`, and a name only they carry is not listed. It decides nothing about identity. Exit 1 when there is nothing to list.
- `--ancestro` says how a person relates to the root (`--raiz`, default `P000001`): `DIRECTO` for an ancestor, `COLATERAL` for someone who shares an ancestor with the root, `DESCENDIENTE` for someone below it, `RAIZ` for the root itself, `SIN CONEXION` (exit 1) when no ancestor is shared. It prints the chain of families from the root, for example `R0001 > F1 > I0002 > F2 > I0004`. For a collateral the chain goes up to the nearest shared ancestor and down to the person. A person who may be alive prints only the mark, and one inside a chain is marked in place.

Exit 0 when something is found, 1 when nothing matches, 2 on a dump or arguments it cannot read.

**Living people.** A person who may be alive (the same rule as [gwt-siblings](siblings.md): no events, or private and deathless, or born in 1900 or later with no death) prints as `ID (posiblemente vivo)`: no name, no events, no year and no relatives. The same goes for a living parent or child inside someone else's card.

**Who gets the dump.** The server agent prepares the dump (`gwt check dump`) and hands it to the agents that need to ask "is this already there?" before they search: the ones that work from padrones, the auditor and the night reader. An agent without a dump asks for one; it does not read the server itself.

Para reunir perfiles, parentesco y estado de actas de una lista en una sola consulta local, usa [`gwt-check ficha`](check.md#ficha-directos-colaterales).
