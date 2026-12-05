# changelog.d

One file per change, so two pull requests never edit the same line of `CHANGELOG.md`.

Add `changelog.d/<short-name>.<kind>.md` where `<kind>` is `added`, `changed`, `fixed` or `change-lists`. The file holds one bullet, written as in `CHANGELOG.md` (with or without the leading `- `). Example: `changelog.d/gwt-sheet.added.md`.

Before a release, run `python3 changelog.d/assemble.py --write`. It puts every fragment under the matching heading of `## [Unreleased]` in `CHANGELOG.md` and deletes the fragment files. Without `--write` it only prints the result. A pull request may still edit `CHANGELOG.md` by hand.
