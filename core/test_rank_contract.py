"""Every gwt-read source writes candidates gwt-rank can read, dates included.

docs/read.md promises "the normalized records gwt-rank reads". Each source below builds candidates from its own invented
fixture, and they go through gwt-rank's reader. A new source fails here until it has a line in SOURCES."""
import json
import re
import sys

import pytest

import ratchet
import toolrun

for folder in toolrun.FOLDERS:
    if folder not in sys.path:
        sys.path.append(folder)

import gwt_archiveorg  # noqa: E402
import gwt_boe  # noqa: E402
import gwt_bvph  # noqa: E402
import gwt_census1950  # noqa: E402
import gwt_delpher  # noqa: E402
import gwt_digitalarkivet  # noqa: E402
import gwt_digitalnz  # noqa: E402
import gwt_dokuklik  # noqa: E402
import gwt_freeukgen  # noqa: E402
import gwt_genae  # noqa: E402
import gwt_geneteka  # noqa: E402
import gwt_hiski  # noqa: E402
import gwt_insee  # noqa: E402
import gwt_kramerius  # noqa: E402
import gwt_matchid  # noqa: E402
import gwt_openarch  # noqa: E402
import gwt_pares  # noqa: E402
import gwt_rank  # noqa: E402
import gwt_read  # noqa: E402
import gwt_riksarkivet  # noqa: E402
import gwt_tna  # noqa: E402
import gwt_trove  # noqa: E402
import gwt_wikitree  # noqa: E402

FIXTURES = toolrun.ROOT / "read" / "fixtures"
URL = "https://records.example.org/"
GX = "http://gedcomx.org/"
FAMILYSEARCH = {"results": 1, "entries": [{"id": "QZZ1-AAA", "content": {"gedcomx": {"persons": [{
    "id": "p1", "principal": True,
    "names": [{"nameForms": [{"fullText": "Ana Zorvalo", "parts": [
        {"type": GX + "Given", "value": "Ana"}, {"type": GX + "Surname", "value": "Zorvalo"}]}]}],
    "facts": [{"type": GX + "Birth", "date": {"original": "1851"}, "place": {"original": "Villazul"}}]}]}}}]}


def page(name, encoding="utf-8"):
    return (FIXTURES / name).read_text(encoding=encoding)


def doc(name):
    return json.loads(page(name))


# (source id, what it read): the candidates. A source that reads two kinds of record has a line for each.
SOURCES = {
    ("pares", "search"): lambda: gwt_pares.search_candidates(page("pares-search.html")),
    ("genae", "bautismos"): lambda: gwt_genae.candidates(page("genae-bautismos.html"), "bautismos"),
    ("genae", "casados"): lambda: gwt_genae.candidates(page("genae-casados.html"), "casados"),
    ("genae", "defunciones"): lambda: gwt_genae.candidates(page("genae-defunciones.html"), "defunciones"),
    ("boe", "search"): lambda: gwt_boe.candidates(page("boe-results.html"), "Ana Zorvalo"),
    ("insee", "search"): lambda: gwt_insee.read_files([str(FIXTURES / "insee-deces-1985.txt")], ["Ortega"])[0],
    ("familysearch", "search"): lambda: gwt_read.search_candidates(FAMILYSEARCH),
    ("openarch", "search"): lambda: gwt_openarch.search_candidates(doc("openarch/search.json")),
    ("openarch", "record"): lambda: gwt_openarch.record_candidates(doc("openarch/record.json"), "zza", "1"),
    ("wikitree", "search"): lambda: gwt_wikitree.candidates(doc("wikitree/search.json")[0]["matches"])[0],
    ("archiveorg", "search"): lambda: [gwt_archiveorg.candidate(d)
                                       for d in doc("archiveorg/search.json")["response"]["docs"]],
    ("matchid", "search"): lambda: [gwt_matchid.candidate(p)
                                    for p in doc("matchid/search.json")["response"]["persons"]],
    ("riksarkivet", "search"): lambda: [gwt_riksarkivet.candidate(i) for i in doc("riksarkivet/search.json")["items"]],
    ("tna", "search"): lambda: [gwt_tna.candidate(r) for r in doc("tna/search.json")["records"]],
    ("tna", "record"): lambda: [gwt_tna.record_candidate(doc("tna/record.json"))],
    ("census1950", "search"): lambda: [c for r in doc("census1950/search.json")["results"]
                                       for c in gwt_census1950.candidates(r)],
    ("digitalnz", "search"): lambda: [gwt_digitalnz.candidate(r, "Zorvalo")
                                      for r in doc("digitalnz/search.json")["search"]["results"]],
    ("dokuklik", "baptism"): lambda: [gwt_dokuklik.candidate(r, "baptism") for r in doc("dokuklik/baptisms.json")["data"]],
    ("dokuklik", "marriage"): lambda: [gwt_dokuklik.candidate(r, "marriage")
                                       for r in doc("dokuklik/marriages.json")["data"]],
    ("hiski", "search"): lambda: gwt_hiski.candidates(page("hiski/results.html", "iso-8859-1")),
    ("digitalarkivet", "search"): lambda: gwt_digitalarkivet.candidates(page("digitalarkivet/results.html")),
    ("geneteka", "births"): lambda: [gwt_geneteka.candidate(r, "births", URL) for r in doc("geneteka/births.json")["data"]],
    ("freeukgen", "freereg"): lambda: gwt_freeukgen.candidates(page("freeukgen/results-freereg.html"), URL, "freereg"),
    ("freeukgen", "freecen"): lambda: gwt_freeukgen.candidates(page("freeukgen/results-freecen.html"), URL, "freecen"),
    ("bvph", "search"): lambda: gwt_bvph.candidates(page("bvph/hits-page1.html")),
    ("delpher", "search"): lambda: gwt_delpher.candidates(gwt_delpher.parse(page("delpher/search.xml"))),
    ("trove", "search"): lambda: gwt_trove.candidates(doc("trove/search.json")),
    ("kramerius", "search"): lambda: gwt_kramerius.candidates(doc("kramerius/search-v7.json")),
}

# Sources gwt-rank still refuses (exit 2): they write the year as text.
KNOWN_REFUSED = [("freeukgen", "freecen"), ("geneteka", "births")]
# Sources whose event has a date and no `year`, so the date never scores.
KNOWN_UNDATED = [("digitalarkivet", "search"), ("dokuklik", "baptism"), ("dokuklik", "marriage"),
                 ("freeukgen", "freereg"), ("hiski", "search")]


def refused(candidates):
    """Why gwt-rank will not read these candidates, or ''."""
    try:
        rows = gwt_rank.normalized_rows({"candidates": candidates})
    except ValueError as exc:
        return str(exc)
    return "" if len(rows) == len(candidates) else "rows were lost"


def undated(candidates):
    """True when an event names a year in its date but not in `year`, the only place gwt-rank looks."""
    return any(event.get("year") is None and re.search(r"\b1[5-9]\d\d\b", str(event.get("date") or ""))
               for c in candidates for event in c["events"].values())


@pytest.fixture(scope="module")
def built():
    return {key: json.loads(json.dumps(build())) for key, build in SOURCES.items()}  # as the candidates file holds them


def test_every_source_is_covered():
    assert {source for source, _ in SOURCES} == set(gwt_read.sources())


def test_every_fixture_gives_candidates(built):
    assert [key for key, candidates in built.items() if not candidates] == []


def test_rank_reads_the_candidates_of_every_source(built):
    why = {key: refused(candidates) for key, candidates in built.items()}
    diff = ratchet.compare([key for key in why if why[key]], KNOWN_REFUSED, "KNOWN_REFUSED")
    assert not diff, f"{diff}\n{ {k: v for k, v in why.items() if v} }"


def test_rank_gets_the_year_of_every_dated_event(built):
    diff = ratchet.compare([key for key, candidates in built.items() if undated(candidates)], KNOWN_UNDATED, "KNOWN_UNDATED")
    assert not diff, diff
