#!/usr/bin/env python3
"""gwt-cross: cross a downloaded index (a table of names, years and places) against the people of the tree.

Big archives publish name indexes as CSV or TSV. Reading ten thousand rows by eye is the giant search. This
scores every row against every person in a gwt-check dump and prints the rows that agree, best first, with the
Gramps ID they point to. Everything is local: nothing is sent anywhere, and a score is a lead for the reader,
never an identification.

  gwt-cross INDEX.tsv --dump dump.json [--only-parentless] [--min-score 6] [--format tsv|json]

INDEX needs a header. Recognised columns (any of the names): surname (apellido, nom, surname), given (nombre,
prenom, given), year (ano, annee, year), place (lugar, lieu, place, commune), ref (ref, cote, id, url), spouse.
Score: surname equal +4 (close spelling +2), given name equal +3 (close +1, initial +1), place equal +2,
full given name equal +1 more, year equal to a birth, baptism or death +3 (within 5, +2; within 15, +1). A row with no surname agreement is dropped.

Delimiter (tab, semicolon, comma or bar) and encoding (UTF-8, UTF-16, Windows-1252) are detected; --encoding forces one.

A row that fits several people equally lists all their IDs, comma separated (a sign of duplicates in the tree
or of a common name, never a pick).

Exit 0 when a row reached --min-score, 1 when none did, 2 when INDEX or the dump cannot be read.
"""
import argparse
import csv
import os
import difflib
import gzip
import json
import sys
import unicodedata

HEADERS = {"surname": ("surname", "apellido", "apellidos", "nom", "lastname", "family"),
           "given": ("given", "nombre", "prenom", "prenoms", "firstname", "forename"),
           "year": ("year", "ano", "año", "annee", "année", "date", "fecha"),
           "place": ("place", "lugar", "lieu", "commune", "localidad"),
           "ref": ("ref", "cote", "id", "url", "link", "reference"),
           "spouse": ("spouse", "conyuge", "cónyuge", "conjoint")}


def norm(text):
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


def phon(text):
    """A rough Spanish/French spelling key: Vidal and Bidal, Gil and Jil, Pérez and Peres agree."""
    t = norm(text).replace("ll", "y").replace("qu", "k").replace("ph", "f")
    for a, b in (("v", "b"), ("w", "b"), ("z", "s"), ("c", "k"), ("g", "j"), ("h", ""), ("y", "i"), ("x", "ks")):
        t = t.replace(a, b)
    return t


def stem(text):
    """The sound key of a surname without its ie and its last vowel: Siefre, Sefre and Sefra all give sefr."""
    t = phon(text).replace("ie", "e").replace("ye", "e")
    return t[:-1] if len(t) >= 5 and t[-1] in "aeo" else t


def close(a, b):
    if not a or not b:
        return False
    threshold = 0.85
    # Maximum possible ratio before building a matcher; the float formula is the same as difflib's.
    if 2.0 * min(len(a), len(b)) / (len(a) + len(b)) < threshold:
        return False
    matcher = difflib.SequenceMatcher(None, a, b)
    # quick_ratio is an upper bound, not a score: close pairs still need the original ratio.
    return matcher.quick_ratio() >= threshold and matcher.ratio() >= threshold


def year_of(text):
    import re
    m = re.search(r"\b(1[0-9]{3}|20[0-2][0-9])\b", str(text or ""))
    return int(m.group(1)) if m else None


def columns(header):
    out = {}
    for i, h in enumerate(header):
        for field, names in HEADERS.items():
            hn = norm(h)
            # exact name, or a name followed by a qualifier: "Apellidos_nacimiento", "Fecha_nacimiento"
            if field not in out and any(hn == norm(n) or hn.startswith(norm(n) + " ") for n in names):
                out[field] = i
    return out


# a gwt-apply snapshot (and the dump a server filter writes from one) keeps its objects by Gramps class
APPLY_CLASSES = {"Person": 'people', 'Family': 'families', 'Event': 'events', 'Place': 'places', 'Citation': 'citations',
                 'Source': 'sources', 'Media': 'media', 'Note': 'notes', 'Repository': 'repositories', 'Tag': 'tags'}


def by_plural(objects):
    """The objects under the keys a gwt-check dump uses (people, families...), whichever the file used."""
    out = dict(objects)
    for cls, plural in APPLY_CLASSES.items():
        if cls in objects and plural not in objects:
            out[plural] = objects[cls]
    return out


def event_type(event):
    """Canonical type text from either an API string or a typed export."""
    value = event.get('type')
    value = value.get('string') if isinstance(value, dict) else value
    return value if isinstance(value, str) else ''


def own_event(ref):
    """A missing role is the old format; a malformed role is not evidence of ownership."""
    value = ref.get('role')
    if isinstance(value, dict):
        return value.get('string') == 'Primary'
    return value in (None, '', 'Primary')


def events_by_handle(items):
    """Index only well-shaped event objects; JSON handles are nonempty strings."""
    if not isinstance(items, list):
        return {}
    return {e['handle']: e for e in items if isinstance(e, dict)
            and isinstance(e.get('handle'), str) and e['handle']}


def own_events(person, events):
    refs = person.get('event_ref_list')
    if not isinstance(refs, list):
        return
    for ref in refs:
        if not isinstance(ref, dict) or not own_event(ref):
            continue
        handle = ref.get('ref')
        if not isinstance(handle, str) or not handle:
            continue
        event = events.get(handle)
        kind = event_type(event) if event else ''
        if kind:
            yield kind, event


def tree_people(dump, only_parentless=False, no_death=False):
    objs = by_plural(dump.get("objects", dump))
    events = events_by_handle(objs.get("events", []))  # a dump need not carry events: years and places are then empty
    places = {x["handle"]: ((x.get("name") or {}).get("value", "")) for x in objs.get("places", [])}
    out = []
    for p in objs.get("people", []):
        if only_parentless and p.get("parent_family_list"):
            continue
        personal = list(own_events(p, events))
        if no_death and any(kind == "Death" for kind, _ in personal):
            continue
        n = p.get("primary_name") or {}
        surs = [norm(s.get("surname")) for s in n.get("surname_list") or [] if s.get("surname")]
        if not surs:
            continue
        years, births, deaths, pl = [], [], [], set()
        for kind, e in personal:
            v = (e.get("date") or {}).get("dateval") or []
            if kind in ("Birth", "Baptism", "Death") and len(v) > 2 and v[2]:
                years.append(v[2])
                (deaths if kind == "Death" else births).append(v[2])
            if e.get("place") and places.get(e["place"]):
                pl.add(norm(places[e["place"]]))
        out.append({"id": p.get("gramps_id"), "given": norm(n.get("first_name")), "surnames": surs, "years": years, "births": births, "deaths": deaths, "places": pl})
    return out


def surname_points(sur, person):
    """(points, why) for the row's surname against the person's surnames, None when none agrees."""
    if sur in person["surnames"]:
        return 4, "apellido"
    if any(sur and (set(sur.split()) <= set(x.split()) or set(x.split()) <= set(sur.split())) and len(sur) > 3
           for x in person["surnames"]):
        return 3, "apellido(partes)"  # "de la Fontaine" against "Fontaine"
    if any(any(a == b for a in phon(sur).split() for b in phon(x).split()) for x in person["surnames"]):
        return 3, "apellido(fonetico)"
    if any(close(sur, x) or stem(sur) == stem(x) for x in person["surnames"]):
        return 2, "apellido~"  # close spelling, or the same stem with another ending (Siefre, Sefra)
    return None


def given_points(g, pg):
    """[(points, why)] for the row's given name against the person's."""
    if not (g and pg):
        return []
    if g.split()[0] == pg.split()[0]:
        return [(3, "nombre")] + ([(1, "nombre completo")] if g == pg else [])
    if set(g.split()) & set(pg.split()):
        return [(1, "otro nombre")]  # a shared second name (Marie, Jean) is weak on its own
    if close(g.split()[0], pg.split()[0]):
        return [(1, "nombre~")]
    return [(1, "inicial")] if g[0] == pg[0] else []


def score(row, person):
    sur = surname_points(row["surname"], person)
    if sur is None:
        return 0, []
    s, why = sur[0], [sur[1]]
    for pts, w in given_points(row["given"], person["given"]):
        s += pts; why.append(w)
    if row["place"] and any(row["place"] == x or (len(row["place"]) > 4 and row["place"] in x) for x in person["places"]):
        s += 2; why.append("lugar")
    pairs = [(row["year"], person["births"]), (row.get("year2"), person["deaths"])]
    gaps = [abs(ry - y) for ry, ys in pairs if ry for y in ys]
    if gaps:
        d = min(gaps)
        if d == 0:
            s += 3; why.append("ano exacto")
        elif d <= 5:
            s += 2; why.append("ano")
        elif d <= 15:
            s += 1; why.append("ano~")
    return s, why


def year_verdict(ry, years):
    """How an index year sits against the tree's years of the same kind: '' (the row has none), new (the tree has
    none), agree (equal), near (within 5) or conflict."""
    if not ry:
        return ""
    if not years:
        return "new"
    d = min(abs(ry - y) for y in years)
    return "agree" if d == 0 else "near" if d <= 5 else "conflict"


def compare(row, person):
    """What the index row adds to one person, field by field: birth and death year and place, each one of agree,
    near, conflict (the two differ: for a person to decide), new (the tree has nothing there) or left out (the
    row has nothing). Words only: nothing in the tree is changed."""
    out = {"birth": year_verdict(row["year"], person["births"]), "death": year_verdict(row.get("year2"), person["deaths"])}
    if row["place"]:
        hit = any(row["place"] == x or (len(row["place"]) > 4 and row["place"] in x) for x in person["places"])
        out["place"] = "agree" if hit else "conflict" if person["places"] else "new"
    return {k: v for k, v in out.items() if v}


def lead_of(r, top, tied, with_compare, counts=None, common=0, tie_details=False):
    """One lead: the row, its best score and the people tied at it (with compare: what it adds to the one person)."""
    if len(tied) > 1:
        tied = sorted(tied, key=lambda item: item[1]["id"])
    candidates = []
    for (_, reasons), person in tied:
        candidate = {"person": person["id"], "why": "+".join(reasons)}
        if homonym_risk(person, reasons, counts or {}, common):
            candidate["homonym"] = True
            candidate["why"] += "+homonimo?"
        candidates.append(candidate)
    lead = {"score": top, "person": ",".join(c["person"] for c in candidates),
            "why": candidates[0]["why"], "row": r["raw"], "ref": r["ref"], "ties": len(tied)}
    if tie_details and len(candidates) > 1:
        lead["candidates"] = candidates
        lead["why"] = " | ".join(f'{c["person"]}: {c["why"]}' for c in candidates)
    if with_compare:
        lead["compare"] = compare(r, tied[0][1]) if len(tied) == 1 else {}  # a tie compares nothing
    if any(c.get("homonym") for c in candidates):
        lead["homonym"] = True
        if not (tie_details and len(candidates) > 1) and not candidates[0].get("homonym"):
            lead["why"] += "+homonimo?"
    return lead


def surname_counts(people):
    """surname -> how many people of the tree bear it (a person counts once per surname)."""
    counts = {}
    for p in people:
        for x in set(p["surnames"]):
            counts[x] = counts.get(x, 0) + 1
    return counts


def homonym_risk(person, why, counts, common):
    """True when the person's surname is borne by common people or more and nothing but names agreed: no place and
    no year. Such a row fits any namesake of the tree, so it is a lead to check, never a match."""
    if not common or any(w in why for w in ("lugar", "ano exacto", "ano", "ano~")):
        return False
    return max((counts.get(x, 0) for x in person["surnames"]), default=0) >= common


def cross(rows, people, min_score, with_compare=False, common=0, tie_details=False):
    """Rows are only scored against people with a surname word that starts with the same sound letter (after the
    phonetic key: v/b, g/j, c/k share a letter): 20,000 rows against 5,000 people stays under a few seconds."""
    found, counts = [], surname_counts(people) if common else {}
    bucket = {}
    for p in people:
        for x in p["surnames"]:
            for tok in phon(x).split() or [""]:
                bucket.setdefault(tok[:1], []).append(p)
    for r in rows:
        cand = {id(p): p for tok in (phon(r["surname"]).split() or [""]) for p in bucket.get(tok[:1], [])}.values()
        scored = [(score(r, p), p) for p in cand]
        top = max((x[0][0] for x in scored), default=0)
        if scored and top >= min_score:
            # no candidates at all: top is 0 by default, but there is nobody to tie, so no lead
            # (a --min-score of 0 used to fall into lead_of with an empty tie and stop with an IndexError)
            tied = [(x, p) for x, p in scored if x[0] == top]  # equal scores: show every person, never pick one by order
            found.append(lead_of(r, top, tied, with_compare, counts, common, tie_details))
    return sorted(found, key=lambda f: -f["score"])


def decode(raw, encoding=None):
    """Text of an index file. Archives export UTF-8, UTF-8 with a BOM, UTF-16 (Excel) or Windows-1252/Latin-1."""
    if encoding:
        return raw.decode(encoding)
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1")


def delimiter(header):
    counts = {d: header.count(d) for d in ("\t", ";", ",", "|")}
    best = max(counts, key=counts.get)
    return best if counts[best] else ","


def is_insee(first_line):
    """The INSEE file of deceased people: NAME*GIVEN NAMES/ padded to 80 characters, then fixed columns."""
    return len(first_line) >= 166 and "*" in first_line[:80] and "/" in first_line[:80] and first_line[81:89].isdigit()


def insee_rows(path, keep, label):
    """Stream the INSEE deceased file (data.gouv.fr, fixed columns, Latin-1 or UTF-8) and keep only the rows whose
    surname sounds like one in `keep` (a set of phonetic keys). Birth date, birth commune, death date and
    commune, act number: name*given/ (80), sex, birth YYYYMMDD, commune code, commune (30), country (30),
    death YYYYMMDD, commune code, act number."""
    rows = []
    with open(path, "rb") as fh:
        for raw in fh:
            try:
                line = raw.decode("utf-8")
            except UnicodeDecodeError:
                line = raw.decode("latin-1")
            name = line[:80]
            sur, _, given = name.partition("*")
            sur_n = norm(sur)
            if not sur_n or not any(t in keep for t in phon(sur_n).split()):
                continue
            by, dy = line[81:85], line[154:158]
            commune = line[94:124].strip()
            rows.append({"surname": sur_n, "given": norm(given.replace("/", " ").replace(",", " ")),
                         "year": int(by) if by.isdigit() and int(by) else None,
                         "year2": int(dy) if dy.isdigit() and int(dy) else None,
                         "place": norm(commune), "ref": "%s act %s, death %s %s" % (label, line[167:176].strip(), line[154:162], line[162:167]),
                         "raw": "%s | %s | n. %s %s | m. %s" % (sur.strip(), given.strip(" /"), line[81:89], commune, line[154:162])})
    return rows


def read_index(path, encoding=None, keep=None):
    with open(path, "rb") as fh:
        head = fh.readline().decode("latin-1")
    if is_insee(head):
        return insee_rows(path, keep if keep is not None else set(), os.path.basename(path))
    with open(path, "rb") as fh:
        text = decode(fh.read(), encoding)
    lines = [l for l in text.splitlines() if l.strip()]
    if not lines:
        raise ValueError("%s is empty" % path)
    data = list(csv.reader(lines, delimiter=delimiter(lines[0])))
    cols = columns(data[0])
    if "surname" not in cols:
        raise ValueError("no surname column in the header: %s" % ", ".join(data[0]))
    rows = []
    for line in data[1:]:
        def g(f):
            return line[cols[f]] if f in cols and cols[f] < len(line) else ""
        rows.append({"surname": norm(g("surname")), "given": norm(g("given")), "year": year_of(g("year")),
                     "place": norm(g("place")), "ref": g("ref"), "raw": " | ".join(line)})
    return rows


def main(argv=None):
    p = argparse.ArgumentParser(prog="gwt-cross", description=__doc__.split("\n\n")[0])
    p.add_argument("index", nargs="+", help="one or more index files (CSV, TSV, or the INSEE deceased file)")
    p.add_argument("--dump", required=True)
    p.add_argument("--only-parentless", action="store_true", help="only the people with no parents in the tree")
    p.add_argument("--no-death", action="store_true", help="only people with no death event in the tree: who is the index's death?")
    p.add_argument("--min-score", type=int, default=6)
    p.add_argument("--encoding", help="force the index encoding (default: UTF-8, UTF-16 or Windows-1252 by what decodes)")
    p.add_argument("--compare", action="store_true",
                   help="say, for a row that fits one person, what it adds field by field: birth, death, place as "
                        "agree, near, conflict or new (a last tab column, and a compare key in JSON)")
    p.add_argument("--common", type=int, default=0, metavar="N",
                   help="a surname borne by N people of the tree or more is common: a row whose only agreement is "
                        "names (no place, no year) gets +homonimo? in why and homonym in JSON (default 0: off)")
    p.add_argument("--tie-details", action="store_true",
                   help="show reasons labelled by candidate ID for ties (also provides candidates in JSON)")
    p.add_argument("--limit", type=int, default=0, help="print at most this many rows (0 = all)")
    p.add_argument("--format", choices=("tsv", "json"), default="tsv")
    a = p.parse_args(argv)
    try:
        with open(a.dump, "rb") as fh:  # skipcq: PTC-W6004 - the file the user named
            raw = fh.read()
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        people = tree_people(json.loads(raw.decode("utf-8")), a.only_parentless, a.no_death)
        keep = {t for p in people for x in p["surnames"] for t in phon(x).split()}
        rows = []
        for path in a.index:
            rows += read_index(path, a.encoding, keep)
    except (OSError, ValueError, KeyError, LookupError) as e:
        print("gwt-cross: cannot read the index or the dump: %s" % e, file=sys.stderr)
        return 2
    found = cross(rows, people, a.min_score, a.compare, a.common, a.tie_details)
    if a.limit > 0:
        found = found[:a.limit]
    print("gwt-cross: %d rows, %d people, %d leads" % (len(rows), len(people), len(found)), file=sys.stderr)
    if sys.stdout.isatty() is False:
        import signal
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # `| head` ends quietly
    if a.format == "json":
        print(json.dumps(found, ensure_ascii=False, indent=1))
    else:
        for f in found:
            tail = "\t" + " ".join(f"{k}={v}" for k, v in f["compare"].items()) if a.compare else ""
            print(f'{f["score"]}\t{f["person"]}\t{f["why"]}\t{f["ref"]}\t{f["row"]}{tail}')
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main())
