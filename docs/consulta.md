# gwt-consulta

Before a search, ask the tree: is this person already there? `gwt-consulta` answers from a [`gwt-check` dump](check.md), offline and read-only. It never reads the server and never fetches an image. Standard library only. Run it as `gwt consulta` once installed, or as `kinship/gwt-consulta` from a clone.

```
gwt-consulta --dump dump.json.gz --persona I0001
gwt-consulta --dump dump.json.gz --apellido Garcia
gwt-consulta --dump dump.json.gz --pareja I0001 I0002
```

- `--persona` prints one card: the name, each event with year and place and the acts it cites (source and page), the parents, the spouses with the wedding, and the children.
- `--apellido` lists who carries a whole surname (accents and case do not matter; `garci` does not match `garcia`), with the birth year.
- `--pareja` prints the two cards, and only when a family in the dump lists them as spouses. For two people who are not, use `--persona` twice.

Exit 0 when something is found, 1 when nothing matches, 2 on a dump or arguments it cannot read.

**Living people.** A person who may be alive (the same rule as [gwt-siblings](siblings.md): no events, or private and deathless, or born in 1900 or later with no death) prints as `ID (posiblemente vivo)`: no name, no events, no year and no relatives. The same goes for a living parent or child inside someone else's card.

**Who gets the dump.** The server agent prepares the dump (`gwt check dump`) and hands it to the agents that need to ask "is this already there?" before they search: the ones that work from padrones, the auditor and the night reader. An agent without a dump asks for one; it does not read the server itself.
