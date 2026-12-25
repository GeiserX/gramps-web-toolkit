"""CR-only files, CONC cuts, split line length, coordinates, colliding xref keys and the help text. Names invented."""

import io
from contextlib import redirect_stdout

import pytest

from gwt_apply.ops import validate
from gwt_gedcom import split as split_mod
from gwt_gedcom.cli import main
from gwt_gedcom.export import _wrap_escaped
from gwt_gedcom.parse import read
from test_export import YEAR, event, export, note, person
from test_export import snap as tree
from test_gedcom import by_op, ged, run

NAMES = {"ANSEL": b"Jos\xe2e /Mu\xe4noz/", "MACINTOSH": b"Jos\x8e /Mu\x96oz/", "ANSI": b"Jos\xe9 /Mu\xf1oz/",
         "UTF-8": "José /Muñoz/".encode("utf-8")}


@pytest.mark.parametrize("charset", sorted(NAMES))
@pytest.mark.parametrize("end", [b"\r", b"\n", b"\r\n"], ids=["CR", "LF", "CRLF"])
def test_the_declared_charset_is_found_whatever_ends_the_lines(charset, end):
    lines = [b"0 HEAD", b"1 GEDC", b"2 VERS 5.5.1", b"  1 CHAR " + charset.encode() + b" ", b"0 @I1@ INDI",
             b"1 NAME " + NAMES[charset], b"0 TRLR"]
    g = read(end.join(lines) + end)
    assert g.declared == charset
    assert g.individuals[0].val("NAME") == "José /Muñoz/"
    assert g.repairs == []


def test_a_char_tag_inside_a_value_is_not_the_declaration():
    g = read(b"0 HEAD\r1 NOTE see 1 CHAR ANSEL in the manual\r1 CHAR UTF-8\r0 TRLR\r")
    assert g.declared == "UTF-8"


# --- CONC -----------------------------------------------------------------------------------------------------

def test_a_long_text_is_cut_inside_a_word_never_beside_a_space():
    text = "palabra " * 70 + "fin"
    chunks = _wrap_escaped(text, first=200)
    assert "".join(chunks) == text and len(chunks) > 2
    assert all(len(c) <= 240 for c in chunks) and len(chunks[0]) <= 200
    assert not [c for c in chunks[:-1] if c.endswith(" ")] and not [c for c in chunks[1:] if c.startswith(" ")]


def test_a_reader_that_trims_line_ends_still_joins_the_same_text():
    text = "palabra " * 70 + "fin"
    data = tree(Person=[person("p1", "I1", "Ana", "Vega", sex=0, events=["e1"], notes=["n1"])],
                Event=[event("e1", "E1", "Death", 1970)], Note=[note("n1", "N1", text)])
    lines = export(data, this_year=YEAR).split("\n")
    start = next(i for i, l in enumerate(lines) if l.startswith("0 @N1@ NOTE"))
    joined = lines[start].split(" ", 3)[3].strip()
    for line in lines[start + 1:]:
        if not line.startswith("1 CONC"):
            break
        joined += line[len("1 CONC"):].strip()  # a reader that trims both ends of every physical line
    assert joined == text


@pytest.mark.parametrize("text", [" " * 600, "a b " * 200, "@@" * 300, "x" * 239 + "@@" + "y" * 300,
                                  "x" * 236 + "@#DJULIAN@ " + "y" * 300])
def test_a_cut_always_moves_on_and_never_splits_an_escape(text):
    chunks = _wrap_escaped(text)
    assert "".join(chunks) == text
    assert all(0 < len(c) <= 240 for c in chunks)
    assert len(chunks) <= len(text) // 240 + 2                               # lines stay full where no word can be cut
    assert sum("@#DJULIAN@" in c for c in chunks) == text.count("@#DJULIAN@")  # a calendar escape stays on one line
    plain = [c.replace("@#DJULIAN@", "") for c in chunks]
    assert all((len(c) - len(c.rstrip("@"))) % 2 == 0 for c in plain)        # no @@ pair is cut in two


# --- split ----------------------------------------------------------------------------------------------------

LONG = ("0 HEAD\n1 GEDC\n2 VERS {version}\n1 CHAR UTF-8\n0 @I1@ INDI\n1 NAME Ana /Vega/\n"
        "1 NOTE " + "palabra " * 25 + "\n2 CONC " + "otra@@cosa " * 20 + "\n2 CONT segunda linea\n"
        "1 NOTE @NOTEABOUTTHEMILL0001@\n1 BIRT\n2 DATE @#DJULIAN@ 11 FEB 1700\n"
        "0 @NOTEABOUTTHEMILL0001@ NOTE " + "molino" * 60 + "\n0 TRLR\n")


def test_split_cuts_a_joined_value_again_for_gedcom_5(tmp_path):
    g = read(ged(LONG.format(version="5.5.1")))
    note_text = g.by_xref["@I1@"].first("NOTE").value
    assert len(note_text.split("\n")[0]) > 300
    split_mod.split(g, ["@I1@"], str(tmp_path))
    text = (tmp_path / "I1.ged").read_text(encoding="utf-8")
    assert all(len(line) <= 255 for line in text.split("\n"))
    assert "2 CONC " in text and "2 CONT segunda linea" in text
    assert "2 DATE @#DJULIAN@ 11 FEB 1700" in text
    again = read(str(tmp_path / "I1.ged"))
    assert again.by_xref["@I1@"].first("NOTE").value == note_text
    assert again.by_xref["@NOTEABOUTTHEMILL0001@"].value == "molino" * 60   # a long xref leaves less room on its line
    assert again.problems == []


def test_split_leaves_gedcom_7_without_conc(tmp_path):
    seven = LONG.format(version="7.0").replace("1 CHAR UTF-8\n", "").replace("\n2 CONC ", "").replace("@@", "x")
    g = read(ged(seven))
    split_mod.split(g, ["@I1@"], str(tmp_path))
    text = (tmp_path / "I1.ged").read_text(encoding="utf-8")
    assert " CONC" not in text
    assert max(len(line) for line in text.split("\n")) > 400


# --- coordinates ----------------------------------------------------------------------------------------------

def place_file(lati, long):
    return ged(f"0 HEAD\n1 GEDC\n2 VERS 5.5.1\n1 CHAR UTF-8\n0 @I1@ INDI\n1 NAME Ana /Vega/\n1 BIRT\n2 DATE 1800\n"
               f"2 PLAC Villazul\n3 MAP\n4 LATI {lati}\n4 LONG {long}\n1 DEAT\n2 DATE 1870\n0 TRLR")


@pytest.mark.parametrize("lati,long,want", [
    ("N18.15", "W18.15", (18.15, -18.15)), ("S18.15", "E18.15", (-18.15, 18.15)), ("n18.15", "w3", (18.15, -3.0)),
    ("18.15", "-18.15", (18.15, -18.15)), ("-18.15", "+18.15", (-18.15, 18.15)), ("0", "0", (0.0, 0.0)),
])
def test_coordinates_with_a_direction_letter_or_a_sign_are_read_as_written(lati, long, want):
    ops, rep = run(place_file(lati, long))
    place = by_op(ops, "add_place")[0]
    assert (place["lat"], place["long"]) == want
    assert rep["problems"] == [] and validate(ops) == []


@pytest.mark.parametrize("lati,long", [("E18.15", "W18.15"), ("N18.15", "S18.15"), ("91", "0"), ("N18.15", "W181"),
                                       ("18°09'N", "18.15"), ("N", "W"), ("N18.15", "1e2"), ("nan", "0")])
def test_a_coordinate_that_cannot_be_read_is_reported_and_never_guessed(lati, long):
    ops, rep = run(place_file(lati, long))
    place = by_op(ops, "add_place")[0]
    assert "lat" not in place and "long" not in place
    assert rep["problems"] == [f"line 10: MAP {lati} / {long} is not a coordinate; the place is imported without one"]
    assert validate(ops) == []


# --- xref keys ------------------------------------------------------------------------------------------------

def people_file(first, second):
    return ged(f"0 HEAD\n1 GEDC\n2 VERS 5.5.1\n1 CHAR UTF-8\n0 {first} INDI\n1 NAME Ana /Vega/\n1 DEAT\n2 DATE 1870\n"
               f"0 {second} INDI\n1 NAME Luis /Soler/\n1 DEAT\n2 DATE 1880\n0 TRLR")


@pytest.mark.parametrize("first,second", [("@I_1@", "@I-1@"), ("@I1@", "@i1@"), ("@I.1@", "@S_1@".replace("S", "I"))])
def test_two_xrefs_that_would_share_a_key_are_named_before_anything_is_built(first, second, tmp_path, capsys):
    with pytest.raises(ValueError) as stop:
        run(people_file(first, second))
    assert first in str(stop.value) and second in str(stop.value) and "importer" not in str(stop.value)
    source = tmp_path / "in.ged"
    source.write_bytes(people_file(first, second))
    out = tmp_path / "out.jsonl"
    assert main([str(source), "--tree", str(tmp_path / "none.json"), "--batch", "t", "--out", str(out)]) == 2
    assert not out.exists()


def test_xrefs_with_different_keys_keep_their_keys():
    ops, _ = run(people_file("@I1@", "@I2@"))
    assert sorted(o["key"].rsplit("-", 1)[1] for o in by_op(ops, "add_person")) == ["i1", "i2"]


# --- help -----------------------------------------------------------------------------------------------------

def test_help_names_every_subcommand_main_dispatches():
    import inspect
    import re

    from gwt_gedcom import cli
    dispatched = set(re.findall(r'argv\[0\] == "([a-z]+)"', inspect.getsource(cli.main))) - {"import"}
    assert {"audit", "count", "split", "export"} <= dispatched
    out = io.StringIO()
    with pytest.raises(SystemExit), redirect_stdout(out):
        main(["--help"])
    for name in sorted(dispatched):
        assert f"gwt-import-gedcom {name} " in out.getvalue(), name
