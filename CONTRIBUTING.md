# Contributing to gramps-web-toolkit

Thanks for helping. This page says where new work goes, what its tests must prove, and how a pull request should look. The commands to run the tests and build the docs are in the development guide: https://github.com/GeiserX/gramps-web-toolkit/blob/main/docs/development.md

## Where a new capability goes

Most new work fits an existing tool. Put it where the table says, and open an issue first if it fits nowhere.

| You want to add | It goes in |
|---|---|
| A finding that should fail a gate | A new check kind in `gwt-check`, with an error planted for it in `gwt-check selftest` |
| A report that never fails anything | A `gwt-check` subcommand (tree audits, documented as never setting the exit code) or a `gwt-report` subcommand (family and research reports) |
| A new source of research tasks | A new kind in `gwt-leads`, or a new input to its priority score |
| Search history (what was searched, where, with what result) | Calls to the `gwt-ledger` functions (`read_rows`, `find`, `add_row`), not a new file format |
| A change to the tree | A new `gwt-apply` op. Never a CSV or a sheet for a person to fill in and type back |
| A rule several tools share (who counts as living, which events are vital, date reading, name folding) | The shared core, `core/gwt_core/rules.py`. Standalone tools (`apply/gwt_apply`, `check/gwt_check`) and tools not yet moved keep their own copies; say in the PR which one you followed |
| Words in a particular language (month names, record terms) | The locale table, `core/gwt_core/locales/<lang>.toml`. No language regex inside a tool |
| A new top-level tool | Open an issue first, so we agree it is not a mode of an existing tool |

## Tests must be able to fail

A test that passes whether or not the code works proves nothing. So:

- Every rule a doc states with *never*, *only* or *unless* has a test for it.
- Add a row to `<pkg>/mutants.txt` (or `<pkg>/mutants.d/<name>.txt`), and CI removes the guard for you to prove the test fails.
- For packages without a mutant list, show the test failing in the PR with its guard removed: delete or invert the line that enforces the rule, run the test, paste the red output, then put the line back.
- A new check kind gets an error planted in the self-test; the suite already fails when a check has none.

## Pull requests

- One concern per pull request. A fix and a refactor are two pull requests.
- No stacked pull requests. Each one starts from `main` and stands alone, so it can be reviewed and merged in any order.
- Commits and titles follow Conventional Commits. The title says why the change matters, not a list of files.
- Behaviour that changes updates the tool's page under `docs/` in the same pull request.
- Every change reaches `main` with green CI. Do not force push a branch someone is reviewing.

## Privacy

Family trees hold real people, many of them alive. The rules:

- Examples, fixtures and test data are invented. No real people's names from anyone's tree, no real case numbers, tree ids, hostnames, IP addresses, accounts or email addresses.
- Public records, such as a published gazette page or parish entry, are fine with their source.
- Never commit a secret, a certificate or a configuration file with credentials.
- Logs and screenshots in issues follow the same rules: replace names and ids before posting.

Security problems go through the security policy, never a public issue: https://github.com/GeiserX/gramps-web-toolkit/blob/main/SECURITY.md

The toolkit is licensed GPL-3.0-or-later. By contributing you agree your work is released under that licence.
