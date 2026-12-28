#!/usr/bin/env python3
"""gwt-access: a map of how each archive can be read, so a lane does not rediscover it every time.

One TSV row per archive: archive, kind (departmental, municipal, parish, national), viewer (js, pdf, images,
index-only, none), captcha (yes, no, unknown), download (yes, no, unknown), index (name index online: yes, no,
unknown), writes (they answer a letter or mail: yes, no, unknown), url, checked (date), note, alias (other names for the
same archive, separated by |: the open data file names "archives departementales de X", a lane says "AD41").

  gwt-access --map access.tsv set "AD41" --kind departmental --viewer js --captcha no --download no --url https://...
  gwt-access --map access.tsv show AD41
  gwt-access --map access.tsv list [--captcha no] [--viewer js]
  gwt-access --map access.tsv plan "AD41,AD37,Boulogne"   # which can be read now, which need a letter, which are unknown
  gwt-access corpus ad-corpus.csv --place Orne --type "état civil" [--into]   # what a departement has put online

`corpus` reads the open data file "Principaux corpus d'archives numerises ... par les archives departementales"
(data.gouv.fr, Licence ouverte; columns intitule, institution, id_institution, url_site, type_document, lieu,
theme, periode, observations). It lists the matches; with --into it adds one row per archive that has none yet
(kind departmental, viewer/captcha/download unknown, the url and what is online in the note) and never changes
a row that is already in the map. It says what exists online, not how to read it: `set` that after looking once.

Exit 0 on success, 1 when show finds no row, 2 on a bad argument.
"""
import argparse
import csv
import datetime
import json
import io
from pathlib import Path
import os
import re
import sys
from urllib.parse import urlsplit

COLS = ("archive", "kind", "viewer", "captcha", "download", "index", "writes", "url", "checked", "note", "alias", "max_px")
CHOICES = {"kind": ("departmental", "municipal", "parish", "national", "other"),
           "viewer": ("js", "pdf", "images", "index-only", "none", "unknown"),
           "captcha": ("yes", "no", "unknown"), "download": ("yes", "no", "unknown"),
           "index": ("yes", "no", "unknown"), "writes": ("yes", "no", "unknown")}

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "queue"))  # from a clone

COVERAGE_COLS = ("archive", "parish", "record_type", "year_from", "year_to",
                 "status", "evidence_ref", "checked")
COVERAGE_STATUSES = ("online", "restricted", "not_digitised", "unknown")
COVERAGE_MIN_YEAR, COVERAGE_MAX_YEAR, COVERAGE_MAX_SPAN = 1000, 2100, 500


def coverage_year(value):
    """Canonical four ASCII digits, within the fixed coverage year domain."""
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}", value):
        raise ValueError("coverage years must be four ASCII digits")
    year = int(value)
    if not COVERAGE_MIN_YEAR <= year <= COVERAGE_MAX_YEAR:
        raise ValueError("coverage years must be between 1000 and 2100")
    return year


def coverage_query_bounds(parish, record_type, year_from, year_to):
    if any(not isinstance(v, str) or not v.strip() for v in (parish, record_type)):
        raise ValueError("coverage needs a nonempty parish and record type")
    if (type(year_from) is not int or type(year_to) is not int
            or not COVERAGE_MIN_YEAR <= year_from <= year_to <= COVERAGE_MAX_YEAR
            or year_to - year_from + 1 > COVERAGE_MAX_SPAN):
        raise ValueError("coverage needs ordered integer years 1000..2100, at most 500 inclusive years")


def coverage_assertion(row):
    if None in row or any(not isinstance(row[c], str) or not row[c].strip() for c in COVERAGE_COLS):
        raise ValueError("every coverage column must be nonempty; row must match header")
    lo, hi = coverage_year(row["year_from"]), coverage_year(row["year_to"])
    if lo > hi:
        raise ValueError("year_from must not exceed year_to")
    if row["status"] not in COVERAGE_STATUSES:
        raise ValueError("status must be online, restricted, not_digitised or unknown")
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", row["checked"]):
        raise ValueError("checked must be an ISO date YYYY-MM-DD")
    datetime.date.fromisoformat(row["checked"])
    return row | {"year_from": lo, "year_to": hi}


def coverage_rows(path):
    # Explicit local input, parsed as data only; no referenced file or URL is opened.
    with Path(path).open(encoding="utf-8", newline="") as stream:
        contents = stream.read()
    reader = csv.DictReader(io.StringIO(contents, newline=""), delimiter="\t", strict=True)
    if (reader.fieldnames is None or len(reader.fieldnames) != len(COVERAGE_COLS)
            or set(reader.fieldnames) != set(COVERAGE_COLS)):
        raise ValueError("coverage TSV needs exactly these columns: " + "/".join(COVERAGE_COLS))
    for row in reader:
        try:
            yield coverage_assertion(row)
        except ValueError as e:
            raise ValueError(f"coverage TSV line {reader.line_num}: {e}") from e


def coverage_status(statuses):
    if not statuses:
        return "unknown"
    return statuses[0] if len(statuses) == 1 else "conflict"


def coverage_report(path, parish, record_type, year_from, year_to):
    """Read explicit local assertions; never derive availability or select a latest source."""
    coverage_query_bounds(parish, record_type, year_from, year_to)
    sources = set()
    for row in coverage_rows(path):
        lo, hi = row["year_from"], row["year_to"]
        if (row["parish"] == parish and row["record_type"] == record_type
                and lo <= year_to and hi >= year_from):
            sources.add(tuple(row[c] for c in COVERAGE_COLS))
    assertions = [dict(zip(COVERAGE_COLS, source)) for source in sorted(sources)]
    years = []
    for year in range(year_from, year_to + 1):
        matches = [r for r in assertions if r["year_from"] <= year <= r["year_to"]]
        statuses = sorted({r["status"] for r in matches})
        years.append({"year": year, "status": coverage_status(statuses),
                      "statuses": statuses, "sources": matches})
    return {"schema_version": 1, "parish": parish, "record_type": record_type,
            "year_from": year_from, "year_to": year_to, "years": years}


def load(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8", newline="") as fh:
        return {r["archive"].strip().lower(): r for r in csv.DictReader(fh, delimiter="\t")}


def find(rows, name):
    """The row for a name: its own archive name, or one of its aliases (names separated by |)."""
    key = " ".join((name or "").lower().split())
    if key in rows:
        return rows[key]
    for r in rows.values():
        if key in [" ".join(x.lower().split()) for x in (r.get("alias") or "").split("|") if x.strip()]:
            return r
    return None


def save(path, rows):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, COLS, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        for k in sorted(rows):
            w.writerow(rows[k])
    os.replace(tmp, path)


def readable_now(r):
    """Readable without a human: an image or pdf viewer or a download, and no captcha."""
    return r.get("captcha") == "no" and (r.get("download") == "yes" or r.get("viewer") in ("pdf", "images", "js"))


def corpus(a):
    try:
        with open(a.csv, encoding="utf-8-sig", newline="") as fh:
            found = list(csv.DictReader(fh))
    except OSError as e:
        print(f"gwt-access: {e}", file=sys.stderr)
        return 2
    if not found or "type_document" not in found[0] or "institution" not in found[0]:
        print("gwt-access: not the corpus file (needs institution and type_document columns)", file=sys.stderr)
        return 2
    fold = lambda t: " ".join((t or "").lower().split())
    hits = [r for r in found if (not a.place or fold(a.place) == fold(r.get("lieu")))
            and (not a.doctype or fold(a.doctype) in fold(r.get("type_document")))]
    for r in hits:
        print("\t".join((r["institution"], r["lieu"], r["type_document"], r["periode"].replace("|", ", "), r["url_site"])))
    if not hits:
        return 1
    if a.into:
        rows = load(a.map)
        by_arch = {}
        for r in hits:
            by_arch.setdefault(r["institution"].strip(), []).append(r)
        added = 0
        for name, rs in sorted(by_arch.items()):
            if find(rows, name):
                continue
            what = "; ".join("%s (%s)" % (x["type_document"], x["periode"].replace("|", ", ")) for x in rs)
            rows[name.lower()] = {c: "unknown" for c in COLS} | {"alias": "",
                "archive": name, "kind": "departmental", "url": rs[0]["url_site"], "checked": datetime.date.today().isoformat(),
                "note": "en linea segun data.gouv: " + what}
            added += 1
        save(a.map, rows)
        print("gwt-access: %d archive(s) added to %s" % (added, a.map), file=sys.stderr)
    return 0


CROSSWALK_KEYS = ('archive', 'fund', 'old_edition', 'new_edition')
CROSSWALK_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}')
SHELFMARK = re.compile(r'[A-Za-z0-9][A-Za-z0-9 .+/_-]{0,95}')


def _shelfmark_literal(value):
    if not isinstance(value, str) or not SHELFMARK.fullmatch(value) or value != value.strip():
        raise ValueError('expected a literal shelfmark, not a URL or free text')
    return value


def _shelfmark_scope(row):
    if (not isinstance(row, dict)
            or any(not isinstance(row.get(key), str) or not CROSSWALK_ID.fullmatch(row[key]) for key in CROSSWALK_KEYS)
            or row['old_edition'] == row['new_edition']):
        raise ValueError('expected opaque archive, fund and distinct edition identifiers')
    return (*[row[key] for key in CROSSWALK_KEYS], _shelfmark_literal(row.get('old')))


def shelfmark(raw):
    if not isinstance(raw, dict) or type(raw.get('schema_version')) is not int or raw['schema_version'] != 1:
        raise ValueError('expected shelfmark schema_version 1')
    scope, rows = _shelfmark_scope(raw.get('query')), raw.get('rows')
    if not isinstance(rows, list) or len(rows) > 10000:
        raise ValueError('expected catalogue crosswalk rows')
    result = dict(schema_version=1, status='insufficient', old=scope[-1], candidates=[],
                  scope='catalogue crosswalk only; not evidence of coverage, access or an original read')
    matches, unattested = set(), False
    for row in rows:
        other = _shelfmark_scope(row)
        new, rel, proof = _shelfmark_literal(row.get('new')), row.get('relation'), row.get('evidence_key')
        attested = row.get('custodian_attested')
        if rel not in ('same-unit', 'split-unit') or not isinstance(proof, str) or not CROSSWALK_ID.fullmatch(proof) or type(attested) is not bool:
            raise ValueError('expected a checked relation and opaque evidence identifier')
        if other != scope:
            continue
        if not attested:
            unattested = True
        else:
            matches.add((new, rel, proof))
    if unattested or not matches:
        return result
    relations = {rel for _, rel, _ in matches}
    new_refs = {new for new, _, _ in matches}
    if len(relations) != 1 or (relations == {'same-unit'} and len(new_refs) != 1):
        return dict(result, status='ambiguous')
    if relations == {'split-unit'} and len(new_refs) < 2:
        return result  # a single child of a declared split does not show the split
    status = 'review-split' if relations == {'split-unit'} else 'review-new-reference'
    chosen = {}
    for new, relation, proof in sorted(matches):
        chosen.setdefault(new, dict(new=new, relation=relation, evidence_key=proof))
    return dict(result, status=status, candidates=list(chosen.values()))


def _shelfmark_json(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate key in shelfmark JSON')
        obj[key] = value
    return obj


def shelfmark_command(args):
    try:
        with open(args.manifest, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            report = shelfmark(json.load(fh, object_pairs_hook=_shelfmark_json))
    except (OSError, ValueError) as exc:
        print(f'gwt-access shelfmark: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False))
    return 0


def parse_arguments(argv):
    p = argparse.ArgumentParser(prog="gwt-access", description=__doc__.split("\n\n")[0])
    p.add_argument("--map", default=os.environ.get("GWT_ACCESS", "access.tsv"))
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("set")
    s.add_argument("archive")
    for k in CHOICES:
        s.add_argument("--" + k, choices=CHOICES[k])
    s.add_argument("--url", default=None)
    s.add_argument("--note", default=None)
    s.add_argument("--alias", default=None, help="another name for the same archive; several with |")
    s.add_argument("--max-px", type=int, help="widest image the viewer serves, checked with a well-formed request")
    sh = sub.add_parser("show")
    sh.add_argument("archive")
    ls = sub.add_parser("list")
    for k in ("captcha", "viewer", "download", "writes", "index"):
        ls.add_argument("--" + k, choices=CHOICES[k])
    pl = sub.add_parser("plan")
    pl.add_argument("archives", help="comma-separated archive names")
    co = sub.add_parser("corpus", help="what departmental archives have put online, from the data.gouv open data file")
    co.add_argument("csv")
    co.add_argument("--place", help="departement, as the file spells it (e.g. Orne)")
    co.add_argument("--type", dest="doctype", help="document type (e.g. 'état civil', 'matricules militaires')")
    co.add_argument("--into", action="store_true", help="add a row to the map for each archive that has none")
    cv = sub.add_parser("coverage", help="report supplied parish/year access assertions from a local TSV")
    cv.add_argument("tsv", help="explicit local coverage TSV (read only)")
    cv.add_argument("--parish", required=True, help="exact parish text")
    cv.add_argument("--type", dest="record_type", required=True, help="exact record_type text")
    cv.add_argument("--year-from", required=True, type=coverage_year)
    cv.add_argument("--year-to", required=True, type=coverage_year)
    rd = sub.add_parser("ready", help="list the originals that are really ready to read, from four local TSVs")
    for k in ("coverage", "queue", "evidence", "targets"):
        rd.add_argument("--" + k, required=True, metavar="TSV")
    rd.add_argument("--same-original", metavar="TSV",
                    help="group, archive, shelfmark: copies of one original under different custodians")
    sm = sub.add_parser("shelfmark", help="look up a supplied custodian crosswalk offline")
    sm.add_argument("manifest", metavar="JSON")
    return p, p.parse_args(argv)


EVIDENCE_COLS = ("task", "archive", "parish", "record_type", "year_from", "year_to", "book", "level",
                 "locator_kind", "first", "last", "checked", "evidence_ref", "commune", "shelfmark", "permalink",
                 "first_unread", "rubric", "resume")
TARGET_COLS = ("task", "commune", "parish", "record_type", "year_from", "year_to")
READY_RESUMES = ("", "bounded-jump", "rubric-confirmed-unread")
VIEWER_FAILURE_LEVELS = ("facsimile-forbidden", "facsimile-unavailable")
EVIDENCE_LEVELS = ("index", "inventory", "restriction", "access", *VIEWER_FAILURE_LEVELS)


def _leaf(value, kind):
    """A view number, or a folio with an optional side, as something two ends of a range can be compared by."""
    m = re.fullmatch(r"([1-9][0-9]{0,6})([rv]?)" if kind == "folio" else r"([1-9][0-9]{0,6})()", value)
    if not m:
        raise ValueError("an access row needs exact first and last " + kind + " numbers")
    return int(m.group(1)), m.group(2)


def ready_rows(path, columns, optional=()):
    with Path(path).open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="\t", strict=True)
        if reader.fieldnames is None or sorted(reader.fieldnames) != sorted(columns):
            raise ValueError("ready TSV needs exactly these columns: " + "/".join(columns))
        for row in reader:
            if (None in row or any(row[c] is None or (c not in optional and not row[c]) or
                    row[c] != row[c].strip() or any(ord(ch) < 32 for ch in row[c]) for c in columns)):
                raise ValueError(f"ready TSV line {reader.line_num}: incomplete or malformed row")
            lo, hi = coverage_year(row["year_from"]), coverage_year(row["year_to"])
            coverage_query_bounds(row["parish"], row["record_type"], lo, hi)
            yield row | {"year_from": lo, "year_to": hi}


def evidence_rows(path):
    optional = ("locator_kind", "first", "last", "shelfmark", "permalink", "first_unread", "rubric", "resume")
    for row in ready_rows(path, EVIDENCE_COLS, optional):
        kind = row["locator_kind"]
        if (row["level"] not in EVIDENCE_LEVELS or kind not in ("", "image", "folio")
                or row["resume"] not in READY_RESUMES):
            raise ValueError("unknown evidence level, locator kind or resume status")
        checked = row["checked"]
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", checked):
            raise ValueError("checked must be an ISO date YYYY-MM-DD")
        datetime.date.fromisoformat(checked)
        if kind:
            first, last = (_leaf(row[field], kind) for field in ("first", "last"))
            if kind == "folio" and not (first[1] and last[1]):
                raise ValueError("folio bounds must state both faces")
            if first > last:
                raise ValueError("first is after last")
        if row["permalink"]:
            url = urlsplit(row["permalink"])
            if (url.scheme not in ("https", "http") or not url.hostname or url.username is not None
                    or any(ch.isspace() for ch in row["permalink"])):
                raise ValueError("permalink must be an archive HTTP(S) URL without a login")
        if row["level"] in VIEWER_FAILURE_LEVELS:
            if (not row["permalink"] or row["first"] != row["last"]
                    or bool(kind) != bool(row["first"])
                    or any(row[k] for k in ("first_unread", "rubric", "resume"))):
                raise ValueError("a facsimile failure needs one exact route, without an unread rubric")
        yield row


def _scope_match(row, target):
    return {field: None if target is None else row[field] == target[field]
            for field in ("commune", "parish", "record_type")}


def _exact_copy(row, target):
    if target is None:
        return "search-scope-unrecorded"
    matches = _scope_match(row, target)
    for field, reason in (("commune", "commune-mismatch"), ("parish", "historical-parish-mismatch"),
                          ("record_type", "record-type-mismatch")):
        if not matches[field]:
            return reason
    if not row["year_from"] <= target["year_from"] <= target["year_to"] <= row["year_to"]:
        return "effective-coverage-incomplete"
    if not row["shelfmark"] and not row["permalink"]:
        return "missing-permalink-or-shelfmark"
    if row["resume"] != "rubric-confirmed-unread" or not row["first_unread"] or not row["rubric"]:
        return "unread-rubric-unconfirmed"
    kind = row["locator_kind"]
    cursor = _leaf(row["first_unread"], kind)
    if kind == "folio" and not cursor[1]:
        return "unread-rubric-unconfirmed"
    if not _leaf(row["first"], kind) <= cursor <= _leaf(row["last"], kind):
        return "unread-rubric-outside-copy"
    return None


def _copy_keys(row):
    scope = tuple(row[k] for k in ("archive", "commune", "parish", "record_type"))
    return [(*scope, k, row[k]) for k in ("shelfmark", "permalink") if row[k]]


def _copy_restrictions(rows):
    """Index negative access checks across explicitly co-listed copy aliases."""
    parents, blocked = {}, []

    def root(key):
        while parents[key] != key:
            parents[key] = parents[parents[key]]
            key = parents[key]
        return key

    for row in rows:
        if row["level"] in VIEWER_FAILURE_LEVELS:
            continue  # a failed delivery route is not a statement about every copy alias
        keys = _copy_keys(row)
        for key in keys:
            parents.setdefault(key, key)
        if len(keys) == 2:
            parents[root(keys[1])] = root(keys[0])
        if row["level"] == "restriction" and keys:
            blocked.append((keys[0], row["year_from"], row["year_to"]))
    periods = {}
    for key, lo, hi in blocked:
        periods.setdefault(root(key), []).append((lo, hi))
    return {key: periods[root(key)] for key in parents if root(key) in periods}


def _viewer_failures(rows):
    failures = {}
    for row in rows:
        if row["level"] in VIEWER_FAILURE_LEVELS:
            for key in _copy_keys(row):
                failures.setdefault(key, []).append(row)
    return failures


def _viewer_failure(row, target, failures):
    # A named route is matched literally, not by hostname or physical book alias.
    field = "permalink" if row["permalink"] else "shelfmark"
    key = next(k for k in _copy_keys(row) if k[-2] == field)
    uncertain = None
    temporary = None
    for denied in failures.get(key, ()):
        # A temporary failure of the exact URL is a property of that resource,
        # not of the requested years. Shelfmark-only matches are not URL identity.
        exact_temporary = field == "permalink" and denied["level"] == "facsimile-unavailable"
        if not exact_temporary:
            if denied["year_from"] > target["year_to"] or target["year_from"] > denied["year_to"]:
                continue
        kind = denied["locator_kind"]
        if kind and kind != row["locator_kind"]:
            uncertain = uncertain or "facsimile-locator-unconfirmed"
            continue
        if kind and denied["first"] != row["first_unread"]:
            continue
        if row["permalink"]:
            if denied["level"] == "facsimile-forbidden":
                return "facsimile-forbidden"
            temporary = "facsimile-unavailable"
        else:
            uncertain = "facsimile-route-unconfirmed"
    return temporary or uncertain


def _coverage_key(row):
    return row["archive"], row["parish"], row["record_type"]


def _verdict(row, coverage, target):
    """(reason it is not ready or None, the coverage statuses of its years)."""
    seen = set()
    # A contradictory assertion outside the requested span does not block this reading.
    period = target or row
    for year in range(period["year_from"], period["year_to"] + 1):
        found = sorted({c["status"] for c in coverage
                        if c["year_from"] <= year <= c["year_to"]})
        seen.add(coverage_status(found))
    if row["level"] != "access":
        return {"index": "index-only", "inventory": "inventory-only", "restriction": "restricted",
                "facsimile-forbidden": "facsimile-forbidden",
                "facsimile-unavailable": "facsimile-unavailable"}[row["level"]], seen
    if not row["locator_kind"]:
        return "access-without-exact-locator", seen
    exact = _exact_copy(row, target)
    if exact is not None:
        return exact, seen
    if seen & {"restricted", "not_digitised", "conflict"}:
        return "access-contradicts-coverage", seen
    return None, seen


SAME_ORIGINAL_COLS = ("group", "archive", "shelfmark")


def same_original_groups(path):
    """Which shelfmarks are one original under different custodians: group, archive, shelfmark, one row per copy.

    A person declares it, nothing guesses it from the text. A group is two or more distinct copies, and a copy
    belongs to one group only: a shelfmark listed twice under different groups, or a group of one, is refused."""
    groups, owner = {}, {}
    with Path(path).open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="\t", strict=True)
        if reader.fieldnames is None or sorted(reader.fieldnames) != sorted(SAME_ORIGINAL_COLS):
            raise ValueError("same-original TSV needs exactly these columns: " + "/".join(SAME_ORIGINAL_COLS))
        for row in reader:
            if None in row or any(not row[c] or row[c] != row[c].strip() for c in SAME_ORIGINAL_COLS):
                raise ValueError(f"same-original TSV line {reader.line_num}: incomplete or malformed row")
            key = (row["archive"], row["shelfmark"])
            if owner.get(key, row["group"]) != row["group"]:
                raise ValueError(f"same-original TSV line {reader.line_num}: "
                                 f"{row['shelfmark']} is already a copy of another original")
            owner[key] = row["group"]
            copies = groups.setdefault(row["group"], [])
            if key not in copies:
                copies.append(key)
    for group, copies in groups.items():
        if len(copies) < 2:
            raise ValueError(f"same-original group {group!r} names one copy: a group is two or more")
    return owner


def _position(leaf):
    """A locator as one number, so two ends of a range can be measured: the number, and half a step for the back
    of a folio, which comes after its front."""
    return leaf[0] + (0.5 if leaf[1] == "v" else 0.0)


def _progress(row):
    """How much of its own copy a reader has already read, as a share of that copy's locator range, or None when the
    copy is a single position and a share of it means nothing.

    A share, not the raw number: copies of one original are numbered by their own custodian, one may count views and
    the other folios, and the larger number is not the copy that is further along."""
    kind = row["locator_kind"]
    first, last = _position(_leaf(row["first"], kind)), _position(_leaf(row["last"], kind))
    if last <= first:
        return None
    return (_position(_leaf(row["first_unread"], kind)) - first) / (last - first)


def same_original_notes(items, owner, others=()):
    """Say, on every ready item that is a copy of one original, which other copies there are and which of them is
    furthest along, so a reader opens one of them and not the same act twice.

    `others` are the rows of the same originals that are not ready, with the reason: a copy that is not ready is
    still a copy, and naming it (and why it is not offered) keeps a reader from looking for it or from thinking the
    original has one copy only. Items without a declared copy are left exactly as they were.

    Furthest along is measured as the share of each copy's own range already read, so a copy counted in views and a
    copy counted in folios can be compared. When a copy has no range to take a share of, the group names no
    preferred copy rather than ordering copies that cannot be ordered."""
    by_group, aside = {}, {}
    for item in items:
        group = owner.get((item["archive"], item["shelfmark"]))
        if group:
            by_group.setdefault(group, []).append(item)
    for item in others:
        group = owner.get((item.get("archive"), item.get("shelfmark")))
        if group:
            aside.setdefault(group, []).append(item)
    for group in sorted(set(by_group) | set(aside)):
        copies, missing = by_group.get(group, []), aside.get(group, [])
        if not copies or len(copies) + len(missing) < 2:
            continue
        shares = {id(r): _progress(r) for r in copies}
        ahead = (None if None in shares.values() else
                 max(copies, key=lambda r: (shares[id(r)], r["archive"], r["shelfmark"])))
        for item in copies:
            ready_others = sorted(f"{r['archive']} {r['shelfmark']}" for r in copies if r is not item)
            if ready_others:  # an empty list would say the original has no other copy, which the note never said
                item["same_original"] = ready_others
            if ahead is not None and item is not ahead:
                item["same_original_preferred"] = f"{ahead['archive']} {ahead['shelfmark']}"
            if missing:
                item["same_original_not_ready"] = sorted(
                    f"{r['archive']} {r['shelfmark']} ({r['reason']})" for r in missing)


def ready_report(coverage_path, queue_path, evidence_path, targets_path, now=None, same_original_path=None):
    """Open queue tasks whose exact target, copy and declared first unread rubric agree."""
    import gwt_queue as Q

    now = now or datetime.datetime.now(datetime.timezone.utc)
    # Validate the entire TSV before reading tasks, even for unused scopes.
    coverage = {}
    for assertion in coverage_rows(coverage_path):
        coverage.setdefault(_coverage_key(assertion), []).append(assertion)
    with open(queue_path, encoding="utf-8", newline="") as stream:
        tasks = {t["id"]: t for t in Q.strict_rows(stream.read())}
    targets = {}
    for target in ready_rows(targets_path, TARGET_COLS):
        if target["task"] not in tasks or target["task"] in targets:
            raise ValueError("target names an unknown or repeated queue task")
        targets[target["task"]] = target
    by_task = {}
    for row in evidence_rows(evidence_path):
        if row["task"] not in tasks:
            raise ValueError("evidence names a task the queue does not have: " + row["task"])
        if row not in by_task.setdefault(row["task"], []):
            by_task[row["task"]].append(row)
    restrictions = _copy_restrictions(row for rows in by_task.values() for row in rows)
    failures = _viewer_failures(row for rows in by_task.values() for row in rows)
    ready, waiting, not_ready_copies = [], [], []
    for task in sorted(tasks.values(), key=Q.by_priority):
        if task["status"] not in ("open", "claimed"):
            continue
        rows = by_task.get(task["id"], [])
        if not rows:
            waiting.append({"task": task["id"], "reason": "coverage-unknown"})
        for row in rows:
            target = targets.get(task["id"])
            reason, seen = _verdict(row, coverage.get(_coverage_key(row), ()), target)
            if reason is None and any(lo <= target["year_to"] and target["year_from"] <= hi
                                      for key in _copy_keys(row) for lo, hi in restrictions.get(key, ())):
                reason = "access-contradicts-restriction"
            if reason is None:
                reason = _viewer_failure(row, target, failures)
            if reason is None and task["next_at"] and Q.parse_iso(task["next_at"]) is None:
                reason = "invalid-next-at"
            if reason is None and not Q.claimable(task, now):
                reason = "claimed" if task["status"] == "claimed" else "not-due"
            item = {"task": task["id"], "scope_match": _scope_match(row, target)}
            if reason:
                waiting.append({**item, "reason": reason})
                not_ready_copies.append({"archive": row["archive"], "shelfmark": row["shelfmark"],
                                         "reason": reason})
            else:
                detail = {k: row[k] for k in EVIDENCE_COLS if k not in ("task", "level")}
                ready.append({**item, **detail, "coverage": sorted(seen),
                              "pending": task["query"] or task["person_label"]})
    ready.sort(key=lambda r: (r["parish"], r["book"], r["year_from"], r["locator_kind"],
                              _leaf(r["first_unread"], r["locator_kind"])))
    if same_original_path:
        same_original_notes(ready, same_original_groups(same_original_path), not_ready_copies)
    return {"schema_version": 2, "ready": ready, "not_ready": waiting,
            "scope": "declared local evidence; nothing was fetched or claimed; a missing row is never a negative"}


def ready_command(a):
    try:
        report = ready_report(a.coverage, a.queue, a.evidence, a.targets,
                              same_original_path=a.same_original)
    except (OSError, ValueError, csv.Error):
        print("gwt-access ready: invalid or unreadable local inputs", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False))
    return 0


def coverage_command(a):
    try:
        report = coverage_report(a.tsv, a.parish, a.record_type, a.year_from, a.year_to)
    except (OSError, ValueError, csv.Error) as e:
        print(f"gwt-access: {e}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


RECEIPT_INDEX_STATES = ('not-checked', 'blocked', 'zero', 'hits')
RECEIPT_CONTROLS = ('unverified', 'same-scope-verified')
RECEIPT_ORIGINAL_STATES = ('not-opened', 'located', 'blocked', 'opened', 'read')


def _receipt_fields(obj, fields):
    if not isinstance(obj, dict) or set(obj) != set(fields.split()):
        raise ValueError('invalid receipt fields')


def _receipt_ident(value):
    return isinstance(value, str) and 0 < len(value) <= 120 and value.isprintable() and value == value.strip()


def _receipt_coverage(path, scope):
    _receipt_fields(scope, 'archive dataset version parish record_type year_from year_to')
    if (not all(_receipt_ident(scope[k]) for k in ('archive', 'dataset', 'parish', 'record_type'))
            or (scope['version'] is not None and not _receipt_ident(scope['version']))):
        raise ValueError('invalid receipt scope')
    result = coverage_report(path, scope['parish'], scope['record_type'], scope['year_from'], scope['year_to'])
    years = []
    for row in result['years']:
        own = [source for source in row['sources'] if source['archive'] == scope['archive']]
        statuses = sorted({source['status'] for source in own})
        dates = sorted({source['checked'] for source in own})
        years.append({'year': row['year'], 'status': coverage_status(statuses), 'checked_dates': dates})
    return years


def _receipt_index(source):
    _receipt_fields(source, 'state control')
    state, control = source['state'], source['control']
    if state not in RECEIPT_INDEX_STATES or control not in RECEIPT_CONTROLS:
        raise ValueError('invalid index receipt')
    if state in ('blocked', 'not-checked') and control != 'unverified':
        raise ValueError('unverified index cannot assert scope')
    if state == 'zero':
        return 'zero-index-only' if control == 'same-scope-verified' else 'zero-coverage-unverified'
    return state


def _receipt_date(checked):
    if not isinstance(checked, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', checked):
        raise ValueError('invalid receipt date')
    return datetime.date.fromisoformat(checked)


def _receipt_negative(source, scope, checked):
    _receipt_fields(source, 'state location reading_date negative')
    state, location, negative = source['state'], source['location'], source['negative']
    if state not in RECEIPT_ORIGINAL_STATES or (negative is not None and state != 'read'):
        raise ValueError('negative cannot be attributed to unopened or unread evidence')
    if state in ('located', 'opened', 'read') and location is None:
        raise ValueError('located evidence needs its own scope')
    if location is not None:
        if state == 'not-opened':
            raise ValueError('use located for an identified original not yet opened')
        _receipt_fields(location, 'archive parish record_type year_from year_to register')
        if any(location[k] != scope[k] for k in ('parish', 'record_type')):
            raise ValueError('original belongs to another scope')
        lo, hi = location['year_from'], location['year_to']
        if (type(lo) is not int or type(hi) is not int
                or not scope['year_from'] <= lo <= hi <= scope['year_to']
                or not _receipt_ident(location['archive']) or not _receipt_ident(location['register'])):
            raise ValueError('invalid original span or identity')
    reading_date = source['reading_date']
    if state == 'read':
        if _receipt_date(reading_date) > checked:
            raise ValueError('the reading cannot follow the receipt')
    elif reading_date is not None:
        raise ValueError('a reading date needs a reading')
    if negative is None:
        return None
    _receipt_fields(negative, 'location row')
    bound, row = negative['location'], negative['row']
    if bound != location or any(type(bound[k]) is not int for k in ('year_from', 'year_to')):
        raise ValueError('reading assessment belongs to another original')
    try:
        import gwt_negative
    except ImportError:
        raise ValueError('the installed gwt-negative assessment is required') from None
    if (not isinstance(row, dict) or set(row) != {*gwt_negative.COLUMNS, gwt_negative.READ_RANGE}
            or not all(isinstance(value, str) and len(value) <= 1024 for value in row.values())):
        raise ValueError('invalid original-reading assessment')
    if row['registro'] != location['register'] or row['fecha'] != reading_date:
        raise ValueError('reading date or register does not match the receipt')
    grade, _reasons = gwt_negative.judge(row, require_read_range=True)
    return 'firm-for-declared-range' if grade == 'firme' else 'partial-for-declared-range'


def search_receipt_report(coverage_path, data):
    """Read a named local coverage source plus declared observations; never infer one stage from another."""
    _receipt_fields(data, 'schema_version checked scope index original')
    if type(data['schema_version']) is not int or data['schema_version'] != 1:
        raise ValueError('invalid receipt schema')
    checked = _receipt_date(data['checked'])
    years = _receipt_coverage(coverage_path, data['scope'])
    index_quality = _receipt_index(data['index'])
    negative = _receipt_negative(data['original'], data['scope'], checked)
    return {'schema_version': 1, 'review_only': True, 'checked': checked.isoformat(),
            'source_version_known': data['scope']['version'] is not None, 'coverage_years': years,
            'index_state': data['index']['state'], 'index_control': data['index']['control'],
            'index_assessment': index_quality, 'original_state': data['original']['state'],
            'original_negative_quality': negative, 'record_absent': None}


def _receipt_json(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError('duplicate receipt field')
        result[name] = value
    return result


def receipt_main(argv):
    class ReceiptParser(argparse.ArgumentParser):
        def error(self, _message):
            self.exit(2, 'gwt-access search-receipt: invalid arguments\n')

    parser = ReceiptParser(prog='gwt-access search-receipt', allow_abbrev=False)
    parser.add_argument('--coverage', required=True, metavar='TSV')
    parser.add_argument('--observation', required=True, metavar='JSON')
    args = parser.parse_args(argv)
    try:
        with open(args.observation, 'rb') as stream:
            raw = stream.read(16385)
        if len(raw) > 16384:
            raise ValueError('receipt too large')
        data = json.loads(raw.decode('utf-8'), object_pairs_hook=_receipt_json)
        report = search_receipt_report(args.coverage, data)
    except (OSError, ValueError, RecursionError, csv.Error):
        print('gwt-access search-receipt: invalid or unreadable input', file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ['search-receipt']:
        return receipt_main(argv[1:])
    p, a = parse_arguments(argv)
    if a.cmd == "shelfmark":
        return shelfmark_command(a)
    if a.cmd == "coverage":
        return coverage_command(a)
    if a.cmd == "ready":
        return ready_command(a)
    if a.cmd == "corpus":
        return corpus(a)
    rows = load(a.map)
    commands = {"set": lambda: set_command(p, a, rows),
                "show": lambda: show_command(a, rows),
                "list": lambda: list_command(a, rows),
                "plan": lambda: plan_command(p, a, rows)}
    return commands[a.cmd]()


def set_command(p, a, rows):
    key = a.archive.strip().lower()
    if not key:
        p.error("archive is empty")
    r = rows.setdefault(key, {c: "unknown" for c in COLS} | {"archive": a.archive.strip(), "url": "", "note": "", "alias": "", "max_px": "unknown"})
    for k in list(CHOICES) + ["url", "note", "alias", "max_px"]:
        if getattr(a, k) is not None:
            r[k] = " ".join(str(getattr(a, k)).split())  # no tabs or newlines in a TSV cell
    r["checked"] = datetime.date.today().isoformat()
    save(a.map, rows)
    print("\t".join(r.get(c, "") for c in COLS))
    return 0


def show_command(a, rows):
    r = find(rows, a.archive)
    if not r:
        print(f"no row for {a.archive}", file=sys.stderr)
        return 1
    for c in COLS:
        print(f"{c}: {r.get(c, '')}")
    return 0


def list_command(a, rows):
    for k in sorted(rows):
        r = rows[k]
        if all(getattr(a, f) in (None, r.get(f)) for f in ("captcha", "viewer", "download", "writes", "index")):
            print("\t".join(r.get(c, "") for c in COLS[:8]))
    return 0


def plan_command(p, a, rows):
    names = [n.strip() for n in a.archives.split(",") if n.strip()]
    if not names:
        p.error("plan needs at least one archive")
    for n in names:
        r = find(rows, n)
        if not r:
            verdict = "unknown: look at the site once and `set` it"
        elif readable_now(r):
            verdict = "read now (%s viewer, no captcha)" % r.get("viewer")
        elif r.get("captcha") == "unknown" and r.get("viewer") not in ("none", "index-only"):
            verdict = "check: captcha not recorded, open the site once and `set --captcha`"
        elif r.get("writes") == "yes":
            verdict = "write for the act (captcha or no viewer)"
        else:
            verdict = "blocked: captcha or no route; needs a person"
        print("%s\t%s" % (n, verdict))
    return 0


if __name__ == "__main__":
    sys.exit(main())
