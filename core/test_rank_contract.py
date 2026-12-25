"""Every gwt-read source writes candidates gwt-rank can read, events and years included.

docs/read.md promises "the normalized records gwt-rank reads". Each source below builds candidates from its own invented
fixture, and they go through gwt-rank's reader. A new source fails here until it has a line in SOURCES and EVENTS."""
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

# The events in each fixture: one {event: year} per candidate, in order. None: the record gives no year.
EVENTS = {
    ("pares", "search"): [{}, {}, {}],
    ("genae", "bautismos"): [{"baptism": 1851}, {"baptism": 1872}],
    ("genae", "casados"): [{"marriage": 1875}, {"marriage": 1875}],
    ("genae", "defunciones"): [{"death": 1899}],
    ("boe", "search"): [{"mention": 1902}, {"mention": 1949}],
    ("insee", "search"): [{"birth": 1921, "death": 1985}, {"birth": 1925, "death": 1985}],
    ("familysearch", "search"): [{"birth": 1851}],
    ("openarch", "search"): [{"marriage": 1856}, {"birth": 1859}],
    ("openarch", "record"): [{"marriage": 1856, "birth": None}, *[{"marriage": 1856}] * 4],
    ("wikitree", "search"): [{"birth": 1851, "death": 1920}, {}],
    ("archiveorg", "search"): [{}, {}],
    ("matchid", "search"): [{"birth": 1902, "death": 1985}, {"birth": 1910, "death": 1999}],
    ("riksarkivet", "search"): [{}, {}],
    ("tna", "search"): [{}, {}],
    ("tna", "record"): [{}],
    ("census1950", "search"): [{"residence": 1950}] * 4,
    ("digitalnz", "search"): [{}, {}],
    ("dokuklik", "baptism"): [{"baptism": 1810}, {"baptism": 1812}],
    ("dokuklik", "marriage"): [{"marriage": 1815}],
    ("hiski", "search"): [{"vihityt": 1790}, {"vihityt": 1791}],
    ("digitalarkivet", "search"): [{"event": 1900}, {"event": 1898}],
    ("geneteka", "births"): [{"birth": 1843}, {"birth": 1845}],
    ("freeukgen", "freereg"): [{"Baptism": 1801}, {"Marriage": 1825}],
    ("freeukgen", "freecen"): [{"census": 1851, "birth": 1822}],
    ("bvph", "search"): [{}, {}, {}],
    ("delpher", "search"): [{}, {}],
    ("trove", "search"): [{}, {}],
    ("kramerius", "search"): [{}, {}],
}
# The dates as each source writes them, for the sources that write one. They must stay, year or no year: until the source
# also gives a `year`, the date is the only place that says when.
DATES = {
    ("dokuklik", "baptism"): [{"baptism": "1810-03-04"}, {"baptism": "1812-11-20"}],
    ("dokuklik", "marriage"): [{"marriage": "1815-05-02"}],
    ("hiski", "search"): [{"vihityt": "12.2.1790"}, {"vihityt": "4.11.1791"}],
    ("digitalarkivet", "search"): [{"event": "1900-12-03"}, {"event": "1898-06-19"}],
    ("freeukgen", "freereg"): [{"Baptism": "12 Mar 1801"}, {"Marriage": "3 Jun 1825"}],
}
RANKED = ("birth", "baptism", "christening", "death", "burial", "cremation")  # the events gwt-rank keeps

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


def years(events):
    """{event: its first year and last year}, as written: a year as text is not the number."""
    return {kind: (event.get("year"), event.get("year_to")) for kind, event in events.items()}


def said(event):
    """The year an event tells a reader, as a number: its `year`, even as text, or else the year in its date."""
    found = re.search(r"(?<!\d)\d{4}(?!\d)", str(event.get("year") or event.get("date") or ""))
    return int(found[0]) if found else None


def undated(key, candidates):
    """True when an event of the fixture has a year and the candidate does not say it in `year`, the only place
    gwt-rank looks."""
    return any(want[kind] is not None and c["events"].get(kind, {}).get("year") is None
               for c, want in zip(candidates, EVENTS[key]) for kind in want)


@pytest.fixture(scope="module")
def built():
    return {key: json.loads(json.dumps(build())) for key, build in SOURCES.items()}  # as the candidates file holds them


def test_every_source_is_covered():
    assert {source for source, _ in SOURCES} == set(gwt_read.sources())
    assert set(EVENTS) == set(SOURCES)


def test_every_fixture_gives_candidates(built):
    assert [key for key, candidates in built.items() if not candidates] == []


def test_rank_reads_the_candidates_of_every_source(built):
    why = {key: refused(candidates) for key, candidates in built.items()}
    diff = ratchet.compare([key for key in why if why[key]], KNOWN_REFUSED, "KNOWN_REFUSED")
    assert not diff, f"{diff}\n{ {k: v for k, v in why.items() if v} }"


def test_rank_gets_the_year_of_every_dated_event(built):
    diff = ratchet.compare([key for key, candidates in built.items() if undated(key, candidates)], KNOWN_UNDATED, "KNOWN_UNDATED")
    assert not diff, diff


@pytest.mark.parametrize("key", SOURCES, ids="-".join)
def test_a_source_names_every_event_of_its_fixture_with_its_year(key, built):
    # Every source, the known problems too: a year in the wrong place is a known problem, a lost one is not.
    assert [{kind: said(e) for kind, e in c["events"].items()} for c in built[key]] == EVENTS[key]
    dates = [{kind: e["date"] for kind, e in c["events"].items() if "date" in e} for c in built[key]]
    assert dates == DATES.get(key, [{}] * len(dates))


@pytest.mark.parametrize("key", [k for k in SOURCES if k not in KNOWN_REFUSED + KNOWN_UNDATED], ids="-".join)
def test_a_source_and_gwt_rank_give_every_year_as_a_number(key, built):
    want = [{kind: (year, year) for kind, year in events.items()} for events in EVENTS[key]]
    assert [years(c["events"]) for c in built[key]] == want
    rows = gwt_rank.normalized_rows({"candidates": built[key]})
    assert [years(r["events"]) for r in rows] == [{k: y for k, y in w.items() if k in RANKED} for w in want]
