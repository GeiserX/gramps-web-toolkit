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
full given name equal +1 more, year equal to a birth or baptism (explicit death columns and INSEE also compare death) +3 (within 5, +2; within 15, +1). A row with no surname agreement is dropped.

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
import zlib
import json
import sys
import unicodedata

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "core"))
from gwt_core.rules import _s, load_locale

_LOCALES = tuple(load_locale(lang) for lang in ("es", "fr", "en"))
PARTICLES = {w for loc in _LOCALES for w in loc["fold"]["particles"]}

HEADERS = {"surname": ("surname", "apellido", "apellidos", "nom", "lastname", "family"),
           "given": ("given", "nombre", "prenom", "prenoms", "firstname", "forename"),
           "year": ("year", "ano", "año", "annee", "année", "date", "fecha"),
           "place": ("place", "lugar", "lieu", "commune", "localidad"),
           "ref": ("ref", "cote", "id", "url", "link", "reference"),
           "spouse": ("spouse", "conyuge", "cónyuge", "conjoint")}


def norm(text):
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


BIRTH_WORDS = {norm(w) for loc in _LOCALES for k in ("birth", "baptism") for w in loc["events"][k]}
DEATH_WORDS = {norm(w) for loc in _LOCALES for k in ("death", "burial") for w in loc["events"][k]}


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
    out, generic_year = {}, None
    for i, h in enumerate(header):
        hn = norm(h)
        toks = set(hn.split())
        for field, names in HEADERS.items():
            # exact name, or a name followed by a qualifier: "Apellidos_nacimiento", "Fecha_nacimiento"
            if any(hn == norm(n) or hn.startswith(norm(n) + " ") for n in names):
                if field == "year":
                    if toks & DEATH_WORDS:
                        out.setdefault("year2", i)
                    elif toks & BIRTH_WORDS:
                        out.setdefault("year", i)
                    elif generic_year is None:
                        generic_year = i
                elif field not in out:
                    out[field] = i
    if "year" not in out and generic_year is not None:
        out["year"] = generic_year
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


def own_event(ref):
    """True when the person is the principal of the event this reference points at. A witness or a godparent
    carries another role, and that birth or death is someone else's; a reference with no role is the person's own."""
    return _s(ref.get("role")) in ("", "Primary")


def tree_people(dump, only_parentless=False, no_death=False):
    if not isinstance(dump, dict) or not isinstance(dump.get("objects", dump), dict):
        raise ValueError("expected a dump with an objects mapping")
    objs = by_plural(dump.get("objects", dump))
    if not isinstance(objs.get("people"), list):
        raise ValueError("expected a people list in the dump")
    events = {e["handle"]: e for e in objs.get("events", [])}  # a dump need not carry events: years and places are then empty
    places = {x["handle"]: ((x.get("name") or {}).get("value", "")) for x in objs.get("places", [])}
    out = []
    for p in objs.get("people", []):
        if only_parentless and p.get("parent_family_list"):
            continue
        if no_death and any(own_event(r) and _s((events.get(r.get("ref")) or {}).get("type")) == "Death"
                            for r in p.get("event_ref_list") or []):
            continue
        n = p.get("primary_name") or {}
        surs = [norm(s.get("surname")) for s in n.get("surname_list") or [] if s.get("surname")]
        surs = [s for s in surs if s]
        if not surs:
            continue
        if not isinstance(p.get("gramps_id"), str) or not p["gramps_id"].strip():
            raise ValueError("person has no Gramps ID")
        years, births, deaths, pl = [], [], [], set()
        for r in p.get("event_ref_list") or []:
            e = events.get(r.get("ref"))
            if not e:
                continue
            v = (e.get("date") or {}).get("dateval") or []
            kind = _s(e.get("type"))  # a string, or a {"string": ...} object in some exports
            if own_event(r) and kind in ("Birth", "Baptism", "Death") and len(v) > 2 and v[2]:
                years.append(int(v[2]))
                (deaths if kind == "Death" else births).append(years[-1])
            if own_event(r) and e.get("place") and places.get(e["place"]):  # a place the person witnessed in is not theirs
                pl.add(norm(places[e["place"]]))
        out.append({"id": p.get("gramps_id"), "given": norm(n.get("first_name")), "surnames": surs, "years": years, "births": births, "deaths": deaths, "places": pl})
    return out


def surname_points(sur, person):
    """(points, why) for the row's surname against the person's surnames, None when none agrees."""
    if not sur:
        return None
    if sur in person["surnames"]:
        return 4, "apellido"
    sur_words = set(sur.split())
    if len(sur) > 3 and any(
            (sur_words <= (xw := set(x.split())) or xw <= sur_words) and (sur_words & xw - PARTICLES)
            for x in person["surnames"]):
        return 3, "apellido(partes)"  # "de la Fontaine" against "Fontaine"
    # A shared particle alone ("de la ...") says nothing about a surname.
    sounds = {phon(word) for word in sur.split() if word not in PARTICLES} - {""}
    if any(sounds.intersection(phon(x).split()) for x in person["surnames"]):
        return 3, "apellido(fonetico)"
    if any(close(sur, x) or (stem(sur) and stem(sur) == stem(x)) for x in person["surnames"]):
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


def lead_of(r, top, tied, with_compare, counts=None, common=0):
    """One lead: the row, its best score and the people tied at it (with compare: what it adds to the one person)."""
    risks = [homonym_risk(p, w, counts or {}, common) for (_, w), p in tied]
    cand_whys = ["+".join(w) + ("+homonimo?" if risk else "") for ((_, w), _), risk in zip(tied, risks)]
    lead = {"score": top, "person": ",".join(p["id"] for _, p in tied), "why": "+".join(tied[0][0][1]),
            "row": r["raw"], "ref": r["ref"], "ties": len(tied)}
    if with_compare:
        lead["compare"] = compare(r, tied[0][1]) if len(tied) == 1 else {}  # a tie compares nothing
    if len(set(cand_whys)) == 1:
        if any(risks):
            lead["homonym"] = True
            lead["why"] += "+homonimo?"
    else:
        lead["why"] = "; ".join(f"{p['id']}:{cw}" for (_, p), cw in zip(tied, cand_whys))
        if any(risks):
            lead["homonym"] = True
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


def cross(rows, people, min_score, with_compare=False, common=0):
    """Rows are only scored against people with a surname word that starts with the same sound letter (after the
    phonetic key: v/b, g/j, c/k share a letter)."""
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
        if scored and top > 0 and top >= min_score:
            # no candidates at all: top is 0 by default, but there is nobody to tie, so no lead
            # (a --min-score of 0 used to fall into lead_of with an empty tie and stop with an IndexError)
            tied = [(x, p) for x, p in scored if x[0] == top]  # equal scores: show every person, never pick one by order
            found.append(lead_of(r, top, tied, with_compare, counts, common))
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


def _insee_keep_index(keep):
    tokens, stems, buckets = set(), set(), {}
    for k in keep:
        kn = norm(k)
        if not kn:
            continue
        for w in kn.split():
            if w not in PARTICLES:
                pw = phon(w)
                if pw:
                    tokens.add(pw)
                    buckets.setdefault(pw[:1], []).append(kn)
        st = stem(kn)
        if st:
            stems.add(st)
    return tokens, stems, buckets


def _insee_matches(sur_n, keep_tokens, keep_stems, close_buckets):
    if not sur_n:
        return False
    ptoks = [phon(w) for w in sur_n.split() if w not in PARTICLES]
    if any(t in keep_tokens for t in ptoks if t):
        return True
    st = stem(sur_n)
    if st and st in keep_stems:
        return True
    seen = set()
    for t in ptoks:
        for k in close_buckets.get(t[:1], ()):
            if k not in seen:
                seen.add(k)
                if close(sur_n, k):
                    return True
    return False


def insee_rows(path, keep, label, encoding=None):
    """Stream the INSEE deceased file (data.gouv.fr, fixed columns, Latin-1 or UTF-8) and keep only the rows whose
    surname matches one in `keep` (by phonetic token, stem or close spelling). Birth date, birth commune, death date
    and commune, act number: name*given/ (80), sex, birth YYYYMMDD, commune code, commune (30), country (30),
    death YYYYMMDD, commune code, act number."""
    keep_tokens, keep_stems, close_buckets = _insee_keep_index(keep)
    rows = []
    with open(path, "rb") as fh:
        for raw in fh:
            line = decode(raw, encoding)
            name = line[:80]
            sur, _, given = name.partition("*")
            sur_n = norm(sur)
            if not _insee_matches(sur_n, keep_tokens, keep_stems, close_buckets):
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
        raw_head = fh.readline()
        head = "" if raw_head.startswith((b"\xff\xfe", b"\xfe\xff")) else decode(raw_head, encoding)
    if is_insee(head):
        return insee_rows(path, keep if keep is not None else set(), os.path.basename(path), encoding)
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
                     "year2": year_of(g("year2")), "place": norm(g("place")), "ref": g("ref"), "raw": " | ".join(line)})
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
    p.add_argument("--limit", type=int, default=0, help="print at most this many rows (0 = all)")
    p.add_argument("--format", choices=("tsv", "json"), default="tsv")
    a = p.parse_args(argv)
    try:
        with open(a.dump, "rb") as fh:  # skipcq: PTC-W6004 - the file the user named
            raw = fh.read()
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        people = tree_people(json.loads(raw.decode("utf-8")), a.only_parentless, a.no_death)
        keep = {x for p in people for x in p["surnames"]}
        rows = []
        for path in a.index:
            rows += read_index(path, a.encoding, keep)
        found = cross(rows, people, a.min_score, a.compare, a.common)
    except (OSError, ValueError, LookupError, TypeError, AttributeError, EOFError, zlib.error, csv.Error) as e:
        print("gwt-cross: cannot read the index or the dump: %s" % e, file=sys.stderr)
        return 2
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
            fields = [str(f[k]).replace("\t", " ").replace("\r", " ").replace("\n", " ")
                      for k in ("score", "person", "why", "ref", "row")]
            print("\t".join(fields) + tail)
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main())
