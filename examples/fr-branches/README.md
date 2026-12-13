# fr-branches (example)

A read-only worksheet for the French branches of a tree. It takes the `gwt-leads --format json` output and keeps the gaps whose record sits in France. It groups them by first surname and says which French register holds each record:

- before 1793: the parish register (baptêmes, mariages, sépultures);
- from 1793: the état civil act, and the tables décennales of its decade (1793-1802, 1803-1812, ...).

```sh
gwt-check dump tree.json
gwt-leads tree.json --archives builtin:fr --format json > leads.jsonl
python3 gwt_fr_branches.py tree.json leads.jsonl --ledger ledger.tsv > fr-branches.md
```

The order, the priority and the archive come from `gwt-leads`. This script adds no score of its own. A leads line that is valid JSON but not an object exits 2 and names its line number. A line that is not valid JSON also exits 2, but its message gives the line as 1, because each line is decoded on its own.

- **France:** a place is in France when one of its levels has one of the names that the shipped catalogue gives France (`leads/archives/FR.tsv`).
- **Ledger:** with `--ledger`, a person with a live search in that `gwt-ledger` file is left out (a missing ledger path exits 2). A voided search does not count.
- **Privacy:** a private person, a person with a private primary name or surname, or a person who may be living by the shared rule (`gwt_core.rules.possibly_living`), is always held back. This is true even when `gwt-leads` ran with `--include-living`. Their ids go to stderr, never their names. Private events and private event references never supply dates or places.

The script never calls a site and never writes to the tree. The worksheet names people from your tree, so keep it as private as the dump.

The test builds an invented tree, runs the real `gwt-leads` on it and checks the worksheet:

```sh
python3 -m pytest -q test_fr_branches.py
```
