---
title: "Keep a map of how to read each archive: gwt-access"
description: "Record each archive's viewer, captcha, downloads and name index in one table, then ask which archives you can read now and which need a letter."
---

# gwt-access

A small map of how each archive can be read, so no lane rediscovers it. One TSV row per archive: kind, viewer (`js`, `pdf`, `images`, `index-only`, `none`), captcha, download, name index, whether they answer a letter, URL, date checked, note, alias (other names for the same archive, `|` between them; `set --alias`). `show`, `plan` and `corpus --into` find a row by its name or an alias, so the open data file name and a short name do not make two rows.

```bash
gwt-access --map access.tsv set "AD41" --kind departmental --viewer js --captcha no --index yes --download yes --alias "Loir-et-Cher"
gwt-access --map access.tsv show AD41
gwt-access --map access.tsv list --captcha no --download yes
gwt-access --map access.tsv plan "AD41,AD37,Boulogne"
```

`set` finds the row by its name or an alias, so setting a short name updates the existing row. It accepts `--kind`, `--viewer`, `--captcha`, `--download`, `--index`, `--writes`, `--url`, `--note` and `--alias` (multiple aliases separated by `|`). An alias that another row already answers to is refused with exit 2, since two rows for one archive would split what lanes record. `set` and `corpus --into` hold a lock (`<map>.lock`) from reading the map to replacing it, and write through a fresh temporary file, so two writers never lose each other's rows. The map keeps the file mode it had. Extra columns in the map are kept. A map with no `archive` column, a row longer than its header, or two rows for one archive is refused with exit 2 instead of rewritten.

`list` filters on `--captcha`, `--viewer`, `--download`, `--writes` and `--index`. `plan` prints one verdict per archive: read now (captcha `no`, and a `js`, `pdf` or `images` viewer or `download yes`), check (captcha not recorded), write for the act, blocked (needs a person), or unknown (never looked at). `set` changes only the fields given and stamps the date. The map path can also come from `GWT_ACCESS`.

Exit 0 on success, 1 when `show` finds no row, 2 on a bad argument, a refused alias or a map that cannot be rewritten safely.

## Importing a corpus

`gwt-access --map access.tsv corpus corpus.csv [--place DEPT] [--type DOCTYPE] [--into]` lists matching rows and adds missing archives. Filter by département with `--place` (as spelled in the file, e.g. `Orne`) and by document type with `--type` (e.g. `'état civil'`, `'matricules militaires'`). Omit `--into` to list them only. The UTF-8 CSV must include `institution`, `type_document`, `lieu`, `periode` and `url_site`. Duplicate columns, incomplete rows or an empty institution cause exit 2 before the map changes.

## Parish and year access coverage

The read-only [`coverage` report](access-coverage.md) maps supplied parish/year assertions to `online`, `restricted`, `not_digitised`, unknown gaps and explicit conflicts, with evidence references and checked dates. It never infers archive availability from a failed image search.
