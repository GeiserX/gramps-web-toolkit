---
title: "Keep a map of how to read each archive: gwt-access"
description: "Record each archive's viewer, captcha, downloads and name index in one table, then ask which archives you can read now and which need a letter."
---

# gwt-access

A small map of how each archive can be read, so no lane rediscovers it. One TSV row per archive: kind, viewer (`js`, `pdf`, `images`, `index-only`, `none`), captcha, download, name index, whether they answer a letter, URL, date checked, note, alias (other names for the same archive, `|` between them; `set --alias`). `show`, `plan` and `corpus --into` find a row by its name or an alias, so the open data file name and a short name do not make two rows.

```bash
gwt-access --map access.tsv set "AD41" --kind departmental --viewer js --captcha no --index yes
gwt-access --map access.tsv set "AD41" --max-px 2700
gwt-access --map access.tsv show AD41
gwt-access --map access.tsv list --captcha no
gwt-access --map access.tsv plan "AD41,AD37,Boulogne"
```

`plan` prints one verdict per archive: read now (viewer and no captcha), check (captcha not recorded), write for the act, blocked (needs a person), or unknown (never looked at). `set` changes only the fields given and stamps the date. The map path can also come from `GWT_ACCESS`.

Exit 0 on success, 1 when `show` finds no row, 2 on a bad argument.

## Parish and year access coverage

The read-only [`coverage` report](access-coverage.md) maps supplied parish/year assertions to `online`, `restricted`, `not_digitised`, unknown gaps and explicit conflicts, with evidence references and checked dates. It never infers archive availability from a failed image search.

## Look up an earlier shelfmark in a custodian crosswalk

`gwt-access shelfmark JSON` reads a local crosswalk that the reader checked against the archive's finding aid. It never looks up anything on the web, edits the access map, invents a URL or replaces a stored reference.

```json
{
  "schema_version":1,
  "query":{"archive":"DEP-DEMO","fund":"F-DEMO","old_edition":"E-01","new_edition":"E-02","old":"4 E 001/01"},
  "rows":[{"archive":"DEP-DEMO","fund":"F-DEMO","old_edition":"E-01","new_edition":"E-02","old":"4 E 001/01",
           "new":"4 E 200/10","relation":"same-unit","custodian_attested":true,"evidence_key":"R-DEMO"}]
}
```

Catalogue, archive, fund and evidence keys are opaque. Preserve the exact shelfmark, including its case and leading zeros. A row must come from a direct comparison of the two editions of the same fund; the command does not follow a chain of references through intermediate editions. `same-unit` supports a reference to check. `split-unit` may show two or more known parts to review and does not select one. An applicable unattested row gives `insufficient`; contradictory checked rows give `ambiguous` without choosing. A result says nothing about what is covered or accessible, or whether anyone read an original. Exit 0 with JSON, or 2 for invalid input with no JSON.

## The widest image a viewer serves

`set --max-px N` records it. Before writing that a viewer "stops at N pixels", try a well-formed region request (IIIF `x,y,w,h/full/0`): a full-page request may answer with an error while regions come at native size.
